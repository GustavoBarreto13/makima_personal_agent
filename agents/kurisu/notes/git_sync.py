"""Espelho Git do Caderno (spec 080, fatia 5 · US4): as notas viram arquivos `.md` num repositório GitHub, nos dois sentidos.

O Postgres continua sendo a fonte; o repositório é o espelho que o Obsidian (plugin *Obsidian Git*) abre. Tudo pela API REST
do GitHub (Git Data: árvore → commit → atualizar a branch), então não precisa do binário ``git`` nem de disco: roda no
container do webapp e no do scheduler. Cada ciclo compara, nota a nota, TRÊS pontos — o texto da nota, o arquivo no
repositório e o que os dois tinham no último sync (``git_blob_sha``, buscado no GitHub quando precisa de base):

* só a nota mudou → envia; só o arquivo mudou → importa;
* os dois mudaram → merge por linha (``merge3``); se mexeram no mesmo trecho, a versão do repositório vira
  ``Nota (conflito AAAA-MM-DD HHmm)`` e a da nota segue para o repositório — nada se perde;
* nota na lixeira apaga o arquivo; arquivo apagado manda a nota para a lixeira (só se a nota não mudou);
* renomear/mover vale nos dois lados (no repositório, pelo sha do conteúdo); `.obsidian/` e qualquer pasta que começa com
  ponto são ignoradas; só `.md` e os anexos de ``anexos/`` entram.

Configuração (variáveis de ambiente — o token nunca vai ao banco nem às respostas): ``NOTES_GIT_TOKEN`` (fine-grained,
*Contents: read & write* só neste repositório), ``NOTES_GIT_REPO`` (``dono/nome``), ``NOTES_GIT_BRANCH`` (padrão
``main``), ``NOTES_GIT_ROOT`` (subpasta do vault dentro do repositório; vazio = a raiz). Nada é enviado nem importado
antes de o dono *conectar* (``connect``).

Usage:
    >>> from agents.kurisu.notes import git_sync
    >>> git_sync.status()["configured"]
    True
    >>> git_sync.run()["status"]
    'ok'
"""

from __future__ import annotations

import base64
import hashlib
import logging
import os
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import requests

from agents.kurisu.notes import attachments, merge3, paths, rules, tools as T

logger = logging.getLogger(__name__)

API = "https://api.github.com"
MAX_FILES_PER_CYCLE = 150       # importações por ciclo: o resto fica para o próximo (a 1ª sincronização de um vault grande)
MAX_ATTACH_PER_CYCLE = 20
ATTACH_DIR = attachments.PREFIX  # "anexos/"
BUSY_MINUTES = 10                # a trava mole vence depois disso (um ciclo que morreu no meio)


class GitError(Exception):
    """Falha ao falar com o GitHub (mensagem já em português e sem o token)."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


# ── configuração ─────────────────────────────────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Config:
    repo: str
    token: str
    branch: str
    root: str            # subpasta do vault no repositório, sem barras nas pontas ('' = raiz)
    attach_max: int

    def remote(self, rel: str) -> str:
        return f"{self.root}/{rel}" if self.root else rel

    def relative(self, remote_path: str) -> str | None:
        """Caminho dentro do vault, ou ``None`` se o arquivo está fora da subpasta configurada."""
        if not self.root:
            return remote_path
        prefix = self.root + "/"
        return remote_path[len(prefix):] if remote_path.startswith(prefix) else None


def load_config() -> tuple[Config | None, list[str]]:
    """``(config, faltando)``: ``config`` é ``None`` se falta repositório ou token."""
    repo = os.environ.get("NOTES_GIT_REPO", "").strip().strip("/")
    token = os.environ.get("NOTES_GIT_TOKEN", "").strip()
    missing = [n for n, v in (("NOTES_GIT_REPO", repo), ("NOTES_GIT_TOKEN", token)) if not v]
    if missing:
        return None, missing
    if repo.count("/") != 1:
        return None, ["NOTES_GIT_REPO (use o formato dono/nome)"]
    try:
        attach_max = int(os.environ.get("NOTES_GIT_ATTACH_MAX_BYTES", str(5 * 1024 * 1024)))
    except ValueError:
        attach_max = 5 * 1024 * 1024
    return Config(
        repo=repo, token=token, branch=os.environ.get("NOTES_GIT_BRANCH", "main").strip() or "main",
        root=os.environ.get("NOTES_GIT_ROOT", "").strip().strip("/"), attach_max=attach_max,
    ), []


# ── cliente da API do GitHub ─────────────────────────────────────────────────────────────────────────────────────

def blob_sha(data: bytes) -> str:
    """O sha que o Git dá ao arquivo (``sha1("blob <tamanho>\\0" + conteúdo)``): dá para saber sem perguntar ao GitHub."""
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()  # noqa: S324 — é o hash do formato do Git


class GitHubClient:
    """Só o que o espelho precisa da API Git Data do GitHub."""

    def __init__(self, cfg: Config, session: requests.Session | None = None):
        self.cfg = cfg
        self._s = session or requests.Session()
        self._s.headers.update({
            "Authorization": f"Bearer {cfg.token}", "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "makima-caderno",
        })

    def _req(self, method: str, path: str, **kw: Any) -> Any:
        try:
            res = self._s.request(method, f"{API}/repos/{self.cfg.repo}{path}", timeout=30, **kw)
        except requests.RequestException as exc:
            raise GitError("Não consegui falar com o GitHub agora.") from exc
        if res.status_code >= 400:
            detail = ""
            try:
                detail = str(res.json().get("message", ""))
            except ValueError:
                pass
            if res.status_code in (401, 403):
                raise GitError("O GitHub recusou o token (sem permissão de leitura e escrita neste repositório, ou expirou).", res.status_code)
            if res.status_code == 404:
                raise GitError("Repositório ou branch não encontrado (confira NOTES_GIT_REPO, NOTES_GIT_BRANCH e as permissões do token).", 404)
            if res.status_code == 409:
                raise GitError("O repositório está vazio: faça um primeiro commit (por exemplo, um README) e tente de novo.", 409)
            raise GitError(f"O GitHub respondeu {res.status_code}{': ' + detail if detail else ''}.", res.status_code)
        return res.json() if res.content else None

    def head(self) -> tuple[str, str]:
        """``(sha do último commit, sha da árvore)`` da branch."""
        ref = self._req("GET", f"/git/ref/heads/{self.cfg.branch}")
        commit_sha = ref["object"]["sha"]
        return commit_sha, self._req("GET", f"/git/commits/{commit_sha}")["tree"]["sha"]

    def tree(self, tree_sha: str) -> dict[str, str]:
        """``{caminho: sha}`` de todos os arquivos do repositório."""
        data = self._req("GET", f"/git/trees/{tree_sha}", params={"recursive": "1"})
        if data.get("truncated"):
            raise GitError("O repositório é grande demais para a sincronização (a lista de arquivos veio cortada).")
        return {e["path"]: e["sha"] for e in data["tree"] if e["type"] == "blob"}

    def blob(self, sha: str) -> bytes:
        data = self._req("GET", f"/git/blobs/{sha}")
        return base64.b64decode(data["content"]) if data.get("encoding") == "base64" else data["content"].encode("utf-8")

    def create_blob(self, data: bytes) -> str:
        return self._req("POST", "/git/blobs", json={"content": base64.b64encode(data).decode("ascii"), "encoding": "base64"})["sha"]

    def commit(self, parent_sha: str, base_tree: str, entries: list[dict], message: str) -> str:
        """Cria a árvore e o commit e avança a branch (sem ``force``: se alguém mexeu no meio, falha e tenta no próximo ciclo)."""
        tree = self._req("POST", "/git/trees", json={"base_tree": base_tree, "tree": entries})["sha"]
        commit = self._req("POST", "/git/commits", json={"message": message, "tree": tree, "parents": [parent_sha]})["sha"]
        try:
            self._req("PATCH", f"/git/refs/heads/{self.cfg.branch}", json={"sha": commit, "force": False})
        except GitError as exc:
            if exc.status == 422:
                raise GitError("O repositório mudou durante a sincronização; tento de novo no próximo ciclo.", 422) from exc
            raise
        return commit

    def check(self) -> None:
        """Confere acesso ao repositório (usado em ``connect``)."""
        self._req("GET", "")


# ── arquivos do repositório que entram no espelho ────────────────────────────────────────────────────────────────

def _ignored(rel: str) -> bool:
    return any(part.startswith(".") for part in rel.split("/"))


def _is_note(rel: str) -> bool:
    return rel.lower().endswith(".md") and not _ignored(rel)


def _is_attachment(rel: str) -> bool:
    low = rel.lower()
    return low.startswith(ATTACH_DIR) and "/" not in rel[len(ATTACH_DIR):] and not _ignored(rel) and \
        low.rsplit(".", 1)[-1] in {"png", "jpg", "jpeg", "gif", "webp", "avif", "pdf"}


def _text(data: bytes) -> str:
    """O texto de um arquivo do repositório: UTF-8, sem BOM e com quebras ``\\n`` (o Obsidian no Windows grava ``\\r\\n``)."""
    return data.decode("utf-8").lstrip("﻿").replace("\r\n", "\n")


# ── estado ───────────────────────────────────────────────────────────────────────────────────────────────────────

def _state(cur) -> dict:
    cur.execute("SELECT * FROM kurisu_git_state WHERE id = 1")
    return cur.fetchone()


def _iso(v: datetime | None) -> str | None:
    return T._iso(v)  # noqa: SLF001


def status() -> dict:
    """Estado do espelho para a tela: configurado?, conectado?, último sync, último erro e o que está pendente."""
    cfg, missing = load_config()
    with T._cursor() as cur:  # noqa: SLF001
        st = _state(cur)
        cur.execute(
            """SELECT COUNT(*) AS n FROM kurisu_notes
               WHERE (deleted_at IS NULL AND (git_path IS NULL OR git_synced_hash IS DISTINCT FROM content_hash OR git_path IS DISTINCT FROM path))
                  OR (deleted_at IS NOT NULL AND git_path IS NOT NULL)""")
        pending = cur.fetchone()["n"]
    busy = bool(st["running_since"] and (rules.now_utc() - st["running_since"]).total_seconds() < BUSY_MINUTES * 60)
    return {
        "status": "ok", "configured": cfg is not None, "missing": missing, "enabled": bool(st["enabled"]),
        "repo": cfg.repo if cfg else None, "branch": cfg.branch if cfg else None, "root": cfg.root if cfg else None,
        "running": busy, "pending": pending, "synced_at": _iso(st["synced_at"]),
        "last_error": st["last_error"], "last_error_at": _iso(st["last_error_at"]), "stats": st["last_stats"] or {},
    }


def connect(enabled: bool = True, client: GitHubClient | None = None) -> dict:
    """Ligar (ou desligar) o espelho. Ao ligar, confere o acesso e diz quantos arquivos o repositório já tem — a primeira
    sincronização importa todos."""
    if not enabled:
        with T._cursor() as cur:  # noqa: SLF001
            cur.execute("UPDATE kurisu_git_state SET enabled = FALSE WHERE id = 1")
        return {"status": "ok", "enabled": False, "message": "Espelho desligado. Nada mais é enviado nem importado."}
    cfg, missing = load_config()
    if not cfg:
        return T._err(f"Falta configurar o servidor: {', '.join(missing)}.")  # noqa: SLF001
    client = client or GitHubClient(cfg)
    try:
        client.check()
        _, tree_sha = client.head()
        tree = client.tree(tree_sha)
    except GitError as exc:
        return T._err(str(exc))  # noqa: SLF001
    remote_notes = sum(1 for p in tree if (r := cfg.relative(p)) is not None and _is_note(r))
    with T._cursor() as cur:  # noqa: SLF001
        cur.execute("UPDATE kurisu_git_state SET enabled = TRUE, last_error = NULL, last_error_at = NULL WHERE id = 1")
        cur.execute("SELECT COUNT(*) AS n FROM kurisu_notes WHERE deleted_at IS NULL")
        local = cur.fetchone()["n"]
    return {"status": "ok", "enabled": True, "remote_notes": remote_notes, "local_notes": local,
            "message": f"Conectado. O repositório tem {remote_notes} nota(s) e o Caderno {local}: a primeira sincronização junta as duas."}


def _acquire() -> bool:
    with T._cursor() as cur:  # noqa: SLF001
        cur.execute(
            """UPDATE kurisu_git_state SET running_since = NOW()
               WHERE id = 1 AND (running_since IS NULL OR running_since < NOW() - make_interval(mins => %s))""", (BUSY_MINUTES,))
        return cur.rowcount == 1


def _release() -> None:
    with T._cursor() as cur:  # noqa: SLF001
        cur.execute("UPDATE kurisu_git_state SET running_since = NULL WHERE id = 1")


def _finish(commit_sha: str | None, stats: dict) -> None:
    import json  # noqa: PLC0415

    with T._cursor() as cur:  # noqa: SLF001
        cur.execute(
            """UPDATE kurisu_git_state SET last_commit_sha = %s, synced_at = NOW(), last_error = NULL, last_error_at = NULL,
                      last_stats = %s::jsonb WHERE id = 1""", (commit_sha, json.dumps(stats)))


def _fail(message: str) -> None:
    with T._cursor() as cur:  # noqa: SLF001
        cur.execute("UPDATE kurisu_git_state SET last_error = %s, last_error_at = NOW() WHERE id = 1", (message[:500],))


# ── o ciclo ──────────────────────────────────────────────────────────────────────────────────────────────────────

def run(client: GitHubClient | None = None) -> dict:
    """Um ciclo de sincronização. Nunca levanta: devolve ``{"status": "ok"|"error"|"disabled"|"busy", …}``.

    ``error`` é uma falha real (o job agendado levanta a partir dela para alertar o dono); ``disabled`` e ``busy`` não são.
    """
    cfg, missing = load_config()
    with T._cursor() as cur:  # noqa: SLF001
        enabled = bool(_state(cur)["enabled"])
    if not enabled:
        return {"status": "disabled", "message": "O espelho Git não está conectado."}
    if not cfg:
        msg = f"Falta configurar o servidor: {', '.join(missing)}."
        _fail(msg)
        return T._err(msg)  # noqa: SLF001
    if not _acquire():
        return {"status": "busy", "message": "Já existe uma sincronização em andamento."}
    try:
        client = client or GitHubClient(cfg)
        result = _cycle(client, cfg)
        _finish(result.pop("last_commit_sha"), result["stats"])
        return {"status": "ok", **result}
    except GitError as exc:
        _fail(str(exc))
        return T._err(str(exc))  # noqa: SLF001
    except Exception:  # noqa: BLE001 — um erro de programação também precisa aparecer na tela
        logger.exception("Caderno: falha inesperada no espelho Git.")
        _fail("Erro inesperado na sincronização. Veja o registro do servidor.")
        return T._err("Erro inesperado na sincronização. Veja o registro do servidor.")  # noqa: SLF001
    finally:
        _release()


def _set_state(cur, note_id: str, sha: str | None, synced_hash: str | None, git_path: str | None) -> None:
    cur.execute("UPDATE kurisu_notes SET git_blob_sha = %s, git_synced_hash = %s, git_path = %s WHERE id = %s",
                (sha, synced_hash, git_path, note_id))


def _body_of(note_id: str) -> tuple[str, str]:
    """``(texto, content_hash)`` atuais da nota."""
    with T._cursor() as cur:  # noqa: SLF001
        cur.execute("SELECT body_md, content_hash FROM kurisu_notes WHERE id = %s", (note_id,))
        row = cur.fetchone()
    return row["body_md"], row["content_hash"]


class _Cycle:
    """Estado de UM ciclo: o que enviar, o que apagar e o que gravar no banco depois que o commit der certo."""

    def __init__(self, client: GitHubClient, cfg: Config, remote: dict[str, str], remote_att: dict[str, str]):
        self.client, self.cfg = client, cfg
        self.remote, self.remote_att = remote, remote_att        # caminho no vault → sha
        self.push: dict[str, tuple[str, str]] = {}              # caminho → (texto, id da nota)
        self.delete: dict[str, str | None] = {}                 # caminho → id da nota a limpar depois (None = só apagar)
        self.stats: dict[str, Any] = {"imported": 0, "updated": 0, "pushed": 0, "deleted_remote": 0, "deleted_local": 0,
                                      "moved": 0, "conflicts": [], "attachments_pushed": 0, "attachments_pulled": 0, "skipped": []}
        self.budget = MAX_FILES_PER_CYCLE
        self.leftover = False

    def skip(self, rel: str, why: str) -> None:
        self.stats["skipped"].append(f"{rel}: {why}")

    def text_of(self, sha: str | None) -> str:
        """Texto de um arquivo do repositório pelo sha (vazio se não existe mais)."""
        if not sha:
            return ""
        try:
            return _text(self.client.blob(sha))
        except GitError as exc:
            if exc.status == 404:
                return ""
            raise

    # ── nota que o repositório conhece → compara os três pontos ──
    def reconcile(self, row: dict, remote_sha: str | None) -> None:
        nid, rel = row["id"], row["path"]
        trashed = row["deleted_at"] is not None
        gp = row["git_path"]
        if trashed:
            if remote_sha is None:
                with T._cursor() as cur:  # noqa: SLF001
                    _set_state(cur, nid, None, None, None)
            elif remote_sha == row["git_blob_sha"]:
                self.delete[gp] = nid
            else:
                self.skip(gp, "foi apagada no Caderno mas mudou no repositório; mantive o arquivo")
            return

        local_changed = row["content_hash"] != row["git_synced_hash"] or rel != gp
        if remote_sha is None:                      # o arquivo sumiu do repositório
            if not local_changed:
                T.delete_note(nid)
                self.stats["deleted_local"] += 1
            else:
                body, _ = _body_of(nid)
                self.push[rel] = (body, nid)
            return
        remote_changed = remote_sha != row["git_blob_sha"]
        if not local_changed and not remote_changed:
            return
        if remote_changed and not local_changed:
            self._pull(row, remote_sha)
        elif local_changed and not remote_changed:
            body, _ = _body_of(nid)
            self.push[rel] = (body, nid)
            if rel != gp:
                self.delete[gp] = None
        else:
            self._merge(row, remote_sha, base_sha=row["git_blob_sha"])

    def _pull(self, row: dict, remote_sha: str) -> None:
        if self.budget <= 0:
            self.leftover = True
            return
        self.budget -= 1
        text = _text(self.client.blob(remote_sha))
        body, content_hash = _body_of(row["id"])
        if text != body:
            res = T.update_note(row["id"], body_md=text, base_hash=content_hash, source="git")
            if res["status"] != "ok":
                self.skip(row["git_path"], "mudou no Caderno durante a sincronização; tento de novo no próximo ciclo")
                return
            self.stats["updated"] += 1
        with T._cursor() as cur:  # noqa: SLF001
            _set_state(cur, row["id"], remote_sha, T._hash(text), row["path"])  # noqa: SLF001 — o que aplicamos, não o que a nota virou depois

    def _merge(self, row: dict, remote_sha: str, base_sha: str | None) -> None:
        if self.budget <= 0:
            self.leftover = True
            return
        self.budget -= 1
        ours, content_hash = _body_of(row["id"])
        theirs = self.text_of(remote_sha)
        base = self.text_of(base_sha)
        rel, gp = row["path"], row["git_path"] or row["path"]
        if ours == theirs:                           # os dois lados já chegaram ao mesmo texto
            with T._cursor() as cur:  # noqa: SLF001
                _set_state(cur, row["id"], remote_sha, T._hash(ours), rel)  # noqa: SLF001
            if rel != gp:
                self.delete[gp] = None
            return
        result = merge3.merge(base, ours, theirs)
        if result.conflict:
            self._conflict_copy(row, theirs)
            self.push[rel] = (ours, row["id"])      # o repositório passa a ter a versão do Caderno; a dele ficou na cópia
        else:
            text = result.text
            if text != ours:
                res = T.update_note(row["id"], body_md=text, base_hash=content_hash, source="git")
                if res["status"] != "ok":
                    self.skip(gp, "mudou no Caderno durante a sincronização; tento de novo no próximo ciclo")
                    return
                self.stats["updated"] += 1
            self.push[rel] = (text, row["id"])
        if rel != gp:
            self.delete[gp] = None

    def _conflict_copy(self, row: dict, theirs: str) -> None:
        now = rules.now_utc()
        title = rules.conflict_title(paths.title_from_path(row["path"]), now)
        wanted = paths.join_path(row["folder"], paths.with_md(paths.safe_filename(title)))
        with T._cursor() as cur:  # noqa: SLF001
            path = paths.unique_path(T._taken(cur, wanted), wanted)  # noqa: SLF001
            T._insert_note(cur, path, theirs, "git", now, follow_title=False)  # noqa: SLF001
        self.stats["conflicts"].append(paths.title_from_path(row["path"]))

    # ── nota que o repositório ainda não conhece ──
    def link_or_push(self, row: dict, remote_path: str | None, remote_sha: str | None) -> None:
        rel = row["path"]
        if remote_sha is None:
            body, _ = _body_of(row["id"])
            self.push[rel] = (body, row["id"])
            return
        row = {**row, "git_path": remote_path}
        self._merge(row, remote_sha, base_sha=None)

    # ── arquivo novo no repositório ──
    def import_file(self, rel: str, sha: str) -> None:
        if self.budget <= 0:
            self.leftover = True
            return
        self.budget -= 1
        try:
            text = _text(self.client.blob(sha))
        except UnicodeDecodeError:
            return self.skip(rel, "não é texto UTF-8")
        if len(text) > T.MAX_BODY:
            return self.skip(rel, "texto grande demais")
        err = paths.validate_path(rel)
        if err:
            return self.skip(rel, err)
        now = rules.now_utc()
        with T._cursor() as cur:  # noqa: SLF001
            path = paths.unique_path(T._taken(cur, rel), rel)  # noqa: SLF001
            note_id = T._insert_note(cur, path, text, "git", now, follow_title=False)  # noqa: SLF001
            cur.execute("SELECT content_hash FROM kurisu_notes WHERE id = %s", (note_id,))
            _set_state(cur, note_id, sha, cur.fetchone()["content_hash"], path)
        self.stats["imported"] += 1


def _cycle(client: GitHubClient, cfg: Config) -> dict:
    head_sha, tree_sha = client.head()
    tree = client.tree(tree_sha)
    remote: dict[str, str] = {}
    remote_att: dict[str, str] = {}
    for full, sha in tree.items():
        rel = cfg.relative(full)
        if rel is None:
            continue
        if _is_note(rel):
            remote[rel] = sha
        elif _is_attachment(rel):
            remote_att[rel] = sha

    with T._cursor() as cur:  # noqa: SLF001
        cur.execute("SELECT id, path, folder, content_hash, deleted_at, git_blob_sha, git_synced_hash, git_path FROM kurisu_notes")
        rows = cur.fetchall()
        cur.execute("SELECT last_commit_sha FROM kurisu_git_state WHERE id = 1")
        last_commit = cur.fetchone()["last_commit_sha"]

    c = _Cycle(client, cfg, remote, remote_att)
    known = {r["git_path"] for r in rows if r["git_path"] is not None}
    synced = [r for r in rows if r["git_path"] is not None]
    unsynced = [r for r in rows if r["git_path"] is None and r["deleted_at"] is None]
    lower = {p.lower(): p for p in remote}
    new_remote = {p: s for p, s in remote.items() if p not in known}

    # Nada mudou em lugar nenhum: nem o repositório (mesmo commit) nem as notas.
    local_dirty = bool(unsynced) or any(
        (r["deleted_at"] is None and (r["content_hash"] != r["git_synced_hash"] or r["path"] != r["git_path"]))
        or (r["deleted_at"] is not None) for r in synced)
    if head_sha == last_commit and not local_dirty and _attachments_in_sync(cfg, remote_att):
        return {"last_commit_sha": head_sha, "stats": {**c.stats, "skipped": [], "idle": True}}

    # Renomear/mover no repositório: o arquivo sumiu de um caminho e apareceu em outro com o mesmo conteúdo.
    by_sha = {s: p for p, s in new_remote.items()}
    matched_new: set[str] = set()
    for r in synced:
        if r["deleted_at"] is None and r["git_path"] not in remote and r["content_hash"] == r["git_synced_hash"]:
            new_rel = by_sha.get(r["git_blob_sha"])
            if new_rel and new_rel not in matched_new and r["path"] == r["git_path"]:
                matched_new.add(new_rel)
                _move_local(c, r, new_rel)
                r["git_path"] = r["path"] = new_rel   # visto como "sem mudança" no laço abaixo
    new_remote = {p: s for p, s in new_remote.items() if p not in matched_new}

    for r in synced:
        c.reconcile(r, remote.get(r["git_path"]))
    claimed: set[str] = set()
    for r in unsynced:
        hit = lower.get(r["path"].lower())
        if hit is not None and hit in new_remote:   # já existe um arquivo com esse nome (importação do vault ou colisão)
            claimed.add(hit)
            c.link_or_push(r, hit, new_remote[hit])
        else:
            c.link_or_push(r, None, None)
    for rel, sha in new_remote.items():
        if rel not in claimed:
            c.import_file(rel, sha)

    entries, attach_state = _attachment_work(c)
    pushed_state: list[tuple[str, str, str, str]] = []   # (id da nota, sha, hash do texto enviado, caminho)
    for rel, (text, note_id) in c.push.items():
        data = text.encode("utf-8")
        entries.append({"path": cfg.remote(rel), "mode": "100644", "type": "blob", "content": text})
        pushed_state.append((note_id, blob_sha(data), T._hash(text), rel))  # noqa: SLF001
    for rel in c.delete:
        if rel not in c.push and rel in remote:
            entries.append({"path": cfg.remote(rel), "mode": "100644", "type": "blob", "sha": None})

    commit_sha = head_sha
    if entries:
        message = f"Caderno: {len(c.push)} nota(s) enviada(s), {sum(1 for r in c.delete if r not in c.push)} removida(s)"
        commit_sha = client.commit(head_sha, tree_sha, entries, message)
        for note_id, sha, synced_hash, rel in pushed_state:   # o hash do que FOI enviado: edição feita no meio fica pendente
            with T._cursor() as cur:  # noqa: SLF001
                _set_state(cur, note_id, sha, synced_hash, rel)
        c.stats["pushed"] = len(c.push)
        c.stats["deleted_remote"] = sum(1 for r in c.delete if r not in c.push)
        c.stats["attachments_pushed"] = attach_state
    for note_id in (n for n in c.delete.values() if n is not None):   # nota da lixeira cujo arquivo foi apagado: não é mais rastreada
        with T._cursor() as cur:  # noqa: SLF001
            _set_state(cur, note_id, None, None, None)

    c.stats["pulled_attachments"] = _pull_attachments(c)
    c.stats["attachments_pulled"] = c.stats.pop("pulled_attachments")
    # Sobrou trabalho (limite por ciclo): não marca o commit como "já visto", para o próximo ciclo continuar.
    return {"last_commit_sha": None if c.leftover else commit_sha, "stats": c.stats}


def _move_local(c: _Cycle, row: dict, new_rel: str) -> None:
    folder = "/".join(paths.split_path(new_rel)[:-1])
    res = T.move_note(row["id"], folder=folder, title=paths.title_from_path(new_rel))
    if res["status"] != "ok":
        c.skip(new_rel, res.get("message", "não consegui mover a nota"))
        return
    with T._cursor() as cur:  # noqa: SLF001
        _set_state(cur, row["id"], row["git_blob_sha"], row["git_synced_hash"], new_rel)
    c.stats["moved"] += 1


# ── anexos ───────────────────────────────────────────────────────────────────────────────────────────────────────

def _local_attachments() -> list[dict]:
    with T._cursor() as cur:  # noqa: SLF001
        cur.execute("SELECT path, size FROM kurisu_attachments")
        return cur.fetchall()


def _attachments_in_sync(cfg: Config, remote_att: dict[str, str]) -> bool:
    low = {p.lower() for p in remote_att}
    local = _local_attachments()
    return all(a["path"].lower() in low or a["size"] > cfg.attach_max for a in local) and \
        all(p.lower() in {a["path"].lower() for a in local} for p in remote_att)


def _attachment_work(c: _Cycle) -> tuple[list[dict], int]:
    """Anexos locais que o repositório ainda não tem (até o limite de tamanho; os grandes ficam só no GCS)."""
    entries: list[dict] = []
    have = {p.lower() for p in c.remote_att}
    n = 0
    for a in _local_attachments():
        if a["path"].lower() in have or a["size"] > c.cfg.attach_max or n >= MAX_ATTACH_PER_CYCLE:
            continue
        got = attachments.read(path=a["path"])
        if got["status"] != "ok":
            c.skip(a["path"], got.get("message", "anexo ilegível"))
            continue
        sha = c.client.create_blob(got["data"])
        entries.append({"path": c.cfg.remote(a["path"]), "mode": "100644", "type": "blob", "sha": sha})
        n += 1
    return entries, n


def _pull_attachments(c: _Cycle) -> int:
    """Imagens/PDFs que apareceram em ``anexos/`` no repositório (coladas no Obsidian) viram anexos do Caderno."""
    local = {a["path"].lower() for a in _local_attachments()}
    n = 0
    for rel, sha in c.remote_att.items():
        if rel.lower() in local or n >= MAX_ATTACH_PER_CYCLE:
            continue
        res = attachments.store(c.client.blob(sha), rel[len(ATTACH_DIR):])
        if res["status"] == "ok":
            n += 1
        else:
            c.skip(rel, res.get("message", "anexo recusado"))
    return n
