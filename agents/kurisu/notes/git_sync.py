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
  ponto são ignoradas; só `.md` e os anexos de ``anexos/`` entram;
* o texto entra no Caderno com quebras ``\\n``, mas o arquivo mantém as dele (``\\r\\n`` do Windows, misturadas, BOM): ao enviar,
  só as linhas editadas mudam no repositório (``_file_bytes``). Diferença só de quebra não é mudança para nenhum dos lados;
* cada arquivo tem uma nota só (``git_path`` é único e existe no repositório), e um envio nunca cobre nem apaga um arquivo cujo
  conteúdo ainda não está guardado numa nota (``_Cycle.settle``): na dúvida, o envio espera.

Configuração (variáveis de ambiente — o token nunca vai ao banco nem às respostas): ``NOTES_GIT_TOKEN`` (fine-grained,
*Contents: read & write* só neste repositório), ``NOTES_GIT_REPO`` (``dono/nome``), ``NOTES_GIT_BRANCH`` (padrão
``main``), ``NOTES_GIT_ROOT`` (subpasta do vault dentro do repositório; vazio = a raiz), ``NOTES_GIT_INCLUDE`` (pastas do
vault que entram no espelho — migração aos poucos; vazio = tudo) e ``NOTES_GIT_READONLY`` (pastas que só descem; ver
``git_scope``). Nada é enviado nem importado antes de o dono *conectar* (``connect``); ``preview`` mostra, sem escrever
nada, o que um ciclo faria.

Usage:
    >>> from agents.kurisu.notes import git_sync
    >>> git_sync.status()["configured"]
    True
    >>> git_sync.run()["status"]
    'ok'
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import logging
import os
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Iterator

import requests

from agents.kurisu.notes import ai_merge, attachments, git_scope, line_endings, merge3, paths, rules, tools as T

logger = logging.getLogger(__name__)

API = "https://api.github.com"
MAX_FILES_PER_CYCLE = 150       # importações por ciclo: o resto fica para o próximo (a 1ª sincronização de um vault grande)
MAX_READS_PER_CYCLE = 500       # notas editadas cujo arquivo atual é lido antes de enviar (cada uma é um pedido ao GitHub)
MAX_ATTACH_PER_CYCLE = 20
ATTACH_DIR = attachments.PREFIX  # "anexos/"
BUSY_MINUTES = 10                # a trava mole vence depois disso (um ciclo que morreu no meio)
HISTORY_MAX = 20                 # ciclos lembrados na aba "Atividade"
PREVIEW_ITEMS = 200              # itens listados na prévia (as contagens são sempre completas)


class GitError(Exception):
    """Falha ao falar com o GitHub (mensagem já em português e sem o token)."""

    def __init__(self, message: str, status: int | None = None):
        """Guarda o status HTTP do GitHub (ex.: 422 = a branch avançou no meio do ciclo)."""
        super().__init__(message)
        self.status = status


# ── configuração ─────────────────────────────────────────────────────────────────────────────────────────────────

# Representação imutável da configuração do espelho Git carregada do ambiente.
@dataclass(frozen=True)
class Config:
    """Configuração do espelho Git, lida só do ambiente (repositório, token, branch, escopo de pastas)."""
    repo: str
    token: str
    branch: str
    root: str            # subpasta do vault no repositório, sem barras nas pontas ('' = raiz)
    attach_max: int
    include: tuple[str, ...] = ()    # pastas do vault que entram (vazio = tudo) — NOTES_GIT_INCLUDE
    readonly: tuple[str, ...] = ()   # pastas que só descem — NOTES_GIT_READONLY

    def in_scope(self, rel: str) -> bool:
        """A nota entra no espelho (está nas pastas incluídas)?"""
        return git_scope.in_scope(rel, self.include)

    def is_readonly(self, rel: str) -> bool:
        """A pasta é só de descida (nunca recebe o que foi editado no Caderno)?"""
        return git_scope.is_readonly(rel, self.readonly)

    @property
    def attach_enabled(self) -> bool:
        """Imagens/PDFs entram no espelho? Com escopo definido, só se ``anexos`` estiver na lista."""
        return self.in_scope(ATTACH_DIR + "x")

    def remote(self, rel: str) -> str:
        """Caminho da nota dentro do repositório (com a subpasta ``root``, se houver)."""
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
    # Valida formato "dono/nome" e aplica fallback seguro para o limite de anexo.
    if repo.count("/") != 1:
        return None, ["NOTES_GIT_REPO (use o formato dono/nome)"]
    try:
        attach_max = int(os.environ.get("NOTES_GIT_ATTACH_MAX_BYTES", str(5 * 1024 * 1024)))
    except ValueError:
        attach_max = 5 * 1024 * 1024
    include, readonly = git_scope.env_scope()
    return Config(
        repo=repo, token=token, branch=os.environ.get("NOTES_GIT_BRANCH", "main").strip() or "main",
        root=os.environ.get("NOTES_GIT_ROOT", "").strip().strip("/"), attach_max=attach_max,
        include=include, readonly=readonly,
    ), []


# ── cliente da API do GitHub ─────────────────────────────────────────────────────────────────────────────────────

def blob_sha(data: bytes) -> str:
    """O sha que o Git dá ao arquivo (``sha1("blob <tamanho>\\0" + conteúdo)``): dá para saber sem perguntar ao GitHub."""
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()  # noqa: S324 — é o hash do formato do Git


class GitHubClient:
    """Só o que o espelho precisa da API Git Data do GitHub."""

    def __init__(self, cfg: Config, session: requests.Session | None = None):
        """Cliente da API Git Data; ``session`` injetável para os testes não baterem na rede."""
        self.cfg = cfg
        self._s = session or requests.Session()
        self._s.headers.update({
            "Authorization": f"Bearer {cfg.token}", "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "makima-caderno",
        })

    def _req(self, method: str, path: str, **kw: Any) -> Any:
        """Chamada HTTP à API do GitHub com timeout; erros viram ``GitError`` com o status."""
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
            # Traduz status HTTP comuns do GitHub em mensagens acionáveis em português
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
        """Baixa o conteúdo de um blob do GitHub e devolve os bytes."""
        data = self._req("GET", f"/git/blobs/{sha}")
        return base64.b64decode(data["content"]) if data.get("encoding") == "base64" else data["content"].encode("utf-8")

    def create_blob(self, data: bytes) -> str:
        """Cria um blob no GitHub (conteúdo em base64) e devolve o sha."""
        return self._req("POST", "/git/blobs", json={"content": base64.b64encode(data).decode("ascii"), "encoding": "base64"})["sha"]

    def commit(self, parent_sha: str, base_tree: str, entries: list[dict], message: str, before: Callable[[str], None]) -> str:
        """Cria a árvore e o commit e avança a branch (sem ``force``: se alguém mexeu no meio, falha e tenta no próximo ciclo).
        ``before`` recebe o sha do commit pronto, logo antes de a branch avançar."""
        tree = self._req("POST", "/git/trees", json={"base_tree": base_tree, "tree": entries})["sha"]
        commit = self._req("POST", "/git/commits", json={"message": message, "tree": tree, "parents": [parent_sha]})["sha"]
        before(commit)
        # force=False garante fast-forward: se outro commit entrou no meio, GitHub retorna 422
        try:
            self._req("PATCH", f"/git/refs/heads/{self.cfg.branch}", json={"sha": commit, "force": False})
        except GitError as exc:
            if exc.status == 422:
                raise GitError("O repositório mudou durante a sincronização; tento de novo no próximo ciclo.", 422) from exc
            raise
        return commit

    def contains(self, commit: str) -> bool:
        """O commit está na branch (é o último ou um anterior a ele)?"""
        try:
            res = self._req("GET", f"/compare/{commit}...{self.cfg.branch}", params={"per_page": "1"})
        except GitError as exc:
            if exc.status == 404:            # o GitHub nem conhece o commit: não entrou
                return False
            raise
        return res["status"] in {"ahead", "identical"}

    def check(self) -> None:
        """Confere acesso ao repositório (usado em ``connect``)."""
        self._req("GET", "")


# ── arquivos do repositório que entram no espelho ────────────────────────────────────────────────────────────────

def _ignored(rel: str) -> bool:
    """``.obsidian/`` e qualquer pasta/arquivo que começa com ponto; e os desenhos do plugin Excalidraw (``*.excalidraw.md``:
    JSON comprimido com extensão ``.md`` — virar nota e ser editado como texto os corromperia)."""
    return any(part.startswith(".") for part in rel.split("/")) or rel.lower().endswith(".excalidraw.md")


def _is_note(rel: str) -> bool:
    """Só arquivos ``.md`` que não estão em pasta ignorada (``.obsidian``, ocultas) viram nota."""
    return rel.lower().endswith(".md") and not _ignored(rel)


def _is_attachment(rel: str) -> bool:
    """Dizer se o caminho é um anexo sincronizável (imagem/PDF direto na pasta de anexos)"""
    low = rel.lower()
    return low.startswith(ATTACH_DIR) and "/" not in rel[len(ATTACH_DIR):] and not _ignored(rel) and \
        low.rsplit(".", 1)[-1] in {"png", "jpg", "jpeg", "gif", "webp", "avif", "pdf"}


_BOM = "\ufeff"     # marca invisível que alguns programas do Windows põem no começo do arquivo


def _text(data: bytes) -> str:
    """O texto de um arquivo do repositório: UTF-8, sem BOM e com quebras ``\\n`` (o Obsidian no Windows grava ``\\r\\n``)."""
    return line_endings.to_lf(data.decode("utf-8").lstrip(_BOM))


def _file_bytes(text: str, current: bytes | None) -> bytes:
    """Montar o arquivo a enviar, mantendo as quebras de linha e o BOM do arquivo que ele substitui

    Args:
        text: Texto da nota no Caderno.
        current: Bytes do arquivo no repositório (``None`` = arquivo novo: o texto vai como está).

    Returns:
        Os bytes do arquivo novo; iguais a ``current`` se o texto é o mesmo.
    """
    if current is None:
        return text.encode("utf-8")
    old = current.decode("utf-8")
    bom = "" if text.startswith(_BOM) else old[:len(old) - len(old.lstrip(_BOM))]
    return line_endings.keep(bom + text, like=old).encode("utf-8")


# ── estado ───────────────────────────────────────────────────────────────────────────────────────────────────────

def _state(cur) -> dict:
    """Ler a linha única de estado da sincronização Git"""
    cur.execute("SELECT * FROM kurisu_git_state WHERE id = 1")
    return cur.fetchone()


def _iso(v: datetime | None) -> str | None:
    """Data em ISO para o JSON; reaproveita o formatador do módulo de notas para manter um só formato."""
    return T._iso(v)  # noqa: SLF001


MERGES_SHOWN = 15


def _recent_merges(cur) -> list[dict]:
    """Últimas mesclas por IA cuja nota ainda existe (a tela oferece abrir a nota e voltar a uma das versões)."""
    cur.execute(
        """SELECT m.id, m.note_id, n.path, m.restored, m.created_at FROM kurisu_merges m
           JOIN kurisu_notes n ON n.id = m.note_id AND n.deleted_at IS NULL
           ORDER BY m.created_at DESC, m.id DESC LIMIT %s""", (MERGES_SHOWN,))
    return [{"id": r["id"], "note_id": r["note_id"], "title": paths.title_from_path(r["path"]), "path": r["path"],
             "restored": r["restored"], "at": _iso(r["created_at"])} for r in cur.fetchall()]


def restore_merge(merge_id: int, side: str) -> dict:
    """Volta a nota a uma das duas versões que existiam antes da mescla por IA (``ours`` = Caderno, ``theirs`` = Obsidian).
    A nota passa a ter esse texto e o próximo ciclo o envia ao repositório."""
    if side not in {"ours", "theirs"}:
        return T._err("Escolha a versão do Caderno ou a do Obsidian.")  # noqa: SLF001
    with T._cursor() as cur:  # noqa: SLF001
        cur.execute("SELECT note_id, ours, theirs FROM kurisu_merges WHERE id = %s", (merge_id,))
        m = cur.fetchone()
    if not m:
        return T._err("Essa mescla não existe mais.")  # noqa: SLF001
    with T._cursor() as cur:  # noqa: SLF001
        cur.execute("SELECT content_hash, deleted_at FROM kurisu_notes WHERE id = %s", (m["note_id"],))
        n = cur.fetchone()
    if not n or n["deleted_at"] is not None:
        return T._err("A nota dessa mescla não está mais no Caderno.")  # noqa: SLF001
    # Reusa T.update_note com base_hash para respeitar versionamento e detecção de conflito do Caderno
    res = T.update_note(m["note_id"], body_md=m[side], base_hash=n["content_hash"])
    if res["status"] != "ok":
        return res
    with T._cursor() as cur:  # noqa: SLF001
        cur.execute("UPDATE kurisu_merges SET restored = %s WHERE id = %s", (side, merge_id))
    return {"status": "ok", "note": res["note"]}


def status() -> dict:
    """Estado do espelho para a tela: configurado?, conectado?, último sync, último erro e o que está pendente."""
    cfg, missing = load_config()
    include, readonly = (cfg.include, cfg.readonly) if cfg else git_scope.env_scope()
    with T._cursor() as cur:  # noqa: SLF001
        st = _state(cur)
        cur.execute("SELECT id, path, content_hash, deleted_at, git_path, git_synced_hash FROM kurisu_notes")
        items = git_scope.local_items(cur.fetchall(), include, readonly)
        merges = _recent_merges(cur)
    busy = bool(st["running_since"] and (rules.now_utc() - st["running_since"]).total_seconds() < BUSY_MINUTES * 60)
    for it in items:
        it["title"] = paths.title_from_path(it["path"])
    return {
        "status": "ok", "configured": cfg is not None, "missing": missing, "enabled": bool(st["enabled"]),
        "repo": cfg.repo if cfg else None, "branch": cfg.branch if cfg else None, "root": cfg.root if cfg else None,
        "include": list(include), "readonly": list(readonly),
        "running": busy, "pending": len(items), "pending_items": items[:PREVIEW_ITEMS], "synced_at": _iso(st["synced_at"]),
        "last_error": st["last_error"], "last_error_at": _iso(st["last_error_at"]), "stats": st["last_stats"] or {},
        "history": st["history"] or [], "merges": merges, "ai_merge": ai_merge.enabled(),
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
    # Verifica existência do repositório e conta notas remotas no escopo antes de ativar.
    client = client or GitHubClient(cfg)
    try:
        client.check()
        _, tree_sha = client.head()
        tree = client.tree(tree_sha)
    except GitError as exc:
        return T._err(str(exc))  # noqa: SLF001
    remote_notes = sum(1 for p in tree if (r := cfg.relative(p)) is not None and _is_note(r) and cfg.in_scope(r))
    with T._cursor() as cur:  # noqa: SLF001
        cur.execute("UPDATE kurisu_git_state SET enabled = TRUE, last_error = NULL, last_error_at = NULL WHERE id = 1")
        cur.execute("SELECT COUNT(*) AS n FROM kurisu_notes WHERE deleted_at IS NULL")
        local = cur.fetchone()["n"]
    return {"status": "ok", "enabled": True, "remote_notes": remote_notes, "local_notes": local,
            "message": f"Conectado. O repositório tem {remote_notes} nota(s) e o Caderno {local}: a primeira sincronização junta as duas."}


def _acquire() -> bool:
    """Tentar assumir o ciclo de sincronização; falha se outro rodou há menos de BUSY_MINUTES"""
    with T._cursor() as cur:  # noqa: SLF001
        # Trava mole: só assume o ciclo se nenhum outro processo iniciou nos últimos BUSY_MINUTES
        cur.execute(
            """UPDATE kurisu_git_state SET running_since = NOW()
               WHERE id = 1 AND (running_since IS NULL OR running_since < NOW() - make_interval(mins => %s))""", (BUSY_MINUTES,))
        return cur.rowcount == 1


def _release() -> None:
    """Liberar a trava do ciclo de sincronização"""
    with T._cursor() as cur:  # noqa: SLF001
        cur.execute("UPDATE kurisu_git_state SET running_since = NULL WHERE id = 1")


def _history_add(cur, entry: dict) -> None:
    """Acrescenta um ciclo ao histórico (mais novo primeiro, até ``HISTORY_MAX``). Repetir o mesmo erro, ou os
    mesmos arquivos deixados de fora, só atualiza a hora."""
    cur.execute("SELECT history FROM kurisu_git_state WHERE id = 1")
    hist = list(cur.fetchone()["history"] or [])
    same = bool(hist) and all(hist[0].get(k) == entry.get(k) for k in ("status", "message", "summary"))
    if same and (entry["status"] == "error" or set(entry["summary"]) == {"skipped"}):
        hist[0] = entry
    else:
        hist.insert(0, entry)
    cur.execute("UPDATE kurisu_git_state SET history = %s::jsonb WHERE id = 1", (json.dumps(hist[:HISTORY_MAX]),))


def _summary_of(stats: dict) -> dict:
    """Só as contagens do ciclo (o histórico não guarda nomes de arquivo, só quantos)."""
    keys = ("imported", "updated", "pushed", "deleted_remote", "deleted_local", "moved", "attachments_pushed", "attachments_pulled")
    out = {k: stats.get(k, 0) for k in keys if stats.get(k)}
    if stats.get("conflicts"):
        out["conflicts"] = len(stats["conflicts"])
    if stats.get("ai_merged"):
        out["ai_merged"] = len(stats["ai_merged"])
    if stats.get("skipped"):
        out["skipped"] = len(stats["skipped"])
    return out


def _finish(commit_sha: str | None, stats: dict) -> None:
    """Fecha o ciclo: grava o último commit visto, as estatísticas e libera a trava mole."""
    with T._cursor() as cur:  # noqa: SLF001
        cur.execute(
            """UPDATE kurisu_git_state SET last_commit_sha = %s, synced_at = NOW(), last_error = NULL, last_error_at = NULL,
                      last_stats = %s::jsonb WHERE id = 1""", (commit_sha, json.dumps(stats)))
        if not stats.get("idle"):   # ciclo sem nada a fazer (a cada 5 min) não vira linha do histórico
            _history_add(cur, {"at": rules.now_utc().isoformat(), "status": "ok", "summary": _summary_of(stats)})


def _fail(message: str) -> None:
    """Registrar a falha do ciclo (último erro e histórico), cortando a mensagem"""
    with T._cursor() as cur:  # noqa: SLF001
        cur.execute("UPDATE kurisu_git_state SET last_error = %s, last_error_at = NOW() WHERE id = 1", (message[:500],))
        _history_add(cur, {"at": rules.now_utc().isoformat(), "status": "error", "message": message[:300]})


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
    # Executa o ciclo sob trava mole, registrando falhas esperadas e inesperadas no banco.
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
    """Gravar na nota o estado do espelho Git (sha do blob, hash sincronizado e caminho)"""
    cur.execute("UPDATE kurisu_notes SET git_blob_sha = %s, git_synced_hash = %s, git_path = %s WHERE id = %s",
                (sha, synced_hash, git_path, note_id))


def _body_of(note_id: str) -> tuple[str, str]:
    """``(texto, content_hash)`` atuais da nota."""
    with T._cursor() as cur:  # noqa: SLF001
        cur.execute("SELECT body_md, content_hash FROM kurisu_notes WHERE id = %s", (note_id,))
        row = cur.fetchone()
    return row["body_md"], row["content_hash"]


@dataclass(frozen=True)
class _Push:
    """Um arquivo a enviar: de qual nota, o hash do texto que ele representa e o conteúdo.

    Attributes:
        note_id: Id da nota.
        text_hash: Hash do texto da nota (o do Caderno, que pode ter outra quebra de linha).
        sha: Sha do arquivo no Git.
        data: Bytes do arquivo; ``None`` = o conteúdo já está no repositório e basta apontar para ele.
        frees: Caminho que a nota deixa (o arquivo de lá é apagado no mesmo commit, se ninguém passar a usá-lo).
    """
    note_id: str
    text_hash: str
    sha: str
    data: bytes | None
    frees: str | None = None


class _Cycle:
    """Estado de UM ciclo: o que enviar, o que apagar e o que gravar no banco depois que o commit der certo."""

    def __init__(self, client: GitHubClient, cfg: Config, remote: dict[str, str], remote_att: dict[str, str], rows: list[dict]):
        """Estado de UM ciclo: o que enviar (``push``), o que apagar (``delete``) e as estatísticas devolvidas no fim."""
        self.client, self.cfg = client, cfg
        self.remote, self.remote_att = remote, remote_att        # caminho no vault → sha
        self.push: dict[str, _Push] = {}                        # caminho → o que enviar
        self.delete: dict[str, str] = {}                        # caminho → id da nota na lixeira cujo arquivo sai
        self.claims = {r["id"]: r["git_path"] for r in rows if r["git_path"] is not None}   # id da nota → arquivo que é dela
        self.saved: set[str] = set()                            # arquivos sem dono cujo conteúdo já está numa nota
        self.stats: dict[str, Any] = {"imported": 0, "updated": 0, "pushed": 0, "deleted_remote": 0, "deleted_local": 0,
                                      "moved": 0, "conflicts": [], "conflict_notes": [], "ai_merged": [],
                                      "attachments_pushed": 0, "attachments_pulled": 0, "skipped": []}
        self.budget = MAX_FILES_PER_CYCLE
        self.reads = MAX_READS_PER_CYCLE
        self.ai_used = 0                                         # mesclas por IA tentadas neste ciclo (limite em ai_merge)
        self.leftover = False

    def track(self, note_id: str, sha: str | None, synced_hash: str | None, git_path: str | None) -> None:
        """Grava na nota o estado do espelho e atualiza de quem é cada arquivo (tudo ``None`` = a nota deixa de ter arquivo)."""
        with T._cursor() as cur:  # noqa: SLF001
            _set_state(cur, note_id, sha, synced_hash, git_path)
        self.claim(note_id, git_path)

    def claim(self, note_id: str, git_path: str | None) -> None:
        """Anota de quem é o arquivo, só na memória do ciclo."""
        if git_path is None:
            self.claims.pop(note_id, None)
        else:
            self.claims[note_id] = git_path

    def skip(self, rel: str, why: str) -> None:
        """Registra um arquivo ignorado no ciclo, com o motivo (aparece na prévia)."""
        self.stats["skipped"].append(f"{rel}: {why}")

    def bytes_of(self, sha: str | None) -> bytes | None:
        """Conteúdo de um arquivo do repositório pelo sha (``None`` se não existe mais)."""
        if not sha:
            return None
        try:
            return self.client.blob(sha)
        except GitError as exc:
            if exc.status == 404:
                return None
            raise

    @contextlib.contextmanager
    def unreadable(self, rel: str) -> Iterator[None]:
        """Arquivo que não é texto UTF-8 fica de fora com um aviso, sem derrubar o ciclo das outras notas."""
        try:
            yield
        except UnicodeDecodeError:
            self.skip(rel, "não é texto UTF-8")

    def text_of(self, sha: str | None) -> str:
        """Texto de um arquivo do repositório pelo sha (vazio se não existe mais)."""
        return _text(self.bytes_of(sha) or b"")

    def send(self, rel: str, note_id: str, text: str, current: bytes | None, frees: str | None = None) -> None:
        """Marca o texto da nota para envio em ``rel``, com as quebras de linha de ``current`` (o arquivo que ele substitui)."""
        data = _file_bytes(text, current)
        self.push[rel] = _Push(note_id, T._hash(text), blob_sha(data), data, frees)  # noqa: SLF001

    def send_edited(self, row: dict, in_repo: bool) -> None:
        """Envia uma nota editada só no Caderno. Acabou o limite de leituras do ciclo? O texto fica para o próximo, mas a
        mudança de lugar vai agora: o caminho antigo pode já ser de outra nota."""
        rel, gp = row["path"], row["git_path"]
        if self.reads <= 0 and in_repo:
            self.leftover = True
            if rel != gp:
                self.push[rel] = _Push(row["id"], row["git_synced_hash"], row["git_blob_sha"], None, gp)
            return
        self.reads -= 1
        body, _ = _body_of(row["id"])
        self.send(rel, row["id"], body, self.bytes_of(row["git_blob_sha"]), gp)

    # ── nota que o repositório conhece → compara os três pontos ──
    def reconcile(self, row: dict, remote_sha: str | None) -> None:
        """Nota que o repositório já conhece: compara os três pontos (texto, arquivo, caminho) e decide enviar, baixar, mesclar ou mover."""
        nid, rel = row["id"], row["path"]
        trashed = row["deleted_at"] is not None
        gp = row["git_path"]
        if self.cfg.is_readonly(gp) or (not trashed and self.cfg.is_readonly(rel)):
            return self._reconcile_readonly(row, remote_sha)
        # Nota na lixeira: só remove no GitHub se o arquivo remoto não mudou desde o último sync
        if trashed:
            if remote_sha is None:
                self.track(nid, None, None, None)
            elif remote_sha == row["git_blob_sha"]:
                self.delete[gp] = nid
            else:
                self.skip(gp, "foi apagada no Caderno mas mudou no repositório; mantive o arquivo")
            return

        local_changed = row["content_hash"] != row["git_synced_hash"] or rel != gp
        if remote_sha is None:                      # o arquivo sumiu do repositório
            if not local_changed:
                self._trash(nid)
            else:
                self.send_edited(row, in_repo=False)
            return
        remote_changed = remote_sha != row["git_blob_sha"]
        if not local_changed and not remote_changed:
            return
        if remote_changed and not local_changed:
            self._pull(row, remote_sha)
        elif local_changed and not remote_changed:
            if row["content_hash"] == row["git_synced_hash"]:    # só mudou de lugar: o mesmo conteúdo, sem baixar nem enviar
                self.push[rel] = _Push(nid, row["content_hash"], remote_sha, None, gp)
            else:
                self.send_edited(row, in_repo=True)
        else:
            self._merge(row, remote_sha, base_sha=row["git_blob_sha"])

    def _trash(self, note_id: str) -> None:
        """O arquivo foi apagado no repositório: a nota vai para a lixeira e deixa de ser dona do caminho."""
        T.delete_note(note_id)
        self.track(note_id, None, None, None)
        self.stats["deleted_local"] += 1

    def _reconcile_readonly(self, row: dict, remote_sha: str | None) -> None:
        """Pasta somente leitura (de onde a nota veio ou para onde foi movida): o repositório manda. Edição feita no Caderno
        nunca sobe, e nota na lixeira não apaga arquivo."""
        nid, gp = row["id"], row["git_path"]
        if row["deleted_at"] is not None:
            if remote_sha is None:                   # o arquivo também já saiu de lá: a nota deixa de ser dona do caminho
                self.track(nid, None, None, None)
            return
        text_changed = row["content_hash"] != row["git_synced_hash"]
        if remote_sha is None:
            if not text_changed and row["path"] == gp:
                self._trash(nid)
            else:
                self.skip(gp, "sumiu do repositório, mas tem edição no Caderno (pasta somente leitura); mantive a nota")
                self.track(nid, None, None, None)
            return
        if remote_sha == row["git_blob_sha"]:
            return
        if text_changed:
            self.skip(gp, "mudou no repositório, mas tem edição no Caderno (pasta somente leitura); mantive a do Caderno")
        else:
            self._pull(row, remote_sha)

    # Só baixa se houver cota disponível no ciclo para evitar estourar timeout/rate limit.
    def _pull(self, row: dict, remote_sha: str) -> None:
        """Baixa a versão do arquivo e grava na nota (origem ``git``), respeitando o limite do ciclo."""
        if self.budget <= 0:
            self.leftover = True
            return
        self.budget -= 1
        theirs = _text(self.client.blob(remote_sha))  # antes de ler a nota: o pedido demora e o dono pode estar digitando
        body, content_hash = _body_of(row["id"])
        if content_hash != row["content_hash"]:      # editada depois que o ciclo começou: no próximo, os dois lados se juntam
            self.leftover = True
            self.skip(row["git_path"], "mudou no Caderno durante a sincronização; tento de novo no próximo ciclo")
            return
        text = line_endings.keep(theirs, like=body)   # só a quebra mudou → fica igual à nota
        if text != body:
            res = T.update_note(row["id"], body_md=text, base_hash=content_hash, source="git")
            if res["status"] != "ok":
                self.skip(row["git_path"], "mudou no Caderno durante a sincronização; tento de novo no próximo ciclo")
                return
            self.stats["updated"] += 1
        self.track(row["id"], remote_sha, T._hash(text), row["git_path"])  # noqa: SLF001 — o que aplicamos, não o que a nota virou depois

    def _merge(self, row: dict, remote_sha: str, base_sha: str | None) -> None:
        """Mescla (3 vias) a nota com o arquivo que mudaram dos dois lados; conflito vira IA ou cópia."""
        rel, gp = row["path"], row["git_path"] or row["path"]
        if self.budget <= 0 and rel == gp:           # nota que mudou de lugar não espera: outra pode estar entrando no caminho antigo
            self.leftover = True
            return
        self.budget -= 1
        file = self.bytes_of(remote_sha)             # os pedidos ao GitHub vêm antes de ler a nota: o dono pode estar digitando
        theirs = _text(file or b"")
        base = self.text_of(base_sha)
        ours, content_hash = _body_of(row["id"])
        if line_endings.keep(theirs, like=ours) == ours:    # os dois lados já chegaram ao mesmo texto
            if rel != gp:                            # …mas em lugares diferentes: o arquivo do repositório vai para o da nota
                self.push[rel] = _Push(row["id"], T._hash(ours), remote_sha, None, gp)  # noqa: SLF001
                return
            self.track(row["id"], remote_sha, T._hash(ours), rel)  # noqa: SLF001
            return
        # Mudança nos dois lados: tenta merge 3 vias; em conflito, tenta IA antes de criar cópia de conflito
        # As três versões entram só com "\n": quebra diferente não pode parecer linha mexida (seria um conflito falso).
        ours_lf = line_endings.to_lf(ours)
        result = merge3.merge(base, ours_lf, theirs)
        if result.conflict:
            merged = self._ai_merge(rel, base_sha, base, ours_lf, theirs)
            if merged is None:
                self._conflict_copy(row, theirs)
                self.send(rel, row["id"], ours, file, gp)  # o repositório passa a ter a versão do Caderno; a dele ficou na cópia
            else:
                merged = line_endings.keep(merged, like=ours)
                res = T.update_note(row["id"], body_md=merged, base_hash=content_hash, source="git")
                if res["status"] != "ok":
                    self.skip(gp, "mudou no Caderno durante a sincronização; tento de novo no próximo ciclo")
                    return
                self.stats["updated"] += 1
                self._log_merge(row, ours, theirs, merged)
                self.send(rel, row["id"], merged, file, gp)
        else:
            text = line_endings.keep(result.text, like=ours)
            if text != ours:
                res = T.update_note(row["id"], body_md=text, base_hash=content_hash, source="git")
                if res["status"] != "ok":
                    self.skip(gp, "mudou no Caderno durante a sincronização; tento de novo no próximo ciclo")
                    return
                self.stats["updated"] += 1
            self.send(rel, row["id"], text, file, gp)

    def _ai_merge(self, rel: str, base_sha: str | None, base: str, ours: str, theirs: str) -> str | None:
        """O texto mesclado pela IA, ou ``None`` para cair na cópia de conflito (IA fora, recusada pelas travas, nota grande,
        limite de mesclas do ciclo)."""
        if not ai_merge.enabled() or self.ai_used >= ai_merge.MAX_PER_CYCLE:
            return None
        self.ai_used += 1
        try:
            return ai_merge.resolve(rel, base if base_sha else None, ours, theirs)
        except ai_merge.MergeUnavailable as exc:
            logger.info("Caderno: mescla por IA não usada em %s (%s); vira cópia de conflito.", rel, exc)
            return None

    def _log_merge(self, row: dict, ours: str, theirs: str, merged: str) -> None:
        """Guarda as duas versões originais (o dono pode voltar a qualquer uma) e conta a mescla no ciclo."""
        # Retenção de 60 dias para snapshots de mescla por IA (tempo hábil para restauração)
        with T._cursor() as cur:  # noqa: SLF001
            cur.execute("DELETE FROM kurisu_merges WHERE created_at < NOW() - INTERVAL '60 days'")
            cur.execute("INSERT INTO kurisu_merges (note_id, path, ours, theirs, merged) VALUES (%s, %s, %s, %s, %s) RETURNING id",
                        (row["id"], row["path"], ours, theirs, merged))
            merge_id = cur.fetchone()["id"]
        self.stats["ai_merged"].append({"id": row["id"], "merge_id": merge_id, "title": paths.title_from_path(row["path"])})

    def _conflict_copy(self, row: dict, theirs: str) -> None:
        """Guarda a versão do repositório como cópia ``Título (conflito …)`` para nada se perder."""
        now = rules.now_utc()
        title = rules.conflict_title(paths.title_from_path(row["path"]), now)
        wanted = paths.join_path(row["folder"], paths.with_md(paths.safe_filename(title)))
        with T._cursor() as cur:  # noqa: SLF001
            path = paths.unique_path(T._taken(cur, wanted), wanted)  # noqa: SLF001
            copy_id = T._insert_note(cur, path, theirs, "git", now, follow_title=False)  # noqa: SLF001
        self.stats["conflicts"].append(paths.title_from_path(row["path"]))
        self.stats["conflict_notes"].append({"id": copy_id, "title": paths.title_from_path(path)})

    # ── nota que o repositório ainda não conhece ──
    def link_or_push(self, row: dict, remote_path: str | None, remote_sha: str | None) -> None:
        """Nota que o repositório ainda não conhece: envia se não há arquivo; se há um com o mesmo caminho, mescla com base vazia."""
        rel = row["path"]
        if remote_sha is None:
            body, _ = _body_of(row["id"])
            self.send(rel, row["id"], body, None)
            return
        row = {**row, "git_path": remote_path}
        self._merge(row, remote_sha, base_sha=None)
        if rel in self.push:
            self.saved.add(remote_path)

    # ── arquivo novo no repositório ──
    def import_file(self, rel: str, sha: str) -> None:
        """Arquivo novo no repositório: importa como nota, respeitando o limite de importações por ciclo.

        Se uma nota do Caderno já usa esse nome, o arquivo entra com o próximo livre (``Nota (2)``) e é renomeado também no
        repositório. Se ela está indo para esse caminho agora, a importação não espera o limite: o conteúdo seria coberto.
        """
        going = self.push.get(rel)
        if going is not None and going.sha == sha:       # já é o arquivo da própria nota (o envio anterior entrou sem resposta)
            self.saved.add(rel)
            return
        if self.budget <= 0 and going is None:
            self.leftover = True
            return
        self.budget -= 1
        text = _text(self.client.blob(sha))
        if len(text) > T.MAX_BODY:
            return self.skip(rel, "texto grande demais")
        err = paths.validate_path(rel)
        if err:
            return self.skip(rel, err)
        now = rules.now_utc()
        with T._cursor() as cur:  # noqa: SLF001
            path, taken = rel, T._taken(cur, rel)  # noqa: SLF001
            if rel.lower() in taken:                     # o nome novo precisa estar livre nos dois lados
                path = paths.unique_path(taken | {p.lower() for p in (*self.remote, *self.push)}, rel)
            note_id = T._insert_note(cur, path, text, "git", now, follow_title=False)  # noqa: SLF001
            cur.execute("SELECT content_hash FROM kurisu_notes WHERE id = %s", (note_id,))
            text_hash = cur.fetchone()["content_hash"]
            _set_state(cur, note_id, sha, text_hash, rel)   # o arquivo dela é este, mesmo que a nota tenha outro nome
        self.claim(note_id, rel)
        self.saved.add(rel)
        if path != rel and not self.cfg.is_readonly(rel):
            self.push[path] = _Push(note_id, text_hash, sha, None, rel)
        self.stats["imported"] += 1

    # ── antes do commit: ninguém cobre o arquivo de ninguém ──
    def settle(self) -> None:
        """Segura os envios que cobririam um arquivo ainda em uso ou cujo conteúdo não está em nenhuma nota.

        O destino está livre se não há arquivo lá, se o arquivo é da própria nota, se a dona dele também está saindo neste
        commit ou se o conteúdo já virou nota. Segurar um envio pode prender outro (a nota não saiu do lugar), então repete
        até nada mudar.
        """
        owners = {gp: nid for nid, gp in self.claims.items()}
        while True:
            leaving = {p.note_id for rel, p in self.push.items() if self.claims.get(p.note_id) != rel} | set(self.delete.values())
            held = [rel for rel, p in self.push.items() if self._occupied(rel, p, owners.get(rel), leaving)]
            if not held:
                break
            for rel in held:
                del self.push[rel]
                self.leftover = True
                self.skip(rel, "já existe outro arquivo com esse nome no repositório; mantive o arquivo e a nota espera")
        # Última conferência: com o plano pronto, nenhum arquivo pode ficar com duas notas nem sumir tendo dona.
        after = {**self.claims, **{p.note_id: rel for rel, p in self.push.items()}}
        for note_id in self.delete.values():
            after.pop(note_id, None)
        final = list(after.values())
        if len(final) != len(set(final)) or self.removed() & set(final):
            logger.error("Caderno: plano do espelho Git recusado (um arquivo ficaria com duas notas ou sumiria).")
            raise GitError("Parei a sincronização antes de enviar para não arriscar nenhum arquivo. Nada foi alterado no repositório.")

    def _occupied(self, rel: str, p: _Push, owner: str | None, leaving: set[str]) -> bool:
        """O caminho de destino ainda tem um arquivo que não pode ser coberto?"""
        if owner is not None:
            return owner != p.note_id and owner not in leaving
        return rel in self.remote and rel not in self.saved and self.remote[rel] != p.sha

    def removed(self) -> set[str]:
        """Arquivos que saem do repositório neste commit: os deixados por notas que mudaram de lugar e os da lixeira."""
        gone = {p.frees for p in self.push.values() if p.frees} | set(self.delete)
        return {rel for rel in gone if rel in self.remote and rel not in self.push}


def _remote_view(client: GitHubClient, cfg: Config) -> tuple[str, str, dict[str, str], dict[str, str]]:
    """``(commit, árvore, notas, anexos)`` do repositório, já só com o que está no escopo do espelho (caminhos do vault)."""
    head_sha, tree_sha = client.head()
    remote: dict[str, str] = {}
    remote_att: dict[str, str] = {}
    # Percorre a árvore recursiva do GitHub filtrando apenas notas e anexos no escopo.
    for full, sha in client.tree(tree_sha).items():
        rel = cfg.relative(full)
        if rel is None or not cfg.in_scope(rel):
            continue
        if _is_note(rel):
            remote[rel] = sha
        elif _is_attachment(rel):
            remote_att[rel] = sha
    return head_sha, tree_sha, remote, remote_att


_ROW_COLS = "id, path, folder, title, content_hash, deleted_at, git_blob_sha, git_synced_hash, git_path"


def _cycle(client: GitHubClient, cfg: Config) -> dict:
    """Um ciclo completo: lê o repositório, classifica cada nota e arquivo, aplica envios/importações e faz o commit."""
    head_sha, tree_sha, remote, remote_att = _remote_view(client, cfg)
    _finish_interrupted(client)      # depois de o repositório responder: sem acesso a ele, a anotação do envio fica guardada

    with T._cursor() as cur:  # noqa: SLF001
        cur.execute(f"SELECT {_ROW_COLS} FROM kurisu_notes")
        all_rows = cur.fetchall()
        cur.execute("SELECT last_commit_sha FROM kurisu_git_state WHERE id = 1")
        last_commit = cur.fetchone()["last_commit_sha"]

    c = _Cycle(client, cfg, remote, remote_att, all_rows)
    _one_owner_each(c, all_rows)
    # `known` vê TODAS as notas (um arquivo já espelhado não é reimportado, mesmo que a pasta tenha saído do escopo);
    # o resto do ciclo só mexe nas notas dentro do escopo — fora dele, nada é enviado, importado nem apagado.
    known = {r["git_path"] for r in all_rows if r["git_path"] is not None}
    rows = [r for r in all_rows if git_scope.row_in_scope(r, cfg.include)]
    _release_wanted(c, rows, known)
    synced = [r for r in rows if r["git_path"] is not None]
    unsynced = [r for r in rows if r["git_path"] is None and r["deleted_at"] is None and not cfg.is_readonly(r["path"])]
    new_remote = {p: s for p, s in remote.items() if p not in known}
    lower = {p.lower(): p for p in new_remote}

    # Nada mudou em lugar nenhum: nem o repositório (mesmo commit) nem as notas.
    local_dirty = bool(unsynced) or any(_has_work(cfg, r, remote.get(r["git_path"])) for r in synced)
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
    new_remote = {p: s for p, s in new_remote.items() if p not in matched_new}

    # Reconcilia notas já rastreadas, vincula/envia notas novas e importa arquivos novos do repositório
    for r in synced:
        with c.unreadable(r["git_path"]):
            c.reconcile(r, remote.get(r["git_path"]))
    claimed: set[str] = set()
    for r in unsynced:
        hit = r["path"] if r["path"] in new_remote else lower.get(r["path"].lower())
        if hit is not None and hit in new_remote:   # já existe um arquivo com esse nome (importação do vault ou colisão)
            claimed.add(hit)
            with c.unreadable(hit):
                c.link_or_push(r, hit, new_remote[hit])
        else:
            c.link_or_push(r, None, None)
    for rel, sha in new_remote.items():
        if rel not in claimed:
            with c.unreadable(rel):
                c.import_file(rel, sha)
    c.settle()

    # Monta todas as mudanças (anexos, notas enviadas e remoções) num único commit atômico no GitHub
    entries, attach_state = _attachment_work(c)
    sent = {rel: p for rel, p in c.push.items() if remote.get(rel) != p.sha}   # arquivo que já está igual não gera commit
    for rel, p in sent.items():
        entry = {"path": cfg.remote(rel), "mode": "100644", "type": "blob"}
        if p.data is None:
            entry["sha"] = p.sha
        elif b"\r" in p.data or p.data.startswith(_BOM.encode()):
            entry["sha"] = client.create_blob(p.data)      # vai em base64: garante os bytes exatos da quebra e do BOM
        else:
            entry["content"] = p.data.decode("utf-8")
        entries.append(entry)
    removed = sorted(c.removed())
    entries += [{"path": cfg.remote(rel), "mode": "100644", "type": "blob", "sha": None} for rel in removed]

    # O estado de cada nota depois do commit: a da lixeira cujo arquivo sai deixa de ser rastreada; a enviada fica com o hash do
    # que FOI enviado (edição feita no meio continua pendente).
    states = [(note_id, None, None, None) for note_id in c.delete.values()]
    states += [(p.note_id, p.sha, p.text_hash, rel) for rel, p in c.push.items()]
    commit_sha = head_sha
    if entries:
        message = f"Caderno: {len(sent)} nota(s) enviada(s), {len(removed)} removida(s)"
        commit_sha = client.commit(head_sha, tree_sha, entries, message, before=lambda sha: _save_pending(sha, states))
        c.stats["pushed"] = len(sent)
        c.stats["deleted_remote"] = len(removed)
        c.stats["attachments_pushed"] = attach_state
    _apply_states(states)

    c.stats["pulled_attachments"] = _pull_attachments(c)
    c.stats["attachments_pulled"] = c.stats.pop("pulled_attachments")
    # Sobrou trabalho (limite por ciclo): não marca o commit como "já visto", para o próximo ciclo continuar.
    return {"last_commit_sha": None if c.leftover else commit_sha, "stats": c.stats}


def _save_pending(commit: str, states: list[tuple]) -> None:
    """Anota o envio que está para entrar: se o ciclo cair antes de gravar as notas, o próximo sabe o que foi enviado."""
    with T._cursor() as cur:  # noqa: SLF001
        cur.execute("UPDATE kurisu_git_state SET pending = %s::jsonb WHERE id = 1", (json.dumps({"commit": commit, "notes": states}),))


def _apply_states(states: list) -> None:
    """Grava o estado das notas de um commit que entrou e encerra o envio, numa transação só: ou vale tudo, ou nada."""
    with T._cursor() as cur:  # noqa: SLF001
        for state in states:
            _set_state(cur, *state)
        cur.execute("UPDATE kurisu_git_state SET pending = NULL WHERE id = 1")


def _finish_interrupted(client: GitHubClient) -> None:
    """Termina o envio que um ciclo anterior deixou pela metade (a rede ou o processo caiu depois de a branch avançar).

    Sem isto, uma nota continuaria dona de um caminho que já é de outra e receberia o texto dela. O que mudou no Caderno
    depois daquele envio não se perde: o hash gravado é o do texto enviado, então a edição continua pendente.
    """
    with T._cursor() as cur:  # noqa: SLF001
        pending = _state(cur)["pending"]
    if pending:
        _apply_states(pending["notes"] if client.contains(pending["commit"]) else [])


def _has_work(cfg: Config, r: dict, remote_sha: str | None) -> bool:
    """A nota espelhada tem algo a enviar, baixar ou apagar?"""
    same_file = remote_sha == r["git_blob_sha"]
    if r["deleted_at"] is not None:      # na lixeira, o arquivo que mudou no repositório é mantido (ver ``reconcile``)
        return not cfg.is_readonly(r["git_path"]) and (same_file or remote_sha is None)
    edited = r["content_hash"] != r["git_synced_hash"]
    if cfg.is_readonly(r["git_path"]) or cfg.is_readonly(r["path"]):    # edição em pasta somente leitura não conta
        return not same_file and not edited
    return edited or r["path"] != r["git_path"] or not same_file


def _one_owner_each(c: _Cycle, rows: list[dict]) -> None:
    """Acerta um estado antigo em que duas notas dizem ser donas do mesmo arquivo: fica uma, e a outra volta a ser nota sem
    arquivo (o ciclo a envia ou a liga ao arquivo com o nome dela). Vence a nota ativa que está nesse caminho."""
    best: dict[str, dict] = {}
    for r in sorted((r for r in rows if r["git_path"] is not None),
                    key=lambda r: (r["deleted_at"] is not None, r["path"] != r["git_path"], r["id"])):
        if best.setdefault(r["git_path"], r) is not r:
            c.track(r["id"], None, None, None)
            r["git_path"] = None


def _release_wanted(c: _Cycle, rows: list[dict], known: set[str]) -> None:
    """Nota na lixeira cujo arquivo mudou no repositório mantém o arquivo. Mas, se outra nota agora usa esse nome, o arquivo
    volta a ser "novo" (tirado de ``known``): o texto dele entra como nota antes de o caminho mudar de dono."""
    wanted = {r["path"] for r in rows if r["deleted_at"] is None and r["git_path"] != r["path"] and not c.cfg.is_readonly(r["path"])}
    for r in rows:
        gp = r["git_path"]
        if r["deleted_at"] is not None and gp in wanted and c.remote.get(gp) not in (None, r["git_blob_sha"]):
            c.track(r["id"], None, None, None)
            r["git_path"] = None
            known.discard(gp)


def _move_local(c: _Cycle, row: dict, new_rel: str) -> None:
    """Aplica no Caderno um renome/mover feito no repositório (pasta e título novos) e atualiza ``row``."""
    err = paths.validate_path(new_rel)
    if err:                                   # nome que o Caderno não aceita: a nota e o arquivo ficam como estão
        c.skip(new_rel, err)
        row["git_path"] = row["path"] = new_rel
        return
    folder = "/".join(paths.split_path(new_rel)[:-1])
    res = T.move_note(row["id"], folder=folder, title=paths.title_from_path(new_rel))
    # O arquivo da nota é o do caminho novo, mesmo se o Caderno não pôde usar esse nome (já ocupado): aí, neste mesmo ciclo,
    # o arquivo recebe o nome que a nota tem.
    c.track(row["id"], row["git_blob_sha"], row["git_synced_hash"], new_rel)
    row["git_path"] = new_rel
    if res["status"] != "ok":
        c.skip(new_rel, res.get("message", "não consegui mover a nota"))
        return
    row["path"] = res["note"]["path"]
    c.stats["moved"] += 1


# ── anexos ───────────────────────────────────────────────────────────────────────────────────────────────────────

def _local_attachments() -> list[dict]:
    """Listar os anexos locais (caminho, tamanho e se é privado)"""
    with T._cursor() as cur:  # noqa: SLF001
        cur.execute("SELECT path, size, private FROM kurisu_attachments")
        return cur.fetchall()


def _attachments_in_sync(cfg: Config, remote_att: dict[str, str]) -> bool:
    """Os anexos locais já estão todos no repositório (ou o espelho de anexos está desligado)?"""
    if not cfg.attach_enabled:
        return True
    low = {p.lower() for p in remote_att}
    local = _local_attachments()
    return all(a["path"].lower() in low or a["size"] > cfg.attach_max or a["private"] for a in local) and \
        all(p.lower() in {a["path"].lower() for a in local} for p in remote_att)


def _attachment_work(c: _Cycle) -> tuple[list[dict], int]:
    """Anexos locais que o repositório ainda não tem (até o limite de tamanho; os grandes ficam só no GCS)."""
    entries: list[dict] = []
    if not c.cfg.attach_enabled:
        return entries, 0
    have = {p.lower() for p in c.remote_att}
    n = 0
    # Envia anexos locais faltantes respeitando limite de tamanho e cota por ciclo.
    for a in _local_attachments():
        # Anexo privado nunca sai da Makima.
        if a["private"] or a["path"].lower() in have or a["size"] > c.cfg.attach_max or n >= MAX_ATTACH_PER_CYCLE:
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


# ── prévia (somente leitura) ─────────────────────────────────────────────────────────────────────────────────────

_PREVIEW_ORDER = ("both", "link", "new", "changed", "moved", "trashed", "pull", "moved_remote", "deleted_remote", "skipped", "import")


def preview(client: GitHubClient | None = None) -> dict:
    """O que um ciclo faria AGORA, sem escrever nada (nem no banco, nem no repositório) e sem pegar a trava.

    ``items`` (até ``PREVIEW_ITEMS``) tem ``{note_id, path, title, state}``; ``state`` é ``new | changed | moved | trashed``
    (sobem), ``pull | moved_remote | deleted_remote`` (descem), ``import`` (arquivo novo no repositório), ``link`` (nota e
    arquivo de mesmo nome que serão juntados), ``both`` (mudou nos dois lados: será mesclada) ou ``skipped`` (não entra,
    com ``reason``). ``counts`` é sempre completo.
    """
    cfg, missing = load_config()
    if not cfg:
        return T._err(f"Falta configurar o servidor: {', '.join(missing)}.")  # noqa: SLF001
    try:
        head_sha, _, remote, remote_att = _remote_view(client or GitHubClient(cfg), cfg)
    except GitError as exc:
        return T._err(str(exc))  # noqa: SLF001
    with T._cursor() as cur:  # noqa: SLF001
        cur.execute(f"SELECT {_ROW_COLS} FROM kurisu_notes")
        all_rows = cur.fetchall()
        st = _state(cur)

    items: dict[str, dict] = {it["note_id"]: it for it in git_scope.local_items(all_rows, cfg.include, cfg.readonly)}
    extra: list[dict] = []
    known = {r["git_path"] for r in all_rows if r["git_path"] is not None}
    rows = [r for r in all_rows if git_scope.row_in_scope(r, cfg.include)]
    new_remote = {p: s for p, s in remote.items() if p not in known}
    by_sha = {s: p for p, s in new_remote.items()}
    matched: set[str] = set()
    # Classifica cada nota já sincronizada sem alterar o banco nem o repositório
    for r in rows:
        gp = r["git_path"]
        if gp is None or r["deleted_at"] is not None:
            continue
        local_changed = r["content_hash"] != r["git_synced_hash"] or r["path"] != gp
        remote_sha = remote.get(gp)
        if remote_sha is None:                                   # o arquivo sumiu do caminho de sempre
            new_rel = by_sha.get(r["git_blob_sha"]) if not local_changed else None
            if new_rel and new_rel not in matched:
                matched.add(new_rel)
                extra.append({"note_id": r["id"], "path": new_rel, "state": "moved_remote"})
            elif not local_changed:
                extra.append({"note_id": r["id"], "path": gp, "state": "deleted_remote"})
            continue
        if remote_sha == r["git_blob_sha"]:
            continue
        if cfg.is_readonly(gp):
            state = "skipped" if local_changed else "pull"
            reason = "mudou no repositório, mas tem edição no Caderno (somente leitura)" if local_changed else None
            extra.append({"note_id": r["id"], "path": gp, "state": state, "reason": reason})
        elif local_changed:
            items.pop(r["id"], None)
            extra.append({"note_id": r["id"], "path": gp, "state": "both"})
        else:
            extra.append({"note_id": r["id"], "path": gp, "state": "pull"})

    lower = {p.lower(): p for p in remote}
    claimed: set[str] = set()
    for r in rows:
        if r["git_path"] is not None or r["deleted_at"] is not None or cfg.is_readonly(r["path"]):
            continue
        hit = lower.get(r["path"].lower())
        if hit is not None and hit in new_remote and hit not in matched:
            claimed.add(hit)
            items[r["id"]] = {"note_id": r["id"], "path": hit, "state": "link"}
    for rel in new_remote:
        if rel in matched or rel in claimed:
            continue
        err = paths.validate_path(rel)
        extra.append({"note_id": None, "path": rel, "state": "skipped" if err else "import", "reason": err})

    listed = [*items.values(), *extra]
    counts = Counter(i["state"] for i in listed)
    listed.sort(key=lambda i: (_PREVIEW_ORDER.index(i["state"]), i["path"].lower()))
    for it in listed:
        it.setdefault("title", paths.title_from_path(it["path"]))

    local_atts = _local_attachments() if cfg.attach_enabled else []
    remote_low = {p.lower() for p in remote_att}
    local_low = {a["path"].lower() for a in local_atts}
    return {
        "status": "ok", "enabled": bool(st["enabled"]), "first_sync": st["last_commit_sha"] is None,
        "behind": head_sha != st["last_commit_sha"], "counts": dict(counts), "total": len(listed),
        "items": listed[:PREVIEW_ITEMS], "truncated": len(listed) > PREVIEW_ITEMS,
        "remote_notes": len(remote), "local_notes": sum(1 for r in rows if r["deleted_at"] is None),
        "attachments": {
            "push": sum(1 for a in local_atts if a["path"].lower() not in remote_low and a["size"] <= cfg.attach_max),
            "pull": sum(1 for p in remote_att if p.lower() not in local_low),
        },
    }
