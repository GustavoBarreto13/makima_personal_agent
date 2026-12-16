"""Tools do Caderno para o Hermes (spec 080, fatia 6): criar, buscar, ler e acrescentar texto às notas.

"Anota que preciso ligar pro contador" → ``anexar_na_nota_do_dia``; "cria uma nota sobre a reunião" → ``criar_nota``;
"o que eu anotei sobre foco?" → ``buscar_notas`` + ``ler_nota``. **Só acrescentam** (nunca substituem nem apagam o que a
nota já tem) e gravam com origem ``hermes`` no histórico de versões.

Ficam na Kurisu (dona do Caderno) e o registry do MCP as junta ao domínio ``kurisu``. O ``kurisu_agent`` (ADK, legado)
continua somente leitura e não as recebe. Para o texto de livros, filmes, animes, séries e pessoas existe a
``anotar_no_item`` (``item_note_tools.py``), que também atualiza o campo do agente dono.
"""

from __future__ import annotations

MAX_READ = 20000


def _find(nota: str) -> dict:
    """Nota por id, caminho (``Pasta/Nota`` ou ``Pasta/Nota.md``) ou título/nome do arquivo."""
    from agents.kurisu.notes import tools, tools_links  # noqa: PLC0415 — evita custo no import do módulo
    ref = (nota or "").strip()
    if not ref:
        return {"status": "error", "message": "Faltou dizer qual nota. Use buscar_notas para achar o id."}
    got = tools.get_note(ref)
    if got.get("status") == "ok":
        return got
    found = tools_links.resolve_link(ref).get("note")
    if found:
        return tools.get_note(found["id"])
    return {"status": "error", "message": f"Não achei a nota '{ref}'. Use buscar_notas para ver as que existem."}


def _append(note: dict, texto: str) -> dict:
    """Acrescenta o texto ao fim da nota (origem ``hermes``), sem substituir nada."""
    from agents.kurisu.notes import tools  # noqa: PLC0415
    novo = note["body_md"].rstrip("\n") + "\n\n" + texto.strip("\n") + "\n"
    r = tools.update_note(note["id"], body_md=novo, base_hash=note["content_hash"], source="hermes")
    if r.get("status") == "conflict":
        return {"status": "error", "message": "A nota mudou enquanto eu escrevia. Tente de novo."}
    return r


def buscar_notas(consulta: str, limite: int = 8) -> dict:
    """Buscar nas notas do Caderno por texto (título e corpo; ignora acento e maiúsculas).

    Use para "o que eu anotei sobre X?", "tenho uma nota sobre Y?". Devolve os achados com um trecho; para o
    texto inteiro de um deles, chame ``ler_nota`` com o ``id``.

    Args:
        consulta: Palavras a procurar.
        limite: Quantas notas devolver (1 a 20).

    Returns:
        ``{"status": "ok", "items": [{"id", "title", "path", "snippet"}]}`` (lista vazia = nada achado).
    """
    from agents.kurisu.notes import tools  # noqa: PLC0415
    if not (consulta or "").strip():
        return {"status": "error", "message": "Faltou o que procurar."}
    r = tools.search_notes(consulta, limit=max(1, min(int(limite or 8), 20)))
    if r.get("status") != "ok":
        return r
    return {"status": "ok", "items": [{"id": i["note"]["id"], "title": i["note"]["title"], "path": i["note"]["path"],
                                       "snippet": i.get("snippet", "")} for i in r["items"]]}


def ler_nota(nota: str) -> dict:
    """Ler o texto de uma nota do Caderno.

    Args:
        nota: o ``id`` (de ``buscar_notas``), o caminho (``Pasta/Nota``) ou o nome/título da nota.

    Returns:
        ``{"status": "ok", "id", "title", "path", "tags", "text", "truncated"}``; o texto é cortado em 20 mil caracteres.
    """
    r = _find(nota)
    if r.get("status") != "ok":
        return r
    n = r["note"]
    text = n["body_md"]
    return {"status": "ok", "id": n["id"], "title": n["title"], "path": n["path"], "tags": n["tags"],
            "text": text[:MAX_READ], "truncated": len(text) > MAX_READ}


def criar_nota(titulo: str, texto: str = "", pasta: str = "") -> dict:
    """Criar uma nota nova no Caderno.

    Se já existe uma nota com esse nome na pasta, a nova ganha ``(2)`` — nunca sobrescreve. Pessoas podem ser citadas
    como ``@[Nome](komi:<id>)`` e outras notas como ``[[Nome da nota]]``.

    Args:
        titulo: Título (vira o nome do arquivo e o ``# Título`` da nota).
        texto: Conteúdo em Markdown (opcional; sem ele a nota nasce só com o título).
        pasta: Pasta, como ``Estudos/Cálculo`` (vazio = raiz). Pastas novas são criadas.

    Returns:
        ``{"status": "ok", "id", "title", "path"}`` ou ``{"status": "error", "message"}``.
    """
    from agents.kurisu.notes import tools  # noqa: PLC0415
    if not (titulo or "").strip():
        return {"status": "error", "message": "Faltou o título da nota."}
    corpo = (texto or "").strip()
    body = f"# {titulo.strip()}\n\n{corpo}\n" if corpo else None
    r = tools.create_note(title=titulo.strip(), folder=pasta or "", body=body, source="hermes")
    if r.get("status") != "ok":
        return r
    n = r["note"]
    return {"status": "ok", "id": n["id"], "title": n["title"], "path": n["path"]}


def anexar_na_nota(nota: str, texto: str) -> dict:
    """Acrescentar texto ao FIM de uma nota do Caderno (nunca substitui nem apaga o que já existe).

    Args:
        nota: o ``id`` (de ``buscar_notas``), o caminho ou o nome/título da nota.
        texto: O que acrescentar, em Markdown.

    Returns:
        ``{"status": "ok", "id", "title", "path"}`` ou ``{"status": "error", "message"}``.
    """
    if not (texto or "").strip():
        return {"status": "error", "message": "Faltou o texto a acrescentar."}
    r = _find(nota)
    if r.get("status") != "ok":
        return r
    w = _append(r["note"], texto)
    if w.get("status") != "ok":
        return w
    n = r["note"]
    return {"status": "ok", "id": n["id"], "title": n["title"], "path": n["path"]}


def anexar_na_nota_do_dia(texto: str, data: str = "") -> dict:
    """Acrescentar texto à nota do dia do Caderno (``Notas do dia/AAAA-MM-DD``); cria a nota do dia se ainda não existe.

    É o lugar de "anota aí", "lembrete rápido", "ideia do momento". Separada do diário da Violet.

    Args:
        texto: O que acrescentar, em Markdown (uma linha ou mais).
        data: AAAA-MM-DD (vazio = hoje, fuso de São Paulo).

    Returns:
        ``{"status": "ok", "id", "title", "path"}`` ou ``{"status": "error", "message"}``.
    """
    from agents.kurisu.notes import tools_links  # noqa: PLC0415
    if not (texto or "").strip():
        return {"status": "error", "message": "Faltou o texto a acrescentar."}
    d = tools_links.daily_note((data or "").strip() or None)
    if d.get("status") != "ok":
        return d
    w = _append(d["note"], texto)
    if w.get("status") != "ok":
        return w
    n = d["note"]
    return {"status": "ok", "id": n["id"], "title": n["title"], "path": n["path"]}


CADERNO_TOOLS = [buscar_notas, ler_nota, criar_nota, anexar_na_nota, anexar_na_nota_do_dia]
