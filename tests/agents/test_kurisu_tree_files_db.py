"""Spec 090 · fase 1 — índice completo de arquivos na árvore (``get_tree(include_files=True)``).

O explorador do Caderno mostra TODOS os arquivos, então a lista não pode ter teto nem trazer o texto das notas.

Como rodar:
    export DATABASE_URL="postgresql://postgres:test@127.0.0.1:55432/postgres"
    pytest tests/agents/test_kurisu_tree_files_db.py -v
"""

import json
import os
from contextlib import contextmanager

import pytest

from agents.kurisu.notes import schema, tools as T
from tests.agents.db_testing import banco_temporario

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL não definida")

# Texto que nunca pode aparecer na resposta da árvore (prova de que nenhum corpo vazou).
SEGREDO = "corpo-que-nao-pode-vazar"


@pytest.fixture()
def banco():
    with banco_temporario("kurisu_tree_files_pytest", ["agents/kurisu/notes/schema_pg.sql"]):
        schema.reset_for_tests()
        yield


def _semear(total):
    """Inserir ``total`` notas direto no banco (10.000 ``create_note`` levariam minutos), espalhadas em pastas."""
    with T._cursor() as cur:
        cur.execute(
            """INSERT INTO kurisu_notes (id, path, folder, title, title_norm, body_md, preview, content_hash)
               SELECT 'n' || i, f || CASE WHEN f = '' THEN '' ELSE '/' END || 'Nota ' || i || '.md', f,
                      'Nota ' || i, 'nota ' || i, %s, %s, 'h'
                 FROM (SELECT i, CASE i %% 4 WHEN 0 THEN '' WHEN 1 THEN 'A' WHEN 2 THEN 'A/B' ELSE 'Trabalho' END AS f
                         FROM generate_series(1, %s) i) s""", (SEGREDO, SEGREDO, total))


def _nota(titulo, pasta=""):
    r = T.create_note(titulo, pasta)
    assert r["status"] == "ok", r
    return r["note"]


@pytest.mark.parametrize("total", [0, 1, 501, 2500, 10000])
def test_devolve_todos_os_arquivos_sem_teto_e_sem_corpo(banco, total):
    _semear(total)
    arv = T.get_tree(include_files=True)
    ids = [f["id"] for f in arv["files"]]
    assert len(ids) == arv["counts"]["all"] == total
    assert set(ids) == {f"n{i}" for i in range(1, total + 1)}
    assert SEGREDO not in json.dumps(arv)


def test_arquivo_traz_so_os_metadados_do_explorador(banco):
    n = _nota("Limites", "Faculdade/Cálculo")
    T.update_note(n["id"], pinned=True)
    assert T.get_tree(include_files=True)["files"] == [
        {"id": n["id"], "folder": "Faculdade/Cálculo", "path": "Faculdade/Cálculo/Limites.md", "title": "Limites", "pinned": True, "kind": "text"}]


# Cada linha: texto da nota → editor que o frontend abre (``isDrawingNote``, depois ``frontmatter.tipo``).
@pytest.mark.parametrize("corpo, tipo", [
    ("", "text"),
    ("# Só texto\n\ntipo: desenho\n", "text"),
    ("---\ntipo: desenho\n---\n# D\n", "drawing"),
    ("--- \r\ntipo:desenho  \r\n---\r\n", "drawing"),
    ("---\nexcalidraw-plugin: parsed\ntipo: desenho\n---\n", "drawing"),
    ("---\nextra:\n  tipo: desenho\n---\n", "drawing"),
    # Desenho criado pelo plugin do Obsidian: só tem a marca dele, sem o nosso `tipo: desenho`.
    ("---\nexcalidraw-plugin: parsed\ntags: [excalidraw]\n---\n", "drawing"),
    ("---\nexcalidraw-plugin: raw\n---\n", "drawing"),
    ("---\nexcalidraw-plugin: parsed\ntipo: codigo\n---\n", "drawing"),   # desenho vence código
    ("---\ntipo: codigo\nexcalidraw-plugin: false\n---\n", "code"),
    ("---\nexcalidraw-plugin: false\n---\n", "text"),
    ("---\nexcalidraw-plugin: 0\n---\n", "text"),
    ("---\nexcalidraw-plugin:\n---\n", "text"),
    ("# Só texto\n\nexcalidraw-plugin: parsed\n", "text"),
    ("---\ntipo: desenho\n# sem fechamento\n", "text"),
    ("---\ntipo: texto\n---\n\ntipo: desenho\n\n---\n", "text"),
    ('---\ntipo: "desenho"\n---\n', "text"),
    ("---\ntipo: desenhos\n---\n", "text"),
    ("---\ntipo: codigo\nlinguagem: python\n---\n# C\n", "code"),
    ('---\ntipo: "codigo"\n---\n', "code"),
    ("# C\n\n```python\nx = 1\n```\n", "text"),
])
def test_tipo_segue_a_regra_do_editor_do_frontend(banco, corpo, tipo):
    n = _nota("Nota")
    r = T.update_note(n["id"], body_md=corpo, base_hash=n["content_hash"])
    assert r["status"] == "ok", r
    assert [f["kind"] for f in T.get_tree(include_files=True)["files"]] == [tipo]


def test_sem_a_opcao_a_resposta_antiga_nao_muda(banco):
    _nota("Uma", "A")
    antiga = T.get_tree()
    assert set(antiga) == {"status", "folders", "tags", "counts"}
    completa = T.get_tree(include_files=True)
    completa.pop("files")
    assert completa == antiga


@pytest.mark.parametrize("espaco", ["all", "personal", "work"])
def test_arquivos_respeitam_espaco_e_lixeira_como_as_contagens(banco, espaco):
    solta, casa, chefe, reuniao = _nota("Solta"), _nota("Casa", "Vida"), _nota("Chefe", "Trabalho"), _nota("Reunião", "Trabalho/Sub")
    apagada = _nota("Apagada", "Trabalho")
    T.set_folder_space("Trabalho", "work")
    T.delete_note(apagada["id"])
    pessoais, trabalho = {solta["id"], casa["id"]}, {chefe["id"], reuniao["id"]}
    esperado = {"all": pessoais | trabalho, "personal": pessoais, "work": trabalho}[espaco]
    arv = T.get_tree(space=espaco, include_files=True)
    assert {f["id"] for f in arv["files"]} == esperado
    assert arv["counts"]["all"] == len(esperado)


def test_homonimos_se_distinguem_pelo_caminho_e_a_ordem_e_estavel(banco):
    _nota("Resumo", "B")
    _nota("Resumo", "A")
    caminhos = [f["path"] for f in T.get_tree(include_files=True)["files"]]
    assert caminhos == ["A/Resumo.md", "B/Resumo.md"]


def test_numero_de_consultas_nao_cresce_com_arquivos_nem_com_a_opcao(banco, monkeypatch):
    original = T._cursor
    consultas = []

    class Contador:
        """Repassa tudo ao cursor real, anotando cada ``execute``."""

        def __init__(self, cur):
            self._cur = cur

        def execute(self, sql, params=None):
            consultas.append(sql)
            return self._cur.execute(sql, params)

        def __getattr__(self, nome):
            return getattr(self._cur, nome)

    @contextmanager
    def contado():
        with original() as cur:
            yield Contador(cur)

    def medir(**kwargs):
        consultas.clear()
        T.get_tree(**kwargs)
        return len(consultas)

    monkeypatch.setattr(T, "_cursor", contado)
    vazio = medir()
    _semear(600)
    assert medir(include_files=True) == medir() == vazio
    # O texto só é lido dentro do banco para decidir o tipo: nunca volta como coluna (ver o SEGREDO acima).
    medir(include_files=True)
    assert not [s for s in consultas if "preview" in s or "SELECT *" in s]
