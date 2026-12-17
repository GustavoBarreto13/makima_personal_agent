"""Links do Caderno (spec 080, fatia 2) — SQL de baixo nível sobre ``kurisu_note_links`` e ``kurisu_note_refs``.

Tudo aqui recebe o ``cur`` do chamador (mesma transação do salvamento) e não importa ``tools.py`` (que importa este
módulo). A resolução de um ``[[link]]`` segue as regras do plano:

- ``[[Pasta/Nota]]`` casa pelo caminho (inteiro ou pelo final: ``Sub/Nota`` acha ``Pasta/Sub/Nota.md``);
- ``[[Nota]]`` casa pelo ``link_key`` (nome do arquivo); com nomes repetidos vence a nota da mesma pasta da
  origem e, depois, a mais antiga;
- sem nota correspondente o link fica **pendente** (``target_id`` NULL) e é resolvido quando ela aparecer.

Usage:
    >>> resolve_target(cur, "Pasta/Nota B", source_folder="")   # doctest: +SKIP
    'a1b2…'
"""

from __future__ import annotations

import unicodedata

import psycopg2.extras

from agents.kurisu.notes import mdparse, paths


# (auxiliar) Normaliza acentos para a forma NFC e põe em minúsculas, para "Café" digitado de dois jeitos ser o mesmo.
def _nfc_lower(text: str) -> str:
    return unicodedata.normalize("NFC", text or "").lower()


def key_of_path(path: str) -> str:
    """``link_key`` de uma nota a partir do caminho do arquivo."""
    return mdparse.link_key(paths.title_from_path(path))


def resolve_target(cur, target: str, source_folder: str = "") -> str | None:
    """Id da nota ativa a que ``[[target]]`` se refere, ou ``None`` se não existe."""
    # 1) acha as candidatas pelo nome do arquivo (link_key); 2) se o link traz pasta, exige o caminho; 3) senão prefere a nota da mesma pasta.
    key = mdparse.link_key(target)
    if not key:
        return None
    cur.execute(
        "SELECT id, path, folder FROM kurisu_notes WHERE link_key = %s AND deleted_at IS NULL ORDER BY created_at, id", (key,))
    rows = cur.fetchall()
    if not rows:
        return None
    # Normaliza separador de caminho (Windows/Unix) para detectar se o link especifica pasta.
    wanted = (target or "").strip().replace("\\", "/")
    if "/" in wanted:
        want = _nfc_lower(wanted)
        if not want.endswith(".md"):
            want += ".md"
        # Aceita caminho completo ou sufixo de pasta ("Sub/Nota" casa "Pasta/Sub/Nota.md").
        hit = [r for r in rows if _nfc_lower(r["path"]) == want or _nfc_lower(r["path"]).endswith("/" + want)]
        return hit[0]["id"] if hit else None
    # Sem pasta explícita: prioriza nota na mesma pasta da origem; senão cai na mais antiga (ORDER BY created_at).
    same = [r for r in rows if r["folder"] == source_folder]
    return (same or rows)[0]["id"]


def is_ambiguous(cur, key: str, note_id: str) -> bool:
    """Existe outra nota ativa (diferente de ``note_id``) com o mesmo nome de arquivo?"""
    cur.execute("SELECT 1 FROM kurisu_notes WHERE link_key = %s AND deleted_at IS NULL AND id <> %s LIMIT 1", (key, note_id))
    return cur.fetchone() is not None


def write_links(cur, note_id: str, body: str, folder: str) -> int:
    """Regravar os links da nota a partir do texto (apaga e insere). Devolve quantos links distintos ficaram."""
    # Estratégia "apaga e regrava": mais simples que diffar e sempre reflete o texto atual da nota (tudo na transação do salvamento).
    cur.execute("DELETE FROM kurisu_note_links WHERE source_id = %s", (note_id,))
    rows: list[tuple] = []
    seen: set[tuple] = set()
    resolved: dict[str, str | None] = {}
    for link in mdparse.extract_links(body):
        target = link["target"]
        if not target:
            continue  # [[#Título]] aponta para a própria nota
        if paths.is_attachment_target(target):
            continue  # ![[anexos/x.png]] é um arquivo, não uma nota: não vira link pendente nem entra nos backlinks
        kind = "embed" if link["embed"] else "wikilink"
        heading = link["heading"] or ""
        # O mesmo alvo repetido no texto conta uma vez só (por tipo e cabeçalho), senão os backlinks viram lista duplicada.
        ident = (target, kind, heading)
        if ident in seen:
            continue
        seen.add(ident)
        if target not in resolved:
            resolved[target] = resolve_target(cur, target, folder)
        rows.append((note_id, resolved[target], target, mdparse.link_key(target), kind, heading, link["context"]))
    if rows:
        psycopg2.extras.execute_values(
            cur,
            "INSERT INTO kurisu_note_links (source_id, target_id, target_text, link_key, kind, heading, context) VALUES %s",
            rows,
        )
    return len(rows)


def write_refs(cur, note_id: str, body: str) -> int:
    """Regravar as referências a itens de outros agentes (``[Rótulo](agente:tipo:id)``)."""
    cur.execute("DELETE FROM kurisu_note_refs WHERE note_id = %s", (note_id,))
    refs = mdparse.extract_refs(body)
    if refs:
        psycopg2.extras.execute_values(
            cur,
            "INSERT INTO kurisu_note_refs (note_id, agent, entity_type, entity_id, label) VALUES %s ON CONFLICT DO NOTHING",
            [(note_id, r["agent"], r["entity_type"], r["entity_id"], r["label"]) for r in refs],
        )
    return len(refs)


def resolve_pending(cur, key: str) -> int:
    """Uma nota com ``link_key = key`` apareceu (criada, renomeada ou restaurada): ligar os links pendentes a ela."""
    if not key:
        return 0
    cur.execute(
        """SELECT l.source_id, l.target_text, l.kind, l.heading, n.folder
             FROM kurisu_note_links l JOIN kurisu_notes n ON n.id = l.source_id
            WHERE l.target_id IS NULL AND l.link_key = %s AND n.deleted_at IS NULL""", (key,))
    # Reavalia cada link pendente usando a pasta da nota de origem para respeitar a regra de proximidade.
    done = 0
    for r in cur.fetchall():
        target_id = resolve_target(cur, r["target_text"], r["folder"])
        if target_id:
            cur.execute(
                "UPDATE kurisu_note_links SET target_id = %s WHERE source_id = %s AND target_text = %s AND kind = %s AND heading = %s",
                (target_id, r["source_id"], r["target_text"], r["kind"], r["heading"]))
            done += 1
    return done


def release_links_to(cur, note_id: str) -> None:
    """A nota foi para a lixeira: os links que apontavam para ela voltam a ficar pendentes."""
    cur.execute("UPDATE kurisu_note_links SET target_id = NULL WHERE target_id = %s", (note_id,))


def inbound_targets(cur, note_id: str) -> dict[str, set[str]]:
    """``{id da nota de origem: {textos de alvo escritos}}`` dos links que apontam para ``note_id``."""
    cur.execute(
        """SELECT l.source_id, l.target_text FROM kurisu_note_links l JOIN kurisu_notes n ON n.id = l.source_id
            WHERE l.target_id = %s AND n.deleted_at IS NULL""", (note_id,))
    out: dict[str, set[str]] = {}
    for r in cur.fetchall():
        out.setdefault(r["source_id"], set()).add(r["target_text"])
    return out


def link_text_for(cur, old_target: str, note_id: str, new_path: str) -> str:
    """Como reescrever um link que apontava para a nota agora em ``new_path``.

    Quem escrevia o caminho continua com o caminho completo (sem ``.md``); quem escrevia só o nome continua só com o
    nome, a não ser que ele passe a ser ambíguo — aí vira o caminho completo.
    """
    # Remove a extensão `.md` do caminho completo para manter o padrão de wikilink.
    stem = paths.title_from_path(new_path)
    full = new_path[:-3] if new_path.lower().endswith(".md") else new_path
    if "/" in (old_target or "").replace("\\", "/"):
        return full
    # Só qualifica com pasta quando o novo nome colide com outra nota ativa.
    return full if is_ambiguous(cur, mdparse.link_key(stem), note_id) else stem
