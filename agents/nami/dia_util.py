"""Dia útil do mês: em que data cai "o quinto dia útil".

Conta de segunda a sábado, como na regra do prazo do salário (decisão do Gustavo em 31/12/2026). Ficam de fora o domingo,
os feriados nacionais, a segunda e a terça de Carnaval e o Corpus Christi. Feriado só da cidade ou do estado não entra: a
Makima não tem essa lista.

O sábado conta, mas o banco não abre nele. Se o dia procurado cair num sábado, vale o último dia de banco antes dele, que é
quando o dinheiro costuma entrar.

Só faz contas: não usa banco de dados, internet nem o relógio.

Usage:
    >>> from agents.nami.dia_util import dia_util_do_mes
    >>> dia_util_do_mes(2027, 1, 5).isoformat()
    '2027-01-07'
"""

from __future__ import annotations

from datetime import date, timedelta
from functools import lru_cache

# Até qual dia útil dá para escolher. Todo mês tem bem mais que 15, então a data sempre existe.
MAXIMO = 15

# Feriados nacionais que caem sempre na mesma data, como (mês, dia).
_FIXOS = ((1, 1), (4, 21), (5, 1), (9, 7), (10, 12), (11, 2), (11, 15), (11, 20), (12, 25))


def _pascoa(ano: int) -> date:
    """Calcular o domingo de Páscoa pela conta clássica do calendário (algoritmo de Meeus)"""
    a, b, c = ano % 19, ano // 100, ano % 100
    d = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    e = (32 + 2 * (b % 4) + 2 * (c // 4) - d - c % 4) % 7
    f = d + e - 7 * ((a + 11 * d + 22 * e) // 451) + 114
    return date(ano, f // 31, f % 31 + 1)


@lru_cache(maxsize=16)
def dias_sem_banco(ano: int) -> frozenset[date]:
    """Listar os dias do ano em que o banco não abre, além dos fins de semana

    Args:
        ano: Ano com quatro algarismos.

    Returns:
        As datas fixas e as que mudam com a Páscoa: Carnaval, Sexta-feira Santa e Corpus Christi.
    """
    pascoa = _pascoa(ano)
    moveis = (pascoa + timedelta(days=n) for n in (-48, -47, -2, 60))
    return frozenset([*(date(ano, mes, dia) for mes, dia in _FIXOS), *moveis])


def dia_util_do_mes(ano: int, mes: int, n: int) -> date:
    """Achar a data do n-ésimo dia útil de um mês, contando o sábado

    A data devolvida é sempre um dia em que o banco abre, e sempre do mesmo mês.

    Args:
        ano: Ano com quatro algarismos.
        mes: Mês, de 1 a 12.
        n: Qual dia útil, de 1 a 15 (5 = quinto dia útil).

    Raises:
        ValueError: Quando `n` está fora de 1 a 15.

    Example:
        >>> dia_util_do_mes(2027, 2, 5).isoformat()
        '2027-02-05'
        >>> dia_util_do_mes(2026, 9, 5).isoformat()  # o quinto é o sábado, dia 5: vale a sexta
        '2026-09-04'
    """
    if not 1 <= n <= MAXIMO:
        raise ValueError(f"O dia útil precisa ser entre 1 e {MAXIMO}.")
    fechados = dias_sem_banco(ano)
    dia, faltam, ultimo_com_banco = date(ano, mes, 1), n, None
    while True:
        # weekday() vai de 0 (segunda) a 6 (domingo); 5 é o sábado, que conta mas não tem banco.
        if dia.weekday() < 6 and dia not in fechados:
            faltam -= 1
            if dia.weekday() < 5:
                ultimo_com_banco = dia
            # Mês que começa no sábado ainda não teve dia de banco: aí vale o primeiro que vier.
            if faltam <= 0 and ultimo_com_banco:
                return ultimo_com_banco
        dia += timedelta(days=1)


def proximo_dia_util(n: int, hoje: date) -> date:
    """Achar a próxima vez em que o n-ésimo dia útil chega, contando hoje

    Args:
        n: Qual dia útil, de 1 a 15.
        hoje: Data de referência.

    Example:
        >>> proximo_dia_util(5, date(2027, 1, 9)).isoformat()
        '2027-02-05'
    """
    deste = dia_util_do_mes(hoje.year, hoje.month, n)
    if deste >= hoje:
        return deste
    # O dia 1 mais 32 dias sempre cai no mês seguinte.
    seguinte = hoje.replace(day=1) + timedelta(days=32)
    return dia_util_do_mes(seguinte.year, seguinte.month, n)
