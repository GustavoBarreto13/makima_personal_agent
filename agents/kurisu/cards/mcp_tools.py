"""Tools MCP dos flashcards (domínio ``/mcp/kurisu``): leitura (``CARDS_READ_TOOLS``) e escrita (``CARDS_WRITE_TOOLS``).

Devolvem texto limpo (com furigana legível), lista de mídias e o estado FSRS de cada card. Datas sempre em
``America/Sao_Paulo``. O tom é neutro: nada de sequências, cobrança ou comparação com o ideal.
Toda tool de escrita devolve como desfazer (``revision_id``, ``lote_id``, ``batch_id`` ou o estado anterior).

Usage:
    >>> from agents.kurisu.cards import mcp_tools
    >>> [f.__name__ for f in mcp_tools.CARDS_READ_TOOLS][:2]
    ['listar_decks_cards', 'inspecionar_notetype_cards']
"""

from __future__ import annotations

import functools
import time
import uuid
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import psycopg2.extras

from agents.kurisu.cards import improvements, media, schema as cards_schema, templates, tools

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
    try:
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
    except cards_schema.SchemaLockTimeout as exc:
        return {"status": "unavailable", "message": str(exc), "retry_after": exc.retry_after}
    return {"status": "ok", "total_cards": sum(by_queue.values()), "por_fila": by_queue, "vencem_hoje": due,
            "revisoes_hoje": done["hoje"], "revisoes_7_dias": done["semana"]}


# ── consultas de apoio à escrita ──────────────────────────────────────────────────────────────────────────────

def listar_tipos_cards() -> dict:
    """Listar os tipos de nota (id, nome, campos) para saber em qual formato criar cards.

    Returns:
        ``{"status": "ok", "notetypes": [...]}``.
    """
    result = tools.list_notetypes()
    if result["status"] != "ok":
        return result
    return {"status": "ok", "notetypes": [
        {"id": n["id"], "name": n["name"], "kind": n["kind"], "lang": n["lang"], "campos": [f["name"] for f in n["fields"]],
         "notas": n["note_count"]} for n in result["notetypes"]]}


def listar_melhorias_cards(status: str | None = None, limite: int = 20) -> dict:
    """Listar as propostas e melhorias da Kurisu (``proposed``, ``applied``, ``reverted`` ou ``rejected``).

    Args:
        status: Filtra por estado.
        limite: Quantas (1 a 100).

    Returns:
        ``{"status": "ok", "proposals": [...]}``.
    """
    return improvements.listar_propostas(status, limite)


def ler_melhoria_cards(batch_id: str) -> dict:
    """Ler o antes → depois de uma proposta ou melhoria.

    Args:
        batch_id: Identificador do lote.

    Returns:
        ``{"status": "ok", "proposal": {...}}`` ou erro.
    """
    return improvements.ler_proposta(batch_id)


# ── escrita (toda ação devolve como desfazer) ─────────────────────────────────────────────────────────────────

_MAX_BATCH = 100


def _create_deck_path(cur: Any, name: str, lang: str | None, batch_id: str | None = None) -> tuple[int, int | None]:
    """Garantir o baralho na transação de quem chama, registrando o Desfazer do que nasceu agora.

    Args:
        cur: Cursor aberto.
        name: Nome completo já validado.
        lang: Idioma dos baralhos criados.
        batch_id: Lote ao qual a revisão pertence (padrão: um lote próprio).

    Returns:
        ``(deck_id, revision_id)``; ``revision_id`` é ``None`` se tudo já existia.
    """
    parts = name.split("::")
    path = ["::".join(parts[:depth]) for depth in range(1, len(parts) + 1)]
    live_sql = "SELECT id FROM anki_decks WHERE name = ANY(%s) AND deleted_at IS NULL"
    cur.execute(live_sql, (path,))
    had = {r["id"] for r in cur.fetchall()}
    deck_id = tools._ensure_deck_path(cur, name, None, lang)  # noqa: SLF001
    cur.execute(live_sql, (path,))
    created = sorted({r["id"] for r in cur.fetchall()} - had)
    if not created:
        return deck_id, None
    cur.execute(
        "INSERT INTO anki_note_revisions (batch_id, actor, reason, before_json, after_json, status, applied_at)"
        " VALUES (COALESCE(%s::uuid, gen_random_uuid()), 'agent', 'deck_create', '{}', %s, 'applied', NOW())"
        " RETURNING id", (batch_id, psycopg2.extras.Json({"decks": created})))
    return deck_id, cur.fetchone()["id"]


@improvements.checked
@tools._reject_nul
def criar_deck_cards(nome: str, lang: str | None = None, descricao: str = "") -> dict:
    """Criar um baralho (``Pai::Filho``). Desfazer: ``desfazer_acao_cards(revision_id=...)``.

    Args:
        nome: Nome completo.
        lang: Idioma (``ja``, ``en``, ``pt``).
        descricao: Descrição em Markdown.

    Returns:
        ``{"status": "ok", "deck", "revision_id"}`` ou erro.
    """
    try:
        clean = tools._valid_deck_name(nome)  # noqa: SLF001
    except ValueError as exc:
        return tools._err(str(exc))  # noqa: SLF001
    with tools._cursor() as cur:  # noqa: SLF001
        cur.execute("SELECT 1 FROM anki_decks WHERE name = %s AND deleted_at IS NULL", (clean,))
        if cur.fetchone():
            return tools._err("Já existe um baralho com esse nome.")  # noqa: SLF001
        try:
            deck_id, revision_id = _create_deck_path(cur, clean, lang)
        except tools._Fail as fail:  # noqa: SLF001 (ancestral é um baralho filtrado; nada foi gravado)
            return tools._err(fail.message, fail.status)  # noqa: SLF001
        row = tools._update_row(cur, "anki_decks", deck_id, {"lang": lang, "description_md": descricao or ""})  # noqa: SLF001
        return {"status": "ok", "deck": tools._ser(row), "revision_id": revision_id}  # noqa: SLF001


def _audio_fields(notetype: dict, origem: str | None, destino: str | None) -> tuple[str, str]:
    """Campo falado e campo que recebe o áudio (padrão: o de ordenação e um campo com "audio" no nome)."""
    names = [f["name"] for f in notetype["fields"]]
    source = origem or names[min(notetype["sort_field_idx"], len(names) - 1)]
    target = destino or next((n for n in names if "audio" in n.lower() or "áudio" in n.lower()), source)
    if source not in names or target not in names:
        raise tools._Fail("O áudio cita um campo que este tipo de nota não tem.")  # noqa: SLF001
    return source, target


def _create(notetype_id: int, deck_id: int, cards: list, gerar_audio: bool, origem: str | None, destino: str | None,
            lang: str | None, voz: str | None, client_op_id: str | None, source_ref: dict | None = None) -> dict:
    """Criar uma ou várias notas numa só transação (tudo ou nada), registrando o Desfazer de cada uma."""
    for card in cards:
        if isinstance(card, dict) and card.get("campos") is not None:
            improvements._check_field_names(card["campos"])  # noqa: SLF001
    request = tools._fingerprint("mcp_create", notetype_id, deck_id, cards, gerar_audio, origem, destino, lang, voz,  # noqa: SLF001
                                 *([source_ref] if source_ref else []))
    op = tools._valid_op_id(client_op_id)  # noqa: SLF001

    def replay(cur: Any) -> dict | None:
        """Resposta já gravada para este ``client_op_id``."""
        if op is None or not tools._find_op(cur, op, request):  # noqa: SLF001
            return None
        cur.execute("SELECT id, note_id FROM anki_note_revisions WHERE batch_id = %s::uuid ORDER BY id", (op,))
        rows = cur.fetchall()
        return {"status": "ok", "duplicate": True, "lote_id": op, "avisos": [],
                "note_ids": [r["note_id"] for r in rows], "revision_ids": [r["id"] for r in rows]}

    with tools._cursor() as cur:  # noqa: SLF001
        found = replay(cur)
        if found:
            return found
        cur.execute("SELECT * FROM anki_notetypes WHERE id = %s AND deleted_at IS NULL", (notetype_id,))
        notetype = cur.fetchone()
        if not notetype:
            raise tools._Fail("Tipo de nota não encontrado.")  # noqa: SLF001
        cur.execute("SELECT lang FROM anki_decks WHERE id = %s AND deleted_at IS NULL", (deck_id,))
        deck = cur.fetchone()
        if not deck:
            raise tools._Fail("Baralho não encontrado.")  # noqa: SLF001

    # Áudio fora da transação: a internet pode demorar.
    prepared: list[tuple[dict, list, str]] = []
    avisos: list[str] = []
    names = {f["name"] for f in notetype["fields"]}
    deadline = time.monotonic() + improvements.TTS_BUDGET_SECONDS
    for position, card in enumerate(cards, 1):
        if not isinstance(card, dict) or set(card) - {"campos", "tags", "kurisu_notes"} or not isinstance(card.get("campos"), dict):
            raise tools._Fail(f"Card {position}: envie campos (e, se quiser, tags e kurisu_notes).")  # noqa: SLF001
        improvements._check_field_names(card["campos"])  # noqa: SLF001
        fields = dict(card["campos"])
        if gerar_audio and not set(fields) - names:
            source, target = _audio_fields(notetype, origem, destino)
            improvements._attach_audio(fields, names, {"origem": source, "destino": target, "lang": lang, "voz": voz},  # noqa: SLF001
                                       notetype["lang"] or deck["lang"], avisos, deadline)
        prepared.append((fields, card.get("tags") or [], str(card.get("kurisu_notes") or "")))

    lote = op or str(uuid.uuid4())
    note_ids, revision_ids = [], []
    with tools._cursor() as cur:  # noqa: SLF001
        found = replay(cur)
        if found:
            return found
        for position, (fields, tags, notes) in enumerate(prepared, 1):
            try:
                note_id = tools._create_note(cur, notetype_id, fields, deck_id, tags, None, source_ref, notes)  # noqa: SLF001
            except tools._Fail as fail:  # noqa: SLF001
                raise tools._Fail(f"Card {position}: {fail.message} Nenhum card foi criado.", fail.status) from fail  # noqa: SLF001
            media.sync_note_media(cur, note_id, fields)
            revision_ids.append(tools._log_note_action(  # noqa: SLF001
                cur, note_id, "note_create", {"note": None, "cards": []}, lote, request, "agent"))
            note_ids.append(note_id)
    return {"status": "ok", "duplicate": False, "lote_id": lote, "note_ids": note_ids, "revision_ids": revision_ids,
            "avisos": avisos}


@improvements.checked
@tools._reject_nul
def criar_card(notetype_id: int, deck_id: int, campos: dict, tags: list | None = None, kurisu_notes: str = "",
               gerar_audio: bool = False, campo_audio_origem: str | None = None, campo_audio_destino: str | None = None,
               lang: str | None = None, voz: str | None = None, client_op_id: str | None = None) -> dict:
    """Criar uma nota (e os cards dela), com áudio opcional. Desfazer: ``desfazer_acao_cards(revision_id=...)``.

    Args:
        notetype_id: Tipo de nota (veja ``listar_tipos_cards``).
        deck_id: Baralho.
        campos: ``{nome_do_campo: conteúdo}``.
        tags: Etiquetas.
        kurisu_notes: Explicação ou mnemônico em português.
        gerar_audio: ``True`` gera áudio neural e anexa ao campo de destino.
        campo_audio_origem: Campo falado (padrão: o principal).
        campo_audio_destino: Onde vai o áudio (padrão: campo com "audio" no nome).
        lang: ``ja``, ``en`` ou ``pt``.
        voz: Voz específica.
        client_op_id: UUID do pedido; repetir não cria de novo.

    Returns:
        ``{"status": "ok", "duplicate", "note", "revision_id", "avisos", "duplicatas"}`` ou erro.
    """
    try:
        result = _create(notetype_id, deck_id, [{"campos": campos, "tags": tags, "kurisu_notes": kurisu_notes}],
                         gerar_audio, campo_audio_origem, campo_audio_destino, lang, voz, client_op_id)
    except tools._Fail as fail:  # noqa: SLF001
        return tools._err(fail.message, fail.status)  # noqa: SLF001
    note_id = result["note_ids"][0]
    note = tools.get_note(note_id).get("note")
    same = tools.find_duplicates(notetype_id, note["fields"], note_id) if note else {}
    return {"status": "ok", "duplicate": result["duplicate"], "note": note, "revision_id": result["revision_ids"][0],
            "avisos": result["avisos"], "duplicatas": same.get("duplicates", [])}


@improvements.checked
@tools._reject_nul
def criar_cards_em_lote(notetype_id: int, deck_id: int, cards: list[dict], gerar_audio: bool = False,
                        campo_audio_origem: str | None = None, campo_audio_destino: str | None = None,
                        lang: str | None = None, voz: str | None = None, client_op_id: str | None = None) -> dict:
    """Criar até 100 notas de uma vez, tudo ou nada. Desfazer tudo: ``desfazer_acao_cards(lote_id=...)``.

    Args:
        notetype_id: Tipo de nota.
        deck_id: Baralho.
        cards: ``[{"campos": {...}, "tags": [...], "kurisu_notes": "..."}]``.
        gerar_audio: ``True`` gera áudio neural para cada card.
        campo_audio_origem: Campo falado.
        campo_audio_destino: Onde vai o áudio.
        lang: ``ja``, ``en`` ou ``pt``.
        voz: Voz específica.
        client_op_id: UUID do pedido; repetir não cria de novo.

    Returns:
        ``{"status": "ok", "duplicate", "lote_id", "note_ids", "revision_ids", "avisos"}`` ou erro.
    """
    if not isinstance(cards, list) or not 1 <= len(cards) <= _MAX_BATCH:
        return tools._err(f"Envie de 1 a {_MAX_BATCH} cards por lote.")  # noqa: SLF001
    try:
        return _create(notetype_id, deck_id, cards, gerar_audio, campo_audio_origem, campo_audio_destino, lang, voz,
                       client_op_id)
    except tools._Fail as fail:  # noqa: SLF001
        return tools._err(fail.message, fail.status)  # noqa: SLF001


@improvements.checked
def editar_card(card_id: int, campos: dict | None = None, tags: list | None = None, kurisu_notes: str | None = None,
                deck_id: int | None = None, client_op_id: str | None = None) -> dict:
    """Editar a nota de um card a pedido da pessoa (pode substituir conteúdo).

    Desfazer: ``desfazer_acao_cards(revision_id=...)``. Para só acrescentar, prefira ``melhorar_card``.

    Args:
        card_id: Card cuja nota será editada.
        campos: Campos a trocar.
        tags: Lista completa de etiquetas.
        kurisu_notes: Bloco ``Kurisu Notes`` novo.
        deck_id: Move os cards da nota.
        client_op_id: UUID do pedido.

    Returns:
        ``{"status": "ok", "note", "revision_id"}`` (``None`` se nada mudou), ``conflict`` ou erro.
    """
    if campos is not None and not all(isinstance(name, str) for name in campos):
        return tools._err("Os campos precisam ser um objeto nome → conteúdo.")  # noqa: SLF001
    card = tools.get_card(card_id)
    if card["status"] != "ok":
        return card
    return tools.update_note(card["card"]["note_id"], campos, tags, kurisu_notes, deck_id,
                             client_op_id=client_op_id, actor="agent")


@improvements.checked
def suspender_card(card_id: int, suspenso: bool = True) -> dict:
    """Suspender um card (sai da fila) ou reativar.

    Args:
        card_id: Card.
        suspenso: ``True`` suspende; ``False`` reativa.

    Returns:
        ``{"status": "ok", "card", "mudou", "desfazer"}``: ``desfazer`` traz os argumentos para voltar atrás
        chamando esta mesma tool (``None`` se o card já estava assim).
    """
    before = tools.get_card(card_id)
    if before["status"] != "ok":
        return before
    result = tools.suspend_card(card_id, bool(suspenso))
    if result["status"] != "ok":
        return result
    changed = before["card"]["queue"] != result["card"]["queue"]
    return {"status": "ok", "card": result["card"], "mudou": changed,
            "desfazer": {"card_id": card_id, "suspenso": not suspenso} if changed else None}


def _undo_deck(cur: Any, row: dict) -> dict:
    """Apagar (de forma recuperável) os baralhos que uma criação fez, se continuam vazios."""
    ids = row["after_json"]["decks"]
    result = {"status": "ok", "duplicate": row["status"] == "reverted", "revision_id": row["id"]}
    if result["duplicate"]:
        return result
    cur.execute("SELECT id FROM anki_decks WHERE id = ANY(%s) ORDER BY id FOR NO KEY UPDATE", (ids,))
    cur.execute("SELECT (SELECT COUNT(*) FROM anki_cards WHERE deleted_at IS NULL AND deck_id = ANY(%s))"
                " + (SELECT COUNT(*) FROM anki_decks WHERE deleted_at IS NULL AND parent_id = ANY(%s)"
                " AND NOT id = ANY(%s)) AS n", (ids, ids, ids))
    if cur.fetchone()["n"]:
        raise tools._Fail("O baralho já tem cards ou baralhos dentro; não é seguro desfazer.", "conflict")  # noqa: SLF001
    cur.execute("UPDATE anki_decks SET deleted_at = NOW(), updated_at = NOW() WHERE id = ANY(%s)", (ids,))
    cur.execute("UPDATE anki_note_revisions SET status = 'reverted', reverted_at = NOW() WHERE id = %s", (row["id"],))
    return result


def _undo_batch(cur: Any, lote: str) -> dict:
    """Desfazer todas as criações de um lote numa só transação."""
    sql_rows = "SELECT * FROM anki_note_revisions WHERE batch_id = %s::uuid AND reason = 'note_create' ORDER BY note_id"
    cur.execute(sql_rows, (lote,))
    note_ids = [r["note_id"] for r in cur.fetchall()]
    if not note_ids:
        raise tools._Fail("Lote não encontrado.", "not_found")  # noqa: SLF001
    cur.execute("SELECT id FROM anki_decks WHERE id IN (SELECT deck_id FROM anki_cards WHERE note_id = ANY(%s))"
                " ORDER BY id FOR SHARE", (note_ids,))
    for note_id in note_ids:
        tools._lock_note_cards(cur, note_id)  # noqa: SLF001
    cur.execute(sql_rows + " FOR UPDATE", (lote,))
    pending = [r for r in cur.fetchall() if r["status"] == "applied"]
    for row in pending:
        tools._revert_note_action(cur, row)  # noqa: SLF001
    return {"status": "ok", "duplicate": not pending, "lote_id": lote, "desfeitas": len(pending)}


@improvements.checked
def desfazer_acao_cards(revision_id: int | None = None, lote_id: str | None = None) -> dict:
    """Desfazer uma criação ou edição (``revision_id``) ou um lote de criação inteiro (``lote_id``).

    Só age se nada mudou depois (senão ``conflict``). Nada é apagado de verdade.

    Args:
        revision_id: Devolvido por ``criar_deck_cards``, ``criar_card`` ou ``editar_card``.
        lote_id: Devolvido por ``criar_cards_em_lote``.

    Returns:
        ``{"status": "ok", "duplicate", ...}``, ``conflict`` ou erro.
    """
    if (revision_id is None) == (lote_id is None):
        return tools._err("Informe revision_id ou lote_id (só um dos dois).")  # noqa: SLF001
    try:
        with tools._cursor() as cur:  # noqa: SLF001
            if lote_id is not None:
                return _undo_batch(cur, improvements._batch_uuid(lote_id))  # noqa: SLF001
            cur.execute("SELECT * FROM anki_note_revisions WHERE id = %s AND reason = 'deck_create' FOR UPDATE",
                        (revision_id,))
            deck_row = cur.fetchone()
            if deck_row:
                return _undo_deck(cur, deck_row)
    except tools._Fail as fail:  # noqa: SLF001
        return tools._err(fail.message, fail.status)  # noqa: SLF001
    return tools.undo_note_action(revision_id)


@improvements.checked
def aplicar_melhoria_deck(batch_id: str, aprovado: bool = False) -> dict:
    """Aplicar uma proposta SOMENTE depois que a pessoa aprovou o antes → depois.

    Grava em lote (notas ou templates de um tipo inteiro). Sem ``aprovado=True`` nada é gravado: a resposta traz
    o diff para mostrar. ``aprovado`` é uma declaração de quem chama: o servidor não consegue conferir se a
    pessoa realmente aprovou, então só envie ``True`` depois de mostrar o antes → depois e ouvir o "pode aplicar".
    Desfazer: ``desfazer_melhoria_deck(batch_id)``.

    Args:
        batch_id: Lote proposto.
        aprovado: ``True`` apenas com o "pode aplicar" explícito da pessoa.

    Returns:
        ``{"status": "ok", "duplicate", "proposal"}``, ``conflict`` ou erro.
    """
    if aprovado is not True:
        shown = improvements.ler_proposta(batch_id)
        if shown["status"] != "ok":
            return shown
        return {**tools._err("Mostre as mudanças e só aplique com a aprovação da pessoa (aprovado=True)."),  # noqa: SLF001
                "proposal": shown["proposal"]}
    return improvements.aplicar_melhoria_deck(batch_id)


# As tools de melhoria já nascem com o nome e a docstring do contrato MCP: só ganham um apelido aqui.
melhorar_card = improvements.melhorar_card
propor_melhoria_deck = improvements.propor_melhoria_deck
desfazer_melhoria_deck = improvements.desfazer_melhoria_deck
rejeitar_melhoria_deck = improvements.rejeitar_melhoria_deck
reabrir_melhoria_deck = improvements.reabrir_melhoria_deck
propor_edicao_template = improvements.propor_edicao_template

# Listas que o registry do MCP junta ao domínio ``kurisu``.
def sugerir_cards_da_nota(note_id: str, limite: int = 5) -> dict:
    """Propor flashcards a partir de uma nota do Caderno. NÃO grava nada.

    Mostre as sugestões à pessoa e só crie (``criar_cards_da_nota``) depois do "pode criar".

    Args:
        note_id: ID da nota do Caderno (veja ``buscar_notas``).
        limite: Quantos cards propor (1 a 10).

    Returns:
        ``{"status": "ok", "note_id", "note_title", "sugestoes": [{"frente", "verso"}]}`` ou erro.
    """
    from agents.kurisu.cards import bridges  # noqa: PLC0415 — bridges importa este módulo

    return bridges.sugerir_cards_da_nota(note_id, limite)


@improvements.checked
def criar_cards_da_nota(note_id: str, deck_id: int, cards: list[dict], aprovado: bool = False,
                        client_op_id: str | None = None) -> dict:
    """Criar os cards aprovados de uma nota do Caderno, guardando de qual nota vieram.

    Desfazer: ``desfazer_acao_cards(lote_id=...)``. Só envie ``aprovado=True`` com o "pode criar" da pessoa.

    Args:
        note_id: Nota de origem.
        deck_id: Baralho.
        cards: ``[{"frente": "...", "verso": "..."}]`` em texto puro (1 a 10).
        aprovado: ``True`` apenas depois da aprovação explícita.
        client_op_id: UUID do pedido; repetir não cria de novo.

    Returns:
        ``{"status": "ok", "duplicate", "lote_id", "note_ids", "revision_ids"}`` ou erro.
    """
    if aprovado is not True:
        return tools._err("Mostre as sugestões e só crie com a aprovação da pessoa (aprovado=True).")  # noqa: SLF001
    from agents.kurisu.cards import bridges  # noqa: PLC0415 — bridges importa este módulo

    return bridges.criar_cards_da_nota(note_id, deck_id, cards, client_op_id)


def _sem_excecao_de_schema(func: Any) -> Any:
    """Fazer a tool devolver ``unavailable`` (com ``retry_after``) se o schema estiver travado."""

    @functools.wraps(func)  # mantém nome, docstring e assinatura, que o MCP usa para descrever a tool
    def wrapper(*args: Any, **kwargs: Any) -> dict:
        try:
            return func(*args, **kwargs)
        except cards_schema.SchemaLockTimeout as exc:
            return {"status": "unavailable", "message": str(exc), "retry_after": exc.retry_after}

    return wrapper


CARDS_READ_TOOLS = [_sem_excecao_de_schema(f) for f in (
    sugerir_cards_da_nota, listar_decks_cards, inspecionar_notetype_cards, ler_deck_cards, buscar_cards, ler_card,
    listar_leeches_cards, estatisticas_cards, listar_tipos_cards, listar_melhorias_cards,
    ler_melhoria_cards)]
CARDS_WRITE_TOOLS = [_sem_excecao_de_schema(f) for f in (
    criar_cards_da_nota, criar_deck_cards, criar_card, criar_cards_em_lote, editar_card, suspender_card,
    desfazer_acao_cards, melhorar_card, propor_melhoria_deck, aplicar_melhoria_deck,
    desfazer_melhoria_deck, rejeitar_melhoria_deck, reabrir_melhoria_deck, propor_edicao_template)]
