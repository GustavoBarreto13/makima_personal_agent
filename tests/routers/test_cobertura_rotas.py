"""Trava de cobertura: nenhum endpoint do webapp pode ficar fora dos testes de smoke.

Os testes de ``test_smoke_rotas.py`` são gerados a partir de ``tests.routers._rotas.CASOS``. Este arquivo
confere que essa lista não deixou nada para trás (um tipo de rota novo, um router que ninguém registrou
nos testes, uma rota pública esquecida na lista de exceções).

Como rodar:
    pytest tests/routers/test_cobertura_rotas.py -v
"""

from fastapi.routing import APIRoute

from webapp.backend.main import app

from tests.routers._rotas import CASOS, ROTAS_PUBLICAS

# Prefixos que contam como "API do webapp". Rotas fora disso (arquivos estáticos, documentação
# automática do FastAPI) não são endpoints do produto.
_PREFIXOS_API = ("/api", "/auth")


def test_todo_endpoint_da_api_esta_na_lista_de_casos():
    """Cada rota de ``/api`` e ``/auth`` registrada no app precisa gerar pelo menos um caso de teste."""
    # Todas as combinações método + caminho que o app realmente atende.
    reais = {
        f"{metodo} {rota.path}"
        for rota in app.routes
        if isinstance(rota, APIRoute) and rota.path.startswith(_PREFIXOS_API)
        for metodo in rota.methods - {"HEAD", "OPTIONS"}
    }
    cobertas = {caso.id for caso in CASOS}
    faltando = sorted(reais - cobertas)
    assert not faltando, f"endpoints sem teste de smoke: {faltando}"


def test_nenhum_caso_duplicado():
    """Dois casos com o mesmo método + caminho indicam rota declarada duas vezes (a segunda nunca roda)."""
    ids = [caso.id for caso in CASOS]
    repetidos = sorted({i for i in ids if ids.count(i) > 1})
    assert not repetidos, f"rotas declaradas em duplicidade: {repetidos}"


def test_rotas_publicas_declaradas_existem():
    """Toda rota listada como pública precisa existir; senão a lista de exceções ficou velha."""
    ids = {caso.id for caso in CASOS}
    inexistentes = sorted(ROTAS_PUBLICAS - ids)
    assert not inexistentes, f"rotas públicas que não existem mais: {inexistentes}"


def test_quantidade_minima_de_endpoints():
    """Detectar o caso em que a enumeração quebra e a lista vem vazia (todos os testes sumiriam em silêncio)."""
    # Em dez/2026 eram 552 endpoints; o piso evita que um bug na enumeração "passe" com zero casos.
    assert len(CASOS) >= 500, f"só {len(CASOS)} casos de rota; a enumeração parece quebrada"
