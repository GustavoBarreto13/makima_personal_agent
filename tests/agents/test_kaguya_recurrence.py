"""Testes do motor de recorrência da Kaguya (Fase 2 / fatia 012).

Duas camadas:

1. **Motor puro** (``agents.kaguya.recurrence``) — testes rápidos e determinísticos, sem banco,
   um por linha da tabela-verdade dos 9 edge cases (``specs/012-tasks-recurrence/research.md`` §3).
   Estes são o **gate da fatia** (SC-001 ≡ SC-004 da master) e rodam sempre.

2. **Integração** (geração ao concluir/excluir via ``tools_tasks``) — contra um PostgreSQL real;
   pulada com ``skipif`` quando ``DATABASE_URL`` não está definida (mesma convenção de
   ``test_kaguya_tasks.py``). Os testes puros continuam rodando mesmo sem banco.

Como rodar só o gate (sem banco):
    pytest tests/agents/test_kaguya_recurrence.py -v -k "not integration"
"""

import os
from datetime import date

import pytest

from agents.kaguya import recurrence as R

# ──────────────────────────────────────────────────────────────────────────────
# Regras de exemplo (as mesmas da tabela-verdade do research.md)
# ──────────────────────────────────────────────────────────────────────────────
# "todo dia 5" — mensal no dia 5.
RR_DIA5 = "FREQ=MONTHLY;BYMONTHDAY=5"
# "toda segunda" — semanal na segunda-feira.
RR_SEGUNDA = "FREQ=WEEKLY;BYDAY=MO"
# "todo dia" — diária.
RR_DIARIA = "FREQ=DAILY"
# "a cada 3 dias" — diária com intervalo 3 (usada em after_completion).
RR_CADA3 = "FREQ=DAILY;INTERVAL=3"
# "todo ano" — aniversário.
RR_ANUAL = "FREQ=YEARLY"

# 2026-06-01 é uma segunda-feira (verificado) — âncora segura para a regra semanal.
ANCORA_SEGUNDA = date(2026, 6, 1)
ANCORA_DIA5 = date(2026, 6, 5)


# ──────────────────────────────────────────────────────────────────────────────
# Camada 1 — motor puro (os 9 edge cases)
# ──────────────────────────────────────────────────────────────────────────────
def test_edge1_reagendar_e_completar_mantem_ancora():
    """Edge 1: reagendar pontualmente para terça e completar não move a âncora (fixed)."""
    # "toda segunda" reagendada para terça (02/06) e concluída na terça → próxima é a segunda seguinte.
    proxima = R.next_occurrence(
        RR_SEGUNDA, ANCORA_SEGUNDA, R.MODE_FIXED,
        current_due=date(2026, 6, 2),   # terça (reagendada)
        completed_on=date(2026, 6, 2),
    )
    assert proxima == date(2026, 6, 8)  # a segunda seguinte


def test_edge2_completar_adiantado_consome_a_ocorrencia():
    """Edge 2: completar "todo dia 5" no dia 3 consome a do dia 5 → próxima é o dia 5 seguinte."""
    proxima = R.next_occurrence(
        RR_DIA5, ANCORA_DIA5, R.MODE_FIXED,
        current_due=date(2026, 6, 5),
        completed_on=date(2026, 6, 3),  # adiantado
    )
    assert proxima == date(2026, 7, 5)


def test_edge3_completar_atrasado_nao_acumula():
    """Edge 3: completar "todo dia 5" no dia 20 consome UMA ocorrência (puladas não acumulam)."""
    proxima = R.next_occurrence(
        RR_DIA5, ANCORA_DIA5, R.MODE_FIXED,
        current_due=date(2026, 6, 5),
        completed_on=date(2026, 6, 20),  # atrasado
    )
    assert proxima == date(2026, 7, 5)  # uma só, não acumulou junho


def test_edge3b_diaria_atrasada_pula_para_o_dia_seguinte():
    """Edge 3 (variante diária): "todo dia" concluído atrasado não gera backlog — só o dia seguinte."""
    proxima = R.next_occurrence(
        RR_DIARIA, date(2026, 6, 1), R.MODE_FIXED,
        current_due=date(2026, 6, 1),
        completed_on=date(2026, 6, 20),
    )
    assert proxima == date(2026, 6, 21)


def test_edge4_after_completion_conta_da_conclusao():
    """Edge 4: modo after_completion calcula a próxima a partir da conclusão real, não da âncora."""
    proxima = R.next_occurrence(
        RR_CADA3, date(2026, 1, 1), R.MODE_AFTER_COMPLETION,  # âncora antiga é irrelevante
        current_due=date(2026, 1, 1),
        completed_on=date(2026, 6, 10),
    )
    assert proxima == date(2026, 6, 13)  # 10 + 3 dias


def test_serie_esgotada_retorna_none():
    """Série finita (COUNT) que terminou → next_occurrence retorna None (chamador desativa a regra)."""
    # FREQ=DAILY;COUNT=1 = só a âncora existe; após ela, não há próxima.
    proxima = R.next_occurrence(
        "FREQ=DAILY;COUNT=1", date(2026, 6, 1), R.MODE_FIXED,
        current_due=date(2026, 6, 1),
        completed_on=date(2026, 6, 1),
    )
    assert proxima is None


def test_aniversario_anual_proximo_ano():
    """Aniversário (FREQ=YEARLY) regenera no mesmo dia do ano seguinte."""
    proxima = R.next_occurrence(
        RR_ANUAL, date(2026, 9, 16), R.MODE_FIXED,
        current_due=date(2026, 9, 16),
        completed_on=date(2026, 9, 16),
    )
    assert proxima == date(2027, 9, 16)


def test_current_due_none_usa_ancora():
    """Defensivo: sem due_date na linha, o cálculo cai na âncora (fixed)."""
    proxima = R.next_occurrence(
        RR_DIA5, ANCORA_DIA5, R.MODE_FIXED,
        current_due=None,
        completed_on=date(2026, 6, 3),
    )
    assert proxima == date(2026, 7, 5)


def test_modo_invalido_levanta():
    """Modo desconhecido levanta ValueError com mensagem clara."""
    with pytest.raises(ValueError):
        R.next_occurrence(RR_DIA5, ANCORA_DIA5, "outro", current_due=ANCORA_DIA5, completed_on=ANCORA_DIA5)


# ──────────────────────────────────────────────────────────────────────────────
# build_rrule / describe_rrule
# ──────────────────────────────────────────────────────────────────────────────
def test_build_rrule_variantes():
    """build_rrule produz as strings RRULE esperadas para o subconjunto da UI."""
    assert R.build_rrule("MONTHLY", monthday=5) == "FREQ=MONTHLY;BYMONTHDAY=5"
    assert R.build_rrule("WEEKLY", weekday="MO") == "FREQ=WEEKLY;BYDAY=MO"
    assert R.build_rrule("DAILY", interval=3) == "FREQ=DAILY;INTERVAL=3"
    assert R.build_rrule("YEARLY") == "FREQ=YEARLY"


def test_build_rrule_validacoes():
    """build_rrule rejeita frequência/intervalo/dia inválidos."""
    with pytest.raises(ValueError):
        R.build_rrule("MINUTELY")
    with pytest.raises(ValueError):
        R.build_rrule("DAILY", interval=0)
    with pytest.raises(ValueError):
        R.build_rrule("WEEKLY", weekday="XX")


def test_describe_rrule_pt_br():
    """describe_rrule verbaliza as regras comuns em português e cai num fallback seguro."""
    assert R.describe_rrule("FREQ=WEEKLY;BYDAY=MO") == "toda segunda"
    assert R.describe_rrule("FREQ=MONTHLY;BYMONTHDAY=5") == "todo dia 5"
    assert R.describe_rrule("FREQ=DAILY;INTERVAL=3") == "a cada 3 dias"
    assert R.describe_rrule("FREQ=DAILY") == "todo dia"
    assert R.describe_rrule("FREQ=YEARLY") == "todo ano"
    assert R.describe_rrule("FREQ=MONTHLY") == "todo mês"
    # Regra exótica → rótulo genérico, nunca quebra.
    assert R.describe_rrule("FREQ=HOURLY;INTERVAL=2") == "recorrente"


# ──────────────────────────────────────────────────────────────────────────────
# next_weekday_on_or_after — DTSTART dos alertas de hábito no Google Calendar (spec 067)
# ──────────────────────────────────────────────────────────────────────────────
def test_next_weekday_hoje_ja_e_o_dia():
    """Se hoje já é o dia da semana pedido, devolve a própria data (não pula uma semana)."""
    # ANCORA_SEGUNDA (2026-06-01) é segunda-feira.
    assert R.next_weekday_on_or_after("MO", ANCORA_SEGUNDA) == ANCORA_SEGUNDA


def test_next_weekday_mesma_semana():
    """Segunda pedindo sexta cai na sexta da MESMA semana (não pula pra próxima)."""
    assert R.next_weekday_on_or_after("FR", ANCORA_SEGUNDA) == date(2026, 6, 5)


def test_next_weekday_vira_semana():
    """Terça pedindo segunda pula para a segunda da semana SEGUINTE (não volta no tempo)."""
    terca = date(2026, 6, 2)
    assert R.next_weekday_on_or_after("MO", terca) == date(2026, 6, 8)


def test_next_weekday_todos_os_7_codigos():
    """Os 7 códigos iCal, a partir da mesma âncora (segunda 2026-06-01), caem na semana certa."""
    esperado = {
        "MO": date(2026, 6, 1), "TU": date(2026, 6, 2), "WE": date(2026, 6, 3),
        "TH": date(2026, 6, 4), "FR": date(2026, 6, 5), "SA": date(2026, 6, 6),
        "SU": date(2026, 6, 7),
    }
    for codigo, esperado_data in esperado.items():
        assert R.next_weekday_on_or_after(codigo, ANCORA_SEGUNDA) == esperado_data


def test_next_weekday_codigo_invalido_levanta():
    """Código fora de MO..SU levanta ValueError (mesmo padrão de build_rrule)."""
    with pytest.raises(ValueError):
        R.next_weekday_on_or_after("XX", ANCORA_SEGUNDA)


def test_next_weekday_case_insensitive():
    """Aceita minúsculas — mesma tolerância de build_rrule(weekday=...)."""
    assert R.next_weekday_on_or_after("mo", ANCORA_SEGUNDA) == ANCORA_SEGUNDA


# ──────────────────────────────────────────────────────────────────────────────
# Projeção de ocorrências virtuais para o calendário (fatia 013 / P3 — SC-005)
# Funções puras: projetam as próximas datas de uma série DENTRO de uma janela visível,
# sem materializar nada no banco. Por isso rodam sempre (sem DATABASE_URL).
# ──────────────────────────────────────────────────────────────────────────────
def test_project_weekly_within_month():
    """"Toda segunda" projeta as segundas FUTURAS da janela (exclui a ocorrência viva)."""
    # Junho/2026: segundas em 1, 8, 15, 22, 29. A linha viva é a de 01/06 (já é real).
    datas = R.project_occurrences(
        RR_SEGUNDA, ANCORA_SEGUNDA, R.MODE_FIXED,
        live_due=date(2026, 6, 1),
        window_start=date(2026, 6, 1),
        window_end=date(2026, 6, 30),
    )
    assert datas == [date(2026, 6, 8), date(2026, 6, 15), date(2026, 6, 22), date(2026, 6, 29)]


def test_project_excludes_live_and_past_occurrences():
    """Só projeta o que vem DEPOIS da ocorrência viva (passado/viva já são linhas reais)."""
    # Linha viva em 15/06 → 01 e 08 são passado (linhas reais), 15 é a viva.
    datas = R.project_occurrences(
        RR_SEGUNDA, ANCORA_SEGUNDA, R.MODE_FIXED,
        live_due=date(2026, 6, 15),
        window_start=date(2026, 6, 1),
        window_end=date(2026, 6, 30),
    )
    assert datas == [date(2026, 6, 22), date(2026, 6, 29)]


def test_project_is_bounded_to_window():
    """A projeção fica limitada à janela visível (FR-015) — não gera ocorrências sem fim."""
    # Janela de julho: segundas em 6, 13, 20, 27 (todas depois da viva de 01/06).
    datas = R.project_occurrences(
        RR_SEGUNDA, ANCORA_SEGUNDA, R.MODE_FIXED,
        live_due=date(2026, 6, 1),
        window_start=date(2026, 7, 1),
        window_end=date(2026, 7, 31),
    )
    assert datas == [date(2026, 7, 6), date(2026, 7, 13), date(2026, 7, 20), date(2026, 7, 27)]


def test_project_after_completion_returns_empty():
    """Modo after_completion não projeta futuro (depende da conclusão, ainda desconhecida)."""
    datas = R.project_occurrences(
        RR_CADA3, date(2026, 1, 1), R.MODE_AFTER_COMPLETION,
        live_due=date(2026, 6, 1),
        window_start=date(2026, 6, 1),
        window_end=date(2026, 6, 30),
    )
    assert datas == []


# ──────────────────────────────────────────────────────────────────────────────
# Camada 2 — integração com o banco (geração ao concluir/excluir)
# Pulada (skipif) sem DATABASE_URL; os testes puros acima continuam rodando.
# ──────────────────────────────────────────────────────────────────────────────
from datetime import timedelta  # noqa: E402

from agents.db import get_conn, run_select  # noqa: E402
from agents.kaguya import tools_projects as P  # noqa: E402
from agents.kaguya import tools_tasks as T  # noqa: E402

# Decorador que pula os testes de integração quando não há banco configurado.
integration = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"),
    reason="DATABASE_URL não definida — testes de integração de recorrência pulados.",
)

# Caminho do schema (a partir deste arquivo: tests/agents/ → raiz do repo).
_SCHEMA_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "agents", "kaguya", "schema_tasks_pg.sql",
)
# Tabelas do domínio (ordem de drop: dependentes primeiro).
_TASK_TABLES = (
    "habit_checkins, habits, task_filters, task_tag_links, task_tags, "
    "task_recurrences, tasks, task_columns, task_projects, task_project_groups"
)


@pytest.fixture()
def inbox_id() -> int:
    """Reseta as tabelas de tarefas e reaplica o schema antes de cada teste de integração.

    Returns:
        O id do Inbox recém-semeado.
    """
    with open(_SCHEMA_PATH, encoding="utf-8") as f:
        schema_sql = f.read()
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(f"DROP TABLE IF EXISTS {_TASK_TABLES} CASCADE")
            cur.execute(schema_sql)
            cur.execute("SELECT id FROM task_projects WHERE is_inbox")
            return cur.fetchone()[0]


def _series_counts(title: str) -> tuple[int, int]:
    """Conta (linhas concluídas, linhas vivas abertas) de uma série pelo título.

    Args:
        title: Título compartilhado pelas ocorrências da série.

    Returns:
        Tupla (concluídas, abertas) — abertas = vivas não-concluídas.
    """
    done = run_select(
        "SELECT COUNT(*) AS n FROM tasks WHERE title = %(t)s AND completed_at IS NOT NULL AND deleted_at IS NULL",
        {"t": title},
    )[0]["n"]
    open_ = run_select(
        "SELECT COUNT(*) AS n FROM tasks WHERE title = %(t)s AND completed_at IS NULL AND deleted_at IS NULL",
        {"t": title},
    )[0]["n"]
    return int(done), int(open_)


@integration
def test_int_complete_generates_next(inbox_id):
    """V2: concluir uma recorrente 'todo dia 5' gera UMA próxima ocorrência (dia 5)."""
    rule = R.build_rrule("MONTHLY", monthday=5)
    created = T.create_task("aluguel", project_id=inbox_id, due_date="2026-06-05",
                            recurrence={"rrule": rule, "mode": "fixed"})
    assert created["status"] == "ok"
    tid = created["id"]

    # A listagem traz a recorrência anexada (glyph/eco).
    row = next(t for t in T.list_tasks(inbox_id) if t["id"] == tid)
    assert row["recurrence"] is not None and row["recurrence"]["mode"] == "fixed"
    assert row["recurrence_text"] == "todo dia 5"

    res = T.complete_task(tid)
    assert res["status"] == "ok"
    assert res["generated_task_id"] is not None
    # A próxima cai sempre num dia 5 (estrutural — independe do relógio).
    assert date.fromisoformat(res["next_due_date"]).day == 5
    # A regra mudou de dono para a nova linha viva.
    owner = run_select("SELECT task_id FROM task_recurrences", {})[0]["task_id"]
    assert owner == res["generated_task_id"]
    # Uma consumida + uma viva.
    done, open_ = _series_counts("aluguel")
    assert (done, open_) == (1, 1)


@integration
def test_int_history_preserved_three_completions(inbox_id):
    """V3 / SC-004: três conclusões → três linhas consumidas + uma viva."""
    rule = R.build_rrule("DAILY")
    tid = T.create_task("beber água", project_id=inbox_id, due_date="2026-06-05",
                        recurrence={"rrule": rule, "mode": "fixed"})["id"]
    for _ in range(3):
        # Sempre conclui a ocorrência viva atual da série.
        live = run_select(
            "SELECT id FROM tasks WHERE title = 'beber água' AND completed_at IS NULL AND deleted_at IS NULL",
            {},
        )[0]["id"]
        T.complete_task(live)
    done, open_ = _series_counts("beber água")
    assert (done, open_) == (3, 1)


@integration
def test_int_subtasks_reset_on_regenerate(inbox_id):
    """Edge 6: a nova ocorrência nasce com as subtarefas reabertas (reset)."""
    tid = T.create_task("rotina", project_id=inbox_id, due_date="2026-06-05",
                        recurrence={"rrule": R.build_rrule("DAILY"), "mode": "fixed"})["id"]
    T.create_task("passo 1", parent_id=tid)
    T.create_task("passo 2", parent_id=tid)
    res = T.complete_task(tid, cascade=True)  # conclui pai + subtarefas
    new_id = res["generated_task_id"]
    new_row = next(t for t in T.list_tasks(inbox_id) if t["id"] == new_id)
    assert len(new_row["subtasks"]) == 2
    assert all(s["completed_at"] is None for s in new_row["subtasks"])  # renasceram abertas


@integration
def test_int_after_completion_mode(inbox_id):
    """Edge 4: after_completion gera a próxima a partir de hoje (não da âncora)."""
    rule = R.build_rrule("DAILY", interval=3)
    tid = T.create_task("trocar filtro", project_id=inbox_id, due_date="2026-01-01",
                        recurrence={"rrule": rule, "mode": "after_completion"})["id"]
    res = T.complete_task(tid)
    from agents.kaguya.tz import today_sp
    esperado = (today_sp() + timedelta(days=3)).isoformat()
    assert res["next_due_date"] == esperado


@integration
def test_int_end_series_no_generation(inbox_id):
    """Edge 5: concluir a série (end_series) não gera próxima e desativa a regra."""
    tid = T.create_task("plano antigo", project_id=inbox_id, due_date="2026-06-05",
                        recurrence={"rrule": R.build_rrule("MONTHLY", monthday=5), "mode": "fixed"})["id"]
    res = T.complete_task(tid, end_series=True)
    assert res["status"] == "ok" and res["generated_task_id"] is None
    # Regra preservada porém inativa (histórico).
    rule = run_select("SELECT active FROM task_recurrences WHERE task_id = %(t)s", {"t": tid})[0]
    assert rule["active"] is False
    done, open_ = _series_counts("plano antigo")
    assert (done, open_) == (1, 0)


@integration
def test_int_delete_scope_this_and_series(inbox_id):
    """Edge 9: excluir 'só esta' gera a próxima; 'a série inteira' desativa a regra."""
    # scope=this
    a = T.create_task("recorrente A", project_id=inbox_id, due_date="2026-06-05",
                      recurrence={"rrule": R.build_rrule("MONTHLY", monthday=5), "mode": "fixed"})["id"]
    res = T.delete_task(a, scope="this")
    assert res["status"] == "ok" and res.get("generated_task_id") is not None
    _, open_a = _series_counts("recorrente A")
    assert open_a == 1  # a próxima nasceu

    # scope=series
    b = T.create_task("recorrente B", project_id=inbox_id, due_date="2026-06-05",
                      recurrence={"rrule": R.build_rrule("MONTHLY", monthday=5), "mode": "fixed"})["id"]
    res = T.delete_task(b, scope="series")
    assert res["status"] == "ok" and "generated_task_id" not in res
    _, open_b = _series_counts("recorrente B")
    assert open_b == 0  # nada nasceu
    assert run_select("SELECT active FROM task_recurrences WHERE task_id = %(t)s", {"t": b})[0]["active"] is False


@integration
def test_int_edit_rule_keeps_open_due_date(inbox_id):
    """Edge 8: editar a regra com ocorrência aberta NÃO muda o due_date da linha viva."""
    tid = T.create_task("revisão", project_id=inbox_id, due_date="2026-06-20",
                        recurrence={"rrule": R.build_rrule("WEEKLY", weekday="MO"), "mode": "fixed"})["id"]
    T.update_task(tid, recurrence={"rrule": R.build_rrule("MONTHLY", monthday=5), "mode": "fixed"})
    row = next(t for t in T.list_tasks(inbox_id) if t["id"] == tid)
    assert row["due_date"] == "2026-06-20"           # a data aberta ficou
    assert row["recurrence_text"] == "todo dia 5"    # a regra nova vale da próxima geração


@integration
def test_int_birthday_yearly(inbox_id):
    """US3: type=birthday cria recorrência anual; concluir gera a do ano seguinte."""
    created = T.create_task("aniversário da mãe", project_id=inbox_id, type="birthday", due_date="2026-09-16")
    tid = created["id"]
    row = next(t for t in T.list_tasks(inbox_id) if t["id"] == tid)
    assert row["recurrence"] is not None and row["recurrence_text"] == "todo ano"
    res = T.complete_task(tid)
    nxt = date.fromisoformat(res["next_due_date"])
    assert (nxt.month, nxt.day) == (9, 16) and nxt.year >= 2027


@integration
def test_int_recurrence_requires_due_date(inbox_id):
    """FR-008: tentar tornar recorrente uma tarefa sem data é rejeitado."""
    r = T.create_task("sem data", project_id=inbox_id,
                      recurrence={"rrule": R.build_rrule("DAILY"), "mode": "fixed"})
    assert r["status"] == "error"


@integration
def test_int_clear_recurrence(inbox_id):
    """clear_recurrence remove a regra (tarefa volta a ser simples)."""
    tid = T.create_task("temporária", project_id=inbox_id, due_date="2026-06-05",
                        recurrence={"rrule": R.build_rrule("DAILY"), "mode": "fixed"})["id"]
    assert T.clear_recurrence(tid)["status"] == "ok"
    row = next(t for t in T.list_tasks(inbox_id) if t["id"] == tid)
    assert row["recurrence"] is None


@integration
def test_int_next_occurrence_preserves_tags_estimate_and_time_block(inbox_id):
    """Spec 075: a próxima ocorrência herda tags e estimativa (antes eram perdidas a cada conclusão)."""
    tid = T.create_task("treino", project_id=inbox_id, due_date="2026-06-05", tags=["saude"],
                        recurrence={"rrule": R.build_rrule("DAILY"), "mode": "fixed"})["id"]
    assert T.update_task(tid, duration_min=45)["status"] == "ok"

    res = T.complete_task(tid)
    nid = res["generated_task_id"]
    nxt = next(t for t in T.list_tasks(inbox_id) if t["id"] == nid)
    assert nxt["duration_min"] == 45
    assert [t["name"] for t in nxt["tags"]] == ["saude"]


@integration
def test_int_next_occurrence_clones_subtask_estimate_and_tags(inbox_id):
    """Spec 075: subtarefas clonadas mantêm estimativa e tags."""
    tid = T.create_task("rotina", project_id=inbox_id, due_date="2026-06-05",
                        recurrence={"rrule": R.build_rrule("DAILY"), "mode": "fixed"})["id"]
    sid = T.create_task("alongar", project_id=inbox_id, parent_id=tid, tags=["corpo"],
                        due_date="2026-06-05", due_time="09:00", effort=2, reminder_leads_min=[15, 0])["id"]
    T.update_task(sid, duration_min=10)

    nid = T.complete_task(tid, cascade=True)["generated_task_id"]
    new_parent = next(t for t in T.list_tasks(inbox_id) if t["id"] == nid)
    sub = new_parent["subtasks"][0]
    assert sub["reminder_leads_min"] == [15, 0] and sub["effort"] == 2
    assert sub["duration_min"] == 10 and [t["name"] for t in sub["tags"]] == ["corpo"]


# ──────────────────────────────────────────────────────────────────────────────
# Spec 075 — recorrência rica: vários dias, dias úteis, último dia do mês, fim por data/contagem
# ──────────────────────────────────────────────────────────────────────────────
def test_build_rrule_varios_dias_e_dias_uteis():
    assert R.build_rrule("WEEKLY", weekday="mo, we ,fr") == "FREQ=WEEKLY;BYDAY=MO,WE,FR"
    assert R.build_rrule("WEEKLY", weekday="WEEKDAYS") == "FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR"
    for ruim in ("MO,XX", "MO,MO", ""):
        with pytest.raises(ValueError):
            R.build_rrule("WEEKLY", weekday=ruim)


def test_build_rrule_ultimo_dia_e_fim_da_serie():
    assert R.build_rrule("MONTHLY", monthday=-1) == "FREQ=MONTHLY;BYMONTHDAY=-1"
    assert R.build_rrule("DAILY", count=5) == "FREQ=DAILY;COUNT=5"
    assert R.build_rrule("WEEKLY", weekday="TU", until="2026-12-31") == "FREQ=WEEKLY;BYDAY=TU;UNTIL=20261231"
    with pytest.raises(ValueError):
        R.build_rrule("DAILY", count=3, until="2026-12-31")     # um OU outro
    with pytest.raises(ValueError):
        R.build_rrule("DAILY", until="31/12/2026")
    with pytest.raises(ValueError):
        R.build_rrule("DAILY", count=0)
    with pytest.raises(ValueError):
        R.build_rrule("MONTHLY", monthday=-2)


def test_describe_rrule_novas_formas():
    d = R.describe_rrule
    assert d("FREQ=WEEKLY;BYDAY=MO,WE,FR") == "toda segunda, quarta e sexta"
    assert d("FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR") == "em dias úteis"
    assert d("FREQ=WEEKLY;INTERVAL=2;BYDAY=MO,TH") == "a cada 2 semanas: segunda e quinta"
    assert d("FREQ=MONTHLY;BYMONTHDAY=-1") == "todo último dia do mês"
    assert d("FREQ=DAILY;COUNT=5") == "todo dia (5 vezes)"
    assert d("FREQ=WEEKLY;BYDAY=TU;UNTIL=20261231") == "toda terça até 31/12/2026"
    assert d("FREQ=YEARLY;COUNT=3") == "todo ano (3 vezes)"
    assert d("FREQ=WEEKLY;BYDAY=MO") == "toda segunda"                     # formas antigas intactas


def test_motor_entende_as_novas_regras():
    seg = date(2026, 6, 1)
    mwf = R.build_rrule("WEEKLY", weekday="MO,WE,FR")
    assert R.next_occurrence(mwf, seg, R.MODE_FIXED, current_due=seg, completed_on=seg) == date(2026, 6, 3)
    ultimo = R.build_rrule("MONTHLY", monthday=-1)
    jan31 = date(2026, 1, 31)
    assert R.next_occurrence(ultimo, jan31, R.MODE_FIXED, current_due=jan31, completed_on=jan31) == date(2026, 2, 28)
    ate = R.build_rrule("WEEKLY", weekday="MO", until="2026-06-15")
    assert R.next_occurrence(ate, seg, R.MODE_FIXED, current_due=date(2026, 6, 8), completed_on=date(2026, 6, 8)) == date(2026, 6, 15)
    assert R.next_occurrence(ate, seg, R.MODE_FIXED, current_due=date(2026, 6, 15), completed_on=date(2026, 6, 15)) is None
    tres = R.build_rrule("DAILY", count=2)
    assert R.next_occurrence(tres, seg, R.MODE_FIXED, current_due=date(2026, 6, 2), completed_on=date(2026, 6, 2)) is None
