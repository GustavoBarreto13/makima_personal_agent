"""Ferramentas de tracker de empréstimos e financiamentos para o agente Nami.

Suporta sistemas PRICE (parcela fixa) e SAC (parcela decrescente).
Permite cadastrar, consultar saldo devedor, registrar e desfazer pagamentos de parcelas
(spec 092, FR-050/FR-077) e simular amortizações e quitações.

Usage:
    Importado automaticamente pelo nami_agent em agents/nami/agent.py.
"""

from __future__ import annotations

from datetime import date
import uuid
from typing import Any

import psycopg2.extras

# Importa os helpers PostgreSQL compartilhados
from agents.db import get_conn, run_dml, run_select
from agents.nami.debt_math import mensagem_celebracao_quitacao
from agents.nami.recomeco import antes_do_recomeco, ler_recomeco
from agents.nami.schema import com_banco, ensure_schema, erro
from agents.nami.tools import (
    _resolve_account,
    _today,
    _today_date,
    _touch_calendar,
    create_transaction_on_cursor,
)
from agents.nami.tools_credit_cards import _add_months, _clamp_day, get_card_debt_summary

# Mapeamento do tipo do empréstimo para a categoria da despesa gerada ao pagar parcela.
#: Resposta calma para quem paga de novo o que já foi pago (tela aberta há tempo, toque duplo, aviso e app).
JA_PAGO = "Já estava pago"

_CATEGORIA_MAP = {
    "imobiliario": "Moradia",
    "veiculo": "Transporte",
}


# ─────────────────────────────────────────────────────────────────────────────
# Helpers matemáticos e de calendário para empréstimos
# ─────────────────────────────────────────────────────────────────────────────

def _price_pmt(pv: float, i: float, n: int) -> float:
    """Calcular a parcela fixa do sistema PRICE (amortização francesa).

    Args:
        pv: Principal (valor original do empréstimo).
        i: Taxa de juros mensal (ex.: 0.01 para 1%).
        n: Número total de parcelas.

    Returns:
        Valor da parcela mensal fixa.
    """
    if n <= 0:
        return 0.0
    if i <= 0:
        return pv / n
    # Fórmula: PMT = PV × i × (1+i)^n / ((1+i)^n - 1)
    return pv * i * (1 + i) ** n / ((1 + i) ** n - 1)


def _price_balance(pv: float, i: float, n: int, k: int) -> float:
    """Calcular o saldo devedor após k parcelas pagas no sistema PRICE.

    Args:
        pv: Principal original.
        i: Taxa de juros mensal.
        n: Total de parcelas.
        k: Parcelas já pagas.

    Returns:
        Saldo devedor restante após k pagamentos.
    """
    if n <= 0 or k >= n:
        return 0.0
    if i <= 0:
        return max(0.0, pv - k * (pv / n))
    # Fórmula: SD_k = PV×(1+i)^k - PMT×((1+i)^k - 1)/i
    pmt = _price_pmt(pv, i, n)
    return max(0.0, pv * (1 + i) ** k - pmt * ((1 + i) ** k - 1) / i)


def _sac_balance(pv: float, n: int, k: int) -> float:
    """Calcular o saldo devedor após k parcelas pagas no sistema SAC.

    No SAC, a amortização (A = PV/n) é constante, então o saldo decresce linearmente.

    Args:
        pv: Principal original.
        n: Total de parcelas.
        k: Parcelas já pagas.

    Returns:
        Saldo devedor restante após k pagamentos.
    """
    if n <= 0 or k >= n:
        return 0.0
    # Fórmula: SD_k = PV - k × (PV/n)
    return max(0.0, pv - k * (pv / n))


def loan_balance_value(loan: dict) -> float:
    """Calcular o saldo devedor atual de um empréstimo, já abatendo amortização extra.

    Args:
        loan: Dicionário com campos de uma linha da tabela ``loans``.

    Returns:
        Saldo devedor atual em reais (>= 0), arredondado em 2 casas.
    """
    pv = float(loan.get("valor_original") or 0.0)
    i = float(loan.get("taxa_juros_mensal") or 0.0)
    n = int(loan.get("num_parcelas_total") or 0)
    k = int(loan.get("parcelas_pagas") or 0)
    extra = float(loan.get("amortizacao_extra") or 0.0)
    if n <= 0 or pv <= 0:
        return 0.0
    if (loan.get("sistema_amortizacao") or "PRICE") == "PRICE":
        base = _price_balance(pv, i, n, k)
    else:
        base = _sac_balance(pv, n, k)
    return round(max(0.0, base - extra), 2) + 0.0


def loan_installment_value(loan: dict) -> float:
    """Calcular o valor da próxima parcela do empréstimo (PRICE fixa ou SAC recalculada).

    Args:
        loan: Dicionário com campos de uma linha da tabela ``loans``.

    Returns:
        Valor da parcela em reais (>= 0), arredondado em 2 casas.
    """
    saldo = loan_balance_value(loan)
    if saldo <= 0.01:
        return 0.0
    sistema = loan.get("sistema_amortizacao") or "PRICE"
    pv = float(loan.get("valor_original") or 0.0)
    i = float(loan.get("taxa_juros_mensal") or 0.0)
    n = int(loan.get("num_parcelas_total") or 0)
    if sistema == "SAC" and pv > 0 and n > 0:
        amort = pv / n
        pmt = amort + saldo * i
        return round(min(pmt, saldo + saldo * i), 2) + 0.0
    val = float(loan.get("valor_parcela") or 0.0)
    if val <= 0 and pv > 0 and n > 0:
        val = _price_pmt(pv, i, n)
    return round(min(val, saldo + saldo * i) if val > 0 else 0.0, 2) + 0.0


def loan_installment_at(loan: dict, indice: int) -> float:
    """Calcular o valor de uma parcela pelo número dela (no SAC, cada mês tem um valor).

    Args:
        loan: Linha de ``loans``.
        indice: Posição da parcela contando do zero (0 = primeira).

    Returns:
        Valor daquela parcela em reais, ou 0.0 se o empréstimo já estaria quitado antes dela.

    Example:
        >>> sac = {"sistema_amortizacao": "SAC", "valor_original": 12000, "taxa_juros_mensal": 0.02, "num_parcelas_total": 12}
        >>> loan_installment_at(sac, 11)
        1020.0
    """
    return loan_installment_value({**loan, "parcelas_pagas": indice})


def _valor_da_parcela(loan: dict, due: date | None) -> float:
    """Calcular o valor da parcela que vence em `due`; sem data, o da próxima

    No SAC cada mês tem um valor, e depois do "Recomeçar de hoje" a parcela cobrada não é a primeira em aberto.
    """
    pv = _parse_date(loan.get("primeiro_vencimento"))
    if pv is None or due is None:
        return loan_installment_value(loan)
    indice = (due.year - pv.year) * 12 + due.month - pv.month
    return loan_installment_at(loan, indice) if 0 <= indice < int(loan.get("num_parcelas_total") or 0) else loan_installment_value(loan)


def _parse_date(valor: Any) -> date | None:
    """Converter date ou texto ISO em ``date``, ou None se vazio."""
    if valor is None:
        return None
    if isinstance(valor, date):
        return valor
    try:
        return date.fromisoformat(str(valor)[:10])
    except ValueError:
        return None


def loan_due_for_month(loan: dict, year: int, month: int) -> tuple[int, date] | None:
    """Retornar ``(indice_0_based, data_vencimento)`` da parcela que cai em ``(year, month)``.

    Usa ``primeiro_vencimento`` + meses consecutivos, respeitando ``num_parcelas_total``.

    Args:
        loan: Linha de ``loans``.
        year: Ano desejado.
        month: Mês desejado (1 a 12).

    Returns:
        Tupla ``(indice_0_based, data_vencimento)`` ou ``None`` se nenhuma parcela cai nesse mês.
    """
    pv = _parse_date(loan.get("primeiro_vencimento"))
    n = int(loan.get("num_parcelas_total") or 0)
    if pv is None or n <= 0:
        return None
    diff = (year - pv.year) * 12 + (month - pv.month)
    if 0 <= diff < n:
        return diff, _clamp_day(year, month, pv.day)
    return None


def loan_vencimentos_ate(loan: dict, ate: date) -> int:
    """Contar quantas parcelas do contrato venceram até ``ate`` (inclusive), no máximo ``num_parcelas_total``.

    Args:
        loan: Linha de ``loans``.
        ate: Data limite.

    Returns:
        Número de vencimentos de ``primeiro_vencimento`` até ``ate``.
    """
    pv = _parse_date(loan.get("primeiro_vencimento"))
    n = int(loan.get("num_parcelas_total") or 0)
    if pv is None or n <= 0 or ate < pv:
        return 0
    meses = (ate.year - pv.year) * 12 + (ate.month - pv.month)
    # A parcela do próprio mês de `ate` só conta se o dia dela já chegou.
    venceu_no_mes = _clamp_day(ate.year, ate.month, pv.day) <= ate
    return min(meses + (1 if venceu_no_mes else 0), n)


def loan_parcelas_pagas_efetivas(loan: dict, today: date) -> int:
    """Parcelas pagas de verdade: no desconto em folha, toda parcela vencida já saiu do salário (FR-050).

    Empréstimo em folha não tem "Paguei" nem rotina mensal, então o contador gravado fica parado. Aqui ele
    anda sozinho pela data, e o saldo, o término e a próxima parcela acompanham o contrato.

    Args:
        loan: Linha de ``loans``.
        today: Data atual em America/Sao_Paulo.

    Returns:
        O maior entre o contador gravado e os vencimentos até hoje (só para folha).
    """
    k = int(loan.get("parcelas_pagas") or 0)
    if not loan.get("desconto_folha"):
        return k
    return max(k, loan_vencimentos_ate(loan, today))


def loan_em_dia(loan: dict, today: date) -> dict:
    """Cópia da linha com ``parcelas_pagas`` efetivas (folha anda pela data); fora da folha, igual."""
    if not loan.get("desconto_folha"):
        return loan
    return {**loan, "parcelas_pagas": loan_parcelas_pagas_efetivas(loan, today)}


def loan_open_dues(loan: dict, paid_dues: set[date] | None = None) -> list[tuple[int, date]]:
    """Listar as parcelas em aberto de um empréstimo, em ordem

    ``parcelas_pagas`` diz quantas foram pagas, não quais. As que têm lançamento dizem o vencimento; as outras são as
    mais antigas do contrato. Assim, pagar janeiro sem ter pago dezembro deixa dezembro em aberto, e não janeiro.

    Args:
        loan: Linha de ``loans``.
        paid_dues: Vencimentos com lançamento (``transactions.loan_due``).

    Returns:
        Lista de ``(indice_0_based, vencimento)``; vazia sem data ou sem parcelas.

    Example:
        >>> carro = {"primeiro_vencimento": "2026-11-10", "num_parcelas_total": 4, "parcelas_pagas": 1}
        >>> [str(d) for _, d in loan_open_dues(carro)]
        ['2026-12-10', '2027-01-10', '2027-02-10']
        >>> [str(d) for _, d in loan_open_dues(carro, {date(2027, 1, 10)})]
        ['2026-11-10', '2026-12-10', '2027-02-10']
    """
    pv = _parse_date(loan.get("primeiro_vencimento"))
    n = int(loan.get("num_parcelas_total") or 0)
    if pv is None or n <= 0:
        return []
    todas = [(idx, _clamp_day(*_add_months(pv.year, pv.month, idx), pv.day)) for idx in range(n)]
    sem_lancamento = [(idx, due) for idx, due in todas if due not in (paid_dues or set())]
    pagas_antes = int(loan.get("parcelas_pagas") or 0) - (n - len(sem_lancamento))
    return sem_lancamento[max(pagas_antes, 0):]


def loan_charged_dues(loan: dict, paid_dues: set[date] | None, desde: date | None) -> list[tuple[int, date]]:
    """Listar só as parcelas em aberto que são cobradas: as que venceram antes do recomeço ficam de fora"""
    return [(idx, due) for idx, due in loan_open_dues(loan, paid_dues) if not antes_do_recomeco(due, desde)]


def _vencimentos_pagos(cur: Any, loan_id: str) -> set[date]:
    """Ler os vencimentos de um empréstimo que têm lançamento"""
    cur.execute("SELECT loan_due FROM transactions WHERE deleted = FALSE AND loan_id = %s AND loan_due IS NOT NULL", (loan_id,))
    return {r["loan_due"] for r in cur.fetchall()}


def _simulate_loan_months(
    start_balance: float,
    i: float,
    pmt: float,
) -> tuple:
    """Simular mês a mês um empréstimo com parcela fixa até quitação.

    Args:
        start_balance: Saldo devedor inicial.
        i: Taxa de juros mensal.
        pmt: Valor da parcela mensal.

    Returns:
        Tupla ``(meses_ate_quitacao, juros_total_pago)``.
    """
    balance = start_balance
    meses = 0
    juros_total = 0.0

    # Limite de 50 anos para evitar loop infinito em caso de parcela insuficiente.
    while balance > 0.01 and meses < 600:
        meses += 1
        juros = balance * i
        juros_total += juros
        balance = balance + juros - pmt
        if balance < 0:
            balance = 0.0

    return meses, juros_total


# ─────────────────────────────────────────────────────────────────────────────
# Ferramentas públicas
# ─────────────────────────────────────────────────────────────────────────────

TIPOS_VALIDOS = {"veiculo", "consignado", "pessoal", "imobiliario", "outro"}
SISTEMAS_VALIDOS = {"PRICE", "SAC"}


def register_loan(
    name: str,
    tipo: str,
    sistema_amortizacao: str,
    valor_original: float,
    taxa_juros_mensal: float,
    num_parcelas: int,
    parcelas_pagas: int,
    valor_parcela: float,
    primeiro_vencimento: str,
    conta: str,
    desconto_folha: bool = False,
    notes: str = "",
) -> dict:
    """Cadastra um empréstimo ou financiamento no PostgreSQL.

    Args:
        name: Nome do empréstimo (ex.: "Carro Onix", "Consignado Itaú").
        tipo: Tipo — "veiculo" | "consignado" | "pessoal" | "imobiliario" | "outro".
        sistema_amortizacao: "PRICE" (parcela fixa) ou "SAC" (parcela decrescente).
        valor_original: Valor total financiado em reais.
        taxa_juros_mensal: Taxa mensal (ex.: 0.0099 para 0.99%).
        num_parcelas: Total de parcelas do contrato.
        parcelas_pagas: Quantas já foram pagas até hoje.
        valor_parcela: Valor da parcela atual (para SAC: próxima parcela).
        primeiro_vencimento: Data da 1ª parcela no formato AAAA-MM-DD.
        conta: Conta de débito (deve estar em accounts).
        desconto_folha: True se for consignado/débito automático em folha.
        notes: Observações opcionais.

    Returns:
        Dicionário com "status": "ok" e id, ou "status": "error".
    """
    if tipo not in TIPOS_VALIDOS:
        return {"status": "error", "message": f"tipo inválido. Opções: {', '.join(TIPOS_VALIDOS)}"}

    if sistema_amortizacao not in SISTEMAS_VALIDOS:
        return {"status": "error", "message": f"sistema_amortizacao inválido. Opções: {', '.join(SISTEMAS_VALIDOS)}"}

    # Empréstimo com desconto em folha não debita conta bancária: conta pode ficar vazia (FR-050).
    if desconto_folha and not (conta or "").strip():
        acc_obj = {"id": None, "name": "Folha de pagamento"}
    else:
        acc_obj = _resolve_account(conta)
        if acc_obj is None:
            return {"status": "error", "message": f"Conta não encontrada: '{conta}'. Use list_accounts() para ver as contas disponíveis."}

    ensure_schema()
    loan_id = str(uuid.uuid4())

    sql = """
        INSERT INTO loans
          (id, name, tipo, sistema_amortizacao, valor_original, taxa_juros_mensal,
           num_parcelas_total, parcelas_pagas, valor_parcela, primeiro_vencimento,
           conta, account_id, desconto_folha, status, notes, created_at)
        VALUES (%(id)s, %(name)s, %(tipo)s, %(sistema)s, %(valor_original)s, %(taxa)s,
                %(num_parcelas)s, %(parcelas_pagas)s, %(valor_parcela)s, %(primeiro_vencimento)s,
                %(conta)s, %(account_id)s, %(desconto_folha)s, 'ativo', %(notes)s, NOW())
    """
    params = {
        "id":                  loan_id,
        "name":                name,
        "tipo":                tipo,
        "sistema":             sistema_amortizacao,
        "valor_original":      float(valor_original),
        "taxa":                float(taxa_juros_mensal),
        "num_parcelas":        int(num_parcelas),
        "parcelas_pagas":      int(parcelas_pagas),
        "valor_parcela":       float(valor_parcela),
        "primeiro_vencimento": primeiro_vencimento or _today(),
        "conta":               acc_obj["name"],
        "account_id":          acc_obj["id"],
        "desconto_folha":      bool(desconto_folha),
        "notes":               notes or None,
    }

    try:
        run_dml(sql, params)
        return {"status": "ok", "id": loan_id, "message": f"Empréstimo '{name}' cadastrado com sucesso"}
    except Exception as e:
        return {"status": "error", "message": str(e)}


def list_loans(status: str = "ativo") -> dict:
    """Lista todos os empréstimos com saldo devedor atual e parcelas restantes.

    Args:
        status: "ativo" (padrão), "quitado" ou "todos" para filtrar por situação.

    Returns:
        Lista de empréstimos com saldo devedor calculado pelo sistema de amortização.
    """
    ensure_schema()
    where = "WHERE (deleted = FALSE OR deleted IS NULL)"
    params: dict[str, Any] = {}
    if status and status != "todos":
        where += " AND status = %(status)s"
        params["status"] = status

    sql = f"""
        SELECT id, name, tipo, sistema_amortizacao, valor_original, taxa_juros_mensal,
               num_parcelas_total, parcelas_pagas, valor_parcela,
               COALESCE(amortizacao_extra, 0) AS amortizacao_extra,
               primeiro_vencimento::text AS primeiro_vencimento,
               conta, account_id, desconto_folha, status, notes,
               (SELECT array_agg(t.loan_due) FROM transactions t
                 WHERE t.loan_id = loans.id AND t.deleted = FALSE AND t.loan_due IS NOT NULL) AS pagos,
               (SELECT tracking_since FROM nami_settings WHERE id = 1) AS desde
        FROM loans
        {where}
        ORDER BY taxa_juros_mensal DESC
    """

    try:
        rows = run_select(sql, params)
        hoje = _today_date()

        for loan in rows:
            # Folha: as parcelas vencidas já saíram do salário, então o contador anda pela data.
            loan["parcelas_pagas"] = loan_parcelas_pagas_efetivas(loan, hoje)
            loan["saldo_devedor"] = loan_balance_value(loan)
            n = int(loan.get("num_parcelas_total") or 0)
            k = int(loan.get("parcelas_pagas") or 0)
            loan["parcelas_restantes"] = max(n - k, 0)
            # A parcela que "Paguei" vai quitar, pela mesma regra de quem paga; a tela a manda de volta.
            pagos, desde = set(loan.pop("pagos", None) or []), loan.pop("desde", None)
            abertas = loan_charged_dues(loan, pagos, desde) or loan_open_dues(loan, pagos)
            loan["proximo_vencimento"] = abertas[0][1].isoformat() if abertas else None
            loan["proxima_parcela"] = _valor_da_parcela(loan, abertas[0][1] if abertas else None)

        return {"status": "ok", "loans": rows, "count": len(rows)}
    except Exception as e:
        return {"status": "error", "message": str(e)}


def get_loan_balance(loan_id: str) -> dict:
    """Retorna saldo devedor atual, parcelas restantes e valor da próxima parcela.

    Args:
        loan_id: ID do empréstimo (retornado por register_loan).

    Returns:
        Dicionário com saldo devedor, parcelas restantes e próxima parcela.
    """
    ensure_schema()
    sql = "SELECT * FROM loans WHERE id = %(id)s AND status = 'ativo' AND (deleted = FALSE OR deleted IS NULL)"
    params = {"id": loan_id}

    try:
        rows = run_select(sql, params)
        if not rows:
            return {"status": "error", "message": f"Empréstimo não encontrado: {loan_id}"}

        loan = loan_em_dia(rows[0], _today_date())
        n = int(loan["num_parcelas_total"] or 0)
        k = int(loan["parcelas_pagas"] or 0)
        saldo = loan_balance_value(loan)
        proxima_parcela = loan_installment_value(loan)

        return {
            "status": "ok",
            "name": loan["name"],
            "sistema": loan["sistema_amortizacao"],
            "saldo_devedor": saldo,
            "parcelas_restantes": max(n - k, 0),
            "proxima_parcela": proxima_parcela,
            "taxa_juros_mensal": float(loan["taxa_juros_mensal"] or 0.0),
            "desconto_folha": bool(loan["desconto_folha"]),
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}


def simulate_early_payoff(loan_id: str) -> dict:
    """Calcula o valor necessário para quitar o empréstimo hoje.

    Valor de quitação = saldo devedor atual (sem juros futuros — direito
    garantido pelo CDC, Código de Defesa do Consumidor).

    Args:
        loan_id: ID do empréstimo a quitar.

    Returns:
        Dicionário com valor de quitação e economia estimada vs. seguir pagando.
    """
    balance_info = get_loan_balance(loan_id)
    if balance_info["status"] != "ok":
        return balance_info

    saldo = balance_info["saldo_devedor"]
    parcelas_restantes = balance_info["parcelas_restantes"]
    proxima_parcela = balance_info["proxima_parcela"]

    # Custo total se continuar pagando normalmente (aproximação para SAC).
    custo_continuar = proxima_parcela * parcelas_restantes
    economia = max(0.0, custo_continuar - saldo)

    return {
        "status": "ok",
        "valor_quitacao": round(saldo, 2),
        "custo_continuar_pagando": round(custo_continuar, 2),
        "economia_quitando_agora": round(economia, 2),
        "message": (
            f"Para quitar hoje: R${saldo:.2f}. "
            f"Continuando pagando: R${custo_continuar:.2f} total. "
            f"Quitando agora você economiza R${economia:.2f} em juros futuros."
        ),
    }


def simulate_amortization(loan_id: str, extra_value: float) -> dict:
    """Simula o impacto de pagar X a mais de uma só vez (amortização extraordinária).

    Compara dois cenários (com e sem a amortização extra) para mostrar
    quantas parcelas são eliminadas e quanto se economiza em juros.

    Args:
        loan_id: ID do empréstimo.
        extra_value: Valor extra a ser amortizado hoje (em reais).

    Returns:
        Dicionário com parcelas eliminadas e economia de juros.
    """
    ensure_schema()
    sql = "SELECT * FROM loans WHERE id = %(id)s AND status = 'ativo' AND (deleted = FALSE OR deleted IS NULL)"
    params = {"id": loan_id}

    try:
        rows = run_select(sql, params)
        if not rows:
            return {"status": "error", "message": f"Empréstimo não encontrado: {loan_id}"}

        loan = loan_em_dia(rows[0], _today_date())
        i = float(loan["taxa_juros_mensal"] or 0.0)
        pmt = loan_installment_value(loan) or float(loan["valor_parcela"] or 0.0)
        saldo_atual = loan_balance_value(loan)
        novo_saldo = max(0.0, saldo_atual - float(extra_value))

        # Simula os dois cenários mês a mês para calcular diferença de juros.
        meses_sem, juros_sem = _simulate_loan_months(saldo_atual, i, pmt)
        meses_com, juros_com = _simulate_loan_months(novo_saldo, i, pmt)

        parcelas_eliminadas = meses_sem - meses_com
        economy = max(0.0, juros_sem - juros_com)

        return {
            "status": "ok",
            "extra_value": extra_value,
            "parcelas_eliminadas": parcelas_eliminadas,
            "economia_juros": round(economy, 2),
            "message": (
                f"Amortizando R${extra_value:.2f}: elimina {parcelas_eliminadas} parcelas "
                f"e economiza R${economy:.2f} em juros"
            ),
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}


def simulate_accelerated_payment(loan_id: str, extra_monthly: float) -> dict:
    """Simula nova data de quitação pagando X a mais por mês.

    Args:
        loan_id: ID do empréstimo.
        extra_monthly: Valor extra a pagar por mês (em reais).

    Returns:
        Dicionário com meses economizados e juros poupados.
    """
    ensure_schema()
    sql = "SELECT * FROM loans WHERE id = %(id)s AND status = 'ativo' AND (deleted = FALSE OR deleted IS NULL)"
    params = {"id": loan_id}

    try:
        rows = run_select(sql, params)
        if not rows:
            return {"status": "error", "message": f"Empréstimo não encontrado: {loan_id}"}

        loan = loan_em_dia(rows[0], _today_date())
        i = float(loan["taxa_juros_mensal"] or 0.0)
        pmt = loan_installment_value(loan) or float(loan["valor_parcela"] or 0.0)
        saldo = loan_balance_value(loan)

        # Simula o cenário atual e o acelerado para comparar.
        meses_atual, juros_atual = _simulate_loan_months(saldo, i, pmt)
        meses_novo, juros_novo = _simulate_loan_months(saldo, i, pmt + float(extra_monthly))

        meses_economizados = meses_atual - meses_novo
        economia_juros = max(0.0, juros_atual - juros_novo)

        return {
            "status": "ok",
            "meses_atual": meses_atual,
            "meses_novo": meses_novo,
            "meses_economizados": meses_economizados,
            "economia_juros": round(economia_juros, 2),
            "message": (
                f"Pagando R${extra_monthly:.2f}/mês a mais: quita em {meses_novo} meses "
                f"({meses_economizados} a menos), economizando R${economia_juros:.2f} em juros"
            ),
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}


def compare_payoff_priority(strategy: str = "avalanche") -> dict:
    """Lista cartões e empréstimos ativos ordenados pela estratégia escolhida.

    Suporta duas ordens (spec 092, FR-056/FR-069):
      * ``"avalanche"`` ou ``"mais_cara"`` (padrão): maior taxa de juros primeiro — economiza juros.
      * ``"snowball"`` ou ``"menor_primeiro"``: menor saldo primeiro — vitórias rápidas.

    Args:
        strategy: ``"avalanche"`` / ``"mais_cara"`` (padrão) ou ``"snowball"`` / ``"menor_primeiro"``.

    Returns:
        Lista priorizada de todas as dívidas com recomendação de ordem de ataque.
    """
    ensure_schema()
    estrategia = (strategy or "avalanche").strip().lower()
    if estrategia not in ("avalanche", "mais_cara", "snowball", "menor_primeiro"):
        return {"status": "error", "message": "strategy deve ser 'avalanche'/'mais_cara' ou 'snowball'/'menor_primeiro'"}
    menor_primeiro = estrategia in ("snowball", "menor_primeiro")

    sql = """
        SELECT id, name, tipo, taxa_juros_mensal, valor_original,
               num_parcelas_total, parcelas_pagas, sistema_amortizacao, valor_parcela,
               COALESCE(amortizacao_extra, 0) AS amortizacao_extra, desconto_folha, primeiro_vencimento
        FROM loans
        WHERE status = 'ativo' AND (deleted = FALSE OR deleted IS NULL)
    """

    try:
        hoje = _today_date()
        loans = [loan_em_dia(row, hoje) for row in run_select(sql)]
        card_summary = get_card_debt_summary()

        priority = []

        for loan in loans:
            saldo = loan_balance_value(loan)
            if saldo <= 0.01:
                continue
            i = float(loan["taxa_juros_mensal"] or 0.0)
            priority.append({
                "id": loan["id"],
                "tipo": "emprestimo",
                "subtipo": loan.get("tipo") or "outro",
                "name": loan["name"],
                "taxa_juros_mensal": i,
                "taxa_juros_anual": round((1 + i) ** 12 - 1, 4),
                "saldo_devedor": saldo,
                "recebe_extra": loan.get("tipo") != "imobiliario" and not loan.get("desconto_folha"),
            })

        if card_summary["status"] == "ok":
            for card in card_summary["cards"]:
                if card["divida_atual"] > 0:
                    i = float(card["taxa_juros_mensal"] or 0.0)
                    priority.append({
                        "id": card["id"],
                        "tipo": "cartao",
                        "subtipo": "cartao",
                        "name": card["name"],
                        "taxa_juros_mensal": i,
                        "taxa_juros_anual": round((1 + i) ** 12 - 1, 4),
                        "saldo_devedor": card["divida_atual"],
                        "recebe_extra": True,
                    })

        if menor_primeiro:
            priority.sort(key=lambda x: (x["saldo_devedor"], -x["taxa_juros_mensal"]))
            rotulo = "Menor primeiro"
        else:
            priority.sort(key=lambda x: (-x["taxa_juros_mensal"], x["saldo_devedor"]))
            rotulo = "Mais cara primeiro"

        atacaveis = [p for p in priority if p["recebe_extra"]] or priority
        recomendacao = (
            f"{rotulo}: mantenha as parcelas em dia e concentre o valor extra "
            f"em '{atacaveis[0]['name']}' primeiro."
        ) if atacaveis else "Sem dívidas ativas!"

        return {
            "status": "ok",
            "strategy": "menor_primeiro" if menor_primeiro else "mais_cara",
            "priority": priority,
            "recomendacao": recomendacao,
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}


@com_banco
def update_loan(
    loan_id: str,
    name: str = "",
    notes: str = "",
    status: str = "",
    parcelas_pagas: int | None = None,
    desconto_folha: bool | None = None,
    conta: str | None = None,
) -> dict:
    """Atualiza campos editáveis de um empréstimo, gravando Desfazer em ``nami_undo`` (FR-050/077).

    Aceita trocar ``desconto_folha`` e ``conta`` juntos ou separados — permitindo que um contrato
    cadastrado em folha (sem conta) volte para débito em conta informando a conta de débito, e
    que tudo possa ser desfeito via ``undo_debt_action(undo_token)``.

    Ao sair da folha, as parcelas vencidas até hoje contam como pagas (já saíram do salário) e
    ``folha_ate`` guarda o dia da troca, para o livre do mês seguir descontando a parcela que já saiu
    da renda. O Desfazer volta só os campos mudados, e o contador pela diferença.

    Args:
        loan_id: ID do empréstimo.
        name: Novo nome (opcional).
        notes: Novas observações (opcional).
        status: Novo status — "ativo" ou "quitado" (opcional).
        parcelas_pagas: Corrige o contador de parcelas pagas (opcional).
        desconto_folha: Muda se a parcela já sai direto do salário (opcional).
        conta: Conta de débito das parcelas (opcional; vazio ou "Folha de pagamento" só com
            ``desconto_folha=True``).

    Returns:
        Dicionário com ``"status": "ok"``, ``"undo_token"``, ``"conta"``, ``"account_id"`` e
        ``"desconto_folha"``, ou ``"status": "error"``.
    """
    if status and status not in ("ativo", "quitado"):
        return erro("invalid", "status deve ser 'ativo' ou 'quitado'")
    if parcelas_pagas is not None and int(parcelas_pagas) < 0:
        return erro("invalid", "parcelas_pagas não pode ser negativo")
    if not any([
        bool(name),
        bool(notes),
        bool(status),
        parcelas_pagas is not None,
        desconto_folha is not None,
        conta is not None,
    ]):
        return erro("invalid", "Nenhum campo para atualizar")

    with get_conn() as conn:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(
                """
                SELECT id, name, notes, status, parcelas_pagas, desconto_folha, conta, account_id, folha_ate,
                       primeiro_vencimento, num_parcelas_total
                  FROM loans
                 WHERE id = %s AND (deleted = FALSE OR deleted IS NULL)
                   FOR UPDATE
                """,
                (loan_id,),
            )
            antes = cur.fetchone()
            if not antes:
                return erro("not_found", f"Empréstimo não encontrado: {loan_id}")

            hoje = _today_date()
            folha_antes = bool(antes["desconto_folha"])
            novo_folha = bool(desconto_folha) if desconto_folha is not None else folha_antes
            # Valores finais de cada campo; só os que mudarem de verdade entram no Desfazer.
            depois: dict[str, Any] = {
                "name": name or antes["name"],
                "notes": notes or antes["notes"],
                "status": status or antes["status"],
                "parcelas_pagas": int(parcelas_pagas) if parcelas_pagas is not None else int(antes["parcelas_pagas"] or 0),
                "desconto_folha": novo_folha,
                "conta": antes["conta"],
                "account_id": antes["account_id"],
                "folha_ate": _data_iso(antes["folha_ate"]),
            }

            if conta is not None:
                conta_limpa = conta.strip()
                if not conta_limpa or conta_limpa.lower() == "folha de pagamento":
                    if not novo_folha:
                        return erro(
                            "invalid",
                            "Escolha a conta de débito para tirar o empréstimo do desconto em folha.",
                        )
                    depois["conta"], depois["account_id"] = "Folha de pagamento", None
                else:
                    acc_obj = _resolve_account(conta_limpa)
                    if acc_obj is None:
                        return erro(
                            "invalid",
                            f"Conta não encontrada: '{conta}'. Use list_accounts() para ver as contas disponíveis.",
                        )
                    depois["conta"], depois["account_id"] = acc_obj["name"], acc_obj["id"]
            elif desconto_folha is False and not antes.get("account_id"):
                # Contrato criado em folha sem conta precisa escolher conta ao voltar para débito em conta.
                acc_legado = _resolve_account(antes["conta"]) if antes.get("conta") else None
                if acc_legado is None:
                    return erro(
                        "invalid",
                        "Escolha a conta de débito para tirar o empréstimo do desconto em folha.",
                    )
                depois["conta"], depois["account_id"] = acc_legado["name"], acc_legado["id"]

            if folha_antes and not novo_folha:
                # Saiu da folha: as parcelas vencidas até hoje já foram descontadas do salário, então contam como pagas
                # (sem isso viravam todas "atrasadas" de uma vez). `folha_ate` mantém no livre deste mês a parcela que
                # já saiu da renda. Contador informado junto na mesma edição vale mais que a conta pela data.
                if parcelas_pagas is None:
                    depois["parcelas_pagas"] = loan_parcelas_pagas_efetivas(antes, hoje)
                depois["folha_ate"] = hoje.isoformat()
            elif novo_folha and not folha_antes:
                # Voltou para a folha: daqui em diante o contador anda pela data de novo.
                depois["folha_ate"] = None

            # Só grava (e só guarda no Desfazer) o que mudou de verdade.
            atual = {**{c: antes[c] for c in depois if c != "folha_ate"}, "folha_ate": _data_iso(antes["folha_ate"])}
            atual["parcelas_pagas"] = int(atual["parcelas_pagas"] or 0)
            atual["desconto_folha"] = folha_antes
            campos = [c for c in _CAMPOS_EDITAVEIS if depois[c] != atual[c]]

            if campos:
                sets = ", ".join(f"{c} = %s" for c in campos)
                cur.execute(
                    f"UPDATE loans SET {sets}, updated_at = NOW() WHERE id = %s",
                    [*(depois[c] for c in campos), loan_id],
                )

            undo_token = str(uuid.uuid4())
            cur.execute(
                "INSERT INTO nami_undo (token, action, payload) VALUES (%s, 'loan_update', %s)",
                (undo_token, psycopg2.extras.Json({
                    "loan_id": loan_id,
                    "campos": campos,
                    "antes": {c: atual[c] for c in campos},
                    "depois": {c: depois[c] for c in campos},
                    # Retrato completo da forma de pagar: diz se alguma edição mais nova mexeu nela.
                    "como_paga_depois": {c: depois[c] for c in _CAMPOS_COMO_PAGA},
                })),
            )

    _touch_calendar()
    return {
        "status": "ok",
        "message": "Empréstimo atualizado",
        "undo_token": undo_token,
        "conta": depois["conta"],
        "account_id": depois["account_id"],
        "desconto_folha": novo_folha,
        "parcelas_pagas": depois["parcelas_pagas"],
    }


# Campos que a edição pode mudar, na ordem em que são gravados e desfeitos.
_CAMPOS_EDITAVEIS = ("name", "notes", "status", "parcelas_pagas", "desconto_folha", "conta", "account_id", "folha_ate")
# Como pagar a parcela: mudam juntos, então o Desfazer volta os quatro ou nenhum.
_CAMPOS_COMO_PAGA = ("desconto_folha", "conta", "account_id", "folha_ate")


def _data_iso(valor: Any) -> str | None:
    """Data em texto ``AAAA-MM-DD`` (ou None), para comparar e guardar no Desfazer em JSON."""
    d = _parse_date(valor)
    return d.isoformat() if d else None


def undo_loan_update_on_cursor(cur: Any, payload: dict) -> tuple[bool, list[str]]:
    """Desfazer uma edição de empréstimo sem apagar o que aconteceu depois dela (FR-077).

    Volta só os campos que a edição mudou, e só se nenhuma edição mais nova mexeu neles. ``parcelas_pagas``
    volta pela diferença, então uma parcela paga depois da edição continua contada.

    Quando a edição trocou folha por conta (ou o contrário), a forma de pagar e o contador são um bloco:
    voltam todos ou nenhum. Voltar só o contador deixaria meses já pagos aparecendo como atrasados.

    Args:
        cur: Cursor ativo (RealDictCursor) dentro de uma transação.
        payload: Conteúdo gravado por ``update_loan`` em ``nami_undo``.

    Returns:
        ``(mudou, pendentes)``: se algum campo voltou e quais não puderam voltar agora.
    """
    loan_id, campos = payload["loan_id"], list(payload["campos"])
    antes, depois = payload["antes"], payload["depois"]
    cur.execute(
        "SELECT name, notes, status, parcelas_pagas, desconto_folha, conta, account_id, folha_ate "
        "FROM loans WHERE id = %s FOR UPDATE",
        (loan_id,),
    )
    row = cur.fetchone()
    if not row:
        return False, []
    atual = {**row, "parcelas_pagas": int(row["parcelas_pagas"] or 0), "desconto_folha": bool(row["desconto_folha"]),
             "folha_ate": _data_iso(row["folha_ate"])}

    como_paga = [c for c in campos if c in _CAMPOS_COMO_PAGA]
    trocou_folha = "desconto_folha" in campos
    if trocou_folha:
        # Compara os quatro campos, mesmo os que esta edição não mudou: a conta pode ter sido trocada depois.
        pode_forma = all(atual[c] == v for c, v in payload["como_paga_depois"].items())
    else:
        pode_forma = all(atual[c] == depois[c] for c in como_paga)

    novos: dict[str, Any] = {}
    pendentes: list[str] = []
    for c in campos:
        if c in _CAMPOS_COMO_PAGA:
            pode = pode_forma
        elif c == "parcelas_pagas":
            pode = pode_forma or not trocou_folha
        else:
            pode = atual[c] == depois[c]
        if not pode:
            pendentes.append(c)
        elif c == "parcelas_pagas":
            novos[c] = max(atual[c] - (int(depois[c]) - int(antes[c])), 0)
        else:
            novos[c] = antes[c]

    if novos:
        sets = ", ".join(f"{c} = %s" for c in novos)
        cur.execute(f"UPDATE loans SET {sets}, updated_at = NOW() WHERE id = %s", [*novos.values(), loan_id])
    return bool(novos), pendentes


def delete_loan(loan_id: str) -> dict:
    """Remove um empréstimo do sistema (soft delete — marca deleted=TRUE).

    O registro permanece no banco para auditoria mas some das listagens.

    Args:
        loan_id: ID do empréstimo a remover.

    Returns:
        Dicionário com "status": "ok" ou "status": "error".
    """
    loan_rows = run_select(
        "SELECT name FROM loans WHERE id = %(id)s AND (deleted = FALSE OR deleted IS NULL)",
        {"id": loan_id},
    )
    if not loan_rows:
        return {"status": "error", "message": f"Empréstimo não encontrado: {loan_id}"}

    nome = loan_rows[0]["name"]

    try:
        run_dml(
            "UPDATE loans SET deleted = TRUE, updated_at = NOW() WHERE id = %(id)s",
            {"id": loan_id},
        )
        return {"status": "ok", "message": f"Empréstimo '{nome}' removido."}
    except Exception as e:
        return {"status": "error", "message": str(e)}


# ─────────────────────────────────────────────────────────────────────────────
# Pagamento e Desfazer de parcela de empréstimo (atômico — spec 092, FR-050/077)
# ─────────────────────────────────────────────────────────────────────────────

def _escolher_loan_due(cur: Any, loan: dict, pay_date: date, loan_due_override: date | None = None) -> date | None:
    """Decidir qual vencimento um pagamento quita quando ninguém disse qual

    É a parcela cobrada mais antiga: a atrasada vem antes da do mês (FR-050), mas a que venceu antes do recomeço só é
    escolhida quando não sobra nenhuma outra. Para pagar uma antiga de propósito, informe o vencimento.
    """
    if loan_due_override is not None:
        return loan_due_override
    pagos = _vencimentos_pagos(cur, loan["id"])
    abertas = loan_charged_dues(loan, pagos, ler_recomeco(cur)) or loan_open_dues(loan, pagos)
    return abertas[0][1] if abertas else pay_date


def _parcela_ja_paga(cur: Any, loan: dict, vencimento: date) -> dict | None:
    """Conferir, com o empréstimo travado, se a parcela pedida ainda está em aberto

    Returns:
        None se dá para pagar; senão a resposta pronta: "Já estava pago" ou a recusa.
    """
    cur.execute("SELECT t.id, t.source, u.token FROM transactions t LEFT JOIN nami_undo u ON u.action = 'loan_pay' "
                "AND u.undone_at IS NULL AND u.payload->>'transaction_id' = t.id "
                "WHERE t.loan_id = %s AND t.loan_due = %s AND t.deleted = FALSE LIMIT 1", (loan["id"], vencimento))
    pago = cur.fetchone() or {}
    if not pago:
        if loan["status"] == "ativo" and vencimento in [d for _, d in loan_open_dues(loan, _vencimentos_pagos(cur, loan["id"]))]:
            return None
        do_contrato = loan_due_for_month(loan, vencimento.year, vencimento.month)
        if do_contrato is None or do_contrato[1] != vencimento:
            return erro("conflict", "Essa parcela mudou. Confira no app.")
    return {"status": "ok", "already": True, "message": JA_PAGO, "transaction_id": pago.get("id"),
            "source": pago.get("source"), "recibo": pago.get("token"), "loan_due": vencimento.isoformat()}


def register_loan_payment_on_cursor(
    cur: Any,
    loan_id: str,
    data: str = "",
    valor: float | None = None,
    account_id: str = "",
    conta: str = "",
    source: str = "manual",
    loan_due_override: date | None = None,
    guardar_undo: bool = True,
    vencimento: date | None = None,
) -> dict:
    """Registrar pagamento de uma parcela de empréstimo no cursor aberto (tudo-ou-nada).

    Usada por ``register_loan_payment`` e por ``accept_inbox(..., loan_ids=...)`` para que
    o pagamento de parcela (manual ou débito automático) siga exatamente a mesma regra:
    cria a despesa ligada com ``loan_id`` e ``loan_due``, avança ``parcelas_pagas``,
    marca ``status = 'quitado'`` ao zerar e grava recibo em ``nami_undo``.

    Args:
        cur: Cursor psycopg2 (RealDictCursor) dentro de uma transação ativa.
        loan_id: ID do empréstimo.
        data: Data do pagamento ``AAAA-MM-DD`` (vazio = hoje em São Paulo).
        valor: Valor real pago (None = valor calculado da parcela).
        account_id: ID da conta de débito (opcional; usa a do empréstimo se vazio).
        conta: Nome da conta de débito (opcional).
        source: Origem do lançamento (``"manual"``, ``"banco"``, ``"plano_dividas"``).
        loan_due_override: Data de vencimento específica quitada (opcional).
        guardar_undo: Se True, grava registro em ``nami_undo`` e devolve ``undo_token``.
        vencimento: A parcela que a tela mostrou. Paga SÓ ela: se já foi paga, devolve ``already: True`` e não lança.

    Returns:
        Dicionário com ``status``, ``transaction_id``, ``undo_token``, ``parcelas_pagas``,
        ``parcelas_restantes``, ``saldo_restante``, ``loan_due``, ``quitou`` e ``celebracao``.
    """
    cur.execute(
        """
        SELECT id, name, tipo, sistema_amortizacao, valor_original,
               taxa_juros_mensal, num_parcelas_total, parcelas_pagas,
               valor_parcela, COALESCE(amortizacao_extra, 0) AS amortizacao_extra,
               primeiro_vencimento, conta, account_id, desconto_folha, status
          FROM loans
         WHERE id = %s AND (deleted = FALSE OR deleted IS NULL)
           FOR UPDATE
        """,
        (loan_id,),
    )
    loan = cur.fetchone()
    if loan and vencimento:
        # Com o empréstimo travado: dois toques, ou o aviso e o app juntos, enxergam o pagamento um do outro.
        if (resposta := _parcela_ja_paga(cur, loan, vencimento)) is not None:
            return resposta
    if not loan or loan["status"] != "ativo":
        return erro("not_found", f"Empréstimo não encontrado ou inativo: {loan_id}")

    k = int(loan["parcelas_pagas"] or 0)
    n = int(loan["num_parcelas_total"] or 0)
    if n > 0 and k >= n:
        return erro("conflict", f"Empréstimo '{loan['name']}' já está quitado ({n}/{n} parcelas)")

    pay_date_str = data or _today()
    pay_date = date.fromisoformat(pay_date_str)
    loan_due = _escolher_loan_due(cur, loan, pay_date, vencimento or loan_due_override)
    valor_efetivo = round(float(valor), 2) if valor is not None else _valor_da_parcela(loan, loan_due)
    if valor_efetivo <= 0:
        valor_efetivo = round(float(loan["valor_parcela"] or 0.0), 2)
    if valor_efetivo <= 0:
        return erro("invalid", "O valor da parcela precisa ser maior que zero.")

    categoria = _CATEGORIA_MAP.get(loan["tipo"], "Inbox")
    acc_id = account_id or loan.get("account_id") or ""
    acc_name = conta or loan.get("conta") or ""

    # Cria a transação Despesa na mesma transação do banco.
    tx = create_transaction_on_cursor(
        cur,
        name=f"Parcela {k + 1}/{n} — {loan['name']}" if n > 0 else f"Parcela — {loan['name']}",
        valor=valor_efetivo,
        tipo="Despesa",
        categoria=categoria,
        conta=acc_name,
        account_id=acc_id,
        data=pay_date_str,
        source=source,
    )
    if tx.get("status") != "ok":
        return erro("invalid", f"Erro ao registrar transação: {tx.get('message')}")
    tx_id = tx["id"]

    # Vincula loan_id e loan_due na transação criada para o plano nunca contar em dobro.
    cur.execute(
        "UPDATE transactions SET loan_id = %s, loan_due = %s WHERE id = %s",
        (loan_id, loan_due, tx_id),
    )

    k_novo = k + 1
    saldo_restante = loan_balance_value({**loan, "parcelas_pagas": k_novo})
    quitou = (n > 0 and k_novo >= n) or saldo_restante <= 0.01
    novo_status = "quitado" if quitou else "ativo"

    cur.execute(
        """
        UPDATE loans
           SET parcelas_pagas = %s,
               status = %s,
               updated_at = NOW()
         WHERE id = %s
        """,
        (k_novo, novo_status, loan_id),
    )

    undo_token = None
    if guardar_undo:
        undo_token = str(uuid.uuid4())
        cur.execute(
            "INSERT INTO nami_undo (token, action, payload) VALUES (%s, 'loan_pay', %s)",
            (undo_token, psycopg2.extras.Json({
                "loan_id": loan_id,
                "transaction_id": tx_id,
                "parcelas_pagas_antes": k,
                "status_antes": loan["status"],
                "loan_due": loan_due.isoformat() if loan_due else None,
            })),
        )

    valor_liberado = round(float(loan["valor_parcela"] or valor_efetivo), 2) if (quitou and not loan.get("desconto_folha")) else 0.0
    celebracao = mensagem_celebracao_quitacao(loan["name"], valor_liberado) if quitou else None
    return {
        "status": "ok",
        "message": (
            f"Parcela {k_novo}/{n} de '{loan['name']}' registrada — R${valor_efetivo:.2f}. "
            f"Saldo restante: R${saldo_restante:.2f} ({max(n - k_novo, 0)} parcelas)"
        ),
        "parcelas_pagas": k_novo,
        "parcelas_restantes": max(n - k_novo, 0),
        "saldo_restante": saldo_restante,
        "transaction_id": tx_id,
        "loan_due": loan_due.isoformat() if loan_due else None,
        "undo_token": undo_token,
        "quitou": quitou,
        "valor_liberado_mensal": valor_liberado,
        "celebracao": celebracao,
    }


def undo_loan_payment_on_cursor(cur: Any, loan_id: str, transaction_id: str) -> bool:
    """Desfazer pagamento de parcela de empréstimo no cursor aberto (idempotente).

    Soft-deleta a transação e volta ``parcelas_pagas`` em 1 (e ``status`` para ``'ativo'``),
    só se a transação ainda estiver viva.

    Args:
        cur: Cursor ativo dentro de uma transação.
        loan_id: ID do empréstimo.
        transaction_id: ID da transação criada pelo pagamento.

    Returns:
        ``True`` se encontrou a transação ligada ao empréstimo; ``False`` se não existe.
    """
    cur.execute(
        "SELECT id, deleted FROM transactions WHERE id = %s AND loan_id = %s FOR UPDATE",
        (transaction_id, loan_id),
    )
    tx = cur.fetchone()
    if not tx:
        return False
    if tx["deleted"]:
        return True
    cur.execute("SELECT id, parcelas_pagas FROM loans WHERE id = %s FOR UPDATE", (loan_id,))
    loan = cur.fetchone()
    cur.execute("UPDATE transactions SET deleted = TRUE, updated_at = NOW() WHERE id = %s", (transaction_id,))
    if loan:
        novo_k = max(int(loan["parcelas_pagas"] or 0) - 1, 0)
        cur.execute(
            "UPDATE loans SET parcelas_pagas = %s, status = 'ativo', updated_at = NOW() WHERE id = %s",
            (novo_k, loan_id),
        )
    return True


def undo_loan_extra_on_cursor(cur: Any, loan_id: str, transaction_id: str, valor: float) -> bool:
    """Desfazer um pagamento extra de empréstimo no cursor aberto (idempotente).

    Apaga (exclusão lógica) a despesa e tira ``valor`` da amortização extra, só se a despesa ainda estiver
    viva. Tira a diferença, então outros extras pagos depois continuam valendo.

    Args:
        cur: Cursor ativo dentro de uma transação.
        loan_id: ID do empréstimo.
        transaction_id: ID da despesa criada pelo pagamento extra.
        valor: Quanto esse pagamento abateu.

    Returns:
        ``True`` se a despesa existe; ``False`` se não achou.
    """
    cur.execute(
        "SELECT deleted FROM transactions WHERE id = %s AND loan_id = %s FOR UPDATE", (transaction_id, loan_id),
    )
    tx = cur.fetchone()
    if not tx:
        return False
    if tx["deleted"]:
        return True
    cur.execute("SELECT * FROM loans WHERE id = %s FOR UPDATE", (loan_id,))
    loan = cur.fetchone()
    cur.execute("UPDATE transactions SET deleted = TRUE, updated_at = NOW() WHERE id = %s", (transaction_id,))
    if loan:
        novo_extra = round(max(float(loan["amortizacao_extra"] or 0.0) - float(valor), 0.0), 2)
        saldo = loan_balance_value({**loan, "amortizacao_extra": novo_extra})
        cur.execute(
            "UPDATE loans SET amortizacao_extra = %s, status = %s, updated_at = NOW() WHERE id = %s",
            (novo_extra, "ativo" if saldo > 0.01 else "quitado", loan_id),
        )
    return True


def delete_loan_transaction(transaction_id: str) -> bool:
    """Apagar um lançamento ligado a empréstimo desfazendo o pagamento, tudo ou nada.

    Usada por ``delete_transaction``. Marca o recibo como desfeito, então repetir ou tocar em Desfazer depois
    não tira a parcela nem o extra duas vezes.

    Args:
        transaction_id: ID do lançamento.

    Returns:
        ``True`` se apagou agora; ``False`` se não existe, já estava apagado ou não é de empréstimo.
    """
    with get_conn() as conn:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            # Trava o recibo primeiro, na mesma ordem do Desfazer, para os dois nunca ficarem esperando um pelo outro.
            cur.execute(
                "SELECT token, payload FROM nami_undo WHERE action IN ('loan_pay', 'debt_pay_loan_extra') "
                "AND payload->>'transaction_id' = %s FOR UPDATE",
                (transaction_id,),
            )
            recibo = cur.fetchone()
            cur.execute(
                "SELECT loan_id, loan_due, valor FROM transactions "
                "WHERE id = %s AND deleted = FALSE AND loan_id IS NOT NULL FOR UPDATE",
                (transaction_id,),
            )
            tx = cur.fetchone()
            if not tx:
                return False
            if tx["loan_due"] is not None:
                undo_loan_payment_on_cursor(cur, tx["loan_id"], transaction_id)
            else:
                # Sem vencimento é pagamento extra; o recibo guarda quanto ele abateu de verdade.
                valor = recibo["payload"].get("valor_efetivo") if recibo else None
                undo_loan_extra_on_cursor(cur, tx["loan_id"], transaction_id, float(tx["valor"]) if valor is None else valor)
            if recibo:
                cur.execute("UPDATE nami_undo SET undone_at = clock_timestamp() WHERE token = %s", (recibo["token"],))
    return True


@com_banco
def register_loan_payment(loan_id: str, data: str = "", valor: float | None = None) -> dict:
    """Registra o pagamento de uma parcela de empréstimo ou financiamento.

    Incrementa ``parcelas_pagas``, cria a transação Despesa ligada ao empréstimo
    (``loan_id`` / ``loan_due``) e devolve ``undo_token`` para desfazer.
    No plano do mês, pagar a parcela solta a reserva e muda o "livre" em R$ 0 (FR-071/SC-016).

    Args:
        loan_id: ID do empréstimo (retornado por register_loan).
        data: Data do pagamento no formato AAAA-MM-DD (padrão: hoje em São Paulo).
        valor: Valor real pago em reais (opcional; padrão = valor da parcela).

    Returns:
        Dicionário com status, saldo restante, parcelas restantes, ``transaction_id``,
        ``undo_token``, ``quitou`` e ``celebracao``.
    """
    with get_conn() as conn:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            res = register_loan_payment_on_cursor(cur, loan_id=loan_id, data=data, valor=valor)
    if res.get("status") == "ok":
        _touch_calendar()
    return res


@com_banco
def undo_loan_payment(loan_id: str = "", transaction_id: str = "", undo_token: str = "") -> dict:
    """Desfaz o pagamento de uma parcela de empréstimo (idempotente — FR-077).

    Apaga (exclusão lógica) a despesa criada e devolve ``parcelas_pagas`` e ``status``
    para como estavam antes. Aceita ``undo_token`` ou o par ``(loan_id, transaction_id)``.

    Args:
        loan_id: ID do empréstimo (opcional quando ``undo_token`` é informado).
        transaction_id: ID da transação devolvido por ``register_loan_payment`` (opcional).
        undo_token: Token de Desfazer devolvido por ``register_loan_payment`` (opcional).

    Returns:
        ``{"status": "ok"}`` (também ao repetir), ou erro ``not_found``.
    """
    with get_conn() as conn:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            lid, tid = loan_id, transaction_id
            acao = None
            if undo_token:
                cur.execute(
                    "SELECT * FROM nami_undo WHERE token = %s AND action = 'loan_pay' FOR UPDATE",
                    (undo_token,),
                )
                acao = cur.fetchone()
                if not acao:
                    return erro("not_found", "Não achei esse pagamento de empréstimo para desfazer.")
                if acao["undone_at"]:
                    return {"status": "ok"}
                lid = acao["payload"]["loan_id"]
                tid = acao["payload"]["transaction_id"]
            if not lid or not tid:
                return erro("invalid", "Informe undo_token ou loan_id e transaction_id.")
            if not undo_loan_payment_on_cursor(cur, lid, tid):
                return erro("not_found", "Não achei esse pagamento de empréstimo para desfazer.")
            if acao:
                cur.execute("UPDATE nami_undo SET undone_at = clock_timestamp() WHERE token = %s", (acao["token"],))
            else:
                # Marca eventual registro correspondente em nami_undo como desfeito.
                cur.execute(
                    "UPDATE nami_undo SET undone_at = clock_timestamp() "
                    "WHERE action = 'loan_pay' AND undone_at IS NULL AND payload->>'transaction_id' = %s",
                    (tid,),
                )
    _touch_calendar()
    return {"status": "ok", "message": "Pagamento de parcela desfeito."}
