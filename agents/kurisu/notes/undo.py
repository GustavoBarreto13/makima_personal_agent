"""Desfazer (e refazer) as ações de organização do Caderno (spec 090, §3.5).

Regras:
- **Tudo ou nada**: confere tudo antes de mexer; se algo impede, nada muda e a ação continua disponível.
- **Nunca por cima de alteração concorrente**: cada campo só volta se ainda está como a ação deixou. Texto escrito
  depois é preservado (merge em 3 vias); na mesma linha, vira ``conflict`` com a saída escrita na mensagem.
- **Repetir não duplica**: desfazer de novo a mesma ação devolve ``duplicate`` e o mesmo ``redo_ids``.
- **Refazer é desfazer o Desfazer**: cada volta é registrada como uma ação nova.

Usage:
    >>> from agents.kurisu.notes import tools, undo
    >>> r = tools.move_note(note_id, folder="Livros", undo=True)     # doctest: +SKIP
    >>> undo.undo([r["undo_id"]])["status"]                          # doctest: +SKIP
    'ok'
"""

from __future__ import annotations

import json
import logging
from contextlib import contextmanager
from datetime import datetime
from typing import Any, Iterator

import psycopg2

from agents.kurisu.notes import journal, links, mdparse, merge3, paths, rules, tools as T

logger = logging.getLogger(__name__)

MAX_IDS = 50           # ações num pedido só ("Linkar todas" em várias notas)
_DEADLOCK_TRIES = 3    # o banco escolhe uma vítima quando duas transações se cruzam: tentar de novo resolve


class _Blocked(Exception):
    """Não dá para desfazer agora; a exceção desfaz a transação inteira."""

    def __init__(self, message: str, blocked_by: list[dict] | None = None) -> None:
        super().__init__(message)
        self.blocked_by = blocked_by or []


class _KaguyaFailed(Exception):
    """A Kaguya falhou no meio; a exceção desfaz a transação do Caderno."""


def list_undo(limit: int = 20) -> dict:
    """Listar as ações que ainda podem ser desfeitas, da mais nova para a mais antiga (vale 30 dias).

    Returns:
        ``{"status": "ok", "items": [{id, kind, label, redo, created_at}]}``; ``redo`` = a linha refaz algo desfeito.
    """
    with T._cursor() as cur:  # noqa: SLF001
        cur.execute("SELECT id, kind, label, redo, created_at FROM kurisu_undo WHERE undone_at IS NULL"
                    " AND created_at >= NOW() - make_interval(days => %s) ORDER BY id DESC LIMIT %s",
                    (journal.RETENTION_DAYS, max(1, min(int(limit), 100))))
        return {"status": "ok", "items": [{**r, "created_at": r["created_at"].isoformat()} for r in cur.fetchall()]}


def undo(ids: list[int]) -> dict:
    """Desfazer uma ou várias ações, numa transação (da mais nova para a mais antiga, seja qual for a ordem enviada).

    Args:
        ids: ``undo_id`` das ações (ou ``redo_ids``, para refazer).

    Returns:
        ``{"status": "ok", "duplicate", "redo_ids", "notes", "adjusted", "skipped", "message"}``;
        ``{"status": "conflict", "message", "blocked_by"}`` sem mudar nada; ou ``error`` se a ação não existe mais.
    """
    wanted = sorted(set(ids or []), reverse=True)
    if not wanted or len(wanted) > MAX_IDS:
        return T._err("Informe de 1 a 50 ações para desfazer.")  # noqa: SLF001
    for attempt in range(_DEADLOCK_TRIES):
        # A Kaguya grava na transação dela: aqui fica anotado o que mexer, para devolver se algo falhar depois.
        applied: list[tuple[int, dict, bool]] = []
        try:
            with _compensating(applied), T._cursor() as cur:  # noqa: SLF001
                return _undo_all(cur, wanted, applied)
        except _KaguyaFailed as exc:
            return {"status": "conflict", "message": str(exc), "blocked_by": []}
        except _Blocked as exc:
            return {"status": "conflict", "message": str(exc), "blocked_by": exc.blocked_by}
        except (psycopg2.errors.DeadlockDetected, psycopg2.errors.UniqueViolation):
            # Deadlock ou criação concorrente no mesmo caminho entre `busy` e o UPDATE: retenta com o estado novo.
            if attempt == _DEADLOCK_TRIES - 1:
                return {"status": "conflict", "blocked_by": [], "message": "O Caderno estava salvando outra coisa. Tente desfazer de novo."}
    raise AssertionError("inalcançável: o laço sempre devolve")


@contextmanager
def _compensating(applied: list[tuple[int, dict, bool]]) -> Iterator[None]:
    """Devolver a Kaguya ao estado anterior se o lote não chegar ao fim (inclusive se o ``commit`` falhar).

    Deve envolver a transação do Caderno por fora, para rodar depois do rollback.

    Args:
        applied: ``(id da ação, tarefa, restaurou?)`` de cada mudança tentada na Kaguya, preenchida durante o lote.

    Raises:
        _KaguyaFailed: Quando a falha foi da Kaguya; a mensagem diz o que não deu para devolver.
    """
    try:
        yield
    except Exception as exc:
        stuck = _revert_tasks(applied)
        if not isinstance(exc, _KaguyaFailed):
            raise
        if not stuck:
            raise _KaguyaFailed("A Kaguya não respondeu, então não mudei nada. Tente desfazer de novo.") from exc
        names = ", ".join(f"“{task['title']}”" for _, task, _ in stuck)
        raise _KaguyaFailed(f"A Kaguya parou no meio. O Caderno ficou como estava, mas estas tarefas já tinham mudado: {names}. "
                            "Tente desfazer de novo para terminar.") from exc


def _in_target(kaguya: Any, task: dict, restore: bool) -> bool:
    """Dizer se a tarefa já está como a mudança a deixaria (viva ao restaurar, fora da lista ao excluir)."""
    return (kaguya.get_task(task["id"])["status"] == "ok") == restore


def _revert_tasks(applied: list[tuple[int, dict, bool]]) -> list[tuple[int, dict, bool]]:
    """Voltar, da última para a primeira, o que já foi feito na Kaguya; devolve o que não deu para voltar."""
    if not applied:
        return []
    from agents.kaguya import tools_tasks as kaguya  # noqa: PLC0415 — outro agente, só quando há tarefa
    stuck: list[tuple[int, dict, bool]] = []
    for entry_id, task, restored in reversed(applied):
        try:
            if _in_target(kaguya, task, restored):
                result = kaguya.delete_task(task["id"]) if restored else kaguya.restore_task(task["id"])
                if result["status"] != "ok":
                    stuck.append((entry_id, task, restored))
        except Exception:  # noqa: BLE001 — melhor esforço por tarefa: as demais ainda podem voltar
            logger.warning("undo: não consegui devolver a tarefa %s na Kaguya.", task["id"], exc_info=True)
            stuck.append((entry_id, task, restored))
    if stuck:
        _mark_pending(stuck)
    return stuck


def _mark_pending(stuck: list[tuple[int, dict, bool]]) -> None:
    """Anotar na ação as tarefas que ficaram mudadas, para repetir o pedido contá-las (senão o Refazer as perderia)."""
    try:
        with T._cursor() as cur:  # noqa: SLF001
            for entry_id in {e for e, _, _ in stuck}:
                cur.execute("SELECT changes->'tasks'->'pending' AS pending FROM kurisu_undo WHERE id = %s FOR UPDATE", (entry_id,))
                row = cur.fetchone()
                if row:
                    ids = sorted({*(row["pending"] or []), *(task["id"] for e, task, _ in stuck if e == entry_id)})
                    cur.execute("UPDATE kurisu_undo SET changes = jsonb_set(changes, '{tasks,pending}', %s::jsonb) WHERE id = %s",
                                (json.dumps(ids), entry_id))
    except Exception:  # noqa: BLE001 — a mensagem ao usuário já lista as tarefas; não esconder a falha original
        logger.warning("undo: não consegui anotar as tarefas pendentes.", exc_info=True)


def _undo_all(cur: Any, ids: list[int], applied: list[tuple[int, dict, bool]]) -> dict:
    """Desfazer as ações em ordem, dentro da transação de quem chama."""
    # A trava vem primeiro: um segundo pedido igual espera aqui e já encontra a ação marcada como desfeita.
    journal.lock(cur)
    cur.execute("SELECT * FROM kurisu_undo WHERE id = ANY(%s) AND created_at >= NOW() - make_interval(days => %s) ORDER BY id DESC",
                (ids, journal.RETENTION_DAYS))
    entries = cur.fetchall()
    if len(entries) != len(ids):
        return T._err("Essa ação não está mais disponível para desfazer.")  # noqa: SLF001
    out: dict[str, Any] = {"status": "ok", "duplicate": all(e["undone_at"] for e in entries), "redo_ids": [], "notes": [],
                           "adjusted": [], "skipped": 0}
    touched: set[str] = set()
    redo_by_id: dict[int, int | None] = {}
    pending_tasks: list[_Undoing] = []
    for entry in entries:
        if entry["undone_at"] is not None:
            redo_by_id[entry["id"]] = entry["redo_id"]
            continue
        runner = _Undoing(cur, entry, out, touched)
        if entry["changes"].get("tasks"):
            # A Kaguya grava na transação dela: executa só no fim do lote, depois que tudo do Caderno passou.
            runner.apply_caderno()
            pending_tasks.append(runner)
        else:
            redo_id = runner.run()
            cur.execute("UPDATE kurisu_undo SET undone_at = %s, redo_id = %s WHERE id = %s", (rules.now_utc(), redo_id, entry["id"]))
            redo_by_id[entry["id"]] = redo_id
    if pending_tasks:
        # Primeiro valida todas as ações de tarefas (somente leitura) para manter o lote tudo-ou-nada.
        try:
            plans = [runner.plan_tasks() for runner in pending_tasks]
        except _Blocked:
            raise
        except Exception as exc:
            raise _KaguyaFailed from exc
        for runner, plan in zip(pending_tasks, plans):
            redo_id = runner.finish_tasks(plan, applied)
            cur.execute("UPDATE kurisu_undo SET undone_at = %s, redo_id = %s WHERE id = %s",
                        (rules.now_utc(), redo_id, runner.entry["id"]))
            redo_by_id[runner.entry["id"]] = redo_id
    out["redo_ids"] = [redo_by_id[e["id"]] for e in entries if redo_by_id.get(e["id"])]
    # O bastante para a tela atualizar abas e árvore; o texto novo ela busca pela nota (compara o hash).
    cur.execute("SELECT id, path, folder, title, pinned, content_hash, deleted_at IS NOT NULL AS trashed FROM kurisu_notes"
                " WHERE id = ANY(%s) ORDER BY lower(path)", (sorted(touched),))
    out["notes"] = [dict(r) for r in cur.fetchall()]
    out["message"] = "Refeito." if entries[0]["redo"] else "Desfeito."
    if out["skipped"]:
        out["message"] += f" {out['skipped']} item(ns) ficaram como estão: foram excluídos de vez ou mudaram depois."
    return out


def _without_action(after: str, current: str, old: str) -> str | None:
    """Tirar do texto atual só o que a ação pôs, mantendo o que foi escrito depois; ``None`` = mesmo trecho mudou.

    Args:
        after: O texto logo depois da ação.
        current: O texto de agora.
        old: O texto de antes da ação.

    Example:
        >>> _without_action("a\\n\\nresumo\\n", "a b\\n\\nresumo\\n", "a")
        'a b'
    """
    if current == after:
        return old             # ninguém mexeu: volta letra por letra
    # A última linha sem quebra no fim pareceria "mudada" só por ganhar um \\n quando a ação acrescentou texto abaixo.
    texts = [t if t.endswith("\n") else t + "\n" for t in (after, current, old)]
    merged = merge3.merge(*texts)
    if merged.conflict:
        return None
    return merged.text if old.endswith("\n") else merged.text.removesuffix("\n")


class _Undoing:
    """A volta de UMA ação: confere (``_plan_*``), aplica e registra a volta como ação nova (o Refazer)."""

    def __init__(self, cur: Any, entry: dict, out: dict, touched: set[str]) -> None:
        self.cur, self.entry, self.out, self.touched = cur, entry, out, touched
        self.changes: dict[str, Any] = entry["changes"]
        self.now: datetime = rules.now_utc()
        cur.execute("SELECT note_id, version_id, after_text FROM kurisu_undo_texts WHERE undo_id = %s", (entry["id"],))
        self.texts: list[dict] = cur.fetchall()
        self.rec = journal.Recorder(cur, notes=[*(n["id"] for n in self.changes["notes"]), *(t["note_id"] for t in self.texts)],
                                    folders=[f["id"] for f in self.changes["folders"]], tags=[t["id"] for t in self.changes["tags"]])
        self.gone = 0

    def apply_caderno(self) -> None:
        """Conferir e aplicar tudo que pertence ao banco do Caderno (sem gravar o Refazer nem mexer na Kaguya)."""
        notes = self._plan_notes()
        folders = self._plan_simple("folders", {"exists": False, "position": None, "space": None})
        tags = self._plan_simple("tags", {"position": None})
        texts = self._plan_texts()
        entity = self._plan_entity()
        if self.entry["kind"] == "folder_create":
            self._refuse_folder_in_use(folders)
        if self.gone and not (notes or folders or tags or texts):
            raise _Blocked("As notas dessa ação foram excluídas de vez, então não há mais o que trazer de volta.")
        # Desligar do item vem ANTES do texto e religar vem DEPOIS: assim o texto que volta não é levado ao agente.
        if entity and not entity["link"]:
            self.cur.execute("DELETE FROM kurisu_note_entities WHERE note_id = %s", (entity["note_id"],))
        # Para o Refazer: quais pastas que vão ganhar espaço já existiam antes desta volta.
        self.rec.extra("existed", [p for p, f in folders.items() if f.get("space") and T._folder_exists(self.cur, p)])  # noqa: SLF001
        self._apply_notes(notes)
        self._apply_texts(texts)
        self._apply_folders(folders)
        self._apply_tags(tags)
        if entity and entity["link"]:
            self.cur.execute("INSERT INTO kurisu_note_entities (note_id, agent, entity_type, entity_id) VALUES (%s, %s, %s, %s)",
                             (entity["note_id"], entity["agent"], entity["entity_type"], entity["entity_id"]))
        if entity:
            self.rec.extra("entity", {**entity, "link": not entity["link"]})
        # Ao refazer uma criação, carrega o content_hash atual para que desfazer o Refazer não apague texto escrito depois.
        if self.entry["kind"] == "note_create":
            for note_id, fields in notes.items():
                if fields.get("deleted") is False:
                    self.cur.execute("SELECT content_hash FROM kurisu_notes WHERE id = %s", (note_id,))
                    row = self.cur.fetchone()
                    if row:
                        self.rec.guard_hash(note_id, row["content_hash"])
        # Propaga referências de rótulo para que `purge_note` também limpe a linha de Refazer.
        for meta_key in journal.META_KEYS:
            if meta_key in self.changes:
                self.rec.extra(meta_key, self.changes[meta_key])
        self.touched.update([*notes, *texts, *self.rec.rewrites])
        self.out["skipped"] += self.gone

    def run(self) -> int | None:
        """Conferir, voltar e devolver o id do Refazer (``None`` se já estava tudo como antes)."""
        self.apply_caderno()
        return self.rec.save(self.entry["kind"], self.entry["label"], redo=not self.entry["redo"])

    # ── conferir ─────────────────────────────────────────────────────────────────────────────────────────────

    def _later(self, group: str, item_id: str, field: str) -> list[dict]:
        """Ações mais novas, ainda valendo, que mexeram no MESMO campo do mesmo item (da mais nova para a mais antiga)."""
        prefix = {"notes": "note", "folders": "folder", "tags": "tag"}[group]
        self.cur.execute("SELECT id, label, redo, changes->%s AS items FROM kurisu_undo"
                         " WHERE id > %s AND undone_at IS NULL AND keys && %s::text[] ORDER BY id DESC",
                         (group, self.entry["id"], [f"{prefix}:{item_id}"]))
        # Um Refazer em aberto é uma ação já desfeita: não atrapalha desfazer as outras, só refazer fora de ordem.
        return [{"id": r["id"], "label": r["label"]} for r in self.cur.fetchall() if (self.entry["redo"] or not r["redo"])
                and any(i["id"] == item_id and field in i["after"] for i in r["items"])]

    @staticmethod
    def _wait_for(later: list[dict]) -> _Blocked:
        """Conflito que se resolve desfazendo primeiro a ação mais nova."""
        return _Blocked(f"Uma ação mais nova mexeu no mesmo lugar. Desfaça antes: {later[0]['label']}.", later)

    def _should_restore(self, group: str, item: dict, field: str, now: dict) -> bool:
        """Dizer se o campo deve voltar; levanta :class:`_Blocked` quando voltar apagaria uma mudança mais nova."""
        old, after = item["before"][field], item["after"][field]
        if now[field] == after:
            return True
        # Saiu do valor que a ação deixou. Se foi outra ação da lista, ela volta primeiro, mesmo que o valor de agora
        # coincida com o de antes (mover A→B e B→A): senão desfazer a segunda depois levaria o item para B.
        later = self._later(group, item["id"], field) if field != "follow_title" else []
        if later:
            raise self._wait_for(later)
        if now[field] == old:
            return False
        raise self._changed()

    def _changed(self) -> _Blocked:
        """O item mudou por fora da lista de ações (Git, Hermes, texto digitado)."""
        return _Blocked("Isso mudou depois da ação, então deixei como está para não perder a mudança mais nova. "
                        "Se quiser, ajuste pelo menu do item.")

    def _plan_notes(self) -> dict[str, dict]:
        """``{id: campos a voltar}``. Campo que já está como antes sai do plano; o que mudou no meio impede a volta."""
        state = self.rec.before[0]  # a foto de agora, tirada com as linhas travadas
        plan: dict[str, dict] = {}
        for item in self.changes["notes"]:
            now = state.get(item["id"])
            if now is None:
                self.gone += 1     # excluída de vez: não impede o resto da pasta de voltar
                continue
            fields = {}
            for field, old in item["before"].items():
                if self._should_restore("notes", item, field, now):
                    fields[field] = old
            if fields.get("deleted") and "hash" in item:
                self.cur.execute("SELECT content_hash FROM kurisu_notes WHERE id = %s", (item["id"],))
                if self.cur.fetchone()["content_hash"] != item["hash"]:
                    raise _Blocked("A nota já recebeu texto depois de criada, então ela fica. Para tirá-la, mande para a lixeira pelo menu da nota.")
            if fields:
                plan[item["id"]] = fields
        return plan

    def _plan_simple(self, group: str, missing: dict) -> dict[str, dict]:
        """O mesmo para pastas e tags."""
        state = self.rec.before[1 if group == "folders" else 2]
        plan: dict[str, dict] = {}
        for item in self.changes[group]:
            now = state.get(item["id"], missing)
            for field, old in item["before"].items():
                if self._should_restore(group, item, field, now):
                    plan.setdefault(item["id"], {})[field] = old
        return plan

    def _refuse_folder_in_use(self, folders: dict[str, dict]) -> None:
        """Pasta criada que já recebeu notas ou subpastas não some."""
        for path, fields in folders.items():
            if fields.get("exists") is not False:
                continue
            self.cur.execute("""SELECT 1 FROM kurisu_notes WHERE deleted_at IS NULL AND (folder = %s OR left(folder, %s) = %s)
                                UNION ALL SELECT 1 FROM kurisu_folders WHERE left(path, %s) = %s LIMIT 1""",
                             (path, len(path) + 1, path + "/", len(path) + 1, path + "/"))
            if self.cur.fetchone():
                raise _Blocked("A pasta já tem coisas dentro, então ela fica. Para tirá-la, use Excluir pasta no menu dela.")

    def _plan_texts(self) -> dict[str, str]:
        """``{id: texto a gravar}``: o de antes ou, se a pessoa continuou escrevendo, o atual sem o que a ação pôs."""
        plan: dict[str, str] = {}
        for t in self.texts:
            self.cur.execute("SELECT n.body_md, v.body_md AS old FROM kurisu_notes n LEFT JOIN kurisu_note_versions v"
                             " ON v.id = %s AND v.note_id = n.id WHERE n.id = %s", (t["version_id"], t["note_id"]))
            row = self.cur.fetchone()
            if row is None:
                self.gone += 1
                continue
            if row["old"] is None:
                raise _Blocked("O texto de antes já saiu do histórico de versões, então não dá para voltar com segurança.")
            text = _without_action(t["after_text"], row["body_md"], row["old"])
            if text is None:
                self.cur.execute("SELECT u.id, u.label FROM kurisu_undo u JOIN kurisu_undo_texts x ON x.undo_id = u.id WHERE x.note_id = %s"
                                 " AND u.id > %s AND u.undone_at IS NULL AND (%s OR NOT u.redo) ORDER BY u.id DESC",
                                 (t["note_id"], self.entry["id"], self.entry["redo"]))
                later = [dict(r) for r in self.cur.fetchall()]
                if later:
                    raise self._wait_for(later)
                raise _Blocked("Você mudou esse mesmo trecho depois, então deixei o texto como está. "
                               "Se quiser o anterior, ele está no histórico de versões da nota.")
            if text != row["body_md"]:
                plan[t["note_id"]] = text
        return plan

    def _plan_entity(self) -> dict | None:
        """Ligação da nota com um item de agente: ``link`` diz se a volta liga (refazer) ou desliga (desfazer)."""
        link = self.changes.get("entity")
        if not link:
            return None
        self.cur.execute("SELECT note_id, agent, entity_type, entity_id FROM kurisu_note_entities WHERE note_id = %s OR (agent = %s AND entity_type = %s AND entity_id = %s)",
                         (link["note_id"], link["agent"], link["entity_type"], link["entity_id"]))
        rows = [dict(r) for r in self.cur.fetchall()]
        same = {k: link[k] for k in ("note_id", "agent", "entity_type", "entity_id")}
        if rows and (link["link"] or rows != [same]):
            raise _Blocked("A nota ou o item já tem outra ligação, então deixei como está.")
        self.cur.execute("SELECT 1 FROM kurisu_notes WHERE id = %s", (link["note_id"],))
        # Desligar o que já está desligado, ou religar uma nota excluída de vez: não há o que fazer.
        return link if self.cur.fetchone() and (link["link"] or rows) else None

    # ── aplicar ──────────────────────────────────────────────────────────────────────────────────────────────

    def _apply_notes(self, plan: dict[str, dict]) -> None:
        """Lixeira, caminho (com os links das outras notas) e fixação."""
        cur, state = self.cur, self.rec.before[0]
        trash = [i for i, f in plan.items() if f.get("deleted") is True]
        if trash:
            cur.execute("UPDATE kurisu_notes SET deleted_at = %s WHERE id = ANY(%s)", (self.now, trash))
            links.release_links_to(cur, trash)
        for note_id, fields in plan.items():
            if "pinned" in fields:
                cur.execute("UPDATE kurisu_notes SET pinned = %s WHERE id = %s", (fields["pinned"], note_id))
            follow = fields.get("follow_title")
            if self.entry["kind"] == "note_autoname" and not self.entry["redo"]:
                follow = False     # senão a próxima gravação renomearia a nota outra vez
            if follow is not None:
                cur.execute("UPDATE kurisu_notes SET follow_title = %s WHERE id = %s", (follow, note_id))
        back = [i for i, f in plan.items() if {"folder", "name"} & set(f) or f.get("deleted") is False]
        if back:
            self._apply_paths(plan, back, state)

    def _apply_paths(self, plan: dict[str, dict], ids: list[str], state: dict[str, dict]) -> None:
        """Devolver as notas ao caminho de antes. Lugar ocupado por outra nota não trava: ela volta com `` (2)``."""
        cur = self.cur
        # Nome provisório para todas: nenhuma ocupa o lugar que outra do mesmo grupo vai receber.
        cur.execute("UPDATE kurisu_notes SET path = '.desfazendo/' || id || '.md' WHERE id = ANY(%s)", (ids,))
        targets: dict[str, str] = {}
        for note_id in ids:
            fields, now = plan[note_id], state[note_id]
            targets[note_id] = paths.join_path(fields.get("folder", now["folder"]), paths.with_md(fields.get("name", now["name"])))
        # Uma consulta só para saber quais lugares estão ocupados (o caso raro); perguntar nota a nota levava 20 s em 2.500.
        cur.execute("SELECT lower(path) AS p FROM kurisu_notes WHERE deleted_at IS NULL AND lower(path) = ANY(%s)",
                    ([p.lower() for p in targets.values()],))
        busy = {r["p"] for r in cur.fetchall()}
        final: dict[str, str] = {}
        placed: list[tuple[str, str]] = []
        revived: list[str] = []
        exact = self.gone == 0
        for note_id, wanted in targets.items():
            fields, path = plan[note_id], wanted
            alive = not fields.get("deleted", state[note_id]["deleted"])
            if alive and wanted.lower() in busy:
                path = paths.unique_path(T._taken(cur, wanted) | busy, wanted)  # noqa: SLF001
            if alive:
                busy.add(path.lower())   # duas notas do mesmo grupo também não podem disputar o lugar
            if path != wanted:
                exact = False
                self.out["adjusted"].append({"id": note_id, "path": path})
            placed.append((note_id, path))
            if fields.get("deleted") is False:
                revived.append(note_id)
            if alive:
                final[note_id] = path
        T._set_paths(cur, placed, self.now)  # noqa: SLF001
        # Sair da lixeira só depois de todas estarem no lugar: o caminho é único apenas entre as notas vivas.
        cur.execute("UPDATE kurisu_notes SET deleted_at = NULL WHERE id = ANY(%s)", (revived,))
        restored = self._restore_rewrites() if exact else set()
        kept = self._untouched() if exact else set()
        T._rewrite_inbound(cur, final, self.now, log=self.rec.rewrites, skip=restored | kept)  # noqa: SLF001
        T._refresh_links(cur, final)  # noqa: SLF001 — só agora: os links se resolvem contra o estado final
        T._remember_untouched(cur, self.rec, final)  # noqa: SLF001
        links.resolve_pending(cur, [links.key_of_path(path) for path in final.values()])

    def _untouched(self) -> set[str]:
        """Notas que a ação não reescreveu e que ninguém mudou desde então: o texto delas não é tocado na volta."""
        saved = self.changes.get("untouched", {})
        self.cur.execute("SELECT id, content_hash FROM kurisu_notes WHERE id = ANY(%s)", (list(saved),))
        return {r["id"] for r in self.cur.fetchall() if r["content_hash"] == saved[r["id"]]}

    def _restore_rewrites(self) -> set[str]:
        """Notas que tiveram links reescritos e não mudaram desde então voltam letra por letra."""
        rewrites = self.changes.get("rewrites", {})
        if not rewrites:
            return set()
        # Vale também para quem está na lixeira: se ela for restaurada depois, os links já apontam para o nome certo.
        self.cur.execute("SELECT * FROM kurisu_notes WHERE id = ANY(%s) ORDER BY id FOR UPDATE", (list(rewrites),))
        rows = {r["id"]: r for r in self.cur.fetchall() if r["content_hash"] == rewrites[r["id"]]["hash"]}
        self.cur.execute("SELECT id, body_md FROM kurisu_note_versions WHERE id = ANY(%s)", ([rewrites[i]["version"] for i in rows],))
        texts = {r["id"]: r["body_md"] for r in self.cur.fetchall()}
        # Versão que já saiu do histórico: a nota fica de fora e só os links dela são refeitos.
        old = {i: texts[rewrites[i]["version"]] for i in rows if rewrites[i]["version"] in texts}
        versions = T._snapshot_many(self.cur, [rows[i] for i in old], "agent", self.now, force=set(old))  # noqa: SLF001
        T._index_many(self.cur, old, "agent", self.now)  # noqa: SLF001
        for note_id, body in old.items():
            self.rec.rewrites[note_id] = {"version": versions[note_id], "hash": T._hash(body)}  # noqa: SLF001
        return set(old)

    def _apply_texts(self, plan: dict[str, str]) -> None:
        """Gravar o texto de volta; o que sai vira versão (é dela que o Refazer parte)."""
        for note_id, body in plan.items():
            self.cur.execute("SELECT * FROM kurisu_notes WHERE id = %s FOR UPDATE", (note_id,))
            row = self.cur.fetchone()
            version_id = T._snapshot(self.cur, row, "restore", self.now, force=True)  # noqa: SLF001
            T._index(self.cur, note_id, body, "restore", self.now)  # noqa: SLF001
            T._sync_entity(self.cur, note_id, body)  # noqa: SLF001
            self.rec.text(note_id, version_id, body)
            # O contador de palavras do dia acompanha, mas só se a nota já contava hoje (desfazer não é escrever).
            self.cur.execute("UPDATE kurisu_word_log SET end_words = %s, updated_at = %s WHERE note_id = %s AND day = %s",
                             (mdparse.word_count(body), self.now, note_id, T._local_day(self.now)))  # noqa: SLF001

    def _apply_folders(self, plan: dict[str, dict]) -> None:
        """Cadastro, ordem e espaço das pastas."""
        cur = self.cur
        for path, fields in plan.items():
            if fields.get("exists") is True:
                cur.execute("INSERT INTO kurisu_folders (path) VALUES (%s) ON CONFLICT DO NOTHING", (path,))
            elif fields.get("exists") is False:
                cur.execute("DELETE FROM kurisu_folders WHERE path = %s", (path,))
        for path, fields in plan.items():
            # A pasta renomeada ganhou nota nova: ela continua existindo e a nota não pode trocar de espaço sozinha.
            if (self.entry["kind"] == "folder_rename" and fields.get("space", "") is None
                    and path not in self.changes.get("existed", []) and T._folder_exists(cur, path)):  # noqa: SLF001
                fields = {k: v for k, v in fields.items() if k != "space"}
            for column in ("position", "space"):
                if column in fields:
                    cur.execute(f"INSERT INTO kurisu_folder_prefs (path, {column}) VALUES (%s, %s)"
                                f" ON CONFLICT (path) DO UPDATE SET {column} = EXCLUDED.{column}", (path, fields[column]))
        cur.execute("DELETE FROM kurisu_folder_prefs WHERE path = ANY(%s) AND position IS NULL AND space IS NULL", (list(plan),))

    def _apply_tags(self, plan: dict[str, dict]) -> None:
        """Ordem das tags; sem posição, a linha sai e a tag volta à ordem alfabética."""
        for tag, fields in plan.items():
            if fields["position"] is None:
                self.cur.execute("DELETE FROM kurisu_tag_prefs WHERE tag = %s", (tag,))
            else:
                self.cur.execute("INSERT INTO kurisu_tag_prefs (tag, position) VALUES (%s, %s) ON CONFLICT (tag) DO UPDATE SET position = EXCLUDED.position",
                                 (tag, fields["position"]))

    def plan_tasks(self) -> tuple[list[dict], int]:
        """Conferir as tarefas na Kaguya (somente leitura) antes de apagar qualquer uma.

        Returns:
            Par ``(elegíveis, mantidas)``; levanta :class:`_Blocked` se todas foram mexidas na Kaguya.
        """
        change = self.changes["tasks"]
        if change["restore"]:
            return list(change["items"]), 0
        from agents.kaguya import tools_tasks as kaguya  # noqa: PLC0415 — outro agente, só quando há tarefa
        eligible, kept = [], 0
        for task in change["items"]:
            now = kaguya.get_task(task["id"])
            if now["status"] != "ok":
                # Se fomos nós que a excluímos numa tentativa interrompida, ela entra no Refazer; senão, nada a tirar.
                if task["id"] in change.get("pending", []):
                    eligible.append(task)
                continue
            untouched = (now["title"], now.get("due_date"), now.get("completed_at"), now.get("subtasks") or []) == (
                task["title"], task["due"], None, [])
            if untouched:
                eligible.append(task)
            else:
                kept += 1
        if kept and not eligible:
            raise _Blocked("Essas tarefas já foram mexidas na Kaguya, então elas ficam. Para tirá-las, exclua por lá.")
        return eligible, kept

    def finish_tasks(self, plan: tuple[list[dict], int], applied: list[tuple[int, dict, bool]]) -> int | None:
        """Executar a mudança das tarefas na Kaguya (último passo do lote) e salvar o Refazer."""
        change = self.changes["tasks"]
        eligible, kept = plan
        from agents.kaguya import tools_tasks as kaguya  # noqa: PLC0415 — outro agente, só quando há tarefa
        done: list[dict] = []
        for task in eligible:
            try:
                if task["id"] in change.get("pending", []) and _in_target(kaguya, task, change["restore"]):
                    ok = True      # ficou feita numa tentativa interrompida
                else:
                    # Anota antes de chamar: a chamada pode gravar e só então falhar.
                    applied.append((self.entry["id"], task, change["restore"]))
                    ok = (kaguya.restore_task(task["id"]) if change["restore"] else kaguya.delete_task(task["id"]))["status"] == "ok"
                    # "Não encontrada" é normal (já não existe); erro com a tarefa ainda ali é falha da Kaguya.
                    if not ok and not change["restore"] and not _in_target(kaguya, task, False):
                        raise _KaguyaFailed
            except _KaguyaFailed:
                raise
            except Exception as exc:
                raise _KaguyaFailed from exc
            if ok:
                done.append(task)
            else:
                kept += 1
        if kept and not done:
            raise _Blocked("Essas tarefas já foram mexidas na Kaguya, então elas ficam. Para tirá-las, exclua por lá.")
        self.out["skipped"] += kept
        if done:
            self.rec.extra("tasks", {"items": done, "restore": not change["restore"]})
        return self.rec.save(self.entry["kind"], self.entry["label"], redo=not self.entry["redo"])
