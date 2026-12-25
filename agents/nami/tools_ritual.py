"""Ritual da semana e aviso de vencimento da Nami (spec 092, US 7: FR-039 e FR-040).

Duas coisas moram aqui:
  * o aviso semanal ("3 pra conferir · R$ 210,00 livre na semana"), no dia e hora que o dono escolheu;
  * a pergunta do vencimento ("Pagou a luz?"), com o botão "Paguei" que lança uma vez só.

Este módulo nunca calcula dinheiro por conta própria: todo valor vem de `get_month_plan`.

Usage:
    from agents.nami.tools_ritual import get_weekly_review, set_weekly_review, run_weekly_review, pay_due, undo_due
"""

from __future__ import annotations

import logging
import uuid
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from agents.db import run_dml, run_select
from agents.nami.inbox_push import LINK, _reais
from agents.nami.schema import com_banco, ensure_schema, erro
from agents.nami.tools import _TZ, _norm, _today_date, _touch_calendar, pay_subscription, undo_subscription_payment
from agents.nami.tools_inbox import cursor_dict
from agents.nami.tools_loans import _escolher_loan_due, register_loan_payment_on_cursor, undo_loan_payment
from agents.nami.tools_plan import get_month_plan
from agents.nami.tools_setup import _guardar_desfazer, _mudar_settings, _travar_settings

logger = logging.getLogger(__name__)

KIND_SEMANA = "nami_weekly_review"
KIND_CONTA = "nami_recurring"           # o mesmo tipo que as contas já usavam: a escolha de canais do dono continua valendo
ATRASO_MAXIMO = timedelta(hours=24)     # agendador parado por mais que isso: a semana seguinte resolve
ATRASO_DISCRETO = timedelta(hours=1)    # até aqui sai na hora; depois, só em horário de gente acordada
HORAS_BOAS = range(8, 22)
VENCENDO_DIAS = 7
TENTATIVAS = 6                          # o job roda a cada 5 min: insiste por meia hora
RESERVA_MIN = 10                        # reserva mais velha que isto é de um processo que morreu no meio
PERGUNTAS_POR_DIA = 3                   # mais que isso vira uma linha no resumo do dia
SOURCE = "aviso"                        # origem gravada no lançamento feito pelo botão
# Nomes comuns com o artigo certo; os outros saem como a pessoa escreveu.
_ARTIGO = {"luz": "a", "agua": "a", "internet": "a", "academia": "a", "aluguel": "o", "condominio": "o", "gas": "o",
           "celular": "o", "streaming": "o"}


def _agora() -> datetime:
    """Agora em São Paulo (função à parte para os testes poderem mudar o relógio)"""
    return datetime.now(_TZ)


# ─── Preferência do aviso semanal ────────────────────────────────────────────

def _review(linha: dict) -> dict:
    """Montar a preferência no formato da tela"""
    return {"on": linha["review_on"], "dow": linha["review_dow"], "time": linha["review_time"].strftime("%H:%M")}


@com_banco
def get_weekly_review() -> dict:
    """Ler o dia e a hora do aviso semanal

    Returns:
        ``{"status": "ok", on, dow, time}``; `dow` vai de 0 (segunda) a 6 (domingo) e `time` é ``HH:MM`` de São Paulo.
    """
    with cursor_dict() as cur:
        cur.execute("SELECT review_on, review_dow, review_time FROM nami_settings WHERE id = 1")
        return {"status": "ok", **_review(cur.fetchone())}


@com_banco
def set_weekly_review(on: bool | None = None, dow: int | None = None, time: str | None = None) -> dict:
    """Mudar o dia, a hora ou desligar o aviso semanal; só o que for informado muda

    Args:
        on: Ligado ou desligado.
        dow: Dia da semana, de 0 (segunda) a 6 (domingo).
        time: Hora ``HH:MM`` em São Paulo.

    Returns:
        A preferência nova e `undo_token` para `undo_setup` (None se nada mudou).
    """
    novos: dict[str, Any] = {"review_on": on, "review_dow": dow}
    if time is not None:
        try:
            novos["review_time"] = datetime.strptime(time, "%H:%M").time()
        except ValueError:
            return erro("invalid", "A hora precisa ser assim: 19:00.")
    if dow is not None and not 0 <= dow <= 6:
        return erro("invalid", "Escolha um dia da semana.")
    with cursor_dict() as cur:
        atual = _travar_settings(cur)
        novos = {c: v for c, v in novos.items() if v is not None and v != atual[c]}
        if not novos:
            return {"status": "ok", **_review(atual), "undo_token": None}
        token = _guardar_desfazer(cur, "review", {"mudancas": _mudar_settings(cur, atual, **novos)})
        cur.execute("UPDATE nami_settings SET review_changed_at = clock_timestamp() WHERE id = 1")
        return {"status": "ok", **_review({**atual, **novos}), "undo_token": token}


# ─── Reserva dos avisos ──────────────────────────────────────────────────────

def reservar(key: str) -> int:
    """Reservar um aviso para este processo; só um consegue, mesmo com dois agendadores ao mesmo tempo

    Um aviso que falhou, ou cuja reserva ficou presa num processo que morreu, pode ser reservado de novo.

    Returns:
        O número da tentativa (1, 2, ...) ou 0 quando o aviso já saiu ou está com outro processo.
    """
    with cursor_dict() as cur:
        cur.execute(
            """INSERT INTO nami_notice_log AS l (key) VALUES (%(k)s)
               ON CONFLICT (key) DO UPDATE SET status = 'sending', attempts = l.attempts + 1, claimed_at = clock_timestamp()
                WHERE l.attempts < %(max)s AND (l.status = 'failed' OR (l.status = 'sending'
                      AND l.claimed_at < clock_timestamp() - make_interval(mins => %(min)s)))
               RETURNING attempts""", {"k": key, "max": TENTATIVAS, "min": RESERVA_MIN})
        linha = cur.fetchone()
        return linha["attempts"] if linha else 0


def concluir(key: str, status: str) -> None:
    """Anotar o fim de um aviso reservado: 'sent' (saiu), 'none' (não havia o que dizer) ou 'failed' (tentar de novo)"""
    run_dml("UPDATE nami_notice_log SET status = %(s)s WHERE key = %(k)s", {"s": status, "k": key})


def _numero(chave: str) -> str:
    """Número fixo da notificação no Android: um aviso novo do mesmo assunto troca o anterior em vez de empilhar"""
    return str(1_000_000_000 + uuid.uuid5(uuid.NAMESPACE_URL, chave).int % 1_000_000_000)


# ─── Aviso semanal ───────────────────────────────────────────────────────────

def ultimo_horario(agora: datetime, dow: int, hora: time) -> datetime:
    """Achar o horário marcado mais recente que já passou

    Example:
        >>> ultimo_horario(datetime(2026, 12, 28, 9, 0, tzinfo=_TZ), 6, time(19, 0)).isoformat()
        '2026-12-27T19:00:00-03:00'
    """
    dia = agora.date() - timedelta(days=(agora.weekday() - dow) % 7)
    marcado = datetime.combine(dia, hora, tzinfo=_TZ)
    return marcado if marcado <= agora else marcado - timedelta(days=7)


def pode_sair(agora: datetime, marcado: datetime) -> bool:
    """Dizer se o aviso daquele horário ainda pode sair agora (agendador que ficou parado)"""
    atraso = agora - marcado
    return atraso <= ATRASO_DISCRETO or (atraso <= ATRASO_MAXIMO and agora.hour in HORAS_BOAS)


def texto_da_semana(plano: dict, hoje: date, automaticas: set[str]) -> str | None:
    """Montar a frase do aviso semanal; None quando não há nada a conferir nem vencendo

    Args:
        plano: Resposta de `get_month_plan`.
        hoje: Hoje em São Paulo.
        automaticas: Recorrências que a Nami lança sozinha: não pedem nada do dono.
    """
    limite = (hoje + timedelta(days=VENCENDO_DIAS - 1)).isoformat()
    conferir = plano["inbox_count"]
    pagar = sum(1 for a in plano["a_pagar"] if a["due"] <= limite and a["id"] not in automaticas)
    if not conferir and not pagar:
        return None
    partes = [f"{conferir} pra conferir"] if conferir else []
    if pagar:
        partes.append(f"{pagar} pra pagar")
    # Os mesmos números e rótulos do Início. Sem renda cadastrada, o "livre" ainda não diz nada: fica de fora.
    if plano["livre"] < 0:
        if plano["renda_total"] > 0:
            partes.append(f"{_reais(-plano['livre'])} passou do que entra")
    elif plano["renda_total"] > 0:
        partes.append(f"{_reais(plano['livre_semana'])} livre na semana")
    return " · ".join(partes)


def run_weekly_review(agora: datetime | None = None) -> str:
    """Mandar o aviso da semana, se for a hora; roda a cada 5 minutos

    Returns:
        O que aconteceu: ``"desligado"``, ``"fora_de_hora"``, ``"ja_foi"``, ``"nada"`` ou ``"enviado"``.

    Raises:
        RuntimeError: Quando o plano do mês não respondeu ou nenhum canal recebeu; a próxima rodada tenta de novo.
    """
    from scheduler.notify_channels import send_notification

    agora = agora or _agora()
    if not ensure_schema():
        raise RuntimeError("banco da Nami indisponível")
    p = run_select("SELECT review_on, review_dow, review_time, review_changed_at FROM nami_settings WHERE id = 1")[0]
    if not p["review_on"]:
        return "desligado"
    marcado = ultimo_horario(agora, p["review_dow"], p["review_time"])
    if marcado < p["review_changed_at"] or not pode_sair(agora, marcado):
        return "fora_de_hora"
    chave = f"semana:{marcado.date().isoformat()}"
    if not reservar(chave):
        return "ja_foi"
    try:
        plano = get_month_plan()
        if plano["status"] != "ok":
            raise RuntimeError("o plano do mês não respondeu")
        automaticas = {r["id"] for r in run_select("SELECT id FROM subscriptions WHERE COALESCE(auto_lancar, TRUE)")}
        texto = texto_da_semana(plano, _today_date(), automaticas)
        if texto is None:
            concluir(chave, "none")
            return "nada"
        # `push_data_only` faz o app desenhar com número fixo: se um processo morrer no meio e outro repetir, o segundo
        # aviso troca o primeiro na tela em vez de aparecer duas vezes.
        if not send_notification(texto, title="Nami · Sua semana", link=LINK, agent="nami", kind=KIND_SEMANA, summary=texto,
                                 push_data={"kind": "task_actions", "task_id": _numero(KIND_SEMANA)}, push_data_only=True,
                                 dedup_key=f"nami_{chave}"):
            raise RuntimeError("nenhum canal recebeu o aviso da semana")
    except Exception:
        concluir(chave, "failed")
        raise
    concluir(chave, "sent")
    return "enviado"


# ─── "Pagou a luz?" ──────────────────────────────────────────────────────────

def pergunta(nome: str) -> str:
    """Escrever a pergunta do vencimento

    Example:
        >>> pergunta("Luz"), pergunta("Escola do Davi")
        ('Pagou a luz?', 'Pagou Escola do Davi?')
    """
    artigo = _ARTIGO.get(_norm(nome).strip())
    return f"Pagou {artigo} {nome.strip().lower()}?" if artigo else f"Pagou {nome.strip()}?"


def itens_a_pagar() -> dict[tuple[str, str, str], dict]:
    """Ler "A pagar" do plano do mês por (tipo, id, vencimento); vazio se o plano não respondeu"""
    plano = get_month_plan()
    itens = plano.get("a_pagar", []) if plano.get("status") == "ok" else []
    return {("emprestimo" if a["kind"] == "emprestimo" else "conta", a["id"], a["due"]): a
            for a in itens if a["kind"] in ("conta", "assinatura", "emprestimo")}


def perguntar_vencimento(tipo: str, id: str, nome: str, due: date, valor: float, hoje: date) -> bool:
    """Mandar a pergunta de uma conta, com "Paguei" e "Ainda não"

    Args:
        tipo: ``"conta"`` ou ``"emprestimo"``.
        id: Recorrência ou empréstimo.
        nome: Nome mostrado.
        due: Vencimento perguntado.
        valor: Valor esperado, o mesmo de "A pagar".
        hoje: Hoje em São Paulo.

    Returns:
        True se algum canal recebeu.
    """
    import html

    from scheduler.notify_channels import send_notification
    from webapp.backend.push_actions import sign_action_token

    quando = "vence hoje" if due == hoje else f"venceu em {due:%d/%m}"
    # A pergunta vai no corpo, e não no título: é o corpo que o Telegram e a Central também mostram.
    texto = f"{pergunta(nome)} {_reais(valor)} · {quando}"
    # O valor mostrado vai no token: na virada do mês a conta sai de "A pagar", e o botão ainda sabe o que foi combinado.
    alvo = f"{tipo}|{id}|{due.isoformat()}|{int(round(Decimal(str(valor)) * 100))}"
    return send_notification(
        html.escape(texto, quote=False), title="Nami · Conta do dia", link=LINK, agent="nami", kind=KIND_CONTA, summary=texto,
        push_data={"kind": "task_actions", "task_id": _numero(f"{tipo}:{id}"),
                   "token": sign_action_token(alvo, "nami_due"), "actions": "nami_paid,nami_not_yet"},
        push_data_only=True, dedup_key=f"nami_vence:{tipo}:{id}:{hoje.isoformat()}")


def _feito(tipo: str, id: str, recibo: str | None, tx: str | None, valor: float | None, ja: bool) -> dict:
    """Montar a resposta de "Paguei" """
    texto = "Já estava pago" if ja else f"Lançado: {_reais(valor)}"
    return {"status": "ok", "already": ja, "message": texto, "transaction_id": tx,
            "undo_id": f"{tipo}|{id}|{recibo}" if recibo else None}


@com_banco
def pay_due(alvo: str) -> dict:
    """Lançar o pagamento que o aviso perguntou, uma vez só

    Vale o valor que "A pagar" mostra agora; se a conta não está mais lá (virou o mês), vale o que o aviso mostrou.

    Args:
        alvo: ``tipo|id|vencimento|centavos``, tirado do token assinado.

    Returns:
        ``{"status": "ok", already, message, transaction_id, undo_id}``. `undo_id` só vem quando o pagamento nasceu do
        aviso: o que foi pago pelo app se desfaz pelo app.
    """
    try:
        tipo, id, vence, centavos = alvo.split("|")
        due, mostrado = date.fromisoformat(vence), int(centavos) / 100
    except ValueError:
        return erro("invalid", "Esse aviso não vale mais. Abra o app.")
    item = itens_a_pagar().get((tipo, id, vence))
    valor = item["valor"] if item else mostrado
    if tipo == "conta":
        r = pay_subscription(id, valor, vencimento=due, source=SOURCE)
        if r["status"] != "ok":
            return erro("conflict", "Essa conta mudou. Confira no app.")
        ja, tx = bool(r.get("already")), r["transaction_id"]
        return _feito(tipo, id, None if ja and r["source"] != SOURCE else tx, tx, valor, ja)

    with cursor_dict() as cur:
        # Trava o empréstimo antes de perguntar se já foi pago, como na conta fixa.
        cur.execute("SELECT * FROM loans WHERE id = %s AND COALESCE(deleted, FALSE) = FALSE FOR UPDATE", (id,))
        loan = cur.fetchone()
        if loan is None:
            return erro("not_found", "Não achei esse empréstimo. Confira no app.")
        cur.execute("SELECT t.id, t.source, u.token FROM transactions t LEFT JOIN nami_undo u ON u.action = 'loan_pay' "
                    "AND u.undone_at IS NULL AND u.payload->>'transaction_id' = t.id "
                    "WHERE t.loan_id = %s AND t.loan_due = %s AND t.deleted = FALSE LIMIT 1", (id, due))
        if pago := cur.fetchone():
            return _feito(tipo, id, pago["token"] if pago["source"] == SOURCE else None, pago["id"], None, True)
        proxima = _escolher_loan_due(cur, loan, _today_date())
        if loan["status"] != "ativo" or proxima > due:
            return _feito(tipo, id, None, None, None, True)
        if proxima != due:
            return erro("conflict", "Tem uma parcela anterior em aberto. Confira no app.")
        r = register_loan_payment_on_cursor(cur, id, valor=valor, source=SOURCE)
        if r["status"] != "ok":
            return r
    _touch_calendar()
    return _feito(tipo, id, r["undo_token"], r["transaction_id"], valor, False)


def undo_due(recibo: str) -> dict:
    """Desfazer exatamente o pagamento de um recibo de `pay_due`; repetir não muda nada"""
    try:
        tipo, id, token = recibo.split("|")
    except ValueError:
        return erro("invalid", "Não achei o que desfazer.")
    return undo_subscription_payment(id, token) if tipo == "conta" else undo_loan_payment(undo_token=token)


@com_banco
def get_payment(transaction_id: str) -> dict:
    """Ler um lançamento pelo id, no formato da lista, para abrir a correção a partir do aviso"""
    from agents.nami.tools import query_expenses

    linha = run_select("SELECT data::text AS data FROM transactions WHERE id = %(id)s AND deleted = FALSE", {"id": transaction_id})
    if not linha:
        return erro("not_found", "Esse lançamento não existe mais.")
    lista = query_expenses(start_date=linha[0]["data"], end_date=linha[0]["data"], limit=200)
    achado = next((t for t in lista.get("transactions", []) if t["id"] == transaction_id), None)
    return {"status": "ok", "transaction": achado} if achado else erro("not_found", "Esse lançamento não existe mais.")
