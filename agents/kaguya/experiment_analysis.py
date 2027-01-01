"""Motor puro da análise do experimento (spec 113): o que os registros mostram, sem IA.

Conta o que foi feito, separa as sensações e as anotações e, só quando há registros suficientes, aponta
uma diferença clara para a pessoa observar. Nunca diz que uma coisa causou a outra.

Usage:
    from agents.kaguya import experiment_analysis as EA
    EA.analyze(logs, cadence="daily", done=7, expected=10)
"""

from statistics import mean
from typing import Optional

# Com menos que isso, qualquer diferença pode ser acaso.
MIN_RECORDS = 6
MIN_PER_GROUP = 2
# O tamanho mínimo para a diferença ser chamada de "clara".
MIN_FEELING_GAP = 1.0   # 1 ponto na sensação média (escala de 1 a 5)
MIN_DONE_GAP = 0.4      # 40 pontos percentuais no "fiz"


def _compare(groups: tuple[list, list], value) -> Optional[tuple[float, dict, dict]]:
    """Comparar a média de dois grupos de registros; ``None`` se algum tiver poucos."""
    if any(len(g) < MIN_PER_GROUP for g in groups):
        return None
    sides = [{"avg": round(mean(value(l) for l in g), 2), "dates": [l["period_date"].isoformat() for l in g]} for g in groups]
    return abs(sides[0]["avg"] - sides[1]["avg"]), sides[0], sides[1]


def _pattern(logs: list[dict], cadence: str) -> Optional[dict]:
    """Achar a diferença mais clara entre dois grupos de registros (ou ``None``)."""
    best, best_strength = None, 0.0
    # Duas coisas para olhar: como se sentiu e se fez.
    for name, rows, value, gap in (
        ("feeling", [l for l in logs if l.get("feeling") is not None], lambda l: l["feeling"], MIN_FEELING_GAP),
        ("done", logs, lambda l: 1.0 if l["done"] else 0.0, MIN_DONE_GAP),
    ):
        if len(rows) < MIN_RECORDS:
            continue
        half = len(rows) // 2
        splits = {"halves": (rows[:half], rows[half:])}
        # Fim de semana só faz sentido quando o registro é por dia.
        if cadence == "daily":
            weekend = [l for l in rows if l["period_date"].weekday() >= 5]
            splits["weekend"] = (weekend, [l for l in rows if l["period_date"].weekday() < 5])
        for split, groups in splits.items():
            found = _compare(groups, value)
            if found is None or found[0] < gap:
                continue
            # A força compara medidas diferentes: quantas vezes a diferença passa do mínimo.
            strength = found[0] / gap
            if strength > best_strength:
                best, best_strength = {"kind": f"{split}_{name}", "a": found[1], "b": found[2]}, strength
    return best


def analyze(logs: list[dict], *, cadence: str, done: int, expected: int) -> dict:
    """Montar a análise de um experimento a partir dos registros.

    Args:
        logs: Registros ``{"period_date": date, "done", "feeling", "note", "auto_logged"}``.
        cadence: ``"daily"`` ou ``"weekly"``.
        done: Quantas vezes foi feito (mesma conta da tela de acompanhamento).
        expected: Quantos períodos valeram, já sem pausas.

    Returns:
        ``{"done", "expected", "enough", "feelings", "notes", "pattern"}``.
    """
    ordered = sorted(logs, key=lambda l: l["period_date"])
    # Período fechado sozinho pela Makima não é algo que a pessoa contou: não serve para achar padrão.
    told = [l for l in ordered if not l.get("auto_logged")]
    iso = lambda l: l["period_date"].isoformat()  # noqa: E731 — atalho local só para a data em texto
    return {
        "done": done,
        "expected": max(expected, done),
        "enough": len(told) >= MIN_RECORDS,
        "feelings": [{"date": iso(l), "value": l["feeling"]} for l in ordered if l.get("feeling") is not None],
        "notes": [{"date": iso(l), "text": l["note"]} for l in ordered if (l.get("note") or "").strip()],
        "pattern": _pattern(told, cadence),
    }
