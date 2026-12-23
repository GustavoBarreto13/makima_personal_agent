"""Spec 080 · fechamento — estatísticas e grafo do Caderno.

Puros: ``build_stats_payload`` e ``build_graph`` (sem banco). Com banco: ``get_stats_payload`` e ``get_graph``
contra um PostgreSQL descartável (``DATABASE_URL``; ver test_kurisu_notes_db.py).
"""

import os
from datetime import date

import pytest

from agents.kurisu.notes import schema, tools as T, tools_stats as S
from tests.agents.db_testing import banco_temporario

HOJE = date(2026, 12, 5)


def _payload(**kw):
    base = dict(year=2026, month=None, today=HOJE, totals={"notes": 3, "words": 120},
                prev_totals={"notes": 2, "words": 80}, daily=[], snapshot={"notes": 10, "orphans": 2, "links": 7},
                rankings={}, longest=None)
    base.update(kw)
    return S.build_stats_payload(**base)


# ── puros ────────────────────────────────────────────────────────────────────────────────────────────────────


def test_kpis_e_comparacao_com_o_ano_anterior():
    p = _payload()
    kpis = {k["key"]: k for k in p["kpis"]}
    assert kpis["notes_created"]["value"] == 3 and kpis["notes_created"]["prev"] == 2
    assert kpis["notes_total"]["prev"] is None and kpis["orphans"]["value"] == 2
    assert p["previous"] == {"label": "2025"} and p["period"]["label"] == "2026"


def test_sem_base_no_ano_anterior_nao_inventa_comparacao():
    p = _payload(prev_totals={"notes": 0, "words": 0})
    assert p["previous"] is None and all(k["prev"] is None for k in p["kpis"])


def test_mensal_soma_a_atividade_por_mes_e_records_de_sequencia():
    daily = [{"date": f"2026-12-0{d}", "value": 1} for d in (3, 4, 5)] + [{"date": "2026-03-10", "value": 4}]
    p = _payload(daily=daily)
    assert p["monthly"][11]["value"] == 3 and p["monthly"][2]["value"] == 4
    rec = {r["label"]: r for r in p["records"]}
    assert rec["Dia mais produtivo"]["detail"] == "10/03/2026"
    assert rec["Maior sequência escrevendo"]["value"] == "3 dias"
    assert rec["Sequência atual"]["value"] == "3 dias"


def test_sequencia_atual_so_vale_no_ano_corrente_em_andamento():
    daily = [{"date": "2025-12-30", "value": 1}, {"date": "2025-12-31", "value": 1}]
    p = _payload(year=2025, daily=daily)
    assert "Sequência atual" not in {r["label"] for r in p["records"]}


def test_rankings_vazios_sao_omitidos():
    p = _payload(rankings={"tags": {"title": "Tags", "items": []}, "folders": {"title": "Pastas", "items": [{"label": "Raiz", "count": 4}]}})
    assert list(p["rankings"]) == ["folders"]


def test_mes_invalido_vira_erro(monkeypatch):
    assert S.get_stats_payload(2026, 13)["status"] == "error"


def _notas(*ids):
    return [{"id": i, "title": i.upper(), "folder": ""} for i in ids]


def test_grafo_global_deduplica_ignora_pontas_soltas_e_ordena_por_grau():
    g = S.build_graph(_notas("a", "b", "c", "d"), [("a", "b"), ("a", "b"), ("b", "a"), ("c", "b"), ("a", "a"), ("a", "zzz")])
    assert [n["id"] for n in g["nodes"]] == ["b", "a", "c"]            # d não tem ligação; b tem grau 3
    assert len(g["edges"]) == 3 and not g["truncated"]


def test_grafo_local_respeita_a_profundidade_nos_dois_sentidos():
    notas, arestas = _notas("a", "b", "c", "d"), [("a", "b"), ("c", "b"), ("c", "d")]
    um = S.build_graph(notas, arestas, center="a", depth=1)
    dois = S.build_graph(notas, arestas, center="a", depth=2)
    assert {n["id"] for n in um["nodes"]} == {"a", "b"} and um["nodes"][0]["center"]
    assert {n["id"] for n in dois["nodes"]} == {"a", "b", "c"}
    assert {(e["source"], e["target"]) for e in dois["edges"]} == {("a", "b"), ("c", "b")}


def test_grafo_corta_no_limite_e_avisa():
    notas = _notas(*[f"n{i}" for i in range(6)])
    arestas = [("n0", f"n{i}") for i in range(1, 6)]
    g = S.build_graph(notas, arestas, limit=3)
    assert len(g["nodes"]) == 3 and g["truncated"] and g["nodes"][0]["id"] == "n0"
    assert all(e["source"] in {n["id"] for n in g["nodes"]} and e["target"] in {n["id"] for n in g["nodes"]} for e in g["edges"])


# ── com banco ────────────────────────────────────────────────────────────────────────────────────────────────

pytestmark_db = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL não definida")


@pytest.fixture()
def banco():
    with banco_temporario("kurisu_stats_pytest", ["agents/kurisu/notes/schema_pg.sql"]):
        schema.reset_for_tests()
        yield


def _nova(titulo, corpo=None, pasta="", fonte="web"):
    r = T.create_note(titulo, pasta, corpo, source=fonte)
    assert r["status"] == "ok", r
    return r["note"]


@pytestmark_db
def test_stats_conta_so_o_que_foi_escrito_e_ignora_lixeira_e_git(banco):
    _nova("A", "# A\n\num dois três [[B]]")
    _nova("B", "# B\n\nquatro cinco #ideia")
    _nova("Solta", "# Solta\n\nsem ligação")
    importada = _nova("Importada", "# Importada\n\nveio do vault", fonte="git")
    apagada = _nova("Apagada", "# Apagada\n\nxxx")
    T.delete_note(apagada["id"])
    hoje = S.today_sp()
    p = S.get_stats_payload(hoje.year)
    assert p["status"] == "ok"
    kpis = {k["key"]: k["value"] for k in p["kpis"]}
    assert kpis["notes_created"] == 3                 # sem a importada do Git, sem a apagada
    assert kpis["notes_total"] == 4 and kpis["orphans"] == 2   # Solta e Importada; A↔B ligadas
    assert p["rankings"]["linked"]["items"][0] == {"label": "B", "count": 1}
    assert p["rankings"]["tags"]["items"][0]["label"] == "#ideia"
    assert sum(d["value"] for d in p["daily"]) == 3 and p["daily"][0]["date"] == hoje.isoformat()
    assert importada["id"]


@pytest.mark.parametrize("mes", [0, 13])
@pytestmark_db
def test_stats_rejeita_mes_fora_do_intervalo(banco, mes):
    assert S.get_stats_payload(2026, mes)["status"] == "error"


@pytestmark_db
def test_grafo_do_banco_global_e_local(banco):
    a, b, c = _nova("A", "# A\n\n[[B]]"), _nova("B", "# B\n\n[[C]]"), _nova("C", "# C")
    _nova("Sozinha", "# Sozinha")
    g = S.get_graph()
    assert g["status"] == "ok" and g["scope"] == "global"
    assert {n["title"] for n in g["nodes"]} == {"A", "B", "C"} and len(g["edges"]) == 2
    local = S.get_graph(a["id"], depth=1)
    assert {n["title"] for n in local["nodes"]} == {"A", "B"} and local["scope"] == "local"
    assert S.get_graph("nao-existe")["status"] == "error"
    T.delete_note(b["id"])
    assert S.get_graph()["nodes"] == []                 # sem B, ninguém mais está ligado
    assert c["id"]


def test_graph_tag_hops_and_modes():
    args = (_notas("a", "b", "c", "d"), [("b", "c")])
    tags = (("a", "x/y"), ("b", "x/y"), ("b", "x/y"), ("d", "solo"), ("deleted", "z"))
    g = S.build_graph(*args, tags=tags, mode="all", center="a")
    assert {n["id"] for n in g["nodes"]} == {"a", "b", "tag:x/y"}
    assert len(g["edges"]) == 2
    g = S.build_graph(*args, tags=tags, mode="all", tag="x/y", depth=2)
    assert {n["id"] for n in g["nodes"]} == {"a", "b", "c", "tag:x/y"}
    assert [n["title"] for n in g["nodes"] if n["center"]] == ["#x/y"]
    g = S.build_graph(*args, tags=tags, mode="tags")
    assert {n["id"] for n in g["nodes"]} == {"a", "b", "d", "tag:x/y", "tag:solo"}
    assert all(e["kind"] == "tag" for e in g["edges"])
    assert S.build_graph(*args, tags=tags) == S.build_graph(*args)


def test_graph_tag_limit_preserves_center():
    tags = tuple(("a", str(i)) for i in range(200))
    g = S.build_graph(_notas("a"), [], mode="tags", tags=tags, tag="99")
    assert g["truncated"] and len(g["edges"]) == 150
    assert any(n["center"] and n["id"] == "tag:99" for n in g["nodes"])


def test_graph_tag_pai_junta_as_subtags():
    # "xadrez" começa com o mesmo texto que "x", mas não é subtag: precisa ficar de fora.
    tags = (("a", "x"), ("a", "x/y"), ("b", "x/y"), ("c", "x/y/z"), ("d", "xadrez"))
    g = S.build_graph(_notas("a", "b", "c", "d"), [], tags=tags, mode="tags", tag="x")
    assert {n["id"] for n in g["nodes"]} == {"a", "b", "c", "tag:x", "tag:x/y", "tag:x/y/z"}
    pai = next(n for n in g["nodes"] if n["center"])
    assert (pai["id"], pai["degree"]) == ("tag:x", 3)
    # Cada nota toca a tag pai uma vez só, mesmo a que tem a tag pai e a subtag.
    assert sorted(e["source"] for e in g["edges"] if e["target"] == "tag:x") == ["a", "b", "c"]


@pytestmark_db
def test_grafo_da_tag_pai_tem_as_mesmas_notas_da_lista(banco):
    # Ninguém usa "#curso" sozinha: é o caso em que o grafo saía vazio e a lista, cheia.
    _nova("Um", "# Um\n\n#curso/calculo")
    _nova("Dois", "# Dois\n\n#curso/fisica/ondas")
    _nova("Fora", "# Fora\n\n#cursorio")
    for tag in ("curso", "curso/fisica"):
        g = S.get_graph(mode="tags", tag=tag)
        no_grafo = {n["id"] for n in g["nodes"] if n["kind"] == "note"}
        assert no_grafo and no_grafo == {n["id"] for n in T.list_notes(tag=tag)["items"]}
