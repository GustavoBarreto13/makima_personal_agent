"""Testes do Scheduler v3 puro (``agents/kurisu/cards/scheduler.py``) — sem banco de dados."""

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone

import pytest

from agents.kurisu.cards import scheduler as sch
from agents.kurisu.cards.scheduler import CardState, DeckNode, PresetConfig, StudiedToday

# 21/12/2026 10:00 em São Paulo (13:00 UTC): bem depois da virada das 04:00.
NOW = datetime(2026, 12, 21, 13, 0, tzinfo=timezone.utc)
TODAY = date(2026, 12, 21)


def deck(deck_id=1, parent=None, **preset):
    """Cria um baralho de teste com o preset customizado."""
    return DeckNode(id=deck_id, parent_id=parent, preset=PresetConfig(**preset))


def card(card_id, **kw):
    """Cria um card de teste (note_id padrão = id do card, ou seja, sem irmãos)."""
    kw.setdefault("note_id", card_id)
    kw.setdefault("deck_id", 1)
    return CardState(id=card_id, **kw)


def review_card(card_id, days_ago=0, stability=10.0, difficulty=5.0, **kw):
    """Card de revisão que venceu há ``days_ago`` dias de estudo (0 = vence hoje)."""
    due = sch.study_day_start(TODAY - timedelta(days=days_ago))
    last = due - timedelta(days=int(stability))
    return card(card_id, queue="review", due_at=due, stability=stability, difficulty=difficulty,
                last_review_at=last, interval_days=stability, reps=3, **kw)


# ── virada do dia ────────────────────────────────────────────────────────────────────────────────────────────


def test_virada_do_dia_as_quatro_da_manha_em_sao_paulo():
    """01:30 em SP ainda é o dia de estudo anterior; 04:00 já é o novo."""
    assert sch.study_day(datetime(2026, 12, 21, 4, 30, tzinfo=timezone.utc)) == date(2026, 12, 20)  # 01:30 SP
    assert sch.study_day(datetime(2026, 12, 21, 7, 0, tzinfo=timezone.utc)) == date(2026, 12, 21)   # 04:00 SP
    assert sch.study_day(NOW, rollover_hour=11) == date(2026, 12, 20)  # virada configurável


def test_proxima_virada():
    """O próximo rollover é sempre as 04:00 do dia seguinte (horário de SP)."""
    nxt = sch.next_rollover(NOW)
    assert nxt.hour == 4 and nxt.date() == date(2026, 12, 22)


# ── fila ─────────────────────────────────────────────────────────────────────────────────────────────────────


def test_prioridade_learn_depois_day_learn_revisao_novo_e_learn_ahead():
    """Ordem: aprendizado vencido, aprendizado de dias, revisões, novos e por fim learn-ahead."""
    decks = {1: deck()}
    cards = [
        card(1, queue="new", due_order=1),
        review_card(2),
        card(3, queue="learn", due_at=NOW - timedelta(minutes=1)),
        card(4, queue="day_learn", due_at=sch.study_day_start(TODAY)),
        card(5, queue="learn", due_at=NOW + timedelta(minutes=10)),   # dentro dos 20 min
        card(6, queue="learn", due_at=NOW + timedelta(minutes=60)),   # fora do learn-ahead
    ]
    res = sch.build_queue(cards, decks, now=NOW)
    assert [e.card_id for e in res.entries] == [3, 4, 2, 1, 5]
    assert [e.kind for e in res.entries] == ["learn", "day_learn", "review", "new", "learn_ahead"]
    assert res.counts["learn_ahead"] == 1


def test_suspensos_e_enterrados_ficam_de_fora():
    """Cards suspensos ou enterrados nunca entram na fila."""
    decks = {1: deck()}
    cards = [card(1, queue="suspended"), card(2, queue="user_buried"), card(3, queue="sched_buried"), card(4)]
    assert [e.card_id for e in sch.build_queue(cards, decks, now=NOW).entries] == [4]


def test_limite_diario_de_novos_desconta_o_que_ja_foi_estudado():
    """O limite diário de novos é reduzido pelo que já foi introduzido hoje."""
    decks = {1: deck(new_per_day=3)}
    cards = [card(i, queue="new", due_order=i) for i in range(1, 8)]
    assert len(sch.build_queue(cards, decks, now=NOW).entries) == 3
    done = {1: StudiedToday(new=2)}
    assert len(sch.build_queue(cards, decks, now=NOW, studied=done).entries) == 1


def test_limite_do_pai_governa_a_soma_dos_filhos():
    """Pai com limite 3 e dois filhos com limite 10: no total só 3 novos aparecem."""
    decks = {
        1: deck(1, None, new_per_day=3),
        2: deck(2, 1, new_per_day=10),
        3: deck(3, 1, new_per_day=10),
    }
    cards = [card(i, queue="new", due_order=i, deck_id=2 if i % 2 else 3) for i in range(1, 11)]
    assert len(sch.build_queue(cards, decks, now=NOW, root_deck_id=1).entries) == 3
    # Estudar só o filho respeita também o limite do pai já consumido pelo irmão.
    consumed = {3: StudiedToday(new=3)}
    assert sch.build_queue(cards, decks, now=NOW, root_deck_id=2, studied=consumed).entries == ()


def test_override_so_hoje_vale_apenas_no_dia_certo():
    """O limite "só hoje" substitui o do preset hoje, mas não amanhã."""
    node = DeckNode(1, None, PresetConfig(new_per_day=1), today_new_override=4, override_date=TODAY)
    cards = [card(i, queue="new", due_order=i) for i in range(1, 8)]
    assert len(sch.build_queue(cards, {1: node}, now=NOW).entries) == 4
    amanha = NOW + timedelta(days=1)
    assert len(sch.build_queue(cards, {1: node}, now=amanha).entries) == 1


def test_irmaos_enterrados_na_fila():
    """Dois cards da mesma nota: só o primeiro aparece quando o preset manda enterrar irmãos."""
    cards = [card(1, note_id=9, queue="new", due_order=1), card(2, note_id=9, queue="new", due_order=2)]
    assert [e.card_id for e in sch.build_queue(cards, {1: deck()}, now=NOW).entries] == [1]
    livre = {1: deck(bury_new_siblings=False)}
    assert [e.card_id for e in sch.build_queue(cards, livre, now=NOW).entries] == [1, 2]


def test_cards_a_desenterrar():
    """Enterro do agendador termina quando o dia de estudo chega em buried_until_day."""
    cards = [
        card(1, queue="sched_buried", buried_until_day=TODAY),
        card(2, queue="sched_buried", buried_until_day=TODAY + timedelta(days=1)),
        card(3, queue="user_buried"),
    ]
    assert sch.cards_to_unbury(cards, TODAY) == [1]


def test_siblings_to_bury_respeita_as_flags_do_preset():
    """Só enterra irmãos nas filas cujo flag está ligado; ignora o próprio card e outras notas."""
    answered = card(1, note_id=5, queue="review")
    sibs = [answered, card(2, note_id=5, queue="new"), card(3, note_id=5, queue="review"),
            card(4, note_id=5, queue="suspended"), card(5, note_id=6, queue="new")]
    assert sch.siblings_to_bury(answered, sibs, PresetConfig()) == [2, 3]
    assert sch.siblings_to_bury(answered, sibs, PresetConfig(bury_new_siblings=False)) == [3]


@pytest.mark.parametrize("order,expected", [
    ("due_asc", [2, 3, 1]),
    ("interval_asc", [1, 3, 2]),
    ("difficulty_asc", [3, 1, 2]),
])
def test_ordenacoes_simples_da_revisao(order, expected):
    """Ordenações por vencimento, intervalo e dificuldade."""
    cards = [
        review_card(1, days_ago=0, stability=5, difficulty=6),
        review_card(2, days_ago=3, stability=50, difficulty=9),
        review_card(3, days_ago=1, stability=20, difficulty=2),
    ]
    got = sch.build_queue(cards, {1: deck()}, now=NOW, sort_order=order)
    assert [e.card_id for e in got.entries] == expected


def test_ordenacao_por_retenção_e_aleatoria_deterministica():
    """Retenção decrescente é o inverso da crescente; random é reprodutível com a mesma semente."""
    cards = [review_card(1, days_ago=0), review_card(2, days_ago=20), review_card(3, days_ago=5)]
    desc = [e.card_id for e in sch.build_queue(cards, {1: deck()}, now=NOW, sort_order="retrievability_desc").entries]
    asc = [e.card_id for e in sch.build_queue(cards, {1: deck()}, now=NOW, sort_order="retrievability_asc").entries]
    assert desc == asc[::-1] and desc[0] == 1
    a = sch.build_queue(cards, {1: deck()}, now=NOW, sort_order="random", seed=3)
    b = sch.build_queue(cards, {1: deck()}, now=NOW, sort_order="random", seed=3)
    assert a.entries == b.entries


def test_mix_de_novos_antes_depois_e_misturado():
    """new_mix_mode controla onde os novos aparecem em relação às revisões."""
    cards = [review_card(1), review_card(2), review_card(3), review_card(4),
             card(10, queue="new", due_order=1), card(11, queue="new", due_order=2)]
    kinds = lambda mode: [e.kind for e in sch.build_queue(cards, {1: deck(new_mix_mode=mode)}, now=NOW).entries]
    assert kinds("after") == ["review"] * 4 + ["new"] * 2
    assert kinds("before") == ["new"] * 2 + ["review"] * 4
    mixed = kinds("mix")
    assert mixed.count("new") == 2 and mixed[0] == "review" and mixed[-1] in ("review", "new")
    assert mixed != kinds("after") and mixed != kinds("before")


def test_modo_baixa_energia_traz_bloco_curto_dos_mais_faceis():
    """Baixa energia: só o tamanho do bloco, começando pelos cards de menor dificuldade, sem novos."""
    cards = [review_card(i, difficulty=float(10 - i)) for i in range(1, 9)] + [card(50, queue="new")]
    res = sch.build_queue(cards, {1: deck()}, now=NOW, mode="low_energy", low_energy_batch_size=5)
    assert len(res.entries) == 5 and res.total_available == 8
    assert [e.card_id for e in res.entries] == [8, 7, 6, 5, 4]
    assert all(e.kind == "review" for e in res.entries)


def test_modo_retomada_prioriza_o_que_ainda_esta_fresco():
    """Retomada: retenção decrescente (mais fresco primeiro) em bloco curto."""
    cards = [review_card(1, days_ago=60), review_card(2, days_ago=0), review_card(3, days_ago=10)]
    res = sch.build_queue(cards, {1: deck()}, now=NOW, mode="recovery", low_energy_batch_size=2)
    assert [e.card_id for e in res.entries] == [2, 3]


def test_modo_invalido():
    """Modo desconhecido é erro de programação, não silêncio."""
    with pytest.raises(ValueError):
        sch.build_queue([], {1: deck()}, now=NOW, mode="culpa")


# ── responder ────────────────────────────────────────────────────────────────────────────────────────────────


def test_novo_good_vai_para_o_segundo_passo_e_depois_gradua():
    """Passos 1m/10m: Good no novo → passo 2 (10 min); Good de novo → gradua em dias via FSRS."""
    preset = PresetConfig()
    c = card(1)
    r1 = sch.answer_card(c, 3, NOW, preset)
    assert (r1.queue, r1.step_index, r1.review_type) == ("learn", 1, "learn")
    assert r1.delay_seconds == 600 and r1.due_at == NOW + timedelta(minutes=10)
    c2 = replace(c, queue=r1.queue, step_index=r1.step_index, due_at=r1.due_at, stability=r1.stability,
                 difficulty=r1.difficulty, last_review_at=r1.last_review_at, reps=r1.reps)
    r2 = sch.answer_card(c2, 3, NOW + timedelta(minutes=10), preset)
    assert r2.queue == "review" and r2.interval_days >= 1
    assert sch.study_day(r2.due_at) == TODAY + timedelta(days=int(r2.interval_days))


def test_novo_again_volta_ao_primeiro_passo_e_hard_faz_media():
    """Again → 1 min; Hard no passo 0 → média de 1 min e 10 min (5,5 min)."""
    preset = PresetConfig()
    assert sch.answer_card(card(1), 1, NOW, preset).delay_seconds == 60
    assert sch.answer_card(card(1), 2, NOW, preset).delay_seconds == 330


def test_novo_easy_gradua_na_hora():
    """Easy em card novo pula os passos e já agenda em dias."""
    r = sch.answer_card(card(1), 4, NOW, PresetConfig())
    assert r.queue == "review" and r.interval_days >= 1


def test_sem_passos_gradua_com_qualquer_nota():
    """Preset sem passos: qualquer resposta em card novo gradua direto."""
    r = sch.answer_card(card(1), 3, NOW, PresetConfig(learning_steps_sec=()))
    assert r.queue == "review"


def test_passo_de_um_dia_vira_day_learn_e_vence_na_virada():
    """Passo de 1 dia cai na fila day_learn, com vencimento no começo de um dia de estudo."""
    r = sch.answer_card(card(1), 1, NOW, PresetConfig(learning_steps_sec=(86400,)))
    assert r.queue == "day_learn" and r.due_at.hour == 4 and r.due_at.minute == 0


def test_revisao_good_hard_easy_respeitam_ordem_dos_intervalos():
    """Em revisão: intervalo Hard < Good < Easy e o vencimento cai na virada do dia."""
    c = review_card(1, days_ago=0, stability=10.0)
    preset = PresetConfig()
    ivl = {r: sch.answer_card(c, r, NOW, preset, fuzz=False).interval_days for r in (2, 3, 4)}
    assert ivl[2] < ivl[3] < ivl[4]
    res = sch.answer_card(c, 3, NOW, preset, fuzz=False)
    assert res.queue == "review" and res.due_at.hour == 4 and res.review_type == "review"
    assert res.reps == c.reps + 1 and res.lapses == c.lapses


def test_revisao_again_gera_lapso_e_reaprendizado():
    """Errar em revisão soma um lapso e manda o card para o passo de reaprendizado (10 min)."""
    c = review_card(1, stability=10.0)
    r = sch.answer_card(c, 1, NOW, PresetConfig())
    assert r.lapses == 1 and r.queue == "learn" and r.delay_seconds == 600
    assert r.stability < c.stability
    # Errar de novo durante o reaprendizado NÃO soma outro lapso.
    relearning = replace(c, queue="learn", lapses=1, step_index=0, stability=r.stability,
                         difficulty=r.difficulty, last_review_at=NOW)
    again = sch.answer_card(relearning, 1, NOW + timedelta(minutes=10), PresetConfig())
    assert again.lapses == 1 and again.review_type == "relearn"


def test_reaprendizado_gradua_de_volta_para_revisao():
    """Good no último passo do reaprendizado devolve o card para a fila de revisão."""
    relearning = review_card(1, stability=10.0)
    relearning = replace(relearning, queue="learn", lapses=1, last_review_at=NOW)
    r = sch.answer_card(relearning, 3, NOW + timedelta(minutes=10), PresetConfig())
    assert r.queue == "review" and r.interval_days >= 1


def test_leech_dispara_no_limite_e_depois_a_cada_metade():
    """Threshold 8: leech no 8º lapso, de novo no 12º; não no 9º."""
    preset = PresetConfig(leech_threshold=8)
    def lapse_at(n):
        return sch.answer_card(review_card(1, lapses=n - 1), 1, NOW, preset).leech
    assert [lapse_at(n) for n in (7, 8, 9, 12, 16)] == [False, True, False, True, True]


def test_leech_so_conta_em_revisao_e_nao_com_acerto():
    """Acertar nunca marca leech, mesmo com lapsos altos."""
    assert sch.answer_card(review_card(1, lapses=20), 3, NOW, PresetConfig()).leech is False


def test_modo_dois_botoes_mapeia_errei_e_lembrei():
    """Errei → 1 (Again); Lembrei → 3 (Good); resposta inválida é rejeitada."""
    assert sch.rating_from_two_button("errei") == 1
    assert sch.rating_from_two_button("Lembrei") == 3
    assert sch.rating_from_two_button(False) == 1
    with pytest.raises(ValueError):
        sch.rating_from_two_button("talvez")


def test_nota_invalida_levanta_erro():
    """Nota fora de 1..4 é rejeitada."""
    with pytest.raises(ValueError):
        sch.answer_card(card(1), 5, NOW, PresetConfig())


def test_previsao_dos_botoes():
    """A previsão tem 4 botões (ou 2 no modo simples) com rótulo legível e sem alterar o card."""
    c = card(1)
    assert set(sch.preview_buttons(c, NOW, PresetConfig())) == {1, 2, 3, 4}
    two = sch.preview_buttons(c, NOW, PresetConfig(), two_button_mode=True)
    assert set(two) == {1, 3} and two[1]["label"] == "1 min"


def test_format_interval():
    """Rótulos curtos em português."""
    assert [sch.format_interval(s) for s in (30, 600, 7200, 3 * 86400, 60 * 86400)] == [
        "<1 min", "10 min", "2 h", "3 d", "2 mes"]


# ── retomada acolhedora / backlog ────────────────────────────────────────────────────────────────────────────


def test_opcoes_de_retomada_sao_tres_e_sem_culpa():
    """Três opções, nenhuma com contagem de dias perdidos ou linguagem de cobrança."""
    opts = sch.recovery_options()
    assert [o["id"] for o in opts] == ["resume_light", "spread_backlog", "normal_queue"]
    texto = " ".join(o["label"] + " " + o["description"] for o in opts).lower()
    for proibido in ("streak", "sequência", "perdeu", "atrasad", "falhou", "culpa", "dias sem"):
        assert proibido not in texto


def test_plano_de_espalhar_backlog_respeita_cap_e_dias_de_folga():
    """Distribui atrasados com no máximo cap por dia, mais frescos primeiro, pulando dias de folga."""
    cards = [review_card(i, days_ago=3 + i) for i in range(1, 11)]
    plan = sch.plan_backlog_smoothing(cards, now=NOW, horizon_days=5, daily_cap=3)
    assert len(plan) == 10
    por_dia = {}
    for p in plan:
        por_dia[p["day_offset"]] = por_dia.get(p["day_offset"], 0) + 1
    assert max(por_dia.values()) <= 3
    # 21/12/2026 é segunda-feira: com terça (índice 1) de folga, nenhum card vai para dia_offset 1.
    folga = [1, 0, 1, 1, 1, 1, 1]
    plan2 = sch.plan_backlog_smoothing(cards, now=NOW, horizon_days=5, daily_cap=3, easy_days=folga)
    assert all(p["day_offset"] != 1 for p in plan2)
    assert all(p["due_at"].hour == 4 for p in plan2)


def test_plano_ignora_o_que_nao_esta_atrasado():
    """Cards que vencem hoje (ou depois) não entram no plano."""
    assert sch.plan_backlog_smoothing([review_card(1, days_ago=0), card(2)], now=NOW) == []


# ── regressões da revisão (fronteira do dia de estudo e monotonicidade) ───────────────────────────────────────


def test_virada_0355_para_0405_e_inter_day():
    """Responder às 03:55 e às 04:05 (virada do dia de estudo) conta como OUTRO dia: t >= 1 para o FSRS."""
    from datetime import datetime
    from agents.kurisu.cards import fsrs

    antes = datetime(2026, 12, 21, 3, 55, tzinfo=sch.SP)
    depois = datetime(2026, 12, 21, 4, 5, tzinfo=sch.SP)
    c = card(1, queue="review", stability=10.0, difficulty=5.0, last_review_at=antes,
             due_at=antes, interval_days=10.0, reps=3)
    assert sch.fsrs_elapsed_days(c, depois) >= 1.0
    res = sch.answer_card(c, 3, depois, PresetConfig(), fuzz=False)
    esperado = fsrs.step_memory(fsrs.MemoryState(10.0, 5.0), 1.0, 3)
    assert res.stability == pytest.approx(esperado.stability, rel=0, abs=1e-9)   # caminho "outro dia"
    assert res.elapsed_days == pytest.approx(10 / 1440, abs=1e-9)                   # tempo real preservado


def test_mesmo_dia_de_estudo_continua_same_day():
    """04:05 → 04:55 (mesmo dia de estudo) usa a fórmula de revisão no mesmo dia (t < 1)."""
    from datetime import datetime
    from agents.kurisu.cards import fsrs

    a = datetime(2026, 12, 21, 4, 5, tzinfo=sch.SP)
    b = datetime(2026, 12, 21, 4, 55, tzinfo=sch.SP)
    c = card(1, queue="learn", stability=2.0, difficulty=5.0, last_review_at=a, due_at=a, reps=1, lapses=0)
    assert sch.fsrs_elapsed_days(c, b) < 1.0
    res = sch.answer_card(c, 3, b, PresetConfig(), fuzz=False)
    assert res.stability == pytest.approx(fsrs.same_day_stability(2.0, 3), abs=1e-9)


def test_dia_seguinte_com_menos_de_24h_e_inter_day_e_mais_de_24h_mantem_tempo_real():
    """Ontem 23:00 → hoje 10:00 (11 h reais, outro dia de estudo) vale 1 dia; 3 dias reais valem 3."""
    from datetime import datetime

    last = datetime(2026, 12, 20, 23, 0, tzinfo=sch.SP)
    c = card(1, queue="review", stability=5.0, difficulty=5.0, last_review_at=last)
    assert sch.fsrs_elapsed_days(c, datetime(2026, 12, 21, 10, 0, tzinfo=sch.SP)) == 1.0
    assert sch.fsrs_elapsed_days(c, datetime(2026, 12, 23, 23, 0, tzinfo=sch.SP)) == pytest.approx(3.0)


def test_monotonicidade_hard_good_easy_depois_do_fuzzing():
    """Com fuzzing ligado, Hard < Good < Easy vale para muitos cards/estabilidades/Easy Days."""
    ordem_ok = 0
    for card_id in range(1, 400):
        for stab in (1.5, 4.0, 12.0, 45.0, 200.0):
            c = review_card(card_id, days_ago=0, stability=stab, difficulty=3.0 + card_id % 6)
            preset = PresetConfig(easy_days=(1, 0.5, 1, 0, 1, 1, 0.5))
            r = {k: sch.answer_card(c, k, NOW, preset).interval_days for k in (2, 3, 4)}
            assert r[2] < r[3] < r[4], (card_id, stab, r)
            ordem_ok += 1
    assert ordem_ok == 399 * 5


def test_monotonicidade_so_empata_no_teto_do_intervalo():
    """No teto max_interval o empate é inevitável, mas nunca há inversão nem estouro do teto."""
    c = review_card(1, days_ago=0, stability=300.0, difficulty=3.0)
    r = {k: sch.answer_card(c, k, NOW, PresetConfig(max_interval_days=40)).interval_days for k in (2, 3, 4)}
    assert r[2] <= r[3] <= r[4] <= 40


def test_quantos_cards_ha_para_hoje_respeita_o_limite_de_cada_baralho_e_do_pai():
    """O número de hoje soma os filhos, mas nunca passa do que o limite diário do pai deixa entrar."""
    decks = {1: deck(1, None, new_per_day=5, reviews_per_day=100), 2: deck(2, 1, new_per_day=4), 3: deck(3, 1, new_per_day=4),
             4: deck(4, None, new_per_day=0)}
    novos, revisoes = sch.remaining_budgets(decks, {2: StudiedToday(new=1)}, TODAY)
    esperando = {1: (0, 0, 0), 2: (900, 2, 7), 3: (900, 0, 0), 4: (50, 1, 3)}
    # Pai: 5 novos menos 1 já visto = 4 (e não 3 + 4 dos filhos), mais 2 aprendendo e 7 revisões.
    assert sch.today_counts(decks, novos, revisoes, esperando) == {1: 13, 2: 12, 3: 4, 4: 4}


def test_quantos_cards_ha_para_hoje_no_filho_respeita_o_que_sobrou_no_pai_e_no_avo():
    """Se um filho gastou o limite do pai, o outro mostra zero, como a fila dele; o que o pai deixa passar limita o neto."""
    decks = {1: deck(1, None, new_per_day=15, reviews_per_day=10), 2: deck(2, 1, new_per_day=15), 3: deck(3, 1, new_per_day=15),
             4: deck(4, 3, new_per_day=15)}
    esperando = {2: (50, 0, 0), 3: (0, 0, 0), 4: (50, 1, 30)}
    novos, revisoes = sch.remaining_budgets(decks, {2: StudiedToday(new=15, reviews=4)}, TODAY)
    assert sch.today_counts(decks, novos, revisoes, esperando) == {1: 7, 2: 0, 3: 7, 4: 7}
