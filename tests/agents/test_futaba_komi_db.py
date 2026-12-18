"""Komi × Futaba em PostgreSQL descartável: indicação, co-op, edição, remoção e desambiguação.

Roda só quando ``FUTABA_TEST_DATABASE_URL`` aponta para um banco descartável.
"""
import os
import uuid
from unittest.mock import patch

import pytest

pytestmark = pytest.mark.skipif(not os.environ.get("FUTABA_TEST_DATABASE_URL"), reason="Banco descartável não configurado")


@pytest.fixture
def db(monkeypatch):
    """Banco limpo com os schemas da Futaba e da Komi; efeitos externos (calendário, Caderno) desligados."""
    monkeypatch.setenv("DATABASE_URL", os.environ["FUTABA_TEST_DATABASE_URL"])
    monkeypatch.setenv("DB_POOL_ENABLED", "false")
    from agents.db import run_dml
    from agents.futaba import schema, tools
    from agents.komi import schema as komi_schema

    assert schema.ensure_schema(force=True)
    assert komi_schema.ensure_schema(force=True)
    run_dml("TRUNCATE person_links, play_logs, games, people CASCADE")
    with patch.object(tools, "_touch_calendar"), patch.object(tools, "_push_note"):
        yield


def _pessoa(nome: str) -> str:
    """Cria uma pessoa na Komi e devolve o id."""
    from agents.db import run_dml

    pid = str(uuid.uuid4())
    run_dml("INSERT INTO people (id, name, normalizado) VALUES (%s, %s, %s)", (pid, nome, nome.lower()))
    return pid


def _links(tipo: str) -> set[str]:
    from agents.db import run_select

    return {r["person_id"] for r in run_select("SELECT person_id FROM person_links WHERE entity_type = %s", (tipo,))}


def test_patch_game_e_atomico_quando_vinculo_falha(db):
    from agents.futaba import tools

    game = tools.add_game(title="Hades", enrich_metadata=False)["game"]
    with patch("agents.komi.integration.sync_people", side_effect=RuntimeError("boom")):
        with pytest.raises(RuntimeError):
            tools.patch_game(game["id"], {"status": "zerado", "rating": 4.5, "tags": ["roguelike"], "recommender_person_ids": ["x"]})
    atual = tools.get_game_detail(game["id"])["game"]
    assert atual["status"] == "backlog" and atual["rating"] is None and atual["tags"] == []


def test_patch_game_invalido_nao_grava_nada(db):
    from agents.futaba import tools

    game = tools.add_game(title="Celeste", enrich_metadata=False)["game"]
    res = tools.patch_game(game["id"], {"liked": True, "rating": 9})
    assert res["status"] == "error"
    assert tools.get_game_detail(game["id"])["game"]["liked"] is False


def test_patch_game_todos_os_campos_juntos(db):
    from agents.futaba import tools

    game = tools.add_game(title="Hollow Knight", enrich_metadata=False)["game"]
    ana = _pessoa("Ana")
    res = tools.patch_game(game["id"], {
        "status": "jogando", "rating": 4, "liked": True, "price_paid": 30, "via_gamepass": False,
        "platform_played": "steam", "tags": ["Metroidvania"], "review": "ótimo", "title": "Hollow Knight!",
        "recommender_person_ids": [ana],
    })
    assert res["status"] == "ok"
    g = res["game"]
    assert (g["status"], g["rating"], g["liked"], g["title"]) == ("jogando", 4.0, True, "Hollow Knight!")
    assert _links("game") == {ana}


def test_indicacao_nomes_zero_um_e_varias_correspondencias(db):
    from agents.futaba import tools

    game = tools.add_game(title="Hades", enrich_metadata=False)["game"]
    # 0 correspondências: erro, nada gravado.
    zero = tools.patch_game(game["id"], {"liked": True, "recommender_person_names": ["Fantasma"]})
    assert zero["status"] == "error" and zero["resolution"]["match"] == "none"
    assert tools.get_game_detail(game["id"])["game"]["liked"] is False
    # Várias: erro com a lista para desambiguar.
    _pessoa("Ana Souza")
    _pessoa("Ana Lima")
    varias = tools.patch_game(game["id"], {"recommender_person_names": ["Ana"]})
    assert varias["status"] == "error" and varias["resolution"]["match"] == "many"
    assert len(varias["resolution"]["people"]) == 2
    assert _links("game") == set()
    # Uma: vincula.
    bia = _pessoa("Bia")
    ok = tools.patch_game(game["id"], {"recommender_person_names": ["Bia"]})
    assert ok["status"] == "ok" and _links("game") == {bia}


def test_add_game_com_nome_ambiguo_nao_cria_jogo(db):
    from agents.db import run_select
    from agents.futaba import tools

    _pessoa("Caio Alves")
    _pessoa("Caio Reis")
    res = tools.add_game(title="Doom", enrich_metadata=False, recommender_person_names=["Caio"])
    assert res["status"] == "error"
    assert run_select("SELECT id FROM games WHERE title = 'Doom'") == []


def test_coop_edicao_e_remocao_da_sessao(db):
    from agents.futaba import tools

    game = tools.add_game(title="It Takes Two", enrich_metadata=False)["game"]
    ana, bia = _pessoa("Ana"), _pessoa("Bia")
    log = tools.log_play(game["id"], duration_minutes=60, person_names=["Ana"])["log"]
    assert _links("game_play_log") == {ana}
    # Edição troca a pessoa; lista de pessoas aparece no detalhe.
    tools.update_play_log(log["id"], person_ids=[bia])
    assert _links("game_play_log") == {bia}
    detalhe = tools.get_game_detail(game["id"])
    assert [p["name"] for p in detalhe["play_logs"][0]["people"]] == ["Bia"]
    # Lista vazia remove o vínculo.
    tools.update_play_log(log["id"], person_ids=[])
    assert _links("game_play_log") == set()
    # Nome ambíguo em edição: erro e nada muda.
    _pessoa("Duda A")
    _pessoa("Duda B")
    erro = tools.update_play_log(log["id"], duration_minutes=5, person_names=["Duda"])
    assert erro["status"] == "error"
    assert tools.list_play_logs(game["id"])["logs"][0]["duration_minutes"] == 60


def test_memoria_da_komi_ignora_sessao_apagada(db):
    from agents.futaba import komi_provider, tools

    game = tools.add_game(title="Journey", enrich_metadata=False)["game"]
    ana = _pessoa("Ana")
    log = tools.log_play(game["id"], duration_minutes=20, person_ids=[ana])["log"]
    resolver = next(t["resolve"] for t in komi_provider.LINK_TYPES if t["entity_type"] == "game_play_log")
    assert len(resolver([log["id"]])) == 1
    tools.delete_play_log(log["id"])
    assert resolver([log["id"]]) == []


def test_remover_indicacao_com_lista_vazia(db):
    from agents.futaba import tools

    game = tools.add_game(title="Inside", enrich_metadata=False)["game"]
    ana = _pessoa("Ana")
    tools.patch_game(game["id"], {"recommender_person_ids": [ana]})
    assert _links("game") == {ana}
    tools.patch_game(game["id"], {"recommender_person_ids": []})
    assert _links("game") == set()
