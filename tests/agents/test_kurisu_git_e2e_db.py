"""Spec 090 — espelho Obsidian de ponta a ponta: rotas do webapp → cliente HTTP real → repositório Git real (descartável).

``test_kurisu_git_sync.py`` cobre as regras com um repositório em memória; aqui o que se prova é o caminho inteiro, com
commits de verdade e um clone fazendo o papel do Obsidian. Nada sai da máquina e o vault é fictício.

Como rodar:
    export DATABASE_URL="postgresql://postgres:test@127.0.0.1:55432/postgres"
    pytest tests/agents/test_kurisu_git_e2e_db.py -v
"""

import base64
import os
import random
import shutil
from pathlib import Path

import pytest

from agents.kurisu.notes import git_sync as G, schema
from tests.agents.db_testing import banco_temporario
from tests.agents.github_local import git, github_local

pytestmark = [pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL não definida"),
              pytest.mark.skipif(not shutil.which("git"), reason="git não instalado")]

TOKEN = "token-ficticio"


def _comprimido() -> str:
    """Bloco ``compressed-json`` como o plugin grava: base64 em linhas de 256, separadas por linha em branco."""
    texto = base64.b64encode(random.Random(7).randbytes(1500)).decode()
    return "\n\n".join(texto[i:i + 256] for i in range(0, len(texto), 256))


DESENHO = ("---\n\nexcalidraw-plugin: parsed\ntags: [excalidraw]\ntipo: desenho\n\n---\n==⚠  Switch to EXCALIDRAW VIEW ⚠==\n\n\n"
           f"# Excalidraw Data\n\n## Text Elements\nOlá ^a1b2\n\n%%\n## Drawing\n```compressed-json\n{_comprimido()}\n```\n%%").encode()

# Arquivos com as esquisitices de um vault real: CRLF, BOM, sem quebra no fim, espaços sobrando, YAML fora de ordem.
VAULT = {
    "Ideia.md": b"# Ideia\n\num\n\ndois\n\ntr\xc3\xaas\n",
    "Faculdade/Limites.md": b"---\nz: 1\na:   [ x,y ]\n# comentario\n---\n\n#  Limites  \n\nver [[Ideia]] e ![[Faculdade/Resumo#Parte|r]]\n\n\n",
    "Faculdade/Resumo.md": b"# Resumo\r\n\r\nlinha do Windows  \r\n\t- item\r\n",
    "BOM.md": b"\xef\xbb\xbf# Com BOM\n\nsem quebra no fim",
    "Desenhos/Mapa.md": DESENHO,
    "Desenhos/Plugin.excalidraw.md": DESENHO.replace(b"tipo: desenho\n", b""),
    ".obsidian/app.json": b'{"x": 1}',
    "planilha.csv": b"a;b\r\n",
}


class Obsidian:
    """Um clone do repositório: editar, enviar e trazer, como faz o plugin *Obsidian Git*."""

    def __init__(self, pasta: Path, origem: Path) -> None:
        self.pasta = pasta
        git(origem.parent, "clone", "-q", str(origem), str(pasta))

    def commit(self, arquivos: dict[str, bytes | None], mensagem: str = "vault") -> None:
        """Gravar (ou apagar, com ``None``) os arquivos e enviar."""
        if git(self.pasta, "ls-remote", "origin", "main"):
            self.pull()
        for caminho, dados in arquivos.items():
            alvo = self.pasta / caminho
            if dados is None:
                alvo.unlink()
            else:
                alvo.parent.mkdir(parents=True, exist_ok=True)
                alvo.write_bytes(dados)
        git(self.pasta, "add", "-A")
        git(self.pasta, "commit", "-q", "-m", mensagem)
        git(self.pasta, "push", "-q", "origin", "HEAD:main")

    def pull(self) -> None:
        git(self.pasta, "pull", "-q", "--ff-only", "origin", "main")

    def ler(self, caminho: str) -> bytes:
        self.pull()
        return (self.pasta / caminho).read_bytes()


@pytest.fixture()
def mundo(tmp_path, monkeypatch):
    """``(api, github, obsidian)`` com o vault fictício já no repositório e o Caderno vazio."""
    from fastapi.testclient import TestClient
    from webapp.backend.deps import require_user
    from webapp.backend.main import app

    for nome in ("NOTES_GIT_ROOT", "NOTES_GIT_INCLUDE", "NOTES_GIT_READONLY", "NOTES_GIT_BRANCH"):
        monkeypatch.delenv(nome, raising=False)
    monkeypatch.setenv("NOTES_GIT_REPO", "dono/vault")
    monkeypatch.setenv("NOTES_GIT_TOKEN", TOKEN)
    monkeypatch.setenv("NOTES_AI_MERGE", "off")   # conflito vira cópia; nenhuma chamada de IA
    with banco_temporario("kurisu_git_e2e_pytest", ["agents/kurisu/notes/schema_pg.sql"]), \
            github_local(tmp_path / "vault.git", TOKEN) as gh:
        monkeypatch.setattr(G, "API", gh.url)
        schema.reset_for_tests()
        obsidian = Obsidian(tmp_path / "obsidian", gh.repo)
        obsidian.commit(VAULT)
        app.dependency_overrides[require_user] = lambda: {"email": "t@example.invalid"}
        yield TestClient(app), gh, obsidian
        app.dependency_overrides.pop(require_user, None)


def _pedir(api, metodo, rota, **kw):
    r = api.request(metodo, f"/api/kurisu{rota}", **kw)
    assert r.status_code < 300, r.text
    assert TOKEN not in r.text
    return r.json()


def _sincronizar(api):
    """"Sincronizar agora" (o ``TestClient`` espera o trabalho em segundo plano) e o estado que a tela mostra."""
    assert _pedir(api, "POST", "/sync/run") == {"status": "started"}
    return _pedir(api, "GET", "/sync")


def _ligar(api):
    r = _pedir(api, "POST", "/sync/connect", json={"enabled": True})
    estado = _sincronizar(api)
    assert estado["last_error"] is None
    return r, estado


def _nota(api, caminho):
    achada = [f for f in _pedir(api, "GET", "/tree?include_files=true")["files"] if f["path"] == caminho]
    assert achada, f"{caminho} não está no Caderno"
    return _pedir(api, "GET", f"/notes/{achada[0]['id']}")


def _editar(api, caminho, de, para):
    n = _nota(api, caminho)
    assert de in n["body_md"]
    r = _pedir(api, "PATCH", f"/notes/{n['id']}", json={"body_md": n["body_md"].replace(de, para), "base_hash": n["content_hash"]})
    assert r["status"] == "ok"
    return r["note"]


def test_conectar_previa_e_primeiro_ciclo(mundo):
    api, gh, _ = mundo
    inicio = gh.head()
    previa = _pedir(api, "GET", "/sync/preview")
    assert (previa["enabled"], previa["counts"]) == (False, {"import": 5})
    assert gh.writes == [] and _pedir(api, "GET", "/tree")["counts"]["all"] == 0      # prévia não grava em lado nenhum
    assert api.post("/api/kurisu/sync/run").status_code == 400                         # sem conectar, não roda
    r, estado = _ligar(api)
    assert (r["remote_notes"], r["local_notes"]) == (5, 0)
    assert estado["stats"]["imported"] == 5 and estado["pending"] == 0
    assert gh.head() == inicio and gh.writes == []                                     # importar não devolve nada ao vault


def test_abrir_as_notas_nao_gera_diff(mundo):
    api, gh, _ = mundo
    _ligar(api)
    inicio = gh.head()
    for f in _pedir(api, "GET", "/tree?include_files=true")["files"]:
        for rota in ("", "/backlinks", "/unlinked", "/entity", "/versions"):           # o que a tela pede ao abrir
            _pedir(api, "GET", f"/notes/{f['id']}{rota}")
    estado = _sincronizar(api)
    assert estado["pending"] == 0 and estado["stats"].get("idle") is True
    assert gh.head() == inicio and gh.writes == []
    assert {p: gh.read(p) for p in VAULT} == VAULT


def test_mudancas_dos_dois_lados_se_juntam(mundo):
    api, gh, obsidian = mundo
    _ligar(api)
    _editar(api, "Ideia.md", "um", "um (Caderno)")
    obsidian.commit({"Ideia.md": VAULT["Ideia.md"].replace(b"tr\xc3\xaas", b"tr\xc3\xaas (Obsidian)"), "Nova.md": b"# Nova\n", "BOM.md": None})
    _pedir(api, "POST", "/notes", json={"title": "Do Caderno", "folder": "Faculdade"})
    assert _pedir(api, "GET", "/sync/preview")["counts"] == {"both": 1, "new": 1, "import": 1, "deleted_remote": 1}
    _sincronizar(api)
    juntos = "# Ideia\n\num (Caderno)\n\ndois\n\ntrês (Obsidian)\n"
    assert _nota(api, "Ideia.md")["body_md"] == juntos
    assert obsidian.ler("Ideia.md").decode() == juntos
    assert _nota(api, "Nova.md")["body_md"] == "# Nova\n"
    assert "Faculdade/Do Caderno.md" in gh.files() and "BOM.md" not in gh.files()
    assert [n["title"] for n in _pedir(api, "GET", "/trash")["items"]] == ["Com BOM"]


def test_conflito_guarda_as_duas_versoes(mundo):
    api, gh, obsidian = mundo
    _ligar(api)
    _editar(api, "Ideia.md", "dois", "dois do Caderno")
    obsidian.commit({"Ideia.md": VAULT["Ideia.md"].replace(b"dois", b"dois do Obsidian")})
    estado = _sincronizar(api)
    assert estado["stats"]["conflicts"] == ["Ideia"]
    _sincronizar(api)                                                                  # a cópia sobe no ciclo seguinte
    copia = next(p for p in gh.files() if p.startswith("Ideia (conflito"))
    assert "dois do Caderno" in obsidian.ler("Ideia.md").decode()
    assert "dois do Obsidian" in obsidian.ler(copia).decode()


def test_vault_que_muda_no_meio_do_ciclo_nao_e_atropelado(mundo):
    api, gh, obsidian = mundo
    _ligar(api)
    _editar(api, "Ideia.md", "um", "um (Caderno)")
    gh.before_push = lambda: obsidian.commit({"Rapida.md": b"# R\xc3\xa1pida\n"})
    assert "mudou durante a sincronização" in _sincronizar(api)["last_error"]
    assert "Rapida.md" in gh.files() and gh.read("Ideia.md") == VAULT["Ideia.md"]
    estado = _sincronizar(api)                                                         # o ciclo seguinte resolve sozinho
    assert estado["last_error"] is None and estado["pending"] == 0
    assert b"um (Caderno)" in gh.read("Ideia.md") and _nota(api, "Rapida.md")


def test_desenho_comprimido_sobrevive_byte_a_byte(mundo):
    api, gh, obsidian = mundo
    _ligar(api)
    desenho = _nota(api, "Desenhos/Mapa.md")
    assert desenho["body_md"].encode() == DESENHO
    _editar(api, "Ideia.md", "um", "um (Caderno)")
    _sincronizar(api)
    assert obsidian.ler("Desenhos/Mapa.md") == DESENHO
    # Trocar de lugar pelo Caderno e depois voltar: só o caminho muda.
    _pedir(api, "PATCH", "/folders", json={"path": "Desenhos", "new_path": "Mapas/Antigos"})
    _sincronizar(api)
    assert obsidian.ler("Mapas/Antigos/Mapa.md") == DESENHO and "Desenhos/Mapa.md" not in gh.files()
    # O arquivo com o nome padrão do plugin nunca é tocado, nem quando a pasta dele muda no Caderno.
    assert gh.read("Desenhos/Plugin.excalidraw.md") == VAULT["Desenhos/Plugin.excalidraw.md"]
    # O plugin regrava o desenho: a versão nova chega inteira.
    novo = DESENHO.replace(b"Ol\xc3\xa1 ^a1b2", b"Oi ^a1b2")
    obsidian.commit({"Mapas/Antigos/Mapa.md": novo})
    _sincronizar(api)
    assert _nota(api, "Mapas/Antigos/Mapa.md")["body_md"].encode() == novo


def test_desligar_para_tudo_e_religar_continua(mundo):
    api, gh, obsidian = mundo
    _ligar(api)
    assert _pedir(api, "POST", "/sync/connect", json={"enabled": False})["enabled"] is False
    _editar(api, "Ideia.md", "um", "um (Caderno)")
    obsidian.commit({"Nova.md": b"# Nova\n"})
    inicio = gh.head()
    assert api.post("/api/kurisu/sync/run").status_code == 400
    assert G.run()["status"] == "disabled"                                             # o job agendado também para
    assert gh.head() == inicio and _pedir(api, "GET", "/tree")["counts"]["all"] == 5
    assert _pedir(api, "GET", "/sync")["enabled"] is False
    _ligar(api)
    assert b"um (Caderno)" in gh.read("Ideia.md") and _nota(api, "Nova.md")


def test_token_recusado_explica_sem_vazar(mundo):
    api, gh, _ = mundo
    gh.token = "outro"
    r = api.post("/api/kurisu/sync/connect", json={"enabled": True})
    assert r.status_code == 400 and "recusou o token" in r.text and TOKEN not in r.text


@pytest.mark.parametrize("entrou", [True, False])
def test_envio_sem_resposta_e_nota_restaurada(mundo, entrou):
    """O próximo ciclo pergunta ao repositório se o commit entrou, em vez de adivinhar pelo conteúdo."""
    api, gh, obsidian = mundo
    _ligar(api)
    ideia, bom = _nota(api, "Ideia.md"), _nota(api, "BOM.md")
    _pedir(api, "DELETE", f"/notes/{bom['id']}")
    _pedir(api, "PATCH", f"/notes/{ideia['id']}", json={"title": "BOM"})
    if entrou:
        gh.drop_push_answer = True
    else:
        gh.before_push = lambda: obsidian.commit({"Rapida.md": b"# R\n"})
    assert _sincronizar(api)["last_error"]
    _pedir(api, "POST", f"/notes/{bom['id']}/restore")
    obsidian.commit({"Depois.md": b"# Depois\n"})                                        # o commit já não é o último
    for _ in range(2):
        assert _sincronizar(api)["last_error"] is None
    assert _pedir(api, "GET", f"/notes/{bom['id']}")["body_md"] == bom["body_md"]
    assert _pedir(api, "GET", f"/notes/{ideia['id']}")["body_md"] == ideia["body_md"]
    assert gh.read("BOM.md") == VAULT["Ideia.md"] and "Ideia.md" not in gh.files()
    assert b"sem quebra no fim" in gh.read("BOM (2).md")
