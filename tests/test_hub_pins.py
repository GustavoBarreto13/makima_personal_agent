"""Busca global e fixados num PostgreSQL de verdade (spec 097, Entrega 4): privacidade, acento, sentido parecido e Desfazer.

Roda num banco temporário; pula se não houver ``DATABASE_URL`` (nunca toca nos dados reais).

Execute com:
    pytest tests/test_hub_pins.py -v
"""

import os
from unittest.mock import patch

import pytest

if not os.environ.get("DATABASE_URL"):
    pytest.skip("DATABASE_URL não configurada — pulando testes com banco", allow_module_level=True)

from agents.db import get_conn  # noqa: E402
from tests.agents.db_testing import banco_temporario  # noqa: E402
from tests.agents.komi_testing import SCHEMAS_COMPLETOS  # noqa: E402
from webapp.backend import hub_pins, hub_search  # noqa: E402

EU, OUTRA = "ana@example.com", "bia@example.com"
SCHEMAS = [*SCHEMAS_COMPLETOS, "agents/kurisu/notes/schema_pg.sql", "agents/kurisu/cards/schema_pg.sql", "agents/yato/schema_pg.sql",
           "agents/mai/schema_pg.sql", "agents/marin/schema_pg.sql", "agents/futaba/schema_pg.sql"]


@pytest.fixture(scope="module", autouse=True)
def _banco():
    """Criar o banco temporário com uma amostra de cada caso."""
    with banco_temporario("hub_busca_pytest", SCHEMAS):
        hub_pins._READY = False
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute("INSERT INTO task_projects (name) VALUES ('Casa') RETURNING id")
            lista = cur.fetchone()[0]
            cur.execute("""INSERT INTO tasks (title, project_id, privada) VALUES ('Zeta comum', %(l)s, FALSE), ('Zeta segredo', %(l)s, TRUE),
                           ('Zeta com a dentista', %(l)s, FALSE)""", {"l": lista})
            cur.execute("INSERT INTO books (id, title, author) VALUES ('b1', 'Zeta livro', 'Ana'), ('b2', 'Outro livro', 'Ana')")
            cur.execute("INSERT INTO trips (id, title, city, state_uf, start_date, end_date) VALUES ('t1', 'Japão', 'Tóquio', 'EX', '2026-03-01', '2026-03-09')")
            for id_, pasta, titulo, texto in (("n1", "Ideias", "Roteiro do Japao", "zeta"), ("n2", "Notas do dia", "2026-12-01", "zeta zeta"),
                                              ("n3", "Ideias", "Exames de sangue", "zeta"), ("n4", "Ideias", "Templos de Quioto", "nada")):
                cur.execute("""INSERT INTO kurisu_notes (id, path, folder, title, title_norm, body_md, content_hash, search_text)
                               VALUES (%s, %s, %s, %s, lower(%s), %s, 'x', lower(%s))""",
                            (id_, f"{pasta}/{titulo}.md", pasta, titulo, titulo, texto, f"{titulo} {texto}"))
        yield


def _busca(termo, **filtros):
    """Buscar sem o serviço de significado, a não ser que o teste o troque."""
    with patch.object(hub_search, "_by_meaning", return_value=filtros.pop("parecidas", [])):
        return hub_search.search(termo, **filtros)


def test_diario_e_saude_nunca_aparecem():
    r = _busca("zeta", parecidas=["n2", "n3"])
    assert {x["label"] for x in r["results"]} == {"Zeta comum", "Zeta livro", "Roteiro do Japao"}
    assert r["errors"] == []
    # Nenhuma fonte lê o diário ou a Maomao, nem em consulta, nem em nome de grupo.
    assert not {s.agent for s in hub_search.SOURCES} & {"violet", "maomao"}
    assert not any("journal" in s.sql or "maomao" in s.sql for s in hub_search.SOURCES)
    # Assunto de saúde: só obras e baralhos são consultados, e o aparelho sabe que não deve guardar a busca.
    saude = _busca("dentista")
    assert saude["private"] and saude["results"] == []


def test_acha_sem_acento_por_agente_periodo_e_sentido():
    r = _busca("japao", parecidas=["n4"])
    assert [(x["group"], x["label"]) for x in r["results"]] == [("Notas", "Roteiro do Japao"), ("Notas", "Templos de Quioto"), ("Viagens", "Japão")]
    assert [x["label"] for x in _busca("japao", agents={"yato"})["results"]] == ["Japão"]
    assert _busca("japao", kinds={"trip"}, since="2026-04-01")["results"] == []


def test_fixar_retirar_e_desfazer_na_mesma_posicao():
    livro, viagem = hub_pins.add(EU, "book", "b1"), hub_pins.add(EU, "trip", "t1")
    assert hub_pins.add(EU, "book", "b1")["id"] == livro["id"]          # repetir não duplica
    assert hub_pins.items(OUTRA) == [] and not hub_pins.remove(OUTRA, livro["id"])   # cada conta tem os seus
    assert hub_pins.remove(EU, livro["id"]) and [p["label"] for p in hub_pins.items(EU)] == ["Japão"]
    assert hub_pins.restore(EU, livro["id"]) and [p["label"] for p in hub_pins.items(EU)] == ["Zeta livro", "Japão"]
    hub_pins.reorder(EU, [viagem["id"], livro["id"]])
    assert [p["label"] for p in hub_pins.items(EU)] == ["Japão", "Zeta livro"]


def test_item_apagado_avisa_e_item_de_saude_perde_o_nome():
    hub_pins.add(EU, "book", "b2")
    pasta = hub_pins.add(EU, "notebook", "Ideias")
    with pytest.raises(hub_pins.PinError):
        hub_pins.add(EU, "notebook", "Notas do dia")
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("UPDATE books SET deleted = TRUE WHERE id = 'b2'")
        cur.execute("UPDATE kurisu_notes SET folder = 'Exames' WHERE folder = 'Ideias'")
        cur.execute("UPDATE hub_pins SET ref_id = 'Exames' WHERE id = %s", (pasta["id"],))
    por_id = {(p["kind"], p["ref_id"]): p for p in hub_pins.items(EU)}
    assert por_id["book", "b2"]["missing"] and por_id["book", "b2"]["label"] == "Um livro"
    assert not por_id["notebook", "Exames"]["missing"] and por_id["notebook", "Exames"]["label"] == "Um caderno"
    assert not por_id["trip", "t1"]["missing"]


def test_formulario_fixado_tem_nome_proprio_e_volta_com_desfazer():
    pin = hub_pins.add(OUTRA, "action", "expense")
    assert (pin["label"], pin["href"], pin["missing"]) == ("Novo gasto", "/?registrar=1&tipo=expense", False)
    hub_pins.remove(OUTRA, pin["id"])
    assert pin["id"] not in {p["id"] for p in hub_pins.items(OUTRA)}
    hub_pins.restore(OUTRA, pin["id"])
    assert pin["id"] in {p["id"] for p in hub_pins.items(OUTRA)}
    with pytest.raises(hub_pins.PinError):
        hub_pins.add(OUTRA, "action", "nada")


def test_modos_mostram_o_projeto_e_o_caderno_sem_nada_privado():
    from agents.db import run_select
    from webapp.backend import hub_modes

    # O teste de cima troca o nome desta pasta: aqui ela volta a ser a de antes.
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("UPDATE kurisu_notes SET folder = 'Ideias' WHERE folder = 'Exames'")
    casa = run_select("SELECT id FROM task_projects WHERE name = 'Casa'")[0]["id"]
    projeto = hub_modes.project(casa)
    titulos = {t["title"] for t in projeto["tasks"] if not t.get("private")}
    assert projeto["errors"] == [] and "Zeta comum" in titulos and "Zeta segredo" not in str(projeto)
    assert hub_modes.project(999_999) is None
    assert {n["title"] for n in hub_modes.study("Ideias")["notes"]} == {"Roteiro do Japao", "Templos de Quioto"}
    # A pasta do diário escrito no Caderno não pode ser escolhida, e uma que não existe mais pede outra.
    assert hub_modes.study("Notas do dia") is None and hub_modes.study("Sumiu") is None
    assert "Notas do dia" not in {n["id"] for n in hub_modes.notebooks()}


def test_catalogos_do_lazer_respondem_no_banco_de_verdade():
    from webapp.backend import leisure_pick

    r = leisure_pick.suggest(120)
    assert r["errors"] == [] and {"b1", "b2"} & {i["ref"] for i in r["items"]}
