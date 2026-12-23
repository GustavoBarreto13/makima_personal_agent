"""Notas ligadas a itens dos agentes (spec 080, fatia 3): a nota da Kurisu é a fonte do texto de resenhas, sessões,
marcações e anotações; o campo do agente é um ESPELHO sincronizado nos dois sentidos.

Cada agente que participa traz uma *ponte* (``agents/<agente>/notes_bridge.py``) com:

- ``AGENT``, ``TYPE``, ``FOLDER`` (``"Livros"``) — quem é, que tipo de item e em que pasta nascem as notas;
- ``snapshot(cur, entity_id) -> dict | None`` — o estado do item hoje: ``{"title", "review", "quotes": [Quote],
  "sessions": [(AAAA-MM-DD, texto)], "notes"}`` (``None`` se o item não existe);
- ``apply(cur, entity_id, parsed, explicit) -> list[str]`` — grava no agente o que a nota diz (``ParsedItemNote``),
  devolvendo mensagens de aviso (o que foi pulado e por quê). **Nunca apaga** (FR-022).

Regras (``contracts/note-format.md``):

- **nota → agente** roda dentro de ``tools.update_note`` (mesma transação, num SAVEPOINT: se o agente falhar, a nota
  é gravada assim mesmo e o erro vai para ``kurisu_entity_sync_log``). Idempotente: só grava o que mudou.
  Seção ausente na nota = nada acontece no agente; seção vazia só limpa o campo quando o pedido é explícito
  (``write_section``), nunca numa edição geral do texto.
- **agente → nota** é ``push`` (best-effort, depois que o agente gravou): reescreve só as seções afetadas, nunca
  apaga texto da nota e nunca dispara o caminho contrário (as duas direções gravam por funções internas).
- Conflito (editei a seção em dois lugares): nada é sobrescrito; fica uma cópia ``Título (conflito …)``.

Usage:
    >>> from agents.kurisu.notes import entities
    >>> entities.write_section("frieren", "book", book_id, "resenha", "Gostei muito.", base_hash=sha256(""))
"""

from __future__ import annotations

import hashlib
import importlib
import logging
from datetime import datetime
from typing import Any

from agents.kurisu.notes import journal, paths, rules, sections, tools as T

logger = logging.getLogger(__name__)

# (agente, tipo) → módulo da ponte. Importado sob demanda: cada agente é opcional.
BRIDGES = {
    ("frieren", "book"): "agents.frieren.notes_bridge",
    ("marin", "anime"): "agents.marin.notes_bridge",
    ("mai", "series"): "agents.mai.notes_bridge",
    ("akane", "movie"): "agents.akane.notes_bridge",
    ("komi", "person"): "agents.komi.notes_bridge",
    ("futaba", "game"): "agents.futaba.notes_bridge",
}

SECTION_KEYS = {"resenha": "resenha", "sessao": "sessoes", "anotacoes": "anotacoes"}
_KEEP_LOG = 10


def _bridge(agent: str, entity_type: str):
    """Carregar o módulo da ponte do agente/tipo (None se não houver ponte)"""
    name = BRIDGES.get((agent, entity_type))
    return importlib.import_module(name) if name else None


def _sha(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def _note_year(row: dict) -> int:
    """Ano da nota (fuso de São Paulo), usado para ler as datas das sessões"""
    created = row.get("created_at")
    return created.astimezone(rules.SP).year if isinstance(created, datetime) else rules.now_utc().astimezone(rules.SP).year


def _log(cur, note_id: str, agent: str, entity_id: str, direction: str, ok: bool, message: str = "") -> None:
    """Grava uma linha no log de sincronização nota ↔ agente (direção e sucesso)."""
    cur.execute(
        "INSERT INTO kurisu_entity_sync_log (note_id, agent, entity_id, direction, ok, message) VALUES (%s, %s, %s, %s, %s, %s)",
        (note_id, agent, entity_id, direction, ok, message[:500]),
    )
    # Mantém apenas as últimas _KEEP_LOG entradas por nota para não inflar o histórico de sync
    cur.execute(
        "DELETE FROM kurisu_entity_sync_log WHERE note_id = %s AND id NOT IN "
        "(SELECT id FROM kurisu_entity_sync_log WHERE note_id = %s ORDER BY id DESC LIMIT %s)",
        (note_id, note_id, _KEEP_LOG),
    )


def _link_of_note(cur, note_id: str) -> dict | None:
    """Buscar o vínculo de uma nota com um item de agente"""
    cur.execute("SELECT * FROM kurisu_note_entities WHERE note_id = %s", (note_id,))
    return cur.fetchone()


def _link_of_item(cur, agent: str, entity_type: str, entity_id: str) -> dict | None:
    """Buscar o vínculo de um item de agente com a sua nota"""
    cur.execute("SELECT * FROM kurisu_note_entities WHERE agent = %s AND entity_type = %s AND entity_id = %s",
                (agent, entity_type, str(entity_id)))
    return cur.fetchone()


def _has_content(snap: dict, bridge=None) -> bool:
    """Há texto a pôr numa nota nova? A ponte pode refinar (``has_content``): por exemplo, a Akane só empurra quando
    há anotação ou review — importar o diário do Letterboxd sem texto não cria uma nota por filme."""
    custom = getattr(bridge, "has_content", None)
    if custom:
        return bool(custom(snap))
    return bool((snap.get("review") or "").strip() or snap.get("quotes") or snap.get("sessions") or (snap.get("notes") or "").strip())


def _card_flag(bridge, key: str) -> bool | None:
    """``True`` se a ponte guarda essa seção como cartão (``CARD_KEYS``; a Komi, nas anotações); senão o padrão da chave."""
    return True if bridge is not None and key in getattr(bridge, "CARD_KEYS", ()) else None


def _generated(bridge, snap: dict) -> dict[str, str]:
    """Cartões gerados pelo agente (só de ida: ``GENERATED_CARDS = {chave: campo do snapshot}``), com texto. A nota os
    mostra e o agente os reescreve a cada push; o que se edita neles na nota não volta ao agente."""
    mapping = getattr(bridge, "GENERATED_CARDS", None) or {}
    return {key: str(snap.get(field)).strip() for key, field in mapping.items() if str(snap.get(field) or "").strip()}


def _render(bridge, entity_id: str, snap: dict) -> str:
    """Texto de uma nota de item recém-criada a partir do que o agente guarda (usado ao criar e ao ler sem nota)."""
    md = _render_base(bridge, entity_id, snap)
    for key, text in _generated(bridge, snap).items():
        md = sections.replace_section(md, key, text, card=True)
    return md


def _render_base(bridge, entity_id: str, snap: dict) -> str:
    """Renderiza o texto inicial de uma nota de item a partir do snapshot do agente."""
    return sections.render_new_note(
        snap["title"], bridge.AGENT, bridge.TYPE, str(entity_id), review=snap.get("review") or "", quotes=snap.get("quotes") or None,
        sessions=snap.get("sessions") or None, notes=snap.get("notes"),
        with_notes_section=bool(getattr(bridge, "WITH_NOTES_SECTION", False)),
        with_review=bool(getattr(bridge, "WITH_REVIEW_SECTION", True)),
        card_keys=tuple(getattr(bridge, "CARD_KEYS", ())),
    )


def _lock_item(cur, agent: str, entity_type: str, entity_id: str) -> None:
    """Serializa a criação da nota do mesmo item (duas abas escrevendo a primeira resenha ao mesmo tempo)."""
    cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"kurisu_entity:{agent}:{entity_type}:{entity_id}",))


def _create(cur, bridge, entity_id: str, snap: dict, source: str) -> str:
    """Criar a nota do item (``Livros/<Título>.md``) já com o que o agente guarda hoje, e ligá-la."""
    body = _render(bridge, entity_id, snap)
    wanted = paths.join_path(bridge.FOLDER, paths.with_md(paths.safe_filename(snap["title"] or "Sem título")))
    path = paths.unique_path(T._taken(cur, wanted), wanted)  # noqa: SLF001
    note_id = T._insert_note(cur, path, body, source, rules.now_utc(), follow_title=False)  # noqa: SLF001
    cur.execute("INSERT INTO kurisu_note_entities (note_id, agent, entity_type, entity_id) VALUES (%s, %s, %s, %s)",
                (note_id, bridge.AGENT, bridge.TYPE, str(entity_id)))
    _log(cur, note_id, bridge.AGENT, str(entity_id), "agent_to_note", True, "Nota criada a partir do que o agente já guardava.")
    return note_id


def _note_for(cur, bridge, entity_id: str, *, create: bool, source: str = "agent") -> tuple[str | None, dict | None]:
    """``(note_id, snapshot)`` do item; cria a nota se ``create`` (e houver o que pôr nela ou for pedido)."""
    link = _link_of_item(cur, bridge.AGENT, bridge.TYPE, entity_id)
    snap = bridge.snapshot(cur, str(entity_id))
    if snap is None:
        return None, None
    if link:                         # nota na lixeira: o vínculo espera, nada é criado por cima
        return link["note_id"], snap
    if not create:
        return None, snap
    # Double-check após o advisory lock: outra transação pode ter criado a nota enquanto esperávamos
    _lock_item(cur, bridge.AGENT, bridge.TYPE, str(entity_id))
    link = _link_of_item(cur, bridge.AGENT, bridge.TYPE, entity_id)
    if link:
        return link["note_id"], snap
    return _create(cur, bridge, str(entity_id), snap, source), snap


# ── leitura ──────────────────────────────────────────────────────────────────────────────────────────────────


def get_item_note(agent: str, entity_type: str, entity_id: str) -> dict:
    """A nota ligada ao item (``{"note": {...} | None}``). Não cria nada."""
    bridge = _bridge(agent, entity_type)
    if not bridge:
        return T._err("Esse tipo de item ainda não tem nota no Caderno.")  # noqa: SLF001
    with T._cursor() as cur:  # noqa: SLF001
        link = _link_of_item(cur, agent, entity_type, entity_id)
        if not link:
            return {"status": "ok", "note": None}
        row = T._fetch(cur, link["note_id"])  # noqa: SLF001
        return {"status": "ok", "note": T._full_by_id(cur, link["note_id"]) if row else None}  # noqa: SLF001


def _entity_payload(cur, note_id: str) -> dict | None:
    """Monta o que o agente precisa da nota: vínculo, texto e título."""
    link = _link_of_note(cur, note_id)
    if not link:
        return None
    bridge = _bridge(link["agent"], link["entity_type"])
    snap = bridge.snapshot(cur, link["entity_id"]) if bridge else None
    cur.execute("SELECT direction, ok, message, created_at FROM kurisu_entity_sync_log WHERE note_id = %s ORDER BY id DESC LIMIT 1", (note_id,))
    last = cur.fetchone()
    return {
        "agent": link["agent"], "type": link["entity_type"], "id": link["entity_id"],
        "title": snap["title"] if snap else None, "exists": snap is not None,
        "last_sync": None if not last else {"direction": last["direction"], "ok": last["ok"], "message": last["message"],
                                            "at": last["created_at"].isoformat()},
    }


def get_entity_of_note(note_id: str) -> dict:
    """Faixa do item na nota: a que item ela pertence, o título dele hoje e o último erro de sincronização."""
    with T._cursor() as cur:  # noqa: SLF001
        return {"status": "ok", "entity": _entity_payload(cur, note_id)}


def link_note_to_item(note_id: str, agent: str, entity_type: str, entity_id: str, source: str = "web", undo: bool = False) -> dict:
    """Ligar uma nota já existente (criada à mão) a um item de agente, sem duplicar a nota nem apagar o texto atual."""
    bridge = _bridge(agent, entity_type)
    if not bridge:
        return T._err("Esse tipo de item ainda não pode ser ligado a uma nota.")  # noqa: SLF001
    entity_id = str(entity_id).strip()
    if not entity_id:
        return T._err("Faltou o identificador do item.")  # noqa: SLF001
    source = T._clean_source(source)  # noqa: SLF001
    with T._cursor() as cur:  # noqa: SLF001
        rec = journal.Recorder(cur, notes=[note_id]) if undo else None
        _lock_item(cur, agent, entity_type, entity_id)
        row = T._fetch(cur, note_id, lock=True)  # noqa: SLF001
        if not row:
            return T._err("Nota não encontrada.")  # noqa: SLF001
        # Idempotente: se a nota já estiver ligada a este mesmo item, retorna sucesso sem duplicar
        existing_note = _link_of_note(cur, note_id)
        if existing_note:
            if (existing_note["agent"], existing_note["entity_type"], existing_note["entity_id"]) == (agent, entity_type, entity_id):
                same = {"status": "ok", "note": T._full_by_id(cur, note_id), "entity": _entity_payload(cur, note_id)}  # noqa: SLF001
                return {**same, "undo_id": None} if undo else same
            return T._err("Esta nota já está ligada a outro item.")  # noqa: SLF001
        existing_item = _link_of_item(cur, agent, entity_type, entity_id)
        if existing_item:
            return T._err("Esse item já tem uma nota ligada no Caderno.")  # noqa: SLF001
        snap = bridge.snapshot(cur, entity_id)
        if snap is None:
            return T._err("Item não encontrado.")  # noqa: SLF001
        cur.execute(
            "INSERT INTO kurisu_note_entities (note_id, agent, entity_type, entity_id) VALUES (%s, %s, %s, %s)",
            (note_id, agent, entity_type, entity_id),
        )
        # Desliga follow_title para o caminho da nota não mudar quando o título do item for editado
        cur.execute("UPDATE kurisu_notes SET follow_title = FALSE WHERE id = %s", (note_id,))
        body = sections.set_entity_frontmatter(row["body_md"], agent, entity_type, entity_id)
        # Se a nota manual já tem resenha/anotações preenchidas, preserva o que o usuário escreveu (não sobrescreve).
        snap_for_link = dict(snap)
        if (sections.get_section_text(body, "resenha") or "").strip():
            snap_for_link["review"] = ""
        if not getattr(bridge, "merge_notes", None) and (sections.get_section_text(body, "anotacoes") or "").strip():
            snap_for_link["notes"] = None
        body = _merge_snapshot(body, snap_for_link, bridge)
        if body != row["body_md"]:
            # Atualiza via _snapshot + _index (sem chamar update_note) para não disparar note_to_agent (anti-eco)
            now = rules.now_utc()
            version_id = T._snapshot(cur, row, source, now, force=undo)  # noqa: SLF001
            T._index(cur, note_id, body, source, now)  # noqa: SLF001
            if rec:
                rec.text(note_id, version_id, body)
        sync_note_to_agent(cur, note_id, body)
        _log(cur, note_id, agent, entity_id, "agent_to_note", True, "Nota ligada manualmente ao item.")
        if rec:
            rec.extra("entity", {"note_id": note_id, "agent": agent, "entity_type": entity_type, "entity_id": entity_id, "link": False})
        out = {"status": "ok", "note": T._full_by_id(cur, note_id), "entity": _entity_payload(cur, note_id)}  # noqa: SLF001
        return T._with_undo(out, rec, "entity_link", f"Ligar “{row['title']}” a um item")  # noqa: SLF001


def item_mentions(agent: str, entity_type: str, entity_id: str, limit: int = 50) -> dict:
    """Notas do Caderno que citam o item (por ``/ref`` ou por ``[[link]]`` para a nota do item), fora a própria nota."""
    if not _bridge(agent, entity_type):
        return T._err("Esse tipo de item ainda não tem menções no Caderno.")  # noqa: SLF001
    entity_id = str(entity_id).strip()
    with T._cursor() as cur:  # noqa: SLF001
        own = _link_of_item(cur, agent, entity_type, entity_id)
        own_id = own["note_id"] if own else None
        cur.execute(
            """SELECT n.id, n.path, n.folder, n.title, n.preview, n.updated_at, r.label AS context
                 FROM kurisu_note_refs r
                 JOIN kurisu_notes n ON n.id = r.note_id
                WHERE r.agent = %s AND r.entity_type = %s AND r.entity_id = %s
                  AND n.deleted_at IS NULL
                  AND (%s IS NULL OR n.id <> %s)
                ORDER BY n.updated_at DESC
                LIMIT %s""",
            (agent, entity_type, entity_id, own_id, own_id, limit),
        )
        # Combina menções explícitas (/ref) e wikilinks ([[nota do item]]) deduplicando por note_id
        found: dict[str, dict] = {}
        for r in cur.fetchall():
            found[r["id"]] = {
                "id": r["id"], "path": r["path"], "folder": r["folder"], "title": r["title"],
                "preview": r["preview"], "context": r["context"] or "", "updated_at": r["updated_at"].isoformat(),
            }
        if own_id:
            cur.execute(
                """SELECT n.id, n.path, n.folder, n.title, n.preview, n.updated_at, l.context
                     FROM kurisu_note_links l
                     JOIN kurisu_notes n ON n.id = l.source_id
                    WHERE l.target_id = %s
                      AND n.deleted_at IS NULL
                      AND n.id <> %s
                    ORDER BY n.updated_at DESC
                    LIMIT %s""",
                (own_id, own_id, limit),
            )
            for r in cur.fetchall():
                if r["id"] not in found:
                    found[r["id"]] = {
                        "id": r["id"], "path": r["path"], "folder": r["folder"], "title": r["title"],
                        "preview": r["preview"], "context": r["context"] or "", "updated_at": r["updated_at"].isoformat(),
                    }
        items = sorted(found.values(), key=lambda x: x["updated_at"], reverse=True)[:limit]
        return {"status": "ok", "items": items}


def read_item_text(agent: str, entity_type: str, entity_id: str, section: str, date: str | None = None) -> dict:
    """Texto de uma seção da nota do item (``resenha``, ``sessao`` com ``date``, ``anotacoes``) + o hash dele."""
    key = SECTION_KEYS.get(section)
    if not key:
        return T._err("Seção desconhecida.")  # noqa: SLF001
    got = get_item_note(agent, entity_type, entity_id)
    if got["status"] != "ok":
        return got
    note = got["note"]
    if not note:
        # Sem nota ainda: mostra o que o agente já guarda (a nota nasce desse mesmo texto no primeiro save), para o
        # campo não aparecer vazio num livro que já tem resenha — e o hash bate com o da nota recém-criada.
        text = _agent_section_text(agent, entity_type, entity_id, key, date)
        return {"status": "ok", "note_id": None, "text": text, "hash": _sha(text)}
    year = datetime.fromisoformat(note["created_at"]).astimezone(rules.SP).year if note.get("created_at") else rules.now_utc().year
    text = _read_section(note["body_md"], key, date, year)
    return {"status": "ok", "note_id": note["id"], "text": text, "hash": _sha(text)}


def _agent_section_text(agent: str, entity_type: str, entity_id: str, key: str, date: str | None) -> str:
    """Texto da seção como a nota o teria se fosse criada agora a partir do que o agente guarda (sem criar nada)."""
    bridge = _bridge(agent, entity_type)
    if not bridge:
        return ""
    try:
        with T._cursor() as cur:  # noqa: SLF001
            snap = bridge.snapshot(cur, str(entity_id))
    except Exception:  # noqa: BLE001 — só leitura de cortesia; sem ela o campo abre vazio
        return ""
    if not snap:
        return ""
    return _read_section(_render(bridge, entity_id, snap), key, date, rules.now_utc().year)


def _read_section(body: str, key: str, date: str | None, year: int) -> str:
    """Ler o texto de uma seção da nota; para sessões, só a da data pedida"""
    if key == "sessoes":
        parsed = sections.parse_item_note(body, year)
        return "\n\n".join(s.text for s in parsed.sessions if s.date == date and s.text)
    return sections.get_section_text(body, key) or ""


# ── agente → nota ────────────────────────────────────────────────────────────────────────────────────────────


def push(agent: str, entity_type: str, entity_id: str, source: str = "agent") -> dict:
    """Refletir na nota o que o agente guarda hoje (resenha, sessões, marcações). Best-effort: o agente já gravou,
    então uma falha aqui só vira registro de erro. Cria a nota na primeira vez que há texto. Nunca apaga texto da nota."""
    bridge = _bridge(agent, entity_type)
    if not bridge:
        return {"status": "ok", "skipped": True}
    try:
        with T._cursor() as cur:  # noqa: SLF001
            link = _link_of_item(cur, agent, entity_type, entity_id)
            snap = bridge.snapshot(cur, str(entity_id))
            if snap is None:
                return {"status": "ok", "skipped": True}
            if not link:
                if not _has_content(snap, bridge):
                    return {"status": "ok", "skipped": True}
                note_id, _ = _note_for(cur, bridge, str(entity_id), create=True, source=source)
                return {"status": "ok", "note_id": note_id, "created": True}
            note_id = link["note_id"]
            row = T._fetch(cur, note_id, lock=True)  # noqa: SLF001
            if not row:
                return {"status": "ok", "skipped": True}
            body = _merge_snapshot(row["body_md"], snap, bridge)
            if body == row["body_md"]:
                return {"status": "ok", "note_id": note_id, "changed": False}
            # Atualiza via _snapshot + _index (sem chamar update_note) para não disparar note_to_agent (anti-eco)
            now = rules.now_utc()
            T._snapshot(cur, row, source, now)  # noqa: SLF001
            T._index(cur, note_id, body, source, now)  # noqa: SLF001
            _log(cur, note_id, agent, str(entity_id), "agent_to_note", True)
            return {"status": "ok", "note_id": note_id, "changed": True}
    except Exception as exc:  # noqa: BLE001 — a gravação do agente já aconteceu; a nota se acerta no próximo push
        logger.warning("Caderno: não consegui refletir %s/%s na nota.", agent, entity_id, exc_info=True)
        return {"status": "error", "message": str(exc)}


def _merge_snapshot(body: str, snap: dict, bridge=None) -> str:
    """Pôr na nota o que o agente tem, sem apagar nada que a nota tem a mais."""
    if (snap.get("review") or "").strip():
        body = sections.replace_section(body, "resenha", snap["review"].strip())
    if snap.get("quotes"):
        body = sections.replace_section(body, "marcacoes", sections.render_quotes(snap["quotes"]))
    sess = snap.get("sessions") or []
    for entry in sess:
        iso, text, place = sections._unpack_session(entry)  # noqa: SLF001 — place = rótulo da sessão (local, episódio…)
        if (text or "").strip():
            body = sections.set_session(body, iso, text.strip(), place=place, sole=sum(1 for x in sess if x[0] == iso) == 1)
    merge = getattr(bridge, "merge_notes", None)
    if merge:                        # a ponte guarda uma LISTA nas Anotações (Komi): acrescenta o que falta, preserva o resto
        current = sections.get_section_text(body, "anotacoes") or ""
        merged = merge(current, snap)
        if merged != current:
            body = sections.replace_section(body, "anotacoes", merged, card=_card_flag(bridge, "anotacoes"))
    elif (snap.get("notes") or "").strip():
        body = sections.replace_section(body, "anotacoes", snap["notes"].strip(), card=_card_flag(bridge, "anotacoes"))
    generated = _generated(bridge, snap)
    for key, field in (getattr(bridge, "GENERATED_CARDS", None) or {}).items():
        if key in generated:
            body = sections.replace_section(body, key, generated[key], card=True)
        elif snap.get(field) is not None:       # o agente ficou sem nada (apagou os contatos): o cartão some, não fica velho
            body = sections.remove_card(body, key)
    return body


def rewrite_section(agent: str, entity_type: str, entity_id: str, key: str, fn, source: str = "agent") -> dict:
    """Reescrever uma seção da nota do item com ``fn(texto_atual) -> texto_novo`` (ex.: tirar a linha de uma anotação
    apagada no agente). Best-effort e sem criar nota; não dispara o sentido contrário (anti-eco)."""
    try:
        with T._cursor() as cur:  # noqa: SLF001
            link = _link_of_item(cur, agent, entity_type, entity_id)
            row = T._fetch(cur, link["note_id"], lock=True) if link else None  # noqa: SLF001
            if not row:
                return {"status": "ok", "skipped": True}
            current = sections.get_section_text(row["body_md"], key) or ""
            new = fn(current)
            if new == current:
                return {"status": "ok", "changed": False}
            body = sections.replace_section(row["body_md"], key, new, card=_card_flag(_bridge(agent, entity_type), key))
            now = rules.now_utc()
            T._snapshot(cur, row, source, now)  # noqa: SLF001
            T._index(cur, row["id"], body, source, now)  # noqa: SLF001
            return {"status": "ok", "changed": body != row["body_md"]}
    except Exception as exc:  # noqa: BLE001
        logger.warning("Caderno: não consegui reescrever a seção %s da nota de %s/%s.", key, agent, entity_id, exc_info=True)
        return {"status": "error", "message": str(exc)}


# ── nota → agente ────────────────────────────────────────────────────────────────────────────────────────────


def sync_note_to_agent(cur, note_id: str, body: str, explicit: frozenset[str] | set[str] = frozenset()) -> list[str]:
    """Gravar no agente o que a nota diz. Chamado dentro da transação de ``update_note``; falha do agente não derruba
    a gravação da nota (SAVEPOINT) — vira linha de erro no log. Devolve as mensagens de aviso."""
    link = _link_of_note(cur, note_id)
    if not link:
        return []
    bridge = _bridge(link["agent"], link["entity_type"])
    if not bridge:
        return []
    cur.execute("SELECT created_at FROM kurisu_notes WHERE id = %s", (note_id,))
    parsed = sections.parse_item_note(body, _note_year(cur.fetchone() or {}))
    # SAVEPOINT isola falhas da ponte do agente para que a edição da nota nunca seja perdida
    cur.execute("SAVEPOINT kurisu_entity")
    try:
        messages = bridge.apply(cur, link["entity_id"], parsed, set(explicit))
        cur.execute("RELEASE SAVEPOINT kurisu_entity")
        _log(cur, note_id, link["agent"], link["entity_id"], "note_to_agent", True, "; ".join(messages))
        return messages
    except Exception as exc:  # noqa: BLE001
        cur.execute("ROLLBACK TO SAVEPOINT kurisu_entity")
        logger.warning("Caderno: não consegui atualizar %s/%s a partir da nota %s.", link["agent"], link["entity_id"], note_id, exc_info=True)
        _log(cur, note_id, link["agent"], link["entity_id"], "note_to_agent", False, f"Não foi possível atualizar o agente: {exc}")
        return [f"Não foi possível atualizar o agente: {exc}"]


# ── escrita pedida pela página do item / pelo Hermes ──────────────────────────────────────────────────────────


def ensure_item_note(agent: str, entity_type: str, entity_id: str) -> dict:
    """Garantir a nota do item (criando se preciso, mesmo sem texto): é o "Abrir no Caderno" da página do item."""
    bridge = _bridge(agent, entity_type)
    if not bridge:
        return T._err("Esse tipo de item ainda não tem nota no Caderno.")  # noqa: SLF001
    with T._cursor() as cur:  # noqa: SLF001
        note_id, snap = _note_for(cur, bridge, str(entity_id), create=True, source="web")
        if snap is None:
            return T._err("Item não encontrado.")  # noqa: SLF001
        return {"status": "ok", "note": T._full_by_id(cur, note_id)}  # noqa: SLF001


def write_section(agent: str, entity_type: str, entity_id: str, section: str, text: str, base_hash: str | None = None,
                  date: str | None = None, source: str = "web") -> dict:
    """Escrever uma seção da nota do item (criando a nota se preciso) e refletir no agente.

    ``base_hash`` é o hash da seção que o cliente viu (``read_item_text``); se a seção mudou depois, nada é sobrescrito:
    o texto recebido vira uma cópia de conflito. Texto vazio limpa o campo no agente (pedido explícito).
    ``source="hermes"`` com ``base_hash=None`` acrescenta em vez de substituir (``acrescentar``).
    """
    key = SECTION_KEYS.get(section)
    if not key:
        return T._err("Seção desconhecida.")  # noqa: SLF001
    if key == "sessoes" and not (date and len(date) == 10):
        return T._err("Informe a data da sessão (AAAA-MM-DD).")  # noqa: SLF001
    if key == "sessoes":
        try:
            datetime.strptime(date, "%Y-%m-%d")
        except ValueError:
            return T._err("Data da sessão inválida.")  # noqa: SLF001
    bridge = _bridge(agent, entity_type)
    if not bridge:
        return T._err("Esse tipo de item ainda não tem nota no Caderno.")  # noqa: SLF001
    if len(text or "") > T.MAX_BODY:
        return T._err("O texto é grande demais.")  # noqa: SLF001
    text = (text or "").strip()
    source = T._clean_source(source)  # noqa: SLF001
    with T._cursor() as cur:  # noqa: SLF001
        note_id, snap = _note_for(cur, bridge, str(entity_id), create=True, source=source)
        if snap is None:
            return T._err("Item não encontrado.")  # noqa: SLF001
        row = T._fetch(cur, note_id, lock=True)  # noqa: SLF001
        if not row:
            return T._err("A nota desse item está na lixeira. Restaure-a antes de escrever.")  # noqa: SLF001
        year = _note_year(row)
        current = _read_section(row["body_md"], key, date, year)
        # Detecção otimista de conflito: se o hash da seção mudou desde a leitura, salva cópia sem sobrescrever
        if base_hash is not None and base_hash != _sha(current) and text != current:
            now = rules.now_utc()
            title = paths.title_from_path(row["path"])
            wanted = paths.join_path(row["folder"], paths.with_md(paths.safe_filename(rules.conflict_title(title, now))))
            copy_path = paths.unique_path(T._taken(cur, wanted), wanted)  # noqa: SLF001
            copy_id = T._insert_note(cur, copy_path, f"# {rules.conflict_title(title, now)}\n\n{text}\n", source, now, follow_title=False)  # noqa: SLF001
            return {"status": "conflict", "note_id": note_id, "text": current, "hash": _sha(current),
                    "copy": T._full_by_id(cur, copy_id),  # noqa: SLF001
                    "message": "O texto mudou em outro lugar. Guardei o que você escreveu numa cópia de conflito."}
        if key == "sessoes":
            # Bloqueia escrita ambígua quando há múltiplas sessões na mesma data (só editável na nota completa)
            if sum(1 for s in sections.parse_item_note(row["body_md"], year).sessions if s.date == date) > 1:
                return T._err("Há mais de uma sessão nesse dia na nota (local ou episódio diferente): edite pela nota.")  # noqa: SLF001
            body = sections.set_session(row["body_md"], date, text, default_year=year)
        else:
            body = sections.replace_section(row["body_md"], key, text, card=_card_flag(bridge, key))
        if body != row["body_md"]:
            # Atualiza via _snapshot + _index (sem chamar update_note) para não disparar note_to_agent (anti-eco)
            now = rules.now_utc()
            T._snapshot(cur, row, source, now)  # noqa: SLF001
            T._index(cur, note_id, body, source, now)  # noqa: SLF001
        messages = sync_note_to_agent(cur, note_id, body, explicit={section})   # sempre: o agente pode estar defasado
        fresh = _read_section(body, key, date, year)
        return {"status": "ok", "note_id": note_id, "text": fresh, "hash": _sha(fresh), "warnings": messages}


def append_to_item(agent: str, entity_type: str, entity_id: str, section: str, text: str, date: str | None = None,
                   source: str = "hermes") -> dict:
    """Acrescentar texto ao fim de uma seção (o "anota: gostei do episódio 12" do Hermes). Cria a nota/sessão se preciso."""
    current = read_item_text(agent, entity_type, entity_id, section, date)
    if current["status"] != "ok":
        return current
    extra = (text or "").strip()
    if not extra:
        return T._err("Faltou o texto a acrescentar.")  # noqa: SLF001
    # Reaproveita write_section passando o hash lido para manter proteção contra edição concorrente
    joined = f"{current['text']}\n\n{extra}".strip() if current["text"] else extra
    return write_section(agent, entity_type, entity_id, section, joined, base_hash=current["hash"], date=date, source=source)


def drop_session(agent: str, entity_type: str, entity_id: str, iso: str, source: str = "agent") -> dict:
    """Tirar da nota a sessão de uma data que deixou de existir no agente (a sessão mudou de dia). Best-effort."""
    try:
        with T._cursor() as cur:  # noqa: SLF001
            link = _link_of_item(cur, agent, entity_type, entity_id)
            row = T._fetch(cur, link["note_id"], lock=True) if link else None  # noqa: SLF001
            if not row:
                return {"status": "ok", "skipped": True}
            body = sections.remove_session(row["body_md"], iso, _note_year(row))
            if body != row["body_md"]:
                now = rules.now_utc()
                T._snapshot(cur, row, source, now)  # noqa: SLF001
                T._index(cur, row["id"], body, source, now)  # noqa: SLF001
            return {"status": "ok", "changed": body != row["body_md"]}
    except Exception as exc:  # noqa: BLE001
        logger.warning("Caderno: não consegui tirar a sessão de %s da nota de %s/%s.", iso, agent, entity_id, exc_info=True)
        return {"status": "error", "message": str(exc)}


def drop_quote(agent: str, entity_type: str, entity_id: str, text: str, source: str = "agent", quote_id: str | None = None) -> dict:
    """Tirar da nota a marcação apagada no agente (ver ``sections.remove_quote``). Best-effort."""
    try:
        with T._cursor() as cur:  # noqa: SLF001
            link = _link_of_item(cur, agent, entity_type, entity_id)
            row = T._fetch(cur, link["note_id"], lock=True) if link else None  # noqa: SLF001
            if not row:
                return {"status": "ok", "skipped": True}
            body = sections.remove_quote(row["body_md"], text, quote_id=quote_id)
            if body != row["body_md"]:
                now = rules.now_utc()
                T._snapshot(cur, row, source, now)  # noqa: SLF001
                T._index(cur, row["id"], body, source, now)  # noqa: SLF001
            return {"status": "ok", "changed": body != row["body_md"]}
    except Exception as exc:  # noqa: BLE001
        logger.warning("Caderno: não consegui tirar a marcação da nota de %s/%s.", agent, entity_id, exc_info=True)
        return {"status": "error", "message": str(exc)}
