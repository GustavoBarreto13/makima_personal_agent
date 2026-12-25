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
from agents.nami.sigilo import privado
from agents.nami.tools import _TZ, _norm, _today_date, _touch_calendar, pay_subscription, undo_subscription_payment, valores_esperados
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
DESCANSO_SEMANA = 3                     # mudou o dia ou a hora logo depois de receber? O próximo só depois destes dias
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


# ─── Registro dos avisos ─────────────────────────────────────────────────────
#
# A verdade sobre o que já saiu fica no banco, por item. Cada aviso é reservado IMEDIATAMENTE antes de sair:
#   * caiu antes da reserva: nada saiu, e a próxima rodada manda;
#   * caiu depois da reserva: pode ter saído, então não repete (para aviso, melhor perder do que insistir);
#   * o canal respondeu que não entregou: vira 'failed', e a próxima rodada tenta de novo.

def reservar(keys: list[str], form: str, hoje: date) -> list[str]:
    """Reservar avisos para este processo; cada um só pode ser reservado uma vez, mesmo com dois agendadores juntos

    Args:
        keys: Chaves dos avisos.
        form: ``"push"``, ``"resumo"`` ou ``"semana"``.
        hoje: Dia em São Paulo.

    Returns:
        As chaves que ficaram com este processo.
    """
    minhas = []
    with cursor_dict() as cur:
        for key in sorted(keys):        # sempre na mesma ordem: dois processos nunca travam um ao outro
            cur.execute(
                """INSERT INTO nami_notice_log AS l (key, form, day) VALUES (%(k)s, %(f)s, %(d)s)
                   ON CONFLICT (key) DO UPDATE SET status = 'sending', form = %(f)s, day = %(d)s, attempts = l.attempts + 1,
                                                   claimed_at = clock_timestamp()
                    WHERE l.status = 'failed' AND l.attempts < %(max)s
                   RETURNING key""", {"k": key, "f": form, "d": hoje, "max": TENTATIVAS})
            if cur.fetchone():
                minhas.append(key)
    return minhas


def concluir(keys: list[str], status: str) -> None:
    """Anotar o fim de avisos reservados: 'sent' (saiu) ou 'failed' (o canal não entregou; pode tentar de novo)"""
    run_dml("UPDATE nami_notice_log SET status = %(s)s WHERE key = ANY(%(k)s)", {"s": status, "k": keys})


def ja_avisados(keys: list[str]) -> set[str]:
    """Dizer quais avisos já saíram, foram respondidos, estão em dúvida ou esgotaram as tentativas; os que falharam ficam de fora"""
    linhas = run_select("SELECT key FROM nami_notice_log WHERE key = ANY(%(k)s) AND (status <> 'failed' OR attempts >= %(max)s)",
                        {"k": keys, "max": TENTATIVAS})
    return {r["key"] for r in linhas}


def vagas_de_pergunta(hoje: date) -> int:
    """Contar quantas perguntas com botão ainda cabem hoje, olhando o que já saiu em qualquer rodada do dia"""
    n = run_select("SELECT COUNT(*) AS n FROM nami_notice_log WHERE form = 'push' AND day = %(d)s AND status <> 'failed'", {"d": hoje})
    return max(PERGUNTAS_POR_DIA - n[0]["n"], 0)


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


def numero_do_inicio(plano: dict) -> tuple[str, str]:
    """Ler do plano o número grande do Início, com centavos, e o rótulo dele (a mesma regra de `freeView`, na tela)

    Example:
        >>> numero_do_inicio({"livre": 900.0, "livre_semana": 210.5, "renda_total": 3000})
        ('R$ 210,50', 'livre esta semana')
        >>> numero_do_inicio({"livre": -80.0, "livre_semana": -80.0, "renda_total": 3000})
        ('R$ 80,00', 'passou do que entra')
    """
    if plano["livre"] < 0:
        return _reais(-plano["livre"]), "passou do que entra" if plano["renda_total"] else "já saiu ou vai sair"
    if plano.get("livre_semana") is None:
        return _reais(plano["livre"]), "livre no mês"
    return _reais(plano["livre_semana"]), "livre esta semana"


def pra_conferir(plano: dict) -> int:
    """Contar o que espera em "Pra conferir": as compras do plano e os boletos do e-mail, como a tela mostra"""
    from agents.nami.tools_boletos import list_boletos

    boletos = list_boletos(limit=1)
    return plano["inbox_count"] + (boletos["total"] if boletos["status"] == "ok" else 0)


def texto_da_semana(plano: dict, hoje: date, automaticas: set[str]) -> str | None:
    """Montar a frase do aviso semanal; None quando não há nada a conferir nem vencendo

    Args:
        plano: Resposta de `get_month_plan`.
        hoje: Hoje em São Paulo.
        automaticas: Recorrências que a Nami lança sozinha: não pedem nada do dono.
    """
    limite = (hoje + timedelta(days=VENCENDO_DIAS - 1)).isoformat()
    conferir = plano["inbox_count"]
    pagar = sum(1 for a in plano["a_pagar"] if a["due"] <= limite and a["id"] not in automaticas
                and not antes_do_recomeco(date.fromisoformat(a["due"]), plano.get("tracking_since")))
    if not conferir and not pagar:
        return None
    partes = [f"{conferir} pra conferir"] if conferir else []
    if pagar:
        partes.append(f"{pagar} pra pagar")
    # Sem renda cadastrada, o "livre" ainda não diz nada: fica de fora.
    if plano["renda_total"] > 0:
        valor, _ = numero_do_inicio(plano)
        partes.append(f"{valor} {'passou do que entra' if plano['livre'] < 0 else 'livre na semana'}")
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
    # A chave tem a hora: mudar de 19h para 20h no mesmo dia vale, se às 19h não havia nada a dizer.
    chave = f"semana:{marcado:%Y-%m-%dT%H:%M}"
    recente = run_select("SELECT 1 FROM nami_notice_log WHERE form = 'semana' AND status IN ('sending', 'sent') AND day > %(d)s LIMIT 1",
                         {"d": agora.date() - timedelta(days=DESCANSO_SEMANA)})
    if recente or ja_avisados([chave]):
        return "ja_foi"
    # Tudo o que pode dar errado sem ter mandado nada (ler o plano, montar o texto) vem antes da reserva.
    plano = get_month_plan()
    if plano["status"] != "ok":
        raise RuntimeError("o plano do mês não respondeu")
    automaticas = {r["id"] for r in run_select("SELECT id FROM subscriptions WHERE COALESCE(auto_lancar, TRUE)")}
    texto = texto_da_semana({**plano, "inbox_count": pra_conferir(plano)}, _today_date(), automaticas)
    if texto is None:
        run_dml("INSERT INTO nami_notice_log (key, form, day, status) VALUES (%(k)s, 'semana', %(d)s, 'none') ON CONFLICT DO NOTHING",
                {"k": chave, "d": agora.date()})
        return "nada"
    if not reservar([chave], "semana", agora.date()):
        return "ja_foi"
    if not send_notification(texto, title="Nami · Sua semana", link=LINK, agent="nami", kind=KIND_SEMANA, summary=texto,
                             push_data={"kind": "task_actions", "task_id": _numero(KIND_SEMANA)}, push_data_only=True,
                             dedup_key=f"nami_{chave}"):
        concluir([chave], "failed")
        raise RuntimeError("nenhum canal recebeu o aviso da semana")
    concluir([chave], "sent")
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


def antes_do_recomeco(due: date, desde: date | str | None) -> bool:
    """Dizer se um vencimento é anterior ao "Recomeçar de hoje": conta fixa ou empréstimo, ele não é mais cobrado (FR-022)

    Example:
        >>> [antes_do_recomeco(date(2026, 12, 30), d) for d in (None, "2026-12-30", date(2027, 1, 1))]
        [False, False, True]
    """
    return desde is not None and due.isoformat() < str(desde)


def valores_do_mes(dia: date) -> dict[str, float]:
    """Ler quanto cada recorrência deve custar no mês de `dia`: o ponto ÚNICO usado na pergunta e no lançamento automático

    Quem não está no resultado vale o valor cadastrado na recorrência.
    """
    return valores_esperados(dia)


def vez_do_aviso(due: date, hoje: date) -> int | None:
    """Dizer qual dos 2 avisos de um vencimento cabe hoje: 1 no dia, 2 dois dias depois, ou None

    Cada um tem um dia de folga, para um agendador parado não engolir o aviso. Depois disso, silêncio.

    Example:
        >>> [vez_do_aviso(date(2026, 12, 10), date(2026, 12, d)) for d in (9, 10, 11, 12, 13, 14)]
        [None, 1, 1, 2, 2, None]
    """
    return {0: 1, 1: 1, 2: 2, 3: 2}.get((hoje - due).days)


def chave_do_aviso(tipo: str, id: str, due: date, vez: int | str) -> str:
    """Montar a chave de um aviso de vencimento no registro; `vez` é 1, 2 ou ``"resposta"``"""
    return f"vence:{tipo}:{id}:{due.isoformat()}:{vez}"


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

    # Só a data, sem contar há quantos dias passou: o aviso informa, não cobra.
    quando = "vence hoje" if due == hoje else f"vencimento {due:%d/%m}"
    # A pergunta vai no corpo, e não no título: é o corpo que o Telegram e a Central também mostram.
    texto = f"{pergunta(nome)} {_reais(valor)} · {quando}"
    linhas = run_select("SELECT categoria FROM subscriptions WHERE id = %(i)s", {"i": id}) if tipo == "conta" else [{"categoria": "Emprestimo"}]
    if privado(nome, linhas[0]["categoria"] if linhas else None):
        # Conta de saúde sai sem nome: o aviso passa por serviços de fora da Makima.
        texto = f"Uma conta de {_reais(valor)} {'vence hoje' if due == hoje else f'tem vencimento {due:%d/%m}'}. Pagou?"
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


def _ler_alvo(alvo: str) -> tuple[str, str, date, float] | None:
    """Abrir o id do token (``tipo|id|vencimento|centavos``); None se ele não tem esse formato"""
    try:
        tipo, id, vence, centavos = alvo.split("|")
        return tipo, id, date.fromisoformat(vence), int(centavos) / 100
    except ValueError:
        return None


@com_banco
def not_yet_due(alvo: str) -> dict:
    """Anotar o "Ainda não": encerra os avisos daquele vencimento e não mexe em dinheiro; repetir não muda nada

    A conta continua em "A pagar", e o mês seguinte pergunta normalmente.
    """
    lido = _ler_alvo(alvo)
    if lido is None:
        return erro("invalid", "Esse aviso não vale mais. Abra o app.")
    tipo, id, due, _ = lido
    run_dml("INSERT INTO nami_notice_log (key, form, day, status) VALUES (%(k)s, 'resposta', %(d)s, 'none') ON CONFLICT DO NOTHING",
            {"k": chave_do_aviso(tipo, id, due, "resposta"), "d": _today_date()})
    return {"status": "ok", "message": "Tudo bem. Ela continua em A pagar."}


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
    lido = _ler_alvo(alvo)
    if lido is None:
        return erro("invalid", "Esse aviso não vale mais. Abra o app.")
    tipo, id, due, mostrado = lido
    item = itens_a_pagar().get((tipo, id, due.isoformat()))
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
        if loan["desconto_folha"]:
            return erro("conflict", "Essa parcela agora sai direto do salário. Não precisa lançar.")
        proxima = _escolher_loan_due(cur, loan, _today_date())
        if loan["status"] != "ativo" or proxima > due:
            return _feito(tipo, id, None, None, None, True)
        if proxima != due:
            return erro("conflict", "Tem uma parcela anterior em aberto. Confira no app.")
        r = register_loan_payment_on_cursor(cur, id, valor=valor, source=SOURCE)
        if r["status"] != "ok":
            # A mensagem de dentro fala com quem programa (cita nomes de funções): não vai para o aviso.
            logger.warning("Paguei do aviso: a parcela não foi lançada (%s)", r.get("code"))
            return erro("conflict", "Não consegui lançar. Confira no app.")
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
