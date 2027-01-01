"""Regra única de saúde das metas e experimentos (spec 113).

Dado de saúde não sai da Makima. Toda porta para fora (IA, chat do Hermes, resumo da manhã) pergunta aqui.
Há três respostas: é saúde, não é, ou ainda não sabemos. Quem envia algo sozinho trata "não sabemos" como saúde.

Usage:
    from agents.kaguya.goal_health import health_state
    health_state("carreira", None)  # → False
"""

from typing import Optional

HEALTH_AREA = "saude"


def health_state(value_area: Optional[str], about_health: Optional[bool]) -> Optional[bool]:
    """Dizer se um item é sobre saúde.

    Args:
        value_area: Área de valor ligada (ou ``None``).
        about_health: Resposta da pessoa a "é sobre saúde?" (``None`` = não perguntado).

    Returns:
        ``True`` (é saúde), ``False`` (não é) ou ``None`` (ainda não sabemos).

    Example:
        >>> health_state("saude", False)
        True
        >>> health_state(None, None) is None
        True
    """
    # A área de saúde e a resposta "sim" vencem qualquer outra informação.
    if value_area == HEALTH_AREA or about_health:
        return True
    # Outra área escolhida, ou a resposta "não", já esclarece.
    if value_area or about_health is False:
        return False
    return None
