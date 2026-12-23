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
        self.landed: set[str] = set()    # commits que entraram na branch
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

    def contains(self, commit): return commit in self.landed

    def commit(self, parent, base_tree, entries, message, before):
        pronto = f"commit-{len(self.landed)}-{message}"
        before(pronto)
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
        self.landed.add(pronto)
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
    monkeypatch.delenv("NOTES_GIT_INCLUDE", raising=False)
    monkeypatch.delenv("NOTES_GIT_READONLY", raising=False)
    monkeypatch.setenv("NOTES_AI_MERGE", "off")        # os testes de conflito esperam a cópia; a IA tem testes próprios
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


# ── escopo por pasta (migração aos poucos) ───────────────────────────────────────────────────────────────────────

def test_escopo_so_importa_e_so_envia_as_pastas_incluidas(banco, monkeypatch):
    monkeypatch.setenv("NOTES_GIT_INCLUDE", "dev,.")
    gh = FakeGitHub({"dev/a.md": "# A\n", "wiki/b.md": "# B\n", "raiz.md": "# Raiz\n", "raw/c.md": "# C\n"})
    nota("Dentro", folder="dev")
    nota("Fora", folder="Livros")
    conectar(gh)
    r = G.run(client=gh)
    assert {n["path"] for n in T.list_notes()["items"]} == {"dev/a.md", "raiz.md", "dev/Dentro.md", "Livros/Fora.md"}
    assert r["stats"]["imported"] == 2 and gh.text("dev/Dentro.md") is not None
    assert gh.text("Livros/Fora.md") is None            # nota nova fora do escopo não sobe
    assert "wiki/b.md" in gh.files and "raw/c.md" in gh.files   # e o que está fora do escopo no repositório não é tocado


def test_tirar_uma_pasta_do_escopo_nao_manda_as_notas_para_a_lixeira(banco, monkeypatch):
    gh = FakeGitHub({"dev/a.md": "# A\n", "wiki/b.md": "# B\n"})
    conectar(gh)
    G.run(client=gh)
    monkeypatch.setenv("NOTES_GIT_INCLUDE", "dev")
    gh.remove("wiki/b.md")
    r = G.run(client=gh)
    assert r["stats"]["deleted_local"] == 0 and len(T.list_notes()["items"]) == 2
    assert G.status()["pending"] == 0


def test_anexos_so_entram_se_anexos_estiver_no_escopo(banco, monkeypatch):
    monkeypatch.setenv("NOTES_GIT_INCLUDE", "dev")
    pequeno = A.store(PNG, "foto.png")["attachment"]
    outro = PNG + b"\x02"            # conteúdo diferente: o Caderno não guarda dois anexos idênticos
    gh = FakeGitHub({"anexos/Print.png": outro})
    conectar(gh)
    G.run(client=gh)
    assert pequeno["path"] not in gh.files and A.read(path="anexos/Print.png")["status"] != "ok"
    monkeypatch.setenv("NOTES_GIT_INCLUDE", "dev,anexos")
    r = G.run(client=gh)
    assert r["status"] == "ok" and r["stats"]["attachments_pulled"] == 1, r
    assert gh.files.get(pequeno["path"]) == PNG and A.read(path="anexos/Print.png")["data"] == outro


def test_somente_leitura_desce_mas_nunca_sobe(banco, monkeypatch):
    monkeypatch.setenv("NOTES_GIT_READONLY", "raw")
    gh = FakeGitHub({"raw/fonte.md": "# Fonte\n\nv1\n"})
    conectar(gh)
    G.run(client=gh)
    fonte = next(n for n in T.list_notes()["items"] if n["path"] == "raw/fonte.md")
    edit(fonte["id"], "# Fonte\n\neditada no Caderno\n")
    assert G.status()["pending"] == 0                              # edição em pasta somente leitura não conta como pendente
    G.run(client=gh)
    assert gh.text("raw/fonte.md") == "# Fonte\n\nv1\n"             # nunca sobe
    gh.put("raw/fonte.md", "# Fonte\n\nv2 do repositório\n")
    r = G.run(client=gh)
    assert body(fonte["id"]) == "# Fonte\n\neditada no Caderno\n"   # com edição local, o repositório não sobrescreve
    assert any("somente leitura" in x for x in r["stats"]["skipped"])
    nova = nota("Fonte nova", folder="raw")
    G.run(client=gh)
    assert gh.text("raw/Fonte nova.md") is None and nova                 # nota nova em pasta somente leitura também não sobe


def test_somente_leitura_sem_edicao_local_acompanha_o_repositorio(banco, monkeypatch):
    monkeypatch.setenv("NOTES_GIT_READONLY", "raw")
    gh = FakeGitHub({"raw/fonte.md": "# Fonte\n\nv1\n"})
    conectar(gh)
    G.run(client=gh)
    gh.put("raw/fonte.md", "# Fonte\n\nv2\n")
    G.run(client=gh)
    fonte = next(n for n in T.list_notes()["items"] if n["path"] == "raw/fonte.md")
    assert body(fonte["id"]) == "# Fonte\n\nv2\n"


def test_desenho_do_excalidraw_nao_vira_nota(banco):
    gh = FakeGitHub({"Excalidraw/Drawing 2026.excalidraw.md": "---\nexcalidraw-plugin: parsed\n---\n", "Ideia.md": "# Ideia\n"})
    conectar(gh)
    r = G.run(client=gh)
    assert r["stats"]["imported"] == 1 and {n["path"] for n in T.list_notes()["items"]} == {"Ideia.md"}


# ── pendentes, prévia e atividade (a tela de sincronização) ──────────────────────────────────────────────────────

def test_status_lista_o_que_esta_pendente(banco):
    velha = nota("Velha", body="# Velha\n")
    mexida = nota("Mexida", body="# Mexida\n\nv1\n")
    morta = nota("Morta")
    gh = FakeGitHub()
    conectar(gh)
    G.run(client=gh)
    assert G.status()["pending"] == 0 and G.status()["pending_items"] == []
    edit(mexida["id"], "# Mexida\n\nv2\n")
    T.delete_note(morta["id"])
    nova = nota("Nova")
    estados = {i["note_id"]: i["state"] for i in G.status()["pending_items"]}
    assert estados == {mexida["id"]: "changed", morta["id"]: "trashed", nova["id"]: "new"} and velha
    assert G.status()["pending"] == 3
    assert {i["title"] for i in G.status()["pending_items"]} == {"Mexida", "Morta", "Nova"}


def test_previa_nao_escreve_nada_e_bate_com_o_ciclo(banco):
    gh = FakeGitHub({"Livros/Dune.md": "# Dune\n", "Ideia.md": "# Ideia\n", "inválido:x.md": "# x\n"})
    nota("Minha", body="# Minha\n")
    conectar(gh)
    antes = {n["path"] for n in T.list_notes()["items"]}
    prev = G.preview(client=gh)
    assert prev["status"] == "ok" and prev["first_sync"] is True and prev["behind"] is True
    assert prev["counts"] == {"import": 2, "new": 1, "skipped": 1}
    assert gh.commits == 0 and {n["path"] for n in T.list_notes()["items"]} == antes   # nada foi escrito
    assert G.status()["synced_at"] is None
    r = G.run(client=gh)
    assert r["stats"]["imported"] == prev["counts"]["import"] and r["stats"]["pushed"] == prev["counts"]["new"]
    again = G.preview(client=gh)
    assert again["counts"] == {"skipped": 1} and again["behind"] is False   # o arquivo recusado continua listado


def test_previa_mostra_o_que_desce_o_que_sobe_e_o_que_se_mescla(banco):
    pull = nota("Pull", body="# Pull\n\nv1\n")
    ambos = nota("Ambos", body="# Ambos\n\nv1\n")
    sobe = nota("Sobe", body="# Sobe\n\nv1\n")
    apagada = nota("Apagada", body="# Apagada\n")
    gh = FakeGitHub()
    conectar(gh)
    G.run(client=gh)
    gh.put("Pull.md", "# Pull\n\nv2\n")
    gh.put("Ambos.md", "# Ambos\n\nv2 repo\n")
    edit(ambos["id"], "# Ambos\n\nv2 nota\n")
    edit(sobe["id"], "# Sobe\n\nv2\n")
    gh.remove("Apagada.md")
    prev = G.preview(client=gh)
    estados = {i["note_id"]: i["state"] for i in prev["items"]}
    assert estados == {pull["id"]: "pull", ambos["id"]: "both", sobe["id"]: "changed", apagada["id"]: "deleted_remote"}
    assert [i["state"] for i in prev["items"]][0] == "both"        # o que pode dar conflito vem primeiro


def test_previa_reconhece_renomear_no_repositorio_e_nota_com_arquivo_de_mesmo_nome(banco):
    n = nota("Velho", body="# Velho\n\nx\n")
    nota("Ideia", body="# Ideia\n\nigual\n")
    gh = FakeGitHub()
    conectar(gh)
    G.run(client=gh)
    conteudo = gh.files["Velho.md"]
    gh.remove("Velho.md")
    gh.put("Pasta/Novo.md", conteudo)
    prev = G.preview(client=gh)
    assert prev["counts"] == {"moved_remote": 1} and prev["items"][0]["note_id"] == n["id"]
    nota("Mesma", body="# Mesma\n\nminha\n")
    gh.put("Mesma.md", "# Mesma\n\ndo vault\n")
    assert G.preview(client=gh)["counts"] == {"moved_remote": 1, "link": 1}


def test_previa_sem_configuracao_do_servidor_explica(banco, monkeypatch):
    monkeypatch.delenv("NOTES_GIT_TOKEN")
    r = G.preview()
    assert r["status"] == "error" and "NOTES_GIT_TOKEN" in r["message"]


def test_historico_guarda_ciclos_com_trabalho_e_erros_sem_repetir(banco):
    nota("Ideia")
    gh = FakeGitHub()
    conectar(gh)
    G.run(client=gh)
    G.run(client=gh)                                              # ocioso: não entra no histórico
    h = G.status()["history"]
    assert len(h) == 1 and h[0]["status"] == "ok" and h[0]["summary"]["pushed"] == 1
    for _ in range(2):
        gh.fail_next_commit = GitError("O repositório mudou durante a sincronização", 422)
        nota(f"Mais {_}")
        G.run(client=gh)
    h = G.status()["history"]
    assert [x["status"] for x in h] == ["error", "ok"]            # o erro repetido ocupa uma linha só


def test_conflito_traz_o_id_da_copia(banco):
    n = nota("Ideia", body=BASE)
    gh = FakeGitHub()
    conectar(gh)
    G.run(client=gh)
    edit(n["id"], BASE.replace("linha 2", "versão da nota"))
    gh.put("Ideia.md", BASE.replace("linha 2", "versão do Obsidian"))
    r = G.run(client=gh)
    copia = r["stats"]["conflict_notes"][0]
    assert "conflito" in copia["title"] and "versão do Obsidian" in body(copia["id"])


# ── mescla por IA (fatia 5c) ─────────────────────────────────────────────────────────────────────────────────────

from agents.kurisu.notes import ai_merge  # noqa: E402

JUNTA = BASE.replace("linha 2", "linha 2 (nota e Obsidian)")


def _conflito(gh):
    """Prepara o conflito do mesmo trecho (com a IA ligada pelo teste) e devolve ``(nota, resultado do ciclo)``."""
    n = nota("Ideia", body=BASE)
    conectar(gh)
    G.run(client=gh)
    edit(n["id"], BASE.replace("linha 2", "versão da nota"))
    gh.put("Ideia.md", BASE.replace("linha 2", "versão do Obsidian"))
    return n, G.run(client=gh)


def test_conflito_com_ia_junta_os_dois_sem_criar_copia(banco, monkeypatch):
    monkeypatch.setenv("NOTES_AI_MERGE", "on")
    chamadas = []
    monkeypatch.setattr(ai_merge, "resolve", lambda path, base, ours, theirs: chamadas.append((path, base, ours, theirs)) or JUNTA)
    gh = FakeGitHub()
    n, r = _conflito(gh)
    assert r["stats"]["conflicts"] == [] and len(T.list_notes()["items"]) == 1          # nenhuma cópia de conflito
    assert body(n["id"]) == JUNTA and gh.text("Ideia.md") == JUNTA                      # nota e repositório ficam iguais
    assert chamadas[0][1] == BASE and "versão da nota" in chamadas[0][2] and "versão do Obsidian" in chamadas[0][3]
    assert [m["title"] for m in r["stats"]["ai_merged"]] == ["Ideia"]


def test_mescla_por_ia_guarda_as_duas_versoes_e_aparece_no_estado(banco, monkeypatch):
    monkeypatch.setenv("NOTES_AI_MERGE", "on")
    monkeypatch.setattr(ai_merge, "resolve", lambda *a: JUNTA)
    gh = FakeGitHub()
    n, _ = _conflito(gh)
    st = G.status()
    assert st["ai_merge"] is True and len(st["merges"]) == 1
    assert st["merges"][0]["note_id"] == n["id"] and st["merges"][0]["title"] == "Ideia" and st["merges"][0]["restored"] is None
    assert st["history"][0]["summary"]["ai_merged"] == 1


def test_voltar_a_versao_do_caderno_ou_do_obsidian_e_envia_ao_repositorio(banco, monkeypatch):
    monkeypatch.setenv("NOTES_AI_MERGE", "on")
    monkeypatch.setattr(ai_merge, "resolve", lambda *a: JUNTA)
    gh = FakeGitHub()
    n, _ = _conflito(gh)
    mid = G.status()["merges"][0]["id"]
    assert G.restore_merge(mid, "theirs")["status"] == "ok"
    assert body(n["id"]) == BASE.replace("linha 2", "versão do Obsidian")
    G.run(client=gh)                                                                   # o próximo ciclo leva ao repositório
    assert gh.text("Ideia.md") == body(n["id"])
    assert G.status()["merges"][0]["restored"] == "theirs"
    assert G.restore_merge(mid, "ours")["status"] == "ok" and body(n["id"]) == BASE.replace("linha 2", "versão da nota")
    assert G.restore_merge(mid, "outra")["status"] == "error" and G.restore_merge(999999, "ours")["status"] == "error"


def test_ia_indisponivel_cai_na_copia_de_conflito(banco, monkeypatch):
    monkeypatch.setenv("NOTES_AI_MERGE", "on")

    def fora(*a):
        raise ai_merge.MergeUnavailable("sem chave")
    monkeypatch.setattr(ai_merge, "resolve", fora)
    gh = FakeGitHub()
    n, r = _conflito(gh)
    assert r["stats"]["conflicts"] == ["Ideia"] and r["stats"]["ai_merged"] == []
    assert body(n["id"]) == BASE.replace("linha 2", "versão da nota") and len(T.list_notes()["items"]) == 2


def test_limite_de_mesclas_por_ciclo_o_resto_vira_copia(banco, monkeypatch):
    monkeypatch.setenv("NOTES_AI_MERGE", "on")
    monkeypatch.setattr(ai_merge, "MAX_PER_CYCLE", 1)
    monkeypatch.setattr(ai_merge, "resolve", lambda *a: JUNTA)
    gh = FakeGitHub()
    a, b = nota("Um", body=BASE), nota("Dois", body=BASE)
    conectar(gh)
    G.run(client=gh)
    for n, nome in ((a, "Um"), (b, "Dois")):
        edit(n["id"], BASE.replace("linha 2", "da nota"))
        gh.put(f"{nome}.md", BASE.replace("linha 2", "do Obsidian"))
    r = G.run(client=gh)
    assert len(r["stats"]["ai_merged"]) == 1 and len(r["stats"]["conflicts"]) == 1


def test_mescla_de_nota_na_lixeira_nao_aparece_nem_restaura(banco, monkeypatch):
    monkeypatch.setenv("NOTES_AI_MERGE", "on")
    monkeypatch.setattr(ai_merge, "resolve", lambda *a: JUNTA)
    gh = FakeGitHub()
    n, r = _conflito(gh)
    mid = r["stats"]["ai_merged"][0]["merge_id"]
    T.delete_note(n["id"])
    assert G.status()["merges"] == []
    assert G.restore_merge(mid, "ours")["status"] == "error"
