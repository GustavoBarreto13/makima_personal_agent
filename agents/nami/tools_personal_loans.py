"""Ferramentas de empréstimos pessoa-a-pessoa (p2p) do agente Nami (specs 046 e 092).

Empréstimos informais entre pessoas — direção (emprestei/peguei), sem juros,
com ou sem parcelamento, data ou valor mensal opcionais (FR-055).
Quando ``direction == 'borrowed'`` e há data (``due_date`` / ``next_due_day``) ou
``monthly_amount``, entra em "A pagar" e no "livre"; sem isso, fica só na lista, sem cobrança.

Usage:
    Importado automaticamente pelo nami_agent em agents/nami/agent.py e pelo
    router webapp/backend/routers/finances.py.
"""

from __future__ import annotations

from datetime import date
import uuid
from typing import Any

import psycopg2.extras

from agents.db import get_conn, run_dml, run_select
from agents.nami.debt_math import mensagem_celebracao_quitacao
from agents.nami.schema import com_banco, ensure_schema, erro
from agents.nami.tools import _resolve_account, _today, _today_date, _touch_calendar, create_transaction_on_cursor
from agents.nami.tools_credit_cards import _add_months, _clamp_day
from agents.nami.tools_loans import JA_PAGO

# Direções aceitas: "lent" = eu emprestei a alguém; "borrowed" = alguém me emprestou.
DIRECTIONS_VALIDAS = {"lent", "borrowed"}
STATUS_VALIDOS = {"ativo", "quitado", "resolvido"}


# ─── Helpers puros de saldo e vencimento ─────────────────────────────────────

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


def personal_loan_remaining(loan: dict) -> float:
    """Calcular quanto ainda falta pagar de um empréstimo pessoa-a-pessoa.

    Respeita ``paid_amount`` quando gravado; para registros antigos (sem ``paid_amount``),
    estima proporcionalmente por ``paid_installments / installments``.

    Args:
        loan: Linha de ``personal_loans``.

    Returns:
        Saldo restante em reais (>= 0), arredondado em 2 casas.
    """
    if (loan.get("status") or "ativo") != "ativo":
        return 0.0
    total = max(float(loan.get("total_amount") or 0.0), 0.0)
    paid_amt = float(loan.get("paid_amount") or 0.0)
    inst = max(int(loan.get("installments") or 1), 1)
    paid_inst = max(int(loan.get("paid_installments") or 0), 0)
    if paid_amt <= 0 and paid_inst > 0:
        paid_amt = total * min(paid_inst, inst) / inst
    return round(max(total - paid_amt, 0.0), 2) + 0.0


def personal_loan_monthly_value(loan: dict) -> float:
    """Calcular o valor mensal combinado de uma dívida com pessoa (0 se não tem agenda)."""
    restante = personal_loan_remaining(loan)
    if restante <= 0.01:
        return 0.0
    if loan.get("monthly_amount") is not None and float(loan["monthly_amount"]) > 0:
        return round(min(float(loan["monthly_amount"]), restante), 2) + 0.0
    if loan.get("due_date") is not None or loan.get("next_due_day") is not None:
        inst = max(int(loan.get("installments") or 1), 1)
        parcela = round(float(loan.get("total_amount") or 0.0) / inst, 2)
        return round(min(parcela, restante), 2) + 0.0
    return 0.0


def personal_loan_has_schedule(loan: dict) -> bool:
    """Dizer se a dívida com pessoa tem data ou valor mensal combinado (FR-055)."""
    return bool(
        loan.get("due_date") is not None
        or loan.get("next_due_day") is not None
        or (loan.get("monthly_amount") is not None and float(loan["monthly_amount"]) > 0)
    )


def personal_loan_due_for_month(loan: dict, year: int, month: int) -> date | None:
    """Calcular a data de vencimento da parcela de ``personal_loans`` num dado mês, ou None.

    Args:
        loan: Linha de ``personal_loans``.
        year: Ano desejado.
        month: Mês desejado (1 a 12).

    Returns:
        Data de vencimento no mês informado, ou ``None`` se não há cobrança nesse mês.
    """
    if not personal_loan_has_schedule(loan) or personal_loan_remaining(loan) <= 0.01:
        return None
    due_d = _parse_date(loan.get("due_date"))
    monthly = loan.get("monthly_amount")
    inst = max(int(loan.get("installments") or 1), 1)

    if due_d is not None:
        # Pagamento único com data marcada: cai só no mês dessa data (ou atrasada se passou).
        if inst == 1 and (monthly is None or float(monthly) <= 0):
            return due_d if (due_d.year, due_d.month) == (year, month) else None
        diff = (year - due_d.year) * 12 + (month - due_d.month)
        if diff < 0:
            return None
        if monthly is None and diff >= inst:
            return None
        return _clamp_day(year, month, due_d.day)

    if loan.get("next_due_day") is not None:
        return _clamp_day(year, month, int(loan["next_due_day"]))

    # Só monthly_amount sem dia definido: vence no último dia do mês.
    return _clamp_day(year, month, 28)


# ─── Ferramentas públicas ────────────────────────────────────────────────────

@com_banco
def list_personal_loans(direction: str = "", include_resolved: bool = False) -> dict:
    """Lista empréstimos pessoa-a-pessoa não deletados.

    Args:
        direction: Filtro opcional — "lent" (emprestei) ou "borrowed" (peguei).
            Vazio traz os dois.
        include_resolved: Se True, inclui também quitados/resolvidos.

    Returns:
        ``{"status": "ok", "loans": [...]}``.
    """
    if direction and direction not in DIRECTIONS_VALIDAS:
        return erro("invalid", "direction deve ser 'lent' ou 'borrowed'")

    sql = """
        SELECT id, direction, person_name, total_amount, installments,
               paid_installments, next_due_day,
               due_date::text AS due_date, monthly_amount,
               COALESCE(paid_amount, 0) AS paid_amount,
               COALESCE(status, 'ativo') AS status,
               account_id, note, created_at::text AS created_at
          FROM personal_loans
         WHERE deleted = FALSE
    """
    params: dict[str, Any] = {}
    if direction:
        sql += " AND direction = %(direction)s"
        params["direction"] = direction
    if not include_resolved:
        sql += " AND COALESCE(status, 'ativo') = 'ativo'"
    sql += " ORDER BY created_at DESC"

    rows = run_select(sql, params)
    for r in rows:
        r["total_amount"] = round(float(r["total_amount"]), 2)
        r["paid_amount"] = round(float(r["paid_amount"] or 0.0), 2)
        r["monthly_amount"] = round(float(r["monthly_amount"]), 2) if r["monthly_amount"] is not None else None
        r["saldo_restante"] = personal_loan_remaining(r)
        r["valor_mensal"] = personal_loan_monthly_value(r)
        r["entra_no_livre"] = r["direction"] == "borrowed" and personal_loan_has_schedule(r) and r["saldo_restante"] > 0
    return {"status": "ok", "loans": rows}


@com_banco
def create_personal_loan(
    direction: str,
    person_name: str,
    total_amount: float,
    installments: int = 1,
    paid_installments: int = 0,
    next_due_day: int | None = None,
    due_date: str | None = None,
    monthly_amount: float | None = None,
    note: str = "",
) -> dict:
    """Registra um novo empréstimo pessoa-a-pessoa.

    Para ``direction='borrowed'`` (dívida com pessoa): se ``due_date``, ``next_due_day``
    ou ``monthly_amount`` forem informados, entra em "A pagar" e no "livre" (FR-055);
    sem eles, fica só na lista, sem cobrança.

    Args:
        direction: "lent" (emprestei) ou "borrowed" (peguei emprestado).
        person_name: Nome da pessoa envolvida.
        total_amount: Valor total do empréstimo.
        installments: Número de parcelas (1 = pagamento único/livre).
        paid_installments: Quantas parcelas já foram quitadas.
        next_due_day: Dia do mês de vencimento (1-28), opcional.
        due_date: Data de vencimento ``AAAA-MM-DD`` (1ª parcela ou pagamento único), opcional.
        monthly_amount: Valor combinado por mês em reais, opcional.
        note: Observação livre.

    Returns:
        ``{"status": "ok", "id": ...}`` ou ``{"status": "error", "message": ...}``.
    """
    if direction not in DIRECTIONS_VALIDAS:
        return erro("invalid", "direction deve ser 'lent' ou 'borrowed'")
    if total_amount <= 0:
        return erro("invalid", "total_amount deve ser positivo")
    if next_due_day is not None and not 1 <= int(next_due_day) <= 28:
        return erro("invalid", "next_due_day deve ser entre 1 e 28")
    if monthly_amount is not None and float(monthly_amount) <= 0:
        return erro("invalid", "monthly_amount deve ser positivo")
    due_parsed = None
    if due_date:
        due_parsed = _parse_date(due_date)
        if due_parsed is None:
            return erro("invalid", "due_date deve estar no formato AAAA-MM-DD")

    inst = max(int(installments), 1)
    paid_inst = max(int(paid_installments), 0)
    paid_amt = round(float(total_amount) * min(paid_inst, inst) / inst, 2) if paid_inst > 0 else 0.0
    loan_id = str(uuid.uuid4())
    run_dml(
        """
        INSERT INTO personal_loans
            (id, direction, person_name, total_amount, installments,
             paid_installments, next_due_day, due_date, monthly_amount,
             paid_amount, status, note, created_at, deleted)
        VALUES
            (%(id)s, %(direction)s, %(person_name)s, %(total_amount)s, %(installments)s,
             %(paid_installments)s, %(next_due_day)s, %(due_date)s, %(monthly_amount)s,
             %(paid_amount)s, 'ativo', %(note)s, NOW(), FALSE)
        """,
        {
            "id": loan_id,
            "direction": direction,
            "person_name": person_name,
            "total_amount": round(float(total_amount), 2),
            "installments": inst,
            "paid_installments": paid_inst,
            "next_due_day": next_due_day,
            "due_date": due_parsed,
            "monthly_amount": round(float(monthly_amount), 2) if monthly_amount is not None else None,
            "paid_amount": paid_amt,
            "note": note or None,
        },
    )
    return {"status": "ok", "id": loan_id, "message": f"Empréstimo com {person_name} registrado"}


@com_banco
def update_personal_loan(
    id: str,
    person_name: str = "",
    total_amount: float | None = None,
    installments: int | None = None,
    paid_installments: int | None = None,
    next_due_day: int | None = None,
    due_date: str | None = None,
    monthly_amount: float | None = None,
    clear_schedule: bool = False,
    note: str = "",
) -> dict:
    """Edita campos de um empréstimo pessoa-a-pessoa. Só altera os campos informados.

    Args:
        id: ID do empréstimo.
        person_name: Novo nome da pessoa (opcional).
        total_amount: Novo valor total (opcional).
        installments: Novo número de parcelas (opcional).
        paid_installments: Corrige o contador de parcelas pagas (opcional).
        next_due_day: Novo dia de vencimento (1-28), opcional.
        due_date: Nova data de vencimento ``AAAA-MM-DD`` (opcional).
        monthly_amount: Novo valor mensal combinado (opcional).
        clear_schedule: Se True, remove data e valor mensal (sai de "A pagar" e do "livre").
        note: Nova observação (opcional).

    Returns:
        ``{"status": "ok", "message": ...}`` ou ``{"status": "error", "message": ...}``.
    """
    sets: list[str] = []
    params: dict[str, Any] = {"id": id}

    if person_name:
        sets.append("person_name = %(person_name)s")
        params["person_name"] = person_name
    if total_amount is not None:
        if float(total_amount) <= 0:
            return erro("invalid", "total_amount deve ser positivo")
        sets.append("total_amount = %(total_amount)s")
        params["total_amount"] = round(float(total_amount), 2)
    if installments is not None:
        sets.append("installments = %(installments)s")
        params["installments"] = max(int(installments), 1)
    if paid_installments is not None:
        sets.append("paid_installments = %(paid_installments)s")
        params["paid_installments"] = max(int(paid_installments), 0)
    if clear_schedule:
        sets.append("due_date = NULL")
        sets.append("next_due_day = NULL")
        sets.append("monthly_amount = NULL")
    else:
        if next_due_day is not None:
            if not 1 <= int(next_due_day) <= 28:
                return erro("invalid", "next_due_day deve ser entre 1 e 28")
            sets.append("next_due_day = %(next_due_day)s")
            params["next_due_day"] = int(next_due_day)
        if due_date is not None:
            if due_date == "":
                sets.append("due_date = NULL")
            else:
                d = _parse_date(due_date)
                if d is None:
                    return erro("invalid", "due_date deve estar no formato AAAA-MM-DD")
                sets.append("due_date = %(due_date)s")
                params["due_date"] = d
        if monthly_amount is not None:
            if float(monthly_amount) <= 0:
                return erro("invalid", "monthly_amount deve ser positivo")
            sets.append("monthly_amount = %(monthly_amount)s")
            params["monthly_amount"] = round(float(monthly_amount), 2)
    if note:
        sets.append("note = %(note)s")
        params["note"] = note

    if not sets:
        return erro("invalid", "Nenhum campo para atualizar")

    affected = run_dml(
        f"UPDATE personal_loans SET {', '.join(sets)} WHERE id = %(id)s AND deleted = FALSE",
        params,
    )
    if affected == 0:
        return erro("not_found", f"Empréstimo não encontrado: {id}")
    return {"status": "ok", "message": "Empréstimo atualizado"}


def _pago_no_mes(cur: Any, id: str, meses: set[str]) -> bool:
    """Dizer se a dívida com a pessoa já recebeu algum pagamento num destes meses (``AAAA-MM``)"""
    cur.execute("SELECT 1 FROM nami_debt_plan_months m, jsonb_array_elements(m.pagamentos) p WHERE m.month = ANY(%s) "
                "AND p->>'debt_id' = %s AND COALESCE((p->>'ativo')::boolean, TRUE) LIMIT 1", (list(meses), id))
    return cur.fetchone() is not None


def register_personal_loan_payment_on_cursor(
    cur: Any,
    id: str,
    valor: float | None = None,
    data: str = "",
    lanca_despesa: bool = False,
    conta: str = "",
    vencimento: date | None = None,
) -> dict:
    """Registrar pagamento de parcela/parte de dívida com pessoa no cursor aberto (atômico).

    Se ``lanca_despesa=True``, lança uma Despesa em ``transactions`` (a reserva do mês é solta).
    Caso contrário, mantém o comportamento informal sem lançar despesa e grava o pagamento
    do mês em ``nami_debt_plan_months`` para o "livre" não subir (delta R$ 0 — SC-016).
    Sempre grava recibo em ``nami_undo`` para permitir Desfazer (FR-077).

    Args:
        cur: Cursor ativo (RealDictCursor).
        id: ID do empréstimo pessoa-a-pessoa.
        valor: Valor pago (opcional; padrão = parcela/valor mensal).
        data: Data do pagamento ``AAAA-MM-DD`` (vazio = hoje em São Paulo).
        lanca_despesa: Se True, cria Despesa em ``transactions``.
        conta: Conta bancária (quando ``lanca_despesa=True``).
        vencimento: O vencimento que a tela mostrou. Se já houve pagamento nesse mês, devolve ``already: True`` e não lança.

    Returns:
        Dicionário com progresso, saldo restante, ``undo_token``, ``quitou`` e ``celebracao``.
    """
    cur.execute(
        "SELECT * FROM personal_loans WHERE id = %s AND deleted = FALSE FOR UPDATE",
        (id,),
    )
    loan = cur.fetchone()
    if not loan:
        return erro("not_found", f"Empréstimo não encontrado: {id}")
    if vencimento and (loan["status"] == "quitado" or _pago_no_mes(cur, id, {vencimento.isoformat()[:7], (data or _today())[:7]})):
        # É a mesma pergunta de "A pagar": quem já recebeu alguma parte no mês não aparece mais lá.
        return {"status": "ok", "already": True, "message": JA_PAGO}
    if (loan.get("status") or "ativo") != "ativo":
        return erro("conflict", f"Empréstimo com {loan['person_name']} já está resolvido ou quitado")

    restante_antes = personal_loan_remaining(loan)
    if restante_antes <= 0.01:
        return erro("conflict", f"Empréstimo com {loan['person_name']} já está quitado")

    pay_date_str = data or _today()
    pay_date = date.fromisoformat(pay_date_str)
    mes_key = f"{pay_date.year}-{pay_date.month:02d}"

    valor_padrao = personal_loan_monthly_value(loan) or round(
        float(loan["total_amount"]) / max(int(loan["installments"] or 1), 1), 2
    )
    valor_pago = round(min(float(valor), restante_antes), 2) if valor is not None else round(min(valor_padrao, restante_antes), 2)
    if valor_pago <= 0:
        return erro("invalid", "O valor do pagamento precisa ser maior que zero.")

    paid_inst_antes = int(loan["paid_installments"] or 0)
    paid_amt_antes = float(loan["paid_amount"] or 0.0)
    if paid_amt_antes <= 0 and paid_inst_antes > 0:
        paid_amt_antes = round(float(loan["total_amount"]) * paid_inst_antes / max(int(loan["installments"] or 1), 1), 2)

    novo_paid_amt = round(min(paid_amt_antes + valor_pago, float(loan["total_amount"])), 2)
    novo_paid_inst = min(paid_inst_antes + 1, int(loan["installments"] or 1))
    saldo_depois = round(max(float(loan["total_amount"]) - novo_paid_amt, 0.0), 2)
    quitou = saldo_depois <= 0.01 or (
        loan.get("monthly_amount") is None and novo_paid_inst >= int(loan["installments"] or 1)
    )
    if quitou:
        novo_paid_amt = round(float(loan["total_amount"]), 2)
        novo_paid_inst = int(loan["installments"] or 1)
        saldo_depois = 0.0
    novo_status = "quitado" if quitou else "ativo"

    tx_id = None
    due_mes = personal_loan_due_for_month(loan, pay_date.year, pay_date.month)
    if lanca_despesa and loan["direction"] == "borrowed":
        acc = _resolve_account(conta) if conta else None
        if conta and acc is None:
            return erro("invalid", f"Conta não encontrada: '{conta}'")
        tx = create_transaction_on_cursor(
            cur,
            name=f"Pagamento — {loan['person_name']}",
            valor=valor_pago,
            tipo="Despesa",
            categoria="Inbox",
            conta=acc["name"] if acc else "",
            account_id=acc["id"] if acc else "",
            data=pay_date_str,
            source="plano_dividas",
        )
        if tx.get("status") != "ok":
            return erro("invalid", tx["message"])
        tx_id = tx["id"]
        cur.execute(
            "UPDATE transactions SET personal_loan_id = %s, personal_loan_due = %s WHERE id = %s",
            (id, due_mes or pay_date, tx_id),
        )

    cur.execute(
        """
        UPDATE personal_loans
           SET paid_installments = %s,
               paid_amount = %s,
               status = %s
         WHERE id = %s
        """,
        (novo_paid_inst, novo_paid_amt, novo_status, id),
    )

    # Registra todo pagamento de dívida com pessoa (borrowed) em nami_debt_plan_months,
    # tanto para o /debts saber o que já foi pago no mês quanto para o livre manter delta R$ 0.
    pag_id = str(uuid.uuid4())
    registrou_mes = False
    tem_agenda = personal_loan_has_schedule(loan)
    if loan["direction"] == "borrowed":
        cur.execute(
            """
            INSERT INTO nami_debt_plan_months (month, modo, pagamentos)
            VALUES (%s, 'normal', '[]'::jsonb)
            ON CONFLICT (month) DO NOTHING
            """,
            (mes_key,),
        )
        cur.execute("SELECT pagamentos FROM nami_debt_plan_months WHERE month = %s FOR UPDATE", (mes_key,))
        pags = list(cur.fetchone()["pagamentos"] or [])
        pags.append({
            "id": pag_id,
            "tipo": "pessoa",
            "debt_id": id,
            "valor": valor_pago,
            "valor_previsto": valor_padrao if tem_agenda else 0.0,
            "transfer_id": None,
            "transaction_id": tx_id,
            "data": pay_date_str,
            "ativo": True,
        })
        cur.execute(
            "UPDATE nami_debt_plan_months SET pagamentos = %s, updated_at = clock_timestamp() WHERE month = %s",
            (psycopg2.extras.Json(pags), mes_key),
        )
        registrou_mes = True

    # Guarda o delta pago (não só o valor absoluto anterior) para Desfazer fora de ordem nunca apagar outro pagamento.
    valor_delta = round(novo_paid_amt - paid_amt_antes, 2)
    inst_delta = max(novo_paid_inst - paid_inst_antes, 0)
    undo_token = str(uuid.uuid4())
    cur.execute(
        "INSERT INTO nami_undo (token, action, payload) VALUES (%s, 'personal_loan_pay', %s)",
        (undo_token, psycopg2.extras.Json({
            "personal_loan_id": id,
            "valor_pago": valor_delta,
            "installment_delta": inst_delta,
            "paid_installments_antes": paid_inst_antes,
            "paid_amount_antes": paid_amt_antes,
            "status_antes": loan.get("status") or "ativo",
            "transaction_id": tx_id,
            "month": mes_key if registrou_mes else None,
            "payment_id": pag_id if registrou_mes else None,
        })),
    )

    valor_liberado = round(valor_padrao, 2) if (quitou and tem_agenda) else 0.0
    celebracao = mensagem_celebracao_quitacao(loan["person_name"], valor_liberado or valor_pago) if quitou else None
    return {
        "status": "ok",
        "paid_installments": novo_paid_inst,
        "installments": int(loan["installments"] or 1),
        "paid_amount": novo_paid_amt,
        "saldo_restante": saldo_depois,
        "transaction_id": tx_id,
        "undo_token": undo_token,
        "quitou": quitou,
        "valor_liberado_mensal": valor_liberado,
        "celebracao": celebracao,
        "message": f"Parcela {novo_paid_inst}/{loan['installments']} de {loan['person_name']} registrada",
    }


@com_banco
def register_personal_loan_payment(
    id: str,
    valor: float | None = None,
    data: str = "",
    lanca_despesa: bool = False,
    conta: str = "",
) -> dict:
    """Registra que uma parcela ou parte da dívida com pessoa foi paga (com Desfazer).

    Por padrão não lança despesa (comportamento informal), mas mantém o "livre" em delta
    R$ 0 quando a dívida estava agendada no mês. Para lançar despesa na conta, passe
    ``lanca_despesa=True``.

    Args:
        id: ID do empréstimo pessoa-a-pessoa.
        valor: Valor pago em reais (opcional; padrão = parcela/valor mensal).
        data: Data ``AAAA-MM-DD`` (vazio = hoje em São Paulo).
        lanca_despesa: Se True, também grava uma Despesa na conta.
        conta: Nome da conta (opcional, usado quando ``lanca_despesa=True``).

    Returns:
        Dicionário com progresso, saldo restante, ``undo_token``, ``quitou`` e ``celebracao``.
    """
    with get_conn() as conn:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            res = register_personal_loan_payment_on_cursor(
                cur, id=id, valor=valor, data=data, lanca_despesa=lanca_despesa, conta=conta,
            )
    if res.get("status") == "ok" and res.get("transaction_id"):
        _touch_calendar()
    return res


@com_banco
def resolve_personal_loan(id: str, motivo: str = "") -> dict:
    """Marca uma dívida com pessoa como resolvida por fora ou perdoada, sem lançar gasto.

    Atende o caso em que a pessoa perdoou a dívida ou ela foi acertada fora do app:
    sai da lista de dívidas ativas, sem criar transação, com ``undo_token`` para desfazer.

    Args:
        id: ID do empréstimo pessoa-a-pessoa.
        motivo: Nota opcional (ex.: "Perdoada" ou "Acertada por fora").

    Returns:
        ``{"status": "ok", "undo_token": ..., "message": ...}`` ou erro.
    """
    with get_conn() as conn:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute("SELECT * FROM personal_loans WHERE id = %s AND deleted = FALSE FOR UPDATE", (id,))
            loan = cur.fetchone()
            if not loan:
                return erro("not_found", f"Empréstimo não encontrado: {id}")
            status_antes = loan.get("status") or "ativo"
            nota_antes = loan.get("note")
            nova_nota = nota_antes
            if motivo:
                nova_nota = f"{nota_antes} · {motivo}" if nota_antes else motivo
            cur.execute(
                "UPDATE personal_loans SET status = 'resolvido', note = %s WHERE id = %s",
                (nova_nota, id),
            )
            undo_token = str(uuid.uuid4())
            cur.execute(
                "INSERT INTO nami_undo (token, action, payload) VALUES (%s, 'personal_loan_resolve', %s)",
                (undo_token, psycopg2.extras.Json({
                    "personal_loan_id": id,
                    "status_antes": status_antes,
                    "note_antes": nota_antes,
                    # Se um pagamento for desfeito depois, o Desfazer daqui sabe que precisa refazer o status.
                    "paid_amount_antes": float(loan.get("paid_amount") or 0.0),
                })),
            )
    return {
        "status": "ok",
        "undo_token": undo_token,
        "message": f"Dívida com {loan['person_name']} marcada como resolvida, sem lançar gasto.",
    }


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


def undo_personal_loan_payment_on_cursor(cur: Any, payload: dict) -> None:
    """Desfazer um pagamento de dívida com pessoa no cursor aberto.

    Apaga (exclusão lógica) a despesa, se houve, e tira só o que este pagamento somou: outro pagamento feito
    depois continua valendo. Quem chama confere e marca o recibo, para não tirar duas vezes.

    Args:
        cur: Cursor ativo (RealDictCursor) dentro de uma transação.
        payload: Recibo ``personal_loan_pay`` gravado em ``nami_undo``.
    """
    if payload.get("transaction_id"):
        cur.execute("UPDATE transactions SET deleted = TRUE, updated_at = NOW() WHERE id = %s", (payload["transaction_id"],))
    cur.execute(
        "SELECT total_amount, status, paid_installments, COALESCE(paid_amount, 0) AS paid_amount "
        "FROM personal_loans WHERE id = %s FOR UPDATE",
        (payload["personal_loan_id"],),
    )
    row = cur.fetchone()
    if row:
        novo_pago = round(max(float(row["paid_amount"]) - float(payload["valor_pago"]), 0.0), 2)
        novas_parcelas = max(int(row["paid_installments"] or 0) - int(payload["installment_delta"]), 0)
        novo_status = "ativo" if float(row["total_amount"]) - novo_pago > 0.01 else "quitado"
        # Dívida perdoada ou acertada por fora depois do pagamento continua assim até desfazer aquela resolução.
        if row["status"] == "resolvido":
            novo_status = "resolvido"
        cur.execute(
            "UPDATE personal_loans SET paid_installments = %s, paid_amount = %s, status = %s WHERE id = %s",
            (novas_parcelas, novo_pago, novo_status, payload["personal_loan_id"]),
        )
    _desativar_pagamento_mes(cur, payload.get("month"), payload.get("payment_id"))


def delete_personal_loan_transaction(transaction_id: str) -> bool:
    """Apagar a despesa de um pagamento a pessoa devolvendo o saldo devido, tudo ou nada.

    Usada por ``delete_transaction``. Marca o recibo como desfeito, então repetir ou tocar em Desfazer depois
    não tira o pagamento duas vezes.

    Args:
        transaction_id: ID do lançamento.

    Returns:
        ``True`` se apagou agora; ``False`` se não existe, já estava apagado ou não é de dívida com pessoa.
    """
    with get_conn() as conn:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            # Trava o recibo primeiro, na mesma ordem do Desfazer, para os dois nunca esperarem um pelo outro.
            cur.execute(
                "SELECT token, payload FROM nami_undo WHERE action = 'personal_loan_pay' "
                "AND payload->>'transaction_id' = %s FOR UPDATE",
                (transaction_id,),
            )
            recibo = cur.fetchone()
            cur.execute(
                "SELECT personal_loan_id, valor FROM transactions "
                "WHERE id = %s AND deleted = FALSE AND personal_loan_id IS NOT NULL FOR UPDATE",
                (transaction_id,),
            )
            tx = cur.fetchone()
            if not tx:
                return False
            # Todo pagamento grava recibo; sem ele, vale o valor do lançamento e uma parcela.
            undo_personal_loan_payment_on_cursor(cur, recibo["payload"] if recibo else {
                "personal_loan_id": tx["personal_loan_id"],
                "transaction_id": transaction_id,
                "valor_pago": float(tx["valor"]),
                "installment_delta": 1,
            })
            if recibo:
                cur.execute("UPDATE nami_undo SET undone_at = clock_timestamp() WHERE token = %s", (recibo["token"],))
    return True


@com_banco
def delete_personal_loan(id: str) -> dict:
    """Remove um empréstimo pessoa-a-pessoa (soft delete — marca deleted=TRUE).

    Args:
        id: ID do empréstimo.

    Returns:
        ``{"status": "ok", "message": ...}`` ou ``{"status": "error", "message": ...}``.
    """
    affected = run_dml(
        "UPDATE personal_loans SET deleted = TRUE WHERE id = %(id)s AND deleted = FALSE",
        {"id": id},
    )
    if affected == 0:
        return erro("not_found", f"Empréstimo não encontrado: {id}")
    return {"status": "ok", "message": "Empréstimo removido"}
