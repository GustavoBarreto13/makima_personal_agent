"""Spec 090 — quebras de linha do Windows (CRLF) no espelho Git: só a linha editada muda no repositório.

O Caderno guarda as notas importadas com ``\\n``; o arquivo do vault pode ter ``\\r\\n``, as duas quebras misturadas ou BOM (a
marca invisível que alguns programas do Windows põem no começo). O que se mede aqui é o ``git diff`` de verdade, num
repositório descartável com vault fictício.

Como rodar:
    export DATABASE_URL="postgresql://postgres:test@127.0.0.1:55432/postgres"
    pytest tests/agents/test_kurisu_git_crlf_db.py -v
"""

import os
import shutil

import pytest

from agents.kurisu.notes import git_sync as G, tools as T
from tests.agents.github_local import git
from tests.agents.test_kurisu_git_e2e_db import _editar, _ligar, _nota, _pedir, _sincronizar, mundo  # noqa: F401 — `mundo` é fixture

pytestmark = [pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL não definida"),
              pytest.mark.skipif(not shutil.which("git"), reason="git não instalado")]

BOM = b"\xef\xbb\xbf"
WIN = b"---\r\ntags: [a]\r\n---\r\n# Win\r\n\r\num\r\n\r\ndois\r\n\r\ntres\r\n"
MISTA = b"# Mista\r\n\r\num\n\ndois\r\ntres\n\nquatro\r\n"
ARQUIVOS = {"Win/Nota.md": WIN, "Win/Bom.md": BOM + b"# Bom\r\n\r\num\r\nfim sem quebra", "Win/Mista.md": MISTA}


@pytest.fixture()
def win(mundo):  # noqa: F811
    """O vault do teste de ponta a ponta mais três notas do Windows, já sincronizadas."""
    api, gh, obsidian = mundo
    obsidian.commit(ARQUIVOS)
    _ligar(api)
    return api, gh, obsidian


def _diff(gh, antes: str) -> list[str]:
    """Linhas que saíram (``-``) e entraram (``+``) no repositório desde ``antes``, com o CR à mostra."""
    saida = git(gh.repo, "diff", "--no-renames", "-U0", antes, "main").decode()
    return [ln for ln in saida.split("\n") if ln[:1] in "+-" and ln[:3] not in ("+++", "---") and ln]


def _commits(gh) -> int:
    return int(git(gh.repo, "rev-list", "--count", "main"))


def _corpo(api, caminho: str, texto: str) -> dict:
    """Trocar o texto inteiro da nota, como a tela faz ao salvar."""
    n = _nota(api, caminho)
    r = _pedir(api, "PATCH", f"/notes/{n['id']}", json={"body_md": texto, "base_hash": n["content_hash"]})
    assert r["status"] == "ok"
    return r["note"]


def _em_dia(api, gh) -> None:
    """O ciclo seguinte não tem nada a fazer: nenhum commit e nenhuma pendência."""
    antes, notas = gh.head(), _pedir(api, "GET", "/tree")["counts"]["all"]
    estado = _sincronizar(api)
    assert (estado["last_error"], estado["pending"], gh.head()) == (None, 0, antes)
    assert _pedir(api, "GET", "/tree")["counts"]["all"] == notas


def test_abrir_e_sincronizar_sem_editar_nao_muda_nada(win):
    api, gh, _ = win
    antes = gh.head()
    for caminho in ARQUIVOS:
        _nota(api, caminho)
    _em_dia(api, gh)
    assert gh.head() == antes and {p: gh.read(p) for p in ARQUIVOS} == ARQUIVOS


@pytest.mark.parametrize("caminho,de,para,diff", [
    ("Win/Nota.md", "dois", "DOIS", ["-dois\r", "+DOIS\r"]),
    ("Win/Nota.md", "dois\n", "dois\nnova\n", ["+nova\r"]),
    ("Win/Nota.md", "dois\n\n", "", ["-dois\r", "-\r"]),
    ("Win/Nota.md", "tags: [a]", "tags: [b]", ["-tags: [a]\r", "+tags: [b]\r"]),
    ("Win/Bom.md", "um", "UM", ["-um\r", "+UM\r"]),
    ("Win/Mista.md", "um", "UM", ["-um", "+UM"]),
    ("Win/Mista.md", "dois", "DOIS", ["-dois\r", "+DOIS\r"]),
])
def test_editar_uma_linha_muda_so_ela(win, caminho, de, para, diff):
    api, gh, _ = win
    antes = gh.head()
    _editar(api, caminho, de, para)
    _sincronizar(api)
    assert _diff(gh, antes) == diff
    _em_dia(api, gh)
    # Desfazer a edição devolve o arquivo original, byte a byte (na nota mista, também).
    _editar(api, caminho, para or "tres", de if para else "dois\n\ntres")
    _sincronizar(api)
    assert gh.read(caminho) == ARQUIVOS[caminho]
    _em_dia(api, gh)


def test_crescer_a_partir_da_ultima_linha_sem_quebra(win):
    api, gh, _ = win
    antes = gh.head()
    _corpo(api, "Win/Bom.md", "# Bom\n\num\nfim sem quebra\nmais uma\n")
    _sincronizar(api)
    assert gh.read("Win/Bom.md") == BOM + b"# Bom\r\n\r\num\r\nfim sem quebra\r\nmais uma\r\n"
    assert [ln for ln in _diff(gh, antes) if "um\r" in ln] == []


def test_mudar_so_a_quebra_no_caderno_nao_gera_commit(win):
    api, gh, _ = win
    commits = _commits(gh)
    _corpo(api, "Win/Nota.md", WIN.decode())                       # a nota inteira passa a CRLF, como num colar do Windows
    _corpo(api, "Ideia.md", _nota(api, "Ideia.md")["body_md"].replace("\n", "\r\n"))
    assert _sincronizar(api)["stats"]["pushed"] == 0
    assert _commits(gh) == commits
    _em_dia(api, gh)


def test_mudar_so_a_quebra_no_vault_nao_mexe_na_nota(win):
    api, gh, obsidian = win
    nota = _nota(api, "Win/Nota.md")
    obsidian.commit({"Win/Nota.md": WIN.replace(b"\r\n", b"\n")})
    assert _sincronizar(api)["stats"]["updated"] == 0
    depois = _nota(api, "Win/Nota.md")
    assert (depois["body_md"], depois["updated_at"]) == (nota["body_md"], nota["updated_at"])
    _em_dia(api, gh)
    _editar(api, "Win/Nota.md", "dois", "DOIS")                    # daqui em diante vale a quebra nova do arquivo
    _sincronizar(api)
    assert b"\r" not in gh.read("Win/Nota.md")


def test_mover_a_pasta_leva_os_mesmos_bytes(win):
    api, gh, _ = win
    _pedir(api, "PATCH", "/folders", json={"path": "Win", "new_path": "Mudou/Win"})
    leituras = len(gh.writes)
    _sincronizar(api)
    assert {p: gh.read(f"Mudou/{p}") for p in ARQUIVOS} == ARQUIVOS and not gh.files() & set(ARQUIVOS)
    assert "POST blobs" not in gh.writes[leituras:]                 # o conteúdo já está lá: só o caminho muda
    _em_dia(api, gh)


def test_mover_e_editar_no_mesmo_ciclo(win):
    api, gh, _ = win
    _editar(api, "Win/Nota.md", "dois", "DOIS")
    _pedir(api, "PATCH", "/folders", json={"path": "Win", "new_path": "Outra"})
    _sincronizar(api)
    assert gh.read("Outra/Nota.md") == WIN.replace(b"dois", b"DOIS")
    _em_dia(api, gh)


def test_mover_no_vault_continua_reconhecido(win):
    api, gh, obsidian = win
    nota = _nota(api, "Win/Nota.md")
    obsidian.commit({"Win/Nota.md": None, "Arquivo/Nota.md": WIN})
    assert _sincronizar(api)["stats"]["moved"] == 1
    assert _nota(api, "Arquivo/Nota.md")["id"] == nota["id"]
    _em_dia(api, gh)


def test_mover_no_caderno_enquanto_o_vault_troca_so_a_quebra(win):
    """Os dois lados têm o mesmo texto, em lugares diferentes: o arquivo precisa chegar ao lugar novo e a nota fica."""
    api, gh, obsidian = win
    _pedir(api, "PATCH", "/folders", json={"path": "Win", "new_path": "Outra"})
    novo = WIN.replace(b"\r\n", b"\n")
    obsidian.commit({"Win/Nota.md": novo})
    _sincronizar(api)
    assert gh.read("Outra/Nota.md") == novo and "Win/Nota.md" not in gh.files()
    _em_dia(api, gh)
    assert _nota(api, "Outra/Nota.md")


@pytest.mark.parametrize("nota_crlf", [False, True])
def test_mudancas_dos_dois_lados_se_juntam_sem_conflito(win, nota_crlf):
    api, gh, obsidian = win
    if nota_crlf:
        _corpo(api, "Win/Nota.md", WIN.decode())
    _editar(api, "Win/Nota.md", "um", "um (Caderno)")
    obsidian.commit({"Win/Nota.md": WIN.replace(b"tres", b"tres (Obsidian)")})
    antes = gh.head()
    assert _sincronizar(api)["stats"]["conflicts"] == []
    assert _diff(gh, antes) == ["-um\r", "+um (Caderno)\r"]
    juntos = WIN.decode().replace("um\r", "um (Caderno)\r").replace("tres", "tres (Obsidian)")
    assert _nota(api, "Win/Nota.md")["body_md"] == (juntos if nota_crlf else juntos.replace("\r\n", "\n"))
    _em_dia(api, gh)


def test_conflito_de_verdade_mostra_so_o_trecho_disputado(win):
    api, gh, obsidian = win
    _editar(api, "Win/Nota.md", "dois", "dois do Caderno")
    obsidian.commit({"Win/Nota.md": WIN.replace(b"dois", b"dois do Obsidian")})
    antes = gh.head()
    assert _sincronizar(api)["stats"]["conflicts"] == ["Nota"]
    assert _diff(gh, antes) == ["-dois do Obsidian\r", "+dois do Caderno\r"]
    _sincronizar(api)                                              # a cópia sobe no ciclo seguinte
    copia = next(p for p in gh.files() if "conflito" in p)
    assert "dois do Obsidian" in gh.read(copia).decode()
    _em_dia(api, gh)


def test_editar_no_vault_uma_nota_que_esta_em_crlf_no_caderno(win):
    api, gh, obsidian = win
    _corpo(api, "Win/Nota.md", WIN.decode())
    _sincronizar(api)
    obsidian.commit({"Win/Nota.md": WIN.replace(b"dois", b"DOIS")})
    _sincronizar(api)
    assert _nota(api, "Win/Nota.md")["body_md"] == WIN.decode().replace("dois", "DOIS")
    _em_dia(api, gh)


def test_arquivo_apagado_e_nota_editada_volta_com_a_quebra_de_antes(win):
    api, gh, obsidian = win
    _editar(api, "Win/Nota.md", "dois", "DOIS")
    obsidian.commit({"Win/Nota.md": None})
    _sincronizar(api)
    assert gh.read("Win/Nota.md") == WIN.replace(b"dois", b"DOIS")
    _em_dia(api, gh)


def test_nota_do_agente_reescrita_no_servidor(win):
    """``sections.py`` monta o texto com ``\\n``; no arquivo, só a seção trocada muda."""
    from agents.kurisu.notes import sections
    api, gh, obsidian = win
    livro = b"# Livro\r\n\r\n## Resenha\r\n\r\nvelha\r\n\r\n## Outra\r\n\r\nfica\r\n"
    obsidian.commit({"Win/Livro.md": livro})
    _sincronizar(api)
    antes = gh.head()
    _corpo(api, "Win/Livro.md", sections.replace_section(_nota(api, "Win/Livro.md")["body_md"], "resenha", "nova"))
    _sincronizar(api)
    assert _diff(gh, antes) == ["-velha\r", "+nova\r"]


def test_muitas_notas_editadas_vao_em_mais_de_um_ciclo(win, monkeypatch):
    """Cada nota editada pede a leitura do arquivo atual; o limite por ciclo adia o resto, sem perder nada."""
    api, gh, _ = win
    monkeypatch.setattr(G, "MAX_READS_PER_CYCLE", 2)
    for caminho in ARQUIVOS:
        _editar(api, caminho, "um", "UM")
    assert _sincronizar(api)["pending"] == 1
    assert _sincronizar(api)["pending"] == 0
    assert {p: gh.read(p) for p in ARQUIVOS} == {p: d.replace(b"um", b"UM") for p, d in ARQUIVOS.items()}
    _em_dia(api, gh)


def test_repositorio_que_mudou_no_meio_repete_sem_estragar_a_quebra(win):
    api, gh, obsidian = win
    _editar(api, "Win/Nota.md", "um", "UM")
    gh.before_push = lambda: obsidian.commit({"Win/Nota.md": WIN.replace(b"tres", b"TRES")})
    assert "mudou durante a sincronização" in _sincronizar(api)["last_error"]
    _sincronizar(api)
    assert gh.read("Win/Nota.md") == WIN.replace(b"um", b"UM").replace(b"tres", b"TRES")
    _em_dia(api, gh)


def test_nota_nova_sobe_como_foi_escrita(win):
    api, gh, _ = win
    T.create_note(title="Colada", folder="", body="# Colada\r\n\r\num\r\n")
    _sincronizar(api)
    assert gh.read("Colada.md") == b"# Colada\r\n\r\num\r\n"
    _em_dia(api, gh)
