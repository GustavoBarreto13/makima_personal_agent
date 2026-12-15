"""Cache em memória das programações — evita bater na API toda hora no mesmo dia.

Fica só na memória do processo (some quando o container reinicia, e tudo bem: é só um atalho).

Usage:
    from agents.akane.showtimes.cache import CacheProgramacao
    cache = CacheProgramacao(ttl_segundos=1800)
    cache.guardar(("ingresso", "409", "2026-12-15"), sessoes)
    cache.obter(("ingresso", "409", "2026-12-15"))  # → sessoes, ou None se venceu
"""

import threading  # Trava: duas buscas ao mesmo tempo não podem corromper o dicionário
import time       # Relógio para saber se a entrada venceu
from typing import Callable

from agents.akane.showtimes.models import Sessao

# Quanto tempo uma programação vale (30 min): programação de cinema muda pouco ao longo do dia.
TTL_PADRAO = 30 * 60


class CacheProgramacao:
    """Cache simples com validade (TTL = "time to live", tempo de vida da entrada).

    Attributes:
        ttl_segundos: Quantos segundos uma entrada continua valendo.
    """

    def __init__(self, ttl_segundos: int = TTL_PADRAO, relogio: Callable[[], float] = time.monotonic):
        """Criar o cache.

        Args:
            ttl_segundos: Validade das entradas.
            relogio: Função que devolve "agora" em segundos (trocável nos testes).
        """
        self.ttl_segundos = ttl_segundos
        self._relogio = relogio
        self._dados: dict[tuple, tuple[float, list[Sessao]]] = {}
        self._trava = threading.Lock()

    def obter(self, chave: tuple) -> list[Sessao] | None:
        """Buscar uma entrada ainda válida.

        Returns:
            As sessões guardadas, ou None se não existe ou já venceu.
        """
        with self._trava:
            item = self._dados.get(chave)
            if not item:
                return None
            quando, sessoes = item
            if self._relogio() - quando > self.ttl_segundos:
                del self._dados[chave]  # venceu: limpa para não acumular lixo
                return None
            return list(sessoes)

    def guardar(self, chave: tuple, sessoes: list[Sessao]) -> None:
        """Guardar (ou renovar) uma entrada."""
        with self._trava:
            self._dados[chave] = (self._relogio(), list(sessoes))

    def limpar(self) -> None:
        """Esquecer tudo (usado nos testes e quando o usuário pede dados frescos)."""
        with self._trava:
            self._dados.clear()

    def achar_sessao(self, sessao_ref: str) -> Sessao | None:
        """Procurar, entre as entradas válidas, a sessão com esse `sessao_ref`.

        Usado pelo `agendar_sessao`: o chat só guarda o id curto devolvido na busca.
        """
        with self._trava:
            agora = self._relogio()
            for quando, sessoes in self._dados.values():
                if agora - quando > self.ttl_segundos:
                    continue
                for s in sessoes:
                    if s.sessao_ref == sessao_ref:
                        return s
        return None


# Cache único do processo, compartilhado por todas as buscas.
CACHE = CacheProgramacao()
