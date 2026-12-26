"""Testes do GET /api/hub/today (nova home "Hoje") — blocos isolados, sempre HTTP 200.

Execute com:
    pytest tests/test_hub_today.py -v
"""

from unittest.mock import patch

from fastapi.testclient import TestClient

from webapp.backend.deps import require_user
from webapp.backend.main import app

# O login falso vem do fixture autouse do conftest.py raiz: nada é gravado no app ao importar.
client = TestClient(app, raise_server_exceptions=True)

R = "webapp.backend.routers.hub"


def test_today_sempre_200_mesmo_com_tudo_falhando():
    with patch(f"{R}._now_block", side_effect=RuntimeError("x")), \
         patch(f"{R}._attention_block", side_effect=RuntimeError("x")), \
         patch(f"{R}._numbers_block", side_effect=RuntimeError("x")):
        r = client.get("/api/hub/today")
    assert r.status_code == 200
    body = r.json()
    assert body["now"] == {"focus": None, "next": None}
    assert body["attention"] == [] and body["numbers"] == {}
    assert len(body["date"]) == 10


def test_today_devolve_blocos_quando_ok():
    atencao = [{"id": "overdue", "agent": "kaguya", "tone": "danger", "label": "2 tarefas vencidas", "action": "Ver", "href": "/kaguya/hoje"}]
    with patch(f"{R}._now_block", return_value={"focus": None, "next": {"title": "Reunião", "time": "14:00", "href": "/kaguya"}}), \
         patch(f"{R}._attention_block", return_value=atencao), \
         patch(f"{R}._numbers_block", return_value={"kaguya_hoje": {"v": "5", "k": "tarefas hoje", "href": "/kaguya"}}):
        body = client.get("/api/hub/today").json()
    assert body["now"]["next"]["time"] == "14:00"
    assert body["attention"] == atencao
    assert body["numbers"]["kaguya_hoje"]["v"] == "5"


def test_item_de_saude_vem_marcado_para_o_widget_esconder():
    evento = {"id": "a", "agent": "kaguya", "href": "/kaguya", "day": "2026-12-26", "time": None}
    semana = {"events": [{**evento, "title": "Tomar remédio"}, {**evento, "id": "b", "title": "Reunião"}], "resume": [], "errors": []}
    with patch("webapp.backend.hub_week.week", return_value=semana), patch("webapp.backend.hub_week.day_tasks", return_value=[]):
        body = client.get("/api/hub/today").json()
    assert [e.get("private", False) for e in body["events"]] == [True, False]


def test_attention_block_isola_cada_fonte():
    from webapp.backend.routers.hub import _attention_block

    with patch("agents.kaguya.tools_tasks.list_tasks_today", side_effect=RuntimeError("x")), \
         patch("agents.nami.tools_plan.get_month_plan", return_value={"status": "ok", "a_pagar": [
             {"kind": "conta", "id": 1, "name": "Luz", "valor": 184.0, "due": "2026-11-16", "status": "pendente"}]}), \
         patch("agents.komi.tools.upcoming_birthdays", side_effect=RuntimeError("x")):
        itens = _attention_block()
    assert len(itens) == 1 and itens[0]["agent"] == "nami" and itens[0]["label"].startswith("Luz · R$ 184")
    # "Pagar" enganava (só abre a Nami): o rótulo honesto é "Ver", e cada tipo tem ícone próprio.
    assert itens[0]["action"] == "Ver" and itens[0]["icon"] == "money"


def test_attention_block_icones_por_tipo():
    from webapp.backend.routers.hub import _attention_block

    with patch("agents.kaguya.tools_tasks.list_tasks_today", return_value={"overdue": [{}, {}], "today": []}), \
         patch("agents.nami.tools_plan.get_month_plan", return_value={"status": "ok", "a_pagar": []}), \
         patch("agents.komi.tools.upcoming_birthdays", return_value={"status": "ok", "birthdays": [
             {"person_id": "p1", "name": "Bia", "in_days": 1}]}):
        itens = {i["id"]: i for i in _attention_block()}
    assert itens["overdue"]["icon"] == "task" and itens["bday-p1"]["icon"] == "cake"
    assert itens["bday-p1"]["label"] == "Aniversário de Bia · amanhã"


def test_semana_filtra_datas_duplicatas_e_dados_privados():
    from datetime import datetime
    from webapp.backend import hub_week

    event = {"cal": "mai", "title": "T2 E3", "date": "2027-01-04", "kind": "series-episode", "ref_id": 4}
    calendar = {"sources": [{"id": "mai"}], "errors": ["komi"],
                "items": [event, event, dict(event, date="2027-01-05"), dict(event, cal="violet", title="privado")]}
    with patch.object(hub_week, "now_sp", return_value=datetime(2026, 12, 29)), \
         patch("agents.kaguya.calendar_hub.aggregate", return_value=calendar) as aggregate, \
         patch.object(hub_week, "run_select", return_value=[]):
        data = hub_week.week()
    aggregate.assert_called_once_with("2026-12-29", "2027-01-04")
    assert [e["title"] for e in data["events"]] == ["T2 E3"]
    assert data["errors"] == ["komi"]


def test_hub_nami_expoe_livre_da_semana_sem_score():
    """Card da Nami em /api/hub/summary e /api/hub/today alinha valores e rótulos com o Início."""
    from agents.nami.toolset import TOOLS
    from webapp.backend.routers.hub import _nami, _numbers_block

    def _today_nami(plano):
        with patch("agents.nami.tools_plan.get_month_plan", return_value=plano), \
             patch("agents.kaguya.tools_tasks.list_tasks_today", side_effect=RuntimeError("x")), \
             patch("agents.kaguya.tools_habits.list_habits", side_effect=RuntimeError("x")), \
             patch(f"{R}.run_select", side_effect=RuntimeError("x")), \
             patch("agents.journal.tools.get_stats", side_effect=RuntimeError("x")):
            return _numbers_block()["nami_livre"]

    # 1) No azul: mostra livre esta semana (stat) e livre no mês (stat2).
    plano_azul = {"status": "ok", "renda_total": 3000.0, "livre": 1200.0, "livre_semana": 700.0}
    with patch("agents.nami.tools_plan.get_month_plan", return_value=plano_azul):
        card = _nami()
    assert card == {
        "stat": {"v": "R$ 700", "k": "livre esta semana"},
        "stat2": {"v": "R$ 1.200", "k": "livre no mês"},
    }
    assert _today_nami(plano_azul) == {"v": "R$ 700", "k": "livre esta semana", "href": "/nami"}

    # 2) Mês estourado com renda (B3): total do mês sem sinal + rótulo igual ao Início ("passou do que entra").
    plano_estourado = {"status": "ok", "renda_total": 3000.0, "livre": -300.0, "livre_semana": -300.0}
    with patch("agents.nami.tools_plan.get_month_plan", return_value=plano_estourado):
        card_neg = _nami()
    assert card_neg["stat"] == {"v": "R$ 300", "k": "passou do que entra"}
    assert card_neg["stat2"] == {"v": "R$ 300", "k": "passou do que entra"}
    assert _today_nami(plano_estourado) == {"v": "R$ 300", "k": "passou do que entra", "href": "/nami"}

    # 3) Sem renda cadastrada (B3): valor sem sinal + "já saiu ou vai sair", sem afirmar déficit.
    plano_sem_renda = {"status": "ok", "renda_total": 0.0, "livre": -300.0, "livre_semana": -300.0}
    with patch("agents.nami.tools_plan.get_month_plan", return_value=plano_sem_renda):
        card_sr = _nami()
    assert card_sr["stat"] == {"v": "R$ 300", "k": "já saiu ou vai sair"}
    assert _today_nami(plano_sem_renda) == {"v": "R$ 300", "k": "já saiu ou vai sair", "href": "/nami"}

    # 4) Fallback sem livre_semana (B4): ambos os endpoints mostram livre do mês com rótulo "livre no mês".
    plano_sem_semana = {"status": "ok", "renda_total": 3000.0, "livre": 800.0, "livre_semana": None}
    with patch("agents.nami.tools_plan.get_month_plan", return_value=plano_sem_semana):
        card_fb = _nami()
    assert card_fb["stat"] == {"v": "R$ 800", "k": "livre no mês"}
    assert _today_nami(plano_sem_semana) == {"v": "R$ 800", "k": "livre no mês", "href": "/nami"}

    # 5) Erro no plano: travessão.
    with patch("agents.nami.tools_plan.get_month_plan", return_value={"status": "error", "message": "sem banco"}):
        card_err = _nami()
    assert card_err["stat"] == {"v": "—", "k": "livre esta semana"}
    assert card_err["stat2"] == {"v": "—", "k": "livre no mês"}

    # A tool de score usada pelo chat continua registrada e intacta.
    assert "get_financial_health_score" in [fn.__name__ for fn in TOOLS]


def test_no_maximo_tres_prioridades_e_dia_vazio_sem_cobranca():
    """Spec 097 (FR-030, FR-037): vinte tarefas viram três, contando o destaque; "dia leve" vira duas; dia vazio não inventa nada."""
    from webapp.backend.hub_focus import plan

    hoje = "2026-12-25"
    tarefas = [{"id": n, "title": f"T{n}", "due": hoje, "effort": 3, "priority": 0} for n in range(1, 19)]
    tarefas += [{"id": 19, "title": "Leve", "due": hoje, "effort": 1}, {"id": 20, "title": "Importante", "due": hoje, "effort": 3, "priority": 3}]
    r = plan(tarefas, hoje)
    assert [t["task_id"] for t in r["priorities"]] == [19, 20, 1] and r["more_count"] == 17
    assert r["first_steps"][0]["task_id"] == 19 and len(r["first_steps"]) == 3

    leve = plan(tarefas, hoje, light=True)
    assert len(leve["first_steps"]) == len(leve["priorities"]) == 2 and leve["first_steps"][0]["task_id"] == 19
    assert plan([], hoje) == {"first_steps": [], "priorities": [], "more": [], "more_count": 0}

    # Com um foco em andamento, ele ocupa o destaque: a tarefa dele não se repete e sobram duas prioridades.
    foco = plan(tarefas, hoje, focus={"task_id": 19})
    assert len(foco["priorities"]) == 2
    assert 19 not in [t["task_id"] for t in foco["priorities"] + foco["more"]] and len(foco["more"]) == 10


def test_primeiro_passo_cabe_antes_do_compromisso_e_nao_fala_em_atraso():
    from webapp.backend.hub_focus import plan

    longa = {"id": 1, "title": "Longa", "due": "2026-12-25", "duration_min": 90, "effort": 1}
    antiga = {"id": 2, "title": "Antiga", "due": "2026-11-01", "duration_min": 20}
    assert plan([longa, antiga], "2026-12-25")["first_steps"][0]["task_id"] == 1
    passo = plan([longa, antiga], "2026-12-25", free_min=30, next_time="15:00")["first_steps"][0]
    assert passo["task_id"] == 2 and passo["reason"] == "Cabe antes das 15:00"
    assert plan([antiga], "2026-12-25")["first_steps"][0]["reason"] == "Boa para começar"


def test_conta_de_saude_aparece_sem_nome():
    """Spec 097 (FR-035): dado de saúde não aparece no Hoje."""
    from webapp.backend.routers.hub import _attention_block

    contas = [{"kind": "conta", "id": 1, "name": nome, "valor": 300.0, "due": "2026-12-26", "status": "pendente"} for nome in ("Unimed", "Luz")]
    with patch("agents.kaguya.tools_tasks.list_tasks_today", return_value={"overdue": [], "today": []}), \
         patch("agents.nami.tools_plan.get_month_plan", return_value={"status": "ok", "a_pagar": contas}), \
         patch("agents.komi.tools.upcoming_birthdays", side_effect=RuntimeError("x")):
        assert [i["label"].split(" · ")[0] for i in _attention_block()] == ["Uma conta", "Luz"]


def test_filtros_do_widget_combinam_e_respeitam_o_que_e_privado():
    from datetime import date
    from webapp.backend import hub_widgets

    def tarefa(i, **extra):
        """Tarefa aberta mínima, como a Kaguya devolve."""
        return {"id": i, "title": f"Tarefa {i}", "due_date": "2026-12-26", "type": "task", **extra}

    rows = [tarefa(1), tarefa(2, due_date="2026-12-20"), tarefa(3, due_date="2026-12-27"), tarefa(4, type="event"),
            tarefa(5, start_date="2026-12-30"), tarefa(6), tarefa(7), tarefa(8, due_date=None, my_day_date="2026-12-26")]
    listas = {i: {"list": {"id": 1 if i != 7 else 2, "name": "Casa", "color": None}, "priority": 3 if i != 1 else 0, "space": "personal", "tags": []} for i in range(1, 9)}
    listas[8]["list"]["name"] = "Médicos"
    with patch.object(hub_widgets, "today_sp", return_value=date(2026, 12, 26)), \
         patch("agents.kaguya.tools_views.list_view_all", return_value=rows), \
         patch.object(hub_widgets, "task_details", return_value=listas), \
         patch("webapp.backend.hub_week.private_ids", return_value={6}):
        tudo = hub_widgets.find_tasks("hoje")
        alta = hub_widgets.find_tasks("hoje", list_id=1, priorities={3})
        semana = hub_widgets.find_tasks("semana")
    # Fora: amanhã (3), compromisso (4), adiada (5) e privada (6). A atrasada (2) entra em hoje, sem apontar atraso.
    assert sorted(i["task"] for i in tudo["items"]) == [1, 2, 7, 8] and {i["day"] for i in tudo["items"]} == {"2026-12-26"}
    assert sorted(i["task"] for i in alta["items"]) == [2, 8]
    assert 3 in [i["task"] for i in semana["items"]]
    # Lista com nome de saúde também esconde o título.
    assert [i["task"] for i in tudo["items"] if i.get("private")] == [8]
