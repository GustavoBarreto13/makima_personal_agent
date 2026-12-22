"""Melhoria híbrida segura dos flashcards (spec 089, T035): propor, aprovar e desfazer.

"Híbrida segura" quer dizer: a Kurisu só **acrescenta** ao que já existe (preenche campo vazio, anexa
áudio, soma etiquetas e escreve em ``Kurisu Notes``). Um card pedido na hora (:func:`melhorar_card`)
é gravado direto; mudança em lote ou de template/CSS vira uma **proposta** com o antes e o depois, que
só vale depois de aprovada. Tudo pode ser desfeito, sem tocar no ``guid`` nem no histórico de revisões.

Cada lote mora em ``anki_note_revisions`` (um ``batch_id``, uma linha por nota ou tipo de nota), com
``reason`` = ``melhoria_card`` | ``melhoria_deck`` | ``melhoria_template``.

Estados do lote::

    proposed ──aplicar──▶ applied ──desfazer──▶ reverted
       │  ▲                                        │
       │  └──────────────── reabrir ◀──────────────┤
       └──rejeitar──▶ rejected ────────────────────┘

Usage:
    >>> from agents.kurisu.cards import improvements
    >>> improvements.melhorar_card(7, kurisu_notes="Mnemônico: ...")  # doctest: +SKIP
"""

from __future__ import annotations

import functools
import html
import inspect
import re
import time
import uuid
from collections import Counter
from typing import Any, Mapping

import psycopg2.extras

from agents.kurisu.cards import media, templates, tools

# Tipo do lote a partir do ``reason`` gravado no banco.
_KINDS = {"melhoria_card": "card", "melhoria_deck": "deck", "melhoria_template": "template"}
_STATUSES = ("proposed", "applied", "reverted", "rejected")
# Teto de notas numa proposta: o bastante para um lote grande sem travar a tela.
MAX_ITEMS = 200
_MAX_FIELD = 200_000
_MAX_NOTES_TEXT = 100_000
_ITEM_KEYS = {"card_id", "note_id", "campos", "kurisu_notes", "tags", "audios"}
_AUDIO_KEYS = {"origem", "destino", "lang", "voz"}
_TEMPLATE_KEYS = {"ord", "name", "qfmt", "afmt"}
# Palavras que o Anki preenche sozinho num template (não são campos da nota).
_SPECIAL_REFS = {"FrontSide", "Tags", "Type", "Deck", "Subdeck", "Card", "CardFlag"}
# Tempo total para gerar áudios num pedido. Um lote grande não pode passar do tempo limite de quem chamou.
TTS_BUDGET_SECONDS = 45
# Trechos que executam código ou carregam outra página dentro do card.
_ACTIVE_RE = re.compile(
    r"<script\b.*?(?:</script\s*>|$)|<(?:iframe|object|embed|base|meta|link|form)\b[^>]*>"
    r"|(?<=[\s/\"'])on[a-z]+\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^\s>]+)"
    r"|(?:javascript|vbscript)\s*:[^\"'\s>]*|data\s*:\s*text/html|</style",
    re.IGNORECASE | re.DOTALL)
_PARAM_TYPES = {"int": int, "str": str, "bool": bool, "dict": dict, "list": list}


# ── entrada ──────────────────────────────────────────────────────────────────────────────────────────────────

def _is_id(value: Any) -> bool:
    """``True`` para um número inteiro que cabe num ``id`` do banco."""
    return isinstance(value, int) and not isinstance(value, bool) and -2**63 < value < 2**63


def checked(func: Any) -> Any:
    """Decorador das tools: argumento de tipo errado vira erro em português em vez de exceção.

    O protocolo MCP valida o primeiro nível, mas chamadas diretas e listas de objetos chegam como vierem.
    """
    signature = inspect.signature(func)

    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> dict:
        for name, value in signature.bind(*args, **kwargs).arguments.items():
            annotation = str(signature.parameters[name].annotation)
            if value is None and "None" in annotation:
                continue
            kind = _PARAM_TYPES.get(annotation.split("|")[0].split("[")[0].strip())
            if kind is int and not _is_id(value) or kind not in (None, int) and not isinstance(value, kind):
                return tools._err(f"Valor inválido em {name}.")  # noqa: SLF001
        return func(*args, **kwargs)

    return wrapper


def _check_field_names(fields: Any) -> None:
    """Os campos precisam ser um objeto com nomes de texto."""
    if not isinstance(fields, Mapping) or not all(isinstance(name, str) for name in fields):
        raise tools._Fail("Os campos precisam ser um objeto nome → conteúdo.")  # noqa: SLF001


# ── preparação de uma nota (o que muda) ──────────────────────────────────────────────────────────────────────

def _text(value: Any, limit: int, message: str) -> str:
    """Aceitar só texto dentro do limite."""
    if not isinstance(value, str) or len(value) > limit:
        raise tools._Fail(message)  # noqa: SLF001
    return value


def _check_item(item: Any) -> dict:
    """Conferir o formato de um pedido de melhoria (chave desconhecida é erro, nunca é ignorada)."""
    if not isinstance(item, Mapping):
        raise tools._Fail("Cada melhoria precisa ser um objeto.")  # noqa: SLF001
    unknown = sorted(str(key) for key in set(item) - _ITEM_KEYS)
    if unknown:
        raise tools._Fail(f"Chave(s) desconhecida(s) na melhoria: {', '.join(unknown)}.")  # noqa: SLF001
    if (item.get("card_id") is None) == (item.get("note_id") is None):
        raise tools._Fail("Cada melhoria precisa de card_id ou note_id (só um dos dois).")  # noqa: SLF001
    if not _is_id(item.get("card_id") if item.get("note_id") is None else item["note_id"]):
        raise tools._Fail("card_id e note_id precisam ser números.")  # noqa: SLF001
    if item.get("campos"):
        _check_field_names(item["campos"])
    return dict(item)


def _load_note(cur: Any, item: Mapping[str, Any]) -> dict:
    """Ler a nota do pedido, com o tipo dela e o idioma do baralho."""
    note_id = item.get("note_id")
    if note_id is None:
        cur.execute("SELECT note_id FROM anki_cards WHERE id = %s AND deleted_at IS NULL", (item["card_id"],))
        card = cur.fetchone()
        if not card:
            raise tools._Fail("Card não encontrado.")  # noqa: SLF001
        note_id = card["note_id"]
    cur.execute("SELECT * FROM anki_notes WHERE id = %s AND deleted_at IS NULL", (note_id,))
    note = cur.fetchone()
    if not note:
        raise tools._Fail("Nota não encontrada.")  # noqa: SLF001
    cur.execute("SELECT * FROM anki_notetypes WHERE id = %s", (note["notetype_id"],))
    notetype = cur.fetchone()
    cur.execute("SELECT d.id, d.lang FROM anki_cards c JOIN anki_decks d ON d.id = c.deck_id"
                " WHERE c.note_id = %s AND c.deleted_at IS NULL ORDER BY c.template_ord", (note_id,))
    decks = cur.fetchall()
    return {"note": note, "notetype": notetype, "deck_ids": [d["id"] for d in decks],
            "deck_lang": decks[0]["lang"] if decks else None}


def _attach_audio(fields: dict, names: set[str], audio: Any, lang_hint: str | None, avisos: list[str],
                  deadline: float) -> None:
    """Gerar o áudio de um campo e **anexar** a etiqueta no destino (nunca troca o que já está lá).

    Falha do serviço de voz vira aviso: o resto da melhoria continua valendo.
    """
    if not isinstance(audio, Mapping) or set(audio) - _AUDIO_KEYS:
        raise tools._Fail("Cada áudio precisa de origem e destino (opcionais: lang, voz).")  # noqa: SLF001
    origem, destino = audio.get("origem"), audio.get("destino")
    if any(audio.get(k) is not None and not isinstance(audio[k], str) for k in _AUDIO_KEYS):
        raise tools._Fail("Em cada áudio, origem, destino, lang e voz são textos.")  # noqa: SLF001
    if origem not in names or destino not in names:
        raise tools._Fail("O áudio cita um campo que este tipo de nota não tem.")  # noqa: SLF001
    current = str(fields.get(destino) or "")
    if "[sound:" in current:
        avisos.append(f"O campo {destino} já tem áudio; nada foi gerado para ele.")
        return
    spoken = templates.clean_text(str(fields.get(origem) or ""), keep_cloze=False)
    if not spoken:
        avisos.append(f"O campo {origem} não tem texto para virar áudio.")
        return
    if time.monotonic() >= deadline:
        avisos.append(f"Sem áudio para o campo {destino}: acabou o tempo deste pedido. Peça de novo só para esta nota.")
        return
    lang = audio.get("lang") or lang_hint or templates.detect_lang({origem: spoken}) or "en"
    result = media.generate_tts(spoken, lang, audio.get("voz"))
    if result["status"] != "ok":
        avisos.append(f"Sem áudio para o campo {destino}: {result['message']}")
        return
    fields[destino] = f"{current} {result['tag']}" if current else result["tag"]


def _plan(loaded: Mapping[str, Any], item: Mapping[str, Any], deadline: float) -> tuple[dict, list[str]]:
    """Calcular como a nota ficaria. Não grava a nota (só o áudio gerado vai para o catálogo de mídia)."""
    note, notetype = loaded["note"], loaded["notetype"]
    names = {f["name"] for f in notetype["fields"]}
    fields = dict(note["fields"])
    avisos: list[str] = []

    wanted = item.get("campos") or {}
    if not isinstance(wanted, Mapping):
        raise tools._Fail("Os campos precisam ser um objeto nome → conteúdo.")  # noqa: SLF001
    for name, value in wanted.items():
        if name not in names:
            raise tools._Fail(f"Campo inexistente neste tipo de nota: {name}.")  # noqa: SLF001
        value = _text(value, _MAX_FIELD, "Conteúdo de campo inválido ou grande demais.")
        if not tools._is_blank(str(fields.get(name) or "")):  # noqa: SLF001
            raise tools._Fail(f"O campo {name} já tem conteúdo; a melhoria só preenche campos vazios.")  # noqa: SLF001
        if not tools._is_blank(value):  # noqa: SLF001
            fields[name] = value

    audios = item.get("audios") or []
    if not isinstance(audios, (list, tuple)) or len(audios) > 10:
        raise tools._Fail("Os áudios precisam ser uma lista de até 10 itens.")  # noqa: SLF001
    for audio in audios:
        _attach_audio(fields, names, audio, notetype["lang"] or loaded["deck_lang"], avisos, deadline)

    notes = note["kurisu_notes"]
    extra = _text(item.get("kurisu_notes") or "", _MAX_NOTES_TEXT, "Kurisu Notes grande demais.").strip()
    if extra and extra not in notes:
        notes = f"{notes}\n\n{extra}" if notes else extra
    try:
        tags = tools._clean_tags([*note["tags"], *tools._clean_tags(item.get("tags"))])  # noqa: SLF001
        tools._check_cloze(notetype, fields)  # noqa: SLF001
    except ValueError as exc:
        raise tools._Fail(str(exc)) from exc  # noqa: SLF001
    return {"fields": fields, "kurisu_notes": notes, "tags": tags}, avisos


def _state(note: Mapping[str, Any]) -> dict:
    """O conteúdo que a melhoria pode mudar."""
    return {"fields": note["fields"], "kurisu_notes": note["kurisu_notes"], "tags": list(note["tags"])}


def _same_content(note: Mapping[str, Any], state: Mapping[str, Any]) -> bool:
    """``True`` se a nota está como ``state`` (a etiqueta ``leech``, posta pelo estudo, não conta)."""
    def relevant(tags: Any) -> list[str]:
        return [t for t in tags if t != tools.LEECH_TAG]

    return (note["fields"] == state["fields"] and note["kurisu_notes"] == state["kurisu_notes"]
            and relevant(note["tags"]) == relevant(state["tags"]))


def _keep_leech(current: Any, target: list[str]) -> list[str]:
    """Etiquetas de destino, mantendo o ``leech`` que o estudo tenha colocado nesse meio-tempo."""
    if tools.LEECH_TAG in current and tools.LEECH_TAG not in target:
        return [*target, tools.LEECH_TAG]
    return list(target)


def _media_links(cur: Any, note_id: int) -> list[list]:
    """Vínculos nota ↔ mídia como estão agora (para o Desfazer devolver exatamente estes)."""
    cur.execute("SELECT media_id, field_name FROM anki_note_media WHERE note_id = %s ORDER BY media_id, field_name",
                (note_id,))
    return [[r["media_id"], r["field_name"]] for r in cur.fetchall()]


def _link_new_media(cur: Any, note_id: int, old: Mapping[str, Any], new: Mapping[str, Any]) -> None:
    """Ligar só as mídias que passaram a ser citadas (os vínculos antigos ficam intocados)."""
    before = templates.list_media_of_fields(old)
    for field, found in templates.list_media_of_fields(new).items():
        had = before.get(field, {"audio": [], "images": []})
        names = [n for n in [*found["audio"], *found["images"]] if n not in [*had["audio"], *had["images"]]]
        if names:
            cur.execute("INSERT INTO anki_note_media (note_id, media_id, field_name)"
                        " SELECT %s, id, %s FROM anki_media WHERE filename = ANY(%s) ON CONFLICT DO NOTHING",
                        (note_id, field, names))


# ── aplicar e desfazer uma linha do lote ─────────────────────────────────────────────────────────────────────

def _apply_note(cur: Any, row: Mapping[str, Any]) -> None:
    """Gravar o ``after_json`` de uma nota, se ela ainda está como a proposta a viu."""
    note_id, before, after = row["note_id"], row["before_json"], row["after_json"]
    cur.execute("SELECT * FROM anki_notes WHERE id = %s AND deleted_at IS NULL", (note_id,))
    note = cur.fetchone()
    if not note or not _same_content(note, before):
        raise tools._Fail("Uma nota mudou depois da proposta; nada foi aplicado. Peça uma proposta nova.", "conflict")  # noqa: SLF001
    cur.execute("SELECT * FROM anki_notetypes WHERE id = %s", (note["notetype_id"],))
    notetype = cur.fetchone()
    had = {c["id"] for c in tools._note_cards(cur, note_id)}  # noqa: SLF001
    media_before = _media_links(cur, note_id)
    fields = after["fields"]
    derived = tools._derive(notetype, fields, after["kurisu_notes"])  # noqa: SLF001
    tools._update_row(cur, "anki_notes", note_id, {  # noqa: SLF001
        "fields": psycopg2.extras.Json(fields), "kurisu_notes": after["kurisu_notes"],
        "tags": _keep_leech(note["tags"], after["tags"]), **derived,
    })
    # Campo que passou de vazio a preenchido pode pedir um card novo (ex.: o sentido inverso).
    existing = tools._note_cards(cur, note_id)  # noqa: SLF001
    avisos = list(after.get("avisos", []))
    if existing:
        missing, deleted = tools._new_ords(cur, note_id, notetype, note["fields"], fields)  # noqa: SLF001
        if deleted:
            aviso = f"Um card de \"{note['sort_field']}\" foi apagado antes e continua apagado."
            if aviso not in avisos:
                avisos.append(aviso)
        if missing:
            tools._insert_cards(cur, note_id, existing[0]["deck_id"], missing)  # noqa: SLF001
    created = sorted({c["id"] for c in tools._note_cards(cur, note_id)} - had)  # noqa: SLF001
    _link_new_media(cur, note_id, note["fields"], fields)
    # O "antes" passa a ser o instante da aplicação: é para ele que o Desfazer volta.
    saved_before = {**before, "tags": list(note["tags"]), "sort_field": note["sort_field"], "checksum": note["checksum"],
                    "search_text": note["search_text"], "media": media_before}
    cur.execute("UPDATE anki_note_revisions SET before_json = %s, after_json = %s WHERE id = %s",
                (psycopg2.extras.Json(saved_before), psycopg2.extras.Json({**after, "cards_criados": created, "avisos": avisos}), row["id"]))


def _revert_note(cur: Any, row: Mapping[str, Any]) -> None:
    """Devolver a nota byte a byte ao que era, se ninguém mexeu nela depois."""
    note_id, before, after = row["note_id"], row["before_json"], row["after_json"]
    cur.execute("SELECT * FROM anki_notes WHERE id = %s AND deleted_at IS NULL", (note_id,))
    note = cur.fetchone()
    if not note or not _same_content(note, after):
        raise tools._Fail("Uma nota mudou depois da melhoria; nada foi desfeito.", "conflict")  # noqa: SLF001
    created = after.get("cards_criados") or []
    if created:
        cur.execute("SELECT 1 FROM anki_cards c WHERE c.id = ANY(%s) AND c.deleted_at IS NULL AND (c.reps > 0 OR EXISTS"
                    " (SELECT 1 FROM anki_revlog r WHERE r.card_id = c.id AND r.undone_at IS NULL))", (created,))
        if cur.fetchone():
            raise tools._Fail("Um card criado pela melhoria já foi estudado; nada foi desfeito.", "conflict")  # noqa: SLF001
        cur.execute("UPDATE anki_cards SET deleted_at = NOW(), updated_at = NOW()"
                    " WHERE id = ANY(%s) AND deleted_at IS NULL", (created,))
    tools._update_row(cur, "anki_notes", note_id, {  # noqa: SLF001
        "fields": psycopg2.extras.Json(before["fields"]), "kurisu_notes": before["kurisu_notes"],
        "tags": _keep_leech(note["tags"], before["tags"]), "sort_field": before["sort_field"],
        "checksum": before["checksum"], "search_text": before["search_text"],
    })
    cur.execute("DELETE FROM anki_note_media WHERE note_id = %s", (note_id,))
    for media_id, field in before["media"]:
        cur.execute("INSERT INTO anki_note_media (note_id, media_id, field_name) SELECT %s, id, %s FROM anki_media"
                    " WHERE id = %s", (note_id, field, media_id))


def _swap_template(cur: Any, row: Mapping[str, Any], expected: str, target: str) -> None:
    """Trocar templates/CSS de um tipo de nota, só se ele está como ``expected``."""
    old, new = row[expected], row[target]
    cur.execute("SELECT * FROM anki_notetypes WHERE id = %s AND deleted_at IS NULL FOR UPDATE", (row["notetype_id"],))
    current = cur.fetchone()
    if not current or current["templates"] != old["templates"] or current["css"] != old["css"]:
        raise tools._Fail("O tipo de nota mudou depois; nada foi alterado.", "conflict")  # noqa: SLF001
    tools._update_row(cur, "anki_notetypes", row["notetype_id"],  # noqa: SLF001
                      {"templates": psycopg2.extras.Json(new["templates"]), "css": new["css"]})


def _lock_rows(cur: Any, batch_id: str) -> list[dict]:
    """Travar as linhas do lote (dois pedidos iguais passam um de cada vez)."""
    cur.execute("SELECT * FROM anki_note_revisions WHERE batch_id = %s::uuid AND reason = ANY(%s) ORDER BY id FOR UPDATE",
                (batch_id, list(_KINDS)))
    rows = cur.fetchall()
    if not rows:
        raise tools._Fail("Proposta não encontrada.", "not_found")  # noqa: SLF001
    return rows


def _run(cur: Any, rows: list[dict], undo: bool) -> None:
    """Aplicar (ou desfazer) todas as linhas do lote numa só transação: tudo ou nada."""
    note_rows = sorted((r for r in rows if r["note_id"] is not None), key=lambda r: r["note_id"])
    if note_rows:
        ids = [r["note_id"] for r in note_rows]
        # Mesma ordem de travas do resto do módulo: baralhos, depois cada nota e seus cards por id.
        cur.execute("SELECT id FROM anki_decks WHERE id IN (SELECT deck_id FROM anki_cards WHERE note_id = ANY(%s))"
                    " ORDER BY id FOR SHARE", (ids,))
        for note_id in ids:
            tools._lock_note_cards(cur, note_id)  # noqa: SLF001
    for row in note_rows:
        (_revert_note if undo else _apply_note)(cur, row)
    for row in (r for r in rows if r["note_id"] is None):
        if undo:
            _swap_template(cur, row, "after_json", "before_json")
        else:
            _swap_template(cur, row, "before_json", "after_json")
    stamp = "reverted_at = NOW(), status = 'reverted'" if undo else "applied_at = NOW(), status = 'applied'"
    cur.execute(f"UPDATE anki_note_revisions SET {stamp} WHERE id = ANY(%s)", ([r["id"] for r in rows],))


# ── leitura das propostas ────────────────────────────────────────────────────────────────────────────────────

def _changes(before: Mapping[str, Any], after: Mapping[str, Any]) -> list[dict]:
    """O antes → depois de uma linha, só do que mudou."""
    out: list[dict] = []

    def add(campo: str, tipo: str, old: Any, new: Any) -> None:
        if old != new:
            out.append({"campo": campo, "tipo": tipo, "antes": old, "depois": new})

    if "templates" in before:
        new_by_ord = {t["ord"]: t for t in after["templates"]}
        for old in before["templates"]:
            new = new_by_ord.get(old["ord"], {})
            for key, label in (("name", "nome"), ("qfmt", "frente"), ("afmt", "verso")):
                add(f"{old.get('name')} · {label}", "template", old.get(key), new.get(key))
        add("CSS", "css", before["css"], after["css"])
        return out
    for name, value in after["fields"].items():
        add(name, "campo", before["fields"].get(name, ""), value)
    add("Kurisu Notes", "kurisu_notes", before["kurisu_notes"], after["kurisu_notes"])
    add("Etiquetas", "tags", before["tags"], after["tags"])
    return out


def _proposal(rows: list[dict], detail: bool = True) -> dict:
    """Montar a visão de um lote a partir das linhas dele (em ordem de ``id``)."""
    first = rows[0]
    meta = first["after_json"]
    out = {
        "batch_id": str(first["batch_id"]), "tipo": _KINDS[first["reason"]], "status": first["status"],
        "motivo": meta.get("motivo", ""), "deck_id": meta.get("deck_id"), "criada_em": tools._ser(first["created_at"]),  # noqa: SLF001
        "aplicada_em": tools._ser(first["applied_at"]), "desfeita_em": tools._ser(first["reverted_at"]) if first["status"] == "reverted" else None,  # noqa: SLF001
        "total_itens": len(rows),
        "avisos": [a for r in rows for a in r["after_json"].get("avisos", [])],
    }
    if detail:
        out["itens"] = [{"revision_id": r["id"], "note_id": r["note_id"], "notetype_id": r["notetype_id"],
                         "titulo": r["after_json"].get("titulo", ""),
                         "mudancas": _changes(r["before_json"], r["after_json"])} for r in rows]
    return out


def _read_batch(cur: Any, batch_id: str) -> dict:
    """Ler um lote já com a transação aberta."""
    cur.execute("SELECT * FROM anki_note_revisions WHERE batch_id = %s::uuid AND reason = ANY(%s) ORDER BY id",
                (batch_id, list(_KINDS)))
    rows = cur.fetchall()
    if not rows:
        raise tools._Fail("Proposta não encontrada.", "not_found")  # noqa: SLF001
    return _proposal(rows)


def _batch_uuid(value: Any) -> str:
    """Normalizar o ``batch_id`` recebido."""
    try:
        return str(uuid.UUID(str(value)))
    except ValueError:
        raise tools._Fail("O batch_id precisa ser um UUID válido.") from None  # noqa: SLF001


@checked
def listar_propostas(status: str | None = None, limite: int = 50) -> dict:
    """Listar os lotes de melhoria, do mais novo para o mais antigo (sem os itens).

    Args:
        status: ``proposed``, ``applied``, ``reverted``, ``rejected`` ou ``None`` para todos.
        limite: Quantos lotes (1 a 100).

    Returns:
        ``{"status": "ok", "proposals": [...]}`` ou erro.
    """
    if status is not None and status not in _STATUSES:
        return tools._err("Status inválido.")  # noqa: SLF001
    limite = max(1, min(int(limite), 100))
    with tools._cursor() as cur:  # noqa: SLF001
        cur.execute(
            "SELECT batch_id FROM anki_note_revisions WHERE reason = ANY(%s) AND (%s::text IS NULL OR status = %s)"
            " GROUP BY batch_id ORDER BY MAX(id) DESC LIMIT %s", (list(_KINDS), status, status, limite))
        ids = [r["batch_id"] for r in cur.fetchall()]
        if not ids:
            return {"status": "ok", "proposals": []}
        cur.execute("SELECT * FROM anki_note_revisions WHERE batch_id = ANY(%s::uuid[]) AND reason = ANY(%s) ORDER BY id",
                    ([str(i) for i in ids], list(_KINDS)))
        grouped: dict[Any, list[dict]] = {}
        for row in cur.fetchall():
            grouped.setdefault(row["batch_id"], []).append(row)
        return {"status": "ok", "proposals": [_proposal(grouped[i], detail=False) for i in ids]}


def ler_proposta(batch_id: str) -> dict:
    """Ler um lote com o antes → depois de cada item.

    Args:
        batch_id: Identificador do lote.

    Returns:
        ``{"status": "ok", "proposal": {...}}``, ``status="not_found"`` ou erro.
    """
    try:
        batch = _batch_uuid(batch_id)
        with tools._cursor() as cur:  # noqa: SLF001
            return {"status": "ok", "proposal": _read_batch(cur, batch)}
    except tools._Fail as fail:  # noqa: SLF001
        return tools._err(fail.message, fail.status)  # noqa: SLF001


# ── criar lotes ──────────────────────────────────────────────────────────────────────────────────────────────

def _insert_row(cur: Any, batch_id: str, reason: str, before: dict, after: dict,
                note_id: int | None = None, notetype_id: int | None = None) -> None:
    """Gravar uma linha ainda não aplicada do lote."""
    cur.execute(
        "INSERT INTO anki_note_revisions (batch_id, note_id, notetype_id, actor, reason, before_json, after_json, status)"
        " VALUES (%s::uuid, %s, %s, 'agent', %s, %s, %s, 'proposed')",
        (batch_id, note_id, notetype_id, reason, psycopg2.extras.Json(before), psycopg2.extras.Json(after)))


def _build(reason: str, items: list, motivo: str, client_op_id: str | None, request: str,
           deck_id: int | None, apply_now: bool) -> dict:
    """Preparar as notas (e o áudio) e gravar o lote; ``apply_now`` já aplica na mesma transação."""
    op = tools._valid_op_id(client_op_id)  # noqa: SLF001
    motivo = _text(motivo or "", 2000, "O motivo ficou grande demais.")
    # 1ª transação: só leitura. O áudio é gerado fora dela para não segurar o banco esperando a internet.
    with tools._cursor() as cur:  # noqa: SLF001
        if op is not None and tools._find_op(cur, op, request):  # noqa: SLF001
            return {"status": "ok", "duplicate": True, "proposal": _read_batch(cur, op)}
        allowed: set[int] = set()
        if deck_id is not None:
            allowed = set(tools._subtree_ids(cur, deck_id))  # noqa: SLF001
            if not allowed:
                raise tools._Fail("Baralho não encontrado.")  # noqa: SLF001
        loaded = []
        for item in items:
            found = _load_note(cur, item)
            if deck_id is not None and not allowed & set(found["deck_ids"]):
                raise tools._Fail("Há uma nota que não é desse baralho.")  # noqa: SLF001
            loaded.append(found)
    ids = [found["note"]["id"] for found in loaded]
    if len(set(ids)) != len(ids):
        raise tools._Fail("A mesma nota aparece mais de uma vez; junte as mudanças num item só.")  # noqa: SLF001

    planned: list[tuple[dict, dict, list[str]]] = []
    warnings: list[str] = []
    deadline = time.monotonic() + TTS_BUDGET_SECONDS
    for found, item in zip(loaded, items):
        after, avisos = _plan(found, item, deadline)
        if after != _state(found["note"]):
            planned.append((found["note"], after, avisos))
        else:
            warnings.extend(f"{found['note']['sort_field']}: {aviso}" for aviso in avisos)
    if not planned:
        raise tools._Fail(" ".join(["Nada a melhorar com esse pedido.", *warnings]))  # noqa: SLF001
    # Aviso de item que ficou de fora do lote não pode sumir: vai junto da primeira linha gravada.
    planned[0][2].extend(warnings)

    batch = op or str(uuid.uuid4())
    with tools._cursor() as cur:  # noqa: SLF001
        if op is not None and tools._find_op(cur, op, request):  # noqa: SLF001
            return {"status": "ok", "duplicate": True, "proposal": _read_batch(cur, op)}
        for note, after, avisos in planned:
            _insert_row(cur, batch, reason, _state(note),
                        {**after, "request": request, "motivo": motivo, "deck_id": deck_id, "avisos": avisos,
                         "titulo": note["sort_field"]}, note_id=note["id"])
        if apply_now:
            _run(cur, _lock_rows(cur, batch), undo=False)
        return {"status": "ok", "duplicate": False, "proposal": _read_batch(cur, batch)}


@checked
@tools._reject_nul  # noqa: SLF001
def melhorar_card(card_id: int, campos: dict | None = None, kurisu_notes: str = "", tags: list | None = None,
                  audios: list[dict] | None = None, motivo: str = "", client_op_id: str | None = None) -> dict:
    """Melhorar UM card que a pessoa pediu: grava direto, só acrescentando, e pode ser desfeito.

    Preenche apenas campos vazios, anexa áudio, soma etiquetas e acrescenta texto em ``Kurisu Notes``.
    Nunca apaga nem substitui o original. Para desfazer: ``desfazer_melhoria_deck(batch_id)``.

    Args:
        card_id: Card a melhorar.
        campos: ``{nome_do_campo: conteúdo}`` para campos que estão vazios.
        kurisu_notes: Explicação ou mnemônico em português (vai para o bloco separado).
        tags: Etiquetas a somar.
        audios: ``[{"origem": campo, "destino": campo, "lang": "ja"|"en"|"pt", "voz": opcional}]``.
        motivo: Frase curta dizendo por que melhorou.
        client_op_id: UUID do pedido; repetir não grava de novo.

    Returns:
        ``{"status": "ok", "duplicate", "batch_id", "note", "itens", "avisos"}``, ``conflict`` ou erro.
    """
    try:
        item = _check_item({"card_id": card_id, "campos": campos, "kurisu_notes": kurisu_notes, "tags": tags,
                            "audios": audios})
        request = tools._fingerprint("melhorar", item, motivo)  # noqa: SLF001
        result = _build("melhoria_card", [item], motivo, client_op_id, request, None, apply_now=True)
    except tools._Fail as fail:  # noqa: SLF001
        return tools._err(fail.message, fail.status)  # noqa: SLF001
    proposal = result["proposal"]
    note = tools.get_note(proposal["itens"][0]["note_id"])
    return {"status": "ok", "duplicate": result["duplicate"], "batch_id": proposal["batch_id"], "note": note.get("note"),
            "itens": proposal["itens"], "avisos": proposal["avisos"]}


@checked
@tools._reject_nul  # noqa: SLF001
def propor_melhoria_deck(deck_id: int, melhorias: list[dict], motivo: str = "", client_op_id: str | None = None) -> dict:
    """Montar uma PROPOSTA de melhoria em lote (nada muda nas notas até a pessoa aprovar).

    Args:
        deck_id: Baralho (inclui os filhos); todas as notas precisam ser dele.
        melhorias: Até 200 itens ``{"card_id" ou "note_id", "campos", "kurisu_notes", "tags", "audios"}``,
            com as mesmas regras de :func:`melhorar_card`.
        motivo: Frase curta sobre o lote.
        client_op_id: UUID do pedido; repetir não cria outra proposta.

    Returns:
        ``{"status": "ok", "duplicate", "proposal": {..., "itens": [{"mudancas": [antes/depois]}]}}`` ou erro.
    """
    try:
        if not isinstance(melhorias, (list, tuple)) or not 1 <= len(melhorias) <= MAX_ITEMS:
            raise tools._Fail(f"Envie de 1 a {MAX_ITEMS} melhorias por proposta.")  # noqa: SLF001
        items = [_check_item(item) for item in melhorias]
        request = tools._fingerprint("propor", deck_id, items, motivo)  # noqa: SLF001
        return _build("melhoria_deck", items, motivo, client_op_id, request, deck_id, apply_now=False)
    except tools._Fail as fail:  # noqa: SLF001
        return tools._err(fail.message, fail.status)  # noqa: SLF001


def _refs(template: Mapping[str, Any]) -> set[str]:
    """Nomes citados pela frente e pelo verso de um template."""
    text = f"{template.get('qfmt', '')} {template.get('afmt', '')}"
    return {token.strip().lstrip("#^/").split(":")[-1].strip() for token in tools._TEMPLATE_TOKEN_RE.findall(text)}  # noqa: SLF001


def _merge_templates(notetype: Mapping[str, Any], changes: Any) -> list[dict]:
    """Aplicar as mudanças sobre os templates atuais, sem criar nem remover nenhum (os cards não mudam)."""
    if not isinstance(changes, (list, tuple)):
        raise tools._Fail("Os templates precisam ser uma lista.")  # noqa: SLF001
    merged = {t["ord"]: dict(t) for t in notetype["templates"]}
    names = [f["name"] for f in notetype["fields"]]
    for change in changes:
        if (not isinstance(change, Mapping) or set(change) - _TEMPLATE_KEYS or not _is_id(change.get("ord"))
                or change["ord"] not in merged):
            raise tools._Fail("Cada template precisa do ord de um que já existe (chaves: ord, name, qfmt, afmt).")  # noqa: SLF001
        old = merged[change["ord"]]
        new = {**old, **{k: _text(change[k], _MAX_FIELD, "Template grande demais.") for k in change if k != "ord"}}
        if not str(new.get("qfmt", "")).strip():
            raise tools._Fail("Todo template precisa de frente (qfmt).")  # noqa: SLF001
        if notetype["kind"] == "cloze" and "cloze:" not in new["qfmt"]:
            raise tools._Fail("Template de lacuna precisa manter o {{cloze:Campo}} na frente.")  # noqa: SLF001
        unknown = sorted(_refs(new) - _refs(old) - set(names) - _SPECIAL_REFS)
        if unknown:
            raise tools._Fail(f"O template cita campo que não existe: {', '.join(unknown)}.")  # noqa: SLF001
        for side in ("qfmt", "afmt"):
            _refuse_new_code(old.get(side, ""), new.get(side, ""))
        # Campos preenchidos com um texto qualquer: se nem assim aparece algo, a frente está em branco.
        sample = "{{c1::x}}" if notetype["kind"] != "standard" else "x"
        try:
            shown = templates.render_card(new["qfmt"], new.get("afmt", ""), {n: sample for n in names})
        except templates.TemplateError as exc:
            raise tools._Fail(str(exc)) from exc  # noqa: SLF001
        if new["qfmt"] != old.get("qfmt") and not _has_something(shown):
            raise tools._Fail("Com essa mudança a frente do card ficaria em branco.")  # noqa: SLF001
        merged[change["ord"]] = new
    return [merged[t["ord"]] for t in notetype["templates"]]


def _refuse_new_code(old: str, new: str) -> None:
    """Recusar código que o template ainda não tinha.

    Decks importados costumam trazer JavaScript próprio: o que já existe, igual, continua permitido.
    """
    def active(text: str) -> Counter:
        return Counter(_ACTIVE_RE.findall(html.unescape(str(text))))

    if active(new) - active(old):
        raise tools._Fail("A melhoria não pode acrescentar ou alterar script, moldura ou evento no template.")  # noqa: SLF001


def _has_something(shown: Mapping[str, Any]) -> bool:
    """``True`` se a frente renderizada tem texto, imagem, áudio ou campo de digitar."""
    front = re.sub(r"<!--.*?-->", "", shown["front_html"], flags=re.DOTALL)
    return bool(templates.clean_text(front) or tools._MEDIA_RE.search(front) or shown["sounds_front"]  # noqa: SLF001
                or "data-anki-type" in front)


@checked
@tools._reject_nul  # noqa: SLF001
def propor_edicao_template(notetype_id: int, templates: list[dict] | None = None, css: str | None = None,
                           motivo: str = "", client_op_id: str | None = None) -> dict:
    """Propor mudança nos templates/CSS de um tipo de nota (só vale depois de aprovada).

    Args:
        notetype_id: Tipo de nota.
        templates: ``[{"ord", "name"?, "qfmt"?, "afmt"?}]`` só dos que mudam; não cria nem remove.
        css: CSS completo novo.
        motivo: Frase curta sobre a mudança.
        client_op_id: UUID do pedido; repetir não cria outra proposta.

    Returns:
        ``{"status": "ok", "duplicate", "proposal": {...}}`` ou erro.
    """
    # O parâmetro ``templates`` (nome do contrato MCP) esconde o módulo aqui dentro; só ele é usado.
    changes = templates
    try:
        op = tools._valid_op_id(client_op_id)  # noqa: SLF001
        motivo = _text(motivo or "", 2000, "O motivo ficou grande demais.")
        request = tools._fingerprint("template", notetype_id, changes, css, motivo)  # noqa: SLF001
        with tools._cursor() as cur:  # noqa: SLF001
            if op is not None and tools._find_op(cur, op, request):  # noqa: SLF001
                return {"status": "ok", "duplicate": True, "proposal": _read_batch(cur, op)}
            cur.execute("SELECT * FROM anki_notetypes WHERE id = %s AND deleted_at IS NULL", (notetype_id,))
            notetype = cur.fetchone()
            if not notetype:
                raise tools._Fail("Tipo de nota não encontrado.")  # noqa: SLF001
            before = {"templates": notetype["templates"], "css": notetype["css"]}
            if css is not None:
                _refuse_new_code(notetype["css"], css)
            after = {"templates": _merge_templates(notetype, changes or []),
                     "css": notetype["css"] if css is None else _text(css, _MAX_FIELD, "CSS grande demais.")}
            if after == before:
                raise tools._Fail("Nada a mudar nesse tipo de nota.")  # noqa: SLF001
            batch = op or str(uuid.uuid4())
            _insert_row(cur, batch, "melhoria_template", before,
                        {**after, "request": request, "motivo": motivo, "titulo": notetype["name"]},
                        notetype_id=notetype_id)
            return {"status": "ok", "duplicate": False, "proposal": _read_batch(cur, batch)}
    except tools._Fail as fail:  # noqa: SLF001
        return tools._err(fail.message, fail.status)  # noqa: SLF001


# ── mudar o estado de um lote ────────────────────────────────────────────────────────────────────────────────

# Para cada ação: (estado que já é o resultado → repetição), (estados de partida aceitos), mensagem de recusa.
_TRANSITIONS = {
    "aplicar": ("applied", ("proposed",), "Essa proposta foi desfeita ou rejeitada; reabra antes de aplicar."),
    "desfazer": ("reverted", ("applied",), "Essa proposta não está aplicada; não há o que desfazer."),
    "rejeitar": ("rejected", ("proposed",), "Só uma proposta pendente pode ser rejeitada."),
    "reabrir": ("proposed", ("rejected", "reverted"), "Essa proposta está aplicada; desfaça antes de reabrir."),
}


def _transition(batch_id: str, action: str) -> dict:
    """Mudar o estado de um lote com as linhas travadas."""
    done, accepted, refusal = _TRANSITIONS[action]
    try:
        batch = _batch_uuid(batch_id)
        with tools._cursor() as cur:  # noqa: SLF001
            rows = _lock_rows(cur, batch)
            current = rows[0]["status"]
            if current != done:
                if current not in accepted:
                    raise tools._Fail(refusal, "conflict")  # noqa: SLF001
                if action in ("aplicar", "desfazer"):
                    _run(cur, rows, undo=action == "desfazer")
                else:
                    # ``reverted_at`` fica: é ele que diz quais cards um Desfazer removeu (``_new_ords``).
                    cur.execute("UPDATE anki_note_revisions SET status = %s, applied_at = NULL"
                                " WHERE id = ANY(%s)", (done, [r["id"] for r in rows]))
            return {"status": "ok", "duplicate": current == done, "proposal": _read_batch(cur, batch)}
    except tools._Fail as fail:  # noqa: SLF001
        return tools._err(fail.message, fail.status)  # noqa: SLF001


def aplicar_melhoria_deck(batch_id: str) -> dict:
    """Aplicar uma proposta aprovada (tudo ou nada). Desfazer: :func:`desfazer_melhoria_deck`.

    Args:
        batch_id: Lote proposto.

    Returns:
        ``{"status": "ok", "duplicate", "proposal"}``, ``conflict`` se algo mudou depois, ou ``not_found``.
    """
    return _transition(batch_id, "aplicar")


def desfazer_melhoria_deck(batch_id: str) -> dict:
    """Desfazer um lote aplicado, devolvendo os mesmos bytes; ``guid`` e histórico de estudo não mudam.

    Args:
        batch_id: Lote aplicado (de :func:`melhorar_card` ou de uma proposta).

    Returns:
        ``{"status": "ok", "duplicate", "proposal"}``, ``conflict`` se algo mudou depois, ou ``not_found``.
    """
    return _transition(batch_id, "desfazer")


def rejeitar_melhoria_deck(batch_id: str) -> dict:
    """Recusar uma proposta pendente (dá para voltar atrás com :func:`reabrir_melhoria_deck`).

    Args:
        batch_id: Lote proposto.

    Returns:
        ``{"status": "ok", "duplicate", "proposal"}``, ``conflict`` ou ``not_found``.
    """
    return _transition(batch_id, "rejeitar")


def reabrir_melhoria_deck(batch_id: str) -> dict:
    """Voltar um lote rejeitado ou desfeito para "pendente" (nada é aplicado agora).

    Args:
        batch_id: Lote rejeitado ou desfeito.

    Returns:
        ``{"status": "ok", "duplicate", "proposal"}``, ``conflict`` ou ``not_found``.
    """
    return _transition(batch_id, "reabrir")
