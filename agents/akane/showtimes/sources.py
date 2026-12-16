"""Interface das fontes de programação + registro.

Hoje só a Ingresso.com está ligada. Para cinemas que ela não cobre, a ideia é plugar outra fonte
(SerpApi ou scraping com Playwright) criando uma classe com o mesmo formato e registrando aqui.

Usage:
    from agents.akane.showtimes.sources import get_source
    get_source("ingresso").buscar({"external_id": "409", "name": "Cinemark Eldorado", "city_id": "1"}, "2026-12-15")
"""

from typing import Protocol

from agents.akane.showtimes.models import Sessao


class FonteIndisponivel(Exception):
    """A fonte não respondeu direito (rede, timeout, erro do servidor ou formato inesperado)."""


# Protocol = contrato por "forma": qualquer classe com `nome` e `buscar` serve como fonte, sem herdar de nada.
class ShowtimeSource(Protocol):
    """O que toda fonte de programação precisa oferecer."""

    nome: str

    def buscar(self, cinema: dict, data: str) -> list[Sessao]:
        """Buscar as sessões de UM cinema numa data.

        Args:
            cinema: Linha de `akane_cinemas` (`external_id`, `name`, `city_id`…).
            data: `AAAA-MM-DD`.

        Raises:
            FonteIndisponivel: Quando não deu para obter/entender a resposta.
        """
        ...


class SerpApiSource:
    """Fonte reservada para cinemas fora da Ingresso.com (SerpApi, `engine=google`, showtimes).

    Desligada de propósito: só existe para marcar o lugar da interface. Ligar exige uma chave
    `SERPAPI_KEY` e implementar `buscar`.
    """

    # Marcador de lugar: está no registro para o nome ser reconhecido, mas qualquer uso falha de forma clara.
    nome = "serpapi"

    def buscar(self, cinema: dict, data: str) -> list[Sessao]:
        """Não implementada ainda."""
        raise FonteIndisponivel("Fonte SerpApi ainda não está habilitada.")


def _registro() -> dict[str, ShowtimeSource]:
    """Montar o registro de fontes (import tardio evita ciclo com `ingresso`)."""
    # Import aqui dentro porque `ingresso` importa este módulo (FonteIndisponivel); no topo daria import circular.
    from agents.akane.showtimes.ingresso import IngressoSource

    return {"ingresso": IngressoSource(), "serpapi": SerpApiSource()}


def get_source(nome: str) -> ShowtimeSource:
    """Obter a fonte pelo nome.

    Raises:
        FonteIndisponivel: Se o nome não for uma fonte conhecida.
    """
    # Monta o registro a cada chamada: é barato (objetos sem estado) e evita estado global.
    fontes = _registro()
    if nome not in fontes:
        raise FonteIndisponivel(f"Fonte desconhecida: {nome}")
    return fontes[nome]
