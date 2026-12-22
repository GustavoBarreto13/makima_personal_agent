"""Otimizador dos pesos FSRS-6 e simulador de carga diária por preset (spec 089, T053).

"Calibrar" é ajustar os 21 pesos ao histórico real de revisões. "Simular" é sortear (Monte Carlo) o
futuro dos cards para estimar quantas revisões por dia cada retenção desejada custaria. Tudo em Python
puro (sem numpy/torch), com teto de tempo/volume e um cálculo pesado por vez, para não travar o site.
Calibrar só **propõe**; gravar exige aprovação e devolve ``revision_id`` para o Desfazer de preset.

Usage:
    >>> from agents.kurisu.cards import optimizer
    >>> optimizer.optimize_preset(1)  # doctest: +SKIP
"""

from __future__ import annotations

import math
import random
import statistics
import threading
import time
from datetime import datetime, timezone
from typing import Any, Sequence

import psycopg2.extras

from agents.kurisu.cards import fsrs
from agents.kurisu.cards import scheduler as sch
from agents.kurisu.cards import tools

MIN_REVIEWS = 400
DEFAULT_RETENTIONS = (0.80, 0.85, 0.90, 0.95)
MAX_REVIEWS = 30_000      # acima disso ficam os cards revisados mais recentemente
MAX_SIM_CARDS = 5_000     # acima disso simula uma amostra e multiplica o resultado
TIME_BUDGET = 20.0        # segundos de cálculo por calibração
SIM_TIME_BUDGET = 10.0    # segundos de cálculo por simulação, somando todas as retenções
MAX_SIM_EVENTS = 200_000  # revisões previstas por simulação; acima disso a amostra encolhe
_BATCH = 1_000            # revisões por passo do ajuste
_GAMMA = 1.0              # força que puxa os pesos para o padrão quando há pouco dado
_BUSY = threading.Lock()  # um cálculo pesado por vez no processo

History = Sequence[tuple[int, float]]  # [(nota 1-4, dias desde a resposta anterior), ...]

# "Passo natural" de cada peso: o otimizador mede a distância ao padrão nessa unidade.
_SIGMA = tuple(max(abs(w), 0.1) * 0.5 for w in fsrs.DEFAULT_FSRS6_WEIGHTS)


# ── calibração ───────────────────────────────────────────────────────────────────────────────────────────────

def _loss_sum(w: Sequence[float], histories: Sequence[History]) -> tuple[float, int]:
    """Somar a log-loss das revisões de outro dia. Cópia enxuta de ``fsrs.step_memory`` (muito mais rápida)."""
    exp, log = math.exp, math.log
    decay = -w[20]
    factor = 0.9 ** (1.0 / decay) - 1.0
    easy_target = w[4] - exp(w[5] * 3) + 1.0
    total, count = 0.0, 0
    for history in histories:
        first = history[0][0]
        s = max(0.01, w[first - 1])
        d = min(10.0, max(1.0, w[4] - exp(w[5] * (first - 1)) + 1.0))
        for index in range(1, len(history)):
            g, t = history[index]
            if t < 1.0:
                inc = exp(w[17] * (g - 3 + w[18])) * s ** (-w[19])
                if g >= 2 and inc < 1.0:
                    inc = 1.0
                new_s = s * inc
            else:
                r = (1.0 + factor * (t / s)) ** decay
                p = 1e-6 if r < 1e-6 else (1.0 - 1e-6 if r > 1.0 - 1e-6 else r)
                total -= log(p) if g > 1 else log(1.0 - p)
                count += 1
                if g == 1:
                    forgot = w[11] * d ** (-w[12]) * ((s + 1.0) ** w[13] - 1.0) * exp(w[14] * (1.0 - r))
                    new_s = min(forgot, s / exp(w[17] * w[18]), s)
                else:
                    gain = exp(w[8]) * (11.0 - d) * s ** (-w[9]) * (exp(w[10] * (1.0 - r)) - 1.0)
                    if g == 2:
                        gain *= w[15]
                    elif g == 4:
                        gain *= w[16]
                    new_s = s * (gain + 1.0)
            damped = d + (-w[6] * (g - 3)) * ((10.0 - d) / 9.0)
            d = min(10.0, max(1.0, w[7] * easy_target + (1.0 - w[7]) * damped))
            s = new_s if new_s > 0.01 else 0.01
    return total, count


def log_loss(weights: Sequence[float], histories: Sequence[History]) -> float:
    """Erro médio das previsões de "vou lembrar?" (quanto menor, melhor).

    Args:
        weights: Os 21 pesos FSRS-6.
        histories: Um histórico ``[(nota, dias), ...]`` por card, começando no primeiro estudo.

    Returns:
        Log-loss média das revisões feitas em outro dia; ``0.0`` se não houver nenhuma.
    """
    total, count = _loss_sum(list(weights), histories)
    return total / count if count else 0.0


def _clip(weights: Sequence[float]) -> list[float]:
    """Manter cada peso dentro de ``fsrs.WEIGHT_BOUNDS``."""
    return [min(high, max(low, w)) for w, (low, high) in zip(weights, fsrs.WEIGHT_BOUNDS)]


def _penalty(weights: Sequence[float]) -> float:
    """Distância (ao quadrado) até os pesos padrão."""
    return sum(((w - d) / s) ** 2 for w, d, s in zip(weights, fsrs.DEFAULT_FSRS6_WEIGHTS, _SIGMA))


def fit(histories: Sequence[History], current: Sequence[float], time_budget: float = TIME_BUDGET,
        max_steps: int = 400) -> dict:
    """Ajustar os pesos ao histórico (descida de gradiente Adam com derivada numérica).

    Args:
        histories: Um histórico por card.
        current: Pesos em uso hoje no preset.
        time_budget: Teto de segundos; ao estourar, fica o melhor encontrado.
        max_steps: Teto de passos.

    Returns:
        ``{"weights", "loss_before", "loss_after", "improved"}``; sem melhora, ``weights`` é o atual.
    """
    deadline = time.monotonic() + time_budget
    current = [float(w) for w in current]
    _, total_count = _loss_sum(current, histories)

    def objective(w: Sequence[float]) -> float:
        return log_loss(w, histories) + _GAMMA * _penalty(w) / max(1, total_count)

    # Divide os cards em lotes: cada passo olha só um pedaço, por isso é rápido.
    order = list(range(len(histories)))
    random.Random(0).shuffle(order)
    batches: list[list[History]] = [[]]
    size = 0
    for index in order:
        if size >= _BATCH:
            batches.append([])
            size = 0
        batches[-1].append(histories[index])
        size += len(histories[index])

    start = min((current, list(fsrs.DEFAULT_FSRS6_WEIGHTS)), key=objective)
    w, best, best_score = list(start), list(start), objective(start)
    moment, velocity = [0.0] * 21, [0.0] * 21
    stale = 0
    for step in range(1, max_steps + 1):
        if time.monotonic() >= deadline or total_count == 0:
            break
        batch = batches[step % len(batches)]
        base, count = _loss_sum(w, batch)
        if not count:
            continue
        slopes = []
        for i in range(21):  # primeiro mede a inclinação de todos, no mesmo ponto; só depois anda
            h = _SIGMA[i] * 1e-3
            probe = list(w)
            probe[i] += h
            slope = (_loss_sum(probe, batch)[0] - base) / count / h * _SIGMA[i]
            slope += 2 * _GAMMA * (w[i] - fsrs.DEFAULT_FSRS6_WEIGHTS[i]) / _SIGMA[i] / total_count
            slopes.append(slope)
        for i, slope in enumerate(slopes):
            moment[i] = 0.9 * moment[i] + 0.1 * slope
            velocity[i] = 0.99 * velocity[i] + 0.01 * slope * slope
            adjusted = moment[i] / (1 - 0.9 ** step)
            w[i] -= 0.08 * _SIGMA[i] * adjusted / (math.sqrt(velocity[i] / (1 - 0.99 ** step)) + 1e-8)
        w = _clip(w)
        if step % 5 == 0:
            score = objective(w)
            if score < best_score - 1e-5:
                best, best_score, stale = list(w), score, 0
            else:
                stale += 1
                if stale >= 12:
                    break

    before = log_loss(current, histories)
    rounded = _clip([round(x, 4) for x in best])
    after = log_loss(rounded, histories)
    if after >= before - 1e-4:
        return {"weights": current, "loss_before": before, "loss_after": before, "improved": False}
    return {"weights": rounded, "loss_before": before, "loss_after": after, "improved": True}


# ── simulador de carga ───────────────────────────────────────────────────────────────────────────────────────

class SimulationTooSlow(Exception):
    """A simulação passou de ``SIM_TIME_BUDGET``; a mensagem já pode ser mostrada."""


def _simulate_one(cards: Sequence[dict], new_cards: int, w: Sequence[float], retention: float, days: int,
                  new_per_day: float, reviews_per_day: float, max_interval: int,
                  deadline: float) -> tuple[list[int], int, float]:
    """Simular uma retenção: devolve (cards por dia, erros, cards lembrados no fim)."""
    decay, factor = fsrs.forgetting_curve_constants(w)
    stretch = retention ** (1.0 / decay) - 1.0
    # Cada card vira [estabilidade, dificuldade, dia da última revisão, nº de sorteios].
    state = [[c["stability"], c["difficulty"], -c["elapsed"], 0] for c in cards]
    calendar: list[list[int]] = [[] for _ in range(days)]
    for index, card in enumerate(cards):
        if card["due_in"] < days:
            calendar[max(0, card["due_in"])].append(index)

    def schedule(index: int, day: int) -> None:
        interval = max(1, min(max_interval, int(state[index][0] / factor * stretch + 0.5)))
        if day + interval < days:
            calendar[day + interval].append(index)

    daily, lapses, backlog, introduced = [], 0, [], 0
    review_credit, new_credit = 0.0, 0.0
    for day in range(days):
        # Conferido a cada dia simulado: um dia tem no máximo MAX_SIM_CARDS revisões (poucos milissegundos).
        if time.monotonic() >= deadline:
            raise SimulationTooSlow(f"A simulação passou do limite de {SIM_TIME_BUDGET:.0f} s."
                                    " Escolha um horizonte menor ou menos retenções.")
        queue = backlog + calendar[day]
        review_credit = min(review_credit, 1.0) + reviews_per_day  # limite fracionado quando há amostragem
        limit = int(review_credit)
        today, backlog = queue[:limit], queue[limit:]
        review_credit -= len(today)
        for index in today:
            s, d, last, draws = state[index]
            elapsed = max(1.0, float(day - last))
            r = (1.0 + factor * (elapsed / s)) ** decay
            # Mesmo card e mesma vez sorteiam o mesmo número em qualquer retenção (comparação justa).
            if fsrs._mulberry32_unit(index * 10_007 + draws) < r:  # noqa: SLF001
                new_s = fsrs.next_recall_stability(d, s, r, 3, w)
                rating = 3
            else:
                new_s = fsrs.next_forget_stability(d, s, r, w)
                rating = 1
                lapses += 1
            state[index] = [new_s, fsrs.next_difficulty(d, rating, w), day, draws + 1]
            schedule(index, day)
        new_credit += new_per_day
        fresh = min(int(new_credit), new_cards - introduced)
        new_credit -= int(new_credit)
        for _ in range(max(0, fresh)):
            index = len(state)
            rating = 3 if fsrs._mulberry32_unit(index * 10_007) < 0.85 else 1  # noqa: SLF001
            lapses += rating == 1
            state.append([fsrs.initial_stability(rating, w), fsrs.initial_difficulty(rating, w), day, 1])
            introduced += 1
            schedule(index, day)
        daily.append(len(today) + max(0, fresh))
    memorized = sum((1.0 + factor * (max(0, days - last) / s)) ** decay for s, _, last, _ in state)
    return daily, lapses, memorized


def simulate_load(cards: Sequence[dict], new_cards: int, weights: Sequence[float], retentions: Sequence[float],
                  days: int, new_per_day: int, reviews_per_day: int, max_interval: int,
                  seconds_per_review: float) -> dict:
    """Estimar a carga diária para cada retenção desejada (Monte Carlo determinístico).

    Args:
        cards: Cards já estudados: ``{"stability", "difficulty", "elapsed", "due_in"}`` (em dias).
        new_cards: Quantos cards novos aguardam.
        weights: Pesos FSRS-6.
        retentions: Retenções a comparar.
        days: Horizonte em dias.
        new_per_day: Limite de novos por dia.
        reviews_per_day: Limite de revisões por dia (o que sobra fica para o dia seguinte).
        max_interval: Intervalo máximo em dias.
        seconds_per_review: Tempo médio de uma resposta.

    Returns:
        ``{"results": [...], "recommended_retention"}``; a recomendada é a de menor tempo por card lembrado.

    Raises:
        SimulationTooSlow: O cálculo não coube em ``SIM_TIME_BUDGET``.
    """
    total = len(cards) + new_cards
    # Intervalo máximo curto faz o mesmo card voltar muitas vezes: o volume previsto também limita a amostra.
    events = len(retentions) * days * min(total / max(1, max_interval), reviews_per_day)
    scale = max(1.0, total / MAX_SIM_CARDS, events / MAX_SIM_EVENTS)
    deadline = time.monotonic() + SIM_TIME_BUDGET
    if scale > 1.0:
        cards = random.Random(0).sample(list(cards), round(len(cards) / scale))
        new_cards = round(new_cards / scale)
    results = []
    for retention in retentions:
        daily, lapses, memorized = _simulate_one(cards, new_cards, list(weights), retention, days,
                                                 new_per_day / scale, reviews_per_day / scale, max_interval,
                                                 deadline)
        daily = [round(n * scale) for n in daily]
        reviews = sum(daily)
        minutes = (reviews + lapses * scale) * seconds_per_review / 60.0
        results.append({"retention": retention, "total_reviews": reviews, "avg_reviews_per_day": round(reviews / days, 1),
                        "avg_minutes_per_day": round(minutes / days, 1), "memorized": round(memorized * scale),
                        "minutes_per_memorized": round(minutes / (memorized * scale), 3) if reviews and memorized else None,
                        "daily": daily})
    costed = [r for r in results if r["minutes_per_memorized"] is not None]
    best = min(costed, key=lambda r: r["minutes_per_memorized"])["retention"] if costed else None
    return {"results": results, "recommended_retention": best}


# ── banco ────────────────────────────────────────────────────────────────────────────────────────────────────

# Card conta para o preset do baralho de origem (um baralho filtrado só o "empresta").
_HOME = "JOIN anki_decks d ON d.id = COALESCE(c.orig_deck_id, c.deck_id) WHERE d.preset_id = %s AND c.deleted_at IS NULL"


def _preset(cur: Any, preset_id: int) -> dict:
    """Ler o preset ou levantar ``not_found``."""
    cur.execute("SELECT * FROM anki_deck_presets WHERE id = %s", (preset_id,))
    row = cur.fetchone()
    if not row:
        raise tools._Fail("Preset não encontrado.", "not_found")  # noqa: SLF001
    return row


def _histories(cur: Any, preset_id: int, rollover: int) -> list[list[tuple[int, float]]]:
    """Montar o histórico de cada card do preset, do primeiro estudo em diante."""
    cur.execute(
        "SELECT r.card_id, r.rating, r.reviewed_at,"
        " r.state_before_json->'card' AS card_before,"
        " CASE WHEN r.state_before_json->>'logged_review' = 'true' AND r.review_type = 'manual'"
        " THEN 'review' ELSE r.review_type END AS review_type"
        f" FROM anki_revlog r JOIN anki_cards c ON c.id = r.card_id {_HOME} AND r.undone_at IS NULL"
        # Treino em baralho filtrado sem reagendar não mexeu na memória: fica de fora.
        " AND NOT (r.review_type = 'filtered' AND r.stability_before IS NOT DISTINCT FROM r.stability_after)"
        " ORDER BY r.card_id, r.reviewed_at, r.id", (preset_id,))
    histories: dict[int, list[tuple[int, float]]] = {}
    last_seen: dict[int, datetime] = {}
    for row in cur.fetchall():
        card, moment, kind = row["card_id"], row["reviewed_at"], row["review_type"]
        if kind == "manual":
            continue
        # Memória zerada antes da resposta (card novo ou "esquecido"): o passado não emenda com o que vem.
        before = row["card_before"]
        fresh = before is not None and before.get("reps") == 0 and before.get("stability") is None
        if fresh and kind != "learn":
            histories.pop(card, None)  # reagendado depois de esquecer: falta o primeiro estudo
        if kind == "learn" and (fresh or card not in histories
                                or (moment - last_seen[card]).total_seconds() > sch.DAY_SECONDS * 30):
            histories[card] = [(row["rating"], 0.0)]  # começo (ou recomeço, depois de um "esquecer")
        elif card in histories:
            real = max(0.0, (moment - last_seen[card]).total_seconds() / sch.DAY_SECONDS)
            same = sch.study_day(moment, rollover) == sch.study_day(last_seen[card], rollover)
            histories[card].append((row["rating"], min(real, 0.999999) if same else max(real, 1.0)))
        else:
            continue  # sem o primeiro estudo não dá para reconstruir a memória
        last_seen[card] = moment
    kept, size = [], 0
    for card in sorted(histories, key=last_seen.__getitem__, reverse=True):
        if size >= MAX_REVIEWS:
            break
        kept.append(histories[card])
        size += len(histories[card])
    return kept


def optimize_preset(preset_id: int) -> dict:
    """Calibrar os pesos de um preset e devolver a proposta, **sem gravar nada**.

    Args:
        preset_id: ID do preset.

    Returns:
        ``{"status": "ok", "ready": False, "reviews", "required"}`` quando falta histórico; senão também
        ``improved``, ``weights``, ``current_weights``, ``loss_before`` e ``loss_after``.
        ``conflict`` se já há um cálculo rodando.
    """
    if not _BUSY.acquire(blocking=False):
        return tools._err("Já há um cálculo em andamento. Tente de novo em instantes.", "conflict")  # noqa: SLF001
    try:
        with tools._cursor() as cur:  # noqa: SLF001
            preset = _preset(cur, preset_id)
            histories = _histories(cur, preset_id, tools._config(cur)["rollover_hour"])  # noqa: SLF001
        reviews = sum(len(h) for h in histories)
        base = {"status": "ok", "preset_id": preset_id, "reviews": reviews, "required": MIN_REVIEWS}
        if reviews < MIN_REVIEWS or not any(t >= 1 for h in histories for _, t in h):
            return {**base, "ready": False}
        current = list(preset["fsrs_weights"])
        return {**base, "ready": True, "current_weights": current, **fit(histories, current)}
    except tools._Fail as exc:  # noqa: SLF001
        return tools._err(exc.message, exc.status)  # noqa: SLF001
    finally:
        _BUSY.release()


def apply_weights(preset_id: int, weights: Sequence[float], aprovado: bool) -> dict:
    """Gravar pesos calibrados, só com aprovação explícita.

    Args:
        preset_id: ID do preset.
        weights: Os 21 pesos propostos.
        aprovado: Precisa ser ``True``.

    Returns:
        ``{"status": "ok", "duplicate", "preset", "revision_id"}`` (desfaça em ``undo_preset_action``).
    """
    if aprovado is not True:
        return tools._err("Aplicar os parâmetros exige a sua aprovação.")  # noqa: SLF001
    try:
        values = tools._weights(weights)  # noqa: SLF001
    except ValueError as exc:
        return tools._err(str(exc))  # noqa: SLF001
    request = tools._fingerprint("preset", preset_id, {"optimized_weights": list(values)})  # noqa: SLF001
    with tools._cursor() as cur:  # noqa: SLF001
        cur.execute("SELECT * FROM anki_deck_presets WHERE id = %s FOR UPDATE", (preset_id,))
        before = cur.fetchone()
        if not before:
            return tools._err("Preset não encontrado.", "not_found")  # noqa: SLF001
        old = tools._ser(before)  # noqa: SLF001
        if old["fsrs_weights"] == [float(w) for w in values]:
            revision_id = tools._repeated_change(cur, "preset_", preset_id, request)  # noqa: SLF001
            return {"status": "ok", "duplicate": revision_id is not None, "preset": old, "revision_id": revision_id}
        new = tools._ser(tools._update_row(cur, "anki_deck_presets", preset_id,  # noqa: SLF001
                                           {"fsrs_weights": values, "fsrs_optimized_at": datetime.now(timezone.utc)}))
        columns = ("fsrs_weights", "fsrs_optimized_at")
        revision_id = tools._log_action(  # noqa: SLF001
            cur, "preset_update", {"id": preset_id, "values": {c: old[c] for c in columns}},
            {"id": preset_id, "values": {c: new[c] for c in columns}, "request": request})
        return {"status": "ok", "duplicate": False, "preset": new, "revision_id": revision_id}


def simulate_preset(preset_id: int, retentions: Sequence[float] | None = None, days: int = 90,
                    weights: Sequence[float] | None = None) -> dict:
    """Simular a carga diária dos cards de um preset para o seletor de retenção desejada.

    Args:
        preset_id: ID do preset.
        retentions: Retenções a comparar (padrão 80/85/90/95%).
        days: Horizonte em dias.
        weights: Pesos a usar (ex.: a proposta ainda não aplicada); padrão, os do preset.

    Returns:
        ``{"status": "ok", "days", "cards", "new_cards", "seconds_per_review", "current_retention",
        "results", "recommended_retention"}``.
    """
    if weights is not None:
        try:
            weights = tools._weights(weights)  # noqa: SLF001
        except ValueError as exc:
            return tools._err(str(exc))  # noqa: SLF001
    try:
        with tools._cursor() as cur:  # noqa: SLF001
            preset = _preset(cur, preset_id)
            rollover = tools._config(cur)["rollover_hour"]  # noqa: SLF001
            cur.execute(f"SELECT c.stability, c.difficulty, c.last_review_at, c.due_at FROM anki_cards c {_HOME}"
                        " AND c.queue <> 'suspended'", (preset_id,))
            rows = cur.fetchall()
            cur.execute(f"SELECT r.duration_ms FROM anki_revlog r JOIN anki_cards c ON c.id = r.card_id {_HOME}"
                        " AND r.undone_at IS NULL AND r.duration_ms > 0 ORDER BY r.id DESC LIMIT 1000", (preset_id,))
            durations = [r["duration_ms"] / 1000 for r in cur.fetchall()]
    except tools._Fail as exc:  # noqa: SLF001
        return tools._err(exc.message, exc.status)  # noqa: SLF001

    today = sch.study_day(datetime.now(timezone.utc), rollover)
    cards, new_cards = [], 0
    for row in rows:
        if row["stability"] is None or row["difficulty"] is None:
            new_cards += 1
            continue
        last, due = row["last_review_at"], row["due_at"]
        cards.append({"stability": max(fsrs.MIN_STABILITY, row["stability"]), "difficulty": row["difficulty"],
                      "elapsed": max(0, (today - sch.study_day(last, rollover)).days) if last else 0,
                      "due_in": max(0, (sch.study_day(due, rollover) - today).days) if due else 0})
    seconds = round(min(60.0, max(1.0, statistics.median(durations))), 1) if durations else 10.0

    if not _BUSY.acquire(timeout=2):
        return tools._err("Já há um cálculo em andamento. Tente de novo em instantes.", "conflict")  # noqa: SLF001
    try:
        outcome = simulate_load(cards, new_cards, weights or preset["fsrs_weights"], retentions or DEFAULT_RETENTIONS,
                                days, preset["new_per_day"], preset["reviews_per_day"], preset["max_interval_days"],
                                seconds)
    except SimulationTooSlow as exc:
        return tools._err(str(exc))  # noqa: SLF001
    finally:
        _BUSY.release()
    return {"status": "ok", "preset_id": preset_id, "days": days, "cards": len(cards), "new_cards": new_cards,
            "seconds_per_review": seconds, "current_retention": preset["desired_retention"], **outcome}
