"""Regra única de "este episódio já saiu?" da Mai, em SQL.

O TMDB só é consultado de vez em quando, e a coluna `airing_status` guarda o que valia naquele dia. Um episódio gravado
como "agendado" continuava assim depois de estrear. Por isso ninguém lê a coluna direto: a resposta sai da data de
estreia, comparada com o dia de hoje em São Paulo. A coluna só vale quando o episódio não tem data.

Usage:
    from agents.mai.airing import aired_sql, airing_status_sql
    run_select(f"SELECT e.title FROM series_episodes e WHERE {aired_sql('e')}")
"""

from agents.kaguya.tz import SP_TODAY_SQL


def airing_status_sql(alias: str) -> str:
    """Montar o trecho SQL que calcula a situação de exibição de um episódio

    Args:
        alias: Apelido de `series_episodes` na consulta. Vem sempre do código, nunca de um pedido.

    Returns:
        Expressão SQL que vale 'lancado', 'agendado' ou NULL (sem data e sem situação gravada).

    Example:
        >>> airing_status_sql("e").startswith("CASE WHEN e.air_date IS NULL THEN e.airing_status")
        True
    """
    return (f"CASE WHEN {alias}.air_date IS NULL THEN {alias}.airing_status "
            f"WHEN {alias}.air_date <= {SP_TODAY_SQL} THEN 'lancado' ELSE 'agendado' END")


def aired_sql(alias: str) -> str:
    """Montar a condição SQL "este episódio já saiu"

    Sem data e sem situação gravada conta como lançado, para não travar a marcação de séries antigas mal catalogadas.

    Args:
        alias: Apelido de `series_episodes` na consulta.

    Returns:
        Condição SQL pronta para o WHERE.

    Example:
        >>> aired_sql("e").endswith("IS DISTINCT FROM 'agendado')")
        True
    """
    return f"(({airing_status_sql(alias)}) IS DISTINCT FROM 'agendado')"
