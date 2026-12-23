"""Camada de lógica do Caderno da Kurisu (spec 080, fatias 1 e 2): CRUD de notas, pastas, lixeira, versões, busca e links.

Todas as funções devolvem ``{"status": "ok" | "error" | "conflict", ...}`` (padrão dos agentes) e nunca
levantam por dado inválido: a mensagem de erro vem em português, pronta para o usuário.

Regras que valem para tudo aqui:
- O texto cru (``body_md``) é a fonte da verdade; título, prévia, tags e busca são derivados dele em
  ``_index`` (mesma transação do salvamento).
- Escrita com ``base_hash`` divergente NUNCA sobrescreve: vira cópia de conflito (research.md R6).
- Apagar é mandar para a lixeira; só ``purge_note`` destrói.
- Com ``undo=True`` (as rotas da web) a função grava também a volta em ``kurisu_undo`` e devolve ``undo_id``
  (``None`` = nada mudou). Git, Hermes e scripts não pedem, e nada muda para eles. Quem desfaz é ``undo.py``.
- Links, referências e pessoas citadas são derivados do texto em ``_index``; renomear/mover reescreve os
  ``[[links]]`` das outras notas na mesma transação (``_rewrite_inbound``).

Usage:
    >>> from agents.kurisu.notes.tools import create_note, update_note
    >>> r = create_note(title="Limites", folder="Faculdade/Cálculo")
    >>> update_note(r["note"]["id"], body_md="# Limites\\n\\n#cálculo", base_hash=r["note"]["content_hash"])
"""

from __future__ import annotations

import functools
import hashlib
import json
import logging
import uuid
from contextlib import contextmanager
from datetime import datetime
from typing import Any, Callable, Iterator

import psycopg2.errors
import psycopg2.extras

from agents.db import get_conn
from agents.kurisu.notes import git_scope, journal, links, mdparse, paths, rules, templates
from agents.kurisu.notes.schema import ensure_schema

logger = logging.getLogger(__name__)

# Teto de caracteres por nota (protege banco e editor de colar arquivos gigantes).
MAX_BODY = 1_000_000
_INDEX_BATCH = 200   # notas por comando nas gravações em lote (cada linha leva o texto inteiro)
_DEADLOCK_TRIES = 3  # o banco escolhe uma vítima quando duas transações se cruzam: tentar de novo resolve
# Colunas das listagens: tudo menos o texto inteiro (`body_md`), para a lista ser leve.
_LIST_COLS = ("n.id, n.path, n.folder, n.title, n.preview, n.pinned, n.word_count, n.created_at, n.updated_at, "
              "n.content_hash, n.git_path, n.git_synced_hash")


# ── infraestrutura ───────────────────────────────────────────────────────────────────────────────────────────


@contextmanager
def _cursor() -> Iterator[Any]:
    """Cursor de dicionário numa transação (commit ao sair, rollback na exceção)."""
    # Cria/migra as tabelas na primeira chamada (idempotente, sob lock) antes de qualquer consulta.
    ensure_schema()
    with get_conn() as conn:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            yield cur


def _retry_deadlock(action: Callable[..., dict]) -> Callable[..., dict]:
    """Repetir a ação quando o banco a escolhe como vítima de um deadlock (duas gravações que se cruzaram).

    A transação inteira já foi desfeita pelo banco, então repetir não duplica nada.
    """
    @functools.wraps(action)
    def wrapper(*args: Any, **kwargs: Any) -> dict:
        for _ in range(_DEADLOCK_TRIES):
            try:
                return action(*args, **kwargs)
            except psycopg2.errors.DeadlockDetected:
                logger.warning("%s: deadlock no Caderno, tentando de novo.", action.__name__)
        return _err("O Caderno estava salvando outra coisa, então nada mudou. Tente de novo.")
    return wrapper


def _err(message: str) -> dict:
    """Resposta de erro padrão do módulo (mensagem em português, pronta para o usuário)."""
    return {"status": "error", "message": message}


def _hash(body: str) -> str:
    """SHA-256 do texto em UTF-8: a "impressão digital" usada para detectar edição concorrente."""
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def _iso(value: datetime | None) -> str | None:
    """Data em texto ISO para o JSON (``None`` se vazia)."""
    return value.isoformat() if value else None


# ── ordem das pastas/tags e espaço Trabalho/Pessoal (fatia 7a) ───────────────────────────────────────────────

def _folder_prefs(cur) -> tuple[dict[str, int], dict[str, str]]:
    """``({caminho: posição}, {caminho: espaço})`` de ``kurisu_folder_prefs`` (só o que foi escolhido)."""
    cur.execute("SELECT path, position, space FROM kurisu_folder_prefs")
    rank: dict[str, int] = {}
    spaces: dict[str, str] = {}
    for r in cur.fetchall():
        if r["position"] is not None:
            rank[r["path"]] = r["position"]
        if r["space"]:
            spaces[r["path"]] = r["space"]
    return rank, spaces


def _tag_rank(cur) -> dict[str, int]:
    """Mapear cada tag para a posição escolhida pelo usuário"""
    cur.execute("SELECT tag, position FROM kurisu_tag_prefs")
    return {r["tag"]: r["position"] for r in cur.fetchall()}


def _space_folders(cur, space: str | None) -> list[str] | None:
    """Pastas (das notas ativas) que pertencem ao ``space``; ``None`` = sem filtro (``all`` ou vazio).

    São poucas pastas, então a herança é resolvida em Python e o SQL só recebe ``n.folder = ANY(%s)``.
    """
    wanted = rules.clean_space(space)
    if wanted is None:
        return None
    cur.execute("SELECT DISTINCT folder FROM kurisu_notes WHERE deleted_at IS NULL")
    folders = [r["folder"] for r in cur.fetchall()]   # antes da próxima consulta: o cursor é o mesmo
    _, spaces = _folder_prefs(cur)
    return rules.folders_in_space(wanted, folders, spaces)


def space_folders(space: str | None) -> set[str] | None:
    """Versão para quem não tem cursor (a IA do Caderno): conjunto de pastas do espaço, ``None`` = tudo."""
    with _cursor() as cur:
        found = _space_folders(cur, space)
    return None if found is None else set(found)


def _tags_by_note(cur, ids: list[str]) -> dict[str, list[str]]:
    """Tags de várias notas numa consulta só (evita N+1)."""
    if not ids:
        return {}
    cur.execute("SELECT note_id, tag FROM kurisu_note_tags WHERE note_id = ANY(%s) ORDER BY tag", (ids,))
    out: dict[str, list[str]] = {}
    for r in cur.fetchall():
        out.setdefault(r["note_id"], []).append(r["tag"])
    return out


def _summary(row: dict, tags: list[str]) -> dict:
    """Versão curta da nota (sem o texto inteiro) para listas."""
    return {
        "id": row["id"],
        "path": row["path"],
        "folder": row["folder"],
        "title": row["title"],
        "preview": row["preview"],
        "tags": tags,
        "pinned": row["pinned"],
        "words": row["word_count"],
        "created_at": _iso(row.get("created_at")),
        "updated_at": _iso(row["updated_at"]),
        "sync": git_scope.note_sync(row),   # "synced" | "pending" | None — a marca da lista (só vale com o espelho Git ligado)
    }


def _full(row: dict, tags: list[str]) -> dict:
    """Versão completa da nota: resumo + texto, hash e índices."""
    note = _summary(row, tags)
    note.update(
        body_md=row["body_md"],
        content_hash=row["content_hash"],
        frontmatter=row.get("frontmatter") or {},
        outline=mdparse.outline(row["body_md"]),
        follow_title=bool(row.get("follow_title")),
        people=mdparse.extract_people(row["body_md"]),
        refs=mdparse.extract_refs(row["body_md"]),
    )
    return note


def _fetch(cur, note_id: str, *, trashed: bool = False, lock: bool = False) -> dict | None:
    """Buscar uma nota viva (ou da lixeira), opcionalmente travando a linha para edição"""
    cond = "deleted_at IS NOT NULL" if trashed else "deleted_at IS NULL"
    cur.execute(f"SELECT * FROM kurisu_notes WHERE id = %s AND {cond}{' FOR UPDATE' if lock else ''}", (note_id,))
    return cur.fetchone()


def _full_by_id(cur, note_id: str) -> dict:
    """Devolver a nota completa (com tags) pelo id"""
    cur.execute("SELECT * FROM kurisu_notes WHERE id = %s", (note_id,))
    row = cur.fetchone()
    return _full(row, _tags_by_note(cur, [note_id]).get(note_id, []))


def _taken(cur, wanted: str, exclude_id: str | None = None) -> set[str]:
    """Caminhos (minúsculos) de notas ativas que começam como ``wanted`` sem ``.md`` — para ``unique_path``."""
    stem = wanted[:-3] if wanted.lower().endswith(".md") else wanted
    prefix = stem.lower()
    sql = "SELECT lower(path) AS p FROM kurisu_notes WHERE deleted_at IS NULL AND left(lower(path), %s) = %s"
    params: list[Any] = [len(prefix), prefix]
    if exclude_id:
        sql += " AND id <> %s"
        params.append(exclude_id)
    cur.execute(sql, params)
    return {r["p"] for r in cur.fetchall()}


def _derive(body: str) -> dict:
    """Deriva do texto cru tudo que é persistido à parte: título, prévia, tags, palavras e busca."""
    title = mdparse.extract_title(body)
    return {
        "title": title,
        "title_norm": paths.normalize(title),
        "preview": mdparse.preview(body),
        "frontmatter": mdparse.parse_frontmatter(body),
        # A busca procura o texto, não o HTML das cores (senão "span"/"d44c47" achariam a nota).
        "search_text": paths.normalize(f"{title}\n{mdparse.strip_colors(mdparse.strip_frontmatter(body))}"),
        "words": mdparse.word_count(body),
        "tags": mdparse.extract_tags(body),
    }


def _index(cur, note_id: str, body: str, source: str, now: datetime) -> None:
    """Gravar o texto e recalcular tudo que é derivado dele, na mesma transação."""
    _index_many(cur, {note_id: body}, source, now)


def _index_many(cur, bodies: dict[str, str], source: str, now: datetime) -> None:
    """O :func:`_index` de várias notas (``{id: texto}``) com um número fixo de consultas; só quem cita pessoas custa mais."""
    # Em partes, para o comando enviado ao banco não carregar o texto de milhares de notas de uma vez.
    for start in range(0, len(bodies), _INDEX_BATCH):
        part = dict(list(bodies.items())[start:start + _INDEX_BATCH])
        derived = {note_id: _derive(body) for note_id, body in part.items()}
        psycopg2.extras.execute_values(
            cur,
            """UPDATE kurisu_notes n SET body_md = v.body, title = v.title, title_norm = v.title_norm, preview = v.preview,
                      frontmatter = v.frontmatter::jsonb, content_hash = v.hash, search_text = v.search,
                      search_vec = to_tsvector('portuguese', v.search), word_count = v.words, last_source = v.source,
                      updated_at = v.now
                 FROM (VALUES %s) AS v(id, body, title, title_norm, preview, frontmatter, hash, search, words, source, now)
                WHERE n.id = v.id""",
            [(note_id, body, d["title"], d["title_norm"], d["preview"], json.dumps(d["frontmatter"]), _hash(body),
              d["search_text"], d["words"], source, now)
             for (note_id, body), d in zip(part.items(), derived.values())],
            page_size=_INDEX_BATCH,
        )
        ids = list(part)
        # Tags são sempre recalculadas do texto: apaga e reinsere (derivado, nunca editado à mão).
        cur.execute("DELETE FROM kurisu_note_tags WHERE note_id = ANY(%s)", (ids,))
        tags = [(note_id, t) for note_id, d in derived.items() for t in d["tags"]]
        if tags:
            psycopg2.extras.execute_values(cur, "INSERT INTO kurisu_note_tags (note_id, tag) VALUES %s", tags, page_size=links.BATCH)
        cur.execute("SELECT id, folder, has_people FROM kurisu_notes WHERE id = ANY(%s)", (ids,))
        rows = {r["id"]: r for r in cur.fetchall()}
        links.write_links(cur, [(note_id, body, rows[note_id]["folder"]) for note_id, body in part.items()])
        links.write_refs(cur, list(part.items()))
        for note_id, body in part.items():
            _sync_people(cur, note_id, [p["id"] for p in mdparse.extract_people(body)], bool(rows[note_id]["has_people"]))


def _sync_people(cur, note_id: str, person_ids: list[str], had_people: bool) -> None:
    """Ligar a nota às pessoas citadas com ``@[Nome](komi:id)`` (Memória da Komi). Falha da Komi não derruba o salvamento."""
    if not person_ids and not had_people:
        return
    # SAVEPOINT: se a Komi falhar, desfaz só esta parte e a nota ainda é gravada (a transação principal segue viva).
    ok = True
    cur.execute("SAVEPOINT kurisu_people")
    try:
        from agents.komi.integration import sync_people  # noqa: PLC0415 — a Komi é opcional; evita ciclo no import
        sync_people(cur, "kurisu_note", note_id, person_ids)
        cur.execute("RELEASE SAVEPOINT kurisu_people")
    except Exception:  # noqa: BLE001
        ok = False
        cur.execute("ROLLBACK TO SAVEPOINT kurisu_people")
        logger.warning("Caderno: não consegui sincronizar as pessoas da nota %s com a Komi.", note_id, exc_info=True)
    # `has_people` lembra que há vínculos a limpar mesmo se a sincronização falhou (tenta de novo na próxima edição).
    cur.execute("UPDATE kurisu_notes SET has_people = %s WHERE id = %s", (bool(person_ids) or (had_people and not ok), note_id))


def _sync_entity(cur, note_id: str, body: str) -> None:
    """Nota ligada a um item de agente (livro, filme…): grava no agente o que a nota diz (fatia 3). Nunca derruba o salvamento."""
    from agents.kurisu.notes import entities  # noqa: PLC0415 — entities importa este módulo

    entities.sync_note_to_agent(cur, note_id, body)


def _snapshot(cur, note: dict, new_source: str, now: datetime, force: bool = False) -> str | None:
    """Guardar o texto ATUAL (que vai ser substituído) como versão, se a regra pedir. Devolve o id da versão criada."""
    return _snapshot_many(cur, [note], new_source, now, force={note["id"]} if force else set()).get(note["id"])


def _snapshot_many(cur, notes: list[dict], new_source: str, now: datetime, force: set[str]) -> dict[str, str]:
    """O :func:`_snapshot` de várias notas. Devolve ``{id da nota: id da versão}`` só das que ganharam versão.

    Args:
        force: Ids que guardam versão sempre, sem passar pela regra de tempo e origem.
    """
    # Quando guardar versão é decisão do motor puro `rules.should_snapshot` (tempo, troca de origem…).
    last: dict[str, datetime] = {}
    asked = [n["id"] for n in notes if n["id"] not in force]
    if asked:
        cur.execute("SELECT note_id, max(created_at) AS last FROM kurisu_note_versions WHERE note_id = ANY(%s) GROUP BY note_id", (asked,))
        last = {r["note_id"]: r["last"] for r in cur.fetchall()}
    chosen = [n for n in notes if n["id"] in force or rules.should_snapshot(last.get(n["id"]), n.get("last_source"), new_source, now)]
    out = {n["id"]: str(uuid.uuid4()) for n in chosen}
    if chosen:
        psycopg2.extras.execute_values(
            cur, "INSERT INTO kurisu_note_versions (id, note_id, body_md, source, created_at) VALUES %s",
            [(out[n["id"]], n["id"], n["body_md"], n.get("last_source") or "web", now) for n in chosen], page_size=_INDEX_BATCH)
    return out


def _insert_note(cur, path: str, body: str, source: str, now: datetime, follow_title: bool = True) -> str:
    """Insere uma nota nova (e seus derivados) e devolve o id."""
    note_id = str(uuid.uuid4())
    key = links.key_of_path(path)
    cur.execute(
        """INSERT INTO kurisu_notes (id, path, folder, link_key, follow_title, title, title_norm, body_md, content_hash, last_source, created_at, updated_at)
           VALUES (%s, %s, %s, %s, %s, '', '', '', '', %s, %s, %s)""",
        (note_id, path, paths.folder_of(path), key, follow_title, source, now, now),
    )
    _index(cur, note_id, body, source, now)
    links.resolve_pending(cur, [key])  # quem já citava [[este nome]] passa a apontar para a nota nova
    return note_id


def _with_undo(out: dict, rec: journal.Recorder | None, kind: str, label: str, created: str | None = None) -> dict:
    """Somar ``undo_id`` à resposta quando a ação foi registrada (``rec``); sem registro a resposta fica como era."""
    if rec is None:
        return out
    if created:
        rec.created(created, out["note"]["content_hash"])
    return {**out, "undo_id": rec.save(kind, label)}


def _clean_source(source: str | None) -> str:
    """Aceita só as origens conhecidas (web, hermes, agent, ai, git…); qualquer outra vira ``web``."""
    return source if source in rules.VALID_SOURCES else "web"


# ── notas ────────────────────────────────────────────────────────────────────────────────────────────────────


def create_note(title: str | None = None, folder: str = "", body: str | None = None, source: str = "web",
                template: str | None = None, undo: bool = False) -> dict:
    """Criar uma nota. O caminho é único: se já existir, ganha `` (2)``.

    Args:
        title: Título (vira o nome do arquivo). Sem título, usa o do texto ou "Sem título".
        folder: Pasta (``'Faculdade/Cálculo'``); ``''`` = raiz.
        body: Texto inicial. Sem texto, nasce ``# Título``.
        source: Origem da escrita (``web``, ``hermes``, ``agent``, ``ai``).
        template: Modelo (id ou nome de uma nota da pasta ``Modelos/``); ignorado se ``body`` vier preenchido.

    Returns:
        ``{"status": "ok", "note": {...}}`` ou ``{"status": "error", "message": ...}``.
    """
    folder = "/".join(paths.split_path(folder or ""))
    err = paths.validate_folder(folder)
    if err:
        return _err(err)
    if body is not None and len(body) > MAX_BODY:
        return _err("O texto da nota é grande demais.")
    heading = (title or "").strip() or (mdparse.extract_title(body) if body else "Sem título")
    text = body if body is not None else f"# {heading}\n\n"
    wanted = paths.join_path(folder, paths.with_md(paths.safe_filename(heading)))
    err = paths.validate_path(wanted)
    if err:
        return _err(err)
    now = rules.now_utc()
    with _cursor() as cur:
        # Modelo só vale quando não veio texto: texto explícito do chamador sempre vence.
        if template and body is None:
            model = _find_template(cur, template)
            if not model:
                return _err("Modelo não encontrado.")
            text = templates.render(model["body_md"], heading, now.astimezone(rules.SP))
        # Nome repetido não é erro: vira "Nome (2).md".
        path = paths.unique_path(_taken(cur, wanted), wanted)
        rec = journal.Recorder(cur) if undo else None
        note_id = _insert_note(cur, path, text, _clean_source(source), now)
        return _with_undo({"status": "ok", "note": _full_by_id(cur, note_id)}, rec, "note_create", f"Criar “{paths.title_from_path(path)}”", created=note_id)


def _find_template(cur, ref: str) -> dict | None:
    """Modelo por id ou pelo nome do arquivo dentro de ``Modelos/``."""
    row = _fetch(cur, ref)
    if row and (row["folder"] == templates.TEMPLATES_FOLDER or row["folder"].startswith(templates.TEMPLATES_FOLDER + "/")):
        return row
    cur.execute("SELECT * FROM kurisu_notes WHERE deleted_at IS NULL AND folder = %s AND link_key = %s ORDER BY created_at LIMIT 1",
                (templates.TEMPLATES_FOLDER, mdparse.link_key(ref)))
    return cur.fetchone()


def get_note(note_id: str) -> dict:
    """Nota completa (texto, hash, tags, sumário). Notas na lixeira não aparecem aqui."""
    with _cursor() as cur:
        row = _fetch(cur, note_id)
        if not row:
            return _err("Nota não encontrada.")
        return {"status": "ok", "note": _full(row, _tags_by_note(cur, [note_id]).get(note_id, []))}


def _where_notes(folder: str | None, tag: str | None, q: str | None, untagged: bool, pinned: bool,
                 in_folders: list[str] | None = None, root: bool = False) -> tuple[str, list]:
    """Monta o ``WHERE`` e os parâmetros das listagens (pasta, tag, busca, fixadas, sem tag, raiz)."""
    where = ["n.deleted_at IS NULL"]
    params: list[Any] = []
    if in_folders is not None:
        where.append("n.folder = ANY(%s)")
        params.append(in_folders)
    if root:
        # Só as notas soltas na raiz (fora de qualquer pasta).
        where.append("n.folder = ''")
    elif folder:
        # Só as notas que estão DIRETO na pasta: as das subpastas aparecem ao abrir a subpasta.
        where.append("n.folder = %s")
        params.append(folder)
    # Tag aninhada: filtrar "estudo" também traz "estudo/prova" (casa o nome exato OU o prefixo "estudo/").
    if tag:
        where.append("EXISTS (SELECT 1 FROM kurisu_note_tags t WHERE t.note_id = n.id AND (t.tag = %s OR left(t.tag, %s) = %s))")
        params += [tag, len(tag) + 1, tag + "/"]
    if untagged:
        where.append("NOT EXISTS (SELECT 1 FROM kurisu_note_tags t WHERE t.note_id = n.id)")
    if pinned:
        where.append("n.pinned")
    if q and q.strip():
        # Busca em dois níveis: full-text do Postgres (palavras/prefixos) OU trecho literal normalizado (sem acento/caixa).
        tsq = rules.tsquery_prefix(q)
        nq = paths.normalize(q)
        if tsq:
            where.append("(n.search_vec @@ to_tsquery('portuguese', %s) OR strpos(n.search_text, %s) > 0)")
            params += [tsq, nq]
        else:
            where.append("strpos(n.search_text, %s) > 0")
            params.append(nq)
    return " AND ".join(where), params


def list_notes(folder: str | None = None, tag: str | None = None, q: str | None = None, untagged: bool = False,
               pinned: bool = False, limit: int = 200, offset: int = 0, space: str | None = None,
               root: bool = False) -> dict:
    """Listar notas ativas (fixadas primeiro, depois as mais recentes), com filtro por pasta, raiz, tag, texto e espaço.

    ``space`` = ``'personal'``/``'work'`` (a nota herda o espaço da pasta); ``'all'`` ou vazio = sem filtro.
    ``root=True`` retorna apenas as notas soltas na raiz (``folder = ''``).
    """
    limit = max(1, min(int(limit), 500))
    offset = max(0, int(offset))
    with _cursor() as cur:
        where, params = _where_notes(folder, tag, q, untagged, pinned, _space_folders(cur, space), root=root)
        cur.execute(
            f"SELECT {_LIST_COLS} FROM kurisu_notes n WHERE {where} ORDER BY n.pinned DESC, n.updated_at DESC LIMIT %s OFFSET %s",
            [*params, limit + 1, offset],
        )
        # Pede limit+1 linhas só para saber se há próxima página, sem um COUNT extra.
        rows = cur.fetchall()
        has_more = len(rows) > limit
        rows = rows[:limit]
        tags = _tags_by_note(cur, [r["id"] for r in rows])
        return {"status": "ok", "items": [_summary(r, tags.get(r["id"], [])) for r in rows], "has_more": has_more}


def _keep_header(old: str, new: str) -> str:
    """Juntar o cabeçalho ``---`` de ``old`` com o corpo de ``new``: o texto novo sem a mudança nas propriedades.

    Example:
        >>> _keep_header("---\\na: 1\\n---\\ncorpo", "---\\na: 2\\n---\\ncorpo novo")
        '---\\na: 1\\n---\\ncorpo novo'
    """
    return old[:len(old) - len(mdparse.strip_frontmatter(old))] + mdparse.strip_frontmatter(new)


def _properties_label(name: str, old: str, new: str) -> str:
    """Frase da edição de propriedades para a lista do Desfazer. Só o nome do campo aparece, nunca o valor."""
    before, after = mdparse.parse_frontmatter(old), mdparse.parse_frontmatter(new)
    changed = [k for k in {**before, **after} if before.get(k) != after.get(k) or (k in before) != (k in after)]
    if len(changed) != 1:
        return f"Editar propriedades de “{name}”"
    key = changed[0]
    verb = "Editar" if key in before and key in after else "Adicionar" if key in after else "Remover"
    return f"{verb} “{key}” em “{name}”"


@_retry_deadlock
def update_note(note_id: str, body_md: str | None = None, base_hash: str | None = None, title: str | None = None,
                pinned: bool | None = None, source: str = "web", undo: bool = False, undo_text: tuple[str, str] | None = None,
                properties: bool = False) -> dict:
    """Alterar texto, nome ou fixação de uma nota.

    Escrever o texto exige ``base_hash`` (o hash que o cliente viu). Se a nota mudou desde então, nada é
    sobrescrito: o texto recebido vira a cópia ``Título (conflito AAAA-MM-DD HHmm)`` e o retorno é
    ``status: "conflict"`` com a cópia e a nota atual.

    Args:
        note_id: Id da nota.
        body_md: Novo texto (opcional).
        base_hash: Hash do texto que o cliente editou (obrigatório com ``body_md``).
        title: Novo nome do ARQUIVO na mesma pasta (o título mostrado vem do ``# `` do texto).
        pinned: Fixar ou soltar.
        source: ``web``, ``ai``, ``hermes`` ou ``agent``.
        undo: Registrar a troca de nome/fixação para o Desfazer. O texto digitado fica de fora: ele já volta pelo
            histórico do editor e pelas versões.
        undo_text: ``(tipo, frase)`` quando a gravação de texto é uma ação só (aceitar uma sugestão da IA): aí ela
            também entra no Desfazer.
        properties: O texto traz uma edição do painel de Propriedades. Ela entra no Desfazer sozinha: o que foi digitado
            no corpo e veio na mesma gravação é salvo antes, à parte, e não volta junto.
    """
    source = _clean_source(source)
    if body_md is not None:
        if base_hash is None:
            return _err("Faltou o hash da versão que você estava editando (base_hash).")
        if len(body_md) > MAX_BODY:
            return _err("O texto da nota é grande demais.")
    now = rules.now_utc()
    with _cursor() as cur:
        # Só ação de organização abre registro: salvar o texto digitado não espera a trava das outras ações.
        rec = journal.Recorder(cur, notes=[note_id]) if undo and (undo_text or properties or pinned is not None or title) else None
        # lock=True (SELECT … FOR UPDATE): duas edições simultâneas da mesma nota esperam uma pela outra.
        row = _fetch(cur, note_id, lock=True)
        if not row:
            return _err("Nota não encontrada (ou está na lixeira).")

        # Conflito = o cliente editou uma versão velha E o texto enviado não é igual ao atual.
        # Se for igual ao atual é só um reenvio (fila offline), tratado como sucesso abaixo.
        if body_md is not None and base_hash != row["content_hash"] and _hash(body_md) != row["content_hash"]:
            copy_title = rules.conflict_title(paths.title_from_path(row["path"]), now)
            wanted = paths.join_path(row["folder"], paths.with_md(paths.safe_filename(copy_title)))
            copy_path = paths.unique_path(_taken(cur, wanted), wanted)
            copy_id = _insert_note(cur, copy_path, body_md, source, now, follow_title=False)
            cur.execute("SELECT * FROM kurisu_notes WHERE id = %s", (copy_id,))
            copy = _summary(cur.fetchone(), _tags_by_note(cur, [copy_id]).get(copy_id, []))
            return {"status": "conflict", "copy": copy, "note": _full(row, _tags_by_note(cur, [note_id]).get(note_id, [])),
                    "message": "A nota mudou em outro lugar. Guardei o que você escreveu numa cópia de conflito."}

        # Só grava de fato se o texto mudou (reenvio idêntico não cria versão nem mexe em updated_at).
        today_words = None
        if body_md is not None and _hash(body_md) != row["content_hash"]:
            words_before = int(row.get("word_count") or 0)
            if rec is not None and properties and undo_text is None:
                # O gravador junta numa gravação só o que foi digitado e a propriedade. Separar aqui faz o Desfazer
                # devolver o campo sem levar embora o texto.
                typed = _keep_header(row["body_md"], body_md)
                if typed != body_md:
                    undo_text = ("note_properties", _properties_label(paths.title_from_path(row["path"]), row["body_md"], body_md))
                    if typed != row["body_md"]:
                        _snapshot(cur, row, source, now)
                        _index(cur, note_id, typed, source, now)
                        row = _fetch(cur, note_id, lock=True)
            recorded = rec is not None and undo_text is not None
            version_id = _snapshot(cur, row, source, now, force=recorded)
            if recorded:
                rec.text(note_id, version_id, body_md)
            _index(cur, note_id, body_md, source, now)
            _sync_entity(cur, note_id, body_md)
            if source in WORD_LOG_SOURCES:
                _log_words(cur, note_id, words_before, mdparse.word_count(body_md), now)
                today_words = _today_words(cur, now)
        if pinned is not None:
            cur.execute("UPDATE kurisu_notes SET pinned = %s WHERE id = %s", (bool(pinned), note_id))
        # Renomear o arquivo pode reescrever links em outras notas; os números voltam para a UI avisar.
        stats = {"rewritten_links": 0, "rewritten_notes": 0}
        if title is not None and title.strip():
            res = _rename(cur, row, row["folder"], title, now, rec=rec)
            if res["status"] != "ok":
                return res
            stats = {k: res[k] for k in stats}
        out = {"status": "ok", "note": _full_by_id(cur, note_id), **stats}
        if today_words is not None:
            out["today_words"] = today_words  # o contador da tela acompanha a gravação, sem outra consulta
        name = paths.title_from_path(row["path"])
        if undo_text:
            kind, label = undo_text
        elif title is not None and title.strip():
            kind, label = "note_rename", f"Renomear “{name}” para “{paths.title_from_path(out['note']['path'])}”"
        else:
            kind, label = "note_pin", f"{'Fixar' if pinned else 'Soltar'} “{name}”"
        # Só o texto digitado: sem registro, mas a resposta diz isso com `undo_id: null` a quem pediu.
        return _with_undo(out, rec, kind, label) if rec or not undo else {**out, "undo_id": None}


# ── palavras escritas por dia (contador e meta do dia) ───────────────────────────────────────────────────────

# Quem conta como "escrever": a pessoa na web, pelo Hermes ou aceitando uma proposta da IA. O espelho Git (importar o
# vault) e as pontes dos agentes não contam, como nas estatísticas.
WORD_LOG_SOURCES = {"web", "hermes", "ai"}


def _local_day(now: datetime):
    """Dia local (America/Sao_Paulo) de um instante: o servidor roda em UTC e "hoje" é o dia de quem escreve."""
    return now.astimezone(rules.SP).date()


def _log_words(cur, note_id: str, before: int, after: int, now: datetime) -> None:
    """Registrar a gravação no diário de palavras: a primeira do dia guarda a contagem anterior; as outras, só o fim."""
    cur.execute(
        """INSERT INTO kurisu_word_log (note_id, day, start_words, end_words, updated_at)
           VALUES (%s, %s, %s, %s, %s)
           ON CONFLICT (note_id, day) DO UPDATE SET end_words = EXCLUDED.end_words, updated_at = EXCLUDED.updated_at""",
        (note_id, _local_day(now), before, after, now),
    )


def _today_words(cur, now: datetime) -> int:
    """Palavras acrescentadas hoje, somando as notas (apagar texto numa nota não desconta o que se escreveu em outra)."""
    cur.execute(
        "SELECT COALESCE(SUM(GREATEST(0, end_words - start_words)), 0) AS words FROM kurisu_word_log WHERE day = %s",
        (_local_day(now),),
    )
    row = cur.fetchone()
    return int((row["words"] if isinstance(row, dict) else row[0]) or 0)


def today_words() -> dict:
    """Contar as palavras escritas hoje (dia local), para o contador e a meta do dia do Caderno.

    Returns:
        ``{"status": "ok", "day": "AAAA-MM-DD", "words": N}``.
    """
    now = rules.now_utc()
    with _cursor() as cur:
        return {"status": "ok", "day": _local_day(now).isoformat(), "words": _today_words(cur, now)}


def _rename(cur, row: dict, folder: str, title: str | None, now: datetime, follow: bool | None = None,
            rec: journal.Recorder | None = None, exact: bool = True) -> dict:
    """Trocar pasta e/ou nome do arquivo e reescrever os ``[[links]]`` que apontavam para a nota.

    ``follow`` fixa o ``follow_title``; sem ele, um nome escolhido à mão liga o "segue o título" só se for
    igual ao título. Devolve ``{"status": "error", ...}`` ou ``{"status": "ok", rewritten_links, rewritten_notes}``.
    """
    stem = paths.safe_filename(title) if title and title.strip() else paths.title_from_path(row["path"])
    wanted = paths.join_path(folder, paths.with_md(stem))
    err = paths.validate_path(wanted)
    if err:
        return _err(err)
    # Mudar só a caixa ("limites" -> "Limites") não pode virar "Limites (2)" por colidir consigo mesma.
    if wanted.lower() == row["path"].lower():
        new_path = wanted  # só mudou a caixa das letras (ou nada)
    else:
        new_path = paths.unique_path(_taken(cur, wanted, exclude_id=row["id"]), wanted)
    cur.execute("SELECT title, follow_title FROM kurisu_notes WHERE id = %s", (row["id"],))
    now_row = cur.fetchone()
    if follow is None:
        follow = (paths.safe_filename(now_row["title"]).lower() == paths.title_from_path(new_path).lower()
                  if title and title.strip() else bool(now_row["follow_title"]))
    key = links.key_of_path(new_path)
    cur.execute("UPDATE kurisu_notes SET path = %s, folder = %s, link_key = %s, follow_title = %s, updated_at = %s WHERE id = %s",
                (new_path, paths.folder_of(new_path), key, follow, now, row["id"]))
    out = {"status": "ok", "rewritten_links": 0, "rewritten_notes": 0}
    if new_path != row["path"]:
        links.resolve_pending(cur, [key])
        n_links, n_notes = _rewrite_inbound(cur, {row["id"]: new_path}, now, log=rec.rewrites if rec else None, exact=exact)
        out.update(rewritten_links=n_links, rewritten_notes=n_notes)
        # os links da própria nota (nome só, mesma pasta) podem resolver diferente na pasta nova
        cur.execute("SELECT body_md FROM kurisu_notes WHERE id = %s", (row["id"],))  # depois da reescrita: ela pode citar a si mesma
        links.write_links(cur, [(row["id"], cur.fetchone()["body_md"], paths.folder_of(new_path))])
        _remember_untouched(cur, rec, {row["id"]: new_path})
    return out


def _set_paths(cur, plan: list[tuple[str, str]], now: datetime) -> None:
    """Trocar o caminho de várias notas de uma vez, passando por um nome provisório.

    Sem o passo do meio, ``A/B/B/x`` → ``A/B/x`` bateria no índice único enquanto a antiga ``A/B/x`` ainda não saiu.
    """
    ids = [i for i, _ in plan]
    cur.execute("UPDATE kurisu_notes SET path = '.movendo/' || id || '.md' WHERE id = ANY(%s)", (ids,))
    # Uma gravação só para o grupo inteiro: nota a nota, uma pasta de milhares de notas levava segundos.
    cur.execute("""UPDATE kurisu_notes n SET path = p.path, folder = p.folder, link_key = p.link_key, updated_at = %s
                     FROM unnest(%s::text[], %s::text[], %s::text[], %s::text[]) AS p(id, path, folder, link_key) WHERE n.id = p.id""",
                (now, ids, [p for _, p in plan], [paths.folder_of(p) for _, p in plan], [links.key_of_path(p) for _, p in plan]))


def _refresh_links(cur, moved: dict[str, str]) -> None:
    """Refazer os links DAS notas que mudaram de lugar (``{id: caminho}``): por nome, o alvo depende da pasta da origem."""
    cur.execute("SELECT id, body_md FROM kurisu_notes WHERE id = ANY(%s)", (list(moved),))
    links.write_links(cur, [(r["id"], r["body_md"], paths.folder_of(moved[r["id"]])) for r in cur.fetchall()])


def _remember_untouched(cur, rec: journal.Recorder | None, moved: dict[str, str]) -> None:
    """Anotar quem aponta para as notas movidas e NÃO teve o texto reescrito (chamar depois de refazer os links).

    Na volta exata essas notas ficam como estão: um ``[[nome]]`` repetido entre pastas ganharia o caminho à toa.
    """
    if rec is None or not moved:
        return
    ids = set(links.inbound_targets(cur, list(moved))) - set(rec.rewrites)
    cur.execute("SELECT id, content_hash FROM kurisu_notes WHERE id = ANY(%s)", (sorted(ids),))
    rec.extra("untouched", {r["id"]: r["content_hash"] for r in cur.fetchall()})


def _rewrite_inbound(cur, moved: dict[str, str], now: datetime, log: dict[str, dict] | None = None,
                     exact: bool = True, skip: frozenset[str] | set[str] = frozenset()) -> tuple[int, int]:
    """Reescrever, nas notas que apontam para as que mudaram de lugar, os ``[[links]]`` para o novo caminho.

    Fora de blocos de código, preservando ``#título``, ``|apelido`` e ``!``. Cada nota alterada ganha uma versão
    (origem ``agent``) e é reindexada. Devolve ``(links_reescritos, notas_alteradas)``.

    Todas as mudanças entram juntas: reescrevendo para uma nota de cada vez, a reindexação no meio soltava os links por
    caminho para as outras notas da mesma pasta, e eles ficavam apontando para o lugar antigo.

    Args:
        moved: ``{id da nota: caminho novo}``, já gravados no banco.
        log: Registro da ação (``Recorder.rewrites``): anota, por nota, a versão com o texto de antes e o hash de depois.
        exact: Guardar sempre a versão de antes (a volta sai letra por letra). ``False`` no renome automático, que
            acontece a cada título digitado e encheria o histórico; aí a volta refaz os links pela regra comum.
        skip: Notas que já voltaram ao texto original e não devem ser reescritas.
    """
    if not moved:
        return 0, 0
    inbound = links.inbound_targets(cur, list(moved))
    # Ordem fixa ao travar: duas renomeações ao mesmo tempo não se travam.
    cur.execute("SELECT * FROM kurisu_notes WHERE id = ANY(%s) AND deleted_at IS NULL ORDER BY id FOR UPDATE",
                (sorted(set(inbound) - set(skip)),))
    rows = cur.fetchall()
    shared = links.ambiguous(cur, moved)
    n_links = 0
    changed: dict[str, str] = {}
    for row in rows:
        targets = inbound[row["id"]]

        def new_target(link: dict) -> str | None:
            note_id = targets.get(link["target"])
            return links.link_text_for(link["target"], moved[note_id], note_id in shared) if note_id else None

        body, n = mdparse.rewrite_links(row["body_md"], new_target)
        if n:
            changed[row["id"]] = body
            n_links += n
    first = {i for i in changed if log is not None and i not in log}
    versions = _snapshot_many(cur, [r for r in rows if r["id"] in changed], "agent", now, force=first if exact else set())
    _index_many(cur, changed, "agent", now)
    for source_id, body in changed.items():
        if source_id in first and source_id in versions:
            log[source_id] = {"version": versions[source_id], "hash": _hash(body)}
        elif log is not None and source_id in log:
            log[source_id]["hash"] = _hash(body)
    return n_links, len(changed)


def sync_name(note_id: str, undo: bool = False) -> dict:
    """O título da nota "assentou": renomear o arquivo para acompanhá-lo (só se a nota segue o título).

    Quem chama (a web) decide *quando* — ao sair da linha do título, perder o foco ou ficar 2,5 s parado —, para
    que digitar não gere um renome por gravação. Edições do Git/Obsidian e do Hermes nunca chamam isto.
    """
    now = rules.now_utc()
    with _cursor() as cur:
        rec = journal.Recorder(cur, notes=[note_id]) if undo else None
        row = _fetch(cur, note_id, lock=True)
        if not row:
            return _err("Nota não encontrada.")
        stem = paths.safe_filename(row["title"])
        # Não renomeia se a nota não segue o título, se ainda é "Sem título" ou se o nome já bate (evita escrita à toa).
        if not row["follow_title"] or row["title"] in ("", "Sem título") or stem == paths.title_from_path(row["path"]):
            same = {"status": "ok", "renamed": False, "note": _full_by_id(cur, note_id), "rewritten_links": 0, "rewritten_notes": 0}
            return {**same, "undo_id": None} if undo else same
        res = _rename(cur, row, row["folder"], row["title"], now, follow=True, rec=rec, exact=False)
        if res["status"] != "ok":
            return res
        note = _full_by_id(cur, note_id)
        out = {"status": "ok", "renamed": note["path"] != row["path"], "note": note,
               "rewritten_links": res["rewritten_links"], "rewritten_notes": res["rewritten_notes"]}
        return _with_undo(out, rec, "note_autoname", f"Renomear “{paths.title_from_path(row['path'])}” para “{paths.title_from_path(note['path'])}”")


def move_note(note_id: str, folder: str | None = None, title: str | None = None, undo: bool = False) -> dict:
    """Mover a nota de pasta e/ou renomear o arquivo; os ``[[links]]`` que apontavam para ela são reescritos."""
    new_folder = None if folder is None else "/".join(paths.split_path(folder))
    if new_folder is not None:
        err = paths.validate_folder(new_folder)
        if err:
            return _err(err)
    now = rules.now_utc()
    with _cursor() as cur:
        rec = journal.Recorder(cur, notes=[note_id]) if undo else None
        row = _fetch(cur, note_id, lock=True)
        if not row:
            return _err("Nota não encontrada.")
        res = _rename(cur, row, row["folder"] if new_folder is None else new_folder, title, now, rec=rec)
        if res["status"] != "ok":
            return res
        note = _full_by_id(cur, note_id)
        old, new = paths.title_from_path(row["path"]), paths.title_from_path(note["path"])
        moved = note["folder"] != row["folder"]
        label = f"Mover “{old}” para {note['folder'] or 'a raiz'}" if moved else f"Renomear “{old}” para “{new}”"
        return _with_undo({"status": "ok", "note": note, "rewritten_links": res["rewritten_links"],
                           "rewritten_notes": res["rewritten_notes"]}, rec, "note_move" if moved else "note_rename", label)


# ── lixeira ──────────────────────────────────────────────────────────────────────────────────────────────────


def delete_note(note_id: str, undo: bool = False) -> dict:
    """Mandar a nota para a lixeira (dá para restaurar)."""
    with _cursor() as cur:
        rec = journal.Recorder(cur, notes=[note_id]) if undo else None
        cur.execute("UPDATE kurisu_notes SET deleted_at = %s WHERE id = %s AND deleted_at IS NULL RETURNING path", (rules.now_utc(), note_id))
        gone = cur.fetchone()
        if not gone:
            return _err("Nota não encontrada.")
        # Quem apontava para a nota na lixeira volta a ser link pendente (resolve de novo se ela for restaurada).
        links.release_links_to(cur, [note_id])
        return _with_undo({"status": "ok"}, rec, "note_trash", f"Mandar “{paths.title_from_path(gone['path'])}” para a lixeira")


def list_trash() -> dict:
    """Lista as notas na lixeira (mais recentes primeiro, até 500)."""
    with _cursor() as cur:
        cur.execute(f"SELECT {_LIST_COLS}, n.deleted_at FROM kurisu_notes n WHERE n.deleted_at IS NOT NULL ORDER BY n.deleted_at DESC LIMIT 500")
        rows = cur.fetchall()
        tags = _tags_by_note(cur, [r["id"] for r in rows])
        items = []
        for r in rows:
            s = _summary(r, tags.get(r["id"], []))
            s["deleted_at"] = _iso(r["deleted_at"])
            items.append(s)
        return {"status": "ok", "items": items}


def restore_note(note_id: str, undo: bool = False) -> dict:
    """Tirar da lixeira. Se o caminho foi ocupado por outra nota, a restaurada ganha `` (2)``."""
    with _cursor() as cur:
        rec = journal.Recorder(cur, notes=[note_id]) if undo else None
        row = _fetch(cur, note_id, trashed=True, lock=True)
        if not row:
            return _err("Nota não encontrada na lixeira.")
        path = paths.unique_path(_taken(cur, row["path"]), row["path"])
        key = links.key_of_path(path)
        cur.execute("UPDATE kurisu_notes SET deleted_at = NULL, path = %s, folder = %s, link_key = %s, updated_at = %s WHERE id = %s",
                    (path, paths.folder_of(path), key, rules.now_utc(), note_id))
        links.write_links(cur, [(note_id, row["body_md"], paths.folder_of(path))])  # o que ela cita pode ter mudado na lixeira
        links.resolve_pending(cur, [key])
        return _with_undo({"status": "ok", "note": _full_by_id(cur, note_id)}, rec, "note_restore", f"Restaurar “{paths.title_from_path(path)}”")


def purge_note(note_id: str) -> dict:
    """Excluir de vez uma nota que está na lixeira (apaga também tags e versões). Não tem volta."""
    with _cursor() as cur:
        cur.execute("DELETE FROM kurisu_notes WHERE id = %s AND deleted_at IS NOT NULL RETURNING has_people", (note_id,))
        gone = cur.fetchone()
        if not gone:
            return _err("A nota precisa estar na lixeira para ser excluída de vez.")
        journal.forget_note(cur, note_id)  # excluir de vez leva também o que o Desfazer guardava dela
        if gone["has_people"]:
            _sync_people(cur, note_id, [], True)  # a Memória da pessoa não pode apontar para uma nota que não existe
    return {"status": "ok"}


# ── versões ──────────────────────────────────────────────────────────────────────────────────────────────────


def list_versions(note_id: str, limit: int = 100) -> dict:
    """Lista o histórico de versões de uma nota."""
    with _cursor() as cur:
        if not _fetch(cur, note_id):
            return _err("Nota não encontrada.")
        cur.execute("SELECT id, source, created_at, body_md FROM kurisu_note_versions WHERE note_id = %s ORDER BY created_at DESC LIMIT %s",
                    (note_id, max(1, min(limit, 500))))
        return {"status": "ok", "items": [
            {"id": r["id"], "source": r["source"], "created_at": _iso(r["created_at"]), "words": mdparse.word_count(r["body_md"]),
             "title": mdparse.extract_title(r["body_md"])} for r in cur.fetchall()]}


def get_version(note_id: str, version_id: str) -> dict:
    """Devolve o texto de uma versão antiga da nota."""
    with _cursor() as cur:
        cur.execute("SELECT id, source, created_at, body_md FROM kurisu_note_versions WHERE id = %s AND note_id = %s", (version_id, note_id))
        r = cur.fetchone()
        if not r:
            return _err("Versão não encontrada.")
        return {"status": "ok", "version": {"id": r["id"], "source": r["source"], "created_at": _iso(r["created_at"]), "body_md": r["body_md"]}}


def restore_version(note_id: str, version_id: str, base_hash: str, undo: bool = False) -> dict:
    """Voltar o texto da nota a uma versão antiga. O texto atual vira uma versão (nada se perde)."""
    now = rules.now_utc()
    with _cursor() as cur:
        rec = journal.Recorder(cur, notes=[note_id]) if undo else None
        row = _fetch(cur, note_id, lock=True)
        if not row:
            return _err("Nota não encontrada.")
        if base_hash != row["content_hash"]:
            return _err("A nota mudou desde que você abriu o histórico. Recarregue e tente de novo.")
        cur.execute("SELECT body_md FROM kurisu_note_versions WHERE id = %s AND note_id = %s", (version_id, note_id))
        v = cur.fetchone()
        if not v:
            return _err("Versão não encontrada.")
        # force=True: o texto atual SEMPRE vira versão antes de voltar ao antigo — restaurar nunca perde nada.
        before = _snapshot(cur, row, "restore", now, force=True)
        _index(cur, note_id, v["body_md"], "restore", now)
        _sync_entity(cur, note_id, v["body_md"])
        if rec and v["body_md"] != row["body_md"]:
            rec.text(note_id, before, v["body_md"])
        return _with_undo({"status": "ok", "note": _full_by_id(cur, note_id)}, rec, "version_restore",
                          f"Restaurar uma versão de “{paths.title_from_path(row['path'])}”")


def prune_versions() -> dict:
    """Retenção: versões com mais de 90 dias ficam só a última de cada dia."""
    with _cursor() as cur:
        cur.execute(
            """DELETE FROM kurisu_note_versions
                WHERE created_at < NOW() - INTERVAL '90 days'
                  AND id NOT IN (SELECT DISTINCT ON (note_id, (created_at AT TIME ZONE 'America/Sao_Paulo')::date) id
                                   FROM kurisu_note_versions WHERE created_at < NOW() - INTERVAL '90 days'
                                  ORDER BY note_id, (created_at AT TIME ZONE 'America/Sao_Paulo')::date, created_at DESC)""")
        return {"status": "ok", "removed": cur.rowcount}


# ── pastas e árvore ──────────────────────────────────────────────────────────────────────────────────────────


# Consulta do explorador. A coluna `kind` diz qual editor o frontend abre e precisa seguir a MESMA regra dele:
# 1º desenho: linha `tipo: desenho` dentro do bloco `---` do topo, lida do texto cru (espelho de `isDrawingNote`, em
#    lib/excalidrawMd.ts — por isso `tipo: "desenho"`, com aspas, não conta); ou a marca `excalidraw-plugin` nas
#    propriedades, que é como o plugin do Obsidian reconhece os desenhos dele (`false` e `0` desligam a marca);
# 2º código: `tipo` igual a `codigo` nas propriedades já guardadas (coluna `frontmatter`);
# 3º o resto é texto.
# O texto é examinado dentro do banco: o corpo da nota nunca sai dele.
_FILES_SQL = r"""
SELECT n.id, n.folder, n.path, n.title, n.pinned,
       CASE WHEN position(E'\n---' IN h.rest) > 0
                 AND split_part(h.rest, E'\n---', 1) ~ '(^|\n)\s*tipo:\s*desenho\s*(\n|$)' THEN 'drawing'
            WHEN COALESCE(n.frontmatter ->> 'excalidraw-plugin', '') NOT IN ('', 'false', '0') THEN 'drawing'
            WHEN n.frontmatter ->> 'tipo' = 'codigo' THEN 'code'
            ELSE 'text'
       END AS kind
  FROM kurisu_notes n
 -- `rest` = o texto depois da linha `---` de abertura; nulo quando a nota não começa com ela.
 CROSS JOIN LATERAL (SELECT CASE WHEN n.body_md ~ '^---[ \t]*\r?\n'
                                 THEN regexp_replace(n.body_md, '^---[ \t]*\r?\n', '') END AS rest) h
 WHERE n.deleted_at IS NULL
 ORDER BY lower(n.path)
"""


def get_tree(space: str | None = None, include_files: bool = False) -> dict:
    """Árvore de pastas e de tags, com contagem de notas, e os totais (todas, sem tag, lixeira).

    Respeita a ordem manual (``kurisu_folder_prefs``/``kurisu_tag_prefs``). Com ``space`` (``personal``/``work``) só
    entram as notas e pastas daquele espaço (a pasta-mãe aparece se algum filho aparece); a lixeira conta tudo.

    Args:
        space: ``personal``/``work``; ``all`` ou vazio = sem filtro.
        include_files: Somar ``files``, a lista plana de TODOS os arquivos visíveis (spec 090, o explorador). Não tem
            teto, e o tamanho é sempre igual a ``counts.all``. Traz só metadados (e ``kind``: ``text``, ``code`` ou
            ``drawing``): nunca o texto nem a prévia.

    Returns:
        ``{"status", "folders", "tags", "counts"}`` e, com ``include_files``, ``files`` em ordem de caminho.
    """
    with _cursor() as cur:
        rank, spaces = _folder_prefs(cur)
        wanted = rules.clean_space(space)
        # A mesma consulta serve à contagem e à lista de arquivos: assim as duas nunca discordam. Quem não pediu os
        # arquivos continua lendo só as duas colunas de antes.
        cur.execute(_FILES_SQL if include_files else "SELECT id, folder FROM kurisu_notes WHERE deleted_at IS NULL")
        rows = cur.fetchall()
        # Filtro de espaço Trabalho/Pessoal: a nota herda o espaço da pasta (ver rules.effective_space).
        if wanted:
            rows = [r for r in rows if rules.effective_space(r["folder"], spaces) == wanted]
        ids = {r["id"] for r in rows}
        note_folders = [r["folder"] for r in rows]
        cur.execute("SELECT path FROM kurisu_folders")
        empty = [r["path"] for r in cur.fetchall()]
        if wanted:
            empty = [p for p in empty if rules.effective_space(p, spaces) == wanted]
        cur.execute("SELECT t.note_id, t.tag FROM kurisu_note_tags t JOIN kurisu_notes n ON n.id = t.note_id WHERE n.deleted_at IS NULL")
        by_note: dict[str, list[str]] = {}
        for r in cur.fetchall():
            if r["note_id"] in ids:
                by_note.setdefault(r["note_id"], []).append(r["tag"])
        cur.execute("SELECT count(*) AS n FROM kurisu_notes WHERE deleted_at IS NOT NULL")
        trash = cur.fetchone()["n"]
        # "Sem tag" = total menos as notas que aparecem em by_note (têm ao menos uma tag).
        total = len(note_folders)
        root = sum(1 for f in note_folders if not f)
        out = {"status": "ok", "folders": rules.build_folder_tree(note_folders, empty, rank, spaces),
               "tags": rules.build_tag_tree(by_note.values(), _tag_rank(cur)),
               "counts": {"all": total, "root": root, "untagged": total - len(by_note), "trash": trash}}
        if include_files:
            out["files"] = [dict(r) for r in rows]
        return out


def create_folder(path: str, undo: bool = False) -> dict:
    """Cria uma pasta vazia (registrada em ``kurisu_folders``) com o caminho validado."""
    path = "/".join(paths.split_path(path or ""))
    if not path:
        return _err("Dê um nome para a pasta.")
    err = paths.validate_folder(path)
    if err:
        return _err(err)
    with _cursor() as cur:
        rec = journal.Recorder(cur, folders=[path]) if undo else None
        cur.execute("INSERT INTO kurisu_folders (path) VALUES (%s) ON CONFLICT DO NOTHING", (path,))
        return _with_undo({"status": "ok", "path": path}, rec, "folder_create", f"Criar a pasta {path}")


def _notes_in_folder(cur, path: str) -> list[dict]:
    """Listar (travando) as notas vivas da pasta e de suas subpastas"""
    cur.execute("SELECT id, path, folder FROM kurisu_notes WHERE deleted_at IS NULL AND (folder = %s OR left(folder, %s) = %s) FOR UPDATE",
                (path, len(path) + 1, path + "/"))
    return cur.fetchall()


@_retry_deadlock
def rename_folder(path: str, new_path: str, undo: bool = False) -> dict:
    """Renomear ou mover uma pasta: todas as notas dentro (e subpastas) mudam de caminho numa transação."""
    path = "/".join(paths.split_path(path or ""))
    new_path = "/".join(paths.split_path(new_path or ""))
    if not path or not new_path:
        return _err("Informe a pasta e o novo nome.")
    for p in (path, new_path):
        err = paths.validate_folder(p)
        if err:
            return _err(err)
    if new_path == path:
        return {"status": "ok", "moved": 0, "undo_id": None} if undo else {"status": "ok", "moved": 0}
    # Mover para dentro de si mesma criaria um ciclo (A -> A/B), por isso é recusado.
    if new_path.startswith(path + "/"):
        return _err("Não dá para mover uma pasta para dentro dela mesma.")
    with _cursor() as cur:
        rec = journal.Recorder(cur, prefixes=[path, new_path]) if undo else None
        notes = _notes_in_folder(cur, path)
        if rec:
            rec.add_notes(n["id"] for n in notes)
        plan = [(n["id"], new_path + n["path"][len(path):]) for n in notes]
        ids = [i for i, _ in plan]
        if plan:
            cur.execute("SELECT lower(path) AS p FROM kurisu_notes WHERE deleted_at IS NULL AND lower(path) = ANY(%s) AND NOT (id = ANY(%s))",
                        ([p.lower() for _, p in plan], ids))
            # Tudo-ou-nada: se QUALQUER nota colidir com uma existente no destino, nada é movido.
            clash = cur.fetchone()
            if clash:
                return _err("Já existe uma nota com o mesmo nome na pasta de destino.")
        if rec:
            # Destinos que já existiam: o Desfazer tira deles o espaço que veio junto com a pasta movida.
            cur.execute("SELECT path FROM kurisu_folder_prefs WHERE space IS NOT NULL AND (path = %s OR left(path, %s) = %s)",
                        (path, len(path) + 1, path + "/"))
            targets = [new_path + r["path"][len(path):] for r in cur.fetchall()]
            rec.extra("existed", [p for p in targets if _folder_exists(cur, p)])
        now = rules.now_utc()
        _set_paths(cur, plan, now)
        # Só depois de TODAS terem o caminho novo: os links se resolvem contra o estado final.
        rewritten_links, rewritten_notes = _rewrite_inbound(cur, dict(plan), now, log=rec.rewrites if rec else None)
        _refresh_links(cur, dict(plan))
        _remember_untouched(cur, rec, dict(plan))
        cur.execute("SELECT path FROM kurisu_folders WHERE path = %s OR left(path, %s) = %s", (path, len(path) + 1, path + "/"))
        listed = [r["path"] for r in cur.fetchall()]
        # Apaga todas antes de inserir: em A/B → A, a subpasta A/B/B vira A/B e não pode ser levada junto com a antiga.
        cur.execute("DELETE FROM kurisu_folders WHERE path = ANY(%s)", (listed,))
        for old in listed:
            cur.execute("INSERT INTO kurisu_folders (path) VALUES (%s) ON CONFLICT DO NOTHING", (new_path + old[len(path):],))
        # Pasta vazia (sem notas) também precisa existir no destino, senão sumiria ao renomear.
        if not plan:
            cur.execute("INSERT INTO kurisu_folders (path) VALUES (%s) ON CONFLICT DO NOTHING", (new_path,))
        _move_folder_prefs(cur, path, new_path)
        out = {"status": "ok", "moved": len(plan), "rewritten_links": rewritten_links, "rewritten_notes": rewritten_notes}
        return _with_undo(out, rec, "folder_rename", f"Mover a pasta {path} para {new_path}")


def _move_folder_prefs(cur, path: str, new_path: str) -> None:
    """Levar a ordem e o espaço da pasta (e das subpastas) para o caminho novo, na transação da renomeação.

    Mudou de pasta-mãe: a posição da pasta movida deixa de valer (era entre as irmãs de antes) e ela volta à
    ordem alfabética; as subpastas mantêm a posição (continuam entre as mesmas irmãs). Se o destino já tinha
    preferência (mesclar com pasta existente), vale a do destino.
    """
    cur.execute("SELECT path, position, space FROM kurisu_folder_prefs WHERE path = %s OR left(path, %s) = %s",
                (path, len(path) + 1, path + "/"))
    rows = cur.fetchall()
    if not rows:
        return
    cur.execute("DELETE FROM kurisu_folder_prefs WHERE path = %s OR left(path, %s) = %s", (path, len(path) + 1, path + "/"))
    same_parent = paths.folder_of(path) == paths.folder_of(new_path)
    for r in rows:
        moved = new_path + r["path"][len(path):]
        position = r["position"] if (r["path"] != path or same_parent) else None
        if position is None and not r["space"]:
            continue
        cur.execute("INSERT INTO kurisu_folder_prefs (path, position, space) VALUES (%s, %s, %s) ON CONFLICT (path) DO NOTHING",
                    (moved, position, r["space"]))


def set_tree_order(kind: str, parent: str, ordered: list[str], undo: bool = False) -> dict:
    """Gravar a ordem manual de um grupo de irmãs (pastas ou tags): regrava a lista inteira, posições 0..n-1.

    Args:
        kind: ``'folder'`` ou ``'tag'``.
        parent: Caminho da mãe (``''`` = raiz); todas as de ``ordered`` têm de ser filhas diretas dela.
        ordered: Caminhos completos das irmãs, na ordem que o usuário quer.
    """
    if kind not in ("folder", "tag"):
        return _err("Tipo inválido: use 'folder' ou 'tag'.")
    parent = "/".join(paths.split_path(parent or ""))
    items = ["/".join(paths.split_path(p or "")) for p in (ordered or [])]
    if not items or len(items) > 500 or "" in items:
        return _err("Informe os itens a ordenar.")
    if len(set(items)) != len(items):
        return _err("A lista tem itens repetidos.")
    for it in items:
        if paths.folder_of(it) != parent:
            return _err("Só dá para ordenar itens que estão dentro da mesma pasta-mãe.")
        if kind == "folder":
            err = paths.validate_folder(it)
            if err:
                return _err(err)
    # Regrava a lista inteira (posições 0..n-1) em vez de "inserir no meio": simples e sem buracos.
    with _cursor() as cur:
        rec = journal.Recorder(cur, **{"folders" if kind == "folder" else "tags": items}) if undo else None
        for pos, it in enumerate(items):
            if kind == "folder":
                cur.execute("""INSERT INTO kurisu_folder_prefs (path, position) VALUES (%s, %s)
                               ON CONFLICT (path) DO UPDATE SET position = EXCLUDED.position""", (it, pos))
            else:
                cur.execute("""INSERT INTO kurisu_tag_prefs (tag, position) VALUES (%s, %s)
                               ON CONFLICT (tag) DO UPDATE SET position = EXCLUDED.position""", (it, pos))
        return _with_undo({"status": "ok", "kind": kind, "parent": parent, "count": len(items)}, rec, "tree_order",
                          f"Reordenar {'pastas' if kind == 'folder' else 'tags'}{f' em {parent}' if parent else ''}")


def _folder_exists(cur, path: str) -> bool:
    """Dizer se a pasta existe, por ter notas ou por estar cadastrada vazia"""
    cur.execute("""SELECT 1 FROM kurisu_notes WHERE deleted_at IS NULL AND (folder = %s OR left(folder, %s) = %s)
                   UNION ALL SELECT 1 FROM kurisu_folders WHERE path = %s OR left(path, %s) = %s LIMIT 1""",
                (path, len(path) + 1, path + "/", path, len(path) + 1, path + "/"))
    return cur.fetchone() is not None


def set_folder_space(path: str, space: str | None, undo: bool = False) -> dict:
    """Escolher o espaço (``'personal'``/``'work'``) de uma pasta; ``None`` = voltar a herdar da pasta-mãe.

    A raiz não tem espaço próprio (é sempre Pessoal). As notas e subpastas herdam enquanto não escolherem o delas.
    """
    path = "/".join(paths.split_path(path or ""))
    if not path:
        return _err("A raiz é sempre Pessoal: escolha uma pasta.")
    err = paths.validate_folder(path)
    if err:
        return _err(err)
    if space is not None and space not in rules.SPACES:
        return _err("Espaço inválido: use 'personal', 'work' ou nenhum (herdar).")
    with _cursor() as cur:
        rec = journal.Recorder(cur, folders=[path]) if undo else None
        if not _folder_exists(cur, path):
            return _err("Pasta não encontrada.")
        # None = voltar a herdar: limpa o espaço e, se a linha ficou sem nenhuma preferência, apaga a linha.
        if space is None:
            cur.execute("UPDATE kurisu_folder_prefs SET space = NULL WHERE path = %s", (path,))
            cur.execute("DELETE FROM kurisu_folder_prefs WHERE path = %s AND position IS NULL AND space IS NULL", (path,))
        else:
            cur.execute("""INSERT INTO kurisu_folder_prefs (path, space) VALUES (%s, %s)
                           ON CONFLICT (path) DO UPDATE SET space = EXCLUDED.space""", (path, space))
        _, spaces = _folder_prefs(cur)
        return _with_undo({"status": "ok", "path": path, "space": space, "effective_space": rules.effective_space(path, spaces)},
                          rec, "folder_space", f"Mudar o espaço da pasta {path}")


def delete_folder(path: str, confirm: bool = False, undo: bool = False) -> dict:
    """Apagar a pasta. Com notas dentro, exige ``confirm`` e as notas vão para a lixeira (não são destruídas)."""
    path = "/".join(paths.split_path(path or ""))
    if not path:
        return _err("Informe a pasta.")
    with _cursor() as cur:
        rec = journal.Recorder(cur, prefixes=[path]) if undo else None
        notes = _notes_in_folder(cur, path)
        if notes and not confirm:
            return _err(f"A pasta tem {len(notes)} nota(s). Confirme para mandá-las para a lixeira.")
        if rec:
            rec.add_notes(n["id"] for n in notes)
        # Apagar pasta nunca destrói notas: vão para a lixeira e podem ser restauradas.
        if notes:
            cur.execute("UPDATE kurisu_notes SET deleted_at = %s WHERE id = ANY(%s)", (rules.now_utc(), [n["id"] for n in notes]))
            links.release_links_to(cur, [n["id"] for n in notes])
        cur.execute("DELETE FROM kurisu_folders WHERE path = %s OR left(path, %s) = %s", (path, len(path) + 1, path + "/"))
        cur.execute("DELETE FROM kurisu_folder_prefs WHERE path = %s OR left(path, %s) = %s", (path, len(path) + 1, path + "/"))
        return _with_undo({"status": "ok", "trashed": len(notes)}, rec, "folder_trash", f"Excluir a pasta {path}")


# ── busca, seletor rápido e início ───────────────────────────────────────────────────────────────────────────


def search_notes(q: str, limit: int = 20, space: str | None = None) -> dict:
    """Busca por texto no título e no corpo (sem diferenciar acento nem maiúsculas), com trecho em volta."""
    # Sem termo pesquisável (vazio/só símbolos) devolve lista vazia em vez de varrer o banco inteiro.
    tsq = rules.tsquery_prefix(q or "")
    if not tsq:
        return {"status": "ok", "items": []}
    nq = paths.normalize(q)
    with _cursor() as cur:
        in_folders = _space_folders(cur, space)
        cur.execute(
            f"""SELECT {_LIST_COLS}, n.body_md,
                       ts_rank(n.search_vec, to_tsquery('portuguese', %s)) AS rank
                  FROM kurisu_notes n
                 WHERE n.deleted_at IS NULL AND (n.search_vec @@ to_tsquery('portuguese', %s) OR strpos(n.search_text, %s) > 0)
                   {"" if in_folders is None else "AND n.folder = ANY(%s)"}
                 -- Mais relevante primeiro; empate resolvido pela nota editada mais recentemente.
                 ORDER BY rank DESC, n.updated_at DESC LIMIT %s""",
            (tsq, tsq, nq, *([] if in_folders is None else [in_folders]), max(1, min(limit, 100))))
        rows = cur.fetchall()
        tags = _tags_by_note(cur, [r["id"] for r in rows])
        return {"status": "ok", "items": [{"note": _summary(r, tags.get(r["id"], [])), "snippet": rules.snippet(r["body_md"], q)} for r in rows]}


def quick_find(q: str = "", limit: int = 20, space: str | None = None) -> dict:
    """Seletor rápido (Ctrl+O): por título; sem texto, devolve as mais recentes."""
    nq = paths.normalize(q or "")
    limit = max(1, min(limit, 50))
    with _cursor() as cur:
        in_folders = _space_folders(cur, space)
        extra = "" if in_folders is None else " AND folder = ANY(%s)"
        tail = [] if in_folders is None else [in_folders]
        # Com texto: títulos que COMEÇAM com ele vêm antes dos que apenas o contêm.
        if nq:
            cur.execute(f"""SELECT id, title, path FROM kurisu_notes WHERE deleted_at IS NULL AND strpos(title_norm, %s) > 0{extra}
                           ORDER BY (strpos(title_norm, %s) = 1) DESC, updated_at DESC LIMIT %s""", (nq, *tail, nq, limit))
        else:
            cur.execute(f"SELECT id, title, path FROM kurisu_notes WHERE deleted_at IS NULL{extra} ORDER BY updated_at DESC LIMIT %s",
                        (*tail, limit))
        return {"status": "ok", "items": [dict(r) for r in cur.fetchall()]}


def home(space: str | None = None) -> dict:
    """Tela inicial: notas recentes, fixadas e totais (a lixeira conta tudo, sem filtro de espaço)."""
    with _cursor() as cur:
        in_folders = _space_folders(cur, space)
        extra = "" if in_folders is None else " AND n.folder = ANY(%s)"
        tail = [] if in_folders is None else [in_folders]
        cur.execute(f"SELECT {_LIST_COLS} FROM kurisu_notes n WHERE n.deleted_at IS NULL{extra} ORDER BY n.updated_at DESC LIMIT 8", tail)
        recent = cur.fetchall()
        cur.execute(f"SELECT {_LIST_COLS} FROM kurisu_notes n WHERE n.deleted_at IS NULL AND n.pinned{extra} ORDER BY n.updated_at DESC LIMIT 50", tail)
        pinned = cur.fetchall()
        tags = _tags_by_note(cur, list({r["id"] for r in [*recent, *pinned]}))
        cur.execute(f"SELECT count(*) FILTER (WHERE n.deleted_at IS NULL{extra}) AS notes, count(*) FILTER (WHERE n.deleted_at IS NOT NULL) AS trash FROM kurisu_notes n", tail)
        c = cur.fetchone()
        return {"status": "ok", "recent": [_summary(r, tags.get(r["id"], [])) for r in recent],
                "pinned": [_summary(r, tags.get(r["id"], [])) for r in pinned], "counts": {"notes": c["notes"], "trash": c["trash"]}}
