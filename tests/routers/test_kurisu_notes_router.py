"""Regras do router do Caderno (spec 080) que o smoke genérico não cobre.

As tools de `agents/kurisu/notes/tools.py` são trocadas por dublês: aqui só importa o que o router
decide (422 sem `base_hash`, 400 para erro de regra, conflito passando como 200, origens aceitas) e
que o PATCH das notas participa da idempotência.
"""

import pytest

from webapp.backend.idempotency import is_eligible
from webapp.backend.routers import kurisu as router_mod


@pytest.fixture
def tools(monkeypatch):
    """Registrar as chamadas feitas às tools e devolver o que o teste mandar."""
    chamadas: list[tuple[str, dict]] = []
    respostas: dict[str, dict] = {}

    def falsa(nome):
        def _f(*args, **kwargs):
            chamadas.append((nome, {"args": args, **kwargs}))
            return respostas.get(nome, {"status": "ok"})
        return _f

    for nome in ("update_note", "create_note", "get_note", "move_note", "delete_note", "list_notes",
                 "delete_folder", "restore_version", "search_notes"):
        monkeypatch.setattr(router_mod.notes, nome, falsa(nome))
    return chamadas, respostas


def test_patch_com_texto_exige_base_hash(client_logado, tools):
    r = client_logado.patch("/api/kurisu/notes/abc", json={"body_md": "# Oi"})
    assert r.status_code == 422
    assert not [c for c in tools[0] if c[0] == "update_note"]


def test_patch_so_com_titulo_nao_exige_base_hash(client_logado, tools):
    r = client_logado.patch("/api/kurisu/notes/abc", json={"title": "Novo"})
    assert r.status_code == 200


def test_patch_conflito_volta_200_com_a_copia(client_logado, tools):
    _, respostas = tools
    respostas["update_note"] = {"status": "conflict", "copy": {"id": "c1"}, "note": {"id": "abc"}}
    r = client_logado.patch("/api/kurisu/notes/abc", json={"body_md": "x", "base_hash": "velho"})
    assert r.status_code == 200
    assert r.json()["status"] == "conflict"
    assert r.json()["copy"]["id"] == "c1"


def test_erro_de_regra_vira_400_em_portugues(client_logado, tools):
    _, respostas = tools
    respostas["move_note"] = {"status": "error", "message": "Nota não encontrada."}
    r = client_logado.post("/api/kurisu/notes/abc/move", json={"folder": "Livros"})
    assert r.status_code == 400
    assert r.json()["detail"] == "Nota não encontrada."


@pytest.mark.parametrize("origem", ["git", "restore", "qualquer"])
def test_origens_internas_sao_recusadas(client_logado, tools, origem):
    r = client_logado.patch("/api/kurisu/notes/abc", json={"body_md": "x", "base_hash": "h", "source": origem})
    assert r.status_code == 422


def test_origem_do_hermes_e_aceita(client_logado, tools):
    r = client_logado.patch("/api/kurisu/notes/abc", json={"body_md": "x", "base_hash": "h", "source": "hermes"})
    assert r.status_code == 200
    nome, kw = [c for c in tools[0] if c[0] == "update_note"][0]
    assert kw["source"] == "hermes"


def test_texto_acima_de_1mb_e_recusado(client_logado, tools):
    r = client_logado.post("/api/kurisu/notes", json={"body": "a" * (router_mod.MAX_BODY + 1)})
    assert r.status_code == 422


def test_criar_nota_responde_201(client_logado, tools):
    r = client_logado.post("/api/kurisu/notes", json={"title": "Ideia", "folder": "Faculdade"})
    assert r.status_code == 201


def test_apagar_pasta_repassa_a_confirmacao(client_logado, tools):
    r = client_logado.request("DELETE", "/api/kurisu/folders", json={"path": "Faculdade", "confirm": True})
    assert r.status_code == 200
    _, kw = [c for c in tools[0] if c[0] == "delete_folder"][0]
    assert kw["confirm"] is True


def test_sem_login_nenhuma_rota_responde(client_anonimo):
    assert client_anonimo.get("/api/kurisu/notes").status_code == 401
    assert client_anonimo.patch("/api/kurisu/notes/abc", json={"title": "x"}).status_code == 401


def test_idempotencia_cobre_post_e_patch_das_notas():
    assert is_eligible("POST", "/api/kurisu/notes")
    assert is_eligible("PATCH", "/api/kurisu/notes/3f2a-bc")
    assert not is_eligible("PATCH", "/api/kurisu/notes/3f2a/move")
    assert not is_eligible("DELETE", "/api/kurisu/notes/3f2a")
    assert not is_eligible("PATCH", "/api/tasks/12")
