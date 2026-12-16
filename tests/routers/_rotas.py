"""Enumeração das rotas HTTP do webapp para os testes de smoke.

Em vez de manter uma lista de rotas escrita à mão (que fica velha a cada endpoint novo), este módulo
lê as rotas direto do ``app`` do FastAPI. Assim, qualquer endpoint criado no futuro entra nos testes
sozinho, sem ninguém precisar lembrar de cadastrá-lo.

Usage:
    from tests.routers._rotas import CASOS, ROTAS_PUBLICAS
"""

import re
from dataclasses import dataclass
from typing import Iterator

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
    # RAG local (spec 085): a saúde é pública para o monitor; a busca tem a própria credencial (Bearer RAG_API_TOKENS, falha fechada).
    "GET /api/rag/healthz",
    "POST /api/rag/search",
    # Webhooks agênticos (spec 082): sem sessão; a credencial é o token da rota (X-Hook-Token).
    "POST /api/hooks/{rota}",
})

# Rotas públicas que respondem 404 de propósito quando a rota/credencial não está configurada (falha FECHADA):
# fingem não existir para quem não tem token. Para elas, 404 não significa "rota ausente".
ROTAS_FALHA_FECHADA: frozenset[str] = frozenset({
    "POST /api/hooks/{rota}",
    "POST /api/rag/search",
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


def achatar_rotas(rotas, prefixo: str = "") -> Iterator[tuple[str, APIRoute]]:
    """Percorrer as rotas do app devolvendo ``(caminho completo, rota)``, em qualquer versão do FastAPI.

    Nas versões mais antigas, ``include_router`` copia cada rota para ``app.routes`` já com o prefixo no
    caminho. Nas mais novas (0.16x), ``app.routes`` guarda um ``_IncludedRouter`` por router incluído, e o
    prefixo fica separado (``include_context.prefix``). Este helper entende os dois formatos, para os
    testes não dependerem da versão instalada (o CI instala sempre a mais recente).

    Args:
        rotas: Lista de rotas (``app.routes`` ou as de um router incluído).
        prefixo: Prefixo acumulado dos routers já atravessados.

    Yields:
        Pares ``(caminho completo, APIRoute)``.
    """
    for rota in rotas:
        if isinstance(rota, APIRoute):
            yield prefixo + rota.path, rota
        elif hasattr(rota, "original_router"):
            # Formato novo: o router incluído e o prefixo com que ele foi incluído.
            yield from achatar_rotas(rota.original_router.routes, prefixo + rota.include_context.prefix)


def listar_casos() -> list[CasoRota]:
    """Listar todos os endpoints da API (rotas de ``/api`` e de ``/auth``), um caso por método.

    Returns:
        Lista de ``CasoRota`` ordenada por caminho e método, para a ordem dos testes ser estável.
    """
    casos: list[CasoRota] = []
    for caminho, rota in achatar_rotas(app.routes):
        # Só interessam as rotas de API; arquivos estáticos e a documentação ficam de fora.
        if not (caminho.startswith("/api") or caminho.startswith("/auth")):
            continue
        for metodo in sorted(rota.methods - _METODOS_IGNORADOS):
            casos.append(CasoRota(metodo, caminho, _preencher_parametros(caminho), rota))
    return sorted(casos, key=lambda c: (c.modelo, c.metodo))


# Calculado uma vez, na importação, porque o pytest precisa da lista para montar os testes.
CASOS: list[CasoRota] = listar_casos()
