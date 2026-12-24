"""Minhas dívidas e plano de quitação da Nami (spec 092, US 10).

Reúne num lugar só cartões de crédito (inclusive faturas atrasadas e parcelamentos de fatura),
empréstimos/financiamentos e dívidas com pessoas — sempre reaproveitando as tabelas e cálculos
já existentes, sem duplicar cadastro.

Regras de dinheiro garantidas:
  * O saldo total das dívidas nunca sai do "livre"; só a parte combinada para o mês (FR-066).
  * Parcela de empréstimo entra no "livre" (ou reduz a renda se for desconto em folha, FR-050).
  * No cartão, só a dívida congelada no início do plano entra nele; depois de paga a parte do
    mês (transferência), a reserva continua até o fim do mês -> delta R$ 0 no "livre" (FR-071).
  * No empréstimo, o pagamento vira Despesa e a reserva é solta -> delta R$ 0 no "livre" (SC-016).
  * Toda ação que grava devolve ``undo_token`` e pode ser desfeita com ``undo_debt_action`` (FR-077).

Usage:
    from agents.nami.tools_debts import (
        get_debts_overview,
        simulate_debt_plan,
        save_debt_plan,
        set_debt_plan_month_mode,
        pay_debt_plan_part,
        compare_renegotiation_offer,
        what_to_pay_first,
        create_invoice_installment_plan,
        undo_debt_action,
    )
"""

from __future__ import annotations

from calendar import monthrange
from datetime import date, timedelta
import uuid
from typing import Any

import psycopg2.extras

from agents.nami.debt_math import (
    DEFAULT_FOLGA_PCT,
    ORDEM_PADRAO,
    ORDENS_VALIDAS,
    RITMO_PADRAO,
    RITMOS_PCT,
    TAXA_ROTATIVO_MEDIA_BCB,
    calcular_o_que_cabe,
    comparar_proposta_renegociacao,
    estimar_custo_atraso_cartao,
    mensagem_celebracao_quitacao,
    minimo_para_dividas_cairem,
    montar_ritmos,
    ordenar_o_que_pagar_primeiro,
    simular_quitacao,
)
from agents.nami.schema import com_banco, ensure_schema, erro
from agents.nami.tools import (
    _insert_transfer_pair,
    _resolve_account,
    _today,
    _today_date,
    _touch_calendar,
    create_transaction_on_cursor,
)
from agents.nami.tools_credit_cards import _add_months, _clamp_day, get_card_invoices
from agents.nami.tools_inbox import cursor_dict
from agents.nami.tools_installments import create_installment_on_cursor
from agents.nami.tools_loans import (
    loan_balance_value,
    loan_due_for_month,
    loan_installment_value,
    loan_next_due_date,
    register_loan_payment_on_cursor,
    undo_loan_payment_on_cursor,
)
from agents.nami.tools_personal_loans import (
    personal_loan_due_for_month,
    personal_loan_has_schedule,
    personal_loan_monthly_value,
    personal_loan_remaining,
    register_personal_loan_payment_on_cursor,
)

# Janela de dias para mostrar parcelas em "A pagar" (mesmo valor de tools_plan).
_A_PAGAR_DIAS = 10


def _moeda(v: float) -> float:
    """Arredondar valor em reais sem ``-0.0``."""
    return round(float(v), 2) + 0.0


def _mes_str(d: date) -> str:
    """Formatar uma data como ``AAAA-MM``."""
    return f"{d.year}-{d.month:02d}"


def _ler_plano(cur: Any) -> dict:
    """Ler a linha única de ``nami_debt_plan`` (criando se faltar)."""
    cur.execute("INSERT INTO nami_debt_plan (id) VALUES (1) ON CONFLICT DO NOTHING")
    cur.execute("SELECT * FROM nami_debt_plan WHERE id = 1")
    return dict(cur.fetchone())


def _ler_mes(cur: Any, month: str) -> dict:
    """Ler a situação mensal do plano de dívidas (ou estado padrão vazio)."""
    cur.execute("SELECT month, modo, pagamentos FROM nami_debt_plan_months WHERE month = %s", (month,))
    row = cur.fetchone()
    if row:
        return {"month": row["month"], "modo": row["modo"], "pagamentos": list(row["pagamentos"] or [])}
    return {"month": month, "modo": "normal", "pagamentos": []}


def _pagos_mes_por_tipo(pags: list[dict]) -> tuple[dict[str, float], dict[str, float], dict[str, dict]]:
    """Agrupar pagamentos ativos de um mês por ``(tipo, debt_id)``.

    Returns:
        Tupla ``(cartao_pago_por_id, emp_extra_pago_por_id, pessoa_pago_por_id)``.
    """
    cartao: dict[str, float] = {}
    emp_extra: dict[str, float] = {}
    pessoa: dict[str, dict] = {}
    for p in pags:
        if not p.get("ativo", True):
            continue
        did = str(p["debt_id"])
        val = float(p.get("valor") or 0.0)
        if p["tipo"] == "cartao":
            cartao[did] = cartao.get(did, 0.0) + val
        elif p["tipo"] == "emprestimo_extra":
            emp_extra[did] = emp_extra.get(did, 0.0) + val
        elif p["tipo"] == "pessoa":
            atual = pessoa.setdefault(did, {"valor": 0.0, "valor_previsto": 0.0, "sem_despesa": 0.0})
            atual["valor"] += val
            prev = float(p.get("valor_previsto") or val)
            atual["valor_previsto"] = max(atual["valor_previsto"], prev)
            if not p.get("transaction_id"):
                atual["sem_despesa"] += prev
    return cartao, emp_extra, pessoa


def _coletar_dividas(cur: Any, today: date, plano: dict | None = None) -> dict:
    """Coletar cartões, empréstimos e dívidas com pessoas num formato unificado.

    Reaproveita ``get_card_invoices``, ``loan_balance_value`` / ``loan_installment_value``
    e ``personal_loan_remaining`` sem duplicar regra de negócio.

    Args:
        cur: Cursor ativo (RealDictCursor).
        today: Data atual em America/Sao_Paulo.
        plano: Linha de ``nami_debt_plan`` (opcional).

    Returns:
        Dicionário com ``cartoes``, ``emprestimos``, ``pessoas`` e ``normalizadas``
        (lista pronta para o motor ``debt_math``).
    """
    plano_ativo = bool(plano and plano.get("ativo"))
    congelados = (plano.get("cartoes_congelados") or {}) if plano_ativo else {}

    # 1) Cartões ativos
    cur.execute(
        """
        SELECT cc.id, cc.name, cc.account_id, a.name AS conta, cc.limite,
               cc.taxa_juros_mensal, cc.closing_day, cc.due_day
          FROM credit_cards cc
          JOIN accounts a ON a.id = cc.account_id
         WHERE cc.status = 'ativo'
         ORDER BY cc.name
        """
    )
    cards_rows = cur.fetchall()

    # Parcelamentos de fatura ativos e quanto ainda resta de parcelas futuras deles.
    cur.execute(
        """
        SELECT cip.id, cip.card_id, cip.invoice_id, cip.num_parcelas, cip.valor_parcela,
               cip.total_parcelado, cip.taxa_juros_mensal, cip.first_due, cip.installment_group_id,
               COALESCE(SUM(CASE WHEN t.deleted = FALSE AND t.data > %s THEN t.valor ELSE 0 END), 0) AS saldo_futuro,
               COUNT(CASE WHEN t.deleted = FALSE AND t.data > %s THEN 1 END) AS parcelas_futuras
          FROM card_invoice_plans cip
          LEFT JOIN transactions t ON t.installment_group_id = cip.installment_group_id
         WHERE cip.status = 'ativo'
         GROUP BY cip.id
        """,
        (today, today),
    )
    planos_fatura_por_card: dict[str, list[dict]] = {}
    for pf in cur.fetchall():
        planos_fatura_por_card.setdefault(pf["card_id"], []).append(dict(pf))

    cartoes_out: list[dict] = []
    normalizadas: list[dict] = []

    for c in cards_rows:
        inv_res = get_card_invoices(c["id"], months=3)
        if inv_res.get("status") != "ok":
            continue
        divida_real = float(inv_res["card"]["divida_atual"])
        invoices = inv_res["invoices"]
        atrasadas = [i for i in invoices if i["status"] == "atrasada" and i["restante"] > 0]
        pfs = planos_fatura_por_card.get(c["id"], [])
        saldo_parcelamentos_futuros = round(sum(float(pf["saldo_futuro"] or 0.0) for pf in pfs), 2)

        # Dívida congelada no plano (FR-071) ou dívida real acumulada + parcelas futuras de fatura parcelada.
        congelado = congelados.get(c["id"])
        if plano_ativo and congelado is not None:
            saldo_no_plano = max(float(congelado.get("saldo_atual") or 0.0), 0.0)
        else:
            saldo_no_plano = divida_real

        saldo_visao = _moeda(divida_real + saldo_parcelamentos_futuros)
        if saldo_visao <= 0.01 and saldo_no_plano <= 0.01 and not atrasadas:
            continue

        taxa_raw = float(c["taxa_juros_mensal"] or 0.0)
        taxa_eff = taxa_raw if taxa_raw > 0 else TAXA_ROTATIVO_MEDIA_BCB
        taxa_estimada = taxa_raw <= 0

        dias_atraso = max((int(i.get("dias_atraso") or 0) for i in atrasadas), default=0)
        restante_atrasado = _moeda(sum(float(i["restante"]) for i in atrasadas))
        custo_atraso = (
            estimar_custo_atraso_cartao(restante_atrasado, dias_atraso, taxa_raw if taxa_raw > 0 else None)
            if atrasadas else None
        )
        parcela_fatura_mes = _moeda(sum(float(pf["valor_parcela"]) for pf in pfs if int(pf["parcelas_futuras"]) > 0))
        situacao = "atrasada" if atrasadas else ("parcelada" if pfs and divida_real <= 0.01 else "em_dia")

        # Valor mensal de referência: faturas fechadas/atrasadas ou parcela de fatura parcelada.
        faturas_a_pagar = _moeda(sum(
            float(i["restante"]) for i in invoices if i["status"] in ("fechada", "atrasada") and i["restante"] > 0
        ))
        valor_mes_ref = faturas_a_pagar if faturas_a_pagar > 0 else parcela_fatura_mes

        item_cartao = {
            "id": c["id"],
            "tipo": "cartao",
            "name": c["name"],
            "conta": c["conta"],
            "saldo": saldo_visao,
            "saldo_divida_atual": _moeda(divida_real),
            "saldo_congelado_plano": _moeda(saldo_no_plano) if congelado is not None else None,
            "saldo_parcelamentos_futuros": saldo_parcelamentos_futuros,
            "valor_por_mes": valor_mes_ref,
            "taxa_juros_mensal": round(taxa_eff, 4),
            "taxa_estimada": taxa_estimada,
            "situacao": situacao,
            "atrasada": bool(atrasadas),
            "dias_atraso": dias_atraso,
            "custo_atraso": custo_atraso,
            "faturas_atrasadas": [
                {
                    "invoice_id": i["id"], "due": i["due"], "restante": i["restante"],
                    "dias_atraso": i.get("dias_atraso", 0), "custo_atraso": i.get("custo_atraso"),
                }
                for i in atrasadas
            ],
            "parcelamentos_fatura": [
                {
                    "plan_id": pf["id"], "invoice_id": pf["invoice_id"],
                    "num_parcelas": int(pf["num_parcelas"]), "valor_parcela": _moeda(pf["valor_parcela"]),
                    "parcelas_futuras": int(pf["parcelas_futuras"]), "saldo_futuro": _moeda(pf["saldo_futuro"]),
                }
                for pf in pfs
            ],
            "due_day": int(c["due_day"]),
            "closing_day": int(c["closing_day"]),
        }
        cartoes_out.append(item_cartao)

        # No motor de simulação entra o saldo congelado (se plano ativo) ou a dívida acumulada do cartão.
        if saldo_no_plano > 0.01:
            normalizadas.append({
                "id": c["id"],
                "tipo": "cartao",
                "subtipo": "cartao",
                "name": c["name"],
                "saldo": _moeda(saldo_no_plano),
                "parcela_minima": 0.0,
                "valor_mes_referencia": valor_mes_ref,
                "taxa_juros_mensal": taxa_eff,
                "taxa_estimada": taxa_estimada,
                "recebe_extra": True,
                "desconto_folha": False,
                "atrasada": bool(atrasadas),
                "dias_atraso": dias_atraso,
                "sistema": "ROTATIVO",
                "amortizacao_sac": 0.0,
            })

    # 2) Empréstimos e financiamentos ativos
    cur.execute(
        """
        SELECT id, name, tipo, sistema_amortizacao, valor_original, taxa_juros_mensal,
               num_parcelas_total, parcelas_pagas, valor_parcela,
               COALESCE(amortizacao_extra, 0) AS amortizacao_extra,
               primeiro_vencimento, conta, account_id, desconto_folha, status, notes
          FROM loans
         WHERE status = 'ativo' AND COALESCE(deleted, FALSE) = FALSE
         ORDER BY taxa_juros_mensal DESC, name
        """
    )
    loans_rows = cur.fetchall()
    cur.execute(
        "SELECT loan_id, loan_due FROM transactions "
        "WHERE deleted = FALSE AND loan_id IS NOT NULL AND loan_due IS NOT NULL"
    )
    paid_dues_by_loan: dict[str, set[date]] = {}
    for r in cur.fetchall():
        paid_dues_by_loan.setdefault(r["loan_id"], set()).add(r["loan_due"])

    emprestimos_out: list[dict] = []
    for l in loans_rows:
        saldo = loan_balance_value(l)
        if saldo <= 0.01:
            continue
        pmt = loan_installment_value(l)
        n = int(l.get("num_parcelas_total") or 0)
        k = int(l.get("parcelas_pagas") or 0)
        restantes = max(n - k, 0)
        next_due = loan_next_due_date(l, paid_dues_by_loan.get(l["id"]))
        atrasada = bool(next_due and next_due < today and not l.get("desconto_folha"))
        dias_atraso = (today - next_due).days if atrasada and next_due else 0
        taxa = float(l.get("taxa_juros_mensal") or 0.0)
        sistema = l.get("sistema_amortizacao") or "PRICE"
        amort_sac = (float(l["valor_original"]) / n) if (sistema == "SAC" and n > 0 and l["valor_original"]) else 0.0
        termino = None
        if restantes > 0:
            y, m = _add_months(today.year, today.month, restantes)
            termino = f"{y:04d}-{m:02d}"

        item_emp = {
            "id": l["id"],
            "tipo": "emprestimo",
            "subtipo": l.get("tipo") or "outro",
            "name": l["name"],
            "conta": l.get("conta"),
            "saldo": saldo,
            "valor_por_mes": pmt,
            "taxa_juros_mensal": round(taxa, 4),
            "taxa_estimada": False,
            "parcelas_pagas": k,
            "num_parcelas_total": n,
            "parcelas_restantes": restantes,
            "proximo_vencimento": next_due.isoformat() if next_due else None,
            "data_termino": termino,
            "desconto_folha": bool(l.get("desconto_folha")),
            "recebe_extra": l.get("tipo") != "imobiliario" and not l.get("desconto_folha"),
            "situacao": "atrasada" if atrasada else ("desconto_folha" if l.get("desconto_folha") else "em_dia"),
            "atrasada": atrasada,
            "dias_atraso": dias_atraso,
        }
        emprestimos_out.append(item_emp)
        normalizadas.append({
            "id": l["id"],
            "tipo": "emprestimo",
            "subtipo": l.get("tipo") or "outro",
            "name": l["name"],
            "saldo": saldo,
            "parcela_minima": pmt,
            "valor_mes_referencia": pmt,
            "taxa_juros_mensal": taxa,
            "taxa_estimada": False,
            "recebe_extra": item_emp["recebe_extra"],
            "desconto_folha": bool(l.get("desconto_folha")),
            "atrasada": atrasada,
            "dias_atraso": dias_atraso,
            "sistema": sistema,
            "amortizacao_sac": amort_sac,
        })

    # 3) Dívidas com pessoas (direction = 'borrowed', ativas)
    cur.execute(
        """
        SELECT id, direction, person_name, total_amount, installments,
               paid_installments, next_due_day, due_date, monthly_amount,
               COALESCE(paid_amount, 0) AS paid_amount,
               COALESCE(status, 'ativo') AS status, note
          FROM personal_loans
         WHERE deleted = FALSE AND direction = 'borrowed' AND COALESCE(status, 'ativo') = 'ativo'
         ORDER BY created_at DESC
        """
    )
    pessoas_out: list[dict] = []
    for p in cur.fetchall():
        saldo = personal_loan_remaining(p)
        if saldo <= 0.01:
            continue
        tem_agenda = personal_loan_has_schedule(p)
        valor_mes = personal_loan_monthly_value(p)
        due_mes = personal_loan_due_for_month(p, today.year, today.month) if tem_agenda else None
        due_fixo = p.get("due_date")
        atrasada = bool(
            due_fixo and due_fixo < today
            and int(p.get("installments") or 1) == 1
            and p.get("monthly_amount") is None
        )
        dias_atraso = (today - due_fixo).days if atrasada and due_fixo else 0
        termino = None
        if tem_agenda and valor_mes > 0:
            meses_p = max(int(-(-saldo // valor_mes)), 1)
            y, m = _add_months(today.year, today.month, meses_p)
            termino = f"{y:04d}-{m:02d}"

        item_pes = {
            "id": p["id"],
            "tipo": "pessoa",
            "name": p["person_name"],
            "saldo": saldo,
            "valor_por_mes": valor_mes,
            "taxa_juros_mensal": 0.0,
            "taxa_estimada": False,
            "tem_agenda": tem_agenda,
            "entra_no_livre": tem_agenda,
            "due_date": due_fixo.isoformat() if due_fixo else None,
            "next_due_day": p.get("next_due_day"),
            "proximo_vencimento": (due_fixo if atrasada else due_mes).isoformat() if (due_fixo if atrasada else due_mes) else None,
            "data_termino": termino,
            "situacao": "atrasada" if atrasada else ("em_dia" if tem_agenda else "sem_data"),
            "atrasada": atrasada,
            "dias_atraso": dias_atraso,
            "note": p.get("note"),
        }
        pessoas_out.append(item_pes)
        normalizadas.append({
            "id": p["id"],
            "tipo": "pessoa",
            "subtipo": "pessoa",
            "name": p["person_name"],
            "saldo": saldo,
            "parcela_minima": valor_mes if tem_agenda else 0.0,
            "valor_mes_referencia": valor_mes,
            "taxa_juros_mensal": 0.0,
            "taxa_estimada": False,
            "recebe_extra": True,
            "desconto_folha": False,
            "atrasada": atrasada,
            "dias_atraso": dias_atraso,
            "sistema": "SEM_JUROS",
            "amortizacao_sac": 0.0,
        })

    return {
        "cartoes": cartoes_out,
        "emprestimos": emprestimos_out,
        "pessoas": pessoas_out,
        "normalizadas": normalizadas,
    }


def _renda_e_fixas_mensais(cur: Any) -> tuple[float, float]:
    """Ler renda mensal e contas fixas/assinaturas mensais cadastradas em ``subscriptions``."""
    cur.execute(
        """
        SELECT kind, ciclo, valor
          FROM subscriptions
         WHERE status = 'ativa' AND COALESCE(deleted, FALSE) = FALSE
        """
    )
    renda = fixas = 0.0
    for r in cur.fetchall():
        divisor = 12.0 if r["ciclo"] == "anual" else (3.0 if r["ciclo"] == "trimestral" else 1.0)
        val = float(r["valor"] or 0.0) / divisor
        if r["kind"] == "renda":
            renda += val
        else:
            fixas += val
    return _moeda(renda), _moeda(fixas)


def _estimar_gasto_dia_a_dia(cur: Any, today: date) -> tuple[float | None, int]:
    """Estimar gasto mensal do dia a dia pela média dos últimos 3 meses fechados (FR-067).

    Considera despesas comuns (exclui contas fixas, assinaturas e parcelas de empréstimo/pessoa).

    Returns:
        ``(media_mensal ou None se sem histórico, quantidade_de_meses_usados)``.
    """
    ini_y, ini_m = _add_months(today.year, today.month, -3)
    fim_y, fim_m = _add_months(today.year, today.month, -1)
    inicio = date(ini_y, ini_m, 1)
    fim = date(fim_y, fim_m, monthrange(fim_y, fim_m)[1])
    cur.execute(
        """
        SELECT TO_CHAR(data, 'YYYY-MM') AS mes, SUM(valor) AS total
          FROM transactions
         WHERE deleted = FALSE AND tipo = 'Despesa'
           AND subscription_id IS NULL
           AND loan_id IS NULL
           AND personal_loan_id IS NULL
           AND COALESCE(source, '') <> 'parcelamento_fatura'
           AND name NOT LIKE 'Saldo inicial — %%'
           AND data BETWEEN %s AND %s
         GROUP BY 1
         HAVING SUM(valor) > 0
        """,
        (inicio, fim),
    )
    rows = cur.fetchall()
    if not rows:
        return None, 0
    media = sum(float(r["total"]) for r in rows) / len(rows)
    return _moeda(media), len(rows)


# ─── Integração com o plano do mês (`tools_plan.get_month_plan`) ─────────────

def debt_plan_month_effect(
    year: int,
    month: int,
    today: date,
    since: date | None = None,
    estimativa: bool = False,
) -> dict:
    """Calcular o impacto das dívidas e do plano de quitação no plano do mês (FR-050, FR-055, FR-066, FR-071).

    Chamada por ``tools_plan.get_month_plan``. Garante:
      * Parcela de empréstimo não paga no mês entra em ``emprestimos_pendentes`` e ``a_pagar``.
      * Empréstimo com ``desconto_folha=TRUE`` entra em ``desconto_folha`` (abate da renda) e nunca em ``a_pagar``.
      * Dívida com pessoa agendada entra em ``emprestimos_pendentes`` e ``a_pagar``.
      * Pagar parcela de empréstimo (Despesa) solta a reserva -> delta R$ 0 no "livre".
      * Pagar parte do mês do cartão congelado (Transferência) mantém a reserva -> delta R$ 0 no "livre".
      * Saldo total nunca sai do "livre".

    Args:
        year: Ano do plano.
        month: Mês do plano (1 a 12).
        today: Data atual em America/Sao_Paulo.
        since: Data de "Recomeçar de hoje", se houver.
        estimativa: True no mês de começo/recomeço depois do dia 1.

    Returns:
        Dicionário com ``emprestimos_pendentes``, ``desconto_folha``, ``dividas_plano_mes``,
        ``a_pagar``, ``tem_divida_atrasada``, ``tem_parcela_divida_mes``.
    """
    ensure_schema()
    is_current = (year, month) == (today.year, today.month)
    is_future = (year, month) > (today.year, today.month)
    if not is_current and not is_future:
        return {
            "emprestimos_pendentes": 0.0,
            "desconto_folha": 0.0,
            "dividas_plano_mes": 0.0,
            "a_pagar": [],
            "tem_divida_atrasada": False,
            "tem_parcela_divida_mes": False,
        }

    mes_key = f"{year}-{month:02d}"
    horizonte = today + timedelta(days=_A_PAGAR_DIAS)
    emprestimos_pendentes = 0.0
    desconto_folha_total = 0.0
    dividas_plano_mes = 0.0
    a_pagar: list[dict] = []
    tem_atrasada = False
    tem_parcela_mes = False

    with cursor_dict() as cur:
        plano = _ler_plano(cur)
        mes_state = _ler_mes(cur, mes_key)
        cartao_pagos, emp_extra_pagos, pessoa_pagos = _pagos_mes_por_tipo(mes_state["pagamentos"])

        # 1) Empréstimos ativos (FR-050)
        cur.execute(
            """
            SELECT id, name, tipo, sistema_amortizacao, valor_original, taxa_juros_mensal,
                   num_parcelas_total, parcelas_pagas, valor_parcela,
                   COALESCE(amortizacao_extra, 0) AS amortizacao_extra,
                   primeiro_vencimento, desconto_folha, status
              FROM loans
             WHERE status = 'ativo' AND COALESCE(deleted, FALSE) = FALSE
            """
        )
        loans = cur.fetchall()
        cur.execute(
            """
            SELECT loan_id, COALESCE(loan_due, data) AS ref_data, loan_due
              FROM transactions
             WHERE deleted = FALSE AND loan_id IS NOT NULL
            """
        )
        paid_months_loan: dict[str, set[tuple[int, int]]] = {}
        paid_dues_loan: dict[str, set[date]] = {}
        for r in cur.fetchall():
            d = r["ref_data"]
            if d:
                paid_months_loan.setdefault(r["loan_id"], set()).add((d.year, d.month))
            if r["loan_due"]:
                paid_dues_loan.setdefault(r["loan_id"], set()).add(r["loan_due"])

        for l in loans:
            saldo = loan_balance_value(l)
            if saldo <= 0.01:
                continue
            achado = loan_due_for_month(l, year, month)
            if achado is None:
                continue
            idx, due = achado
            k = int(l.get("parcelas_pagas") or 0)
            ja_paga_tx = (year, month) in paid_months_loan.get(l["id"], set())
            ja_paga = ja_paga_tx or idx < k
            if estimativa and since and due < since:
                continue
            pmt = loan_installment_value(l)
            if pmt <= 0:
                continue
            tem_parcela_mes = True
            if ja_paga:
                continue
            if l.get("desconto_folha"):
                # Desconto em folha abate direto da renda e não entra em "A pagar".
                desconto_folha_total += pmt
                continue
            emprestimos_pendentes += pmt
            atrasada = is_current and due < today
            if atrasada:
                tem_atrasada = True
            if is_current and (atrasada or due <= horizonte):
                a_pagar.append({
                    "kind": "emprestimo",
                    "id": l["id"],
                    "name": l["name"],
                    "valor": pmt,
                    "due": due.isoformat(),
                    "status": "atrasada" if atrasada else "pendente",
                    "parcela_numero": idx + 1,
                    "num_parcelas": int(l.get("num_parcelas_total") or 0),
                })

        # 2) Dívidas com pessoas com agenda (FR-055)
        cur.execute(
            """
            SELECT id, direction, person_name, total_amount, installments,
                   paid_installments, next_due_day, due_date, monthly_amount,
                   COALESCE(paid_amount, 0) AS paid_amount, COALESCE(status, 'ativo') AS status
              FROM personal_loans
             WHERE deleted = FALSE AND direction = 'borrowed' AND COALESCE(status, 'ativo') = 'ativo'
            """
        )
        pessoas = cur.fetchall()
        cur.execute(
            """
            SELECT personal_loan_id, COALESCE(personal_loan_due, data) AS ref_data
              FROM transactions
             WHERE deleted = FALSE AND personal_loan_id IS NOT NULL
            """
        )
        paid_months_pessoa: dict[str, set[tuple[int, int]]] = {}
        for r in cur.fetchall():
            if r["ref_data"]:
                paid_months_pessoa.setdefault(r["personal_loan_id"], set()).add((r["ref_data"].year, r["ref_data"].month))

        for p in pessoas:
            if not personal_loan_has_schedule(p) or personal_loan_remaining(p) <= 0.01:
                continue
            due = personal_loan_due_for_month(p, year, month)
            atrasada_unica = bool(
                is_current and due is None and p.get("due_date") and p["due_date"] < today
                and int(p.get("installments") or 1) == 1 and p.get("monthly_amount") is None
            )
            if atrasada_unica:
                due = p["due_date"]
            if due is None or (estimativa and since and due < since):
                continue
            pmt = personal_loan_monthly_value(p)
            if pmt <= 0:
                continue
            tem_parcela_mes = True
            # Se já foi paga neste mês com Despesa: já está no gasto; reserva solta.
            if (year, month) in paid_months_pessoa.get(p["id"], set()):
                continue
            # Se já foi paga neste mês SEM Despesa: mantém a reserva em dividas_plano_mes (delta R$ 0).
            if p["id"] in pessoa_pagos:
                continue
            emprestimos_pendentes += pmt
            atrasada = is_current and due < today
            if atrasada:
                tem_atrasada = True
            if is_current and (atrasada or due <= horizonte):
                a_pagar.append({
                    "kind": "pessoa",
                    "id": p["id"],
                    "name": p["person_name"],
                    "valor": pmt,
                    "due": due.isoformat(),
                    "status": "atrasada" if atrasada else "pendente",
                })

        # Mantém reservado qualquer pagamento de pessoa feito no mês sem Despesa (delta R$ 0 no livre).
        for info in pessoa_pagos.values():
            dividas_plano_mes += float(info["sem_despesa"])

        # 3) Plano de quitação ativo (FR-066 / FR-071 / SC-016)
        if plano.get("ativo"):
            coletado = _coletar_dividas(cur, today, plano)
            if any(c["atrasada"] for c in coletado["cartoes"]):
                tem_atrasada = True
            # Reconstrói os saldos do início do mês para a parte do mês ser estável antes e depois de pagar.
            norm_inicio: list[dict] = []
            for d in coletado["normalizadas"]:
                extra_ja_pago = (
                    cartao_pagos.get(d["id"], 0.0)
                    if d["tipo"] == "cartao"
                    else (emp_extra_pagos.get(d["id"], 0.0) if d["tipo"] == "emprestimo" else 0.0)
                )
                norm_inicio.append({**d, "saldo": _moeda(d["saldo"] + extra_ja_pago)})
            # Se um cartão congelado zerou NESTE mês, ele ainda teve reserva neste mês (transferência).
            congelados = plano.get("cartoes_congelados") or {}
            ids_presentes = {d["id"] for d in norm_inicio if d["tipo"] == "cartao"}
            for cid, pago_c in cartao_pagos.items():
                if cid not in ids_presentes and pago_c > 0:
                    info_c = congelados.get(cid) or {}
                    norm_inicio.append({
                        "id": cid, "tipo": "cartao", "subtipo": "cartao", "name": info_c.get("name", "Cartão"),
                        "saldo": _moeda(pago_c), "parcela_minima": 0.0,
                        "taxa_juros_mensal": float(info_c.get("taxa_juros_mensal") or TAXA_ROTATIVO_MEDIA_BCB),
                        "recebe_extra": True, "desconto_folha": False, "atrasada": False, "dias_atraso": 0,
                        "sistema": "ROTATIVO", "amortizacao_sac": 0.0,
                    })

            if norm_inicio:
                apenas_minimo = mes_state["modo"] == "minimo"
                sim = simular_quitacao(
                    norm_inicio,
                    extra_mensal=float(plano.get("extra_mensal") or 0.0),
                    ordem=plano.get("ordem") or ORDEM_PADRAO,
                    hoje=today,
                    apenas_minimo_mes_atual=apenas_minimo,
                )
                # Cartão: parte do mês segue reservada mesmo depois da transferência (FR-071).
                pago_cartoes_total = sum(cartao_pagos.values())
                reserva_cartoes = max(sim["parte_mes_cartoes"], pago_cartoes_total)
                # Empréstimo extra: vira Despesa ao pagar, então a reserva é solta na mesma medida (SC-016).
                pago_emp_extra_total = sum(emp_extra_pagos.values())
                reserva_emp_extra = max(sim["parte_mes_emprestimos_extra"] - pago_emp_extra_total, 0.0)
                # Extra em pessoas sem Despesa também reserva até pagar.
                reserva_pes_extra = sim["parte_mes_pessoas_extra"]
                dividas_plano_mes += reserva_cartoes + reserva_emp_extra + reserva_pes_extra
                if (reserva_cartoes + reserva_emp_extra + reserva_pes_extra) > 0:
                    tem_parcela_mes = True
        else:
            # Mesmo sem plano salvo, verifica se há fatura atrasada para o atalho no Início (FR-059).
            cur.execute("SELECT id FROM credit_cards WHERE status = 'ativo'")
            for c in cur.fetchall():
                inv_res = get_card_invoices(c["id"], months=0)
                if inv_res.get("status") == "ok" and any(
                    i["status"] == "atrasada" and i["restante"] > 0 for i in inv_res["invoices"]
                ):
                    tem_atrasada = True
                    break

    return {
        "emprestimos_pendentes": _moeda(emprestimos_pendentes),
        "desconto_folha": _moeda(desconto_folha_total),
        "dividas_plano_mes": _moeda(dividas_plano_mes),
        "a_pagar": a_pagar,
        "tem_divida_atrasada": tem_atrasada,
        "tem_parcela_divida_mes": tem_parcela_mes,
    }


# ─── Tools públicas (API + Chat/MCP) ─────────────────────────────────────────

@com_banco
def get_debts_overview() -> dict:
    """Visão única "Minhas dívidas": cartões, empréstimos e dívidas com pessoas (FR-052, SC-013).

    Mostra no topo o total devido, quanto sai por mês e em que data tudo acaba no ritmo atual,
    além de cada dívida com saldo, valor mensal, término, atraso e estimativa de custo do atraso.

    Returns:
        Dicionário com resumo do topo, listas ``dividas``, ``cartoes``, ``emprestimos``,
        ``pessoas``, resumo do ``plano_ativo`` (se houver) e ``defaults_config``.
    """
    today = _today_date()
    mes_key = _mes_str(today)
    with cursor_dict() as cur:
        plano = _ler_plano(cur)
        mes_state = _ler_mes(cur, mes_key)
        coletado = _coletar_dividas(cur, today, plano)

    cartoes = coletado["cartoes"]
    emprestimos = coletado["emprestimos"]
    pessoas = coletado["pessoas"]
    norm = coletado["normalizadas"]

    total_devido = _moeda(
        sum(c["saldo"] for c in cartoes)
        + sum(e["saldo"] for e in emprestimos)
        + sum(p["saldo"] for p in pessoas)
    )
    total_desconto_folha = _moeda(sum(e["valor_por_mes"] for e in emprestimos if e["desconto_folha"]))
    total_parcelas_manuais = _moeda(
        sum(e["valor_por_mes"] for e in emprestimos if not e["desconto_folha"])
        + sum(p["valor_por_mes"] for p in pessoas if p["tem_agenda"])
    )
    extra_ativo = float(plano["extra_mensal"] or 0.0) if plano.get("ativo") else 0.0
    apenas_minimo = mes_state["modo"] == "minimo"

    sim_atual = simular_quitacao(
        norm,
        extra_mensal=extra_ativo,
        ordem=plano.get("ordem") or ORDEM_PADRAO,
        hoje=today,
        apenas_minimo_mes_atual=apenas_minimo,
    )

    total_por_mes_sem_folha = _moeda(
        sim_atual["parte_mes_total"]
        if plano.get("ativo")
        else total_parcelas_manuais + sum(c["valor_por_mes"] for c in cartoes)
    )
    total_por_mes = _moeda(total_por_mes_sem_folha + total_desconto_folha)

    atrasadas = [d for d in (*cartoes, *emprestimos, *pessoas) if d["atrasada"]]
    custo_atraso_mensal = _moeda(sum(
        float(c["custo_atraso"]["custo_por_mes"]) for c in cartoes if c.get("custo_atraso")
    ))

    # Quanto já diminuiu desde o início do plano ativo (FR-073).
    plano_resumo = None
    if plano.get("ativo"):
        inicial = float(plano.get("divida_inicial_total") or 0.0)
        diminuiu = _moeda(max(inicial - total_devido, 0.0))
        plano_resumo = {
            "ativo": True,
            "ordem": plano["ordem"],
            "ritmo": plano["ritmo"],
            "extra_mensal": _moeda(extra_ativo),
            "parte_mes": sim_atual["parte_mes_total"],
            "modo_mes_atual": mes_state["modo"],
            "divida_inicial_total": _moeda(inicial),
            "quanto_ja_diminuiu": diminuiu,
            "proximo_marco": sim_atual["proximo_marco"],
            "proxima_divida": sim_atual["proxima_divida"],
            "data_termino": sim_atual["data_termino"],
            "meses_total": sim_atual["meses_total"],
            "origem_perguntada": bool(plano.get("origem_perguntada")),
            "perguntar_origem": not bool(plano.get("origem_perguntada")),
            "started_at": plano["started_at"].isoformat() if plano.get("started_at") else None,
        }

    # Lista unificada com data de término por dívida vinda da simulação quando disponível.
    termino_por_id = {(c["tipo"], c["id"]): c for c in sim_atual["cronograma_dividas"]}
    dividas_unificadas: list[dict] = []
    for lista in (cartoes, emprestimos, pessoas):
        for item in lista:
            sim_item = termino_por_id.get((item["tipo"], item["id"]))
            dividas_unificadas.append({
                **item,
                "data_termino_plano": sim_item["data_termino"] if sim_item else item.get("data_termino"),
            })

    return {
        "status": "ok",
        "total_devido": total_devido,
        "total_por_mes": total_por_mes,
        "total_por_mes_sem_folha": total_por_mes_sem_folha,
        "total_desconto_folha": total_desconto_folha,
        "meses_ritmo_atual": sim_atual["meses_total"],
        "data_termino_ritmo_atual": sim_atual["data_termino"],
        "cobre_juros_ritmo_atual": sim_atual["cobre_juros"],
        "tem_atrasada": bool(atrasadas),
        "atrasadas_count": len(atrasadas),
        "custo_atraso_mensal_estimado": custo_atraso_mensal,
        "proximo_marco": sim_atual["proximo_marco"],
        "plano_ativo": plano_resumo,
        "cartoes": cartoes,
        "emprestimos": emprestimos,
        "pessoas": pessoas,
        "dividas": dividas_unificadas,
        "defaults_config": {
            "folga_pct": DEFAULT_FOLGA_PCT,
            "ritmos_pct": RITMOS_PCT,
            "ritmo_padrao": RITMO_PADRAO,
            "ordem_padrao": ORDEM_PADRAO,
            "taxa_rotativo_media_bcb": TAXA_ROTATIVO_MEDIA_BCB,
        },
    }


@com_banco
def simulate_debt_plan(
    ordem: str = "",
    gasto_dia_a_dia: float | None = None,
    folga: float | None = None,
    renda: float | None = None,
    contas_fixas: float | None = None,
    extra_mensal: float | None = None,
) -> dict:
    """Simular o plano de quitação com os 3 ritmos (Leve, Equilibrado, Rápido) e duas ordens.

    Calcula quanto cabe no mês (FR-067), nunca oferece ritmo que não cubra juros (FR-068),
    compara "mais cara primeiro" com "menor primeiro" (FR-056/FR-069) e recomenda
    renegociação quando a dívida é cara ou não cabe (FR-070).

    Args:
        ordem: ``"mais_cara"`` (padrão) ou ``"menor_primeiro"`` (vazio = ordem salva ou padrão).
        gasto_dia_a_dia: Valor mensal de gastos do dia a dia; se omitido, usa histórico ou pede.
        folga: Folga mensal em reais; se omitido, usa a salva ou 10% da renda.
        renda: Sobrepõe a renda cadastrada (opcional, para simular cenários).
        contas_fixas: Sobrepõe as contas fixas cadastradas (opcional).
        extra_mensal: Simulação adicional para um valor extra específico (opcional).

    Returns:
        Dicionário com ``capacidade``, ``precisa_gasto_dia_a_dia``, ``ritmos``, ``ritmo_marcado``,
        ``minimo_para_cair``, ``renegociar_recomendado``, ``valor_possivel_oferecer``,
        ``comparacao_ordens``, ``personalizado`` (se pedido) e ``plano_salvo``.
    """
    today = _today_date()
    mes_key = _mes_str(today)
    with cursor_dict() as cur:
        plano = _ler_plano(cur)
        mes_state = _ler_mes(cur, mes_key)
        coletado = _coletar_dividas(cur, today, plano)
        renda_cad, fixas_cad = _renda_e_fixas_mensais(cur)
        media_hist, meses_hist = _estimar_gasto_dia_a_dia(cur, today)

    ordem_eff = ordem or (plano["ordem"] if plano.get("ativo") else ORDEM_PADRAO)
    if ordem_eff not in ORDENS_VALIDAS:
        return erro("invalid", "ordem deve ser 'mais_cara' ou 'menor_primeiro'")

    # Desconto em folha já sai da renda líquida disponível.
    desconto_folha = sum(e["valor_por_mes"] for e in coletado["emprestimos"] if e["desconto_folha"])
    parcelas_obrig = (
        sum(e["valor_por_mes"] for e in coletado["emprestimos"] if not e["desconto_folha"])
        + sum(p["valor_por_mes"] for p in coletado["pessoas"] if p["tem_agenda"])
    )

    renda_eff = max((float(renda) if renda is not None else renda_cad) - desconto_folha, 0.0)
    fixas_eff = float(contas_fixas) if contas_fixas is not None else fixas_cad

    # Gasto do dia a dia: argumento > salvo no plano > histórico dos últimos 3 meses > perguntar (FR-067).
    if gasto_dia_a_dia is not None:
        gasto_dia_eff = max(float(gasto_dia_a_dia), 0.0)
        gasto_dia_origem = "informado"
        precisa_perguntar = False
    elif plano.get("gasto_dia_a_dia") is not None:
        gasto_dia_eff = max(float(plano["gasto_dia_a_dia"]), 0.0)
        gasto_dia_origem = "plano"
        precisa_perguntar = False
    elif media_hist is not None:
        gasto_dia_eff = media_hist
        gasto_dia_origem = "historico"
        precisa_perguntar = False
    else:
        gasto_dia_eff = 0.0
        gasto_dia_origem = "sem_historico"
        precisa_perguntar = True

    folga_eff = (
        float(folga)
        if folga is not None
        else (float(plano["folga_mensal"]) if plano.get("folga_mensal") is not None else None)
    )

    capacidade = calcular_o_que_cabe(
        renda=renda_eff,
        contas_fixas=fixas_eff,
        parcelas_obrigatorias=parcelas_obrig,
        gasto_dia_a_dia=gasto_dia_eff,
        folga=folga_eff,
        folga_pct=DEFAULT_FOLGA_PCT,
    )
    ritmos_info = montar_ritmos(
        dividas=coletado["normalizadas"],
        capacidade=capacidade,
        ordem=ordem_eff,
        hoje=today,
        ritmos_pct=RITMOS_PCT,
        ritmo_padrao=plano["ritmo"] if (plano.get("ativo") and plano["ritmo"] in RITMOS_PCT) else RITMO_PADRAO,
        apenas_minimo_mes_atual=mes_state["modo"] == "minimo",
    )

    personalizado = None
    if extra_mensal is not None:
        personalizado = simular_quitacao(
            coletado["normalizadas"],
            extra_mensal=max(float(extra_mensal), 0.0),
            ordem=ordem_eff,
            hoje=today,
            apenas_minimo_mes_atual=mes_state["modo"] == "minimo",
        )

    total_atual = _moeda(sum(d["saldo"] for d in coletado["normalizadas"]))
    quanto_ja_diminuiu = (
        _moeda(max(float(plano.get("divida_inicial_total") or 0.0) - total_atual, 0.0))
        if plano.get("ativo") else 0.0
    )

    return {
        "status": "ok",
        "capacidade": capacidade,
        "gasto_dia_a_dia_origem": gasto_dia_origem,
        "meses_historico": meses_hist,
        "precisa_gasto_dia_a_dia": precisa_perguntar,
        "modo_mes_atual": mes_state["modo"],
        "quanto_ja_diminuiu": quanto_ja_diminuiu,
        "perguntar_origem": not bool(plano.get("origem_perguntada")),
        **ritmos_info,
        "personalizado": personalizado,
        "plano_salvo": {
            "ativo": bool(plano.get("ativo")),
            "ordem": plano["ordem"],
            "ritmo": plano["ritmo"],
            "extra_mensal": _moeda(plano["extra_mensal"] or 0.0),
            "folga_mensal": _moeda(plano["folga_mensal"]) if plano.get("folga_mensal") is not None else None,
            "gasto_dia_a_dia": _moeda(plano["gasto_dia_a_dia"]) if plano.get("gasto_dia_a_dia") is not None else None,
        },
    }


@com_banco
def save_debt_plan(
    ritmo: str = RITMO_PADRAO,
    ordem: str = ORDEM_PADRAO,
    extra_mensal: float | None = None,
    folga_mensal: float | None = None,
    gasto_dia_a_dia: float | None = None,
    origem_nota: str | None = None,
    marcar_origem_perguntada: bool = False,
) -> dict:
    """Salvar ou atualizar o plano de quitação de dívidas, congelando a dívida atual dos cartões.

    Congela a dívida anterior de cada cartão no início do plano (FR-071), valida que o ritmo
    escolhido cobre os juros (FR-068) e guarda o estado anterior em ``nami_undo`` (FR-077).

    Args:
        ritmo: ``"leve"``, ``"equilibrado"``, ``"rapido"`` ou ``"personalizado"``.
        ordem: ``"mais_cara"`` (padrão) ou ``"menor_primeiro"``.
        extra_mensal: Valor extra mensal (obrigatório para ``"personalizado"``; nos 3 ritmos,
            calculado automaticamente pelo que cabe).
        folga_mensal: Folga mensal em reais (None = usa padrão de 10% da renda).
        gasto_dia_a_dia: Gasto mensal do dia a dia (opcional; salva quando informado).
        origem_nota: Resposta opcional do dono sobre o que levou à dívida (FR-074).
        marcar_origem_perguntada: Se True, registra que a pergunta da FR-074 já foi feita.

    Returns:
        ``{"status": "ok", "undo_token", "plano", "simulacao"}`` ou erro.
    """
    if ordem not in ORDENS_VALIDAS:
        return erro("invalid", "ordem deve ser 'mais_cara' ou 'menor_primeiro'")
    if ritmo not in (*RITMOS_PCT, "personalizado"):
        return erro("invalid", "ritmo deve ser 'leve', 'equilibrado', 'rapido' ou 'personalizado'")
    if folga_mensal is not None and float(folga_mensal) < 0:
        return erro("invalid", "folga_mensal não pode ser negativa")
    if gasto_dia_a_dia is not None and float(gasto_dia_a_dia) < 0:
        return erro("invalid", "gasto_dia_a_dia não pode ser negativo")

    today = _today_date()
    with cursor_dict() as cur:
        cur.execute("INSERT INTO nami_debt_plan (id) VALUES (1) ON CONFLICT DO NOTHING")
        cur.execute("SELECT * FROM nami_debt_plan WHERE id = 1 FOR UPDATE")
        antes = dict(cur.fetchone())

        coletado = _coletar_dividas(cur, today, antes if antes.get("ativo") else None)
        norm = coletado["normalizadas"]
        if not norm:
            return erro("invalid", "Não há dívidas ativas para montar um plano agora.")

        renda_cad, fixas_cad = _renda_e_fixas_mensais(cur)
        media_hist, _ = _estimar_gasto_dia_a_dia(cur, today)
        desconto_folha = sum(e["valor_por_mes"] for e in coletado["emprestimos"] if e["desconto_folha"])
        parcelas_obrig = (
            sum(e["valor_por_mes"] for e in coletado["emprestimos"] if not e["desconto_folha"])
            + sum(p["valor_por_mes"] for p in coletado["pessoas"] if p["tem_agenda"])
        )

        gasto_dia_novo = (
            round(float(gasto_dia_a_dia), 2)
            if gasto_dia_a_dia is not None
            else (float(antes["gasto_dia_a_dia"]) if antes.get("gasto_dia_a_dia") is not None else media_hist)
        )
        folga_nova = (
            round(float(folga_mensal), 2)
            if folga_mensal is not None
            else (float(antes["folga_mensal"]) if antes.get("folga_mensal") is not None else None)
        )
        capacidade = calcular_o_que_cabe(
            renda=max(renda_cad - desconto_folha, 0.0),
            contas_fixas=fixas_cad,
            parcelas_obrigatorias=parcelas_obrig,
            gasto_dia_a_dia=gasto_dia_novo or 0.0,
            folga=folga_nova,
            folga_pct=DEFAULT_FOLGA_PCT,
        )

        if ritmo == "personalizado":
            if extra_mensal is None or float(extra_mensal) < 0:
                return erro("invalid", "Informe extra_mensal (>= 0) para o ritmo personalizado.")
            extra_escolhido = _moeda(float(extra_mensal))
        else:
            extra_escolhido = _moeda(capacidade["cabe_extra_positivo"] * RITMOS_PCT[ritmo])

        sim = simular_quitacao(norm, extra_mensal=extra_escolhido, ordem=ordem, hoje=today)
        if not sim["cobre_juros"] or not sim["quitavel"]:
            minimo = minimo_para_dividas_cairem(norm)
            return erro(
                "invalid",
                f"Esse valor não cobre os juros das dívidas. O mínimo para a dívida cair é R$ {minimo:.2f}/mês; "
                "se não couber hoje, vale renegociar antes de travar o plano.",
            )

        # Congela os cartões no início do plano (FR-071); se o plano já estava ativo, preserva o congelado.
        congelados = dict(antes.get("cartoes_congelados") or {}) if antes.get("ativo") else {}
        for c in coletado["cartoes"]:
            if c["id"] not in congelados and c["saldo_divida_atual"] > 0.01:
                congelados[c["id"]] = {
                    "name": c["name"],
                    "saldo_inicial": _moeda(c["saldo_divida_atual"]),
                    "saldo_atual": _moeda(c["saldo_divida_atual"]),
                    "taxa_juros_mensal": c["taxa_juros_mensal"],
                }

        divida_inicial = (
            float(antes["divida_inicial_total"])
            if antes.get("ativo") and float(antes.get("divida_inicial_total") or 0.0) > 0
            else _moeda(sum(d["saldo"] for d in norm))
        )
        started_at = antes["started_at"] if antes.get("ativo") and antes.get("started_at") else today
        origem_perg = bool(antes.get("origem_perguntada")) or bool(marcar_origem_perguntada) or (origem_nota is not None)
        origem_txt = origem_nota if origem_nota is not None else antes.get("origem_nota")

        cur.execute(
            """
            UPDATE nami_debt_plan
               SET ativo = TRUE,
                   ordem = %s,
                   ritmo = %s,
                   extra_mensal = %s,
                   folga_mensal = %s,
                   gasto_dia_a_dia = %s,
                   divida_inicial_total = %s,
                   cartoes_congelados = %s,
                   origem_perguntada = %s,
                   origem_nota = %s,
                   started_at = %s,
                   updated_at = clock_timestamp()
             WHERE id = 1
            """,
            (
                ordem, ritmo, extra_escolhido, folga_nova, gasto_dia_novo,
                divida_inicial, psycopg2.extras.Json(congelados),
                origem_perg, origem_txt, started_at,
            ),
        )

        undo_token = str(uuid.uuid4())
        snapshot_antes = {
            "ativo": bool(antes["ativo"]),
            "ordem": antes["ordem"],
            "ritmo": antes["ritmo"],
            "extra_mensal": float(antes["extra_mensal"] or 0.0),
            "folga_mensal": float(antes["folga_mensal"]) if antes["folga_mensal"] is not None else None,
            "gasto_dia_a_dia": float(antes["gasto_dia_a_dia"]) if antes["gasto_dia_a_dia"] is not None else None,
            "divida_inicial_total": float(antes["divida_inicial_total"] or 0.0),
            "cartoes_congelados": antes["cartoes_congelados"] or {},
            "origem_perguntada": bool(antes["origem_perguntada"]),
            "origem_nota": antes["origem_nota"],
            "started_at": antes["started_at"].isoformat() if antes["started_at"] else None,
        }
        cur.execute(
            "INSERT INTO nami_undo (token, action, payload) VALUES (%s, 'debt_plan', %s)",
            (undo_token, psycopg2.extras.Json({"antes": snapshot_antes})),
        )

    return {
        "status": "ok",
        "undo_token": undo_token,
        "plano": {
            "ativo": True,
            "ordem": ordem,
            "ritmo": ritmo,
            "extra_mensal": extra_escolhido,
            "folga_mensal": folga_nova,
            "gasto_dia_a_dia": gasto_dia_novo,
            "divida_inicial_total": divida_inicial,
            "cartoes_congelados": congelados,
            "started_at": started_at.isoformat(),
        },
        "simulacao": sim,
    }


@com_banco
def set_debt_plan_month_mode(modo: str = "minimo", month: str = "") -> dict:
    """Alternar um mês entre "só o mínimo" (cenário 13) e o ritmo normal, sem culpa.

    Recalcula a nova data de término sem falar em atraso no plano e devolve ``undo_token``.

    Args:
        modo: ``"minimo"`` ("Este mês só o mínimo") ou ``"normal"``.
        month: Mês ``AAAA-MM`` (vazio = mês corrente em America/Sao_Paulo).

    Returns:
        ``{"status": "ok", "month", "modo", "undo_token", "data_termino", "proximo_marco", "message"}``.
    """
    if modo not in ("minimo", "normal"):
        return erro("invalid", "modo deve ser 'minimo' ou 'normal'")
    today = _today_date()
    mes_key = month or _mes_str(today)
    if len(mes_key) != 7 or mes_key[4] != "-":
        return erro("invalid", "month deve estar no formato AAAA-MM")

    with cursor_dict() as cur:
        plano = _ler_plano(cur)
        cur.execute(
            "SELECT month, modo, pagamentos FROM nami_debt_plan_months WHERE month = %s FOR UPDATE",
            (mes_key,),
        )
        existente = cur.fetchone()
        antes = (
            {"existed": True, "modo": existente["modo"]}
            if existente
            else {"existed": False, "modo": "normal"}
        )
        cur.execute(
            """
            INSERT INTO nami_debt_plan_months (month, modo, pagamentos)
            VALUES (%s, %s, '[]'::jsonb)
            ON CONFLICT (month) DO UPDATE SET modo = EXCLUDED.modo, updated_at = clock_timestamp()
            """,
            (mes_key, modo),
        )
        undo_token = str(uuid.uuid4())
        cur.execute(
            "INSERT INTO nami_undo (token, action, payload) VALUES (%s, 'debt_month_mode', %s)",
            (undo_token, psycopg2.extras.Json({"month": mes_key, "antes": antes})),
        )
        coletado = _coletar_dividas(cur, today, plano)

    sim = simular_quitacao(
        coletado["normalizadas"],
        extra_mensal=float(plano.get("extra_mensal") or 0.0),
        ordem=plano.get("ordem") or ORDEM_PADRAO,
        hoje=today,
        apenas_minimo_mes_atual=(modo == "minimo"),
    )
    msg = (
        "Combinado: este mês fica só no mínimo, sem aperto. A previsão foi ajustada com calma."
        if modo == "minimo"
        else "Ritmo normal retomado para este mês."
    )
    return {
        "status": "ok",
        "month": mes_key,
        "modo": modo,
        "undo_token": undo_token,
        "meses_total": sim["meses_total"],
        "data_termino": sim["data_termino"],
        "proximo_marco": sim["proximo_marco"],
        "message": msg,
    }


@com_banco
def pay_debt_plan_part(
    tipo: str,
    debt_id: str,
    valor: float | None = None,
    data: str = "",
    from_account: str = "",
    lanca_despesa: bool = False,
) -> dict:
    """Registrar o pagamento da parte do mês de uma dívida (delta R$ 0 no "livre", com Desfazer).

    Tipos suportados:
      * ``"cartao"``: transfere da conta para o cartão (FR-071), abate da dívida congelada do
        plano e mantém a reserva do mês (delta R$ 0).
      * ``"emprestimo"``: paga a parcela normal do mês (Despesa ligada ao empréstimo, solta a
        reserva -> delta R$ 0).
      * ``"emprestimo_extra"``: amortização extra do plano (Despesa ligada ao empréstimo,
        abate do saldo via ``amortizacao_extra`` e solta a reserva extra -> delta R$ 0).
      * ``"pessoa"``: paga a parte combinada com a pessoa (com ou sem Despesa -> delta R$ 0).

    Ao zerar uma dívida, devolve comemoração e propõe passar o valor para a próxima (FR-057).

    Args:
        tipo: ``"cartao"`` | ``"emprestimo"`` | ``"emprestimo_extra"`` | ``"pessoa"``.
        debt_id: ID do cartão, empréstimo ou empréstimo pessoal.
        valor: Valor em reais (obrigatório para ``"cartao"`` e ``"emprestimo_extra"``; opcional nos demais).
        data: Data do pagamento ``AAAA-MM-DD`` (vazio = hoje em São Paulo).
        from_account: Conta de origem (opcional; usa a vinculada ao cartão/empréstimo).
        lanca_despesa: Só para ``"pessoa"`` — se True, lança Despesa na conta.

    Returns:
        Dicionário com ``status``, ``undo_token``, ``saldo_restante``, ``quitou``,
        ``celebracao`` e ``proxima_divida``.
    """
    if tipo not in ("cartao", "emprestimo", "emprestimo_extra", "pessoa"):
        return erro("invalid", "tipo deve ser 'cartao', 'emprestimo', 'emprestimo_extra' ou 'pessoa'")

    today = _today_date()
    pay_date_str = data or _today()
    try:
        pay_date = date.fromisoformat(pay_date_str)
    except ValueError:
        return erro("invalid", "data deve estar no formato AAAA-MM-DD")
    mes_key = _mes_str(pay_date)

    with cursor_dict() as cur:
        if tipo == "emprestimo":
            res = register_loan_payment_on_cursor(cur, loan_id=debt_id, data=pay_date_str, valor=valor, source="plano_dividas")
            if res.get("status") != "ok":
                return res
            # Se quitou, sugere a próxima dívida da fila (efeito bola de neve, FR-057).
            if res.get("quitou"):
                plano = _ler_plano(cur)
                coletado = _coletar_dividas(cur, today, plano)
                sim = simular_quitacao(
                    coletado["normalizadas"], float(plano.get("extra_mensal") or 0.0),
                    plano.get("ordem") or ORDEM_PADRAO, today,
                )
                prox = sim["proxima_divida"]
                res["proxima_divida"] = prox
                res["celebracao"] = mensagem_celebracao_quitacao(
                    res["message"].split("'")[1] if "'" in res["message"] else "Empréstimo",
                    float(valor or 0.0),
                    prox,
                )
            _touch_calendar()
            return res

        if tipo == "pessoa":
            res = register_personal_loan_payment_on_cursor(
                cur, id=debt_id, valor=valor, data=pay_date_str, lanca_despesa=lanca_despesa, conta=from_account,
            )
            if res.get("status") != "ok":
                return res
            if res.get("quitou"):
                plano = _ler_plano(cur)
                coletado = _coletar_dividas(cur, today, plano)
                sim = simular_quitacao(
                    coletado["normalizadas"], float(plano.get("extra_mensal") or 0.0),
                    plano.get("ordem") or ORDEM_PADRAO, today,
                )
                prox = sim["proxima_divida"]
                res["proxima_divida"] = prox
            if res.get("transaction_id"):
                _touch_calendar()
            return res

        if valor is None or float(valor) <= 0:
            return erro("invalid", "Informe um valor maior que zero.")
        valor_pago = _moeda(float(valor))

        if tipo == "cartao":
            cur.execute(
                """
                SELECT cc.id, cc.name, cc.account_id, a.name AS conta, cc.taxa_juros_mensal
                  FROM credit_cards cc
                  JOIN accounts a ON a.id = cc.account_id
                 WHERE cc.id = %s AND cc.status = 'ativo'
                   FOR UPDATE OF cc
                """,
                (debt_id,),
            )
            card = cur.fetchone()
            if not card:
                return erro("not_found", f"Cartão não encontrado: {debt_id}")
            if from_account:
                origin = _resolve_account(from_account)
                if origin is None:
                    return erro("invalid", f"Conta de origem não encontrada: '{from_account}'")
            else:
                origin = {"id": card["account_id"], "name": card["conta"]}

            # Transfere conta -> cartão atomicamente (mesmo mecanismo de register_card_payment).
            transfer_id = _insert_transfer_pair(
                cur,
                origin=origin,
                dest={"id": card["id"], "name": card["name"]},
                dest_is_card=True,
                valor=valor_pago,
                data=pay_date_str,
                notes="Parte do mês — plano de dívidas",
                names=(f"Plano de dívidas — {card['name']}", f"Pagamento recebido — {card['name']}"),
            )

            # Atualiza dívida congelada do cartão no plano (FR-071).
            cur.execute("INSERT INTO nami_debt_plan (id) VALUES (1) ON CONFLICT DO NOTHING")
            cur.execute("SELECT * FROM nami_debt_plan WHERE id = 1 FOR UPDATE")
            plano = dict(cur.fetchone())
            congelados = dict(plano.get("cartoes_congelados") or {})
            saldo_congelado_antes = None
            saldo_restante = 0.0
            if debt_id in congelados:
                saldo_congelado_antes = float(congelados[debt_id]["saldo_atual"])
                novo_saldo = _moeda(max(saldo_congelado_antes - valor_pago, 0.0))
                congelados[debt_id] = {**congelados[debt_id], "saldo_atual": novo_saldo}
                saldo_restante = novo_saldo
                cur.execute(
                    "UPDATE nami_debt_plan SET cartoes_congelados = %s, updated_at = clock_timestamp() WHERE id = 1",
                    (psycopg2.extras.Json(congelados),),
                )
            else:
                from agents.nami.tools_credit_cards import _card_debt
                saldo_restante = _moeda(max(_card_debt(debt_id) - valor_pago, 0.0))

            # Registra no mês para manter a reserva do cartão até o fim do mês (delta R$ 0 no livre).
            pag_id = str(uuid.uuid4())
            cur.execute(
                "INSERT INTO nami_debt_plan_months (month, modo, pagamentos) VALUES (%s, 'normal', '[]'::jsonb) "
                "ON CONFLICT (month) DO NOTHING",
                (mes_key,),
            )
            cur.execute("SELECT pagamentos FROM nami_debt_plan_months WHERE month = %s FOR UPDATE", (mes_key,))
            pags = list(cur.fetchone()["pagamentos"] or [])
            pags.append({
                "id": pag_id, "tipo": "cartao", "debt_id": debt_id, "valor": valor_pago,
                "transfer_id": transfer_id, "transaction_id": None, "data": pay_date_str, "ativo": True,
            })
            cur.execute(
                "UPDATE nami_debt_plan_months SET pagamentos = %s, updated_at = clock_timestamp() WHERE month = %s",
                (psycopg2.extras.Json(pags), mes_key),
            )

            undo_token = str(uuid.uuid4())
            cur.execute(
                "INSERT INTO nami_undo (token, action, payload) VALUES (%s, 'debt_pay_card', %s)",
                (undo_token, psycopg2.extras.Json({
                    "card_id": debt_id,
                    "transfer_id": transfer_id,
                    "month": mes_key,
                    "payment_id": pag_id,
                    "saldo_congelado_antes": saldo_congelado_antes,
                })),
            )

            quitou = saldo_restante <= 0.01
            prox = None
            celebracao = None
            if quitou:
                plano["cartoes_congelados"] = congelados
                coletado = _coletar_dividas(cur, today, plano)
                sim = simular_quitacao(
                    coletado["normalizadas"], float(plano.get("extra_mensal") or 0.0),
                    plano.get("ordem") or ORDEM_PADRAO, today,
                )
                prox = sim["proxima_divida"]
                celebracao = mensagem_celebracao_quitacao(card["name"], valor_pago, prox)

            _touch_calendar()
            return {
                "status": "ok",
                "tipo": "cartao",
                "transfer_id": transfer_id,
                "undo_token": undo_token,
                "saldo_restante": saldo_restante,
                "quitou": quitou,
                "celebracao": celebracao,
                "proxima_divida": prox,
                "message": f"Pagamento de R$ {valor_pago:.2f} no {card['name']} registrado.",
            }

        # tipo == "emprestimo_extra": amortização extraordinária ligada ao plano de dívidas.
        cur.execute(
            """
            SELECT id, name, tipo, sistema_amortizacao, valor_original, taxa_juros_mensal,
                   num_parcelas_total, parcelas_pagas, valor_parcela,
                   COALESCE(amortizacao_extra, 0) AS amortizacao_extra, conta, account_id, status
              FROM loans
             WHERE id = %s AND status = 'ativo' AND COALESCE(deleted, FALSE) = FALSE
               FOR UPDATE
            """,
            (debt_id,),
        )
        loan = cur.fetchone()
        if not loan:
            return erro("not_found", f"Empréstimo não encontrado ou inativo: {debt_id}")

        saldo_antes = loan_balance_value(loan)
        if saldo_antes <= 0.01:
            return erro("conflict", f"Empréstimo '{loan['name']}' já está quitado.")

        valor_efetivo = min(valor_pago, saldo_antes)
        extra_antes = float(loan["amortizacao_extra"] or 0.0)
        extra_depois = _moeda(extra_antes + valor_efetivo)
        saldo_depois = _moeda(max(saldo_antes - valor_efetivo, 0.0))
        quitou = saldo_depois <= 0.01
        novo_status = "quitado" if quitou else "ativo"

        if from_account:
            acc = _resolve_account(from_account)
            if acc is None:
                return erro("invalid", f"Conta não encontrada: '{from_account}'")
            acc_id, acc_name = acc["id"], acc["name"]
        else:
            acc_id, acc_name = loan.get("account_id") or "", loan.get("conta") or ""

        cat = {"imobiliario": "Moradia", "veiculo": "Transporte"}.get(loan["tipo"], "Inbox")
        tx = create_transaction_on_cursor(
            cur,
            name=f"Amortização extra — {loan['name']}",
            valor=valor_efetivo,
            tipo="Despesa",
            categoria=cat,
            conta=acc_name,
            account_id=acc_id,
            data=pay_date_str,
            notes="Amortização extra do plano de dívidas",
            source="plano_dividas",
        )
        if tx.get("status") != "ok":
            return erro("invalid", tx["message"])
        tx_id = tx["id"]
        # Liga loan_id (loan_due fica NULL para não confundir com a parcela normal do mês).
        cur.execute("UPDATE transactions SET loan_id = %s WHERE id = %s", (debt_id, tx_id))
        cur.execute(
            "UPDATE loans SET amortizacao_extra = %s, status = %s, updated_at = NOW() WHERE id = %s",
            (extra_depois, novo_status, debt_id),
        )

        pag_id = str(uuid.uuid4())
        cur.execute(
            "INSERT INTO nami_debt_plan_months (month, modo, pagamentos) VALUES (%s, 'normal', '[]'::jsonb) "
            "ON CONFLICT (month) DO NOTHING",
            (mes_key,),
        )
        cur.execute("SELECT pagamentos FROM nami_debt_plan_months WHERE month = %s FOR UPDATE", (mes_key,))
        pags = list(cur.fetchone()["pagamentos"] or [])
        pags.append({
            "id": pag_id, "tipo": "emprestimo_extra", "debt_id": debt_id, "valor": valor_efetivo,
            "transfer_id": None, "transaction_id": tx_id, "data": pay_date_str, "ativo": True,
        })
        cur.execute(
            "UPDATE nami_debt_plan_months SET pagamentos = %s, updated_at = clock_timestamp() WHERE month = %s",
            (psycopg2.extras.Json(pags), mes_key),
        )

        undo_token = str(uuid.uuid4())
        cur.execute(
            "INSERT INTO nami_undo (token, action, payload) VALUES (%s, 'debt_pay_loan_extra', %s)",
            (undo_token, psycopg2.extras.Json({
                "loan_id": debt_id,
                "transaction_id": tx_id,
                "amortizacao_extra_antes": extra_antes,
                "status_antes": loan["status"],
                "month": mes_key,
                "payment_id": pag_id,
            })),
        )

        prox = None
        celebracao = None
        if quitou:
            plano = _ler_plano(cur)
            coletado = _coletar_dividas(cur, today, plano)
            sim = simular_quitacao(
                coletado["normalizadas"], float(plano.get("extra_mensal") or 0.0),
                plano.get("ordem") or ORDEM_PADRAO, today,
            )
            prox = sim["proxima_divida"]
            celebracao = mensagem_celebracao_quitacao(loan["name"], float(loan["valor_parcela"] or 0.0) + valor_efetivo, prox)

    _touch_calendar()
    return {
        "status": "ok",
        "tipo": "emprestimo_extra",
        "transaction_id": tx_id,
        "undo_token": undo_token,
        "saldo_restante": saldo_depois,
        "quitou": quitou,
        "celebracao": celebracao,
        "proxima_divida": prox,
        "message": f"Amortização extra de R$ {valor_efetivo:.2f} em '{loan['name']}' registrada.",
    }


@com_banco
def compare_renegotiation_offer(
    proposta_parcelas: int,
    proposta_valor_parcela: float,
    debt_ids: list[str] | None = None,
    saldo_alvo: float | None = None,
    taxa_atual_mensal: float | None = None,
) -> dict:
    """Comparar uma proposta de renegociação do banco com o plano atual (FR-070, cenário 11).

    Ex.: "o banco ofereceu 12x de R$ 380, vale?". Usa as dívidas reais da Nami (ou as
    informadas em ``debt_ids``; sem elas, pega as dívidas de juros altos ou atrasadas).

    Args:
        proposta_parcelas: Quantas parcelas o banco ofereceu.
        proposta_valor_parcela: Valor de cada parcela oferecida.
        debt_ids: IDs das dívidas que entram na renegociação (opcional).
        saldo_alvo: Saldo manual caso queira simular fora do cadastro (opcional).
        taxa_atual_mensal: Taxa mensal manual para simulação fora do cadastro (opcional).

    Returns:
        Comparação detalhada entre a proposta e o plano atual (total, juros, taxa implícita,
        se cabe no mês e resumo).
    """
    if proposta_parcelas < 1 or proposta_valor_parcela <= 0:
        return erro("invalid", "Informe número de parcelas (>= 1) e valor da parcela (> 0).")

    today = _today_date()
    with cursor_dict() as cur:
        plano = _ler_plano(cur)
        coletado = _coletar_dividas(cur, today, plano)
        renda_cad, fixas_cad = _renda_e_fixas_mensais(cur)
        media_hist, _ = _estimar_gasto_dia_a_dia(cur, today)

    norm = coletado["normalizadas"]
    if debt_ids:
        id_set = set(debt_ids)
        alvo = [d for d in norm if d["id"] in id_set]
        if not alvo:
            return erro("not_found", "Não achei nenhuma dessas dívidas ativas para comparar.")
    elif saldo_alvo is not None and float(saldo_alvo) > 0:
        alvo = [{
            "id": "simulacao", "tipo": "cartao", "subtipo": "cartao", "name": "Dívida",
            "saldo": float(saldo_alvo), "parcela_minima": 0.0,
            "taxa_juros_mensal": float(taxa_atual_mensal) if taxa_atual_mensal is not None else TAXA_ROTATIVO_MEDIA_BCB,
            "recebe_extra": True, "desconto_folha": False, "atrasada": True, "dias_atraso": 0,
            "sistema": "ROTATIVO", "amortizacao_sac": 0.0,
        }]
    else:
        # Por padrão, compara as dívidas caras/atrasadas (ou todas se não houver nenhuma cara).
        alvo = [d for d in norm if d["atrasada"] or d["taxa_juros_mensal"] >= 0.05] or norm
        if not alvo:
            return erro("invalid", "Não há dívidas ativas para comparar com a proposta.")

    desconto_folha = sum(e["valor_por_mes"] for e in coletado["emprestimos"] if e["desconto_folha"])
    parcelas_obrig = (
        sum(e["valor_por_mes"] for e in coletado["emprestimos"] if not e["desconto_folha"])
        + sum(p["valor_por_mes"] for p in coletado["pessoas"] if p["tem_agenda"])
    )
    gasto_dia = float(plano["gasto_dia_a_dia"]) if plano.get("gasto_dia_a_dia") is not None else (media_hist or 0.0)
    folga = float(plano["folga_mensal"]) if plano.get("folga_mensal") is not None else None
    capacidade = calcular_o_que_cabe(
        renda=max(renda_cad - desconto_folha, 0.0),
        contas_fixas=fixas_cad,
        parcelas_obrigatorias=parcelas_obrig,
        gasto_dia_a_dia=gasto_dia,
        folga=folga,
    )

    extra_atual = (
        float(plano["extra_mensal"] or 0.0)
        if plano.get("ativo")
        else round(capacidade["cabe_extra_positivo"] * RITMOS_PCT[RITMO_PADRAO], 2)
    )
    res = comparar_proposta_renegociacao(
        dividas_alvo=alvo,
        proposta_parcelas=proposta_parcelas,
        proposta_valor_parcela=proposta_valor_parcela,
        extra_atual=extra_atual,
        ordem=plano.get("ordem") or ORDEM_PADRAO,
        capacidade_extra=capacidade["cabe_extra_positivo"] if renda_cad > 0 else None,
        hoje=today,
    )
    return {
        "status": "ok",
        "dividas_comparadas": [{"id": d["id"], "name": d["name"], "saldo": d["saldo"]} for d in alvo],
        **res,
    }


@com_banco
def what_to_pay_first(valor_disponivel: float | None = None) -> dict:
    """Dizer o que pagar primeiro em mês apertado, pela ordem de custo do atraso (FR-058).

    Ordena cartão atrasado e rotativo antes de empréstimo e dívida sem juros com pessoas,
    sem nenhum tom de culpa.

    Args:
        valor_disponivel: Quanto o dono tem disponível este mês (opcional).

    Returns:
        Dicionário com ``ordem`` priorizada, ``desconto_folha``, ``sobra_estimada`` e ``mensagem``.
    """
    if valor_disponivel is not None and float(valor_disponivel) < 0:
        return erro("invalid", "valor_disponivel não pode ser negativo.")
    today = _today_date()
    with cursor_dict() as cur:
        plano = _ler_plano(cur)
        coletado = _coletar_dividas(cur, today, plano)
    return {"status": "ok", **ordenar_o_que_pagar_primeiro(coletado["normalizadas"], valor_disponivel)}


# ─── Parcelamento de fatura de cartão (FR-054, cenário 4) ────────────────────

@com_banco
def create_invoice_installment_plan(
    card_id: str,
    invoice_id: str,
    num_parcelas: int,
    valor_parcela: float,
    taxa_juros_mensal: float | None = None,
    first_due: str = "",
) -> dict:
    """Registrar que uma fatura de cartão foi parcelada (FR-054, com Desfazer).

    A fatura deixa de constar como atrasada (via ajuste interno ``Transferencia`` no cartão,
    sem mexer no saldo da conta nem inflar o "livre") e as parcelas entram nas próximas
    faturas e no "livre" dos meses seguintes via ``installment_groups``.

    Args:
        card_id: ID do cartão.
        invoice_id: ID da fatura (``"AAAA-MM"`` do fechamento).
        num_parcelas: Número de parcelas (>= 2).
        valor_parcela: Valor de cada parcela em reais (> 0).
        taxa_juros_mensal: Taxa mensal do parcelamento (opcional).
        first_due: Data da 1ª parcela ``AAAA-MM-DD`` (vazio = 1º dia do mês seguinte ao fechamento).

    Returns:
        ``{"status": "ok", "plan_id", "installment_group_id", "undo_token", "first_due", ...}``.
    """
    if num_parcelas < 2:
        return erro("invalid", "Parcelamento de fatura precisa de pelo menos 2 parcelas.")
    if valor_parcela <= 0:
        return erro("invalid", "O valor da parcela precisa ser maior que zero.")

    today = _today_date()
    inv_res = get_card_invoices(card_id, months=3)
    if inv_res.get("status") != "ok":
        return erro("not_found", inv_res.get("message", "Cartão não encontrado."))
    card_info = inv_res["card"]
    inv = next((i for i in inv_res["invoices"] if i["id"] == invoice_id), None)
    if inv is None:
        return erro("not_found", f"Fatura {invoice_id} não encontrada neste cartão.")
    if inv["status"] == "parcelada":
        return erro("conflict", f"A fatura {invoice_id} já foi parcelada.")
    restante = round(float(inv["restante"]), 2)
    if restante <= 0.01:
        return erro("conflict", f"A fatura {invoice_id} não tem saldo em aberto para parcelar.")

    if first_due:
        try:
            primeira_data = date.fromisoformat(first_due)
        except ValueError:
            return erro("invalid", "first_due deve estar no formato AAAA-MM-DD.")
    else:
        # 1ª parcela cai no ciclo seguinte ao atual (mês seguinte a hoje, no dia de fechamento ou dia 1).
        ny, nm = _add_months(today.year, today.month, 1)
        primeira_data = _clamp_day(ny, nm, min(int(card_info["closing_day"]), 28))

    total_parcelado = _moeda(int(num_parcelas) * float(valor_parcela))

    with cursor_dict() as cur:
        cur.execute("SELECT id, name FROM credit_cards WHERE id = %s AND status = 'ativo' FOR UPDATE", (card_id,))
        card_row = cur.fetchone()
        if not card_row:
            return erro("not_found", f"Cartão não encontrado: {card_id}")
        cur.execute(
            "SELECT 1 FROM card_invoice_plans WHERE card_id = %s AND invoice_id = %s AND status = 'ativo'",
            (card_id, invoice_id),
        )
        if cur.fetchone():
            return erro("conflict", f"A fatura {invoice_id} já foi parcelada.")

        # 1) Crédito interno no cartão que zera a fatura atrasada sem debitar conta nem virar estorno no livre.
        settlement_tx_id = str(uuid.uuid4())
        cur.execute(
            """
            INSERT INTO transactions
                (id, name, valor, tipo, categoria, conta, account_id, card_id, data, source, notes, created_at, deleted)
            VALUES
                (%s, %s, %s, 'Transferencia', 'Inbox', %s, NULL, %s, %s, 'parcelamento_fatura', %s, NOW(), FALSE)
            """,
            (
                settlement_tx_id,
                f"Parcelamento da fatura {invoice_id} — {card_row['name']}",
                restante,
                card_row["name"],
                card_id,
                today,
                f"Fatura {invoice_id} parcelada em {num_parcelas}x de R$ {valor_parcela:.2f}",
            ),
        )

        # 2) Parcelas futuras no cartão via fluxo canônico de parcelamento.
        group_id, tx_ids = create_installment_on_cursor(
            cur,
            name=f"Parcelamento fatura {invoice_id} — {card_row['name']}",
            total_valor=total_parcelado,
            num_parcelas=int(num_parcelas),
            origem_nome=card_row["name"],
            account_id=None,
            card_id=card_id,
            categoria="Inbox",
            first_due=primeira_data.isoformat(),
            notes=f"Parcelamento da fatura {invoice_id}",
            source="parcelamento_fatura",
        )

        plan_id = str(uuid.uuid4())
        cur.execute(
            """
            INSERT INTO card_invoice_plans
                (id, card_id, invoice_id, valor_fatura, num_parcelas, valor_parcela, total_parcelado,
                 taxa_juros_mensal, first_due, settlement_tx_id, installment_group_id, status)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'ativo')
            """,
            (
                plan_id, card_id, invoice_id, restante, int(num_parcelas),
                _moeda(valor_parcela), total_parcelado,
                float(taxa_juros_mensal) if taxa_juros_mensal is not None else None,
                primeira_data, settlement_tx_id, group_id,
            ),
        )

        # Se o cartão estava congelado no plano de dívidas, abate o valor parcelado para não contar duas vezes.
        cur.execute("INSERT INTO nami_debt_plan (id) VALUES (1) ON CONFLICT DO NOTHING")
        cur.execute("SELECT cartoes_congelados FROM nami_debt_plan WHERE id = 1 FOR UPDATE")
        congelados = dict((cur.fetchone()["cartoes_congelados"]) or {})
        congelado_antes = None
        if card_id in congelados:
            congelado_antes = float(congelados[card_id]["saldo_atual"])
            congelados[card_id] = {
                **congelados[card_id],
                "saldo_atual": _moeda(max(congelado_antes - restante, 0.0)),
            }
            cur.execute(
                "UPDATE nami_debt_plan SET cartoes_congelados = %s, updated_at = clock_timestamp() WHERE id = 1",
                (psycopg2.extras.Json(congelados),),
            )

        undo_token = str(uuid.uuid4())
        cur.execute(
            "INSERT INTO nami_undo (token, action, payload) VALUES (%s, 'invoice_plan', %s)",
            (undo_token, psycopg2.extras.Json({
                "plan_id": plan_id,
                "card_id": card_id,
                "settlement_tx_id": settlement_tx_id,
                "installment_group_id": group_id,
                "congelado_antes": congelado_antes,
            })),
        )

    _touch_calendar()
    return {
        "status": "ok",
        "plan_id": plan_id,
        "installment_group_id": group_id,
        "transaction_ids": tx_ids,
        "valor_fatura": restante,
        "total_parcelado": total_parcelado,
        "num_parcelas": int(num_parcelas),
        "valor_parcela": _moeda(valor_parcela),
        "first_due": primeira_data.isoformat(),
        "undo_token": undo_token,
        "message": (
            f"Fatura {invoice_id} parcelada em {num_parcelas}x de R$ {valor_parcela:.2f}. "
            "Ela saiu do atraso e as parcelas já entram nos próximos meses."
        ),
    }


# ─── Desfazer unificado de ações de dívidas (FR-077) ─────────────────────────

def _desativar_pagamento_mes(cur: Any, month: str | None, payment_id: str | None) -> None:
    """Marcar um registro de pagamento mensal como inativo (ao desfazer)."""
    if not month or not payment_id:
        return
    cur.execute("SELECT pagamentos FROM nami_debt_plan_months WHERE month = %s FOR UPDATE", (month,))
    row = cur.fetchone()
    if not row:
        return
    pags = [
        ({**p, "ativo": False} if p.get("id") == payment_id else p)
        for p in (row["pagamentos"] or [])
    ]
    cur.execute(
        "UPDATE nami_debt_plan_months SET pagamentos = %s, updated_at = clock_timestamp() WHERE month = %s",
        (psycopg2.extras.Json(pags), month),
    )


_DEBT_UNDO_ACTIONS = (
    "debt_plan",
    "debt_month_mode",
    "debt_pay_card",
    "debt_pay_loan_extra",
    "loan_pay",
    "personal_loan_pay",
    "personal_loan_resolve",
    "invoice_plan",
)


@com_banco
def undo_debt_action(undo_token: str) -> dict:
    """Desfaz qualquer ação gravada em Minhas dívidas (idempotente — FR-077).

    Cobre: salvar/alterar plano, "Este mês só o mínimo", pagar parte do mês (cartão,
    empréstimo, extra ou pessoa), parcelar fatura e marcar dívida com pessoa como resolvida.

    Args:
        undo_token: Token devolvido pela ação.

    Returns:
        ``{"status": "ok"}`` (também se já foi desfeita), ou erro ``not_found``.
    """
    token = str(undo_token or "").replace("\x00", "").strip()
    if not token:
        return erro("not_found", "Não achei o que desfazer.")

    with cursor_dict() as cur:
        cur.execute(
            "SELECT * FROM nami_undo WHERE token = %s AND action = ANY(%s) FOR UPDATE",
            (token, list(_DEBT_UNDO_ACTIONS)),
        )
        acao = cur.fetchone()
        if not acao:
            return erro("not_found", "Não achei o que desfazer.")
        if acao["undone_at"]:
            return {"status": "ok"}

        act = acao["action"]
        p = acao["payload"]

        if act == "debt_plan":
            a = p["antes"]
            cur.execute(
                """
                UPDATE nami_debt_plan
                   SET ativo = %s, ordem = %s, ritmo = %s, extra_mensal = %s,
                       folga_mensal = %s, gasto_dia_a_dia = %s, divida_inicial_total = %s,
                       cartoes_congelados = %s, origem_perguntada = %s, origem_nota = %s,
                       started_at = %s, updated_at = clock_timestamp()
                 WHERE id = 1
                """,
                (
                    a["ativo"], a["ordem"], a["ritmo"], a["extra_mensal"],
                    a["folga_mensal"], a["gasto_dia_a_dia"], a["divida_inicial_total"],
                    psycopg2.extras.Json(a["cartoes_congelados"]),
                    a["origem_perguntada"], a["origem_nota"], a["started_at"],
                ),
            )
        elif act == "debt_month_mode":
            if p["antes"]["existed"]:
                cur.execute(
                    "UPDATE nami_debt_plan_months SET modo = %s, updated_at = clock_timestamp() WHERE month = %s",
                    (p["antes"]["modo"], p["month"]),
                )
            else:
                cur.execute("DELETE FROM nami_debt_plan_months WHERE month = %s AND pagamentos = '[]'::jsonb", (p["month"],))
                cur.execute(
                    "UPDATE nami_debt_plan_months SET modo = 'normal', updated_at = clock_timestamp() WHERE month = %s",
                    (p["month"],),
                )
        elif act == "debt_pay_card":
            # Apaga as duas pontas da transferência.
            cur.execute(
                "UPDATE transactions SET deleted = TRUE, updated_at = NOW() WHERE transfer_id = %s",
                (p["transfer_id"],),
            )
            if p.get("saldo_congelado_antes") is not None:
                cur.execute("SELECT cartoes_congelados FROM nami_debt_plan WHERE id = 1 FOR UPDATE")
                congelados = dict((cur.fetchone()["cartoes_congelados"]) or {})
                if p["card_id"] in congelados:
                    congelados[p["card_id"]] = {**congelados[p["card_id"]], "saldo_atual": p["saldo_congelado_antes"]}
                    cur.execute(
                        "UPDATE nami_debt_plan SET cartoes_congelados = %s, updated_at = clock_timestamp() WHERE id = 1",
                        (psycopg2.extras.Json(congelados),),
                    )
            _desativar_pagamento_mes(cur, p.get("month"), p.get("payment_id"))
        elif act == "debt_pay_loan_extra":
            cur.execute(
                "UPDATE transactions SET deleted = TRUE, updated_at = NOW() WHERE id = %s",
                (p["transaction_id"],),
            )
            cur.execute(
                "UPDATE loans SET amortizacao_extra = %s, status = %s, updated_at = NOW() WHERE id = %s",
                (p["amortizacao_extra_antes"], p["status_antes"], p["loan_id"]),
            )
            _desativar_pagamento_mes(cur, p.get("month"), p.get("payment_id"))
        elif act == "loan_pay":
            undo_loan_payment_on_cursor(cur, p["loan_id"], p["transaction_id"])
        elif act == "personal_loan_pay":
            if p.get("transaction_id"):
                cur.execute(
                    "UPDATE transactions SET deleted = TRUE, updated_at = NOW() WHERE id = %s",
                    (p["transaction_id"],),
                )
            cur.execute(
                """
                UPDATE personal_loans
                   SET paid_installments = %s, paid_amount = %s, status = %s
                 WHERE id = %s
                """,
                (p["paid_installments_antes"], p["paid_amount_antes"], p["status_antes"], p["personal_loan_id"]),
            )
            _desativar_pagamento_mes(cur, p.get("month"), p.get("payment_id"))
        elif act == "personal_loan_resolve":
            cur.execute(
                "UPDATE personal_loans SET status = %s, note = %s WHERE id = %s",
                (p["status_antes"], p["note_antes"], p["personal_loan_id"]),
            )
        elif act == "invoice_plan":
            cur.execute(
                "UPDATE transactions SET deleted = TRUE, updated_at = NOW() "
                "WHERE id = %s OR installment_group_id = %s",
                (p["settlement_tx_id"], p["installment_group_id"]),
            )
            cur.execute("UPDATE installment_groups SET deleted = TRUE WHERE id = %s", (p["installment_group_id"],))
            cur.execute("UPDATE card_invoice_plans SET status = 'desfeito' WHERE id = %s", (p["plan_id"],))
            if p.get("congelado_antes") is not None:
                cur.execute("SELECT cartoes_congelados FROM nami_debt_plan WHERE id = 1 FOR UPDATE")
                congelados = dict((cur.fetchone()["cartoes_congelados"]) or {})
                if p["card_id"] in congelados:
                    congelados[p["card_id"]] = {**congelados[p["card_id"]], "saldo_atual": p["congelado_antes"]}
                    cur.execute(
                        "UPDATE nami_debt_plan SET cartoes_congelados = %s, updated_at = clock_timestamp() WHERE id = 1",
                        (psycopg2.extras.Json(congelados),),
                    )

        cur.execute("UPDATE nami_undo SET undone_at = clock_timestamp() WHERE token = %s", (token,))

    _touch_calendar()
    return {"status": "ok", "action": act, "message": "Ação desfeita."}
