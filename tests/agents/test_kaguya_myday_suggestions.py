"""Meu Dia: evento e aniversário (data fixa) não são sugestão — só tarefas a fazer entram (sem banco: captura o SQL)."""

from agents.kaguya import tools_tasks as T


def test_sugestoes_so_de_tarefas(monkeypatch):
    queries: list[str] = []

    def fake_select(sql, params=None, *a, **k):
        queries.append(sql)
        return []

    monkeypatch.setattr(T, "run_select", fake_select)
    try:
        T.list_my_day("2026-06-01")
    except Exception:  # partes que dependem do banco (agenda, capacidade) não importam aqui
        pass
    sugestoes = [q for q in queries if "janela_fim" in q]
    assert sugestoes, "a consulta de sugestões não rodou"
    assert "t.type = 'task'" in sugestoes[0]
    # plano e pendências não filtram por tipo: o usuário põe no dia de propósito.
    plano = [q for q in queries if "t.my_day_date = %(hoje)s" in q and "janela_fim" not in q]
    assert plano and "t.type = 'task'" not in plano[0]


def test_board_filtrado_inclui_concluidas(monkeypatch):
    """O board com filtro carrega também as concluídas (a coluna de concluídas do quadro não pode esvaziar)."""
    from agents.kaguya import tools_kanban_views as V
    import agents.kaguya.tools_tasks as TT

    visto = {}

    def fake_list_tasks(project_id, include_completed=False, *a, **k):
        visto["include_completed"] = include_completed
        return [{"id": 1}, {"id": 2}]

    monkeypatch.setattr(TT, "list_tasks", fake_list_tasks)
    monkeypatch.setattr(V, "run_select", lambda *a, **k: [{"id": 2}])
    r = V.filter_board(5, {"combinator": "and", "conditions": [{"field": "priority", "op": "gte", "value": 2}]})
    assert visto["include_completed"] is True
    assert r == {"status": "ok", "tasks": [{"id": 2}]}


def test_filtro_avulso_invalido_devolve_erro():
    from agents.kaguya import tools_kanban_views as V

    r = V.filter_board(5, {"combinator": "talvez", "conditions": [{"field": "priority", "op": "eq", "value": 1}]})
    assert r["status"] == "error"


def test_filter_task_ids_devolve_so_os_ids_que_casam(monkeypatch):
    from agents.kaguya import tools_kanban_views as V

    visto = {}

    def fake_select(sql, params=None):
        visto["sql"], visto["params"] = sql, params
        return [{"id": 3}, {"id": 8}]

    monkeypatch.setattr(V, "run_select", fake_select)
    r = V.filter_task_ids({"combinator": "and", "conditions": [{"field": "priority", "op": "gte", "value": 2}]}, "work")
    assert r == {"status": "ok", "ids": [3, 8]}
    # O espaço entra como condição extra (a tarefa herda o espaço da lista).
    assert "pp.context" in visto["sql"] and "work" in visto["params"].values()


def test_filter_task_ids_sem_regras_e_regra_invalida():
    from agents.kaguya import tools_kanban_views as V

    assert V.filter_task_ids(None) == {"status": "ok", "ids": None}
    assert V.filter_task_ids({}, "work") == {"status": "ok", "ids": None}
    assert V.filter_task_ids({"combinator": "talvez", "conditions": [{"field": "priority", "op": "eq", "value": 1}]})["status"] == "error"



def test_dsl_tipo_e_varias_listas_viram_sql_parametrizado():
    from agents.kaguya import tools_filters as F

    where, params, _ = F._build_where_from_rules({"combinator": "and", "conditions": [
        {"field": "type", "op": "in", "value": ["event", "birthday", "hacker'; DROP"]},
        {"field": "group_id", "op": "not_in", "value": [3, 4]},
    ]}, default_open=False)
    assert "t.type = ANY(" in where and "NOT t.project_id IN (SELECT pg.id" in where  # grupo: "todas menos as listas destes grupos"
    assert params["c0"] == ["event", "birthday"] and params["c1"] == [3, 4]  # valor desconhecido nunca chega ao SQL
    assert "DROP" not in where

    where2, _, _ = F._build_where_from_rules({"combinator": "and", "conditions": [{"field": "type", "op": "not_in", "value": ["task"]}]}, default_open=False)
    assert "NOT t.type = ANY(" in where2


def test_dsl_condicao_sem_valor_nao_filtra_nada():
    from agents.kaguya import tools_filters as F

    for cond in ({"field": "type", "op": "in", "value": []}, {"field": "project_id", "op": "in", "value": [None]}, {"field": "group_id", "op": "not_in", "value": None}):
        where, params, _ = F._build_where_from_rules({"combinator": "and", "conditions": [cond]}, default_open=False)
        assert params == {} and "ANY" not in where and "ALL(" not in where


def _roda_meu_dia(monkeypatch, eventos=None, rows_por_trecho=None):
    """Roda ``list_my_day`` sem banco: captura o SQL e devolve linhas por trecho de consulta."""
    queries: list[str] = []
    rows_por_trecho = rows_por_trecho or {}

    def fake_select(sql, params=None, *a, **k):
        queries.append(sql)
        for trecho, rows in rows_por_trecho.items():
            if trecho in sql:
                return rows
        return []

    monkeypatch.setattr(T, "run_select", fake_select)
    monkeypatch.setattr(T, "_attach_assignees", lambda items: None)
    # list_my_day importa _attach_tags dentro da função: o mock vai no módulo de origem.
    from agents.kaguya import tools_tags
    monkeypatch.setattr(tools_tags, "_attach_tags", lambda items: items)
    monkeypatch.setattr(T, "get_myday_prefs", lambda: {"hide_work": False})
    monkeypatch.setattr(T, "_gcal_events_for_day", lambda d: ([], [], [], [], True))
    monkeypatch.setattr(T, "_free_time_for_day", lambda *a, **k: None)
    monkeypatch.setattr(T, "_kaguya_events_for_day", lambda d, ids: eventos or [])
    return T.list_my_day("2026-06-01"), queries


def test_atrasadas_so_tarefa_cobravel_fora_do_meu_dia(monkeypatch):
    _, queries = _roda_meu_dia(monkeypatch)
    atrasadas = [q for q in queries if "COALESCE(t.deadline, t.due_date) < %(hoje)s" in q]
    assert atrasadas, "a consulta de atrasadas não rodou"
    sql = atrasadas[0]
    assert "t.type NOT IN ('event')" in sql          # evento nunca atrasa
    assert "t.my_day_date IS NULL" in sql            # quem já está no Meu Dia fica de fora
    assert "NOT IN ('backlog', 'blocked', 'review')" in sql  # o que não cobra fica de fora


def test_pendencias_de_ontem_ignoram_evento(monkeypatch):
    _, queries = _roda_meu_dia(monkeypatch)
    pendencias = [q for q in queries if "t.my_day_date < %(hoje)s" in q]
    assert pendencias and "t.type NOT IN ('event')" in pendencias[0]


def test_resposta_traz_atrasadas_divididas_por_espaco(monkeypatch):
    base = {"id": 7, "title": "Pagar boleto", "project_id": 1, "type": "task", "due_date": __import__("datetime").date(2026, 5, 28)}
    res, _ = _roda_meu_dia(monkeypatch, rows_por_trecho={
        "COALESCE(t.deadline, t.due_date) < %(hoje)s": [{**base, "project_name": "Casa", "context": "personal", "parent_title": None}],
    })
    assert [t["id"] for t in res["atrasadas"]] == [7]
    assert [t["id"] for t in res["atrasadas_personal"]] == [7]
    assert res["atrasadas_work"] == []


def test_evento_da_kaguya_entra_na_agenda_e_ocupa_o_tempo(monkeypatch):
    ev = {
        "id": "kaguya:9", "title": "Dentista", "start": "2026-06-01T14:00:00-03:00",
        "end": "2026-06-01T15:00:00-03:00", "all_day": False, "calendar_id": "kaguya",
        "calendar_name": "Kaguya", "color": None, "context": "personal", "location": "",
        "task_id": 9, "is_virtual": False,
    }
    res, _ = _roda_meu_dia(monkeypatch, eventos=[ev])
    assert [e["task_id"] for e in res["eventos"]] == [9]
    assert res["capacity"]["agenda_min"] == 60


def test_kaguya_events_for_day_filtra_evento_e_monta_horario(monkeypatch):
    from agents.kaguya import tools_calendar as C

    itens = [
        {"id": 1, "type": "task", "title": "Tarefa comum", "due_date": "2026-06-01"},
        {"id": 2, "type": "event", "title": "Reunião", "due_date": "2026-06-01", "due_time": "10:00",
         "duration_min": 45, "context": "work"},
        {"id": 3, "type": "event", "title": "Feriado", "due_date": "2026-06-01"},
        {"id": 4, "type": "event", "title": "Já no plano", "due_date": "2026-06-01", "due_time": "09:00"},
    ]
    monkeypatch.setattr(C, "list_tasks_in_range", lambda a, b, *x, **k: itens)
    r = {e["task_id"]: e for e in T._kaguya_events_for_day("2026-06-01", {4})}
    assert set(r) == {2, 3}                      # tarefa comum e evento do plano ficam de fora
    assert r[2]["start"].startswith("2026-06-01T10:00") and r[2]["end"].startswith("2026-06-01T10:45")
    assert r[2]["context"] == "work" and r[2]["all_day"] is False
    assert r[3]["all_day"] is True and r[3]["start"] is None
