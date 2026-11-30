"""Fixtures dos testes de smoke de endpoints.

Garante três coisas em TODO teste desta pasta:
  1. nenhuma conexão real com banco de dados (``psycopg2.connect`` vira um dublê);
  2. nenhuma chamada real ao Google Calendar nem à internet;
  3. a "pegadinha" do ``dependency_overrides`` global: outros arquivos de teste gravam o login falso
     direto no ``app`` na importação. Aqui o estado é salvo e restaurado a cada teste, para um arquivo
     não estragar o outro.
"""

import contextlib
import sys
import threading
import types
import typing
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from webapp.backend.deps import require_user
from webapp.backend.main import app

# Usuário falso que "está logado" nos testes.
USUARIO_FALSO = {"email": "teste@example.com", "name": "Teste"}


@pytest.fixture(autouse=True)
def _sem_efeitos_externos(monkeypatch):
    """Bloquear banco, Google e internet durante o teste (roda sozinha em todo teste da pasta).

    O smoke só quer saber se a rota existe, exige login e chama o código certo. Se alguma rota
    tentasse falar com o banco de verdade, o teste seria lento e dependeria de infraestrutura; aqui
    ela recebe dublês que aceitam qualquer chamada.
    """
    # Algumas rotas respondem 500 de propósito quando falta configuração (ex.: o usuário do Letterboxd).
    # Definimos valores de mentira para o smoke testar o caminho normal, não o de "falta configuração".
    monkeypatch.setenv("LETTERBOXD_USERNAME", "usuario_de_teste")
    monkeypatch.setenv("DATABASE_URL", "postgresql://teste:teste@127.0.0.1:1/teste")
    with contextlib.ExitStack() as pilha:
        # Banco: qualquer rota que abra conexão por conta própria recebe uma conexão de mentira.
        pilha.enter_context(patch("psycopg2.connect", return_value=MagicMock()))
        # Google Calendar: o cliente é montado por ``build`` e autenticado por ``Credentials``.
        gcal = sys.modules.get("agents.kaguya.gcal")
        if gcal is not None:
            pilha.enter_context(patch.object(gcal, "build", MagicMock()))
            pilha.enter_context(patch.object(gcal, "Credentials", MagicMock()))
            # Outros testes podem ter deixado credenciais e um cliente já montados em cache dentro do
            # módulo; sem trocar também esses dois, a rota usaria as credenciais antigas (e tentaria renová-las).
            pilha.enter_context(patch.object(gcal, "_cached_creds", MagicMock(valid=True)))
            cliente_falso = threading.local()
            cliente_falso.service = MagicMock()
            pilha.enter_context(patch.object(gcal, "_local", cliente_falso))
        yield


@pytest.fixture
def client_logado():
    """Devolver um cliente HTTP já "logado" (login falso), restaurando o estado global no fim."""
    antes = dict(app.dependency_overrides)
    app.dependency_overrides[require_user] = lambda: USUARIO_FALSO
    # raise_server_exceptions=True deixa o erro interno do handler subir até o teste, que decide se
    # ele é aceitável (dado falso do mock) ou um defeito de verdade.
    try:
        yield TestClient(app, raise_server_exceptions=True, follow_redirects=False)
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(antes)


@pytest.fixture
def client_anonimo():
    """Devolver um cliente HTTP SEM login (remove o login falso durante o teste)."""
    antes = dict(app.dependency_overrides)
    app.dependency_overrides.pop(require_user, None)
    try:
        yield TestClient(app, raise_server_exceptions=False, follow_redirects=False)
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(antes)


def valor_falso_para(rota) -> typing.Any:
    """Escolher o que as funções dos agentes "devolvem" para esta rota.

    Rotas que declaram ``response_model`` de lista precisam receber uma lista; as demais recebem um
    dicionário de sucesso. Isso evita falso alarme de validação de resposta nos testes.

    Args:
        rota: Objeto ``APIRoute`` do FastAPI.

    Returns:
        ``[]`` quando a rota responde uma lista, senão ``{"status": "ok"}``.
    """
    modelo = getattr(rota, "response_model", None)
    origem = typing.get_origin(modelo) or modelo
    return [] if origem in (list, set, tuple) else {"status": "ok"}


@contextlib.contextmanager
def agentes_falsos(modulo_do_router: str, valor: typing.Any):
    """Trocar, dentro do módulo do router, toda função vinda de ``agents.*`` por um dublê.

    Os routers fazem ``from agents.x.tools import funcao``; por isso o dublê precisa ser colocado no
    módulo do router (onde o nome foi importado), e não no módulo original.

    Args:
        modulo_do_router: Nome completo do módulo, ex.: ``webapp.backend.routers.tasks``.
        valor: O que cada função falsa devolve.

    Yields:
        Nada; dentro do bloco ``with`` as funções já estão trocadas.
    """
    modulo = sys.modules[modulo_do_router]
    falso = lambda *a, _v=valor, **k: _v  # noqa: E731 — dublê: aceita qualquer argumento e devolve o valor fixo
    with contextlib.ExitStack() as pilha:
        for nome, objeto in list(vars(modulo).items()):
            if isinstance(objeto, types.ModuleType) and objeto.__name__.startswith("agents."):
                # Caso ``from agents.journal import values as journal_values``: o router usa
                # ``journal_values.get_current()``, então as funções a trocar estão DENTRO do módulo importado.
                for sub_nome, sub_obj in list(vars(objeto).items()):
                    if callable(sub_obj) and not isinstance(sub_obj, type) and getattr(sub_obj, "__module__", None) == objeto.__name__:
                        pilha.enter_context(patch.object(objeto, sub_nome, falso))
            elif callable(objeto) and not isinstance(objeto, type) and getattr(objeto, "__module__", "").startswith("agents."):
                # Caso ``from agents.x.tools import funcao``: troca o nome dentro do próprio router.
                pilha.enter_context(patch.object(modulo, nome, falso))
        yield
