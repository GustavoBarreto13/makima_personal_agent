"""Tools MCP de LEITURA dos flashcards (domínio ``/mcp/kurisu``): só consultam, nunca gravam.

Devolvem texto limpo (com furigana legível), lista de mídias e o estado FSRS de cada card. Datas sempre em
``America/Sao_Paulo``. O tom é neutro: nada de sequências, cobrança ou comparação com o ideal.

Usage:
    >>> from agents.kurisu.cards import mcp_tools
    >>> [f.__name__ for f in mcp_tools.CARDS_READ_TOOLS][:2]
    ['listar_decks_cards', 'inspecionar_notetype_cards']
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from agents.kurisu.cards import media, templates, tools

SP = ZoneInfo("America/Sao_Paulo")
_MAX_LIMIT = 50


def _sp(value: Any) -> str | None:
    """Instante em ISO no fuso de São Paulo (``None`` se vazio)."""
    return value.astimezone(SP).isoformat() if isinstance(value, datetime) else None


def _limit(value: int, default: int = 20) -> int:
    """Limita o tamanho da página (1 a 50)."""
    try:
        return max(1, min(int(value), _MAX_LIMIT))
    except (TypeError, ValueError):
        return default


def _media_files(cur: Any, rows: list[dict]) -> dict[int, list[dict]]:
    """Arquivos de mídia de cada nota (``anki_note_media`` + ``anki_media``) com metadados e URL autenticada.

    Referências dos campos que não têm arquivo no catálogo entram com ``available = False`` (e sem URL).
    """
    notes = {r["note_id"]: r["fields"] or {} for r in rows}
    linked = media.note_media_info(cur, notes)
    for note_id, fields in notes.items():
        have = {(m["field_name"], m["filename"]) for m in linked[note_id]}
        for field, found in templates.list_media_of_fields(fields).items():
            for name in [*found["audio"], *found["images"]]:
                if (field, name) not in have:
                    linked[note_id].append({"filename": name, "field_name": field, "mime_type": None, "size_bytes": None,
                                            "kind": None, "available": False, "url": None})
    return linked


def _card_view(row: dict, detail: bool = False, files: list[dict] | None = None, original_fields: bool = False) -> dict:
    """Visão de um card para o agente: texto limpo, mídias e estado FSRS."""
    fields = row["fields"] or {}
    view = {
        "card_id": row["id"], "note_id": row["note_id"], "deck_id": row["deck_id"], "deck": row.get("deck_name"),
        "template_ord": row["template_ord"], "queue": row["queue"], "tags": list(row.get("tags") or []),
        "texto": templates.clean_fields(fields), "midias_arquivos": files or [],
        "fsrs": {"estabilidade": row["stability"], "dificuldade": row["difficulty"], "intervalo_dias": row["interval_days"],
                 "reps": row["reps"], "lapses": row["lapses"], "vence_em": _sp(row["due_at"]),
                 "ultima_revisao": _sp(row["last_review_at"])},
    }
    if original_fields:
        view["campos"] = fields  # campos originais estruturados (HTML bruto), além do texto limpo
    if detail:
        view["campos_originais"] = fields
        view["midias"] = templates.list_media_of_fields(fields)
        view["kurisu_notes"] = row.get("kurisu_notes") or ""
        view["cloze"] = {n: templates.cloze_parts(str(v)) for n, v in fields.items() if "{{c" in str(v)}
    return view


_SELECT = """
    SELECT c.*, n.fields, n.tags, n.kurisu_notes, d.name AS deck_name
      FROM anki_cards c JOIN anki_notes n ON n.id = c.note_id JOIN anki_decks d ON d.id = c.deck_id
     WHERE c.deleted_at IS NULL AND n.deleted_at IS NULL
"""


def listar_decks_cards() -> dict:
    """Listar os baralhos de flashcards com contagens (cards, novos, em aprendizado e revisões de hoje).

    Returns:
        ``{"status": "ok", "decks": [...]}``.
    """
    result = tools.list_decks()
    if result["status"] != "ok":
        return result
    keep = ("id", "name", "parent_id", "lang", "card_count", "new_count", "learning_count", "review_due_count", "description_md")
    return {"status": "ok", "decks": [{k: d.get(k) for k in keep} for d in result["decks"]]}


def inspecionar_notetype_cards(notetype_id: int) -> dict:
    """Inspecionar um tipo de nota (campos, templates e CSS) para criar cards no formato certo.

    Args:
        notetype_id: ID do tipo de nota.

    Returns:
        ``{"status": "ok", "notetype": {...}}`` ou erro.
    """
    result = tools.get_notetype(notetype_id)
    if result["status"] != "ok":
        return result
    nt = result["notetype"]
    return {"status": "ok", "notetype": {"id": nt["id"], "name": nt["name"], "kind": nt["kind"], "lang": nt["lang"],
                                         "campos": [f["name"] for f in nt["fields"]], "templates": nt["templates"],
                                         "css": (nt["css"] or "")[:4000], "campo_de_ordenacao": nt["sort_field_idx"]}}


def ler_deck_cards(deck_id: int, limite: int = 20, deslocamento: int = 0) -> dict:
    """Ler os cards de um baralho (e subbaralhos) com texto limpo, furigana legível e estado FSRS.

    Args:
        deck_id: ID do baralho.
        limite: Quantos cards trazer (1 a 50).
        deslocamento: Quantos pular (paginação).

    Returns:
        ``{"status": "ok", "total", "cards": [...]}`` ou erro.
    """
    with tools._cursor() as cur:  # noqa: SLF001
        ids = tools._subtree_ids(cur, deck_id)  # noqa: SLF001
        if not ids:
            return tools._err("Baralho não encontrado.")  # noqa: SLF001
        cur.execute(_SELECT + " AND c.deck_id = ANY(%s)", (ids,))
        total = len(cur.fetchall())
        cur.execute(_SELECT + " AND c.deck_id = ANY(%s) ORDER BY c.id LIMIT %s OFFSET %s",
                    (ids, _limit(limite), max(0, int(deslocamento))))
        rows = cur.fetchall()
        files = _media_files(cur, rows)
        return {"status": "ok", "total": total, "cards": [_card_view(r, files=files[r["note_id"]], original_fields=True) for r in rows]}


@tools._reject_nul
def buscar_cards(consulta: str, deck_id: int | None = None, limite: int = 20) -> dict:
    """Buscar cards pelo texto (campos, etiquetas e Kurisu Notes), opcionalmente dentro de um baralho.

    Args:
        consulta: Texto a procurar.
        deck_id: Restringe a um baralho (e subbaralhos).
        limite: Quantos resultados (1 a 50).

    Returns:
        ``{"status": "ok", "cards": [...]}`` ou erro.
    """
    text = (consulta or "").strip()
    if not text:
        return tools._err("Informe o que buscar.")  # noqa: SLF001
    like = "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    with tools._cursor() as cur:  # noqa: SLF001
        query, params = _SELECT + " AND (n.search_text ILIKE %s OR array_to_string(n.tags, ' ') ILIKE %s)", [like, like]
        if deck_id is not None:
            query += " AND c.deck_id = ANY(%s)"
            params.append(tools._subtree_ids(cur, deck_id))  # noqa: SLF001
        cur.execute(query + " ORDER BY c.id LIMIT %s", [*params, _limit(limite)])
        rows = cur.fetchall()
        files = _media_files(cur, rows)
        return {"status": "ok", "cards": [_card_view(r, files=files[r["note_id"]]) for r in rows]}


def ler_card(card_id: int) -> dict:
    """Ler um card por inteiro: campos originais e limpos, mídias, cloze, Kurisu Notes e estado FSRS.

    Args:
        card_id: ID do card.

    Returns:
        ``{"status": "ok", "card": {...}}`` ou erro. ``midias_arquivos`` traz, por mídia: ``filename``, ``field_name``,
        ``mime_type``, ``size_bytes``, ``kind``, ``available`` e ``url`` (rota autenticada ``/api/kurisu/cards/media/...``).
    """
    with tools._cursor() as cur:  # noqa: SLF001
        cur.execute(_SELECT + " AND c.id = %s", (card_id,))
        row = cur.fetchone()
        files = _media_files(cur, [row]) if row else {}
    return ({"status": "ok", "card": _card_view(row, detail=True, files=files[row["note_id"]])} if row
            else tools._err("Card não encontrado."))  # noqa: SLF001


def listar_leeches_cards(limite: int = 20) -> dict:
    """Listar cards difíceis (leeches): marcados com a etiqueta ``leech`` ou com muitos esquecimentos.

    São candidatos a reformulação (por exemplo, dividir o card ou criar um mnemônico), não a cobrança.

    Args:
        limite: Quantos cards (1 a 50).

    Returns:
        ``{"status": "ok", "cards": [...]}``.
    """
    with tools._cursor() as cur:  # noqa: SLF001
        cur.execute(
            _SELECT + """ AND ('leech' = ANY(n.tags) OR c.lapses >= COALESCE(
                          (SELECT p.leech_threshold FROM anki_decks dd JOIN anki_deck_presets p ON p.id = dd.preset_id
                            WHERE dd.id = c.deck_id), 8))
                         ORDER BY c.lapses DESC, c.id LIMIT %s""", (_limit(limite),))
        rows = cur.fetchall()
        files = _media_files(cur, rows)
        return {"status": "ok", "cards": [_card_view(r, files=files[r["note_id"]]) for r in rows]}


def estatisticas_cards() -> dict:
    """Panorama neutro dos flashcards: totais por fila, vencimentos de hoje e revisões feitas (sem sequências).

    Returns:
        ``{"status": "ok", "total_cards", "por_fila", "vencem_hoje", "revisoes_hoje", "revisoes_7_dias"}``.
    """
    with tools._cursor() as cur:  # noqa: SLF001
        cur.execute("SELECT queue, COUNT(*) AS n FROM anki_cards WHERE deleted_at IS NULL GROUP BY queue")
        by_queue = {r["queue"]: r["n"] for r in cur.fetchall()}
        cur.execute(
            """
            SELECT COUNT(*) FILTER (WHERE (reviewed_at AT TIME ZONE 'America/Sao_Paulo')::date
                                          = (NOW() AT TIME ZONE 'America/Sao_Paulo')::date) AS hoje,
                   COUNT(*) FILTER (WHERE reviewed_at >= NOW() - INTERVAL '7 days') AS semana
              FROM anki_revlog WHERE undone_at IS NULL
            """)
        done = cur.fetchone()
        cur.execute(
            """SELECT COUNT(*) AS n FROM anki_cards WHERE deleted_at IS NULL AND queue IN ('review', 'learn', 'day_learn')
                  AND (due_at AT TIME ZONE 'America/Sao_Paulo')::date <= (NOW() AT TIME ZONE 'America/Sao_Paulo')::date""")
        due = cur.fetchone()["n"]
    return {"status": "ok", "total_cards": sum(by_queue.values()), "por_fila": by_queue, "vencem_hoje": due,
            "revisoes_hoje": done["hoje"], "revisoes_7_dias": done["semana"]}


# Lista que o registry do MCP junta ao domínio ``kurisu``: só funções de leitura.
CARDS_READ_TOOLS = [listar_decks_cards, inspecionar_notetype_cards, ler_deck_cards, buscar_cards, ler_card,
                    listar_leeches_cards, estatisticas_cards]
