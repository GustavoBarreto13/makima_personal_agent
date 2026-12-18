"""Tool da Kurisu para o Hermes: acrescentar texto à nota de um item de outro agente (spec 080, fatia 3).

"Anota que gostei do episódio 12 de Frieren" → o texto entra no fim da seção certa da nota
(`Animes/<Título>.md`) e é espelhado no campo do agente (resenha, anotações ou o texto da sessão do dia).
Só acrescenta — nunca substitui nem apaga o que já está na nota.

Fica na Kurisu (dona do Caderno) e não nos agentes: os agentes não dependem da Kurisu.
O registry do MCP junta esta tool ao domínio ``kurisu`` (``mcp_servers/makima/registry.py``).
"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

# Seções que cada tipo de item aceita (Akane não tem resenha de filme; as demais não têm "anotações" separada).
_SECTIONS = {
    ("frieren", "book"): ("resenha", "sessao"),
    ("marin", "anime"): ("resenha", "sessao"),
    ("mai", "series"): ("resenha", "sessao"),
    ("akane", "movie"): ("anotacoes", "sessao"),
    ("komi", "person"): ("anotacoes",),
    ("futaba", "game"): ("resenha", "anotacoes", "sessao"),
}
# Rótulo legível devolvido ao usuário (o nome interno da seção é minúsculo e sem acento).
_LABEL = {"resenha": "Resenha", "anotacoes": "Anotações", "sessao": "Sessões"}


def _as_list_items(texto: str) -> str:
    """Cada linha não vazia vira item de lista (`- texto`), sem duplicar marcador que já existe."""
    # A Komi só lê itens de lista da seção; aqui cada linha vira um item sem duplicar o marcador `- ` já escrito.
    out = []
    for line in (texto or "").strip().splitlines():
        s = line.strip()
        if not s:
            continue
        out.append(s if s[:2] in ("- ", "* ") or s.startswith("+ ") else f"- {s}")
    return "\n".join(out)


def anotar_no_item(agente: str, tipo: str, item_id: str, texto: str, secao: str = "", data: str = "") -> dict:
    """Acrescentar texto à nota do Caderno de um item (livro, filme, anime, série ou pessoa).

    Use para "anota que…", "registra na nota de X…", "coloca na resenha de Y…". O texto entra no FIM
    da seção, sem apagar o que já existe, e aparece também no campo do próprio agente.

    Antes de chamar, descubra o ``item_id`` com a tool de busca do agente dono (livro → Frieren,
    filme → Akane, anime → Marin, série → Mai, pessoa → Komi). Nunca invente o id.

    Args:
        agente: ``frieren``, ``akane``, ``marin``, ``mai`` ou ``komi``.
        tipo: ``book`` (Frieren), ``movie`` (Akane), ``anime`` (Marin), ``series`` (Mai) ou ``person`` (Komi).
        item_id: id do item no agente (UUID/inteiro, como a tool de busca devolveu).
        texto: o que anotar, em Markdown simples. Pode citar pessoas como ``@[Nome](komi:<id>)``.
        secao: ``resenha`` (livro/anime/série), ``anotacoes`` (filme/pessoa) ou ``sessao`` (texto de UMA
            sessão de leitura/exibição). Vazio = a seção principal do tipo
            (resenha para livro/anime/série, anotações para filme/pessoa). Pessoa só tem ``anotacoes``.
        data: AAAA-MM-DD, só para ``sessao`` (vazio = hoje, fuso de São Paulo). O texto sempre entra na nota;
            só vai para o campo do agente se já existe leitura/exibição registrada nesse dia — senão
            ``warnings`` avisa e o usuário precisa registrar a sessão antes.

    Returns:
        ``{"status": "ok", "note_id", "section", "text"}`` com o texto atual da seção, ou
        ``{"status": "error", "message"}`` em português (item inexistente, seção inválida…).
    """
    from agents.kurisu.notes import entities  # noqa: PLC0415 — evita custo no import do módulo

    # Normaliza antes de validar: o modelo pode mandar maiúsculas ou espaços sobrando.
    agente, tipo = (agente or "").strip().lower(), (tipo or "").strip().lower()
    allowed = _SECTIONS.get((agente, tipo))
    if not allowed:
        tipos = ", ".join(f"{a}/{t}" for a, t in _SECTIONS)
        return {"status": "error", "message": f"Esse tipo de item não tem nota no Caderno. Combinações válidas: {tipos}."}
    if not str(item_id or "").strip():
        return {"status": "error", "message": "Faltou o id do item. Busque-o antes na tool do agente."}
    if not (texto or "").strip():
        return {"status": "error", "message": "Faltou o texto a anotar."}

    # Seção vazia = a principal do tipo (a 1ª da lista permitida).
    secao = (secao or "").strip().lower() or allowed[0]
    if secao not in allowed:
        opcoes = ", ".join(allowed)
        return {"status": "error", "message": f"A seção '{secao}' não existe para {agente}/{tipo}. Use: {opcoes}."}
    data = (data or "").strip()
    if secao == "sessao":
        if not data:
            data = datetime.now(ZoneInfo("America/Sao_Paulo")).strftime("%Y-%m-%d")   # "hoje" local, nunca UTC
    elif data:
        return {"status": "error", "message": "A data só vale para a seção 'sessao'."}

    if agente == "komi":
        texto = _as_list_items(texto)   # a Komi só lê itens de lista (`- …`) da seção; parágrafo ficaria só na nota
    # A regra de verdade (achar a nota, escolher a seção, espelhar no campo do agente) vive em entities; aqui só validamos e repassamos.
    r = entities.append_to_item(agente, tipo, str(item_id).strip(), secao, texto, date=data or None, source="hermes")
    # Em sucesso devolvemos só o que o modelo precisa dizer ao usuário; erro de entities passa como veio.
    if r.get("status") == "ok":
        return {"status": "ok", "note_id": r.get("note_id"), "section": _LABEL[secao], "text": r.get("text", ""),
                "warnings": r.get("warnings", [])}
    return r


# Lista que o registry do MCP junta ao domínio `kurisu`.
ITEM_NOTE_TOOLS = [anotar_no_item]
