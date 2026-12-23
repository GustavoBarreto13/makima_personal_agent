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
from typing import Iterable

import psycopg2.extras

from agents.kurisu.notes import mdparse, paths

BATCH = 1000   # linhas por INSERT/UPDATE em lote (o padrão do psycopg2 é 100)


# (auxiliar) Normaliza acentos para a forma NFC e põe em minúsculas, para "Café" digitado de dois jeitos ser o mesmo.
def _nfc_lower(text: str) -> str:
    return unicodedata.normalize("NFC", text or "").lower()


def key_of_path(path: str) -> str:
    """``link_key`` de uma nota a partir do caminho do arquivo."""
    return mdparse.link_key(paths.title_from_path(path))


def _candidates(cur, keys: Iterable[str]) -> dict[str, list[dict]]:
    """Notas ativas por nome de arquivo (``link_key``), da mais antiga para a mais nova, numa consulta só."""
    wanted = sorted({k for k in keys if k})
    out: dict[str, list[dict]] = {}
    if wanted:
        cur.execute("SELECT id, path, folder, link_key FROM kurisu_notes WHERE link_key = ANY(%s) AND deleted_at IS NULL"
                    " ORDER BY created_at, id", (wanted,))
        for r in cur.fetchall():
            out.setdefault(r["link_key"], []).append(r)
    return out


def _pick(rows: list[dict], target: str, source_folder: str) -> str | None:
    """Escolher, entre as notas de mesmo nome, a que ``[[target]]`` cita (as regras estão no topo do módulo)."""
    if not rows:
        return None
    # Normaliza separador de caminho (Windows/Unix) para detectar se o link especifica pasta.
    wanted = (target or "").strip().replace("\\", "/")
    if "/" in wanted:
        want = _nfc_lower(wanted)
        if not want.endswith(".md"):
            want += ".md"
        # Aceita caminho completo ou sufixo de pasta ("Sub/Nota" casa "Pasta/Sub/Nota.md").
        return next((r["id"] for r in rows if ("/" + _nfc_lower(r["path"])).endswith("/" + want)), None)
    # Sem pasta explícita: prioriza nota na mesma pasta da origem; senão cai na mais antiga (ORDER BY created_at).
    return next((r["id"] for r in rows if r["folder"] == source_folder), rows[0]["id"])


def resolve_target(cur, target: str, source_folder: str = "") -> str | None:
    """Id da nota ativa a que ``[[target]]`` se refere, ou ``None`` se não existe."""
    key = mdparse.link_key(target)
    return _pick(_candidates(cur, [key]).get(key, []), target, source_folder)


def write_links(cur, notes: list[tuple[str, str, str]]) -> None:
    """Regravar os links de uma ou mais notas a partir do texto (apaga e insere).

    O número de consultas não depende de quantas notas vêm: nota a nota, mover uma pasta de 2.500 levava ~30 s.

    Args:
        notes: ``[(id, texto, pasta)]``.
    """
    if not notes:
        return
    # Estratégia "apaga e regrava": mais simples que diffar e sempre reflete o texto atual da nota (tudo na transação do salvamento).
    cur.execute("DELETE FROM kurisu_note_links WHERE source_id = ANY(%s)", ([n[0] for n in notes],))
    # (nota, alvo, tipo, título) → (pasta da nota, trecho). O mesmo alvo repetido no texto conta uma vez só, senão os
    # backlinks viram lista duplicada; vale o trecho da primeira vez.
    found: dict[tuple[str, str, str, str], tuple[str, str]] = {}
    for note_id, body, folder in notes:
        for link in mdparse.extract_links(body):
            target = link["target"]
            # [[#Título]] aponta para a própria nota; ![[anexos/x.png]] é um arquivo, não uma nota: nenhum dos dois é link.
            if target and not paths.is_attachment_target(target):
                ident = (note_id, target, "embed" if link["embed"] else "wikilink", link["heading"] or "")
                found.setdefault(ident, (folder, link["context"]))
    if not found:
        return
    keys = {target: mdparse.link_key(target) for _, target, _, _ in found}
    rows = _candidates(cur, keys.values())
    psycopg2.extras.execute_values(
        cur,
        "INSERT INTO kurisu_note_links (source_id, target_id, target_text, link_key, kind, heading, context) VALUES %s",
        [(note_id, _pick(rows.get(keys[target], []), target, folder), target, keys[target], kind, heading, context)
         for (note_id, target, kind, heading), (folder, context) in found.items()],
        page_size=BATCH,
    )


def write_refs(cur, notes: list[tuple[str, str]]) -> None:
    """Regravar as referências a itens de outros agentes (``[Rótulo](agente:tipo:id)``) de uma ou mais notas ``(id, texto)``."""
    cur.execute("DELETE FROM kurisu_note_refs WHERE note_id = ANY(%s)", ([n[0] for n in notes],))
    refs = [(note_id, r["agent"], r["entity_type"], r["entity_id"], r["label"]) for note_id, body in notes for r in mdparse.extract_refs(body)]
    if refs:
        psycopg2.extras.execute_values(
            cur,
            "INSERT INTO kurisu_note_refs (note_id, agent, entity_type, entity_id, label) VALUES %s ON CONFLICT DO NOTHING",
            refs,
            page_size=BATCH,
        )


def resolve_pending(cur, keys: Iterable[str]) -> None:
    """Notas com estes ``link_key`` apareceram (criadas, renomeadas ou restauradas): ligar os links pendentes a elas."""
    wanted = sorted({k for k in keys if k})
    if not wanted:
        return
    cur.execute(
        """SELECT l.source_id, l.target_text, l.link_key, l.kind, l.heading, n.folder
             FROM kurisu_note_links l JOIN kurisu_notes n ON n.id = l.source_id
            WHERE l.target_id IS NULL AND l.link_key = ANY(%s) AND n.deleted_at IS NULL""", (wanted,))
    pending = cur.fetchall()
    # Reavalia cada link pendente usando a pasta da nota de origem para respeitar a regra de proximidade.
    rows = _candidates(cur, {r["link_key"] for r in pending})
    hits = [(r["source_id"], r["target_text"], r["kind"], r["heading"], target_id) for r in pending
            if (target_id := _pick(rows.get(r["link_key"], []), r["target_text"], r["folder"]))]
    if hits:
        psycopg2.extras.execute_values(
            cur,
            """UPDATE kurisu_note_links l SET target_id = v.target_id
                 FROM (VALUES %s) AS v(source_id, target_text, kind, heading, target_id)
                WHERE l.source_id = v.source_id AND l.target_text = v.target_text AND l.kind = v.kind AND l.heading = v.heading""",
            hits,
            page_size=BATCH,
        )


def release_links_to(cur, note_ids: list[str]) -> None:
    """As notas foram para a lixeira: os links que apontavam para elas voltam a ficar pendentes."""
    cur.execute("UPDATE kurisu_note_links SET target_id = NULL WHERE target_id = ANY(%s)", (note_ids,))


def inbound_targets(cur, note_ids: list[str]) -> dict[str, dict[str, str]]:
    """``{id da nota de origem: {alvo como foi escrito: id da nota citada}}`` dos links que apontam para ``note_ids``."""
    cur.execute(
        """SELECT l.source_id, l.target_text, l.target_id FROM kurisu_note_links l JOIN kurisu_notes n ON n.id = l.source_id
            WHERE l.target_id = ANY(%s) AND n.deleted_at IS NULL""", (note_ids,))
    out: dict[str, dict[str, str]] = {}
    for r in cur.fetchall():
        out.setdefault(r["source_id"], {})[r["target_text"]] = r["target_id"]
    return out


def ambiguous(cur, moved: dict[str, str]) -> set[str]:
    """Das notas ``{id: caminho}``, as que dividem o nome do arquivo com outra nota ativa."""
    keys = {note_id: key_of_path(path) for note_id, path in moved.items()}
    rows = _candidates(cur, keys.values())
    return {note_id for note_id, key in keys.items() if any(r["id"] != note_id for r in rows.get(key, []))}


def link_text_for(old_target: str, new_path: str, is_ambiguous: bool) -> str:
    """Como reescrever um link que apontava para a nota agora em ``new_path``.

    Quem escrevia o caminho continua com o caminho completo (sem ``.md``); quem escrevia só o nome continua só com o
    nome, a não ser que ele seja ambíguo (:func:`ambiguous`) — aí vira o caminho completo.

    Example:
        >>> link_text_for("Limites", "Escola/Limites.md", False)
        'Limites'
        >>> link_text_for("Faculdade/Limites", "Escola/Limites.md", False)
        'Escola/Limites'
    """
    if is_ambiguous or "/" in (old_target or "").replace("\\", "/"):
        return new_path[:-3] if new_path.lower().endswith(".md") else new_path
    return paths.title_from_path(new_path)
