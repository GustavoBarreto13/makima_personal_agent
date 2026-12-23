"""Registro das ações do Caderno para o Desfazer (spec 090, §3.5): fotografa antes, compara depois e guarda a diferença.

Quem grava (``tools.py``, ``tools_links.py``, ``entities.py``, ``ai.py``) abre um :class:`Recorder` ANTES de mexer e chama
``save`` no fim, na MESMA transação: ou a ação e a volta dela são gravadas juntas, ou nenhuma das duas. A volta em si
mora em ``undo.py``. Este módulo não importa ``tools`` (é ``tools`` que o importa).

Usage:
    >>> rec = Recorder(cur, notes=[note_id])          # doctest: +SKIP
    >>> cur.execute("UPDATE kurisu_notes SET pinned = TRUE WHERE id = %s", (note_id,))   # doctest: +SKIP
    >>> rec.save("note_pin", "Fixar “Limites”")       # doctest: +SKIP
    42
"""

from __future__ import annotations

import json
from typing import Any, Iterable

from agents.kurisu.notes import paths

# Trava consultiva das ações de organização: uma por vez, senão a "foto de antes" de uma poderia incluir metade da outra.
# Salvar texto não passa por aqui, então escrever nunca espera por ela.
_LOCK_KEY = 780_090
RETENTION_DAYS = 30

# Pasta que não está em nenhuma das duas tabelas: não cadastrada, sem ordem e sem espaço próprio.
_NO_FOLDER = {"exists": False, "position": None, "space": None}


def lock(cur: Any) -> None:
    """Esperar a vez entre as ações de organização (a trava solta sozinha no fim da transação)."""
    cur.execute("SELECT pg_advisory_xact_lock(%s)", (_LOCK_KEY,))


def _notes(cur: Any, ids: Iterable[str]) -> dict[str, dict]:
    """Estado das notas (travando as linhas). Pasta e nome ficam separados: desfazer um não pode reverter o outro."""
    wanted = sorted(set(ids))
    if not wanted:
        return {}
    cur.execute("SELECT id, path, folder, follow_title, pinned, deleted_at IS NOT NULL AS deleted FROM kurisu_notes"
                " WHERE id = ANY(%s) ORDER BY id FOR UPDATE", (wanted,))
    return {r["id"]: {"folder": r["folder"], "name": paths.title_from_path(r["path"]), "follow_title": r["follow_title"],
                      "pinned": r["pinned"], "deleted": r["deleted"]} for r in cur.fetchall()}


def _folders(cur: Any, exact: Iterable[str], prefixes: Iterable[str]) -> dict[str, dict]:
    """Estado das pastas: cadastro (``kurisu_folders``), ordem e espaço. ``prefixes`` inclui as subpastas."""
    out: dict[str, dict] = {}
    names, bases = sorted(set(exact)), sorted(set(prefixes))
    if not names and not bases:
        return out
    match = "path = ANY(%s) OR EXISTS (SELECT 1 FROM unnest(%s::text[]) AS b(p) WHERE left(path, length(p) + 1) = p || '/')"
    params = (names + bases, bases)
    cur.execute(f"SELECT path FROM kurisu_folders WHERE {match}", params)
    for r in cur.fetchall():
        out.setdefault(r["path"], dict(_NO_FOLDER))["exists"] = True
    cur.execute(f"SELECT path, position, space FROM kurisu_folder_prefs WHERE {match}", params)
    for r in cur.fetchall():
        out.setdefault(r["path"], dict(_NO_FOLDER)).update(position=r["position"], space=r["space"])
    return out


def _tags(cur: Any, tags: Iterable[str]) -> dict[str, dict]:
    """Posição escolhida de cada tag (sem linha = ordem alfabética)."""
    wanted = sorted(set(tags))
    if not wanted:
        return {}
    cur.execute("SELECT tag, position FROM kurisu_tag_prefs WHERE tag = ANY(%s)", (wanted,))
    return {r["tag"]: {"position": r["position"]} for r in cur.fetchall()}


def _diff(before: dict[str, dict], after: dict[str, dict], missing: dict) -> list[dict]:
    """Só os campos que mudaram, com o valor de antes e o de depois. ``missing`` = estado de quem não tem linha."""
    out = []
    for key in sorted({*before, *after}):
        old, new = before.get(key, missing), after.get(key, missing)
        fields = [f for f in old if f in new and old[f] != new[f]]
        if fields:
            out.append({"id": key, "before": {f: old[f] for f in fields}, "after": {f: new[f] for f in fields}})
    return out


# Dados que só servem para limpar rótulos (ver `forget_note`): sozinhos não são uma mudança a desfazer.
META_KEYS = ("mention_target", "source_title", "source_note")
# Apoio para a volta ficar exata (recalculado a cada ida e a cada volta); sozinho, não é mudança nem passa para o Refazer.
HELPER_KEYS = ("existed", "untouched")


class Recorder:
    """Uma ação em andamento: guarda a foto de antes e, no ``save``, grava a diferença.

    Attributes:
        before: Foto de antes ``(notas, pastas, tags)``, com as linhas das notas travadas.
        rewrites: ``{id da nota: {"version", "hash"}}`` das notas que tiveram ``[[links]]`` reescritos pela ação.
            Se elas não mudarem até o Desfazer, voltam letra por letra; se mudarem, só os links são refeitos.
    """

    def __init__(self, cur: Any, notes: Iterable[str] = (), folders: Iterable[str] = (), prefixes: Iterable[str] = (),
                 tags: Iterable[str] = ()) -> None:
        lock(cur)
        self._cur = cur
        self._ids, self._folders, self._prefixes, self._tags = set(notes), set(folders), set(prefixes), set(tags)
        self.before = self._photo()
        self._created: set[str] = set()
        self._hashes: dict[str, str] = {}
        self._texts: list[tuple[str, str, str]] = []
        self._extra: dict[str, Any] = {}
        self.rewrites: dict[str, dict] = {}

    def _photo(self) -> tuple[dict, dict, dict]:
        """Fotografar tudo que a ação pode tocar."""
        return _notes(self._cur, self._ids), _folders(self._cur, self._folders, self._prefixes), _tags(self._cur, self._tags)

    def add_notes(self, ids: Iterable[str]) -> None:
        """Incluir notas descobertas depois da abertura (as de dentro de uma pasta), ainda ANTES de mexer nelas."""
        new = set(ids) - self._ids
        self._ids |= new
        self.before[0].update(_notes(self._cur, new))

    def created(self, note_id: str, content_hash: str) -> None:
        """A nota nasceu nesta ação. O hash evita que o Desfazer remova uma nota que depois recebeu texto."""
        self._ids.add(note_id)
        self._created.add(note_id)
        self._hashes[note_id] = content_hash

    def guard_hash(self, note_id: str, content_hash: str) -> None:
        """Anotar o hash atual da nota na volta (usado ao refazer uma criação para proteger texto escrito depois)."""
        self._hashes[note_id] = content_hash

    def text(self, note_id: str, version_id: str, after_text: str) -> None:
        """A ação escreveu no texto: ``version_id`` tem o texto de antes; ``after_text`` é o que ficou."""
        self._texts.append((note_id, version_id, after_text))

    def extra(self, key: str, value: Any) -> None:
        """Guardar um dado próprio da ação (o item ligado à nota, as tarefas criadas)."""
        self._extra[key] = value

    def save(self, kind: str, label: str, redo: bool = False) -> int | None:
        """Gravar a ação e devolver o ``undo_id``; ``None`` se nada mudou (não há o que desfazer)."""
        cur = self._cur
        notes, folders, tags = self._photo()
        # Nota que não existia antes conta como "na lixeira": desfazer a criação a manda para lá, nunca a destrói.
        for note_id in self._created:
            self.before[0][note_id] = {**notes[note_id], "deleted": True}
        changes: dict[str, Any] = {
            "notes": _diff(self.before[0], notes, {}), "folders": _diff(self.before[1], folders, _NO_FOLDER),
            "tags": _diff(self.before[2], tags, {"position": None}), **self._extra}
        if not any(v for k, v in changes.items() if k not in (*META_KEYS, *HELPER_KEYS)) and not self._texts:
            return None
        for item in changes["notes"]:
            if item["id"] in self._hashes:
                item["hash"] = self._hashes[item["id"]]
        changes["rewrites"] = self.rewrites
        touched = sorted({*(n["id"] for n in changes["notes"]), *(t[0] for t in self._texts)})
        keys = [*(f"note:{i}" for i in touched), *(f"folder:{f['id']}" for f in changes["folders"]), *(f"tag:{t['id']}" for t in changes["tags"])]
        # Limpeza barata a cada registro: não precisa de job, e o que venceu não aparece mais na lista.
        cur.execute("DELETE FROM kurisu_undo WHERE created_at < NOW() - make_interval(days => %s)", (RETENTION_DAYS,))
        cur.execute("INSERT INTO kurisu_undo (kind, label, keys, changes, redo) VALUES (%s, %s, %s, %s::jsonb, %s) RETURNING id",
                    (kind, label, keys, json.dumps(changes), redo))
        undo_id = cur.fetchone()["id"]
        for note_id, version_id, after_text in self._texts:
            cur.execute("INSERT INTO kurisu_undo_texts (undo_id, note_id, version_id, after_text) VALUES (%s, %s, %s, %s)",
                        (undo_id, note_id, version_id, after_text))
        return undo_id


def forget_note(cur: Any, note_id: str) -> None:
    """A nota foi excluída de vez: apagar ações só dela e limpar o título dela dos rótulos de outras ações."""
    cur.execute("DELETE FROM kurisu_undo WHERE keys = %s::text[]", ([f"note:{note_id}"],))
    # `mention_link` grava em `keys` só a nota fonte, mas o rótulo traz o título do alvo; limpa o título sem perder a volta.
    cur.execute(
        "UPDATE kurisu_undo SET label = CASE WHEN changes ? 'source_title' AND changes->>'source_title' <> ''"
        " THEN 'Linkar menção em “' || (changes->>'source_title') || '”' ELSE 'Linkar menção' END,"
        " changes = changes - 'mention_target'"
        " WHERE changes->>'mention_target' = %s",
        (note_id,),
    )
    # `ai_tasks` também cita o título da nota de origem no rótulo, mesmo sem gravar a nota em `keys`.
    cur.execute(
        "UPDATE kurisu_undo SET label = 'Criar tarefa(s) na Kaguya', changes = changes - 'source_note'"
        " WHERE changes->>'source_note' = %s",
        (note_id,),
    )
