"""Enumeração das rotas HTTP do webapp para os testes de smoke.

Em vez de manter uma lista de rotas escrita à mão (que fica velha a cada endpoint novo), este módulo
lê as rotas direto do ``app`` do FastAPI. Assim, qualquer endpoint criado no futuro entra nos testes
sozinho, sem ninguém precisar lembrar de cadastrá-lo.

Usage:
    from tests.routers._rotas import CASOS, ROTAS_PUBLICAS
"""

import re
from dataclasses import dataclass

from fastapi.routing import APIRoute

from webapp.backend.main import app

# Rotas que o usuário acessa SEM estar logado (login, retorno do Google, token do app, webhook de push e
# o "estou vivo" do Docker). Todas as outras precisam responder 401 quando não há sessão.
ROTAS_PUBLICAS: frozenset[str] = frozenset({
    "GET /auth/login",
    "GET /auth/callback",
    "GET /auth/logout",
    "POST /auth/mobile",
    "POST /auth/mobile/refresh",
    "POST /auth/mobile/logout",
    "POST /api/push/action",
    "GET /api/healthz",
})

# Métodos que o navegador/Starlette adicionam sozinhos e que não são endpoints de verdade.
_METODOS_IGNORADOS = {"HEAD", "OPTIONS"}

# Métodos que normalmente levam um corpo JSON; mandamos ``{}`` neles para exercitar a validação.
METODOS_COM_CORPO = {"POST", "PUT", "PATCH"}


@dataclass(frozen=True)
class CasoRota:
    """Uma rota (método + caminho) pronta para ser chamada num teste.

    Attributes:
        metodo: Verbo HTTP em maiúsculas (GET, POST...).
        modelo: Caminho como foi declarado no código, ex.: ``/api/tasks/{task_id}``.
        concreto: Caminho com os parâmetros trocados por valores de mentira, ex.: ``/api/tasks/1``.
        rota: O objeto de rota do FastAPI (usado para checar se alguma outra rota "engole" esta).
    """

    metodo: str
    modelo: str
    concreto: str
    rota: APIRoute

    @property
    def id(self) -> str:
        """Identificador legível usado no nome do teste, ex.: ``GET /api/tasks/{task_id}``."""
        return f"{self.metodo} {self.modelo}"

    @property
    def publica(self) -> bool:
        """Dizer se a rota é aberta (não exige login)."""
        return self.id in ROTAS_PUBLICAS


def _preencher_parametros(modelo: str) -> str:
    """Trocar cada ``{parametro}`` do caminho por ``1`` (valor de mentira).

    Args:
        modelo: Caminho com parâmetros, ex.: ``/api/books/{book_id}/logs/{log_id}``.

    Returns:
        O mesmo caminho com todos os parâmetros trocados, ex.: ``/api/books/1/logs/1``.

    Example:
        >>> _preencher_parametros("/api/books/{book_id}/logs/{log_id}")
        '/api/books/1/logs/1'
    """
    return re.sub(r"\{[^}]+\}", "1", modelo)


def listar_casos() -> list[CasoRota]:
    """Listar todos os endpoints da API (rotas de ``/api`` e de ``/auth``), um caso por método.

    Returns:
        Lista de ``CasoRota`` ordenada por caminho e método, para a ordem dos testes ser estável.
    """
    casos: list[CasoRota] = []
    for rota in app.routes:
        # Só interessam as rotas de API; arquivos estáticos e a documentação ficam de fora.
        if not isinstance(rota, APIRoute):
            continue
        if not (rota.path.startswith("/api") or rota.path.startswith("/auth")):
            continue
        for metodo in sorted(rota.methods - _METODOS_IGNORADOS):
            casos.append(CasoRota(metodo, rota.path, _preencher_parametros(rota.path), rota))
    return sorted(casos, key=lambda c: (c.modelo, c.metodo))


# Calculado uma vez, na importação, porque o pytest precisa da lista para montar os testes.
CASOS: list[CasoRota] = listar_casos()
