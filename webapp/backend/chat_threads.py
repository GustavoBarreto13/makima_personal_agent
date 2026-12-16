"""Conversas dedicadas a um aviso da Central ("Conversar sobre isso", spec 082).

Quando um cron ou webhook do Hermes escreve um aviso, ele deixa uma sessão no Hermes com tudo o que
leu e decidiu. Aqui abrimos uma conversa nova que PARTE dessa sessão (um *fork*: cópia do
histórico), para o usuário perguntar "por que você sugeriu isso?" e a Makima responder com os dados
reais. A sessão original do cron não recebe mensagens (o fork só a marca como `branched`).

Se o aviso não tem sessão de origem (job Python, modo sombra, aviso antigo), a conversa abre vazia
no Hermes e o corpo do aviso vai como contexto na primeira mensagem (`contexto_do_aviso`).

Usage:
    from webapp.backend import chat_threads
    info = chat_threads.open_thread(aviso)          # cria (ou reabre) a sessão do Hermes
    prefixo = chat_threads.contexto_do_aviso(aviso) # texto a antepor na 1ª mensagem
"""

import logging
from datetime import datetime

import httpx

from webapp.backend import config

# Logger do módulo: mensagens aparecem com o prefixo "webapp.chat_threads".
log = logging.getLogger("webapp.chat_threads")

# Fontes de sessão do Hermes que podem ter originado um aviso (cron = `hermes cron`, webhook = rotas).
_ORIGIN_SOURCES = ("cron", "webhook")
# Limites do texto do aviso que vai como contexto: a conversa não precisa do corpo inteiro de um relatório.
_MAX_CONTEXTO = 4000


def thread_id_for(notification_id: int) -> str:
    """Id da conversa no app (coluna `thread_id` do chat_store).

    Example:
        >>> thread_id_for(41)
        'aviso-41'
    """
    return f"aviso-{notification_id}"


def session_id_for(notification_id: int) -> str:
    """Id da sessão do Hermes que guarda a conversa do aviso.

    Example:
        >>> session_id_for(41)
        'app-aviso-41'
    """
    return f"app-aviso-{notification_id}"


def notification_id_from_thread(thread_id: str) -> int | None:
    """Extrair o id do aviso de um `thread_id` (`aviso-41` → 41).

    Args:
        thread_id: Valor vindo do cliente (não confiável).

    Returns:
        O id numérico, ou `None` se o formato não é o esperado.

    Example:
        >>> notification_id_from_thread("aviso-41")
        41
        >>> notification_id_from_thread("aviso-x") is None
        True
    """
    prefixo = "aviso-"
    # O valor vem do cliente (não confiável): só aceita "aviso-" seguido de dígitos.
    if not thread_id.startswith(prefixo) or not thread_id[len(prefixo):].isdigit():
        return None
    return int(thread_id[len(prefixo):])


def contexto_do_aviso(aviso: dict) -> str:
    """Montar o bloco de contexto com o aviso, para anteceder a mensagem enviada ao Hermes.

    Args:
        aviso: Aviso como devolvido por `notifications.store.get` (com `title`, `body`, `id`).

    Returns:
        Texto `[Sobre o aviso #id «título»: corpo]` seguido de linha em branco.
    """
    # Usa o corpo do aviso (ou o resumo, se não houver corpo) e corta no limite para não pesar no prompt.
    corpo = (aviso.get("body") or aviso.get("summary") or "").strip()[:_MAX_CONTEXTO]
    return f"[Sobre o aviso #{aviso['id']} «{aviso.get('title', '')}»: {corpo}]\n\n"


def _headers() -> dict[str, str]:
    """Cabeçalhos das chamadas ao Hermes (a chave só entra se configurada)."""
    headers = {"Content-Type": "application/json"}
    # A chave só é enviada se estiver configurada (a API do Hermes pode ser aberta em dev).
    if config.HERMES_API_KEY:
        headers["Authorization"] = f"Bearer {config.HERMES_API_KEY}"
    return headers


def _epoch(valor: object) -> float | None:
    """Converter o horário de uma sessão (epoch ou ISO) em segundos; `None` se não der.

    Example:
        >>> _epoch(100.5)
        100.5
        >>> _epoch("2026-12-09T10:00:00+00:00") > 0
        True
    """
    # Já é número (epoch): só converte para float.
    if isinstance(valor, (int, float)):
        return float(valor)
    # Texto ISO ("2026-12-09T10:00:00+00:00"): converte; formato inválido devolve None.
    if isinstance(valor, str):
        try:
            return datetime.fromisoformat(valor).timestamp()
        except ValueError:
            return None
    return None


def escolher_sessao_de_origem(sessoes: list[dict], origem: str, criado_em: float | None) -> str | None:
    """Escolher, entre as sessões do Hermes, a que escreveu o aviso.

    O Hermes titula a sessão de um cron como `<nome do job> · <data>`. Entre as que começam com o
    nome de `origem`, vale a mais recente que COMEÇOU antes de o aviso existir (o aviso sai no fim
    da execução). Sem horários utilizáveis, vale a mais recente.

    Args:
        sessoes: Sessões de `GET /api/sessions` (mais ativas primeiro).
        origem: Nome do cron/rota gravado no aviso (`source_ref`).
        criado_em: Quando o aviso foi gravado (epoch), ou `None`.

    Returns:
        O id da sessão, ou `None` se nenhuma combina.

    Example:
        >>> ss = [{"id": "b", "title": "fechamento-sexta · Dec 09 18:00", "started_at": 200},
        ...       {"id": "a", "title": "fechamento-sexta · Dec 02 18:00", "started_at": 100}]
        >>> escolher_sessao_de_origem(ss, "fechamento-sexta", 250)
        'b'
        >>> escolher_sessao_de_origem(ss, "fechamento-sexta", 150)
        'a'
        >>> escolher_sessao_de_origem(ss, "outro", 250) is None
        True
    """
    # O Hermes titula a sessão do cron como "<job> · <data>", então basta casar o começo do título.
    prefixo = f"{origem} ·"
    candidatas = [s for s in sessoes if str(s.get("title") or "").startswith(prefixo)]
    if not candidatas:
        return None
    # Prefere sessões que começaram ANTES do aviso (o aviso é gravado no fim da execução).
    if criado_em is not None:
        antes = [s for s in candidatas if (_epoch(s.get("started_at")) or 0) <= criado_em]
        if antes:
            candidatas = antes
    # A lista vem com as mais recentes primeiro, então a primeira é a melhor candidata.
    return str(candidatas[0]["id"])


def find_origin_session(origem: str | None, criado_em_iso: str | None) -> str | None:
    """Achar no Hermes a sessão que escreveu o aviso. Melhor esforço: qualquer falha devolve `None`.

    Args:
        origem: `source_ref` do aviso (nome do cron/rota). Vazio = não há como achar.
        criado_em_iso: `created_at` do aviso em ISO.

    Returns:
        O id da sessão do Hermes, ou `None`.
    """
    # Sem nome de origem não há como achar a sessão.
    if not origem:
        return None
    criado_em = _epoch(criado_em_iso)
    # Falha de rede/JSON não pode quebrar a conversa: vira log e a conversa abre sem fork.
    try:
        # Procura primeiro entre as sessões de cron e depois entre as de webhook.
        for fonte in _ORIGIN_SOURCES:
            resp = httpx.get(
                f"{config.HERMES_API_URL}/api/sessions", params={"source": fonte, "limit": 100},
                headers=_headers(), timeout=10.0,
            )
            # Resposta de erro nesta fonte: tenta a próxima.
            if resp.status_code != 200:
                continue
            achou = escolher_sessao_de_origem(resp.json().get("data", []), origem, criado_em)
            if achou:
                return achou
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("threads: não consegui listar as sessões do Hermes: %s", exc)
    return None


def open_thread(aviso: dict) -> dict:
    """Criar (ou reabrir) a sessão do Hermes da conversa de um aviso.

    Idempotente: se a sessão `app-aviso-<id>` já existe, só devolve. Senão, faz fork da sessão de
    origem; sem origem, cria uma sessão vazia.

    Args:
        aviso: Aviso como devolvido por `notifications.store.get`.

    Returns:
        ``{"thread_id", "session_id", "mode"}`` com `mode` em `"existing"`, `"fork"` ou `"empty"`.

    Raises:
        RuntimeError: Se o Hermes recusar a criação (o router vira 502).
    """
    nid = int(aviso["id"])
    # O id da sessão é determinístico: o mesmo aviso sempre cai na mesma conversa (idempotência).
    sid = session_id_for(nid)
    base = {"thread_id": thread_id_for(nid), "session_id": sid}
    # Título curto (80 caracteres) para aparecer na lista de sessões do Hermes.
    titulo = f"Aviso #{nid}: {aviso.get('title', '')}"[:80]
    try:
        # 1) A sessão já existe? Então só reabre.
        if httpx.get(f"{config.HERMES_API_URL}/api/sessions/{sid}", headers=_headers(), timeout=10.0).status_code == 200:
            return {**base, "mode": "existing"}
        # 2) Há sessão de origem? Faz fork (cópia do histórico); o original não recebe mensagens.
        origem = find_origin_session(aviso.get("source_ref"), aviso.get("created_at"))
        if origem:
            resp = httpx.post(
                f"{config.HERMES_API_URL}/api/sessions/{origem}/fork", json={"id": sid, "title": titulo},
                headers=_headers(), timeout=20.0,
            )
            modo = "fork"
        # 3) Sem origem: cria sessão vazia (o corpo do aviso vai como contexto na 1ª mensagem).
        else:
            resp = httpx.post(
                f"{config.HERMES_API_URL}/api/sessions", json={"id": sid, "title": titulo},
                headers=_headers(), timeout=10.0,
            )
            modo = "empty"
    except httpx.HTTPError as exc:
        # Hermes inacessível: o router converte este erro em HTTP 502.
        raise RuntimeError(f"Hermes fora do ar: {exc}") from exc
    # 409 = alguém criou no meio tempo (dois cliques seguidos): a sessão existe, o que basta.
    if resp.status_code == 409:
        return {**base, "mode": "existing"}
    if resp.status_code >= 400:
        raise RuntimeError(f"Hermes recusou a sessão ({resp.status_code})")
    return {**base, "mode": modo}
