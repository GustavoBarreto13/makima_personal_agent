"""GitHub de mentira com Git de verdade: a API que o espelho usa, servida em 127.0.0.1 sobre um repositório *bare*.

O espelho (``agents/kurisu/notes/git_sync.py``) fala só a API Git Data do GitHub. Aqui cada chamada vira um comando do
``git`` num repositório descartável; assim o teste passa pelo cliente HTTP real, por árvores, commits e shas reais, e um
clone comum faz o papel do Obsidian (plugin *Obsidian Git*).

Usage:
    with github_local(tmp_path / "vault.git", token="t") as gh:
        gh.url      # endereço para usar no lugar de https://api.github.com
"""

import base64
import contextlib
import json
import os
import subprocess
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable, Iterator


def git(cwd: Path, *args: str, data: bytes | None = None, env: dict | None = None) -> bytes:
    """Rodar o ``git`` sem ler a configuração da máquina e devolver a saída; erro levanta ``CalledProcessError``."""
    isolado = {"PATH": os.environ["PATH"], "HOME": str(cwd), "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
               "GIT_AUTHOR_NAME": "Teste", "GIT_AUTHOR_EMAIL": "t@example.invalid",
               "GIT_COMMITTER_NAME": "Teste", "GIT_COMMITTER_EMAIL": "t@example.invalid", **(env or {})}
    return subprocess.run(["git", "-c", "core.autocrlf=false", "-c", "core.quotepath=false", *args], cwd=cwd, input=data,
                          env=isolado, capture_output=True, check=True).stdout


class GitHubLocal:
    """O repositório e o que os testes querem saber dele.

    Attributes:
        url: Endereço da API local.
        repo: Pasta do repositório *bare*.
        writes: Pedidos que gravam (``POST``/``PATCH``) recebidos até agora.
        drop_push_answer: A branch avança, mas a resposta não chega (uma vez): queda de rede depois do envio.
        before_push: Função chamada uma vez logo antes de a branch avançar (simula alguém enviando no meio do ciclo).
    """

    def __init__(self, repo: Path, token: str) -> None:
        self.repo, self.token, self.url = repo, token, ""
        self.writes: list[str] = []
        self.before_push: Callable[[], None] | None = None
        self.drop_push_answer = False

    def head(self) -> str:
        return git(self.repo, "rev-parse", "main").decode().strip()

    def read(self, path: str) -> bytes | None:
        """Bytes do arquivo na branch, ou ``None`` se ele não existe."""
        try:
            return git(self.repo, "cat-file", "blob", f"main:{path}")
        except subprocess.CalledProcessError:
            return None

    def files(self) -> set[str]:
        return set(git(self.repo, "ls-tree", "-r", "--name-only", "-z", "main").decode().split("\0")) - {""}

    def answer(self, method: str, path: str, body: dict) -> tuple[int, dict]:
        """Responder um pedido como o GitHub responderia (só o que o cliente do espelho usa)."""
        g = lambda *a, **kw: git(self.repo, *a, **kw)  # noqa: E731
        kind, _, rest = path.removeprefix("/git/").partition("/")
        if method == "GET" and path == "":
            return 200, {"full_name": "dono/vault"}
        if method == "GET" and kind == "ref":
            return 200, {"object": {"sha": g("rev-parse", "--verify", f"refs/{rest}").decode().strip()}}
        if method == "GET" and kind == "commits":
            return 200, {"tree": {"sha": g("rev-parse", f"{rest}^{{tree}}").decode().strip()}}
        if method == "GET" and kind == "trees":
            linhas = [e.partition("\t") for e in g("ls-tree", "-r", "-t", "-z", rest).decode().split("\0") if e]
            return 200, {"truncated": False, "tree": [{"path": p, "type": meta.split()[1], "sha": meta.split()[2]} for meta, _, p in linhas]}
        if method == "GET" and kind == "blobs":
            return 200, {"encoding": "base64", "content": base64.encodebytes(g("cat-file", "blob", rest)).decode()}
        if method == "GET" and path.startswith("/compare/"):
            commit, _, branch = path.removeprefix("/compare/").partition("...")
            g("cat-file", "-e", commit)                                              # commit desconhecido: 404
            try:
                g("merge-base", "--is-ancestor", commit, branch)
            except subprocess.CalledProcessError:
                return 200, {"status": "diverged"}
            return 200, {"status": "ahead"}
        self.writes.append(f"{method} {kind}")
        if kind == "blobs":
            return 201, {"sha": g("hash-object", "-w", "--stdin", data=base64.b64decode(body["content"])).decode().strip()}
        if kind == "trees":
            # Índice próprio por pedido: monta a árvore nova sem precisar de uma pasta de trabalho.
            env = {"GIT_INDEX_FILE": str(self.repo / f"index-{uuid.uuid4().hex}")}
            g("read-tree", body["base_tree"], env=env)
            for e in body["tree"]:
                if "content" in e:
                    e["sha"] = g("hash-object", "-w", "--stdin", data=e["content"].encode()).decode().strip()
                modo = e["mode"] if e["sha"] else "0"
                if not e["sha"]:
                    g("ls-files", "--error-unmatch", "--", e["path"], env=env)   # apagar o que não existe é erro lá também
                g("update-index", "--add", "-z", "--index-info", data=f"{modo} {e['sha'] or '0' * 40}\t{e['path']}\0".encode(), env=env)
            return 201, {"sha": g("write-tree", env=env).decode().strip()}
        if kind == "commits":
            pais = [x for p in body["parents"] for x in ("-p", p)]
            return 201, {"sha": g("commit-tree", body["tree"], *pais, "-m", body["message"]).decode().strip()}
        if kind == "refs":
            gancho, self.before_push = self.before_push, None
            if gancho:
                gancho()
            assert body["force"] is False, "o espelho nunca pode forçar a branch"
            g("merge-base", "--is-ancestor", f"refs/{rest}", body["sha"])   # não avança em linha reta: falha, vira 422
            g("update-ref", f"refs/{rest}", body["sha"])
            if self.drop_push_answer:
                self.drop_push_answer = False
                return 502, {"message": "Bad Gateway"}
            return 200, {}
        return 404, {"message": "Not Found"}


@contextlib.contextmanager
def github_local(repo: Path, token: str) -> Iterator[GitHubLocal]:
    """Criar o repositório *bare* vazio em ``repo`` e servir a API dele enquanto o bloco durar."""
    repo.mkdir(parents=True)
    git(repo, "init", "--bare", "-q", "-b", "main")
    gh = GitHubLocal(repo, token)

    class Handler(BaseHTTPRequestHandler):
        def _go(self) -> None:
            corpo = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            caminho = self.path.partition("?")[0].removeprefix("/repos/dono/vault")
            if self.headers.get("Authorization") != f"Bearer {gh.token}":
                codigo, resposta = 401, {"message": "Bad credentials"}
            else:
                try:
                    codigo, resposta = gh.answer(self.command, caminho, json.loads(corpo or b"{}"))
                except subprocess.CalledProcessError as exc:
                    codigo, resposta = (404 if self.command == "GET" else 422), {"message": exc.stderr.decode()[:200]}
            dados = json.dumps(resposta).encode()
            self.send_response(codigo)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(dados)))
            self.end_headers()
            self.wfile.write(dados)

        do_GET = do_POST = do_PATCH = _go

        def log_message(self, *args: object) -> None:
            """Silenciar o registro de acesso no terminal do teste."""

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    gh.url = f"http://127.0.0.1:{server.server_port}"
    try:
        yield gh
    finally:
        server.shutdown()
        server.server_close()
