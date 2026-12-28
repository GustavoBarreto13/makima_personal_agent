"""Notificação genérica multi-canal via os webhooks --deliver-only do Hermes.

Diferente de `notify.py` (alerta de falha de job, fixo em Telegram direto pela API —
FR-011, precisa continuar de pé mesmo se o Hermes cair), este módulo é o caminho para
avisos VOLTADOS AO USUÁRIO (lembretes, digests, relatórios) que devem poder chegar em
qualquer canal que o Hermes já tenha configurado — FR-012, spec 064 User Story 5.

Cada canal tem uma rota dedicada no Hermes (`hermes webhook subscribe notify-<canal>
--prompt "{message}" --deliver <canal> --deliver-only`, ver hermes/CLAUDE.md), alcançável
só dentro da dokploy-network — mesmo isolamento do makima-mcp. `--deliver-only` pula o
LLM: a rota só repassa `message` ao canal, custo zero e determinístico.

Autenticação: HMAC genérico V2 do Hermes (`X-Webhook-Signature-V2` = HMAC-SHA256 de
"<timestamp>.<body>", com `X-Webhook-Timestamp` — janela de replay de 300s; confirmado
lendo gateway/platforms/webhook.py dentro do container em produção). O segredo é o mesmo
`WEBHOOK_SECRET` global configurado no Hermes (Environment do Dokploy da app hermes).

Variáveis de ambiente usadas:
    HERMES_WEBHOOK_BASE_URL — ex. "http://makima-hermes:8644" (rede interna dokploy-network).
    WEBHOOK_SECRET           — mesmo segredo cadastrado no Hermes (Environment do Dokploy).
    NOTIFY_DEFAULT_CHANNELS  — canais dos avisos CURTOS (lembretes, alertas) quando `channels` não
                               é passado, separados por vírgula. Padrão "push" (app Android).
    NOTIFY_LONG_CHANNELS     — canais dos textos LONGOS (digests, relatórios, revisões), usados quando
                               o job chama com `long=True`. Padrão "discord": o push corta o texto e
                               o app não é lugar de ler um resumo de várias telas.
                               Mudar qualquer uma é só trocar a env var, sem deploy de código novo.
    FIREBASE_CREDENTIALS_JSON — JSON da conta de serviço do Firebase (conteúdo do arquivo, não o
                               caminho). Necessário só para o canal "push" (app Android). Sem ela,
                               o canal "push" é pulado com um aviso — nada quebra.

O canal "push" (app Android) NÃO passa pelo Hermes: fala direto com o Firebase Cloud Messaging
(FCM) e entrega nos aparelhos cadastrados em `push_devices`.
"""

import hashlib
import hmac
import json
import logging
import os
import re
import time
from html import escape, unescape

import requests

log = logging.getLogger("scheduler.notify_channels")

_TIMEOUT = 15
_KNOWN_CHANNELS = ("whatsapp", "telegram", "discord", "push")

# Canais que passam pelo Hermes ganham uma segunda tentativa: um restart do container ou
# uma oscilação de rede derrubava o aviso do dia inteiro na primeira falha.
_ATTEMPTS = 2
_RETRY_PAUSE_S = 3

# Quando um canal do Hermes falha (ex.: WhatsApp deslogado), avisamos no Telegram direto
# (notify.send_telegram_alert, que não depende do Hermes). No máximo um alerta a cada
# 30 min por canal: o scheduler é um processo que fica de pé, então guardar em memória
# basta, e um canal caído não vira um alerta por aviso.
_ALERT_COOLDOWN_S = 30 * 60
_last_channel_alert: dict[str, float] = {}

# O FCM aceita no máximo ~4 KB por mensagem; cortamos o texto para sobrar folga.
_PUSH_MAX_CHARS = 1000

# Canais Android cujo conteúdo é escondido na tela de bloqueio (dados sensíveis).
_PRIVATE_CHANNELS = frozenset({"nami", "violet", "lucy"})


def _webhook_url(channel: str) -> str | None:
    """Montar a URL do webhook do Hermes para o canal (None se a base não estiver configurada)"""
    base = os.environ.get("HERMES_WEBHOOK_BASE_URL")
    if not base:
        return None
    return f"{base.rstrip('/')}/webhooks/notify-{channel}"


def _sign(body: bytes) -> tuple[str, str] | None:
    """Assina o corpo no esquema Generic V2 do Hermes. Retorna (timestamp, assinatura-hex)."""
    secret = os.environ.get("WEBHOOK_SECRET")
    if not secret:
        return None
    timestamp = str(int(time.time()))
    signed_content = timestamp.encode() + b"." + body
    signature = hmac.new(secret.encode(), signed_content, hashlib.sha256).hexdigest()
    return timestamp, signature


def _to_whatsapp_text(html: str) -> str:
    """Converte marcação HTML simples (padrão Telegram do resto do projeto) para o
    markdown que o WhatsApp entende (`*negrito*`, `_itálico_`, `` `código` ``), e remove
    qualquer outra tag. Suficiente para as mensagens já existentes dos jobs — não é um
    parser HTML genérico.
    """
    text = html
    for tag, wrapper in (("b", "*"), ("strong", "*"), ("i", "_"), ("em", "_"), ("code", "`")):
        text = text.replace(f"<{tag}>", wrapper).replace(f"</{tag}>", wrapper)
    text = text.replace("<pre>", "```").replace("</pre>", "```")
    # Por último, "C&amp;A" volta a ser "C&A": estes canais mostram texto puro, não HTML.
    return unescape(re.sub(r"<[^>]+>", "", text))


# Limite do Discord por mensagem é 2000; deixamos folga para o que a rota do Hermes acrescentar.
_DISCORD_MAX_CHARS = 1900


def _to_discord_text(html: str) -> str:
    """Converte a marcação HTML simples dos jobs para o markdown do Discord
    (`**negrito**`, `*itálico*`, `` `código` ``) e remove qualquer outra tag.

    Diferente do WhatsApp (`*negrito*`), no Discord um asterisco só vira ITÁLICO.
    """
    text = html
    for tag, wrapper in (("b", "**"), ("strong", "**"), ("i", "*"), ("em", "*"), ("code", "`")):
        text = text.replace(f"<{tag}>", wrapper).replace(f"</{tag}>", wrapper)
    text = text.replace("<pre>", "```").replace("</pre>", "```")
    return unescape(re.sub(r"<[^>]+>", "", text))


def _split_for_discord(text: str, limit: int = _DISCORD_MAX_CHARS) -> list[str]:
    """Quebra o texto em blocos de até `limit` caracteres, sempre entre linhas.

    Um digest passa fácil de 2000 caracteres; sem isso o Discord recusaria a mensagem inteira.
    Uma linha maior que o limite é cortada no limite (caso raro).
    """
    blocos: list[str] = []
    atual = ""
    for linha in text.split("\n"):
        while len(linha) > limit:  # linha gigante: corta no limite
            if atual:
                blocos.append(atual)
                atual = ""
            blocos.append(linha[:limit])
            linha = linha[limit:]
        candidato = f"{atual}\n{linha}" if atual else linha
        if len(candidato) > limit:
            blocos.append(atual)
            atual = linha
        else:
            atual = candidato
    if atual.strip():
        blocos.append(atual)
    return blocos or [text]


def _to_plain_text(html: str) -> str:
    """Remove as tags HTML simples do texto (push mostra texto puro, sem formatação).

    Example:
        >>> _to_plain_text("<b>Oi</b> <i>mundo</i>")
        'Oi mundo'
        >>> _to_plain_text("C&amp;A")
        'C&A'
    """
    return unescape(re.sub(r"<[^>]+>", "", html)).strip()


def _firebase_app():
    """Abrir (uma vez por processo) a conexão com o Firebase.

    Raises:
        RuntimeError: Se `FIREBASE_CREDENTIALS_JSON` não estiver configurada.
    """
    raw = os.environ.get("FIREBASE_CREDENTIALS_JSON")
    if not raw:
        raise RuntimeError("FIREBASE_CREDENTIALS_JSON não configurada")

    # Import tardio: quem nunca usa push não precisa ter o firebase-admin carregado.
    import firebase_admin
    from firebase_admin import credentials

    # initialize_app só pode rodar uma vez por processo; reaproveitamos o app se já existir.
    try:
        return firebase_admin.get_app()
    except ValueError:
        return firebase_admin.initialize_app(credentials.Certificate(json.loads(raw)))


def push_silent(data: dict[str, str], collapse: str | None = "widgets", urgent: bool = False) -> int:
    """Mandar aos celulares uma mensagem só de dados, que não aparece para a pessoa.

    Prioridade normal: o Android entrega quando for bom para a bateria. `collapse_key` faz o celular que estava sem
    internet receber só a última, e não uma fila delas.

    Args:
        data: Dados para o app. Sem nomes, valores nem títulos: a mensagem passa pelo Google.
        collapse: Assunto que se substitui; vazio quando cada mensagem importa (retirar um aviso, por exemplo).
        urgent: Entregar logo, porque muda algo que está na tela.

    Returns:
        Quantos aparelhos receberam. 0 quando o push não está configurado ou não há aparelho.
    """
    if not os.environ.get("FIREBASE_CREDENTIALS_JSON"):
        return 0
    from webapp.backend.push_store import list_push_tokens

    tokens = [a["fcm_token"] for a in list_push_tokens()]
    if not tokens:
        return 0
    app = _firebase_app()
    from firebase_admin import messaging

    msg = messaging.MulticastMessage(
        tokens=tokens, data=data, android=messaging.AndroidConfig(priority="high" if urgent else "normal", collapse_key=collapse, ttl=1800))
    return messaging.send_each_for_multicast(msg, app=app).success_count


def _fcm_multicast(
    tokens: list[str], title: str, body: str, data: dict[str, str], channel_id: str,
    data_only: bool = False,
) -> tuple[int, list[str]]:
    """Envia a mesma notificação para vários aparelhos via Firebase Cloud Messaging.

    Args:
        tokens: Tokens FCM dos aparelhos (até 500 por chamada).
        title: Título da notificação.
        body: Texto da notificação.
        data: Dados extras (ex.: `link` do deep link). Valores precisam ser texto.
        channel_id: Canal de notificação do Android (um por agente: "kaguya", "nami"...).
        data_only: Se `True`, não manda o bloco `notification`: título, texto e canal vão dentro de
            `data` e quem desenha a notificação é o código do app (`MakimaMessagingService`). É o que
            permite os botões (Concluir/Adiar); sem isso o Android desenha sozinho, sem botões.

    Returns:
        Tupla `(enviadas, tokens_mortos)`; "mortos" são tokens que o FCM disse não existirem mais.

    Raises:
        RuntimeError: Se `FIREBASE_CREDENTIALS_JSON` não estiver configurada.
    """
    app = _firebase_app()
    from firebase_admin import messaging

    if data_only:
        # O app monta a notificação: precisa receber tudo como dado.
        data = {**data, "title": title, "body": body, "channel_id": channel_id,
                "private": "1" if channel_id in _PRIVATE_CHANNELS else "0"}
    msg = messaging.MulticastMessage(
        tokens=tokens,
        notification=None if data_only else messaging.Notification(title=title, body=body),
        data=data,
        android=messaging.AndroidConfig(
            priority="high",  # chega mesmo com o celular em modo de economia (Doze)
            # "private": na tela de bloqueio aparece só "conteúdo oculto" — Nami (valores), Violet (diário)
            # e Lucy (e-mails) não devem ficar legíveis para quem pegar o celular. Vale mesmo que o canal
            # ainda não exista no aparelho (dupla proteção com o canal criado pelo app).
            notification=None if data_only else messaging.AndroidNotification(
                channel_id=channel_id,
                visibility="private" if channel_id in _PRIVATE_CHANNELS else "public",
            ),
        ),
    )
    batch = messaging.send_each_for_multicast(msg, app=app)

    mortos: list[str] = []
    for token, resp in zip(tokens, batch.responses):
        # UnregisteredError = app desinstalado / token expirado; nunca mais vai funcionar.
        # SenderIdMismatchError = token de outro projeto Firebase; idem.
        if isinstance(resp.exception, (messaging.UnregisteredError, messaging.SenderIdMismatchError)):
            mortos.append(token)
    return batch.success_count, mortos


def _send_push(
    message: str, title: str, link: str | None, agent: str | None,
    extra: dict[str, str] | None = None, data_only: bool = False, device_id: str | None = None,
    kind: str | None = None,
) -> bool:
    """Entrega o aviso nos aparelhos Android cadastrados e limpa os tokens que morreram.

    Args:
        message: Texto do aviso (HTML simples).
        title: Título da notificação.
        link: Deep link aberto ao tocar.
        agent: Agente de origem (vira o canal do Android).
        extra: Dados a mais para o app (ex.: id da tarefa e token dos botões).
        data_only: Mensagem só de dados, desenhada pelo app (necessário para botões).
        device_id: Só este aparelho recebe; vazio = todos.
        kind: Tipo do aviso, para respeitar o que cada aparelho desligou ou silenciou (spec 100).

    Returns:
        `True` se pelo menos um aparelho recebeu, ou se todos pediram para não receber: calar foi a escolha da pessoa, não uma
        falha, e nenhum outro canal pode compensar.
    """
    if not os.environ.get("FIREBASE_CREDENTIALS_JSON"):
        log.warning("FIREBASE_CREDENTIALS_JSON não configurada — notificação NÃO enviada (push).")
        return False

    # Import tardio: o módulo depende do banco; só carrega quando o push realmente roda.
    from webapp.backend.push_store import list_push_tokens, remove_tokens

    try:
        aparelhos = list_push_tokens(device_id) if device_id else list_push_tokens()
    except Exception as exc:  # banco fora do ar não pode derrubar os outros canais
        log.warning("Falha ao ler os aparelhos de push: %s", exc)
        return False
    if not aparelhos:
        log.info("Push: nenhum aparelho cadastrado.")
        return False
    if kind:
        from notifications.prefs import muted_devices

        # O lembrete tem hora marcada: passa pelo silêncio, a não ser que a pessoa tenha pedido silêncio total.
        mudos = muted_devices(kind, timed=kind == "reminder")
        aparelhos = [a for a in aparelhos if a.get("device_id") not in mudos]
        if not aparelhos:
            log.info("Push: todos os aparelhos silenciaram este tipo (%s).", kind)
            return True

    data = {"link": link} if link else {}
    data.update({k: str(v) for k, v in (extra or {}).items()})
    try:
        enviadas, mortos = _fcm_multicast(
            [a["fcm_token"] for a in aparelhos],
            title,
            _to_plain_text(message)[:_PUSH_MAX_CHARS],
            data,
            agent or "makima",
            data_only=data_only,
        )
    except Exception as exc:
        log.warning("Falha ao enviar notificação via push: %s", exc)
        return False

    if mortos:
        try:
            remove_tokens(mortos)
        except Exception as exc:
            log.warning("Falha ao limpar tokens de push mortos: %s", exc)
    log.info("Notificação enviada via push (%d aparelho(s)).", enviadas)
    return enviadas > 0


def push_to_device(device_id: str, title: str, message: str, extra: dict[str, str] | None = None) -> bool:
    """Avisar um aparelho Android só, sem passar pela Central (spec 093, "Continuar aqui?").

    Args:
        device_id: Login do aparelho (`mobile_devices.id`).
        title: Título da notificação.
        message: Texto. Passa pelo Google: não pode dizer qual é a tela enviada.
        extra: Dados para o app. Com eles, quem desenha o aviso é o app.

    Returns:
        `True` se o aparelho recebeu.
    """
    return _send_push(message, title, None, "makima", extra, bool(extra), device_id=device_id)


def _hold_for_computer(notif_id: int | None, kind: str | None, message: str, link: str | None, data: dict[str, str] | None, data_only: bool) -> bool:
    """Deixar o push do celular esperando, se a pessoa está no computador e ele vai mostrar este aviso (spec 103).

    Na dúvida não segura: sem registro na Central, durante um foco (quando o computador cala) ou com qualquer erro.

    Returns:
        `True` se o aviso ficou esperando. Sem resposta, `send_postponed` o manda ao celular.
    """
    # Lembrete tem hora marcada: vai ao celular sempre.
    if not notif_id or not kind or kind in ("reminder", "newsletter"):
        return False
    try:
        from notifications import desktop, prefs, store

        computers = prefs.in_use("windows")
        if not computers or prefs.in_use("android") or not computers - prefs.muted_devices(kind) or desktop._focusing():
            return False
        kept = {k: v for k, v in (data or {}).items() if k != "token"}
        return store.hold(notif_id, prefs.HOLD_MINUTES, {
            "message": _to_plain_text(message)[:_PUSH_MAX_CHARS], "link": link, "data": kept, "data_only": data_only, "signed": bool(data and data.get("token"))})
    except Exception as exc:  # noqa: BLE001 — avisar em todos é melhor do que perder o aviso
        log.warning("Aviso não segurado (%s)", type(exc).__name__)
        return False


def _send_held() -> int:
    """Mandar ao celular os avisos que ficaram sem resposta no computador"""
    from notifications import store
    from webapp.backend.push_actions import sign_action_token

    sent = 0
    for n in store.claim_held():
        push, action = n["push"], n["action"]
        data = dict(push["data"])
        if push["signed"]:
            data["token"] = sign_action_token(action["id"], action["kind"]) if action else sign_action_token(n["id"], "notice")
        # O texto guardado já é puro: volta a ser HTML para um "<" escrito pela pessoa não sumir.
        if _send_push(escape(push["message"], quote=False), n["title"], push["link"], n["agent"], data, push["data_only"], kind=n["kind"]):
            sent += 1
        elif n["waited"] < 60:
            store.hold(n["id"], 1, push)  # o envio falhou: tenta de novo no próximo minuto
    return sent


def _post_with_retry(url: str, body: bytes, channel: str) -> bool:
    """Fazer o POST assinado na rota do Hermes, com até `_ATTEMPTS` tentativas.

    A assinatura é refeita a cada tentativa (o timestamp entra no HMAC e o Hermes recusa
    assinatura com mais de 300s).

    Args:
        url: Rota `notify-<canal>` do Hermes.
        body: Corpo JSON já codificado (`{"message": ...}`).
        channel: Nome do canal, só para o log.

    Returns:
        `True` se alguma tentativa recebeu resposta 2xx.
    """
    for tentativa in range(1, _ATTEMPTS + 1):
        signed = _sign(body)
        if not signed:
            log.warning("WEBHOOK_SECRET não configurado — notificação NÃO enviada (%s).", channel)
            return False
        timestamp, signature = signed
        headers = {
            "Content-Type": "application/json",
            "X-Webhook-Timestamp": timestamp,
            "X-Webhook-Signature-V2": signature,
        }
        try:
            resp = requests.post(url, data=body, headers=headers, timeout=_TIMEOUT)
            resp.raise_for_status()
            return True
        except requests.RequestException as exc:
            log.warning("Falha ao enviar notificação via %s (tentativa %d/%d): %s",
                        channel, tentativa, _ATTEMPTS, exc)
            if tentativa < _ATTEMPTS:
                time.sleep(_RETRY_PAUSE_S)
    return False


def _alert_failed_channels(failed: list[str], kind: str | None) -> None:
    """Avisar no Telegram (direto, sem Hermes) que um canal não recebeu o aviso.

    Antes, se o push saísse e o WhatsApp falhasse, `send_notification` devolvia `True` e
    ninguém ficava sabendo — foi assim que o WhatsApp passou semanas deslogado.

    Args:
        failed: Canais que falharam neste envio.
        kind: Tipo do aviso (para dizer qual aviso se perdeu).
    """
    agora = time.monotonic()
    novos = [c for c in failed if agora - _last_channel_alert.get(c, -_ALERT_COOLDOWN_S) >= _ALERT_COOLDOWN_S]
    if not novos:
        return
    for canal in novos:
        _last_channel_alert[canal] = agora

    # Import tardio: notify.py é leve, mas mantemos o mesmo padrão dos outros imports.
    from scheduler.notify import send_telegram_alert

    send_telegram_alert(
        f"aviso {kind or 'sem tipo'}",
        f"Canal(is) sem entrega: {', '.join(novos)}. O aviso ficou na Central de Avisos (se tinha tipo). "
        "Confira o Hermes (WhatsApp pareado? container de pé?).",
    )


def _inbox_enabled() -> bool:
    """`NOTIFY_INBOX=false` desliga a gravação na Central de Avisos (válvula de escape)."""
    return os.environ.get("NOTIFY_INBOX", "true").strip().lower() not in ("0", "false", "no", "off")


def _kind_is_long(kind: str) -> bool:
    """Dizer se o tipo de aviso é de texto longo (digest, relatório)"""
    from notifications.kinds import get_kind

    return bool(get_kind(kind)["long"])


def _channels_from_prefs(kind: str, long: bool) -> list[str]:
    """Canais extras do tipo, segundo a tela de Canais (cai nas envs se o banco estiver fora)."""
    from notifications.prefs import channels_for

    return channels_for(kind, long=long)


def _already_sent(dedup_key: str) -> bool:
    """Dizer se o aviso com `dedup_key` já está na central (banco fora → `False`, envia)."""
    try:
        from notifications import store

        return store.dedup_exists(dedup_key)
    except Exception as exc:  # noqa: BLE001 — na dúvida, é melhor avisar de novo que calar
        log.warning("Não consegui checar o aviso %s na central: %s", dedup_key, exc)
        return False


def _action_of(push_data: dict[str, str] | None) -> dict | None:
    """Tirar do push o que os botões fazem, para o Makima Desktop desenhar os mesmos (spec 093).

    Guarda o item e as ações, nunca o token: ele autoriza agir e não deve ficar no banco.
    """
    if not push_data or not push_data.get("token"):
        return None
    from webapp.backend.push_actions import PushActionError, read_action_token

    try:
        kind, id = read_action_token(push_data["token"])
    except PushActionError:
        return None
    return {"kind": kind, "id": id, "actions": push_data.get("actions", "").split(",")}


def subject_of(action: dict | None) -> str | None:
    """Dizer de que item o aviso fala, a partir do que os botões fazem.

    O vencimento entra no assunto de uma conta, porque pagar a de novembro não resolve a de dezembro. O valor não entra.

    Example:
        >>> subject_of({"kind": "task", "id": 42, "actions": ["complete"]})
        'task:42'
        >>> subject_of({"kind": "nami_due", "id": "conta|s1|2026-12-10|12000", "actions": []})
        'nami_due:conta|s1|2026-12-10'
    """
    if not action:
        return None
    ident = str(action["id"])
    return f"{action['kind']}:{'|'.join(ident.split('|')[:3])}"


# O que os avisos sem botões próprios oferecem, por agente: (texto do botão de abrir, dá para lembrar depois).
_NOTICE_BUTTONS = {
    "nami": ("Abrir", True), "komi": ("Abrir", True), "kurisu": ("Abrir", True),
}
# O Android só aceita números inteiros até 2.147.483.647, e os das tarefas e os da Nami já usam os menores.
_NOTICE_BASE = 2_000_000_000


def notice_buttons(notif_id: int, agent: str | None, subject: str | None, *, again: bool = False) -> dict[str, str]:
    """Montar os botões de um aviso comum: abrir e, em alguns agentes, "Depois".

    Args:
        notif_id: Aviso gravado na Central.
        agent: Agente de origem.
        subject: Item de que ele fala; sem item, o assunto é o próprio aviso.
        again: É a repetição de um "Depois": não oferece adiar de novo.
    """
    from webapp.backend.push_actions import sign_action_token

    label, later = _NOTICE_BUTTONS.get(agent or "", ("Abrir", False))
    return {
        "kind": "task_actions",
        "task_id": str(_NOTICE_BASE + notif_id % 147_000_000),
        "token": sign_action_token(notif_id, "notice"),
        "actions": "open,snooze_notice" if later and not again else "open",
        "open_label": label,
        "subject": subject or f"notice:{notif_id}",
    }


def _record_in_center(
    message: str, title: str, link: str | None, agent: str | None, long: bool,
    kind: str | None, summary: str | None, dedup_key: str | None,
    source_ref: str | None = None, push_data: dict[str, str] | None = None, subject: str | None = None,
) -> int | None:
    """Grava o aviso na Central de Avisos. Melhor esforço: falha só vai para o log, os canais seguem."""
    if not kind or not _inbox_enabled():
        return None
    try:
        from notifications import store

        action = _action_of(push_data)
        return store.record(
            kind, title, message, agent=agent, summary=summary, link=link, dedup_key=dedup_key,
            source_ref=source_ref, action=action, subject=subject or subject_of(action),
        )
    except Exception as exc:  # noqa: BLE001 — a central nunca derruba o envio pelos canais
        # Só o tipo do erro: a mensagem do Postgres pode citar o aviso inteiro (valor e loja de uma compra, por exemplo).
        log.warning("Falha ao gravar o aviso na central (%s): %s", kind, type(exc).__name__)
        return None


def send_notification(
    message: str,
    channels: list[str] | None = None,
    *,
    title: str = "Makima",
    link: str | None = None,
    agent: str | None = None,
    long: bool = False,
    push_data: dict[str, str] | None = None,
    push_data_only: bool = False,
    kind: str | None = None,
    summary: str | None = None,
    dedup_key: str | None = None,
    skip_if_sent: bool = False,
    source_ref: str | None = None,
    subject: str | None = None,
) -> bool:
    """Manda `message` (HTML no padrão Telegram já usado pelos jobs) para os canais
    pedidos, via as rotas de notificação do Hermes.

    Melhor esforço POR CANAL: a falha de um canal não impede os outros nem levanta
    exceção — mesmo espírito de `notify.send_telegram_alert`. Mas, diferente dele,
    devolve um bool (pelo menos um canal recebeu com sucesso?) em vez de engolir tudo:
    se NENHUM canal saiu, quem chama deve poder tratar isso como falha do job (mesma
    observabilidade que o antigo `_send_telegram()` dava via exceção) — uma notificação
    de usuário que nunca chega em canal nenhum não deve sumir em silêncio.

    Args:
        message: Texto em HTML simples (`<b>`, `<i>`, `<code>`) — mesmo formato que os
            scripts de `scripts/send_*.py` já montam para o Telegram.
        channels: Canais a notificar (`"whatsapp"`, `"telegram"`, `"discord"`, `"push"`). Se
            omitido, usa `NOTIFY_LONG_CHANNELS` (padrão `"discord"`) quando `long=True` e
            `NOTIFY_DEFAULT_CHANNELS` (padrão `"push"`) nos demais casos.
        title: Título da notificação push (os outros canais ignoram).
        link: Deep link aberto ao tocar na notificação push (ex.: `"makima://kaguya/hoje"`).
        long: `True` para textos longos (digests, relatórios, revisões): vão para os canais de
            leitura (`NOTIFY_LONG_CHANNELS`) em vez dos de aviso rápido. Ignorado se `channels` vier.
        agent: Agente de origem; vira o canal de notificação do Android ("kaguya", "nami"...)
            para o usuário silenciar um agente sem silenciar os outros. Só vale no push.
        push_data: Dados extras entregues ao app junto do push (ex.: botões da notificação).
        push_data_only: Push só de dados, desenhado pelo app (precisa para ter botões).
        kind: Tipo do aviso no catálogo da Central de Avisos (`notifications/kinds.py`). Quando vem,
            o aviso é **gravado na central** (sempre, antes dos canais) e os canais extras passam a
            seguir a tela de Canais (`notifications.prefs`) em vez de só as variáveis de ambiente.
        summary: Resumo curto em texto puro para a lista da central (padrão: derivado de `message`).
        dedup_key: Chave que impede gravar duas vezes o mesmo aviso na central.
        source_ref: Origem do aviso (nome do cron/rota do Hermes que o escreveu); fica gravada na central e
            é por ela que o "Conversar sobre isso" acha a sessão do Hermes para continuar.
        subject: Item de que o aviso fala (`task:42`), quando os botões não o dizem. Avisos do mesmo item andam juntos.
        skip_if_sent: Com `dedup_key`, não manda nada pelos canais se um aviso com essa chave já
            existe (devolve `True`: o aviso já foi entregue antes). Sem isso, o aviso deixa de ser
            regravado na central, mas os canais recebem de novo.

    Returns:
        `True` se pelo menos um canal recebeu a notificação com sucesso — ou se não havia nenhum canal
        extra (tudo desligado na tela de Canais) e o aviso ficou gravado na central. Um canal do Hermes
        que falhou (depois de 2 tentativas) gera um alerta no Telegram mesmo quando o retorno é `True`.
    """
    if skip_if_sent and dedup_key and _already_sent(dedup_key):
        log.info("Aviso %s já enviado antes — nada a reenviar.", dedup_key)
        return True

    notif_id = _record_in_center(message, title, link, agent, long, kind, summary, dedup_key, source_ref, push_data, subject)

    if channels is None:
        if kind:
            channels = _channels_from_prefs(kind, long)
        else:
            var, padrao = ("NOTIFY_LONG_CHANNELS", "discord") if long else ("NOTIFY_DEFAULT_CHANNELS", "push")
            channels = [c.strip() for c in os.environ.get(var, padrao).split(",") if c.strip()]

    # Texto longo que vai ao push: o toque abre o aviso inteiro na central, não o agente.
    if notif_id and kind and _kind_is_long(kind):
        link = f"makima://avisos/{notif_id}"

    if push_data is not None:
        # O celular usa o assunto para trocar e retirar o aviso certo.
        subject = subject or subject_of(_action_of(push_data))
        push_data = {**push_data, **({"subject": subject} if subject else {})}
    elif notif_id and "push" in channels:
        # Aviso comum: ganha "Abrir" e, conforme o agente, "Depois". Quem desenha passa a ser o app.
        try:
            push_data, push_data_only = notice_buttons(notif_id, agent, subject), True
        except Exception as exc:  # noqa: BLE001 — sem os botões o aviso sai como antes
            log.warning("Aviso sem botões (%s)", type(exc).__name__)

    sent_any = False
    # Canais do Hermes que não receberam tudo (o push fica de fora: sem aparelho
    # cadastrado ele "falha" todo dia e o alerta viraria ruído).
    failed: list[str] = []

    for channel in channels:
        if channel not in _KNOWN_CHANNELS:
            log.warning("Canal de notificação desconhecido: %r — ignorado.", channel)
            continue

        # Push (app Android) vai direto ao FCM — não usa as rotas do Hermes.
        if channel == "push":
            if _hold_for_computer(notif_id, kind, message, link, push_data, push_data_only) or _send_push(message, title, link, agent, push_data, push_data_only, kind=kind):
                sent_any = True
            continue

        url = _webhook_url(channel)
        if not url:
            log.warning(
                "HERMES_WEBHOOK_BASE_URL não configurado — notificação NÃO enviada (%s).",
                channel,
            )
            failed.append(channel)
            continue

        # Telegram entende a marcação HTML original (parse_mode=HTML aplicado no lado do
        # Hermes/canal); Discord e WhatsApp recebem cada um o seu markdown. O Discord tem limite
        # de 2000 caracteres por mensagem: textos longos saem em vários blocos, em ordem.
        if channel == "telegram":
            textos = [message]
        elif channel == "discord":
            textos = _split_for_discord(_to_discord_text(message))
        else:
            textos = [_to_whatsapp_text(message)]

        enviados = 0
        for texto in textos:
            body = json.dumps({"message": texto}).encode()
            if not _post_with_retry(url, body, channel):
                break  # não manda os blocos seguintes fora de ordem
            enviados += 1

        if enviados:
            log.info("Notificação enviada via %s (%d/%d bloco(s)).", channel, enviados, len(textos))
            sent_any = True
        if enviados < len(textos):
            # Faltou bloco (ou o aviso inteiro) neste canal: entra no alerta abaixo.
            failed.append(channel)

    if failed:
        _alert_failed_channels(failed, kind)

    # Sem nenhum canal extra (tudo desligado na tela de Canais), estar gravado na central já é entregar.
    if sent_any or channels:
        return sent_any
    # notif_id vem vazio quando a dedup_key já estava gravada: o aviso continua lá, então conta.
    return notif_id is not None or bool(kind and dedup_key and _already_sent(dedup_key))


def send_postponed() -> int:
    """Mandar o que esperava: os avisos em que a pessoa tocou "Depois" (spec 100) e os sem resposta no computador (spec 103).

    Roda a cada minuto com os lembretes.

    Returns:
        Quantos saíram.
    """
    from notifications import store

    sent = _send_held()
    for n in store.claim_reminders():
        extra = notice_buttons(n["id"], n["agent"], n["subject"], again=True)
        sent += _send_push(n["summary"], n["title"], n["link"] or f"makima://avisos/{n['id']}", n["agent"], extra, True, kind=n["kind"])
    return sent
