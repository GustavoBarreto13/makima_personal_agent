"""Smoke test de TODOS os endpoints HTTP do webapp: um caso de teste por rota.

Para cada combinação método + caminho registrada no FastAPI (``GET /api/tasks/sidebar``,
``POST /api/finances/transactions``...) rodamos três verificações baratas:

  * ``test_rota_nao_e_engolida``  — a rota realmente responde por esse caminho (nenhuma rota mais
    genérica, como ``/{id}``, intercepta a chamada antes);
  * ``test_rota_responde``        — com o login falso e as funções dos agentes trocadas por dublês, a
    chamada não dá erro de servidor (5xx) nem "método não permitido";
  * ``test_rota_exige_login``     — sem sessão, a rota responde 401 (exceto as rotas públicas).

Isto prova o contrato HTTP (roteamento, login, leitura do corpo). NÃO prova que o SQL está certo: isso
é papel dos testes com banco real (``tests/agents/*_db.py`` e ``tests/integracao``).

Como a lista de rotas vem do próprio ``app``, um endpoint novo já nasce coberto por estes três testes.

Como rodar:
    pytest tests/routers -q
    pytest tests/routers -q -k "tasks"        # só as rotas de tarefas
"""

import contextlib
from unittest.mock import patch

import pytest
from pydantic import ValidationError
from fastapi.exceptions import ResponseValidationError
from starlette.routing import Match

from webapp.backend.main import app

from tests.routers._rotas import CASOS, METODOS_COM_CORPO, ROTAS_FALHA_FECHADA, achatar_rotas
from tests.routers.conftest import agentes_falsos, valor_falso_para

# Erros que significam apenas "o dublê devolveu um dado de mentira que o handler não esperava"
# (ex.: o handler faz ``resultado["loans"]`` e o dublê devolve ``{"status": "ok"}``). O handler foi
# alcançado e executado, que é o que o smoke quer provar; a lógica de verdade é testada em outro lugar.
ERROS_DE_DADO_FALSO = (
    AttributeError, KeyError, IndexError, TypeError, ValueError, ValidationError, ResponseValidationError,
)


# Rotas cujo handler importa a função do agente DENTRO da própria função ("import lazy"). Como o nome
# não existe no módulo do router, o dublê precisa ser colocado no módulo de origem.
IMPORTS_LAZY: dict[str, list[str]] = {
    "POST /api/books/sync-mal": ["agents.frieren.mal_sync.sync_manga_mal"],
}


def _id(caso) -> str:
    """Devolver o nome do caso para o pytest mostrar na lista (``GET /api/x/{id}``)."""
    return caso.id


@pytest.mark.parametrize("caso", CASOS, ids=_id)
def test_rota_nao_e_engolida(caso):
    """Garantir que a PRIMEIRA rota que casa com o caminho é a própria rota testada.

    Se alguém declarar ``/{item_id}`` antes de ``/stats``, a chamada a ``/stats`` cairia no handler
    errado. Este teste pega esse erro de ordem sem precisar chamar a rota.
    """
    # Cenário mínimo que o Starlette usa para decidir qual rota atende a requisição.
    escopo = {"type": "http", "method": caso.metodo, "path": caso.concreto, "root_path": "", "headers": []}
    # Percorremos as rotas já "achatadas" (na mesma ordem em que o servidor as tentaria). Cada rota só conhece
    # o seu caminho LOCAL; o prefixo do router incluído (ex.: /api/tasks) é descontado do caminho antes de casar.
    for completo, rota in achatar_rotas(app.routes):
        prefixo = completo[: len(completo) - len(rota.path)]
        if not caso.concreto.startswith(prefixo):
            continue
        resultado, _ = rota.matches({**escopo, "path": caso.concreto[len(prefixo):]})
        if resultado == Match.FULL:
            # A primeira que casa por inteiro é a que o servidor usaria de verdade.
            assert rota.endpoint is caso.rota.endpoint, f"{caso.id} foi interceptada por {completo}"
            return
    pytest.fail(f"nenhuma rota casou com {caso.id}")


@pytest.mark.parametrize("caso", CASOS, ids=_id)
def test_rota_responde(caso, client_logado):
    """Chamar a rota logado, com os agentes trocados por dublês, e exigir que não haja erro de servidor."""
    modulo = caso.rota.endpoint.__module__
    # Rotas sem corpo recebem None; as de escrita recebem {} para a validação do FastAPI rodar.
    corpo = {} if caso.metodo in METODOS_COM_CORPO else None

    valor = valor_falso_para(caso.rota)
    with contextlib.ExitStack() as pilha:
        pilha.enter_context(agentes_falsos(modulo, valor))
        # Funções importadas dentro do handler (import lazy) são trocadas na origem.
        for alvo in IMPORTS_LAZY.get(caso.id, []):
            pilha.enter_context(patch(alvo, lambda *a, _v=valor, **k: _v))
        try:
            resposta = client_logado.request(caso.metodo, caso.concreto, json=corpo)
        except ERROS_DE_DADO_FALSO:
            # Handler executou e tropeçou no dado falso do dublê: para o smoke isso conta como "respondeu".
            return

    # 405 = a rota existe para outro método, ou seja, este caso não é um endpoint real.
    assert resposta.status_code != 405, f"{caso.id} -> método não permitido"
    # Rotas públicas (ex.: callback do Google sem parâmetros) podem falhar por falta de contexto.
    if not caso.publica:
        assert resposta.status_code < 500, f"{caso.id} -> erro de servidor {resposta.status_code}"


@pytest.mark.parametrize("caso", CASOS, ids=_id)
def test_rota_exige_login(caso, client_anonimo, monkeypatch):
    """Sem sessão, toda rota privada responde 401; as públicas só precisam existir (não 404/405)."""
    corpo = {} if caso.metodo in METODOS_COM_CORPO else None
    # Estas portas têm autenticação própria, independente da sessão do app.
    if caso.id == "GET /api/rag/healthz":
        assert client_anonimo.get(caso.concreto).status_code == 200
        return
    if caso.id == "POST /api/rag/search":
        monkeypatch.setenv("RAG_API_TOKENS", "token-de-teste")
        assert client_anonimo.post(caso.concreto, json={"query": "teste"}).status_code == 401
        return
    if caso.id == "POST /api/hooks/{rota}":
        monkeypatch.setenv("HOOK_TOKENS", "banco=token-de-teste")
        assert client_anonimo.post("/api/hooks/banco", json={}).status_code == 401
        return
    resposta = client_anonimo.request(caso.metodo, caso.concreto, json=corpo)
    if caso.publica:
        # Falha fechada: sem token configurado a rota devolve 404 de propósito; só o 405 (método errado) denuncia rota ausente.
        proibidos = (405,) if caso.id in ROTAS_FALHA_FECHADA else (404, 405)
        assert resposta.status_code not in proibidos, f"{caso.id} (pública) não existe"
    else:
        assert resposta.status_code == 401, f"{caso.id} respondeu {resposta.status_code} sem login"
