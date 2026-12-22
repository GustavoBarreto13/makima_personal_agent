"""Testes do motor puro de estatísticas dos flashcards (spec 089 T055) — sem banco."""

from datetime import datetime, timezone

from agents.kurisu.cards import stats

# 21/12/2026 10:00 em São Paulo.
NOW = datetime(2026, 12, 21, 13, 0, tzinfo=timezone.utc)


def _r(card_id=1, rating=3, quando=NOW, ivl=30.0, tipo="review"):
    """Uma linha mínima do histórico."""
    return {"card_id": card_id, "rating": rating, "reviewed_at": quando, "last_interval_days": ivl, "review_type": tipo}


def _c(queue="review", due=NOW, ivl=30.0, s=10.0, d=5.0, prev=None):
    """Uma linha mínima de card."""
    return {"queue": queue, "due_at": due, "interval_days": ivl, "stability": s, "difficulty": d, "prev_queue": prev}


def test_retencao_usa_a_primeira_resposta_do_dia_e_separa_jovem_de_maduro():
    """Repetição no mesmo dia e aprendizado não contam."""
    revs = [_r(1, 1, ivl=5), _r(1, 3, ivl=5, quando=NOW.replace(hour=14)), _r(2, 3, ivl=40), _r(3, 4, tipo="learn")]
    hoje = stats.true_retention(revs, NOW, 4)["today"]
    assert hoje["young"] == {"total": 1, "passed": 0, "rate": 0.0}
    assert hoje["mature"] == {"total": 1, "passed": 1, "rate": 1.0}
    assert hoje["all"]["total"] == 2 and hoje["all"]["rate"] == 0.5


def test_carga_futura_junta_acumulados_em_hoje_e_ignora_suspensos():
    """Vencido aparece no dia 0, sem categoria de atraso."""
    cards = [_c(due=datetime(2026, 12, 1, tzinfo=timezone.utc)), _c(due=datetime(2026, 12, 24, 13, tzinfo=timezone.utc)),
             _c(queue="suspended"), _c(queue="new", due=None), _c(due=datetime(2026, 6, 1, tzinfo=timezone.utc) .replace(year=2027))]
    fd = stats.future_due(cards, NOW, 4)
    assert len(fd["daily"]) == 90 and fd["daily"][0] == 1 and fd["daily"][3] == 1
    assert (fd["next_7"], fd["next_30"], fd["next_90"]) == (2, 2, 2)


def test_maturidade_e_distribuicoes():
    """Classes exclusivas e faixas de estabilidade/dificuldade."""
    cards = [_c(queue="new", s=None, d=None, ivl=0), _c(queue="learn", ivl=0, s=0.5, d=10.0), _c(ivl=20), _c(ivl=21),
             _c(queue="suspended", prev="review")]
    assert stats.maturity(cards) == {"new": 1, "learning": 1, "young": 1, "mature": 1, "suspended": 1}
    dist = stats.distributions(cards)
    assert sum(b["count"] for b in dist["stability"]) == 4 and dist["difficulty"][-1] == {"label": "10", "count": 1}


def test_melhor_horario_e_em_sao_paulo_e_exige_amostra():
    """13h UTC é 10h em São Paulo; com poucas respostas não há recomendação."""
    assert stats.hours([_r()])["best_hour"] is None
    muitas = [_r(card_id=i) for i in range(stats.MIN_HOUR_SAMPLE)]
    h = stats.hours(muitas)
    assert h["best_hour"] == 10 and h["by_hour"][10]["total"] == stats.MIN_HOUR_SAMPLE


def test_calendario_so_tem_dias_com_estudo_e_nada_de_sequencia():
    """Sem dias zerados, sem streak; a virada às 4h vale."""
    madrugada = datetime(2026, 12, 21, 5, 0, tzinfo=timezone.utc)  # 02:00 em SP → ainda é dia 20
    out = stats.summarize([_r(), _r(2, quando=madrugada)], [], now=NOW, rollover_hour=4, desired_retention=0.9)
    assert out["calendar"] == [{"date": "2026-12-20", "count": 1}, {"date": "2026-12-21", "count": 1}]
    assert out["desired_retention"] == 0.9
    assert not [k for k in out if "streak" in k or "missed" in k]
