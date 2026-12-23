"""Conexões do Caderno (spec 080, fatia 2): backlinks, menções sem link, sugestões, nota do dia e modelos.

Fica separado de ``tools.py`` (que cuida de gravar e renomear) e importa dele — nunca o contrário. Mesmo contrato:
cada função devolve ``{"status": "ok" | "error", ...}`` com mensagem em português.

Usage:
    >>> from agents.kurisu.notes.tools_links import backlinks, daily_note
    >>> backlinks(note_id)["items"][0]["links"][0]["context"]   # doctest: +SKIP
    'Veja [[Limites]] antes da prova'
"""

from __future__ import annotations

import re
from datetime import datetime

from agents.kurisu.notes import journal, links, mdparse, paths, rules, templates
from agents.kurisu.notes.tools import (
    _cursor, _err, _fetch, _find_template, _full_by_id, _index, _insert_note, _iso, _snapshot, _summary, _sync_people, _taken, _tags_by_note, _with_undo,
)

# Formato AAAA-MM-DD; a validação real da data (ex.: 30/02) é feita depois com strptime.
_ISO_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _brief(row: dict) -> dict:
    """Resumo mínimo de uma nota (id, título, caminho, pasta, data) usado nas listas deste módulo."""
    return {"id": row["id"], "title": row["title"], "path": row["path"], "folder": row["folder"], "updated_at": _iso(row["updated_at"])}


# ── backlinks e menções ──────────────────────────────────────────────────────────────────────────────────────


def backlinks(note_id: str) -> dict:
    """Quem aponta para a nota: uma entrada por nota de origem, com a linha em volta de cada link."""
    with _cursor() as cur:
        if not _fetch(cur, note_id):
            return _err("Nota não encontrada.")
        cur.execute(
            """SELECT n.id, n.title, n.path, n.folder, n.updated_at, l.kind, l.heading, l.context
                 FROM kurisu_note_links l JOIN kurisu_notes n ON n.id = l.source_id
                -- Fora da lixeira e sem contar a nota linkando a si mesma.
                WHERE l.target_id = %s AND n.deleted_at IS NULL AND l.source_id <> %s
                ORDER BY n.updated_at DESC, n.id, l.heading, l.target_text""", (note_id, note_id))
        grouped: dict[str, dict] = {}
        for r in cur.fetchall():
            # Uma entrada por nota de origem, mesmo que ela linke várias vezes (cada link vira um item em `links`).
            item = grouped.setdefault(r["id"], {"note": _brief(r), "links": []})
            item["links"].append({"kind": r["kind"], "heading": r["heading"] or None, "context": r["context"]})
        return {"status": "ok", "items": list(grouped.values())}


# Títulos que o próprio Caderno dá a uma nota ainda sem nome: citá-los não é citar a nota.
_PLACEHOLDER_NAMES = {"sem titulo", "untitled"}


def _name_phrases(row: dict) -> list[str]:
    """Frases que contam como "citar esta nota": o título e o nome do arquivo (menos o título-padrão)."""
    out: list[str] = []
    for p in (row["title"], paths.title_from_path(row["path"])):
        # Título-padrão ("Sem título") não é um nome real: achar isso no texto seria falso positivo.
        if p and paths.normalize(p).strip() in _PLACEHOLDER_NAMES:
            continue
        if p and len(p.strip()) >= 3 and p.strip().lower() not in {o.lower() for o in out}:
            out.append(p.strip())
    return out


def unlinked_mentions(note_id: str, limit: int = 50) -> dict:
    """Trechos de outras notas que escrevem o título (ou o nome do arquivo) desta nota **sem** linkar."""
    with _cursor() as cur:
        row = _fetch(cur, note_id)
        if not row:
            return _err("Nota não encontrada.")
        phrases = _name_phrases(row)
        if not phrases:
            return {"status": "ok", "items": []}
        # Pré-filtro barato no banco (strpos em `search_text` normalizado); a conferência exata é feita em Python.
        wanted = [paths.normalize(p) for p in phrases]
        cur.execute(
            """SELECT id, title, path, folder, updated_at, body_md, content_hash FROM kurisu_notes
                WHERE deleted_at IS NULL AND id <> %s AND (""" + " OR ".join(["strpos(search_text, %s) > 0"] * len(wanted)) + """)
                ORDER BY updated_at DESC LIMIT 200""", (note_id, *wanted))
        items = []
        for r in cur.fetchall():
            found = mdparse.find_mentions(r["body_md"], phrases)
            if found:
                items.append({"note": {**_brief(r), "content_hash": r["content_hash"]}, "mentions": [
                    {k: m[k] for k in ("start", "end", "text", "context")} for m in found]})
            if len(items) >= limit:
                break
        return {"status": "ok", "items": items}


def link_mention(note_id: str, source_id: str, base_hash: str, start: int | None = None, end: int | None = None,
                 all_mentions: bool = False, undo: bool = False) -> dict:
    """Transformar menção(ões) em ``[[link]]`` na nota ``source_id``.

    Args:
        note_id: A nota citada (o alvo do link).
        source_id: A nota onde está a menção.
        base_hash: Hash do texto de ``source_id`` que o cliente viu; se mudou, nada é alterado.
        start, end: Posição da menção (de ``unlinked_mentions``). Sem eles, use ``all_mentions``.
        all_mentions: Linkar todas as menções dessa nota de uma vez.
    """
    now = rules.now_utc()
    with _cursor() as cur:
        rec = journal.Recorder(cur, notes=[source_id]) if undo else None
        target = _fetch(cur, note_id)
        if not target:
            return _err("Nota não encontrada.")
        src = _fetch(cur, source_id, lock=True)
        if not src:
            return _err("A nota onde está a menção não foi encontrada.")
        # Trava otimista: se o texto mudou desde que o painel foi aberto, as posições start/end já não valem.
        if base_hash != src["content_hash"]:
            return _err("A nota mudou desde que você abriu o painel. Recarregue e tente de novo.")
        found = mdparse.find_mentions(src["body_md"], _name_phrases(target))
        chosen = found if all_mentions else [m for m in found if m["start"] == start and m["end"] == end]
        if not chosen:
            return _err("Não achei mais essa menção no texto.")
        text_for_link = links.link_text_for("", target["path"], bool(links.ambiguous(cur, {note_id: target["path"]})))
        body = src["body_md"]
        # De trás para frente: trocar o trecho final primeiro não desloca as posições dos anteriores.
        for m in reversed(chosen):
            body = mdparse.wrap_mention(body, m["start"], m["end"], text_for_link)
        # Guarda a versão anterior (histórico) e reindexa links/tags na mesma transação.
        version_id = _snapshot(cur, src, "web", now, force=rec is not None)
        _index(cur, source_id, body, "web", now)
        if rec:
            rec.text(source_id, version_id, body)
            rec.extra("mention_target", note_id)
            rec.extra("source_title", paths.title_from_path(src["path"]))
        cur.execute("SELECT * FROM kurisu_notes WHERE id = %s", (source_id,))
        out = {"status": "ok", "linked": len(chosen), "note": _summary(cur.fetchone(), _tags_by_note(cur, [source_id]).get(source_id, []))}
        return _with_undo(out, rec, "mention_link", f"Linkar “{paths.title_from_path(target['path'])}” em “{paths.title_from_path(src['path'])}”")


# ── sugestões e resolução (autocomplete do `[[` e clique no link) ────────────────────────────────────────────


def suggest_notes(q: str = "", limit: int = 8) -> dict:
    """Notas para o autocomplete do ``[[``: prefixo antes de trecho, recentes primeiro.

    Cada item traz ``insert`` (o que vai entre os colchetes): o nome do arquivo, ou o caminho completo quando há
    duas notas com o mesmo nome.
    """
    nq = paths.normalize(q or "")
    # Teto de 30 resultados: o autocomplete precisa ser rápido e curto.
    limit = max(1, min(int(limit), 30))
    with _cursor() as cur:
        cur.execute("SELECT id, title, path, folder, link_key, updated_at FROM kurisu_notes WHERE deleted_at IS NULL ORDER BY updated_at DESC LIMIT 1000")
        ranked: list[tuple[float, dict]] = []
        for r in cur.fetchall():
            name = paths.title_from_path(r["path"])
            scores = [s for s in (_rank(nq, paths.normalize(name)), _rank(nq, paths.normalize(r["title"]))) if s is not None]
            if scores:
                ranked.append((min(scores), r))
        ranked.sort(key=lambda x: x[0])  # estável: a ordem por recência dentro de cada faixa se mantém
        top = [r for _, r in ranked[:limit]]
        # Nomes repetidos: nesses casos o autocomplete insere o caminho completo para o link não ficar ambíguo.
        dupes: set[str] = set()
        if top:
            cur.execute("SELECT link_key FROM kurisu_notes WHERE deleted_at IS NULL AND link_key = ANY(%s) GROUP BY link_key HAVING count(*) > 1",
                        ([r["link_key"] for r in top],))
            dupes = {x["link_key"] for x in cur.fetchall()}
        items = []
        for r in top:
            full = r["path"][:-3] if r["path"].lower().endswith(".md") else r["path"]
            ambiguous = r["link_key"] in dupes
            items.append({**_brief(r), "name": paths.title_from_path(r["path"]), "insert": full if ambiguous else paths.title_from_path(r["path"]),
                          "ambiguous": ambiguous})
        return {"status": "ok", "items": items}


def _rank(query: str, text: str) -> float | None:
    """Pontua o quanto o texto combina com a busca (0 = vazio; ``None`` = não combina)."""
    if not query:
        return 0.0
    i = text.find(query)
    if i < 0:
        return None
    return 0.0 if i == 0 else 1.0 + i / 1000


def resolve_link(target: str, from_id: str | None = None) -> dict:
    """A que nota ``[[target]]`` se refere (a partir da pasta da nota ``from_id``)? ``note`` é ``None`` se não existe."""
    with _cursor() as cur:
        folder = ""
        if from_id:
            src = _fetch(cur, from_id)
            folder = src["folder"] if src else ""
        found = links.resolve_target(cur, target, folder)
        if not found:
            return {"status": "ok", "note": None}
        cur.execute("SELECT id, title, path, folder, updated_at FROM kurisu_notes WHERE id = %s", (found,))
        return {"status": "ok", "note": _brief(cur.fetchone())}


# ── nota do dia e modelos ────────────────────────────────────────────────────────────────────────────────────


def _today_sp() -> str:
    """Data de hoje em America/Sao_Paulo (AAAA-MM-DD), nunca a do servidor em UTC."""
    return datetime.now(rules.SP).strftime("%Y-%m-%d")


def daily_note(day: str | None = None, undo: bool = False) -> dict:
    """A nota do dia (``Notas do dia/AAAA-MM-DD.md``); cria na primeira vez, usando o modelo "Nota do dia".

    Idempotente: pedir de novo devolve a mesma nota. Fica separada do diário da Violet.
    """
    day = (day or "").strip() or _today_sp()
    if not _ISO_DAY.match(day):
        return _err("Data inválida. Use AAAA-MM-DD.")
    try:
        when = datetime.strptime(day, "%Y-%m-%d")
    except ValueError:
        return _err("Essa data não existe.")
    path = templates.daily_path(day)
    now = rules.now_utc()
    with _cursor() as cur:
        cur.execute("SELECT id FROM kurisu_notes WHERE deleted_at IS NULL AND lower(path) = %s", (path.lower(),))
        # Idempotente: se a nota do dia já existe devolve a mesma, em vez de criar outra.
        hit = cur.fetchone()
        if hit:
            same = {"status": "ok", "created": False, "note": _full_by_id(cur, hit["id"])}
            return {**same, "undo_id": None} if undo else same
        rec = journal.Recorder(cur) if undo else None
        model = _find_template(cur, templates.DAILY_TEMPLATE)
        # Usa o modelo do usuário (editável na pasta Modelos); sem ele, cai no modelo embutido.
        raw = model["body_md"] if model else templates.SEED[templates.DAILY_TEMPLATE]
        local = now.astimezone(rules.SP)
        body = templates.render(raw, day, when.replace(hour=local.hour, minute=local.minute))
        note_id = _insert_note(cur, path, body, "web", now, follow_title=False)  # o nome é a data, não o título
        return _with_undo({"status": "ok", "created": True, "note": _full_by_id(cur, note_id)}, rec, "note_create", f"Criar “{day}”", created=note_id)


def _seed_group(cur, now: datetime, meta_key: str, models: dict[str, str]) -> None:
    """Cria um grupo de modelos de exemplo uma única vez (a chave em ``kurisu_meta`` marca que já foi feito)."""
    # Truque do "só uma vez": o INSERT só devolve a chave na primeira execução; nas seguintes retorna nada.
    cur.execute("INSERT INTO kurisu_meta (key, value) VALUES (%s, 'true') ON CONFLICT (key) DO NOTHING RETURNING key", (meta_key,))
    if not cur.fetchone():
        return
    for name, body in models.items():
        wanted = paths.join_path(templates.TEMPLATES_FOLDER, paths.with_md(paths.safe_filename(name)))
        cur.execute("SELECT 1 FROM kurisu_notes WHERE deleted_at IS NULL AND lower(path) = %s", (wanted.lower(),))
        # Se já existe uma nota com esse caminho, respeita a do usuário e não sobrescreve.
        if cur.fetchone():
            continue
        _insert_note(cur, wanted, body, "web", now, follow_title=False)


def _seed_templates(cur, now: datetime) -> None:
    """Semeia os modelos de exemplo: os básicos na 1ª vez e os técnicos na 1ª vez em que existirem. Depois são notas
    comuns (nunca recria o que a pessoa apagou)."""
    _seed_group(cur, now, "templates_seeded", templates.SEED)
    _seed_group(cur, now, "templates_seeded_tech", templates.TECH_SEED)


def list_templates() -> dict:
    """Modelos disponíveis (notas da pasta ``Modelos/``)."""
    with _cursor() as cur:
        _seed_templates(cur, rules.now_utc())
        cur.execute("SELECT id, title, path, folder, preview, updated_at FROM kurisu_notes WHERE deleted_at IS NULL AND folder = %s ORDER BY lower(path)",
                    (templates.TEMPLATES_FOLDER,))
        return {"status": "ok", "items": [{**_brief(r), "name": paths.title_from_path(r["path"]), "preview": r["preview"]} for r in cur.fetchall()]}


def render_template(template_id: str, title: str = "") -> dict:
    """Texto de um modelo com ``{{title}}``, ``{{date}}`` e ``{{time}}`` trocados — para inserir no cursor de uma nota aberta."""
    with _cursor() as cur:
        row = _find_template(cur, template_id)
        if not row:
            return _err("Modelo não encontrado.")
        return {"status": "ok", "text": templates.render(row["body_md"], (title or "").strip() or "Sem título", rules.now_utc().astimezone(rules.SP))}


def save_as_template(note_id: str, name: str | None = None, undo: bool = False) -> dict:
    """Guardar uma cópia da nota como modelo (o primeiro ``# Título`` vira ``{{title}}``)."""
    now = rules.now_utc()
    with _cursor() as cur:
        rec = journal.Recorder(cur) if undo else None
        row = _fetch(cur, note_id)
        if not row:
            return _err("Nota não encontrada.")
        stem = paths.safe_filename((name or "").strip() or paths.title_from_path(row["path"]))
        # O primeiro título vira {{title}} para o modelo servir a qualquer nota nova.
        body = re.sub(r"^#\s+.+$", "# {{title}}", row["body_md"], count=1, flags=re.M)
        wanted = paths.join_path(templates.TEMPLATES_FOLDER, paths.with_md(stem))
        path = paths.unique_path(_taken(cur, wanted), wanted)
        new_id = _insert_note(cur, path, body, "web", now, follow_title=False)
        return _with_undo({"status": "ok", "note": _full_by_id(cur, new_id)}, rec, "note_create",
                          f"Criar o modelo “{paths.title_from_path(path)}”", created=new_id)


# ── pessoas (ganchos do provedor da Komi) ────────────────────────────────────────────────────────────────────


def strip_person_mention(person_id: str, note_id: str) -> bool:
    """Tirar a pessoa do TEXTO da nota (``@[Bia](komi:id)`` → ``Bia``). ``True`` se o texto mudou."""
    # Troca "@[Bia](komi:ID)" por só "Bia": a pessoa sai do vínculo, mas o texto continua legível.
    pattern = re.compile(r"@\[([^\]\n]{1,80})\]\(komi:%s\)" % re.escape(str(person_id)))
    now = rules.now_utc()
    with _cursor() as cur:
        row = _fetch(cur, note_id, lock=True)
        if not row:
            return False
        body = pattern.sub(r"\1", row["body_md"])
        if body == row["body_md"]:
            return False
        _snapshot(cur, row, "agent", now)
        _index(cur, note_id, body, "agent", now)
        return True


def rewrite_person_mentions(drop_id: str, keep_id: str, keep_name: str) -> int:
    """Duas pessoas foram mescladas: apontar as menções das notas para a que ficou. Devolve quantas notas mudaram."""
    from agents.komi.integration import replace_mention_id  # noqa: PLC0415

    now = rules.now_utc()
    changed = 0
    with _cursor() as cur:
        cur.execute("SELECT id FROM kurisu_notes WHERE has_people AND body_md LIKE %s ORDER BY id", (f"%(komi:{drop_id})%",))
        for r in cur.fetchall():
            # Inclui notas na lixeira: se forem restauradas depois, a menção não pode apontar para a pessoa apagada.
            row = _fetch(cur, r["id"], lock=True) or _fetch(cur, r["id"], trashed=True, lock=True)
            if not row:
                continue
            body = replace_mention_id(row["body_md"], drop_id, keep_id, keep_name)
            if body != row["body_md"]:
                _snapshot(cur, row, "agent", now)
                _index(cur, row["id"], body, "agent", now)
                changed += 1
    return changed


# ── migração 1 → 2 (chamada por schema.ensure_schema, sob o lock consultivo) ─────────────────────────────────


def migrate_v2(cur) -> int:
    """Notas da fatia 1 ganham ``link_key``/``follow_title`` e têm links, referências e pessoas indexados.

    Não mexe em ``updated_at`` nem em ``last_source`` (não é uma edição do usuário). Devolve quantas notas passou.
    """
    cur.execute("SELECT id, path, title, folder, body_md FROM kurisu_notes")
    rows = cur.fetchall()
    for r in rows:
        stem = paths.title_from_path(r["path"])
        cur.execute("UPDATE kurisu_notes SET link_key = %s, follow_title = %s WHERE id = %s",
                    (links.key_of_path(r["path"]), paths.safe_filename(r["title"]).lower() == stem.lower(), r["id"]))
    # Só depois de todas terem a chave: os links se resolvem contra o conjunto completo.
    links.write_links(cur, [(r["id"], r["body_md"], r["folder"]) for r in rows])
    links.write_refs(cur, [(r["id"], r["body_md"]) for r in rows])
    for r in rows:
        people = [p["id"] for p in mdparse.extract_people(r["body_md"])]
        if people:
            _sync_people(cur, r["id"], people, False)
    return len(rows)
