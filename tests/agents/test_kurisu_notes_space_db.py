"""Spec 080 · fatia 7a — ordem manual de pastas/tags e espaço Trabalho/Pessoal, contra um PostgreSQL descartável.

Como rodar:
    export DATABASE_URL="postgresql://postgres:test@127.0.0.1:55432/postgres"
    pytest tests/agents/test_kurisu_notes_space_db.py -v
"""

import os

import pytest

from agents.kurisu.notes import ai, schema, tools as T, tools_stats as S
from tests.agents.db_testing import banco_temporario

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL não definida")


@pytest.fixture()
def banco():
    with banco_temporario("kurisu_space_pytest", ["agents/kurisu/notes/schema_pg.sql"]):
        schema.reset_for_tests()
        yield


def _nota(titulo, pasta="", corpo=None):
    r = T.create_note(titulo, pasta, corpo)
    assert r["status"] == "ok", r
    return r["note"]


def _nomes(nodes):
    return [n["name"] for n in nodes]


def _mundo():
    """Trabalho (work) com subpasta herdando, Vida (pessoal por herança da raiz) e uma nota solta na raiz."""
    reuniao = _nota("Reunião", "Trabalho/Reuniões", "# Reunião\n\nplano do projeto #projeto/x")
    chefe = _nota("Chefe", "Trabalho", "# Chefe\n\nver [[Reunião]] #projeto/y")
    casa = _nota("Casa", "Vida", "# Casa\n\nplano da casa #casa")
    solta = _nota("Solta", "", "# Solta\n\nplano solto")
    assert T.set_folder_space("Trabalho", "work")["status"] == "ok"
    return reuniao, chefe, casa, solta


def test_schema_v9_cria_as_duas_tabelas(banco):
    assert schema.SCHEMA_VERSION >= 9  # a v10 (cores) não mexe nestas tabelas
    _nota("x")
    T.set_tree_order("tag", "", ["a"])
    with T._cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM kurisu_tag_prefs")
        assert cur.fetchone()["n"] == 1
        cur.execute("SELECT count(*) AS n FROM kurisu_folder_prefs")
        assert cur.fetchone()["n"] == 0


def test_ordem_de_pastas_irmas_e_persistida(banco):
    for pasta in ("Alfa", "Beta", "Gama"):
        _nota("n", pasta)
    assert _nomes(T.get_tree()["folders"]) == ["Alfa", "Beta", "Gama"]
    assert T.set_tree_order("folder", "", ["Gama", "Alfa", "Beta"])["status"] == "ok"
    assert _nomes(T.get_tree()["folders"]) == ["Gama", "Alfa", "Beta"]
    # reordenar de novo regrava a lista inteira
    T.set_tree_order("folder", "", ["Beta", "Gama", "Alfa"])
    assert _nomes(T.get_tree()["folders"]) == ["Beta", "Gama", "Alfa"]


def test_ordem_so_vale_entre_irmas_e_valida_a_entrada(banco):
    _nota("n", "A/x")
    _nota("n", "A/y")
    _nota("n", "B")
    assert T.set_tree_order("folder", "A", ["A/y", "A/x"])["status"] == "ok"
    assert _nomes(T.get_tree()["folders"][0]["children"]) == ["y", "x"]
    assert T.set_tree_order("folder", "A", ["B"])["status"] == "error"            # não é filha de A
    assert T.set_tree_order("folder", "", ["A", "A"])["status"] == "error"        # repetida
    assert T.set_tree_order("folder", "", [])["status"] == "error"
    assert T.set_tree_order("nada", "", ["A"])["status"] == "error"


def test_ordem_de_tags_e_ignora_tag_que_sumiu(banco):
    _nota("a", "", "# a\n\n#zeta #alfa #beta/y #beta/x")
    assert _nomes(T.get_tree()["tags"]) == ["alfa", "beta", "zeta"]
    assert T.set_tree_order("tag", "", ["zeta", "fantasma", "alfa"])["status"] == "ok"        # "fantasma" não existe
    assert _nomes(T.get_tree()["tags"]) == ["zeta", "alfa", "beta"]
    T.set_tree_order("tag", "beta", ["beta/y", "beta/x"])
    assert _nomes(T.get_tree()["tags"][2]["children"]) == ["y", "x"]


def test_rename_e_mover_pasta_levam_ordem_e_espaco(banco):
    for pasta in ("A", "B", "C", "A/sub1", "A/sub2"):
        _nota("n", pasta)
    T.set_tree_order("folder", "", ["C", "B", "A"])
    T.set_tree_order("folder", "A", ["A/sub2", "A/sub1"])
    T.set_folder_space("A", "work")
    # renomear na mesma mãe: a posição segue
    assert T.rename_folder("A", "Alfa")["status"] == "ok"
    arvore = T.get_tree()["folders"]
    assert _nomes(arvore) == ["C", "B", "Alfa"]
    alfa = arvore[2]
    assert alfa["space"] == "work" and _nomes(alfa["children"]) == ["sub2", "sub1"]
    # mover para dentro de outra: a posição da movida deixa de valer (volta ao alfabético), o espaço fica
    assert T.rename_folder("Alfa", "B/Alfa")["status"] == "ok"
    b = next(n for n in T.get_tree()["folders"] if n["name"] == "B")
    alfa = b["children"][0]
    assert alfa["path"] == "B/Alfa" and alfa["space"] == "work" and _nomes(alfa["children"]) == ["sub2", "sub1"]
    with T._cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM kurisu_folder_prefs WHERE path = 'A' OR left(path, 2) = 'A/' OR path = 'Alfa'")
        assert cur.fetchone()["n"] == 0                                          # nada ficou preso ao caminho antigo


def test_apagar_pasta_apaga_as_preferencias_dela_e_das_subpastas(banco):
    _nota("n", "A/x")
    _nota("n", "B")
    T.set_folder_space("A", "work")
    T.set_tree_order("folder", "", ["B", "A"])
    T.set_tree_order("folder", "A", ["A/x"])
    assert T.delete_folder("A", confirm=True)["status"] == "ok"
    with T._cursor() as cur:
        cur.execute("SELECT path FROM kurisu_folder_prefs ORDER BY path")
        assert [r["path"] for r in cur.fetchall()] == ["B"]


def test_pasta_inexistente_no_banco_nao_reaparece_pela_preferencia(banco):
    _nota("n", "A")
    T.set_tree_order("folder", "", ["A"])
    with T._cursor() as cur:    # preferência órfã (a pasta sumiu por fora, ex.: Obsidian)
        cur.execute("INSERT INTO kurisu_folder_prefs (path, position, space) VALUES ('Fantasma', 0, 'work')")
    assert _nomes(T.get_tree()["folders"]) == ["A"]
    assert T.set_folder_space("Fantasma", "work")["status"] == "error"


def test_espaco_com_heranca_na_nota_e_na_raiz(banco):
    reuniao, chefe, casa, solta = _mundo()
    trabalho = T.list_notes(space="work")["items"]
    assert {n["title"] for n in trabalho} == {"Reunião", "Chefe"}              # a subpasta herda de Trabalho
    pessoal = T.list_notes(space="personal")["items"]
    assert {n["title"] for n in pessoal} == {"Casa", "Solta"}                  # a raiz e pasta sem espaço = Pessoal
    assert len(T.list_notes(space="all")["items"]) == 4 == len(T.list_notes()["items"])
    # escolher o da subpasta vale mais que o da mãe; voltar a herdar desfaz
    assert T.set_folder_space("Trabalho/Reuniões", "personal")["effective_space"] == "personal"
    assert {n["title"] for n in T.list_notes(space="work")["items"]} == {"Chefe"}
    assert T.set_folder_space("Trabalho/Reuniões", None)["effective_space"] == "work"
    assert {n["title"] for n in T.list_notes(space="work")["items"]} == {"Reunião", "Chefe"}


def test_voltar_a_herdar_limpa_a_linha_vazia(banco):
    _nota("n", "A")
    T.set_folder_space("A", "work")
    T.set_folder_space("A", None)
    with T._cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM kurisu_folder_prefs")
        assert cur.fetchone()["n"] == 0


def test_set_folder_space_valida(banco):
    _nota("n", "A")
    assert T.set_folder_space("", "work")["status"] == "error"                  # raiz é sempre Pessoal
    assert T.set_folder_space("A", "ambos")["status"] == "error"


def test_arvore_filtrada_por_espaco_conta_so_o_espaco_e_mantem_a_mae(banco):
    _mundo()
    arv = T.get_tree(space="work")
    assert _nomes(arv["folders"]) == ["Trabalho"]
    trabalho = arv["folders"][0]
    assert trabalho["count"] == 2 and _nomes(trabalho["children"]) == ["Reuniões"]
    assert _nomes(arv["tags"]) == ["projeto"]                                  # tags só das notas do espaço
    assert arv["counts"]["all"] == 2 and arv["counts"]["root"] == 0 and arv["counts"]["untagged"] == 0
    pes = T.get_tree(space="personal")
    assert _nomes(pes["folders"]) == ["Vida"] and _nomes(pes["tags"]) == ["casa"]
    assert pes["counts"]["all"] == 2 and pes["counts"]["root"] == 1 and pes["counts"]["untagged"] == 1  # a nota solta não tem tag
    assert T.get_tree()["counts"]["all"] == 4 and T.get_tree()["counts"]["root"] == 1
    assert {n["title"] for n in T.list_notes(root=True)["items"]} == {"Solta"}
    assert {n["title"] for n in T.list_notes(root=True, space="personal")["items"]} == {"Solta"}
    assert T.list_notes(root=True, space="work")["items"] == []


def test_pasta_vazia_aparece_so_no_espaco_dela(banco):
    _nota("n", "Vida")
    T.create_folder("Trabalho/Futuro")
    T.set_folder_space("Trabalho", "work")
    assert _nomes(T.get_tree(space="work")["folders"]) == ["Trabalho"]
    assert _nomes(T.get_tree(space="personal")["folders"]) == ["Vida"]


def test_busca_quick_e_inicio_respeitam_o_espaco(banco):
    _mundo()
    achou = lambda r: {i["note"]["title"] for i in r["items"]}
    assert achou(T.search_notes("plano", space="work")) == {"Reunião"}
    assert achou(T.search_notes("plano", space="personal")) == {"Casa", "Solta"}
    assert len(T.search_notes("plano")["items"]) == 3
    assert {i["title"] for i in T.quick_find("", space="work")["items"]} == {"Reunião", "Chefe"}
    assert {i["title"] for i in T.quick_find("cas", space="work")["items"]} == set()
    assert {i["title"] for i in T.quick_find("cas", space="personal")["items"]} == {"Casa"}
    h = T.home(space="work")
    assert h["counts"]["notes"] == 2 and {n["title"] for n in h["recent"]} == {"Reunião", "Chefe"}
    assert T.home()["counts"]["notes"] == 4


def test_estatisticas_e_grafo_respeitam_o_espaco(banco):
    reuniao, chefe, casa, solta = _mundo()

    def kpi(p, chave):
        return next(k for k in p["kpis"] if k["key"] == chave)["value"]

    assert kpi(S.get_stats_payload(), "notes_total") == 4
    assert kpi(S.get_stats_payload(space="work"), "notes_total") == 2
    assert kpi(S.get_stats_payload(space="personal"), "notes_total") == 2
    assert kpi(S.get_stats_payload(space="all"), "notes_total") == 4
    # "Chefe" cita "Reunião": dentro de Trabalho as duas se ligam e não são órfãs; no Pessoal as duas são
    assert kpi(S.get_stats_payload(space="work"), "orphans") == 0
    assert kpi(S.get_stats_payload(space="personal"), "orphans") == 2
    # o grafo global só desenha notas com ligação: ligo "Casa" a "Solta" para o Pessoal ter o dele
    assert T.update_note(casa["id"], "# Casa\n\nver [[Solta]]", casa["content_hash"])["status"] == "ok"
    g_all, g_work, g_pes = S.get_graph(), S.get_graph(space="work"), S.get_graph(space="personal")
    assert {n["title"] for n in g_all["nodes"]} == {"Reunião", "Chefe", "Casa", "Solta"} and len(g_all["edges"]) == 2
    assert {n["title"] for n in g_work["nodes"]} == {"Reunião", "Chefe"} and len(g_work["edges"]) == 1
    assert {n["title"] for n in g_pes["nodes"]} == {"Casa", "Solta"} and len(g_pes["edges"]) == 1
    # uma ligação que atravessa os espaços não aparece em nenhum dos dois
    T.update_note(chefe["id"], "# Chefe\n\nver [[Reunião]] e [[Casa]]", T.get_note(chefe["id"])["note"]["content_hash"])
    assert len(S.get_graph(space="work")["edges"]) == 1 and len(S.get_graph(space="personal")["edges"]) == 1
    assert len(S.get_graph()["edges"]) == 3
    # a nota central entra sempre, mesmo de outro espaço
    local = S.get_graph(note_id=casa["id"], depth=1, space="work")
    assert casa["id"] in {n["id"] for n in local["nodes"]}


def test_perguntar_so_com_as_notas_do_espaco(banco, monkeypatch):
    reuniao, chefe, casa, solta = _mundo()
    prompts = []

    def falso(prompt, schema_, temperature=0.2):
        prompts.append(prompt)
        return {"queries": ["plano"]} if "queries" in schema_["properties"] else {"found": True, "answer": "Tem um plano [1]."}

    monkeypatch.setattr(ai, "_json", falso)
    monkeypatch.setattr(ai, "_rag_ids", lambda q: [casa["id"]])               # a busca semântica (sem filtro) traz nota de fora
    r = ai.ask("Qual é o plano do projeto?", space="work")
    assert r["status"] == "ok" and r["found"] is True
    assert [x["title"] for x in r["sources"]] == ["Reunião"]
    assert "plano da casa" not in prompts[-1] and "plano do projeto" in prompts[-1]


def test_grafo_de_tags_respeita_espaco_e_lixeira(banco):
    reuniao, _, _, _ = _mundo()
    _nota("Particular", "Vida", "# Particular\n\n#projeto/x")
    apagada = _nota("Apagada", "Trabalho", "# Apagada\n\n#projeto/x")
    T.delete_note(apagada["id"])
    g = S.get_graph(mode="tags", tag="projeto/x", space="work")
    assert g["scope"] == "local"
    assert {n["id"] for n in g["nodes"]} == {reuniao["id"], "tag:projeto/x"}
    assert g["edges"] == [{"source": reuniao["id"], "target": "tag:projeto/x", "kind": "tag"}]
    assert len(S.get_graph(mode="all", tag="projeto/x")["edges"]) == 2


def test_graph_folder_before_global_limit_includes_isolated_and_descendants(banco):
    with S._cursor() as cur:
        cur.execute("""
            INSERT INTO kurisu_notes (id,path,folder,title,title_norm,content_hash)
            SELECT i::text, i || '.md',
                   CASE WHEN i <= 100 THEN '40 Videos' WHEN i <= 109 THEN '40 Videos/Aulas'
                        ELSE '40 Videos 2' END, i::text, i::text, 'hash'
            FROM generate_series(1, 610) i
        """)
        cur.execute("""
            INSERT INTO kurisu_note_links (source_id,target_id,target_text,link_key)
            SELECT i::text, (i+1)::text, (i+1)::text, (i+1)::text
            FROM generate_series(109, 609) i
        """)
    assert len(S.get_graph()["nodes"]) == 400
    for mode in ("notes", "all", "tags"):
        graph = S.get_graph(mode=mode, folder="40 Videos")
        assert {n["id"] for n in graph["nodes"]} == {str(i) for i in range(1, 110)}
        assert not graph["truncated"] and not graph["edges"]
    assert not S.get_graph(folder="")["nodes"]
