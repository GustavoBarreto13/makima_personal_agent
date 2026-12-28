"""Caixa de entrada (spec 099): o que chegou de fora do app e ainda não tem lugar.

Um item é um link, um texto ou um arquivo guardado para decidir depois. Encaminhar cria o item no agente dono (nota,
tarefa ou gasto) ou abre o formulário dele (livro, filme, viagem…). Todo passo guarda o anterior, para o Desfazer.

Assunto de saúde (`private`) nunca mostra o título e só pode virar nota da pasta Privado ou refeição da Maomao.

Usage:
    from webapp.backend import inbox_store

    inbox_store.add(email, key, {"kind": "link", "url": "https://exemplo.com", "source": "exemplo.com"})
    inbox_store.send(email, key, "note", {"title": "Ler depois"})
    inbox_store.undo(email, key)
"""

from __future__ import annotations

import hashlib
import json
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from agents.db import get_conn, run_dml, run_select
from webapp.backend import capture_store
from webapp.backend.capture_store import CaptureError

_TRASH_DAYS = 30
_READY = False
_DDL = """
CREATE TABLE IF NOT EXISTS inbox_items (
    -- Igual ao Idempotency-Key do aparelho: um reenvio encontra a mesma linha.
    id            TEXT        PRIMARY KEY,
    email         TEXT        NOT NULL,
    kind          TEXT        NOT NULL CHECK (kind IN ('link', 'text', 'pdf', 'image', 'bank')),
    title         TEXT        NOT NULL DEFAULT '',
    url           TEXT,
    body          TEXT,
    -- Arquivo em kurisu_attachments.
    attachment_id TEXT,
    source        TEXT        NOT NULL DEFAULT '',
    -- Link normalizado ou sha256: é como um item repetido é reconhecido.
    fingerprint   TEXT        NOT NULL,
    -- Assunto de saúde: título protegido, e fora de busca, Chat, Hoje, widgets e avisos.
    private       BOOLEAN     NOT NULL DEFAULT FALSE,
    project_id    BIGINT,
    status        TEXT        NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'sent', 'archived', 'deleted')),
    sent_to       TEXT,
    sent_ref      TEXT,
    -- Retrato do item criado no agente: se mudou depois, o Desfazer pergunta antes de apagar.
    sent_snapshot JSONB,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    changed_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_inbox_items_email ON inbox_items (email, status, created_at DESC);
CREATE UNIQUE INDEX IF NOT EXISTS uq_inbox_items_open ON inbox_items (email, fingerprint) WHERE status = 'open';
"""

# Pasta do Caderno que nunca sai da Makima.
_PRIVATE_FOLDER = "Privado"
# Parâmetros que só dizem de onde veio o clique: o mesmo link com ou sem eles é o mesmo item.
_TRACKING = ("utm_", "fbclid", "gclid", "igshid", "igsh", "si", "ref", "ref_", "feature")
# Destinos que a Makima cria na hora, e o agente dono de cada um.
_CREATES = {"note": "kurisu", "task": "kaguya", "expense": "nami"}
# Destinos em que a pessoa termina no formulário do agente. A busca (`{q}`) vai no endereço quando a tela aceita.
_OPENS = {
    "book": "/frieren/compartilhar/{q}", "movie": "/akane/compartilhar/{q}", "series": "/mai/compartilhar/{q}",
    "anime": "/marin/compartilhar/{q}", "game": "/futaba/compartilhar/{q}", "place": "/yato", "card": "/kurisu/cards/novo",
    "meal": "/maomao?registrar=1",
}
DESTINATIONS = (*_CREATES, *_OPENS)
_PRIVATE_DESTINATIONS = {"note", "meal"}


def ensure_table() -> None:
    """Criar a tabela uma vez por processo (o primeiro deploy não depende do setup de schemas)"""
    global _READY
    if _READY:
        return
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(_DDL)
    _READY = True


def normalize_url(url: str) -> str:
    """Reduzir o link ao que o identifica: sem rastreio, sem fragmento e sem barra no fim.

    Example:
        >>> normalize_url("https://www.Exemplo.com/a/?utm_source=x&id=2#topo")
        'https://exemplo.com/a?id=2'
    """
    parts = urlsplit(url.strip())
    query = [(k, v) for k, v in parse_qsl(parts.query) if not k.lower().startswith("utm_") and k.lower() not in _TRACKING]
    host = (parts.hostname or "").removeprefix("www.").removeprefix("m.")
    return urlunsplit(("https", host, parts.path.rstrip("/"), urlencode(query), ""))


def _fingerprint(data: dict) -> str:
    """Impressão do conteúdo, para achar o repetido"""
    if data.get("attachment_id"):
        rows = run_select("SELECT sha256 FROM kurisu_attachments WHERE id = %(id)s", {"id": data["attachment_id"]})
        if not rows:
            raise CaptureError("O arquivo não chegou inteiro. Tente guardar de novo.")
        return rows[0]["sha256"]
    if data.get("url"):
        return normalize_url(data["url"])
    text = str(data.get("body") or "").strip()
    if not text:
        raise CaptureError("Não há nada para guardar.")
    return hashlib.sha256(text.encode()).hexdigest()


def _looks_health(*texts: Any) -> bool:
    """Conferir no servidor também: um item de saúde nunca fica aberto por falha do aparelho"""
    from webapp.backend.hub_search import is_health  # noqa: PLC0415

    return is_health(" ".join(str(t) for t in texts if t))


def _item(row: dict) -> dict:
    """Item no formato da tela. O de saúde não leva título, texto nem link"""
    private = row["private"]
    return {
        "id": row["id"], "kind": row["kind"], "title": "Item protegido" if private else row["title"],
        "url": None if private else row["url"], "text": None if private else (row["body"] or "")[:300],
        "attachment_id": row["attachment_id"], "source": "" if private else row["source"], "private": private,
        "project_id": row["project_id"], "status": row["status"], "sent_to": row["sent_to"],
        "created_at": row["created_at"] if isinstance(row["created_at"], str) else row["created_at"].isoformat(),
    }


def _row(email: str, item_id: str) -> dict:
    """Buscar o item desta pessoa; o de outra conta é como se não existisse"""
    ensure_table()
    rows = run_select("SELECT * FROM inbox_items WHERE id = %(id)s AND email = %(email)s", {"id": item_id, "email": email})
    if not rows:
        raise CaptureError("Este item não está mais na caixa.", 404)
    return rows[0]


def detail(email: str, item_id: str) -> dict:
    """Devolver um item inteiro. É o único lugar em que o de saúde mostra o conteúdo: a pessoa o abriu de propósito"""
    row = _row(email, item_id)
    return {**_item(row), "title": row["title"], "url": row["url"], "text": row["body"], "source": row["source"]}


def listing(email: str, status: str = "open", before: str | None = None, limit: int = 30) -> dict:
    """Listar os itens, do mais novo para o mais antigo.

    Args:
        email: Dono da caixa.
        status: `open`, `sent` ou `archived`.
        before: `created_at` do último já mostrado.
        limit: Quantos devolver.
    """
    ensure_table()
    rows = run_select(
        "SELECT * FROM inbox_items WHERE email = %(email)s AND status = %(status)s "
        "AND (%(before)s::timestamptz IS NULL OR created_at < %(before)s::timestamptz) ORDER BY created_at DESC LIMIT %(n)s",
        {"email": email, "status": status, "before": before, "n": limit + 1})
    return {"items": [_item(r) for r in rows[:limit]], "has_more": len(rows) > limit}


def add(email: str, item_id: str, data: dict) -> tuple[dict, bool]:
    """Guardar um item uma única vez.

    Args:
        email: Dono da caixa.
        item_id: `Idempotency-Key` do aparelho.
        data: `kind`, `title`, `url`, `body`, `attachment_id`, `source`, `private` e `project_id`.

    Returns:
        O item e se ele é novo. `False` = já havia um igual aberto, e é ele que volta.

    Raises:
        CaptureError: Conteúdo vazio, link inválido ou id usado por outra conta.
    """
    ensure_table()
    run_dml("DELETE FROM inbox_items WHERE status = 'deleted' AND changed_at < NOW() - make_interval(days => %(d)s)", {"d": _TRASH_DAYS})
    if data.get("url") and urlsplit(data["url"]).scheme not in ("http", "https"):
        raise CaptureError("Este link não é de uma página da internet.")
    params = {
        "id": item_id, "email": email, "kind": data["kind"], "title": str(data.get("title") or "").strip()[:200], "url": data.get("url"),
        "body": data.get("body"), "attachment_id": data.get("attachment_id"), "source": str(data.get("source") or "")[:100],
        "fingerprint": _fingerprint(data), "project_id": data.get("project_id"),
        "private": bool(data.get("private")) or _looks_health(data.get("title"), data.get("body")),
    }
    columns = ", ".join(params)
    # Dois conflitos possíveis: o mesmo envio repetido (id) e o mesmo conteúdo já aberto (fingerprint).
    fresh = run_dml(f"INSERT INTO inbox_items ({columns}) VALUES ({', '.join(f'%({c})s' for c in params)}) ON CONFLICT DO NOTHING", params)
    rows = run_select("SELECT * FROM inbox_items WHERE email = %(email)s AND (id = %(id)s OR (fingerprint = %(fingerprint)s AND status = 'open')) "
                      "ORDER BY id = %(id)s DESC LIMIT 1", params)
    if not rows:
        raise CaptureError("Este envio já foi usado. Tente guardar de novo.", 409)
    return _item(rows[0]), bool(fresh)


def edit(email: str, item_id: str, changes: dict) -> dict:
    """Trocar título, projeto ou a marca de saúde, devolvendo `previous` para o Desfazer"""
    row = _row(email, item_id)
    allowed = {k: v for k, v in changes.items() if k in ("title", "project_id", "private")}
    if allowed:
        run_dml(f"UPDATE inbox_items SET {', '.join(f'{k} = %({k})s' for k in allowed)}, changed_at = NOW() WHERE id = %(id)s",
                {**allowed, "id": item_id})
    # O título de antes de um item de saúde não volta na resposta: ele é protegido.
    previous = {k: row[k] for k in allowed if not (row["private"] and k == "title")}
    return {**_item(_row(email, item_id)), "previous": previous}


def _move(item_id: str, status: str, old: str) -> bool:
    """Trocar a situação só se ela ainda for `old`: dois toques seguidos valem por um"""
    return bool(run_dml("UPDATE inbox_items SET status = %(new)s, changed_at = NOW() WHERE id = %(id)s AND status = %(old)s",
                        {"id": item_id, "new": status, "old": old}))


def put_away(email: str, item_id: str, status: str) -> dict:
    """Arquivar (`archived`) ou apagar (`deleted`). Repetir não muda nada"""
    row = _row(email, item_id)
    if row["status"] == "sent":
        raise CaptureError("Este item já foi encaminhado.", 409)
    _move(item_id, status, row["status"])
    return _item(_row(email, item_id))


def _note_body(row: dict) -> str:
    """Conteúdo do item como texto de nota: link, texto ou a citação do arquivo"""
    parts = [row["url"] or "", (row["body"] or "").strip()]
    if row["attachment_id"]:
        found = run_select("SELECT path FROM kurisu_attachments WHERE id = %(id)s", {"id": row["attachment_id"]})
        if found:
            parts.append(f"![[{found[0]['path']}]]")
    return "\n\n".join(p for p in parts if p)


def _slug(text: str) -> str:
    """Texto do endereço de busca: sem acento e só com letras, números e hífen"""
    import re  # noqa: PLC0415
    import unicodedata  # noqa: PLC0415

    plain = unicodedata.normalize("NFD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:80]


def send(email: str, item_id: str, to: str, fields: dict) -> dict:
    """Encaminhar um item ao agente dono.

    Args:
        email: Dono da caixa.
        item_id: Item a encaminhar.
        to: Um de `DESTINATIONS`.
        fields: Campos já revistos pela pessoa (título, data, valor…); o que falta vem do item.

    Returns:
        `{ref, href}`. `ref` vazio = a pessoa termina no formulário aberto por `href`.

    Raises:
        CaptureError: 400 para destino proibido (saúde) ou recusa do agente; 409 se já foi encaminhado.
    """
    row = _row(email, item_id)
    if row["private"] and to not in _PRIVATE_DESTINATIONS:
        raise CaptureError("Assunto de saúde só pode ir para a pasta Privado ou para a Maomao.")
    if not _move(item_id, "sent", "open"):
        raise CaptureError("Este item já foi encaminhado.", 409)
    try:
        ref, snapshot, href = _deliver(row, to, fields)
    except Exception:
        # O agente recusou: nada foi criado, então o item volta para a caixa.
        _move(item_id, "open", "sent")
        raise
    run_dml("UPDATE inbox_items SET sent_to = %(to)s, sent_ref = %(ref)s, sent_snapshot = %(snap)s::jsonb WHERE id = %(id)s",
            {"id": item_id, "to": to, "ref": ref, "snap": json.dumps(snapshot) if snapshot is not None else None})
    return {"ref": ref, "href": href}


def _deliver(row: dict, to: str, fields: dict) -> tuple[str | None, dict | None, str]:
    """Criar o item no agente, ou montar o endereço do formulário dele"""
    title = str(fields.get("title") or row["title"] or "").strip()
    if to in _OPENS:
        slug = _slug(str(fields.get("search") or title))
        href = _OPENS[to].format(q=slug)
        return None, None, href.removesuffix("/compartilhar/") if not slug else href
    if to == "note":
        from agents.kurisu.notes.tools import create_note  # noqa: PLC0415

        name = title or "Guardado"
        folder = _PRIVATE_FOLDER if row["private"] else str(fields.get("folder") or "")
        note = capture_store._checked(create_note(title=name, folder=folder, body=f"# {name}\n\n{_note_body(row)}\n"))["note"]
        ref = str(note["id"])
    else:
        # A tarefa leva o link na descrição, para não perder de onde veio.
        ref = capture_store._create_item(to, {"project_id": row["project_id"], **fields, "title": title or row["url"] or ""}, None)
        if to == "task" and row["url"]:
            from agents.kaguya.tools_tasks import update_task  # noqa: PLC0415

            capture_store._checked(update_task(int(ref), description=row["url"]))
    return ref, capture_store._snapshot(to, ref), capture_store._HREF[to].format(id=ref)


def undo(email: str, item_id: str, force: bool = False) -> dict:
    """Voltar o item para a caixa, desfazendo também o que foi criado no agente.

    Raises:
        CaptureError: 409 se o item do agente mudou depois, ou se já há outro igual aberto na caixa.
    """
    row = _row(email, item_id)
    if row["status"] == "open":
        return _item(row)
    same = run_select("SELECT 1 FROM inbox_items WHERE email = %(e)s AND fingerprint = %(f)s AND status = 'open'",
                      {"e": email, "f": row["fingerprint"]})
    if same:
        raise CaptureError("Já existe um item igual na caixa.", 409)
    if row["status"] == "sent" and row["sent_ref"]:
        now = capture_store._snapshot(row["sent_to"], row["sent_ref"])
        if now is not None:
            if now != row["sent_snapshot"] and not force:
                raise CaptureError({"message": "O item mudou depois de encaminhado.", "current": {"title": now.get("title") or now.get("name")}}, 409)
            capture_store._remove_item(row["sent_to"], row["sent_ref"])
    run_dml("UPDATE inbox_items SET status = 'open', sent_to = NULL, sent_ref = NULL, sent_snapshot = NULL, changed_at = NOW() WHERE id = %(id)s",
            {"id": item_id})
    return _item(_row(email, item_id))
