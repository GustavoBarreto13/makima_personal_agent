"""Chat do app com o Hermes — `/api/chat/*`.

O backend fala com o Hermes **de servidor para servidor** (rede interna do Dokploy), usando a API
compatível com OpenAI que o gateway expõe (`POST {HERMES_API_URL}/v1/chat/completions`, `stream: true`).
O segredo (`HERMES_API_KEY`) fica só aqui; o navegador/app só enxerga `/api/chat/*` com a sessão normal.

A resposta chega ao cliente como SSE próprio (mais simples que o formato OpenAI):
    event: delta   data: {"text": "..."}            pedaço do texto
    event: action  data: {"agent","tool","label","call_id","state","read"}   progresso, resultado ou consulta (read)
    event: error   data: {"message": "..."}         falha (Hermes fora do ar, etc.)
    event: done    data: {"id": <id da mensagem salva>}

Sem `HERMES_API_URL` o chat fica desligado: `POST /stream` responde 503 e o histórico segue funcionando.
"""

import json
import logging
import re
from collections.abc import Iterator
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from webapp.backend import chat_store
from webapp.backend import chat_threads
from webapp.backend import config
from webapp.backend.deps import require_user

log = logging.getLogger("webapp.chat")
router = APIRouter()

# Domínios MCP do Hermes (o nome da ferramenta costuma vir como mcp_<dominio>_<tool>).
_AGENTS = {"nami", "kaguya", "kurisu", "frieren", "akane", "marin", "mai", "komi", "lucy", "journal", "yato", "calendar"}
_AGENT_ALIAS = {"journal": "violet", "calendar": "kaguya"}
# Só ferramentas que ESCREVEM viram cartão "o que foi feito"; leituras ficam de fora.
_WRITE_PREFIXES = (
    "create", "add", "log", "complete", "update", "delete", "set", "check", "start", "finish",
    "register", "mark", "link", "relate", "merge", "restore", "reopen", "process", "remove",
    "archive", "cancel", "pause", "resume", "duplicate", "apply", "bulk", "record", "upsert",
    "escrever", "apagar", "salvar",
)
# Começam com um verbo de escrita mas só LEEM (não viram cartão "o que foi feito").
_READ_ONLY = {"check_category_budget"}


class ChatBody(BaseModel):
    """Corpo do POST do chat: mensagem (até 4000 caracteres) e, opcionalmente, a conversa de um aviso."""
    message: str = Field(min_length=1, max_length=4000)
    # Spec 082: conversa dedicada a um aviso (`aviso-<id>`); vazio = chat do dia.
    thread_id: str | None = Field(default=None, max_length=40)
    # Spec 082: aviso anexado a uma mensagem do chat do dia (o texto dele vai como contexto).
    about_notification_id: int | None = Field(default=None, ge=1)
    # Spec 099: ids das fotos já guardadas nos anexos do Caderno.
    images: list[Annotated[str, Field(pattern=r"^[0-9a-f-]{36}$")]] = Field(default_factory=list, max_length=10)


# A API do Hermes recusa pedidos acima de 10 MB, e a foto cresce um terço ao virar texto (base64).
_MAX_IMAGES_BYTES = 6 * 1024 * 1024


def _image_parts(ids: list[str]) -> list[dict]:
    """Ler as fotos da mensagem e montá-las no formato que o Hermes aceita.

    Args:
        ids: Anexos do Caderno, na ordem escolhida.

    Returns:
        Um item `image_url` por foto.

    Raises:
        HTTPException: Anexo inexistente, protegido ou que não é imagem (400), ou fotos grandes demais juntas (413).
    """
    if not ids:
        return []
    import base64

    from agents.kurisu.notes import attachments

    parts, total = [], 0
    for attachment_id in ids:
        # `shareable`: anexo da pasta Privado (saúde) nunca vai para fora.
        found = attachments.read(attachment_id, shareable=True)
        if found.get("status") == "error":
            raise HTTPException(400, found["message"])
        mime, data = found["attachment"]["mime"], found["data"]
        if not mime.startswith("image/"):
            raise HTTPException(400, "Só fotos podem ir na mensagem.")
        total += len(data)
        if total > _MAX_IMAGES_BYTES:
            raise HTTPException(413, "As fotos juntas ficaram grandes demais. Mande menos de cada vez.")
        parts.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{base64.b64encode(data).decode()}"}})
    return parts


class ThreadBody(BaseModel):
    """Corpo para abrir/continuar a conversa dedicada a um aviso da Central."""
    notification_id: int = Field(ge=1)


def action_from_tool(name: str) -> dict | None:
    """Transforma o nome de uma ferramenta chamada pelo Hermes em um cartão de ação.

    Args:
        name: Ex.: ``mcp_nami_create_transaction``, ``nami__create_transaction`` ou ``create_task``.

    Returns:
        ``{"agent", "tool", "label"}`` para ferramentas de escrita; ``None`` para leituras ou nomes vazios.

    Example:
        >>> action_from_tool("mcp_nami_create_transaction")["agent"]
        'nami'
    """
    parts = [p for p in re.split(r"[_\-.:/]+", name.lower()) if p and p != "mcp"]
    if not parts:
        return None
    agent = next((p for p in parts if p in _AGENTS), None)
    tool_parts = [p for p in parts if p != agent]
    if not tool_parts or not tool_parts[0].startswith(_WRITE_PREFIXES):
        return None
    tool = "_".join(tool_parts)
    if tool in _READ_ONLY:
        return None
    return {"agent": _AGENT_ALIAS.get(agent, agent) if agent else None, "tool": tool, "label": tool.replace("_", " ").capitalize()}


def consult_from_tool(name: str) -> dict | None:
    """Reconhece uma ferramenta de LEITURA de um agente (ex.: ``mcp_kaguya_list_tasks_today``).

    Não vira cartão: só diz ao app qual especialista a Makima consultou, para mostrar o retrato
    dele ao lado da resposta ("Makima · com Kaguya").

    Args:
        name: Nome da ferramenta como o Hermes manda.

    Returns:
        ``{"agent", "tool", "label", "read": True}``; ``None`` para escrita (já é ``action_from_tool``)
        ou quando o nome não traz um agente conhecido.

    Example:
        >>> consult_from_tool("mcp_kaguya_list_tasks_today")["agent"]
        'kaguya'
    """
    if action_from_tool(name):
        return None
    parts = [p for p in re.split(r"[_\-.:/]+", name.lower()) if p and p != "mcp"]
    agent = next((p for p in parts if p in _AGENTS), None)
    if not agent:
        return None
    tool = "_".join(p for p in parts if p != agent)
    return {"agent": _AGENT_ALIAS.get(agent, agent), "tool": tool, "label": "", "read": True}


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def session_id_for(email: str, day: str, first_message_id: int | None) -> str:
    """Montar o id da sessão do Hermes para o chat do app.

    Uma sessão por dia (e uma nova depois de "limpar histórico"): antes o id era fixo
    (`app:<email>`) e a mesma sessão ficou aberta semanas, com a data "congelada".

    Args:
        email: Usuário logado.
        day: Data local `AAAA-MM-DD` (America/Sao_Paulo).
        first_message_id: Id da primeira mensagem do usuário hoje (`None` = nenhuma).

    Returns:
        O id enviado em `X-Hermes-Session-Id`.

    Example:
        >>> session_id_for("a@b.com", "2026-12-08", 41)
        'app:a@b.com:2026-12-08:41'
    """
    return f"app:{email}:{day}:{first_message_id or 0}"


def _stream_hermes(
    email: str, message: str, session_id: str, user_msg_id: int,
    thread_id: str | None = None, hermes_message: str | None = None, images: list[dict] | None = None,
) -> Iterator[str]:
    """Chamar o Hermes em streaming e devolver eventos SSE; gravar a resposta no fim.

    Só a mensagem nova vai no corpo: com `X-Hermes-Session-Id` o Hermes usa o histórico
    da própria sessão e ignorava as 30 mensagens que mandávamos.

    Args:
        email: Usuário logado.
        message: O que o usuário digitou (é o que fica no histórico do app).
        session_id: Sessão do Hermes (`X-Hermes-Session-Id`).
        user_msg_id: Id da pergunta já gravada (apagada se o Hermes falhar).
        thread_id: Conversa dedicada a um aviso; `None` = chat do dia.
        hermes_message: O que vai ao Hermes, se diferir de `message` (ex.: com o contexto do aviso na frente).
        images: Fotos já montadas por `_image_parts`.
    """
    text = hermes_message or message
    messages = [{"role": "user", "content": [{"type": "text", "text": text}, *images] if images else text}]
    headers = {"Content-Type": "application/json", "X-Hermes-Session-Id": session_id}
    if config.HERMES_API_KEY:
        headers["Authorization"] = f"Bearer {config.HERMES_API_KEY}"
    text_parts: list[str] = []
    actions: list[dict] = []
    seen_tools: set[str] = set()
    consulted: set[str] = set()  # leituras já anunciadas (só retrato, sem cartão)
    settled: set[str] = set()
    failed = False
    finished = False
    try:
        with httpx.stream(
            "POST", f"{config.HERMES_API_URL}/v1/chat/completions", headers=headers,
            timeout=httpx.Timeout(10.0, read=120.0),
            json={"model": config.HERMES_API_MODEL, "messages": messages, "stream": True},
        ) as resp:
            if resp.status_code >= 400:
                raise RuntimeError(f"Hermes respondeu {resp.status_code}")
            event = ""
            for line in resp.iter_lines():
                if not line.strip():
                    event = ""  # linha em branco separa os eventos do SSE
                    continue
                if line.startswith("event:"):
                    event = line[6:].strip()
                    continue
                if not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if payload == "[DONE]":
                    finished = True
                    break
                try:
                    data = json.loads(payload)
                except ValueError:
                    continue
                if event == "hermes.tool.progress":
                    name = str(data.get("tool") or "")
                    key = str(data.get("toolCallId") or name)
                    act = action_from_tool(name)
                    if not act:
                        # Leitura: avisa uma vez qual agente foi consultado (retrato na resposta), sem cartão.
                        read = consult_from_tool(name)
                        if read and key and key not in consulted:
                            consulted.add(key)  # não entra em seen_tools: leitura não é operação a conferir
                            read["call_id"] = key
                            actions.append(read)
                            yield _sse("action", read)
                        continue
                    if not key or key in settled:
                        continue
                    act["call_id"] = key
                    if data.get("status") == "running" and key not in seen_tools:
                        seen_tools.add(key)
                        actions.append(act)
                        yield _sse("action", act)
                    # O status do transporte sozinho não comprova uma operação.
                    result = data.get("result")
                    if data.get("status") in ("completed", "failed", "error"):
                        if data["status"] != "completed" or isinstance(result, dict) and result.get("status") == "error":
                            act["state"] = "failed"
                        elif isinstance(result, dict) and result.get("status") == "ok":
                            if act["tool"] == "complete_payment_task" and not result.get("tx_id"):
                                continue
                            act["state"] = "confirmed"
                            act["label"] = str(result.get("message") or "")[:300]
                        else:
                            continue
                        settled.add(key)
                        actions = [a for a in actions if a.get("call_id") != key]
                        actions.append(act)
                        yield _sse("action", act)
                    continue
                try:
                    delta = data["choices"][0].get("delta", {})
                except (KeyError, IndexError, TypeError, AttributeError):
                    continue
                finished |= bool(data["choices"][0].get("finish_reason"))
                if delta.get("content"):
                    text_parts.append(delta["content"])
                    yield _sse("delta", {"text": delta["content"]})
                # Reserva: servidores OpenAI "puros" mandam as ferramentas em delta.tool_calls.
                for tc in delta.get("tool_calls") or []:
                    name = (tc.get("function") or {}).get("name")
                    if name and name not in seen_tools and name not in consulted:
                        act = action_from_tool(name)
                        if act:
                            seen_tools.add(name)
                        else:
                            act = consult_from_tool(name)
                            consulted.add(name)
                        if act:
                            actions.append(act)
                            yield _sse("action", act)
            if not finished:
                raise httpx.ReadError("stream encerrado antes da confirmação")
    except Exception as e:  # noqa: BLE001 — qualquer falha vira mensagem amigável, nunca stack trace
        failed = True
        log.warning("chat: falha ao falar com o Hermes: %s", e)
        yield _sse("error", {"message": "Não consegui falar com a Makima agora. Tente de novo em instantes."})
    reply = "".join(text_parts).strip()
    if not reply and settled:
        reply = "Resultado da operação"
    if failed and (settled or seen_tools or text_parts):
        # Conservar a evidência em caso de quebra após o início de uma operação.
        try:
            chat_store.add_message(email, "assistant", reply + "\nResposta interrompida. Confira antes de repetir.",
                                   actions, thread_id=thread_id)
        except Exception:
            log.warning("Chat: falha ao guardar resposta interrompida", exc_info=True)
        return
    if failed or not reply:
        try:
            chat_store.delete_message(email, user_msg_id)
        except Exception as e:  # noqa: BLE001
            log.warning("chat: não apagou a pergunta sem resposta: %s", e)
    if reply and not failed:
        try:
            msg_id = chat_store.add_message(email, "assistant", reply, actions, thread_id=thread_id)
            yield _sse("done", {"id": msg_id, "user_id": user_msg_id})
        except Exception as e:  # noqa: BLE001
            log.warning("chat: não salvou a resposta: %s", e)
            yield _sse("done", {"id": None})
    elif not failed:
        yield _sse("error", {"message": "A Makima não respondeu desta vez. Tente de novo."})


@router.get("/status")
def chat_status(user: dict = Depends(require_user)) -> dict:
    """Diz se o chat está ligado (HERMES_API_URL configurada)."""
    return {"enabled": bool(config.HERMES_API_URL)}


# ── Sessões pessoais (spec 087, história 4) ──────────────────────────────────
# Conversas por assunto, além do chat principal e das conversas de aviso. Todas as rotas filtram
# pelo e-mail do usuário logado: uma sessão de outra pessoa responde 404, como se não existisse.


class NewSession(BaseModel):
    """Corpo de `POST /sessions`: título obrigatório e, opcionalmente, a mensagem que vira contexto."""

    # `pattern=r"\S"` recusa título só com espaços.
    title: str = Field(min_length=1, max_length=100, pattern=r"\S")
    message_id: int | None = Field(default=None, gt=0)


class SessionUpdate(BaseModel):
    """Corpo de `PATCH /sessions/{sid}`: campos ausentes ficam como estão."""

    title: str | None = Field(default=None, min_length=1, max_length=100, pattern=r"\S")
    archived: bool | None = None


@router.get("/sessions")
def sessions(user: dict = Depends(require_user)) -> dict:
    """Listar as sessões pessoais do usuário (ativas e arquivadas)."""
    return {"sessions": chat_store.sessions(user["email"])}


@router.post("/sessions", status_code=201)
def new_session(body: NewSession, user: dict = Depends(require_user)) -> dict:
    """Criar uma sessão vazia ou a partir de uma mensagem ("Continuar em nova sessão")."""
    sid = chat_store.create_session(user["email"], body.title.strip(), body.message_id)
    if not sid:
        raise HTTPException(404, "Mensagem indisponível.")
    return {"id": sid}


@router.patch("/sessions/{sid}")
def update_session(sid: str, body: SessionUpdate, user: dict = Depends(require_user)) -> dict:
    """Renomear, arquivar ou restaurar uma sessão do usuário."""
    if not chat_store.change_session(user["email"], sid, title=body.title and body.title.strip(), archived=body.archived):
        raise HTTPException(404, "Sessão indisponível.")
    return {"status": "ok"}


@router.delete("/sessions/{sid}")
def delete_session(sid: str, user: dict = Depends(require_user)) -> dict:
    """Excluir uma sessão e só as mensagens dela (a confirmação acontece na tela)."""
    if not chat_store.change_session(user["email"], sid, delete=True):
        raise HTTPException(404, "Sessão indisponível.")
    return {"status": "ok"}


def _session(email: str, sid: str) -> dict:
    """Buscar uma sessão do usuário (com o contexto inicial) ou responder 404."""
    rows = chat_store.sessions(email, sid)
    if not rows:
        raise HTTPException(404, "Sessão indisponível.")
    return rows[0]


@router.get("/history")
def chat_history(limit: int = 60, before: int | None = None, thread_id: str | None = None, user: dict = Depends(require_user)) -> dict:
    """Histórico do chat do app (mais antigas primeiro).

    Com `thread_id`, o da conversa de um aviso (`aviso-<id>`) ou de uma sessão pessoal (`s-<hex>`);
    neste caso a sessão é validada ANTES de ler mensagens e volta junto em `session`.
    `before` pagina para trás (mensagens com id menor).
    """
    session = _session(user["email"], thread_id) if thread_id and thread_id.startswith("s-") else None
    return {"messages": chat_store.list_messages(user["email"], limit, thread_id=thread_id, before=before),
            "session": session}


@router.delete("/history")
def chat_clear(user: dict = Depends(require_user)) -> dict:
    """Limpa o histórico do app e faz a próxima mensagem abrir uma sessão nova no Hermes.

    A memória de longo prazo do Hermes (o que ele sabe do usuário) não é apagada.
    """
    return {"status": "ok", "removed": chat_store.clear_messages(user["email"])}


def _aviso_ou_404(notification_id: int) -> dict:
    """Ler o aviso da Central ou responder 404 (importa `notifications` só quando preciso)."""
    from notifications import store as notif_store

    aviso = notif_store.get(notification_id)
    if not aviso:
        raise HTTPException(status_code=404, detail="Aviso não encontrado.")
    return aviso


@router.get("/threads/{notification_id}")
def chat_thread_status(notification_id: int, user: dict = Depends(require_user)) -> dict:
    """Diz se já existe conversa sobre o aviso (a tela do aviso mostra "Continuar conversa")."""
    thread_id = chat_threads.thread_id_for(notification_id)
    return {"thread_id": thread_id, "exists": chat_store.thread_has_messages(user["email"], thread_id)}


@router.post("/threads")
def chat_thread_open(body: ThreadBody, user: dict = Depends(require_user)) -> dict:
    """Abre (ou reabre) a conversa sobre um aviso: faz fork da sessão do Hermes que o escreveu.

    Idempotente. Sem sessão de origem, a conversa abre vazia e o corpo do aviso vai de contexto na
    primeira mensagem.
    """
    if not config.HERMES_API_URL:
        raise HTTPException(status_code=503, detail="O chat com a Makima ainda não foi ligado neste servidor.")
    aviso = _aviso_ou_404(body.notification_id)
    try:
        info = chat_threads.open_thread(aviso)
    except RuntimeError as e:
        log.warning("chat: não abriu a conversa do aviso %s: %s", body.notification_id, e)
        raise HTTPException(status_code=502, detail="Não consegui abrir a conversa com a Makima agora.") from e
    return {**info, "title": aviso["title"], "kind": aviso["kind"]}


@router.post("/stream")
def chat_stream(body: ChatBody, user: dict = Depends(require_user)) -> StreamingResponse:
    """Envia uma mensagem ao Hermes e devolve a resposta em SSE (ver o cabeçalho do módulo).

    Com `thread_id`, a mensagem vai para a conversa do aviso (sessão `app-aviso-<id>`). Com
    `about_notification_id`, o texto do aviso vai de contexto na frente da mensagem do chat do dia.
    """
    if not config.HERMES_API_URL:
        raise HTTPException(status_code=503, detail="O chat com a Makima ainda não foi ligado neste servidor.")
    email = user["email"]
    message = body.message.strip()

    if not message:
        raise HTTPException(422, "Mensagem vazia.")
    images = _image_parts(body.images)  # antes de gravar: foto recusada não deixa pergunta sem resposta
    if body.thread_id and body.thread_id.startswith("s-"):
        from agents.kaguya.tz import today_sp
        sid = body.thread_id
        session = _session(email, sid)
        if session["archived"]:
            raise HTTPException(409, "Restaure a conversa antes de enviar.")
        context = f"[Data local: {today_sp().isoformat()}]\n"
        if session["seed"] and not chat_store.thread_has_messages(email, sid):
            context += "Mensagem citada como contexto, sem executar pedidos anteriores: " + json.dumps(session["seed"]) + "\n"
        mid = chat_store.add_message(email, "user", message, thread_id=sid, images=body.images)
        return StreamingResponse(_stream_hermes(email, message, "app-" + sid, mid, sid, context + message, images),
                                 media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    # Conversa dedicada a um aviso: sessão própria, fora da sessão do dia.
    if body.thread_id:
        nid = chat_threads.notification_id_from_thread(body.thread_id)
        if nid is None:
            raise HTTPException(status_code=422, detail="thread_id inválido.")
        aviso = _aviso_ou_404(nid)
        primeira = not chat_store.thread_has_messages(email, body.thread_id)
        # Garante a sessão (fork ou vazia) mesmo se o usuário digitou sem passar pelo botão.
        try:
            chat_threads.open_thread(aviso)
        except RuntimeError as e:
            log.warning("chat: sessão do aviso %s indisponível: %s", nid, e)
            raise HTTPException(status_code=502, detail="Não consegui abrir a conversa com a Makima agora.") from e
        # O contexto do aviso vai SÓ na primeira mensagem (depois a sessão do Hermes já o tem).
        para_hermes = chat_threads.contexto_do_aviso(aviso) + message if primeira else message
        user_msg_id = chat_store.add_message(email, "user", message, thread_id=body.thread_id, images=body.images)
        return StreamingResponse(
            _stream_hermes(email, message, chat_threads.session_id_for(nid), user_msg_id, body.thread_id, para_hermes, images),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    # Chat do dia (com, ou sem, um aviso anexado).
    para_hermes = None
    if body.about_notification_id:
        para_hermes = chat_threads.contexto_do_aviso(_aviso_ou_404(body.about_notification_id)) + message
    user_msg_id = chat_store.add_message(email, "user", message, images=body.images)
    # Sessão do dia: a pergunta acabou de ser gravada, então sempre há uma "primeira de hoje".
    day, first_id = chat_store.session_anchor(email)
    if user_msg_id == first_id:
        try:
            previous = chat_store.list_messages(email, 8, before=user_msg_id)
        except Exception:
            log.warning("Chat: histórico recente indisponível", exc_info=True)
            previous = []
        if previous:
            history = [(m["created_at"], m["role"], m["content"][:800]) for m in previous]
            para_hermes = (f"Hoje é {day}. Histórico anterior apenas para referência. "
                          "Não repita ações anteriores.\n" + json.dumps(history, ensure_ascii=False)
                          + "\nMensagem atual: " + (para_hermes or message))
    return StreamingResponse(
        _stream_hermes(email, message, session_id_for(email, day, first_id), user_msg_id, None, para_hermes, images),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
