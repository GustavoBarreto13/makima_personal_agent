"""Spec 080 · espelho Git — ciclo de sincronização com um GitHub falso em memória.

Precisa de um PostgreSQL descartável:
    export DATABASE_URL="postgresql://postgres:test@127.0.0.1:55432/makima_test"
    pytest tests/agents/test_kurisu_git_sync.py -v
"""

import os

import pytest

from agents.kurisu.notes import attachments as A, git_sync as G, tools as T
from agents.kurisu.notes.git_sync import GitError, blob_sha

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL não definida")

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


class FakeGitHub:
    """Repositório em memória com a mesma interface do GitHubClient."""

    def __init__(self, files: dict[str, bytes] | None = None, root: str = ""):
        self.files: dict[str, bytes] = {}
        self.blobs: dict[str, bytes] = {}
        self.commits = 0
        self.fail_next_commit: GitError | None = None
        self.on_commit = None            # gancho para simular edição no meio do ciclo
        self.root = root
        for p, data in (files or {}).items():
            self.put(p, data)

    def put(self, path: str, data: bytes | str) -> None:
        data = data.encode() if isinstance(data, str) else data
        full = f"{self.root}/{path}" if self.root else path
        self.files[full] = data
        self.blobs[blob_sha(data)] = data

    def remove(self, path: str) -> None:
        self.files.pop(f"{self.root}/{path}" if self.root else path)

    def text(self, path: str) -> str | None:
        data = self.files.get(f"{self.root}/{path}" if self.root else path)
        return None if data is None else data.decode()

    # ── interface do cliente ──
    def check(self): pass
    def head(self):
        # o sha do commit muda quando o conteúdo muda — por quem for (o ciclo ou alguém editando no Obsidian)
        import hashlib
        state = "|".join(f"{p}:{blob_sha(d)}" for p, d in sorted(self.files.items()))
        sha = hashlib.sha1(state.encode()).hexdigest()
        return (f"commit-{sha}", f"tree-{sha}")
    def tree(self, _sha): return {p: blob_sha(d) for p, d in self.files.items()}
    def blob(self, sha):
        if sha not in self.blobs:
            raise GitError("não achei", 404)
        return self.blobs[sha]
    def create_blob(self, data):
        sha = blob_sha(data)
        self.blobs[sha] = data
        return sha

    def commit(self, parent, base_tree, entries, message):
        if self.fail_next_commit:
            err, self.fail_next_commit = self.fail_next_commit, None
            raise err
        if self.on_commit:
            hook, self.on_commit = self.on_commit, None
            hook()
        for e in entries:
            if e.get("sha") is None and "content" not in e:
                self.files.pop(e["path"], None)
            elif "content" in e:
                self.put_full(e["path"], e["content"].encode())
            else:
                self.files[e["path"]] = self.blobs[e["sha"]]
        self.commits += 1
        return self.head()[0]

    def put_full(self, full: str, data: bytes) -> None:
        self.files[full] = data
        self.blobs[blob_sha(data)] = data


class FakeBucket:
    def __init__(self): self.objects: dict[str, bytes] = {}
    def blob(self, key):
        outer = self
        class _B:
            def upload_from_string(self, data, content_type=None): outer.objects[key] = data
            def download_as_bytes(self): return outer.objects[key]
        return _B()


@pytest.fixture()
def banco(monkeypatch):
    from agents.kurisu.notes import schema
    from tests.agents.db_testing import banco_temporario
    monkeypatch.setenv("NOTES_GIT_REPO", "dono/vault")
    monkeypatch.setenv("NOTES_GIT_TOKEN", "segredo")
    monkeypatch.delenv("NOTES_GIT_ROOT", raising=False)
    bucket = FakeBucket()
    monkeypatch.setattr(A, "_bucket", lambda: bucket)
    with banco_temporario("kurisu_git_pytest", ["agents/kurisu/notes/schema_pg.sql"]):
        schema.reset_for_tests()
        yield bucket


def conectar(gh):
    r = G.connect(client=gh)
    assert r["status"] == "ok", r
    return r


def nota(title="Ideia", folder="", body=None):
    return T.create_note(title=title, folder=folder, body=body)["note"]


def edit(note_id, body):
    cur = T.get_note(note_id)["note"]
    r = T.update_note(note_id, body_md=body, base_hash=cur["content_hash"])
    assert r["status"] == "ok", r
    return r["note"]


def body(note_id) -> str:
    return T.get_note(note_id)["note"]["body_md"]


# ── conexão ──────────────────────────────────────────────────────────────────────────────────────────────────────

def test_nada_acontece_antes_de_conectar(banco):
    nota("Ideia")
    gh = FakeGitHub()
    assert G.run(client=gh)["status"] == "disabled" and not gh.files


def test_conectar_conta_o_que_ja_existe(banco):
    nota("Uma")
    gh = FakeGitHub({"A.md": "# A\n", "B.md": "# B\n", ".obsidian/app.json": "{}", "foto.png": b"x"})
    r = conectar(gh)
    assert r["remote_notes"] == 2 and r["local_notes"] == 1
    assert G.status()["enabled"] is True


def test_sem_configuracao_do_servidor_explica(banco, monkeypatch):
    monkeypatch.delenv("NOTES_GIT_TOKEN")
    r = G.connect()
    assert r["status"] == "error" and "NOTES_GIT_TOKEN" in r["message"]
    assert "segredo" not in str(G.status())          # o token nunca aparece nas respostas


# ── nota → repositório ───────────────────────────────────────────────────────────────────────────────────────────

def test_primeiro_ciclo_envia_as_notas_com_a_mesma_pasta_e_nome(banco):
    a = nota("Cálculo", folder="Faculdade/Mat", body="# Cálculo\n\nlimites\n")
    gh = FakeGitHub()
    conectar(gh)
    r = G.run(client=gh)
    assert r["status"] == "ok" and r["stats"]["pushed"] == 1
    assert gh.text("Faculdade/Mat/Cálculo.md") == "# Cálculo\n\nlimites\n"
    assert G.status()["pending"] == 0 and G.status()["synced_at"]
    assert a["path"] == "Faculdade/Mat/Cálculo.md"


def test_segundo_ciclo_sem_mudancas_nao_faz_commit(banco):
    nota("Ideia")
    gh = FakeGitHub()
    conectar(gh)
    G.run(client=gh)
    commits = gh.commits
    r = G.run(client=gh)
    assert r["status"] == "ok" and r["stats"].get("idle") and gh.commits == commits


def test_editar_a_nota_atualiza_o_arquivo(banco):
    n = nota("Ideia", body="# Ideia\n\nv1\n")
    gh = FakeGitHub()
    conectar(gh)
    G.run(client=gh)
    edit(n["id"], "# Ideia\n\nv2\n")
    assert G.status()["pending"] == 1
    G.run(client=gh)
    assert gh.text("Ideia.md") == "# Ideia\n\nv2\n" and G.status()["pending"] == 0


def test_renomear_a_nota_move_o_arquivo(banco):
    n = nota("Velho", body="# Velho\n\nx\n")
    gh = FakeGitHub()
    conectar(gh)
    G.run(client=gh)
    T.move_note(n["id"], folder="Arquivo", title="Novo")
    G.run(client=gh)
    assert gh.text("Arquivo/Novo.md") == "# Velho\n\nx\n" and gh.text("Velho.md") is None


def test_nota_na_lixeira_apaga_o_arquivo(banco):
    n = nota("Descartável")
    gh = FakeGitHub()
    conectar(gh)
    G.run(client=gh)
    assert gh.text("Descartável.md")
    T.delete_note(n["id"])
    G.run(client=gh)
    assert gh.text("Descartável.md") is None
    assert G.run(client=gh)["stats"].get("idle")      # e a nota deixou de ser rastreada


# ── repositório → nota ───────────────────────────────────────────────────────────────────────────────────────────

def test_importa_o_vault_inteiro_e_ignora_obsidian_e_o_que_nao_e_nota(banco):
    gh = FakeGitHub({
        "Livros/Dune.md": "# Dune\r\n\r\ngostei\r\n", "Ideia.md": "# Ideia\n", ".obsidian/workspace.md": "x",
        "Pasta/.oculta/Nota.md": "x", "leia.txt": "x", "script.js": "x",
    })
    conectar(gh)
    r = G.run(client=gh)
    assert r["stats"]["imported"] == 2
    titles = {n["path"] for n in T.list_notes()["items"]}
    assert titles == {"Livros/Dune.md", "Ideia.md"}
    dune = next(n for n in T.list_notes()["items"] if n["path"] == "Livros/Dune.md")
    assert body(dune["id"]) == "# Dune\n\ngostei\n"          # CRLF do Windows vira \n


def test_editar_o_arquivo_atualiza_a_nota(banco):
    n = nota("Ideia", body="# Ideia\n\nv1\n")
    gh = FakeGitHub()
    conectar(gh)
    G.run(client=gh)
    gh.put("Ideia.md", "# Ideia\n\nescrita no Obsidian\n")
    r = G.run(client=gh)
    assert r["stats"]["updated"] == 1 and body(n["id"]) == "# Ideia\n\nescrita no Obsidian\n"
    with T._cursor() as cur:   # noqa: SLF001
        cur.execute("SELECT last_source FROM kurisu_notes WHERE id = %s", (n["id"],))
        assert cur.fetchone()["last_source"] == "git"          # a origem da última escrita aparece no histórico


def test_arquivo_apagado_manda_a_nota_para_a_lixeira(banco):
    n = nota("Ideia")
    gh = FakeGitHub()
    conectar(gh)
    G.run(client=gh)
    gh.remove("Ideia.md")
    r = G.run(client=gh)
    assert r["stats"]["deleted_local"] == 1 and T.get_note(n["id"])["status"] == "error"


def test_arquivo_apagado_mas_nota_editada_recria_o_arquivo(banco):
    n = nota("Ideia", body="# Ideia\n\nv1\n")
    gh = FakeGitHub()
    conectar(gh)
    G.run(client=gh)
    gh.remove("Ideia.md")
    edit(n["id"], "# Ideia\n\nv2 só aqui\n")
    G.run(client=gh)
    assert gh.text("Ideia.md") == "# Ideia\n\nv2 só aqui\n" and T.get_note(n["id"])["status"] == "ok"


def test_renomear_o_arquivo_no_repositorio_move_a_nota(banco):
    n = nota("Velho", body="# Velho\n\nx\n")
    gh = FakeGitHub()
    conectar(gh)
    G.run(client=gh)
    conteudo = gh.files["Velho.md"]
    gh.remove("Velho.md")
    gh.put("Pasta/Novo.md", conteudo)
    r = G.run(client=gh)
    assert r["stats"]["moved"] == 1
    assert T.get_note(n["id"])["note"]["path"] == "Pasta/Novo.md" and len(T.list_notes()["items"]) == 1


# ── os dois lados mudaram ────────────────────────────────────────────────────────────────────────────────────────

BASE = "# Ideia\n\nlinha 1\nlinha 2\nlinha 3\nlinha 4\n"


def test_trechos_diferentes_nos_dois_lados_se_combinam(banco):
    n = nota("Ideia", body=BASE)
    gh = FakeGitHub()
    conectar(gh)
    G.run(client=gh)
    edit(n["id"], BASE.replace("linha 1", "NOTA"))
    gh.put("Ideia.md", BASE.replace("linha 4", "ARQUIVO"))
    r = G.run(client=gh)
    merged = BASE.replace("linha 1", "NOTA").replace("linha 4", "ARQUIVO")
    assert r["stats"]["conflicts"] == [] and body(n["id"]) == merged and gh.text("Ideia.md") == merged


def test_mesmo_trecho_vira_nota_de_conflito_e_nada_se_perde(banco):
    n = nota("Ideia", body=BASE)
    gh = FakeGitHub()
    conectar(gh)
    G.run(client=gh)
    edit(n["id"], BASE.replace("linha 2", "versão da nota"))
    gh.put("Ideia.md", BASE.replace("linha 2", "versão do Obsidian"))
    r = G.run(client=gh)
    assert r["stats"]["conflicts"] == ["Ideia"]
    paths_ = {x["path"] for x in T.list_notes()["items"]}
    copia = next(p for p in paths_ if "conflito" in p)
    assert body(n["id"]) == BASE.replace("linha 2", "versão da nota")           # a nota segue como estava
    assert gh.text("Ideia.md") == body(n["id"])                                  # o repositório recebe a da nota
    assert "versão do Obsidian" in body(next(x["id"] for x in T.list_notes()["items"] if x["path"] == copia))
    G.run(client=gh)                                                             # e a cópia vai para o repositório
    assert gh.text(copia) is not None


def test_nota_nova_com_o_mesmo_nome_de_um_arquivo_igual_apenas_liga(banco):
    nota("Ideia", body="# Ideia\n\nigual\n")
    gh = FakeGitHub({"Ideia.md": "# Ideia\n\nigual\n"})
    conectar(gh)
    r = G.run(client=gh)
    assert r["stats"]["conflicts"] == [] and len(T.list_notes()["items"]) == 1 and r["stats"]["imported"] == 0


def test_nota_nova_com_o_mesmo_nome_de_um_arquivo_diferente_gera_conflito(banco):
    nota("Ideia", body="# Ideia\n\nminha\n")
    gh = FakeGitHub({"Ideia.md": "# Ideia\n\ndo vault\n"})
    conectar(gh)
    r = G.run(client=gh)
    assert r["stats"]["conflicts"] == ["Ideia"] and len(T.list_notes()["items"]) == 2


# ── robustez ─────────────────────────────────────────────────────────────────────────────────────────────────────

def test_repositorio_que_mudou_no_meio_falha_sem_perder_nada_e_tenta_de_novo(banco):
    n = nota("Ideia", body="# Ideia\n\nv1\n")
    gh = FakeGitHub()
    conectar(gh)
    gh.fail_next_commit = GitError("O repositório mudou durante a sincronização", 422)
    r = G.run(client=gh)
    assert r["status"] == "error" and G.status()["last_error"] and G.status()["pending"] == 1
    assert G.run(client=gh)["status"] == "ok" and gh.text("Ideia.md") == body(n["id"])
    assert G.status()["last_error"] is None


def test_edicao_feita_durante_o_envio_continua_pendente(banco):
    n = nota("Ideia", body="# Ideia\n\nv1\n")
    gh = FakeGitHub()
    conectar(gh)
    gh.on_commit = lambda: edit(n["id"], "# Ideia\n\nv2 digitada no meio do envio\n")
    G.run(client=gh)
    assert gh.text("Ideia.md") == "# Ideia\n\nv1\n" and G.status()["pending"] == 1     # não foi marcada como sincronizada
    G.run(client=gh)
    assert gh.text("Ideia.md") == "# Ideia\n\nv2 digitada no meio do envio\n"


def test_ciclo_em_andamento_nao_e_duplicado(banco):
    nota("Ideia")
    gh = FakeGitHub()
    conectar(gh)
    assert G._acquire() is True            # noqa: SLF001
    assert G.run(client=gh)["status"] == "busy"
    G._release()                           # noqa: SLF001
    assert G.run(client=gh)["status"] == "ok"


def test_desligar_para_tudo(banco):
    nota("Ideia")
    gh = FakeGitHub()
    conectar(gh)
    G.connect(enabled=False)
    assert G.run(client=gh)["status"] == "disabled" and not gh.files


def test_subpasta_do_vault_no_repositorio(banco, monkeypatch):
    monkeypatch.setenv("NOTES_GIT_ROOT", "vault/")
    nota("Ideia", body="# Ideia\n")
    gh = FakeGitHub({"README.md": "fora do vault"}, root="")
    gh.root = "vault"
    conectar(gh)
    G.run(client=gh)
    assert gh.files.get("vault/Ideia.md") == b"# Ideia\n" and "README.md" in gh.files
    assert {n["path"] for n in T.list_notes()["items"]} == {"Ideia.md"}     # README.md está fora da subpasta: não entra


# ── anexos ───────────────────────────────────────────────────────────────────────────────────────────────────────

def test_anexo_pequeno_vai_para_o_repositorio_e_o_grande_fica_so_no_gcs(banco, monkeypatch):
    monkeypatch.setenv("NOTES_GIT_ATTACH_MAX_BYTES", "100")
    pequeno = A.store(PNG, "foto.png")["attachment"]
    grande = A.store(PNG + b"\x01" * 500, "grande.png")["attachment"]
    gh = FakeGitHub()
    conectar(gh)
    G.run(client=gh)
    assert gh.files.get(pequeno["path"]) == PNG and grande["path"] not in gh.files


def test_imagem_colada_no_obsidian_vira_anexo(banco):
    gh = FakeGitHub({"anexos/Print.png": PNG})
    conectar(gh)
    r = G.run(client=gh)
    assert r["stats"]["attachments_pulled"] == 1
    assert A.read(path="anexos/Print.png")["data"] == PNG
    assert G.run(client=gh)["stats"].get("idle")
