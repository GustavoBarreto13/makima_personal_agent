"""Filtros PUROS das sessões — sem rede e sem banco, por isso fáceis de testar.

Usage:
    from agents.akane.showtimes.filters import filtrar
    filtrar(sessoes, filme="duna", hora_minima="18:00", agora=datetime.now(TZ))
"""

import re
from datetime import datetime

from agents.akane.showtimes.models import Sessao
from agents.akane.showtimes.text import normalizar

_HORA_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


def validar_hora(hora: str | None) -> str | None:
    """Validar um horário `HH:MM` (aceita também `H:MM`).

    Args:
        hora: Texto do horário, ou None.

    Returns:
        O horário no formato `HH:MM`, ou None se não veio nada.

    Raises:
        ValueError: Quando o texto não é um horário válido.

    Example:
        >>> validar_hora("9:30")
        '09:30'
    """
    if not hora:
        return None
    texto = hora.strip()
    if re.match(r"^\d:[0-5]\d$", texto):
        texto = "0" + texto
    if not _HORA_RE.match(texto):
        raise ValueError(f"Horário inválido: {hora!r}. Use HH:MM (ex.: 18:30).")
    return texto


def filme_casa(sessao: Sessao, consulta: str) -> bool:
    """Dizer se o título (local ou original) da sessão contém o que foi pedido.

    Example:
        >>> s = Sessao("C", "1", "Duna: Parte Dois", "Dune: Part Two", 2024, "2026-12-15", "20:00", "S1", "", "")
        >>> filme_casa(s, "DÚNA"), filme_casa(s, "dune"), filme_casa(s, "batman")
        (True, True, False)
    """
    alvo = normalizar(consulta)
    if not alvo:
        return True
    return alvo in normalizar(sessao.filme) or alvo in normalizar(sessao.filme_original)


def filtrar(
    sessoes: list[Sessao],
    *,
    filme: str | None = None,
    hora_minima: str | None = None,
    agora: datetime | None = None,
) -> list[Sessao]:
    """Filtrar e ordenar sessões.

    Args:
        sessoes: Sessões de qualquer fonte.
        filme: Trecho do título (sem acento/caixa); vazio = todos os filmes.
        hora_minima: `HH:MM`; só sessões nesse horário ou depois.
        agora: Instante atual no fuso do usuário. Se informado, esconde sessões que já começaram
            (só vale para a data de hoje; datas futuras nunca são cortadas).

    Returns:
        Sessões que passam em todos os filtros, ordenadas por data, horário e cinema.

    Raises:
        ValueError: Se `hora_minima` for inválida.
    """
    minima = validar_hora(hora_minima)
    hoje = agora.strftime("%Y-%m-%d") if agora else None
    hora_agora = agora.strftime("%H:%M") if agora else None

    resultado = []
    for s in sessoes:
        if filme and not filme_casa(s, filme):
            continue
        if minima and s.horario < minima:
            continue
        # Sessão de hoje que já começou não serve mais (comparar "HH:MM" como texto funciona
        # porque o formato é sempre com zero à esquerda).
        if hoje and s.data == hoje and hora_agora and s.horario < hora_agora:
            continue
        resultado.append(s)
    return sorted(resultado, key=lambda s: (s.data, s.horario, s.cinema, s.sala))
