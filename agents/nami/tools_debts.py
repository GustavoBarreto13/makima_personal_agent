"""Minhas dívidas e plano de quitação da Nami (spec 092, US 10).

Reúne num lugar só cartões de crédito (inclusive faturas atrasadas e parcelamentos de fatura),
empréstimos/financiamentos e dívidas com pessoas — sempre reaproveitando as tabelas e cálculos
já existentes, sem duplicar cadastro.

Regras de dinheiro garantidas:
  * O saldo total das dívidas nunca sai do "livre"; só a parte combinada para o mês (FR-066).
  * Parcela de empréstimo (inclusive atrasada em aberto) entra no "livre" e em "A pagar"
    (desconto em folha abate direto da renda e não entra em "A pagar", FR-050).
  * No cartão, só a dívida anterior ao plano entra nele. O plano guarda o dia e o momento do corte, nunca
    um saldo: a conta sai sempre dos lançamentos vivos (``card_ledger``), a mesma do Início e de Cartões (FR-071).
  * Pagamento de cartão e extra de empréstimo ficam anotados só em ``transactions`` (``source='plano_dividas'``).
  * Pagar a parte do mês (cartão, empréstimo, extra ou pessoa) muda o "livre" em R$ 0 (SC-016).
  * Toda ação que grava devolve ``undo_token`` e pode ser desfeita em qualquer ordem (FR-077).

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
from datetime import date, datetime, timedelta
import hashlib
import uuid
from typing import Any

import psycopg2.extras

from agents.nami.card_ledger import SOURCE_PLANO
from agents.nami.debt_math import (
    CAMPOS_DE_ESCOLHA,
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
    refazer_plano,
    simular_quitacao,
)
from agents.nami.recomeco import antes_do_recomeco, ler_recomeco
from agents.nami.schema import com_banco, ensure_schema, erro
from agents.nami.tools import (
    _insert_transfer_pair,
    _norm,
    _resolve_account,
    _today,
    _today_date,
    _touch_calendar,
    create_transaction_on_cursor,
)
from agents.nami.tools_credit_cards import (
    Leitor,
    _add_months,
    _card_debt,
    _clamp_day,
    faturas_do_cartao,
    get_card_invoices,
    razao_do_cartao,
)
from agents.nami.tools_inbox import cursor_dict
from agents.nami.tools_installments import create_installment_on_cursor
from agents.nami.tools_loans import (
    loan_balance_value,
    loan_due_for_month,
    loan_installment_at,
    loan_installment_value,
    loan_charged_dues,
    loan_open_dues,
    loan_em_dia,
    register_loan_payment_on_cursor,
    undo_loan_extra_on_cursor,
    undo_loan_payment_on_cursor,
    undo_loan_update_on_cursor,
)
from agents.nami.tools_personal_loans import (
    _pago_no_mes,
    personal_loan_due_for_month,
    personal_loan_has_schedule,
    personal_loan_monthly_value,
    personal_loan_remaining,
    register_personal_loan_payment_on_cursor,
    undo_personal_loan_payment_on_cursor,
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


def _leitor(cur: Any) -> Leitor:
    """Fazer a leitura de cartões passar pelo cursor aberto, para enxergar o que ainda não foi confirmado."""

    def ler(sql: str, params: dict) -> list[dict]:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]

    return ler


def _cartoes_congelados(plano: dict | None) -> dict[str, dict]:
    """Cartões que entraram no plano, com o corte de cada um (vazio se o plano não está ativo)."""
    return dict(plano.get("cartoes_congelados") or {}) if plano and plano.get("ativo") else {}


def _somar_custo_atraso_faturas(atrasadas: list[dict]) -> dict | None:
    """Combinar a estimativa de custo de atraso de uma ou mais faturas atrasadas do mesmo cartão.

    Cada fatura atrasada usa seus próprios dias de atraso (sem aplicar os dias da mais antiga
    sobre uma fatura mais recente).
    """
    com_custo = [i["custo_atraso"] for i in atrasadas if i.get("custo_atraso")]
    if not com_custo:
        return None
    if len(com_custo) == 1:
        return com_custo[0]
    base = com_custo[0]
    return {
        "estimativa": True,
        "dias_atraso": max(int(c["dias_atraso"]) for c in com_custo),
        "taxa_usada_mensal": base["taxa_usada_mensal"],
        "taxa_estimada": any(bool(c["taxa_estimada"]) for c in com_custo),
        "multa": _moeda(sum(float(c["multa"]) for c in com_custo)),
        "juros_periodo": _moeda(sum(float(c["juros_periodo"]) for c in com_custo)),
        "custo_acumulado": _moeda(sum(float(c["custo_acumulado"]) for c in com_custo)),
        "custo_por_dia": _moeda(sum(float(c["custo_por_dia"]) for c in com_custo)),
        "custo_por_mes": _moeda(sum(float(c["custo_por_mes"]) for c in com_custo)),
        "teto_legal_atingido": any(bool(c["teto_legal_atingido"]) for c in com_custo),
        "aviso_estimativa": base["aviso_estimativa"],
        "sugestao": base["sugestao"],
    }


def _pagamentos_do_mes(cur: Any, year: int, month: int, mes_state: dict, plano: dict | None = None) -> dict:
    """Consolidar tudo o que já foi pago para dívidas num mês (plano, Cartões, empréstimos e pessoas).

    Cartão e extra de empréstimo saem de ``transactions``. Com ``plano`` ativo, o pago no mês de um cartão
    congelado é só o que abateu a dívida antiga: o que foi para compra nova já está no gasto (FR-071).
    Pagamento a pessoa fica em ``nami_debt_plan_months``; se a despesa dele foi apagada, ele não conta.
    """
    inicio = date(year, month, 1)
    fim = date(year, month, monthrange(year, month)[1])

    pessoa: dict[str, dict] = {}
    pagamentos = [p for p in (mes_state.get("pagamentos") or []) if p.get("ativo", True)]
    com_tx = [p["transaction_id"] for p in pagamentos if p.get("transaction_id")]
    cur.execute("SELECT id FROM transactions WHERE deleted = FALSE AND id = ANY(%s)", (com_tx,))
    vivas = {r["id"] for r in cur.fetchall()}

    for p in pagamentos:
        # Despesa apagada no extrato: esse pagamento deixou de existir.
        if p.get("transaction_id") and p["transaction_id"] not in vivas:
            continue
        did = str(p["debt_id"])
        val = float(p.get("valor") or 0.0)
        if p["tipo"] == "pessoa":
            atual = pessoa.setdefault(did, {"valor": 0.0, "valor_previsto": 0.0, "com_despesa": 0.0, "sem_despesa": 0.0})
            atual["valor"] = _moeda(atual["valor"] + val)
            prev = float(p.get("valor_previsto") or 0.0)
            atual["valor_previsto"] = max(atual["valor_previsto"], prev)
            if p.get("transaction_id"):
                atual["com_despesa"] = _moeda(atual["com_despesa"] + val)
            else:
                atual["sem_despesa"] = _moeda(atual["sem_despesa"] + (prev if prev > 0 else val))

    # Transferências recebidas por cartão no mês (parte do plano e tela Cartões); a marca do plano está em `source`.
    cur.execute(
        """
        SELECT card_id, SUM(valor) AS total, COALESCE(SUM(valor) FILTER (WHERE source = %s), 0) AS via_plano
          FROM transactions
         WHERE deleted = FALSE
           AND card_id IS NOT NULL
           AND tipo = 'Transferencia'
           AND COALESCE(source, '') <> 'parcelamento_fatura'
           AND data BETWEEN %s AND %s
         GROUP BY card_id
        """,
        (SOURCE_PLANO, inicio, fim),
    )
    linhas = cur.fetchall()
    congelados = _cartoes_congelados(plano)
    cartao_total = {r["card_id"]: _moeda(r["total"]) for r in linhas if r["card_id"] not in congelados}
    cartao_via_plano = {r["card_id"]: _moeda(r["via_plano"]) for r in linhas if r["card_id"] not in congelados}
    mes_key = f"{year}-{month:02d}"
    for cid, info_c in congelados.items():
        razao, _ = razao_do_cartao(_leitor(cur), cid, info_c)
        cartao_total[cid] = _moeda(razao.pago_mes.get(mes_key, 0))
        cartao_via_plano[cid] = _moeda(razao.pago_plano_mes.get(mes_key, 0))
    # Só interessa quem recebeu alguma coisa no mês.
    cartao_total = {cid: v for cid, v in cartao_total.items() if v > 0}
    cartao_via_plano = {cid: v for cid, v in cartao_via_plano.items() if v > 0}

    # Extra de empréstimo: despesa ligada ao empréstimo, sem vencimento (não quita a parcela do mês).
    cur.execute(
        """
        SELECT loan_id, SUM(valor) AS total
          FROM transactions
         WHERE deleted = FALSE AND loan_id IS NOT NULL AND loan_due IS NULL
           AND source = %s AND data BETWEEN %s AND %s
         GROUP BY loan_id
        """,
        (SOURCE_PLANO, inicio, fim),
    )
    emp_extra: dict[str, float] = {r["loan_id"]: _moeda(r["total"]) for r in cur.fetchall()}

    # Parcelas normais de empréstimo pagas neste mês (só transações com loan_due preenchido).
    cur.execute(
        """
        SELECT loan_id, COALESCE(SUM(valor), 0) AS total
          FROM transactions
         WHERE deleted = FALSE
           AND loan_id IS NOT NULL
           AND loan_due IS NOT NULL
           AND tipo = 'Despesa'
           AND data BETWEEN %s AND %s
         GROUP BY loan_id
        """,
        (inicio, fim),
    )
    emp_parcela: dict[str, float] = {r["loan_id"]: _moeda(r["total"]) for r in cur.fetchall() if float(r["total"] or 0) > 0}

    return {
        "cartao_total": cartao_total,
        "cartao_via_plano": cartao_via_plano,
        "emp_parcela": emp_parcela,
        "emp_extra": emp_extra,
        "pessoa": pessoa,
    }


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
    congelados = _cartoes_congelados(plano)
    # Vencimento anterior a "Recomeçar de hoje" não é cobrado nem chamado de atrasado. O saldo e o custo dele continuam.
    desde = ler_recomeco(cur)
    inicio_mes = date(today.year, today.month, 1)
    fim_mes = date(today.year, today.month, monthrange(today.year, today.month)[1])
    devido_mes_atual: dict[str, dict[str, float]] = {"cartoes": {}, "emprestimos": {}, "pessoas": {}}
    tem_cobranca_pessoa: dict[str, bool] = {}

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

    # Parcelamentos de fatura ativos, saldo futuro e eventual parcela que vence dentro do mês corrente.
    cur.execute(
        """
        SELECT cip.id, cip.card_id, cip.invoice_id, cip.num_parcelas, cip.valor_parcela,
               cip.total_parcelado, cip.taxa_juros_mensal, cip.first_due, cip.installment_group_id,
               COALESCE(SUM(CASE WHEN t.deleted = FALSE AND t.data > %s THEN t.valor ELSE 0 END), 0) AS saldo_futuro,
               COUNT(CASE WHEN t.deleted = FALSE AND t.data > %s THEN 1 END) AS parcelas_futuras,
               COALESCE(SUM(CASE WHEN t.deleted = FALSE AND t.data BETWEEN %s AND %s THEN t.valor ELSE 0 END), 0) AS parcela_mes_atual
          FROM card_invoice_plans cip
          LEFT JOIN transactions t ON t.installment_group_id = cip.installment_group_id
         WHERE cip.status = 'ativo'
         GROUP BY cip.id
        """,
        (today, today, inicio_mes, fim_mes),
    )
    planos_fatura_por_card: dict[str, list[dict]] = {}
    for pf in cur.fetchall():
        planos_fatura_por_card.setdefault(pf["card_id"], []).append(dict(pf))

    cartoes_out: list[dict] = []
    normalizadas: list[dict] = []

    for c in cards_rows:
        inv_res = faturas_do_cartao(_leitor(cur), c["id"], months=3)
        if inv_res.get("status") != "ok":
            continue
        divida_real = float(inv_res["card"]["divida_atual"])
        invoices = inv_res["invoices"]
        atrasadas = [i for i in invoices if i["status"] == "atrasada" and i["restante"] > 0]
        pfs = planos_fatura_por_card.get(c["id"], [])
        saldo_parcelamentos_futuros = round(sum(float(pf["saldo_futuro"] or 0.0) for pf in pfs), 2)

        # No plano entra só o que falta da dívida antiga, pela conta única do cartão (FR-071).
        congelado = congelados.get(c["id"])
        if congelado is not None:
            saldo_no_plano = _moeda(razao_do_cartao(_leitor(cur), c["id"], congelado)[0].antiga)
        else:
            saldo_no_plano = divida_real

        saldo_visao = _moeda(divida_real + saldo_parcelamentos_futuros)
        if saldo_visao <= 0.01 and saldo_no_plano <= 0.01 and not atrasadas:
            continue

        taxa_raw = float(c["taxa_juros_mensal"] or 0.0)
        taxa_eff = taxa_raw if taxa_raw > 0 else TAXA_ROTATIVO_MEDIA_BCB
        taxa_estimada = taxa_raw <= 0

        dias_atraso = max((int(i.get("dias_atraso") or 0) for i in atrasadas), default=0)
        custo_atraso = _somar_custo_atraso_faturas(atrasadas) if atrasadas else None
        parcela_fatura_mes = _moeda(sum(float(pf["valor_parcela"]) for pf in pfs if int(pf["parcelas_futuras"]) > 0))
        parcela_fatura_neste_mes = _moeda(sum(float(pf["parcela_mes_atual"] or 0.0) for pf in pfs))
        devido_mes_atual["cartoes"][c["id"]] = parcela_fatura_neste_mes
        cobradas = [i for i in atrasadas if not antes_do_recomeco(date.fromisoformat(i["due"]), desde)]
        situacao = (
            "atrasada" if cobradas else "antes_do_recomeco" if atrasadas
            else "parcelada" if pfs and divida_real <= 0.01 else "em_dia"
        )

        # Faturas fechadas/atrasadas ficam disponíveis separadamente; em valor_por_mes só entra o que é mensal
        # (parcela de fatura parcelada), sem fingir que uma fatura atrasada à vista se repete todo mês.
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
            "valor_por_mes": parcela_fatura_mes,
            "valor_faturas_em_aberto": faturas_a_pagar,
            "taxa_juros_mensal": round(taxa_eff, 4),
            "taxa_estimada": taxa_estimada,
            "situacao": situacao,
            "atrasada": bool(cobradas),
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
                    "first_due": pf["first_due"].isoformat() if pf.get("first_due") else None,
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
        # Folha: as parcelas vencidas já saíram do salário, então saldo, término e próxima parcela andam pela data.
        l = loan_em_dia(dict(l), today)
        saldo = loan_balance_value(l)
        if saldo <= 0.01:
            continue
        pmt = loan_installment_value(l)
        n = int(l.get("num_parcelas_total") or 0)
        k = int(l.get("parcelas_pagas") or 0)
        restantes = max(n - k, 0)
        abertas = loan_open_dues(l, paid_dues_by_loan.get(l["id"]))
        cobradas = loan_charged_dues(l, paid_dues_by_loan.get(l["id"]), desde)
        next_due = cobradas[0][1] if cobradas else None
        antiga = abertas[0] if abertas and abertas[0] not in cobradas and not l.get("desconto_folha") else None
        # Soma apenas parcelas em aberto vencendo até o fim do mês corrente (inclui atrasadas; nunca inclui mês seguinte).
        parc_abertas_mes = 0.0
        if not l.get("desconto_folha") and pmt > 0:
            # Cada parcela pelo número dela: no SAC o valor muda de um mês para o outro.
            parc_abertas_mes = sum(loan_installment_at(l, idx) for idx, due_p in cobradas if due_p <= fim_mes)
        devido_mes_atual["emprestimos"][l["id"]] = _moeda(parc_abertas_mes)
        atrasada = bool(next_due and next_due < today and not l.get("desconto_folha"))
        dias_atraso = (today - next_due).days if atrasada and next_due else 0
        # Para a ordem de pagamento vale a verdade: a parcela antiga continua em aberto e cobrando juros.
        vencida = bool(abertas and abertas[0][1] < today and not l.get("desconto_folha"))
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
            # Venceu antes do recomeço: ninguém cobra, mas o dono pode pagar quando quiser.
            "parcela_antiga": {"vencimento": antiga[1].isoformat(), "valor": loan_installment_at(l, antiga[0])} if antiga else None,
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
            "atrasada": vencida,
            "dias_atraso": (today - abertas[0][1]).days if vencida else 0,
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
    pessoas_rows = cur.fetchall()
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

    pessoas_out: list[dict] = []
    for p in pessoas_rows:
        saldo = personal_loan_remaining(p)
        if saldo <= 0.01:
            continue
        tem_agenda = personal_loan_has_schedule(p)
        valor_mes = personal_loan_monthly_value(p)
        due_mes = personal_loan_due_for_month(p, today.year, today.month) if tem_agenda else None
        due_fixo = p.get("due_date")
        vencida = bool(
            due_fixo and due_fixo < today
            and int(p.get("installments") or 1) == 1
            and p.get("monthly_amount") is None
        )
        # A mesma regra do empréstimo: o que venceu antes do recomeço não é cobrado, mas pode ser pago.
        due_antigo = due_fixo if vencida else due_mes
        if due_antigo is None or not antes_do_recomeco(due_antigo, desde):
            due_antigo = None
        else:
            due_mes = None
        atrasada = vencida and due_antigo is None
        tem_cobranca = bool(tem_agenda and (due_mes is not None or atrasada))
        tem_cobranca_pessoa[p["id"]] = tem_cobranca
        ja_pago_tx = (today.year, today.month) in paid_months_pessoa.get(p["id"], set())
        devido_mes_atual["pessoas"][p["id"]] = _moeda(valor_mes) if (tem_cobranca and not ja_pago_tx) else 0.0
        dias_atraso = (today - due_fixo).days if atrasada and due_fixo else 0
        termino = None
        if tem_agenda and valor_mes > 0:
            meses_p = max(int(-(-saldo // valor_mes)), 1)
            y, m = _add_months(today.year, today.month, meses_p)
            termino = f"{y:04d}-{m:02d}"

        prox_venc = due_fixo if atrasada else (due_mes or (due_fixo if due_fixo and due_fixo >= today else None))
        ja_pago_mes = ja_pago_tx or _pago_no_mes(cur, p["id"], {_mes_str(today)})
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
            "proximo_vencimento": prox_venc.isoformat() if prox_venc else None,
            "parcela_antiga": (
                {"vencimento": due_antigo.isoformat(), "valor": _moeda(min(valor_mes, saldo))} if due_antigo and not ja_pago_mes else None
            ),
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
            "atrasada": vencida,
            "dias_atraso": (today - due_fixo).days if vencida else 0,
            "sistema": "SEM_JUROS",
            "amortizacao_sac": 0.0,
        })

    return {
        "cartoes": cartoes_out,
        "emprestimos": emprestimos_out,
        "pessoas": pessoas_out,
        "normalizadas": normalizadas,
        # Com plano ativo, cartão sem corte gravado fica fora dele: as compras dele já estão no gasto (FR-071).
        "do_plano": [
            d for d in normalizadas
            if d["tipo"] != "cartao" or not (plano and plano.get("ativo")) or d["id"] in congelados
        ],
        "devido_mes_atual": devido_mes_atual,
        "tem_cobranca_pessoa": tem_cobranca_pessoa,
    }


def _dividas_para_salvar(cur: Any, today: date, plano: dict | None) -> tuple[dict, bool, dict[str, dict]]:
    """Ler as dívidas que entram no plano se ele for salvo agora, com o corte de cada cartão (FR-071).

    Com qualquer dívida ainda no plano, ele continua o mesmo. Se tudo nele já foi pago, começa um plano novo:
    os cortes que existem ficam, e ganha corte novo o cartão com dívida que não recebeu pagamento do plano
    neste mês. Trocar o corte de um cartão pago neste mês faria o "livre" esquecer dinheiro que já saiu.
    A simulação e o salvamento usam esta função, para nunca mostrarem dívidas diferentes.

    Args:
        cur: Cursor ativo (RealDictCursor).
        today: Data atual em America/Sao_Paulo.
        plano: Linha de ``nami_debt_plan``.

    Returns:
        ``(coletado, comeca_do_zero, cortes)``; ``coletado`` no formato de ``_coletar_dividas`` e ``cortes``
        no de ``cartoes_congelados``.
    """
    ativo = bool(plano and plano.get("ativo"))
    if ativo:
        coletado = _coletar_dividas(cur, today, plano)
        if coletado["do_plano"]:
            return coletado, False, _cartoes_congelados(plano)

    pagos_no_mes: set[str] = set()
    if ativo:
        cur.execute(
            """
            SELECT DISTINCT card_id FROM transactions
             WHERE deleted = FALSE AND card_id IS NOT NULL AND tipo = 'Transferencia'
               AND source = %s AND data BETWEEN %s AND %s
            """,
            (SOURCE_PLANO, today.replace(day=1), _clamp_day(today.year, today.month, 31)),
        )
        pagos_no_mes = {r["card_id"] for r in cur.fetchall()}

    # Guarda o corte, não um saldo: a dívida antiga é sempre recalculada pelo que existia até este momento.
    coletado = _coletar_dividas(cur, today, None)
    cur.execute("SELECT NOW() AS agora")
    congelado_em = cur.fetchone()["agora"].isoformat()
    cortes = _cartoes_congelados(plano)
    for c in coletado["cartoes"]:
        if c["saldo_divida_atual"] > 0.01 and c["id"] not in pagos_no_mes:
            cortes[c["id"]] = {
                "name": c["name"],
                "taxa_juros_mensal": c["taxa_juros_mensal"],
                "congelado_data": today.isoformat(),
                "congelado_em": congelado_em,
            }
    if ativo:
        # Relê já com os cortes do plano novo, para a compra nova de cartão pago neste mês ficar de fora.
        coletado = _coletar_dividas(cur, today, {**plano, "cartoes_congelados": cortes})
    return coletado, True, cortes


def _pagos_no_plano_anterior(plano: dict, coletado: dict, pag_mes: dict) -> dict[str, float]:
    """Achar cartões quitados neste mês por um plano que já terminou, com quanto foi pago.

    O corte deles é mais velho que o do plano atual. O dinheiro já saiu, então continua contando neste mês,
    mas só o que foi pago: não há mais juros para projetar numa dívida que acabou.

    Args:
        plano: Linha de ``nami_debt_plan``.
        coletado: Saída de ``_coletar_dividas``.
        pag_mes: Saída de ``_pagamentos_do_mes``.

    Returns:
        ID do cartão → valor pago neste mês. Vazio se o plano nunca recomeçou.
    """
    cortes = {cid: datetime.fromisoformat(c["congelado_em"]) for cid, c in _cartoes_congelados(plano).items()}
    if not cortes:
        return {}
    atual = max(cortes.values())
    com_divida = {d["id"] for d in coletado["do_plano"] if d["tipo"] == "cartao"}
    return {
        cid: pag_mes["cartao_total"].get(cid, pago)
        for cid, pago in pag_mes["cartao_via_plano"].items()
        if cid in cortes and cortes[cid] < atual and cid not in com_divida
    }


def _cobertura_dos_cartoes(
    cur: Any, congelados: dict[str, dict], year: int, month: int, today: date, since: date | None,
) -> dict[str, tuple[float, float]]:
    """Separar, por cartão do plano, o que da dívida antiga já está no gasto deste mês.

    Args:
        cur: Cursor ativo (RealDictCursor).
        congelados: Cartões do plano com o corte de cada um.
        year: Ano do mês do plano.
        month: Mês do plano (1 a 12).
        today: Data atual em America/Sao_Paulo.
        since: Dia do "Recomeçar de hoje" neste mês, ou None.

    Returns:
        ID do cartão → ``(compras_do_mes, saldo_de_meses_anteriores)``.
    """
    # Import aqui dentro evita ciclo: tools_plan chama este módulo.
    from agents.nami.tools_plan import filtro_do_mes

    filtro, periodo = filtro_do_mes(date(year, month, 1), _clamp_day(year, month, 31), since)
    cur.execute(
        f"""
        SELECT id FROM transactions
         WHERE deleted = FALSE AND card_id = ANY(%(cartoes)s) AND data <= %(today)s AND {filtro}
        """,
        {"cartoes": list(congelados), "today": today, **periodo},
    )
    no_gasto = {r["id"] for r in cur.fetchall()}
    cobertura: dict[str, tuple[float, float]] = {}
    for cid, info_c in congelados.items():
        razao, _ = razao_do_cartao(_leitor(cur), cid, info_c)
        do_mes, anteriores = razao.cobertura(no_gasto, f"{year}-{month:02d}")
        cobertura[cid] = (float(do_mes), float(anteriores))
    return cobertura


def _sem_o_que_ja_e_gasto(valores: dict[str, float], cobertura: dict[str, tuple[float, float]]) -> float:
    """Somar a parte de cada cartão tirando o que as compras deste mês já descontaram do "livre".

    Args:
        valores: ID do cartão → parte do mês (ou quanto já foi pago dela).
        cobertura: ID do cartão → ``(compras_do_mes, saldo_de_meses_anteriores)``.

    Returns:
        Quanto ainda precisa ser reservado, em reais.
    """
    total = 0.0
    for cid, valor in valores.items():
        do_mes, anteriores = cobertura.get(cid, (0.0, 0.0))
        # A dívida mais velha é paga primeiro; só o que passa dela pode ser compra deste mês.
        total += float(valor) - min(do_mes, max(0.0, float(valor) - anteriores))
    return _moeda(total)


def _montar_norm_inicio(
    cur: Any,
    plano: dict,
    coletado: dict,
    pag_mes: dict,
) -> list[dict]:
    """Reconstruir saldos do início do mês para o plano calcular parte do mês estável antes e depois de pagar.

    Usada em conjunto por ``debt_plan_month_effect`` e ``get_debts_overview``:
      * Cartão pago parcialmente (no plano ou na tela Cartões) entra com saldo + pago no mês.
      * Cartão quitado inteiro FORA do plano (``saldo == 0`` e ``cartao_via_plano == 0``) sai do plano.
      * Empréstimo com extra pago no mês e pessoa paga no mês também recompõem o saldo do início do mês.
    """
    cartao_total = pag_mes["cartao_total"]
    cartao_via_plano = pag_mes["cartao_via_plano"]
    emp_extra = pag_mes["emp_extra"]
    pessoa_pagos = pag_mes["pessoa"]
    congelados = _cartoes_congelados(plano)

    norm_inicio: list[dict] = []
    ids_presentes: set[tuple[str, str]] = set()

    for d in coletado["do_plano"]:
        did, tipo = d["id"], d["tipo"]
        ids_presentes.add((tipo, did))
        if tipo == "cartao":
            norm_inicio.append({**d, "saldo": _moeda(d["saldo"] + cartao_total.get(did, 0.0))})
        elif tipo == "emprestimo":
            norm_inicio.append({**d, "saldo": _moeda(d["saldo"] + emp_extra.get(did, 0.0))})
        elif tipo == "pessoa":
            pago_p = pessoa_pagos.get(did, {}).get("valor", 0.0)
            norm_inicio.append({**d, "saldo": _moeda(d["saldo"] + pago_p)})
        else:
            norm_inicio.append(d)

    # Cartão congelado zerado NESTE mês via plano: mantém a parte do mês reservada (SC-016).
    # Se foi quitado inteiro fora do plano (cartao_via_plano == 0), não entra aqui e não segura reserva.
    # O que foi quitado pelo plano anterior também não: quem chama soma à parte (ver _pagos_no_plano_anterior).
    anteriores = _pagos_no_plano_anterior(plano, coletado, pag_mes)
    for cid, pago_plano in cartao_via_plano.items():
        if ("cartao", cid) not in ids_presentes and pago_plano > 0.01 and cid in congelados and cid not in anteriores:
            info_c = congelados[cid]
            norm_inicio.append({
                "id": cid, "tipo": "cartao", "subtipo": "cartao", "name": info_c.get("name", "Cartão"),
                "saldo": _moeda(cartao_total.get(cid, pago_plano)), "parcela_minima": 0.0,
                "taxa_juros_mensal": float(info_c.get("taxa_juros_mensal") or TAXA_ROTATIVO_MEDIA_BCB),
                "recebe_extra": True, "desconto_folha": False, "atrasada": False, "dias_atraso": 0,
                "sistema": "ROTATIVO", "amortizacao_sac": 0.0,
            })

    # Empréstimo quitado NESTE mês via amortização extra do plano.
    for lid, pago_ex in emp_extra.items():
        if ("emprestimo", lid) not in ids_presentes and pago_ex > 0.01:
            cur.execute("SELECT name, tipo, taxa_juros_mensal, valor_parcela FROM loans WHERE id = %s", (lid,))
            row = cur.fetchone()
            norm_inicio.append({
                "id": lid, "tipo": "emprestimo", "subtipo": (row["tipo"] if row else "outro") or "outro",
                "name": row["name"] if row else "Empréstimo",
                "saldo": _moeda(pago_ex), "parcela_minima": 0.0,
                "taxa_juros_mensal": float(row["taxa_juros_mensal"] or 0.0) if row else 0.0,
                "recebe_extra": True, "desconto_folha": False, "atrasada": False, "dias_atraso": 0,
                "sistema": "PRICE", "amortizacao_sac": 0.0,
            })

    # Dívida com pessoa quitada NESTE mês (ex.: recebeu parcela + extra do plano).
    for pid, info_p in pessoa_pagos.items():
        if ("pessoa", pid) not in ids_presentes and info_p["valor"] > 0.01:
            cur.execute("SELECT person_name FROM personal_loans WHERE id = %s", (pid,))
            row = cur.fetchone()
            norm_inicio.append({
                "id": pid, "tipo": "pessoa", "subtipo": "pessoa",
                "name": row["person_name"] if row else "Pessoa",
                "saldo": _moeda(info_p["valor"]),
                "parcela_minima": _moeda(info_p["valor_previsto"]),
                "taxa_juros_mensal": 0.0,
                "recebe_extra": True, "desconto_folha": False, "atrasada": False, "dias_atraso": 0,
                "sistema": "SEM_JUROS", "amortizacao_sac": 0.0,
            })

    return norm_inicio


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

    Considera despesas comuns (exclui contas fixas, assinaturas, parcelas de empréstimo/pessoa,
    parcelamentos de fatura e lançamentos de saldo inicial de cartão).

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


# ─── Regras do dono que mudam a conta (FR-078, FR-079) ───────────────────────
# Folga, ritmo, ordem e gasto do dia a dia moram SÓ em ``nami_debt_plan``. "Minhas regras", o Hermes e a tela de
# dívidas leem e gravam a mesma linha; ``tools_instructions`` é só outra porta para ela.

# Nome da regra para quem usa -> coluna do plano.
CAMPOS_DE_REGRA = {
    "folga": "folga_mensal",
    "gasto_dia_a_dia": "gasto_dia_a_dia",
    "ritmo": "ritmo",
    "ordem": "ordem",
}


# O que só um salvamento de plano muda.
CAMPOS_SALVOS = ("ativo", "cartoes_congelados", "started_at", "divida_inicial_total", "extra_mensal")


class RegraNaoCabe(ValueError):
    """A regra faria o plano ativo parar de cobrir os juros; o texto pode ser mostrado ao dono."""


def _ritmo_da_regra(plano: dict) -> str:
    """Dizer qual dos três ritmos marcar (o personalizado não é um deles, então cai no padrão)."""
    return plano["ritmo"] if plano.get("ritmo") in RITMOS_PCT else RITMO_PADRAO


def piso_protegido(cur: Any) -> float:
    """Somar o que o dono protegeu por mês: o gasto do dia a dia nunca é calculado abaixo disso.

    O que já é conta fixa fica de fora, porque ela já é descontada da renda.
    """
    cur.execute("SELECT texto, valor FROM nami_instructions WHERE tipo = 'gasto_protegido' AND ativa AND valor IS NOT NULL")
    protegidos = cur.fetchall()
    if not protegidos:
        return 0.0
    cur.execute("SELECT name FROM subscriptions WHERE status = 'ativa' AND COALESCE(deleted, FALSE) = FALSE AND kind <> 'renda'")
    fixas = {_norm(r["name"]) for r in cur.fetchall()}
    return _moeda(sum(float(p["valor"]) for p in protegidos if _norm(p["texto"]) not in fixas))


def _foto_do_plano(plano: dict) -> dict:
    """Copiar o plano num formato que cabe no JSON do Desfazer."""
    return {
        "ativo": bool(plano["ativo"]),
        "ordem": plano["ordem"],
        "ritmo": plano["ritmo"],
        "extra_mensal": float(plano["extra_mensal"] or 0.0),
        "folga_mensal": float(plano["folga_mensal"]) if plano["folga_mensal"] is not None else None,
        "gasto_dia_a_dia": float(plano["gasto_dia_a_dia"]) if plano["gasto_dia_a_dia"] is not None else None,
        "divida_inicial_total": float(plano["divida_inicial_total"] or 0.0),
        "cartoes_congelados": plano["cartoes_congelados"] or {},
        "origem_perguntada": bool(plano["origem_perguntada"]),
        "origem_nota": plano["origem_nota"],
        "started_at": plano["started_at"].isoformat() if plano["started_at"] else None,
    }


def travar_plano(cur: Any) -> dict:
    """Travar a linha do plano: mudanças de regra, instrução e dica acontecem uma de cada vez."""
    cur.execute("INSERT INTO nami_debt_plan (id) VALUES (1) ON CONFLICT DO NOTHING")
    cur.execute("SELECT * FROM nami_debt_plan WHERE id = 1 FOR UPDATE")
    plano = dict(cur.fetchone())
    _completar_recibos_antigos(cur, _foto_do_plano(plano))
    return plano


# ─── Recibos do plano: cada um guarda o que a ação ESCOLHEU e nunca mais é remendado ──────────
# O plano depois de um Desfazer é refeito do zero: estado inicial + ações que ainda valem, em ordem (``refazer_plano``).

def _acoes_vivas(cur: Any) -> list[dict]:
    """Listar, em ordem, as ações que mudam o plano e ainda valem (salvar plano, regra e gasto protegido)."""
    cur.execute("SELECT u.token, u.seq, u.action, u.payload, u.created_at FROM nami_undo u "
                "LEFT JOIN nami_instructions i ON u.action = 'instruction' AND i.id = u.payload->>'id' "
                "WHERE u.undone_at IS NULL AND (u.action = 'debt_plan' OR i.tipo = 'gasto_protegido') ORDER BY u.seq")
    return [dict(r) for r in cur.fetchall()]


def _marca(tokens: list[str]) -> str:
    """Resumir um conjunto de ações vivas: o mesmo conjunto dá sempre a mesma marca."""
    return hashlib.sha256(",".join(sorted(tokens)).encode()).hexdigest()[:24]


def _completar_recibos_antigos(cur: Any, atual: dict) -> None:
    """Dar aos recibos da v0.84.1 (só ``antes``) o formato de hoje, antes de qualquer mudança nova.

    Naquela versão o ``antes`` de cada recibo vivo já era o resultado do vivo anterior. Então o "depois" de um é o
    "antes" do seguinte, e o do último é o plano de agora. Como eles não dizem o que foi escolhido, contam como se o
    dono tivesse escolhido tudo.
    """
    cur.execute("SELECT token, payload FROM nami_undo WHERE action = 'debt_plan' AND undone_at IS NULL AND NOT payload ? 'escolhas' "
                "ORDER BY seq")
    antigos = cur.fetchall()
    vivos: list[str] = []
    for i, r in enumerate(antigos):
        p = r["payload"]
        depois = antigos[i + 1]["payload"]["antes"] if i + 1 < len(antigos) else atual
        novo = {**p, "marcas": [_marca(vivos), _marca([*vivos, r["token"]])], "extras": [p["antes"]["extra_mensal"], depois["extra_mensal"]]}
        if p.get("campos"):
            novo["escolhas"] = {p["campos"][0]: p["depois"]}
        else:
            novo["escolhas"] = {c: depois[c] for c in (*CAMPOS_DE_ESCOLHA, "extra_mensal")}
            novo["salvo"] = {**{c: depois[c] for c in CAMPOS_SALVOS}, "gasto_medio": depois["gasto_dia_a_dia"]}
        vivos.append(r["token"])
        cur.execute("UPDATE nami_undo SET payload = %s WHERE token = %s", (psycopg2.extras.Json(novo), r["token"]))


def momento_do_plano(cur: Any, token: str, extra_antes: float) -> dict:
    """Anotar num recibo quais ações valiam antes e depois dele, com o valor extra de cada momento.

    Serve para o Desfazer devolver o valor exato que já esteve em uso, e não um parecido recalculado com a renda de hoje.
    Chamar depois de gravar a mudança e antes de gravar o recibo.
    """
    vivas = [a["token"] for a in _acoes_vivas(cur)]
    return {"marcas": [_marca(vivas), _marca([*vivas, token])], "extras": [extra_antes, _foto_do_plano(_ler_plano(cur))["extra_mensal"]]}


def _guardar_desfazer_plano(cur: Any, antes: dict, payload: dict) -> str:
    """Gravar o recibo de uma mudança no plano e devolver o token."""
    token = str(uuid.uuid4())
    cur.execute("INSERT INTO nami_undo (token, action, payload) VALUES (%s, 'debt_plan', %s)", (token, psycopg2.extras.Json(
        {"antes": antes, **payload, **momento_do_plano(cur, token, antes["extra_mensal"])})))
    return token


def linha_do_tempo_do_plano(cur: Any) -> tuple[dict, list[dict]]:
    """Ler o estado inicial do plano e as ações vivas que o mudaram, em ordem."""
    cur.execute("SELECT payload->'antes' AS antes FROM nami_undo WHERE action = 'debt_plan' AND payload ? 'escolhas' ORDER BY seq LIMIT 1")
    primeira = cur.fetchone()
    return (primeira["antes"] if primeira else _foto_do_plano(_ler_plano(cur))), _acoes_vivas(cur)


def refazer_plano_on_cursor(cur: Any, today: date) -> tuple[dict, dict]:
    """Refazer o plano com as ações que ainda valem (chamar depois de marcar o recibo como desfeito).

    Args:
        cur: Cursor com o plano já travado.
        today: Hoje em America/Sao_Paulo.

    Returns:
        ``(foto de antes, foto de depois)``.
    """
    antes = _foto_do_plano(_ler_plano(cur))
    base, vivas = linha_do_tempo_do_plano(cur)
    novo = refazer_plano(base, [a["payload"] for a in vivas if a["action"] == "debt_plan"])
    recalcular = False
    if novo["ativo"] and novo["ritmo"] != "personalizado":
        # Este mesmo conjunto de ações já esteve em uso? Então vale o valor extra daquele momento.
        marca = _marca([a["token"] for a in vivas])
        cur.execute("SELECT payload FROM nami_undo WHERE payload->'marcas' ? %s ORDER BY seq DESC LIMIT 1", (marca,))
        if achado := cur.fetchone():
            p = achado["payload"]
            novo["extra_mensal"] = p["extras"][1 if p["marcas"][1] == marca else 0]
        else:
            recalcular = True
    cur.execute(
        """
        UPDATE nami_debt_plan
           SET ativo = %s, ordem = %s, ritmo = %s, extra_mensal = %s, folga_mensal = %s, gasto_dia_a_dia = %s,
               divida_inicial_total = %s, cartoes_congelados = %s, origem_perguntada = %s, origem_nota = %s,
               started_at = %s, updated_at = clock_timestamp()
         WHERE id = 1
        """,
        (novo["ativo"], novo["ordem"], novo["ritmo"], novo["extra_mensal"], novo["folga_mensal"], novo["gasto_dia_a_dia"],
         novo["divida_inicial_total"], psycopg2.extras.Json(novo["cartoes_congelados"]), novo["origem_perguntada"],
         novo["origem_nota"], novo["started_at"]),
    )
    if recalcular:
        recalcular_plano_on_cursor(cur, today)
    return antes, _foto_do_plano(_ler_plano(cur))


def _regras_mexeram_depois(cur: Any, acao: dict) -> bool:
    """Dizer se alguma regra ou plano mudou, ou foi desfeito, depois de um pagamento.

    Sem isso o valor extra é de antes do pagamento, e desfazê-lo não pode mexer nele.
    """
    cur.execute("SELECT 1 FROM nami_undo WHERE (action = 'debt_plan' OR payload ? 'marcas') AND (seq > %s OR undone_at > %s) LIMIT 1",
                (acao["seq"], acao["created_at"]))
    return cur.fetchone() is not None


def escolha_do_dono(cur: Any, regra: str) -> bool:
    """Dizer se vale uma escolha do próprio dono para a regra, feita em qualquer porta (tela, conversa ou plano)."""
    campo = CAMPOS_DE_REGRA[regra]
    ultima = next((a["payload"] for a in reversed(_acoes_vivas(cur)) if campo in a["payload"].get("escolhas", {})), None)
    if ultima is None:
        return False
    if "origem" in ultima:
        return ultima["origem"] == "dono"
    # Salvamento do plano. O padrão também conta quando ele tocou na opção; vazio é "a Nami escolhe".
    return ultima["escolhas"][campo] is not None


def capacidade_on_cursor(
    cur: Any,
    today: date,
    plano: dict,
    coletado: dict,
    *,
    renda: float | None = None,
    contas_fixas: float | None = None,
    gasto: float | None = None,
    folga: float | None = None,
    sobra_real: float | None = None,
) -> dict:
    """Calcular o que cabe no mês com as regras do dono: a conta ÚNICA do plano de dívidas e das metas.

    O que o plano leva como extra sai do que as metas podem prometer, e a folga e o gasto protegido saem dos dois.

    Args:
        cur: Cursor aberto (RealDictCursor).
        today: Hoje em America/Sao_Paulo.
        plano: Linha de ``nami_debt_plan``.
        coletado: Resposta de ``_coletar_dividas``.
        renda: Renda por mês no lugar da cadastrada (simulação).
        contas_fixas: Contas fixas por mês no lugar das cadastradas (simulação).
        gasto: Gasto do dia a dia no lugar do guardado.
        folga: Folga no lugar da guardada.
        sobra_real: Quanto sobrou de verdade por mês, antes das dívidas. Quando informado, vale no lugar de renda menos contas.

    Returns:
        O dicionário de ``calcular_o_que_cabe`` com ``gasto_origem`` ("informado", "plano", "historico" ou "sem_historico"),
        ``renda_cadastrada``, ``contas_cadastradas``, ``media_gasto`` e ``meses_media``.
    """
    renda_cad, fixas_cad = _renda_e_fixas_mensais(cur)
    media, meses = _estimar_gasto_dia_a_dia(cur, today)
    folha = sum(e["valor_por_mes"] for e in coletado["emprestimos"] if e["desconto_folha"])
    entra = max((float(renda) if renda is not None else renda_cad) - folha, 0.0)
    fixas = float(contas_fixas) if contas_fixas is not None else fixas_cad
    # Gasto do dia a dia: argumento > salvo no plano > histórico dos últimos 3 meses > perguntar (FR-067).
    guardado = plano.get("gasto_dia_a_dia")
    escolhido, origem = (
        (max(float(gasto), 0.0), "informado") if gasto is not None
        else (max(float(guardado), 0.0), "plano") if guardado is not None
        else (media, "historico") if media is not None else (0.0, "sem_historico")
    )
    if folga is None and plano.get("folga_mensal") is not None:
        folga = float(plano["folga_mensal"])
    if sobra_real is not None:
        # A folga padrão é parte da renda cadastrada; o gasto real volta à conta para dar lugar ao que o dono escolheu.
        folga = folga if folga is not None else round(entra * DEFAULT_FOLGA_PCT, 2)
        entra, fixas = max(sobra_real + (media or 0.0) - folha, 0.0), 0.0
    capacidade = calcular_o_que_cabe(
        renda=entra,
        contas_fixas=fixas,
        parcelas_obrigatorias=(
            sum(e["valor_por_mes"] for e in coletado["emprestimos"] if not e["desconto_folha"])
            + sum(p["valor_por_mes"] for p in coletado["pessoas"] if p["tem_agenda"])
        ),
        # O que o dono protegeu nunca fica de fora da conta, mesmo que o gasto informado seja menor.
        gasto_dia_a_dia=max(escolhido, piso_protegido(cur)),
        folga=folga,
        folga_pct=DEFAULT_FOLGA_PCT,
    )
    return {**capacidade, "gasto_origem": origem, "renda_cadastrada": renda_cad, "contas_cadastradas": fixas_cad,
            "media_gasto": media, "meses_media": meses}


def _extra_pelas_regras(cur: Any, today: date, plano: dict) -> tuple[list[dict], dict, float]:
    """Calcular o valor extra por mês com as regras de agora.

    Returns:
        ``(dívidas do plano, capacidade, extra)``.
    """
    coletado = _coletar_dividas(cur, today, plano)
    capacidade = capacidade_on_cursor(cur, today, plano, coletado)
    if plano["ritmo"] == "personalizado":
        extra = float(plano["extra_mensal"] or 0.0)
    else:
        extra = _moeda(capacidade["cabe_extra_positivo"] * RITMOS_PCT[plano["ritmo"]])
    return coletado["do_plano"], capacidade, extra


def recalcular_plano_on_cursor(cur: Any, today: date, conferir: bool = False) -> None:
    """Atualizar o valor extra do plano ativo depois que uma regra mudou.

    Args:
        cur: Cursor com o plano já travado.
        today: Hoje em America/Sao_Paulo.
        conferir: True ao criar uma regra; False ao desfazer, que volta a um estado que já valeu.

    Raises:
        RegraNaoCabe: Com ``conferir``, se o plano deixaria de cobrir os juros (FR-068).
    """
    plano = _ler_plano(cur)
    # Sem plano ativo não há valor combinado; no ritmo personalizado, quem escolheu o valor foi o dono.
    if not plano["ativo"] or plano["ritmo"] == "personalizado":
        return
    dividas, capacidade, extra = _extra_pelas_regras(cur, today, plano)
    # Com tudo quitado não há juros para conferir, mas o valor acompanha a regra: desfazer o pagamento traz a dívida de volta.
    if conferir and dividas:
        sim = simular_quitacao(dividas, extra_mensal=extra, ordem=plano["ordem"], hoje=today)
        if capacidade["cabe_extra"] < -0.005 or not sim["cobre_juros"] or not sim["quitavel"]:
            raise RegraNaoCabe("Com essa regra, o seu plano de dívidas deixaria de cobrir os juros. Nada mudou.")
    cur.execute("UPDATE nami_debt_plan SET extra_mensal = %s, updated_at = clock_timestamp() WHERE id = 1", (extra,))


def mudar_regra_on_cursor(cur: Any, regra: str, valor: Any, today: date, origem: str = "dono") -> str | None:
    """Gravar uma regra de cálculo e devolver o token do Desfazer (None se já era assim).

    Args:
        cur: Cursor aberto; trava o plano.
        regra: Chave de ``CAMPOS_DE_REGRA``.
        valor: Valor já conferido (None volta ao padrão em folga e gasto).
        today: Hoje em America/Sao_Paulo.
        origem: ``dono``, ``dica`` (sugestão aceita) ou ``padrao`` (o dono devolveu a escolha para a Nami). Só ``dono``
            impede uma sugestão contrária.

    Raises:
        RegraNaoCabe: Se o plano ativo deixaria de cobrir os juros.
    """
    campo = CAMPOS_DE_REGRA[regra]
    antes = _foto_do_plano(travar_plano(cur))
    if antes[campo] == valor:
        return None
    # `campo` vem do mapa fixo acima, nunca de quem chamou.
    cur.execute(f"UPDATE nami_debt_plan SET {campo} = %s, updated_at = clock_timestamp() WHERE id = 1", (valor,))
    recalcular_plano_on_cursor(cur, today, conferir=True)
    return _guardar_desfazer_plano(cur, antes, {"campos": [campo], "depois": valor, "origem": origem, "escolhas": {campo: valor}})


def numeros_do_plano_on_cursor(cur: Any, today: date) -> dict | None:
    """Resumir o plano com as regras de agora (para mostrar o efeito de uma sugestão); None sem dívida."""
    plano = _ler_plano(cur)
    dividas, _, extra = _extra_pelas_regras(cur, today, plano)
    if not dividas:
        return None
    sim = simular_quitacao(dividas, extra_mensal=extra, ordem=plano["ordem"], hoje=today)
    return {"extra_mensal": extra, "quitavel": sim["quitavel"], "meses": sim["meses_total"],
            "data_termino": sim["data_termino"], "juros_total": sim["juros_total"]}


# ─── Integração com o plano do mês (`tools_plan.get_month_plan`) ─────────────

def _tem_fatura_cobrada(faturas: list[dict], desde: date | None) -> bool:
    """Dizer se há fatura atrasada que ainda é cobrada (venceu do recomeço para cá)"""
    return any(f["status"] == "atrasada" and f["restante"] > 0 and not antes_do_recomeco(date.fromisoformat(f["due"]), desde) for f in faturas)


def debt_plan_month_effect(
    year: int,
    month: int,
    today: date,
    since: date | None = None,
    estimativa: bool = False,
    recomeco: date | None = None,
) -> dict:
    """Calcular o impacto das dívidas e do plano de quitação no plano do mês (FR-050, FR-055, FR-066, FR-071).

    Chamada por ``tools_plan.get_month_plan``. Garante:
      * Parcelas de empréstimo em aberto até o fim do mês corrente (inclusive atrasadas de meses
        anteriores!) entram em ``emprestimos_pendentes`` e ``a_pagar``.
      * Amortização extra (``loan_due IS NULL``) nunca marca a parcela normal do mês como paga.
      * Empréstimo com ``desconto_folha=TRUE`` entra em ``desconto_folha`` (abate da renda) e nunca em ``a_pagar``.
      * Dívida com pessoa agendada entra em ``emprestimos_pendentes`` e ``a_pagar``; extra em pessoa
        pago com Despesa solta a reserva extra na mesma medida (delta R$ 0).
      * Cartão congelado no plano ativo sai da fatura cheia em ``a_pagar`` e entra só com a parte
        restante do mês do plano (delta R$ 0 ao pagar). As faturas das compras feitas depois do
        congelamento voltam em ``faturas_fora_do_plano`` para "A pagar" listar como conta normal.
      * Empréstimo que saiu da folha neste mês (``folha_ate``) segue descontando da renda a parcela
        que já tinha saído do salário.

    Args:
        year: Ano do plano.
        month: Mês do plano (1 a 12).
        today: Data atual em America/Sao_Paulo.
        since: Data de "Recomeçar de hoje", se houver.
        estimativa: True no mês de começo/recomeço depois do dia 1.
        recomeco: Data de "Recomeçar de hoje" em qualquer mês: parcela anterior a ela não volta a ser cobrada na virada do mês.

    Returns:
        Dicionário com ``emprestimos_pendentes``, ``desconto_folha``, ``dividas_plano_mes``,
        ``a_pagar``, ``cartoes_no_plano``, ``faturas_fora_do_plano``, ``tem_divida_atrasada``, ``tem_parcela_divida_mes``.
    """
    ensure_schema()
    # Vencimento anterior ao "Recomeçar de hoje" não volta a ser cobrado, nem quando o mês vira (FR-022).
    corte = recomeco or since
    is_current = (year, month) == (today.year, today.month)
    is_future = (year, month) > (today.year, today.month)
    if not is_current and not is_future:
        return {
            "emprestimos_pendentes": 0.0,
            "desconto_folha": 0.0,
            "dividas_plano_mes": 0.0,
            "a_pagar": [],
            "cartoes_no_plano": set(),
            "faturas_fora_do_plano": {},
            "tem_divida_atrasada": False,
            "tem_parcela_divida_mes": False,
        }

    mes_key = f"{year}-{month:02d}"
    fim_mes = date(year, month, monthrange(year, month)[1])
    horizonte = today + timedelta(days=_A_PAGAR_DIAS)
    emprestimos_pendentes = 0.0
    desconto_folha_total = 0.0
    dividas_plano_mes = 0.0
    a_pagar: list[dict] = []
    cartoes_no_plano: set[str] = set()
    faturas_fora_do_plano: dict[str, list[dict]] = {}
    tem_atrasada = False
    tem_parcela_mes = False

    with cursor_dict() as cur:
        plano = _ler_plano(cur)
        mes_state = _ler_mes(cur, mes_key)
        pag_mes = _pagamentos_do_mes(cur, year, month, mes_state, plano)
        cartao_total = pag_mes["cartao_total"]
        cartao_via_plano = pag_mes["cartao_via_plano"]
        emp_extra_pagos = pag_mes["emp_extra"]
        pessoa_pagos = pag_mes["pessoa"]

        # 1) Empréstimos ativos (FR-050)
        cur.execute(
            """
            SELECT id, name, tipo, sistema_amortizacao, valor_original, taxa_juros_mensal,
                   num_parcelas_total, parcelas_pagas, valor_parcela,
                   COALESCE(amortizacao_extra, 0) AS amortizacao_extra,
                   primeiro_vencimento, desconto_folha, status, folha_ate
              FROM loans
             WHERE status = 'ativo' AND COALESCE(deleted, FALSE) = FALSE
            """
        )
        loans_rows = cur.fetchall()
        # Somente pagamentos de parcela normal (loan_due NOT NULL); amortização extra tem loan_due NULL!
        cur.execute(
            """
            SELECT loan_id, loan_due
              FROM transactions
             WHERE deleted = FALSE AND loan_id IS NOT NULL AND loan_due IS NOT NULL
            """
        )
        paid_dues_loan: dict[str, set[date]] = {}
        for r in cur.fetchall():
            paid_dues_loan.setdefault(r["loan_id"], set()).add(r["loan_due"])

        for l in loans_rows:
            pv = l.get("primeiro_vencimento")
            n = int(l.get("num_parcelas_total") or 0)
            pagos_deste = paid_dues_loan.get(l["id"], set())
            abertas = loan_open_dues(l, pagos_deste)
            cobradas = loan_charged_dues(l, pagos_deste, corte)
            folha_ate = l.get("folha_ate")
            if not l.get("desconto_folha") and folha_ate is not None and pv is not None and n > 0:
                # Mês da troca de folha para conta: a parcela deste mês que já saiu do salário continua
                # descontando a renda, então trocar a forma de pagar não mexe no "livre".
                achado_f = loan_due_for_month(l, year, month)
                if (
                    achado_f is not None and achado_f not in abertas and achado_f[1] <= folha_ate
                    and achado_f[1] not in pagos_deste and not antes_do_recomeco(achado_f[1], corte)
                ):
                    pmt_f = loan_installment_at(l, achado_f[0])
                    if pmt_f > 0:
                        tem_parcela_mes = True
                        desconto_folha_total += pmt_f
            saldo = loan_balance_value(l)
            if saldo <= 0.01:
                continue
            if pv is None or n <= 0:
                continue

            if l.get("desconto_folha") or is_future:
                # Desconto em folha ou mês futuro: considera só a parcela que vence neste mês.
                achado = loan_due_for_month(l, year, month)
                if achado not in cobradas:
                    continue
                idx, _ = achado
                # Valor pelo número da parcela; 0 quer dizer que o empréstimo já acabou antes dela.
                pmt = loan_installment_at(l, idx)
                if pmt <= 0:
                    continue
                tem_parcela_mes = True
                if l.get("desconto_folha"):
                    desconto_folha_total += pmt
                else:
                    emprestimos_pendentes += pmt
                continue

            # Mês corrente (fora da folha): inclui parcelas abertas vencendo até o fim do mês,
            # inclusive atrasadas de meses anteriores (FR-050).
            for idx, due in cobradas:
                if due > fim_mes:
                    break
                pmt = loan_installment_at(l, idx)
                if pmt <= 0:
                    continue
                tem_parcela_mes = True
                emprestimos_pendentes += pmt
                atrasada = due < today
                if atrasada:
                    tem_atrasada = True
                if atrasada or due <= horizonte:
                    a_pagar.append({
                        "kind": "emprestimo",
                        "id": l["id"],
                        "name": l["name"],
                        "valor": pmt,
                        "due": due.isoformat(),
                        "status": "atrasada" if atrasada else "pendente",
                        "parcela_numero": idx + 1,
                        "num_parcelas": n,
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
            if due is None or antes_do_recomeco(due, corte):
                continue
            pmt = personal_loan_monthly_value(p)
            if pmt <= 0:
                continue
            tem_parcela_mes = True
            if (year, month) in paid_months_pessoa.get(p["id"], set()):
                continue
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

        # Mantém reservado qualquer pagamento de pessoa agendada feito no mês SEM Despesa (delta R$ 0).
        for info in pessoa_pagos.values():
            if info["valor_previsto"] > 0 and info["sem_despesa"] > 0:
                dividas_plano_mes += min(float(info["sem_despesa"]), float(info["valor_previsto"]))

        # 3) Plano de quitação ativo (FR-066 / FR-071 / SC-016)
        if plano.get("ativo"):
            coletado = _coletar_dividas(cur, today, plano)
            if any(c["atrasada"] for c in coletado["cartoes"]):
                tem_atrasada = True
            congelados = _cartoes_congelados(plano)
            cartoes_no_plano = set(congelados.keys())
            # Faturas das compras feitas depois do congelamento: são contas normais e voltam para "A pagar".
            for cid, info_c in congelados.items():
                _, novas = razao_do_cartao(_leitor(cur), cid, info_c)
                faturas_fora_do_plano[cid] = novas
                if is_current and _tem_fatura_cobrada(novas, corte):
                    tem_atrasada = True
            norm_inicio = _montar_norm_inicio(cur, plano, coletado, pag_mes)

            pagos_antes = _pagos_no_plano_anterior(plano, coletado, pag_mes)

            if norm_inicio or pagos_antes:
                apenas_minimo = mes_state["modo"] == "minimo"
                sim = simular_quitacao(
                    norm_inicio,
                    extra_mensal=float(plano.get("extra_mensal") or 0.0),
                    ordem=plano.get("ordem") or ORDEM_PADRAO,
                    hoje=today,
                    apenas_minimo_mes_atual=apenas_minimo,
                )
                # Cartão: parte do mês segue reservada mesmo depois da transferência (FR-071).
                # Compra deste mês já está no gasto, então a reserva só cobre dívida de meses anteriores.
                cobertura = _cobertura_dos_cartoes(cur, congelados, year, month, today, since)
                parte_cartoes = {d["id"]: d["total_mes_1"] for d in sim["cronograma_dividas"] if d["tipo"] == "cartao"}
                parte_cartoes.update(pagos_antes)
                pago_cartoes = {cid: v for cid, v in cartao_via_plano.items() if cid in congelados}
                reserva_cartoes = max(_sem_o_que_ja_e_gasto(parte_cartoes, cobertura), _sem_o_que_ja_e_gasto(pago_cartoes, cobertura))
                # Empréstimo extra: vira Despesa ao pagar, então a reserva é solta na mesma medida (SC-016).
                pago_emp_extra_total = sum(emp_extra_pagos.values())
                reserva_emp_extra = max(sim["parte_mes_emprestimos_extra"] - pago_emp_extra_total, 0.0)
                # Pessoa extra: se foi pago com Despesa (acima da parcela normal), solta a reserva extra!
                pago_pes_extra_despesa = sum(
                    max(float(info["com_despesa"]) - float(info["valor_previsto"]), 0.0)
                    for info in pessoa_pagos.values()
                )
                reserva_pes_extra = max(sim["parte_mes_pessoas_extra"] - pago_pes_extra_despesa, 0.0)
                dividas_plano_mes += reserva_cartoes + reserva_emp_extra + reserva_pes_extra
                # A parte do mês existe mesmo quando a reserva dela é zero por já estar no gasto.
                if sum(parte_cartoes.values()) + sum(pago_cartoes.values()) + reserva_emp_extra + reserva_pes_extra > 0:
                    tem_parcela_mes = True

                # Em "A pagar" do Início: para cartão congelado no plano, mostra só a parte restante do mês
                # (nunca a fatura atrasada inteira de R$ 8.000!).
                if is_current:
                    cartao_por_id = {c["id"]: c for c in coletado["cartoes"]}
                    for item_c in sim["cronograma_dividas"]:
                        if item_c["tipo"] != "cartao" or item_c["id"] not in cartoes_no_plano:
                            continue
                        planejado_c = float(item_c["total_mes_1"])
                        ja_pago_c = float(cartao_total.get(item_c["id"], 0.0))
                        restante_c = _moeda(max(planejado_c - ja_pago_c, 0.0))
                        if restante_c <= 0.01:
                            continue
                        c_info = cartao_por_id.get(item_c["id"])
                        due_dia = _clamp_day(year, month, int(c_info["due_day"])) if c_info else fim_mes
                        # Venceu antes do recomeço: a parte combinada continua reservada no livre e em Minhas dívidas, mas a
                        # próxima cobrança só aparece no vencimento do mês que vem.
                        if antes_do_recomeco(due_dia, corte):
                            continue
                        atrasada_c = bool(c_info and (c_info["atrasada"] or (c_info["situacao"] == "antes_do_recomeco" and due_dia < today)))
                        a_pagar.append({
                            "kind": "fatura",
                            "id": item_c["id"],
                            "name": f"Fatura {item_c['name']}",
                            "valor": restante_c,
                            "due": due_dia.isoformat(),
                            "status": "atrasada" if atrasada_c else "pendente",
                            # Chave própria: a mesma fatura pode aparecer ao lado, com as compras novas.
                            "invoice": f"plano-{mes_key}",
                            "plano_divida": True,
                        })
        else:
            # Mesmo sem plano salvo, verifica se há fatura atrasada para o atalho no Início (FR-059).
            cur.execute("SELECT id FROM credit_cards WHERE status = 'ativo'")
            for c in cur.fetchall():
                inv_res = get_card_invoices(c["id"], months=0)
                if inv_res.get("status") == "ok" and _tem_fatura_cobrada(inv_res["invoices"], corte):
                    tem_atrasada = True
                    break

    return {
        "emprestimos_pendentes": _moeda(emprestimos_pendentes),
        "desconto_folha": _moeda(desconto_folha_total),
        "dividas_plano_mes": _moeda(dividas_plano_mes),
        "a_pagar": a_pagar,
        "cartoes_no_plano": cartoes_no_plano,
        "faturas_fora_do_plano": faturas_fora_do_plano,
        "tem_divida_atrasada": tem_atrasada,
        "tem_parcela_divida_mes": tem_parcela_mes,
    }


# ─── Tools públicas (API + Chat/MCP) ─────────────────────────────────────────

@com_banco
def get_debts_overview() -> dict:
    """Visão única "Minhas dívidas": cartões, empréstimos e dívidas com pessoas (FR-052, SC-013).

    Mostra no topo o total devido, quanto sai por mês, quanto já foi pago neste mês e em que
    data tudo acaba no ritmo atual, além de cada dívida com saldo, valor mensal, pago no mês,
    parte restante, término, atraso e estimativa de custo do atraso.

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
        pag_mes = _pagamentos_do_mes(cur, today.year, today.month, mes_state, plano)
        norm_inicio = _montar_norm_inicio(cur, plano, coletado, pag_mes) if plano.get("ativo") else coletado["normalizadas"]

    cartoes = coletado["cartoes"]
    emprestimos = coletado["emprestimos"]
    pessoas = coletado["pessoas"]
    norm = coletado["do_plano"]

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
    total_parcelas_fatura = _moeda(sum(c["valor_por_mes"] for c in cartoes))
    extra_ativo = float(plano["extra_mensal"] or 0.0) if plano.get("ativo") else 0.0
    apenas_minimo = mes_state["modo"] == "minimo"

    # Simulação sobre o saldo atual para datas de término e próximo marco.
    sim_atual = simular_quitacao(
        norm,
        extra_mensal=extra_ativo,
        ordem=plano.get("ordem") or ORDEM_PADRAO,
        hoje=today,
        apenas_minimo_mes_atual=apenas_minimo,
    )
    # Simulação sobre o início do mês para saber exatamente a parte combinada deste mês (estável antes e depois de pagar).
    sim_inicio = simular_quitacao(
        norm_inicio,
        extra_mensal=extra_ativo,
        ordem=plano.get("ordem") or ORDEM_PADRAO,
        hoje=today,
        apenas_minimo_mes_atual=apenas_minimo,
    ) if plano.get("ativo") else sim_atual

    cron_inicio = {(c["tipo"], c["id"]): c for c in sim_inicio["cronograma_dividas"]}
    cron_atual = {(c["tipo"], c["id"]): c for c in sim_atual["cronograma_dividas"]}

    # Enriquecer cada dívida com o que já foi pago no mês e o que realmente vence/falta NESTE mês.
    # Parcelas que só vencem a partir do mês seguinte não entram em parte_mes_restante nem em proximo_passo_mes.
    devido_mes = coletado["devido_mes_atual"]
    tem_cobranca_pessoa = coletado["tem_cobranca_pessoa"]
    pago_mes_total = 0.0
    parte_mes_restante_total = 0.0
    congelados = _cartoes_congelados(plano)
    fora_do_plano = {c["id"] for c in cartoes if plano.get("ativo") and c["id"] not in congelados}
    pagos_antes = _pagos_no_plano_anterior(plano, coletado, pag_mes)
    restante_parc_loan: dict[str, float] = {}
    restante_ex_loan: dict[str, float] = {}
    restante_parc_pessoa: dict[str, float] = {}

    for c in cartoes:
        pago_c = _moeda(pag_mes["cartao_total"].get(c["id"], 0.0))
        ci = cron_inicio.get(("cartao", c["id"]))
        if plano.get("ativo") and ci:
            planejado_c = _moeda(ci["total_mes_1"])
        elif c["id"] in pagos_antes:
            # Quitado neste mês pelo plano anterior: a parte dele é o que já foi pago.
            planejado_c = _moeda(pagos_antes[c["id"]])
        else:
            # Fatura recém-parcelada com 1ª parcela no mês seguinte tem devido_mes == 0 neste mês.
            planejado_c = _moeda(devido_mes["cartoes"].get(c["id"], 0.0))
        restante_c = _moeda(max(planejado_c - pago_c, 0.0))
        c["pago_mes"] = pago_c
        c["parte_mes_plano"] = planejado_c
        c["parte_mes_restante"] = restante_c
        c["mes_quitado"] = planejado_c > 0 and restante_c <= 0.01
        # Cartão fora do plano mostra a conta dele, mas não soma nos totais do plano.
        if c["id"] not in fora_do_plano:
            pago_mes_total += pago_c
            parte_mes_restante_total += restante_c

    for e in emprestimos:
        pago_parc = _moeda(pag_mes["emp_parcela"].get(e["id"], 0.0))
        pago_ex = _moeda(pag_mes["emp_extra"].get(e["id"], 0.0))
        pago_e = _moeda(pago_parc + pago_ex)
        ci = cron_inicio.get(("emprestimo", e["id"]))
        if e["desconto_folha"]:
            planejado_e = 0.0
            r_parc = 0.0
            r_ex = 0.0
            restante_e = 0.0
        else:
            r_parc = _moeda(devido_mes["emprestimos"].get(e["id"], 0.0))
            extra_plan_e = _moeda(ci["extra_mes_1"]) if (plano.get("ativo") and ci) else 0.0
            r_ex = _moeda(max(extra_plan_e - pago_ex, 0.0))
            planejado_e = _moeda(pago_parc + r_parc + extra_plan_e)
            restante_e = _moeda(r_parc + r_ex)
        restante_parc_loan[e["id"]] = r_parc
        restante_ex_loan[e["id"]] = r_ex
        e["pago_mes"] = pago_e
        e["pago_mes_parcela"] = pago_parc
        e["pago_mes_extra"] = pago_ex
        e["parte_mes_plano"] = planejado_e
        e["parte_mes_restante"] = restante_e
        e["mes_quitado"] = planejado_e > 0 and restante_e <= 0.01
        if not e["desconto_folha"]:
            pago_mes_total += pago_e
            parte_mes_restante_total += restante_e

    for p in pessoas:
        info_p = pag_mes["pessoa"].get(p["id"], {})
        pago_p = _moeda(info_p.get("valor", 0.0))
        ci = cron_inicio.get(("pessoa", p["id"]))
        extra_plan_p = _moeda(ci["extra_mes_1"]) if (plano.get("ativo") and ci) else 0.0
        parc_mes_p = _moeda(p["valor_por_mes"]) if tem_cobranca_pessoa.get(p["id"]) else 0.0
        planejado_p = _moeda(parc_mes_p + extra_plan_p)
        restante_p = _moeda(max(planejado_p - pago_p, 0.0))
        restante_parc_pessoa[p["id"]] = _moeda(max(parc_mes_p - pago_p, 0.0))
        p["pago_mes"] = pago_p
        p["parte_mes_plano"] = planejado_p
        p["parte_mes_restante"] = restante_p
        p["mes_quitado"] = planejado_p > 0 and restante_p <= 0.01
        pago_mes_total += pago_p
        parte_mes_restante_total += restante_p

    # Também soma pagamentos de dívidas que zeraram NESTE mês (já não estão em cartoes/emprestimos/pessoas).
    ids_ativos = {("cartao", c["id"]) for c in cartoes} | {("emprestimo", e["id"]) for e in emprestimos} | {("pessoa", p["id"]) for p in pessoas}
    for cid, v in pag_mes["cartao_total"].items():
        if ("cartao", cid) not in ids_ativos and (cid in congelados or not plano.get("ativo")):
            pago_mes_total += v
    for lid, v in pag_mes["emp_parcela"].items():
        if ("emprestimo", lid) not in ids_ativos:
            pago_mes_total += v
    for lid, v in pag_mes["emp_extra"].items():
        if ("emprestimo", lid) not in ids_ativos:
            pago_mes_total += v
    for pid, info_p in pag_mes["pessoa"].items():
        if ("pessoa", pid) not in ids_ativos:
            pago_mes_total += float(info_p["valor"])

    pago_mes_total = _moeda(pago_mes_total)
    parte_mes_restante_total = _moeda(parte_mes_restante_total)

    # Sem plano ativo, "por mês" soma apenas compromissos mensais recorrentes (não joga fatura atrasada à vista como mensal).
    total_por_mes_recorrente = _moeda(total_parcelas_manuais + total_parcelas_fatura + total_desconto_folha)
    total_atrasado_avista = _moeda(sum(
        sum(float(f["restante"]) for f in c["faturas_atrasadas"])
        for c in cartoes if c["atrasada"] and not plano.get("ativo")
    ))

    total_por_mes_sem_folha = _moeda(
        sim_inicio["parte_mes_total"]
        if plano.get("ativo")
        else total_parcelas_manuais + total_parcelas_fatura
    )
    total_por_mes = _moeda(total_por_mes_sem_folha + total_desconto_folha)

    atrasadas = [d for d in (*cartoes, *emprestimos, *pessoas) if d["atrasada"]]
    custo_atraso_mensal = _moeda(sum(
        float(c["custo_atraso"]["custo_por_mes"]) for c in cartoes if c.get("custo_atraso")
    ))

    # Próximo passo concreto do mês (nunca inclui parcela que só vence no mês seguinte):
    # 1) Atrasadas (cartão antes, depois empréstimo, depois pessoa);
    # 2) Parcelas que vencem dentro deste mês;
    # 3) Parte/extra restante do plano ativo.
    proximo_passo_mes = None
    for c in sorted(
        [x for x in cartoes if x["atrasada"] and (not plano.get("ativo") or x["parte_mes_restante"] > 0.01)],
        key=lambda x: -x["taxa_juros_mensal"],
    ):
        val_c = c["parte_mes_restante"] if plano.get("ativo") else _moeda(sum(float(f["restante"]) for f in c["faturas_atrasadas"]))
        if val_c > 0.01:
            proximo_passo_mes = {
                "id": c["id"], "tipo": "cartao", "acao_tipo": "cartao", "name": c["name"],
                "valor_restante": val_c, "motivo": "atrasada",
            }
            break
    if proximo_passo_mes is None:
        for e in sorted(
            [x for x in emprestimos if not x["desconto_folha"] and x["atrasada"] and restante_parc_loan[x["id"]] > 0.01],
            key=lambda x: x["proximo_vencimento"] or "9999-99-99",
        ):
            proximo_passo_mes = {
                "id": e["id"], "tipo": "emprestimo", "acao_tipo": "emprestimo", "name": e["name"],
                "valor_restante": _moeda(min(restante_parc_loan[e["id"]], e["valor_por_mes"])),
                "motivo": "atrasada",
            }
            break
    if proximo_passo_mes is None:
        for p in sorted(
            [x for x in pessoas if x["atrasada"] and x["parte_mes_restante"] > 0.01],
            key=lambda x: x["proximo_vencimento"] or "9999-99-99",
        ):
            proximo_passo_mes = {
                "id": p["id"], "tipo": "pessoa", "acao_tipo": "pessoa", "name": p["name"],
                "valor_restante": p["parte_mes_restante"], "motivo": "atrasada",
            }
            break
    if proximo_passo_mes is None:
        # Parcelas regulares que vencem neste mês (empréstimo ou pessoa).
        cand_parcelas: list[tuple[str, dict]] = []
        for e in emprestimos:
            if not e["desconto_folha"] and restante_parc_loan[e["id"]] > 0.01:
                cand_parcelas.append((e["proximo_vencimento"] or "9999-99-99", {
                    "id": e["id"], "tipo": "emprestimo", "acao_tipo": "emprestimo", "name": e["name"],
                    "valor_restante": _moeda(min(restante_parc_loan[e["id"]], e["valor_por_mes"])),
                    "motivo": "parcela",
                }))
        for p in pessoas:
            if tem_cobranca_pessoa.get(p["id"]) and restante_parc_pessoa[p["id"]] > 0.01:
                cand_parcelas.append((p["proximo_vencimento"] or "9999-99-99", {
                    "id": p["id"], "tipo": "pessoa", "acao_tipo": "pessoa", "name": p["name"],
                    "valor_restante": restante_parc_pessoa[p["id"]],
                    "motivo": "parcela",
                }))
        if cand_parcelas:
            cand_parcelas.sort(key=lambda item: item[0])
            proximo_passo_mes = cand_parcelas[0][1]
    if proximo_passo_mes is None:
        for c in sorted([x for x in cartoes if x["parte_mes_restante"] > 0.01], key=lambda x: -x["taxa_juros_mensal"]):
            proximo_passo_mes = {
                "id": c["id"], "tipo": "cartao", "acao_tipo": "cartao", "name": c["name"],
                "valor_restante": c["parte_mes_restante"], "motivo": "plano",
            }
            break
    if proximo_passo_mes is None:
        for e in sorted(
            [x for x in emprestimos if not x["desconto_folha"] and restante_ex_loan[x["id"]] > 0.01],
            key=lambda x: -x["taxa_juros_mensal"],
        ):
            proximo_passo_mes = {
                "id": e["id"], "tipo": "emprestimo", "acao_tipo": "emprestimo_extra", "name": e["name"],
                "valor_restante": restante_ex_loan[e["id"]], "motivo": "plano",
            }
            break
    if proximo_passo_mes is None:
        for p in sorted([x for x in pessoas if x["parte_mes_restante"] > 0.01], key=lambda x: x["proximo_vencimento"] or "9999-99-99"):
            proximo_passo_mes = {
                "id": p["id"], "tipo": "pessoa", "acao_tipo": "pessoa", "name": p["name"],
                "valor_restante": p["parte_mes_restante"], "motivo": "plano",
            }
            break

    # Quanto já diminuiu desde o início do plano ativo (FR-073) + pago/restante real deste mês.
    plano_resumo = None
    if plano.get("ativo"):
        inicial = float(plano.get("divida_inicial_total") or 0.0)
        # Compra em cartão fora do plano não apaga o quanto a dívida do plano já caiu.
        devido_no_plano = total_devido - sum(c["saldo"] for c in cartoes if c["id"] in fora_do_plano)
        diminuiu = _moeda(max(inicial - devido_no_plano, 0.0))
        parte_mes_plano = _moeda(
            sum(c["parte_mes_plano"] for c in cartoes if c["id"] not in fora_do_plano)
            + sum(e["parte_mes_plano"] for e in emprestimos if not e["desconto_folha"])
            + sum(p["parte_mes_plano"] for p in pessoas)
            + sum(
                float(ci["total_mes_1"])
                for (t_k, id_k), ci in cron_inicio.items()
                if (t_k, id_k) not in ids_ativos
            )
            + sum(v for cid, v in pagos_antes.items() if ("cartao", cid) not in ids_ativos)
        )
        parte_mes_restante_plano = parte_mes_restante_total
        prox_div = sim_inicio["proxima_divida"]
        if prox_div:
            if prox_div["tipo"] == "cartao":
                pago_prox = _moeda(pag_mes["cartao_total"].get(prox_div["id"], 0.0))
            elif prox_div["tipo"] == "emprestimo":
                pago_prox = _moeda(pag_mes["emp_parcela"].get(prox_div["id"], 0.0) + pag_mes["emp_extra"].get(prox_div["id"], 0.0))
            else:
                pago_prox = _moeda(pag_mes["pessoa"].get(prox_div["id"], {}).get("valor", 0.0))
            prox_div = {
                **prox_div,
                "pago_mes": pago_prox,
                "valor_mes_restante": _moeda(max(float(prox_div["valor_mes"]) - pago_prox, 0.0)),
            }
        plano_resumo = {
            "ativo": True,
            "ordem": plano["ordem"],
            "ritmo": plano["ritmo"],
            "extra_mensal": _moeda(extra_ativo),
            "parte_mes": parte_mes_plano,
            "pago_mes": pago_mes_total,
            "parte_mes_restante": parte_mes_restante_plano,
            "mes_resolvido": parte_mes_restante_plano <= 0.01,
            "modo_mes_atual": mes_state["modo"],
            "divida_inicial_total": _moeda(inicial),
            "quanto_ja_diminuiu": diminuiu,
            "proximo_marco": sim_atual["proximo_marco"],
            "proxima_divida": prox_div,
            "proximo_passo_mes": proximo_passo_mes,
            "data_termino": sim_atual["data_termino"],
            "meses_total": sim_atual["meses_total"],
            "origem_perguntada": bool(plano.get("origem_perguntada")),
            "perguntar_origem": not bool(plano.get("origem_perguntada")),
            "started_at": plano["started_at"].isoformat() if plano.get("started_at") else None,
        }

    # Lista unificada com data de término por dívida vinda da simulação quando disponível.
    dividas_unificadas: list[dict] = []
    for lista in (cartoes, emprestimos, pessoas):
        for item in lista:
            sim_item = cron_atual.get((item["tipo"], item["id"]))
            dividas_unificadas.append({
                **item,
                "data_termino_plano": sim_item["data_termino"] if sim_item else item.get("data_termino"),
            })

    return {
        "status": "ok",
        "total_devido": total_devido,
        "total_por_mes": total_por_mes,
        "total_por_mes_sem_folha": total_por_mes_sem_folha,
        "total_por_mes_recorrente": total_por_mes_recorrente,
        "total_desconto_folha": total_desconto_folha,
        "total_atrasado_avista": total_atrasado_avista,
        "pago_mes_total": pago_mes_total,
        "parte_mes_restante_total": parte_mes_restante_total,
        "meses_ritmo_atual": sim_atual["meses_total"],
        "data_termino_ritmo_atual": sim_atual["data_termino"],
        "cobre_juros_ritmo_atual": sim_atual["cobre_juros"],
        "tem_atrasada": bool(atrasadas),
        "atrasadas_count": len(atrasadas),
        "custo_atraso_mensal_estimado": custo_atraso_mensal,
        "proximo_marco": sim_atual["proximo_marco"],
        "proximo_passo_mes": proximo_passo_mes,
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
        ``minimo_para_cair``, ``minimo_total_mes``, ``aviso_minimo_para_cair``,
        ``renegociar_recomendado``, ``nao_cabe_no_orcamento``, ``valor_possivel_oferecer``,
        ``comparacao_ordens``, ``personalizado`` (se pedido) e ``plano_salvo``.
    """
    today = _today_date()
    mes_key = _mes_str(today)
    with cursor_dict() as cur:
        plano = _ler_plano(cur)
        mes_state = _ler_mes(cur, mes_key)
        coletado, comeca_do_zero, _ = _dividas_para_salvar(cur, today, plano)
        capacidade = capacidade_on_cursor(cur, today, plano, coletado, renda=renda, contas_fixas=contas_fixas, gasto=gasto_dia_a_dia, folga=folga)

    # A ordem e o ritmo guardados são a regra do dono: valem também antes de existir um plano ativo (FR-079).
    ordem_eff = ordem or plano["ordem"]
    if ordem_eff not in ORDENS_VALIDAS:
        return erro("invalid", "ordem deve ser 'mais_cara' ou 'menor_primeiro'")

    gasto_dia_eff, gasto_dia_origem = capacidade["gasto_dia_a_dia"], capacidade["gasto_origem"]
    precisa_perguntar = gasto_dia_origem == "sem_historico"
    ritmos_info = montar_ritmos(
        dividas=coletado["do_plano"],
        capacidade=capacidade,
        ordem=ordem_eff,
        hoje=today,
        ritmos_pct=RITMOS_PCT,
        ritmo_padrao=_ritmo_da_regra(plano),
        apenas_minimo_mes_atual=mes_state["modo"] == "minimo",
    )

    personalizado = None
    if extra_mensal is not None:
        personalizado = simular_quitacao(
            coletado["do_plano"],
            extra_mensal=max(float(extra_mensal), 0.0),
            ordem=ordem_eff,
            hoje=today,
            apenas_minimo_mes_atual=mes_state["modo"] == "minimo",
        )

    # Plano quitado: nada falta nele. As dívidas simuladas são do próximo plano, não aumentam o anterior.
    total_atual = 0.0 if comeca_do_zero else _moeda(sum(d["saldo"] for d in coletado["do_plano"]))
    quanto_ja_diminuiu = (
        _moeda(max(float(plano.get("divida_inicial_total") or 0.0) - total_atual, 0.0))
        if plano.get("ativo") else 0.0
    )

    return {
        "status": "ok",
        "capacidade": capacidade,
        "gasto_dia_a_dia_origem": gasto_dia_origem,
        "meses_historico": capacidade["meses_media"],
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
    ritmo: str = "",
    ordem: str = "",
    extra_mensal: float | None = None,
    folga_mensal: float | None = None,
    gasto_dia_a_dia: float | None = None,
    origem_nota: str | None = None,
    marcar_origem_perguntada: bool = False,
) -> dict:
    """Salvar ou atualizar o plano de quitação de dívidas, congelando a dívida atual dos cartões.

    De cada cartão com dívida guarda só o corte (dia e momento): o que existia até ali é a dívida do plano,
    e o resto é compra nova (FR-071). Se tudo do plano ativo já foi pago, começa um plano novo. Valida que o ritmo escolhido cobre os juros (FR-068) e guarda o
    estado anterior em ``nami_undo`` (FR-077).

    Args:
        ritmo: ``"leve"``, ``"equilibrado"``, ``"rapido"`` ou ``"personalizado"`` (vazio = o que o dono já escolheu).
        ordem: ``"mais_cara"`` ou ``"menor_primeiro"`` (vazio = a que o dono já escolheu; no começo, mais cara).
        extra_mensal: Valor extra mensal (obrigatório para ``"personalizado"``; nos 3 ritmos,
            calculado automaticamente pelo que cabe).
        folga_mensal: Folga mensal em reais (None = usa padrão de 10% da renda).
        gasto_dia_a_dia: Gasto mensal do dia a dia (opcional; salva quando informado).
        origem_nota: Resposta opcional do dono sobre o que levou à dívida (FR-074).
        marcar_origem_perguntada: Se True, registra que a pergunta da FR-074 já foi feita.

    Returns:
        ``{"status": "ok", "undo_token", "plano", "simulacao"}`` ou erro.
    """
    if ordem and ordem not in ORDENS_VALIDAS:
        return erro("invalid", "ordem deve ser 'mais_cara' ou 'menor_primeiro'")
    if ritmo and ritmo not in (*RITMOS_PCT, "personalizado"):
        return erro("invalid", "ritmo deve ser 'leve', 'equilibrado', 'rapido' ou 'personalizado'")
    if folga_mensal is not None and float(folga_mensal) < 0:
        return erro("invalid", "folga_mensal não pode ser negativa")
    if gasto_dia_a_dia is not None and float(gasto_dia_a_dia) < 0:
        return erro("invalid", "gasto_dia_a_dia não pode ser negativo")

    today = _today_date()
    with cursor_dict() as cur:
        antes = travar_plano(cur)
        # O Desfazer precisa saber o que foi escolhido AGORA, e não o que veio de antes.
        escolhas = {campo: valor for campo, valor in (
            ("ritmo", ritmo or None), ("ordem", ordem or None), ("origem_nota", origem_nota),
            ("folga_mensal", None if folga_mensal is None else round(float(folga_mensal), 2)),
            ("gasto_dia_a_dia", None if gasto_dia_a_dia is None else round(float(gasto_dia_a_dia), 2)),
            ("extra_mensal", None if extra_mensal is None else _moeda(float(extra_mensal))),
            ("origem_perguntada", True if marcar_origem_perguntada or origem_nota is not None else None),
        ) if valor is not None}
        # Sem escolha nova, vale a regra que o dono já deixou guardada (FR-079).
        ordem = ordem or antes["ordem"]
        if not ritmo:
            ritmo = antes["ritmo"]
            if ritmo == "personalizado" and extra_mensal is None:
                extra_mensal = float(antes["extra_mensal"] or 0.0)

        if ritmo != "personalizado":
            escolhas.pop("extra_mensal", None)   # nos ritmos prontos o valor é calculado: o informado não foi usado

        coletado, comeca_do_zero, congelados = _dividas_para_salvar(cur, today, antes)
        norm = coletado["do_plano"]
        if not norm and antes.get("ativo") and any(c["saldo_divida_atual"] > 0.01 for c in coletado["cartoes"]):
            return erro(
                "invalid",
                "O que era do plano já está pago. As compras de agora já estão nas faturas normais; "
                "se quiser, dá para montar um plano novo no mês que vem.",
            )
        if not norm:
            return erro("invalid", "Não há dívidas ativas para montar um plano agora.")

        media_hist, _ = _estimar_gasto_dia_a_dia(cur, today)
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
        capacidade = capacidade_on_cursor(cur, today, antes, coletado, gasto=gasto_dia_novo, folga=folga_nova)

        if ritmo == "personalizado":
            if extra_mensal is None or float(extra_mensal) < 0:
                return erro("invalid", "Informe extra_mensal (>= 0) para o ritmo personalizado.")
            extra_escolhido = _moeda(float(extra_mensal))
        else:
            if capacidade["cabe_extra"] < -0.005:
                return erro(
                    "invalid",
                    "As parcelas atuais já passam do que cabe no mês. Vale renegociar antes de travar um ritmo.",
                )
            extra_escolhido = _moeda(capacidade["cabe_extra_positivo"] * RITMOS_PCT[ritmo])

        sim = simular_quitacao(norm, extra_mensal=extra_escolhido, ordem=ordem, hoje=today)
        if not sim["cobre_juros"] or not sim["quitavel"]:
            minimo = minimo_para_dividas_cairem(norm)
            return erro(
                "invalid",
                f"Esse valor não cobre os juros das dívidas. O mínimo para a dívida cair é R$ {minimo:.2f}/mês; "
                "se não couber hoje, vale renegociar antes de travar o plano.",
            )

        divida_inicial = (
            float(antes["divida_inicial_total"])
            if not comeca_do_zero and float(antes.get("divida_inicial_total") or 0.0) > 0
            else _moeda(sum(d["saldo"] for d in norm))
        )
        started_at = antes["started_at"] if not comeca_do_zero and antes.get("started_at") else today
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

        salvo = _foto_do_plano(_ler_plano(cur))
        undo_token = _guardar_desfazer_plano(cur, _foto_do_plano(antes), {
            "escolhas": escolhas, "salvo": {**{c: salvo[c] for c in CAMPOS_SALVOS}, "gasto_medio": media_hist}})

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


def _completar_modos_antigos(cur: Any, month: str) -> None:
    """Anotar nos recibos da v0.84.1 qual modo cada um deixou: é o "antes" do recibo seguinte, ou o de agora."""
    cur.execute("SELECT token, payload FROM nami_undo WHERE action = 'debt_month_mode' AND payload->>'month' = %s ORDER BY seq", (month,))
    recibos = cur.fetchall()
    for i, r in enumerate(recibos):
        if "modo" not in r["payload"]:
            modo = recibos[i + 1]["payload"]["antes"]["modo"] if i + 1 < len(recibos) else _ler_mes(cur, month)["modo"]
            cur.execute("UPDATE nami_undo SET payload = %s WHERE token = %s", (psycopg2.extras.Json({**r["payload"], "modo": modo}), r["token"]))


def _refazer_modo_do_mes(cur: Any, month: str) -> None:
    """Deixar o mês no modo da última escolha que ainda vale (ou como era antes da primeira)."""
    cur.execute("SELECT payload, undone_at FROM nami_undo WHERE action = 'debt_month_mode' AND payload->>'month' = %s ORDER BY seq", (month,))
    recibos = cur.fetchall()
    vivos = [r["payload"]["modo"] for r in recibos if r["undone_at"] is None]
    if not vivos and not recibos[0]["payload"]["antes"]["existed"]:
        # A linha nasceu só para guardar o modo; se ganhou pagamento, ela fica.
        cur.execute("DELETE FROM nami_debt_plan_months WHERE month = %s AND pagamentos = '[]'::jsonb", (month,))
    cur.execute("UPDATE nami_debt_plan_months SET modo = %s, updated_at = clock_timestamp() WHERE month = %s",
                (vivos[-1] if vivos else recibos[0]["payload"]["antes"]["modo"], month))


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
        plano = travar_plano(cur)
        _completar_modos_antigos(cur, mes_key)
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
            (undo_token, psycopg2.extras.Json({"month": mes_key, "antes": antes, "modo": modo})),
        )
        coletado = _coletar_dividas(cur, today, plano)

    sim = simular_quitacao(
        coletado["do_plano"],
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
    vencimento: str = "",
) -> dict:
    """Registrar o pagamento da parte do mês de uma dívida (delta R$ 0 no "livre", com Desfazer).

    Tipos suportados:
      * ``"cartao"``: transfere da conta para o cartão (FR-071), abate da dívida congelada do
        plano e mantém a reserva do mês (delta R$ 0).
      * ``"emprestimo"``: paga a parcela normal mais antiga em aberto (Despesa ligada ao empréstimo,
        solta a reserva -> delta R$ 0).
      * ``"emprestimo_extra"``: amortização extra do plano (Despesa ligada ao empréstimo com
        ``loan_due = NULL``, abate do saldo via ``amortizacao_extra`` sem apagar a parcela normal
        do mês, solta a reserva extra -> delta R$ 0).
      * ``"pessoa"``: paga a parte combinada com a pessoa (com ou sem Despesa -> delta R$ 0).

    Ao zerar uma dívida, devolve comemoração, ``valor_liberado_mensal`` e propõe passar o valor
    para a próxima (FR-057).

    Args:
        tipo: ``"cartao"`` | ``"emprestimo"`` | ``"emprestimo_extra"`` | ``"pessoa"``.
        debt_id: ID do cartão, empréstimo ou empréstimo pessoal.
        valor: Valor em reais (obrigatório para ``"cartao"`` e ``"emprestimo_extra"``; opcional nos demais).
        data: Data do pagamento ``AAAA-MM-DD`` (vazio = hoje em São Paulo).
        from_account: Conta de origem (opcional; usa a vinculada ao cartão/empréstimo).
        lanca_despesa: Só para ``"pessoa"`` — se True, lança Despesa na conta.
        vencimento: Só para ``"emprestimo"`` e ``"pessoa"``: o vencimento ``AAAA-MM-DD`` que foi mostrado. Paga só ele; se já
            estava pago, devolve ``already: True`` e não lança. Vazio = a parcela cobrada mais antiga.

    Returns:
        Dicionário com ``status``, ``undo_token``, ``saldo_restante``, ``quitou``,
        ``valor_liberado_mensal``, ``celebracao`` e ``proxima_divida``.
    """
    if tipo not in ("cartao", "emprestimo", "emprestimo_extra", "pessoa"):
        return erro("invalid", "tipo deve ser 'cartao', 'emprestimo', 'emprestimo_extra' ou 'pessoa'")

    today = _today_date()
    pay_date_str = data or _today()
    try:
        pay_date = date.fromisoformat(pay_date_str)
        due = date.fromisoformat(vencimento) if vencimento else None
    except ValueError:
        return erro("invalid", "data deve estar no formato AAAA-MM-DD")
    mes_key = _mes_str(pay_date)

    with cursor_dict() as cur:
        if tipo == "emprestimo":
            res = register_loan_payment_on_cursor(cur, loan_id=debt_id, data=pay_date_str, valor=valor, source="plano_dividas", vencimento=due)
            if res.get("status") != "ok" or res.get("already"):
                return res
            if res.get("quitou"):
                plano = _ler_plano(cur)
                coletado = _coletar_dividas(cur, today, plano)
                sim = simular_quitacao(
                    coletado["do_plano"], float(plano.get("extra_mensal") or 0.0),
                    plano.get("ordem") or ORDEM_PADRAO, today,
                )
                prox = sim["proxima_divida"]
                res["proxima_divida"] = prox
                res["celebracao"] = mensagem_celebracao_quitacao(
                    res["message"].split("'")[1] if "'" in res["message"] else "Empréstimo",
                    float(res.get("valor_liberado_mensal") or valor or 0.0),
                    prox,
                )
            _touch_calendar()
            return res

        if tipo == "pessoa":
            res = register_personal_loan_payment_on_cursor(
                cur, id=debt_id, valor=valor, data=pay_date_str, lanca_despesa=lanca_despesa, conta=from_account, vencimento=due,
            )
            if res.get("status") != "ok" or res.get("already"):
                return res
            if res.get("quitou"):
                plano = _ler_plano(cur)
                coletado = _coletar_dividas(cur, today, plano)
                sim = simular_quitacao(
                    coletado["do_plano"], float(plano.get("extra_mensal") or 0.0),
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
                # A marca nasce junto com a transferência: é ela que diz para qual dívida o dinheiro foi.
                source=SOURCE_PLANO,
                names=(f"Plano de dívidas — {card['name']}", f"Pagamento recebido — {card['name']}"),
            )

            # Saldo depois do pagamento, pela mesma conta das telas (o cursor já enxerga a transferência).
            plano = _ler_plano(cur)
            congelados = _cartoes_congelados(plano)
            if debt_id in congelados:
                saldo_restante = _moeda(razao_do_cartao(_leitor(cur), debt_id, congelados[debt_id])[0].antiga)
            else:
                saldo_restante = _moeda(_card_debt(debt_id, _leitor(cur)))

            undo_token = str(uuid.uuid4())
            cur.execute(
                "INSERT INTO nami_undo (token, action, payload) VALUES (%s, 'debt_pay_card', %s)",
                (undo_token, psycopg2.extras.Json({
                    "card_id": debt_id,
                    "transfer_id": transfer_id,
                    "valor_pago": valor_pago,
                })),
            )

            quitou = saldo_restante <= 0.01
            prox = None
            celebracao = None
            valor_liberado = 0.0
            if quitou:
                coletado = _coletar_dividas(cur, today, plano)
                # Valor liberado mensal do cartão é a parte mensal combinada no plano ativo (nunca o último pagamento inteiro).
                if debt_id in congelados:
                    mes_state_pay = _ler_mes(cur, mes_key)
                    pag_mes_pay = _pagamentos_do_mes(cur, pay_date.year, pay_date.month, mes_state_pay, plano)
                    norm_ini_pay = _montar_norm_inicio(cur, plano, coletado, pag_mes_pay)
                    sim_ini_pay = simular_quitacao(
                        norm_ini_pay,
                        float(plano.get("extra_mensal") or 0.0),
                        plano.get("ordem") or ORDEM_PADRAO,
                        today,
                        apenas_minimo_mes_atual=False,
                    )
                    item_c = next(
                        (x for x in sim_ini_pay["cronograma_dividas"] if x["tipo"] == "cartao" and x["id"] == debt_id),
                        None,
                    )
                    if item_c:
                        valor_liberado = _moeda(item_c["total_mes_1"])
                    else:
                        # Dívida do plano anterior que tinha voltado: libera o que foi pago nela neste mês.
                        valor_liberado = _moeda(_pagos_no_plano_anterior(plano, coletado, pag_mes_pay).get(debt_id, 0.0))
                sim = simular_quitacao(
                    coletado["do_plano"], float(plano.get("extra_mensal") or 0.0),
                    plano.get("ordem") or ORDEM_PADRAO, today,
                )
                prox = sim["proxima_divida"]
                celebracao = mensagem_celebracao_quitacao(card["name"], valor_liberado, prox)

            _touch_calendar()
            return {
                "status": "ok",
                "tipo": "cartao",
                "transfer_id": transfer_id,
                "undo_token": undo_token,
                "saldo_restante": saldo_restante,
                "quitou": quitou,
                "valor_liberado_mensal": valor_liberado,
                "celebracao": celebracao,
                "proxima_divida": prox,
                "message": f"Pagamento de R$ {valor_pago:.2f} no {card['name']} registrado.",
            }

        # tipo == "emprestimo_extra": amortização extraordinária ligada ao plano de dívidas.
        cur.execute(
            """
            SELECT id, name, tipo, sistema_amortizacao, valor_original, taxa_juros_mensal,
                   num_parcelas_total, parcelas_pagas, valor_parcela,
                   COALESCE(amortizacao_extra, 0) AS amortizacao_extra, conta, account_id, desconto_folha, status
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
            source=SOURCE_PLANO,
        )
        if tx.get("status") != "ok":
            return erro("invalid", tx["message"])
        tx_id = tx["id"]
        # Liga loan_id mantendo loan_due = NULL (assim nunca esconde a parcela normal do mês).
        cur.execute("UPDATE transactions SET loan_id = %s WHERE id = %s", (debt_id, tx_id))
        cur.execute(
            "UPDATE loans SET amortizacao_extra = %s, status = %s, updated_at = NOW() WHERE id = %s",
            (extra_depois, novo_status, debt_id),
        )

        undo_token = str(uuid.uuid4())
        cur.execute(
            "INSERT INTO nami_undo (token, action, payload) VALUES (%s, 'debt_pay_loan_extra', %s)",
            (undo_token, psycopg2.extras.Json({
                "loan_id": debt_id,
                "transaction_id": tx_id,
                "valor_efetivo": valor_efetivo,
            })),
        )

        prox = None
        celebracao = None
        valor_liberado = _moeda(float(loan["valor_parcela"] or 0.0)) if (quitou and not loan.get("desconto_folha")) else 0.0
        if quitou:
            plano = _ler_plano(cur)
            coletado = _coletar_dividas(cur, today, plano)
            sim = simular_quitacao(
                coletado["do_plano"], float(plano.get("extra_mensal") or 0.0),
                plano.get("ordem") or ORDEM_PADRAO, today,
            )
            prox = sim["proxima_divida"]
            celebracao = mensagem_celebracao_quitacao(loan["name"], valor_liberado or valor_efetivo, prox)

    _touch_calendar()
    return {
        "status": "ok",
        "tipo": "emprestimo_extra",
        "transaction_id": tx_id,
        "undo_token": undo_token,
        "saldo_restante": saldo_depois,
        "quitou": quitou,
        "valor_liberado_mensal": valor_liberado,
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
        capacidade = capacidade_on_cursor(cur, today, plano, coletado)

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
        alvo = [d for d in norm if d["atrasada"] or d["taxa_juros_mensal"] >= 0.05] or norm
        if not alvo:
            return erro("invalid", "Não há dívidas ativas para comparar com a proposta.")

    extra_atual = (
        float(plano["extra_mensal"] or 0.0)
        if plano.get("ativo")
        else round(capacidade["cabe_extra_positivo"] * RITMOS_PCT[_ritmo_da_regra(plano)], 2)
    )
    res = comparar_proposta_renegociacao(
        dividas_alvo=alvo,
        proposta_parcelas=proposta_parcelas,
        proposta_valor_parcela=proposta_valor_parcela,
        extra_atual=extra_atual,
        ordem=plano.get("ordem") or ORDEM_PADRAO,
        capacidade_extra=capacidade["cabe_extra_positivo"] if capacidade["renda_cadastrada"] > 0 else None,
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

        undo_token = str(uuid.uuid4())
        cur.execute(
            "INSERT INTO nami_undo (token, action, payload) VALUES (%s, 'invoice_plan', %s)",
            (undo_token, psycopg2.extras.Json({
                "plan_id": plan_id,
                "card_id": card_id,
                "settlement_tx_id": settlement_tx_id,
                "installment_group_id": group_id,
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

_DEBT_UNDO_ACTIONS = (
    "debt_plan",
    "debt_month_mode",
    "debt_pay_card",
    "debt_pay_loan_extra",
    "loan_pay",
    "loan_update",
    "personal_loan_pay",
    "personal_loan_resolve",
    "invoice_plan",
)


@com_banco
def undo_debt_action(undo_token: str) -> dict:
    """Desfaz qualquer ação gravada em Minhas dívidas (idempotente e seguro fora de ordem — FR-077).

    Cobre: salvar/alterar plano, "Este mês só o mínimo", pagar parte do mês (cartão,
    empréstimo, extra ou pessoa), parcelar fatura e marcar dívida com pessoa como resolvida.
    Usa recálculo/deltas em vez de sobrescrever saldos absolutos, preservando pagamentos
    posteriores quando o Desfazer acontece fora de ordem.

    Args:
        undo_token: Token devolvido pela ação.

    Returns:
        ``{"status": "ok"}`` (também se já foi desfeita), ou erro ``not_found``. Se uma edição mais nova do
        empréstimo impede, volta ``changed: False`` com a explicação, e o recibo continua valendo. Um salvamento
        do plano que não é o mais novo também volta ``changed: False``: o plano atual segue valendo.
    """
    token = str(undo_token or "").replace("\x00", "").strip()
    if not token:
        return erro("not_found", "Não achei o que desfazer.")

    with cursor_dict() as cur:
        # Trava o plano antes do recibo, na mesma ordem de quem salva: dois Desfazer juntos esperam um pelo outro.
        travar_plano(cur)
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
            cur.execute("UPDATE nami_undo SET undone_at = clock_timestamp() WHERE token = %s", (token,))
            antes, depois = refazer_plano_on_cursor(cur, _today_date())
            if antes == depois:
                return {
                    "status": "ok",
                    "action": act,
                    "changed": False,
                    "message": "Seu plano atual é mais novo e continua valendo.",
                }
        elif act == "debt_month_mode":
            _completar_modos_antigos(cur, p["month"])
            cur.execute("UPDATE nami_undo SET undone_at = clock_timestamp() WHERE token = %s", (token,))
            _refazer_modo_do_mes(cur, p["month"])
        elif act == "debt_pay_card":
            cur.execute(
                "UPDATE transactions SET deleted = TRUE, updated_at = NOW() WHERE transfer_id = %s",
                (p["transfer_id"],),
            )
        elif act == "debt_pay_loan_extra":
            undo_loan_extra_on_cursor(cur, p["loan_id"], p["transaction_id"], p["valor_efetivo"])
        elif act == "loan_pay":
            undo_loan_payment_on_cursor(cur, p["loan_id"], p["transaction_id"])
        elif act == "loan_update":
            # Só os campos que a edição mudou; o contador volta pela diferença (preserva parcela paga depois).
            mudou, pendentes = undo_loan_update_on_cursor(cur, p)
            if pendentes:
                # Uma edição mais nova segura estes campos: o recibo continua valendo só para eles, e funciona
                # depois que ela for desfeita.
                cur.execute(
                    "UPDATE nami_undo SET payload = %s WHERE token = %s",
                    (psycopg2.extras.Json({**p, "campos": pendentes}), token),
                )
                _touch_calendar()
                return {
                    "status": "ok",
                    "action": act,
                    "changed": mudou,
                    "message": (
                        "Desfiz uma parte. O resto tem uma mudança mais nova; desfaça ela primeiro, se quiser."
                        if mudou else
                        "Nada mudou: este empréstimo tem uma mudança mais nova. Desfaça ela primeiro, se quiser."
                    ),
                }
        elif act == "personal_loan_pay":
            undo_personal_loan_payment_on_cursor(cur, p)
        elif act == "personal_loan_resolve":
            # Volta ao status de antes. Se um pagamento foi desfeito nesse meio tempo, quem decide é o saldo.
            cur.execute(
                """
                UPDATE personal_loans
                   SET note = %s,
                       status = CASE WHEN COALESCE(paid_amount, 0) = %s THEN %s
                                     WHEN total_amount - COALESCE(paid_amount, 0) > 0.01 THEN 'ativo'
                                     ELSE 'quitado' END
                 WHERE id = %s
                """,
                (p["note_antes"], p["paid_amount_antes"], p["status_antes"], p["personal_loan_id"]),
            )
        elif act == "invoice_plan":
            cur.execute(
                "UPDATE transactions SET deleted = TRUE, updated_at = NOW() "
                "WHERE id = %s OR installment_group_id = %s",
                (p["settlement_tx_id"], p["installment_group_id"]),
            )
            cur.execute("UPDATE installment_groups SET deleted = TRUE WHERE id = %s", (p["installment_group_id"],))
            cur.execute("UPDATE card_invoice_plans SET status = 'desfeito' WHERE id = %s", (p["plan_id"],))

        cur.execute("UPDATE nami_undo SET undone_at = clock_timestamp() WHERE token = %s", (token,))
        if act not in ("debt_plan", "debt_month_mode") and _regras_mexeram_depois(cur, acao):
            # O valor extra foi calculado sem a parcela que acabou de voltar.
            recalcular_plano_on_cursor(cur, _today_date())

    _touch_calendar()
    return {"status": "ok", "action": act, "message": "Ação desfeita."}
