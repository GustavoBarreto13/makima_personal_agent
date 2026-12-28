"""Widgets do Android: token próprio, rotas /api/widgets/* e as funções puras da agenda e da semana dos hábitos."""

from datetime import date, datetime, timedelta
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from webapp.backend import widget_auth as wa
from webapp.backend.main import app
from webapp.backend.routers import widgets as w

ROTA = "webapp.backend.routers.widgets"
CONTEUDO = "webapp.backend.widget_content"
EMAIL = "gustavobarreto1304@gmail.com"


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def token():
    """Token válido de um aparelho ativo (o banco é simulado)."""
    with patch.object(wa, "is_device_active", return_value=True), patch.object(wa, "ALLOWED_EMAIL", EMAIL):
        yield wa.issue_widget_token(EMAIL, "dev1")


def _h(tok):
    return {"Authorization": f"Bearer {tok}"}


# ─── token ───────────────────────────────────────────────────────────────────

def test_token_vai_e_volta(token):
    with patch.object(wa, "is_device_active", return_value=True), patch.object(wa, "ALLOWED_EMAIL", EMAIL):
        assert wa.read_widget_token(token) == {"email": EMAIL, "did": "dev1"}


def test_token_de_outro_contexto_nao_vale():
    """Um token de acesso do app (salt makima-mobile) NÃO abre os widgets."""
    from webapp.backend.mobile_auth import issue_access_token

    with pytest.raises(wa.WidgetAuthError) as exc:
        wa.read_widget_token(issue_access_token(EMAIL, "x", "dev1"))
    assert exc.value.status == 401


def test_token_de_aparelho_revogado_e_recusado():
    tok = wa.issue_widget_token(EMAIL, "dev1")
    with patch.object(wa, "is_device_active", return_value=False), pytest.raises(wa.WidgetAuthError) as exc:
        wa.read_widget_token(tok)
    assert exc.value.status == 401


def test_token_vencido_e_recusado(monkeypatch):
    tok = wa.issue_widget_token(EMAIL, "dev1")
    monkeypatch.setattr(wa, "WIDGET_MAX_AGE_SECONDS", -1)
    with patch.object(wa, "is_device_active", return_value=True), pytest.raises(wa.WidgetAuthError):
        wa.read_widget_token(tok)


def test_token_do_widget_nao_abre_o_resto_da_api(client, token):
    # Outros arquivos de teste deixam `require_user` substituído no app compartilhado: aqui precisa valer a autenticação de verdade.
    saved = dict(app.dependency_overrides)
    app.dependency_overrides.clear()
    try:
        assert client.get("/api/tasks/today", headers=_h(token)).status_code == 401
    finally:
        app.dependency_overrides.update(saved)


# ─── rotas ───────────────────────────────────────────────────────────────────

def test_rotas_exigem_token(client):
    assert client.get("/api/widgets/tasks").status_code == 401
    assert client.get("/api/widgets/habits", headers=_h("lixo")).status_code == 401


def test_emitir_token_so_no_app(client):
    from webapp.backend.deps import require_user

    app.dependency_overrides[require_user] = lambda: {"email": EMAIL, "name": "G"}  # sessão de site, sem aparelho
    try:
        assert client.post("/api/widgets/token").status_code == 400
        app.dependency_overrides[require_user] = lambda: {"email": EMAIL, "name": "G", "did": "dev1"}
        r = client.post("/api/widgets/token")
        assert r.status_code == 200 and r.json()["token"]
    finally:
        app.dependency_overrides.pop(require_user, None)


def _task(i, due=None, time=None, prio=0):
    return {"id": i, "title": f"T{i}", "due_date": due, "due_time": time, "priority": prio}


def test_lista_ordena_marca_atrasadas_e_limita(client, token):
    tasks = [_task(1, "2099-01-02"), _task(2, None), _task(3, "2000-01-01", "09:00"), _task(4, "2099-01-02", "08:00", 3)]
    with patch(f"{ROTA}._source_tasks", return_value=("Meu Dia", tasks)), patch("webapp.backend.hub_week.private_ids", return_value={3}), \
         patch("webapp.backend.hub_widgets.task_details", return_value={}):
        r = client.get("/api/widgets/tasks?source=view:myday&limit=3", headers=_h(token))
    j = r.json()
    assert r.status_code == 200
    assert [i["id"] for i in j["items"]] == [3, 4, 1]  # atrasada, depois por data/hora; sem data fica fora do corte
    assert j["total"] == 4 and j["late"] == 1 and j["items"][0]["late"] is True
    assert j["items"][0]["title"] == "Item privado" and j["items"][0]["private"] is True  # a 3 é privada: o título fica no servidor


def test_fonte_desconhecida_e_400(client, token):
    assert client.get("/api/widgets/tasks?source=banana", headers=_h(token)).status_code == 400


def test_concluir_e_idempotente(client, token):
    with patch(f"{CONTEUDO}.run_select", return_value=[{"done": True}]), patch(f"{ROTA}.tools_tasks.complete_task") as c:
        r = client.post("/api/widgets/tasks/5/complete", headers=_h(token))
    assert r.status_code == 200
    c.assert_not_called()


def test_concluir_com_subtarefas_pede_o_app(client, token):
    with patch(f"{CONTEUDO}.run_select", return_value=[{"done": False, "value": None}]), \
         patch(f"{ROTA}.tools_tasks.complete_task", return_value={"status": "ok", "needs_cascade": True}):
        assert client.post("/api/widgets/tasks/5/complete", headers=_h(token)).status_code == 409


def test_toque_atrasado_vale_no_dia_do_toque(client, token):
    """Sem internet às 23:50, enviado no dia seguinte: a ação cai no dia em que a pessoa tocou (FR-037)."""
    ontem = w.now_sp() - timedelta(days=1)
    corpo = {"day": ontem.date().isoformat(), "at": ontem.isoformat()}
    with patch(f"{CONTEUDO}.run_select", return_value=[{"done": False, "value": None}]), \
         patch(f"{ROTA}.tools_tasks.complete_task", return_value={"status": "ok"}) as concluir, \
         patch(f"{ROTA}.tools_habits.check_in", return_value={"status": "ok"}) as marcar, \
         patch(f"{ROTA}.tools_habits.remove_check_in", return_value={"status": "ok"}) as desmarcar:
        assert client.post("/api/widgets/tasks/5/complete", headers=_h(token), json=corpo).status_code == 200
        assert client.post("/api/widgets/habits/3/checkin", headers=_h(token), json=corpo).status_code == 200
        assert client.delete(f"/api/widgets/habits/3/checkin?day={corpo['day']}", headers=_h(token)).status_code == 200
        velho = {"day": (ontem - timedelta(days=9)).date().isoformat()}
        assert client.post("/api/widgets/habits/3/checkin", headers=_h(token), json=velho).status_code == 400
    assert concluir.call_args.kwargs["completed_at"] == ontem
    assert marcar.call_count == 1  # o antigo demais não gravou
    assert marcar.call_args.args[1] == desmarcar.call_args.args[1] == corpo["day"]


def test_hora_do_toque_no_futuro_e_recusada():
    agora = datetime(2026, 12, 2, 23, 58, tzinfo=w.SP_TZ)
    assert w.touch_moment(None, agora) == (agora.date(), None)  # app antigo não manda nada
    # Relógio dois minutos adiantado, já no dia seguinte: aceita.
    adiantado = agora + timedelta(minutes=3)
    assert w.touch_moment(w.Touch(day=adiantado.date(), at=adiantado), agora) == (adiantado.date(), adiantado)
    with pytest.raises(w.HTTPException):
        w.touch_moment(w.Touch(at=agora + timedelta(hours=1)), agora)


def test_reenvio_do_widget_nao_grava_duas_vezes(client, token, monkeypatch):
    """A fila reenvia com a mesma chave quando a resposta se perde: concluir, desfazer e reenviar não fecha de novo."""
    from webapp.backend import idempotency as idem

    guardado = {}
    monkeypatch.setattr(idem, "begin", lambda k, rota, email: ("replay", *guardado[k]) if k in guardado else ("run",))
    monkeypatch.setattr(idem, "finish", lambda k, status, corpo: guardado.update({k: (status, corpo)}))
    cab = {**_h(token), "Idempotency-Key": "toque-1"}
    with patch(f"{CONTEUDO}.run_select", return_value=[{"done": False, "value": None}]), \
         patch(f"{ROTA}.tools_tasks.complete_task", return_value={"status": "ok"}) as concluir:
        assert client.post("/api/widgets/tasks/5/complete", headers=cab).json()["undo"]["ref"] == 5
        assert client.post("/api/widgets/tasks/5/complete", headers=cab).json()["undo"]["ref"] == 5
    assert concluir.call_count == 1
    assert idem.is_eligible("POST", "/api/widgets/tasks/5/reopen") and idem.is_eligible("DELETE", "/api/widgets/habits/3/checkin")
    # A resposta de /token é uma credencial: nunca pode ficar guardada.
    assert not idem.is_eligible("POST", "/api/widgets/token")


def test_checkin_e_desfazer_usam_hoje(client, token):
    with patch(f"{CONTEUDO}.run_select", return_value=[]), patch(f"{ROTA}.tools_habits.check_in", return_value={"status": "ok"}) as ci, \
         patch(f"{ROTA}.tools_habits.remove_check_in", return_value={"status": "ok"}) as rm:
        assert client.post("/api/widgets/habits/3/checkin", headers=_h(token)).status_code == 200
        assert client.delete("/api/widgets/habits/3/checkin", headers=_h(token)).status_code == 200
    assert ci.call_args.args[0] == 3 and rm.call_args.args[0] == 3
    assert ci.call_args.args[1] == rm.call_args.args[1]  # o mesmo "hoje" (fuso de São Paulo)


# ─── funções puras ───────────────────────────────────────────────────────────

QUARTA = date(2026, 12, 2)  # semana: dom 29/11 … sáb 05/12


def test_semana_do_habito_sem_agenda():
    cells = w.week_cells(QUARTA, {"2026-11-29", "2026-12-01"}, set())
    assert cells == ["done", "miss", "done", "pending", "future", "future", "future"]


def test_semana_do_habito_com_agenda_marca_fora_da_agenda():
    # Agendado só seg/qua/sex; segunda sem check-in é "não feito", terça é "fora da agenda".
    cells = w.week_cells(QUARTA, set(), {"MO", "WE", "FR"})
    assert cells == ["off", "miss", "off", "pending", "off", "future", "off"]


def test_check_in_em_dia_fora_da_agenda_continua_feito():
    assert w.week_cells(QUARTA, {"2026-12-01"}, {"MO", "WE"})[2] == "done"


def test_agenda_junta_fontes_sem_duplicar_tarefas():
    tasks = [
        {"id": 1, "title": "Pagar boleto", "due_date": "2026-12-02", "due_time": "10:00"},
        {"id": 2, "title": "Feita", "due_date": "2026-12-02", "completed_at": "x"},
    ]
    hub = [
        {"cal": "kaguya", "date": "2026-12-02", "title": "Pagar boleto"},                    # duplicata da tarefa: ignorada
        {"cal": "komi", "date": "2026-12-03", "title": "Bia", "all_day": True},               # aniversário
        {"cal": "gcal:abc", "date": "2026-12-02", "title": "Reunião", "start": "2026-12-02T14:30:00-03:00"},
        {"cal": "nami", "date": "2026-12-09", "title": "fora da janela"},
    ]
    out = w.build_agenda(date(2026, 12, 2), 2, {"task", "event", "birthday", "bill", "session"}, tasks, hub)
    assert [d["date"] for d in out] == ["2026-12-02", "2026-12-03"]
    assert [(i["kind"], i["title"], i["time"]) for i in out[0]["items"]] == [("task", "Pagar boleto", "10:00"), ("event", "Reunião", "14:30")]
    assert [(i["kind"], i["title"]) for i in out[1]["items"]] == [("birthday", "Bia")]


def test_fontes_da_configuracao_viram_source_valido():
    sidebar = {
        "projects": [{"id": 1, "name": "Caixa", "is_inbox": True}, {"id": 7, "name": "Casa"}],
        "filters": [{"id": 3, "name": "Prioridade alta"}],
    }
    out = w.build_sources(sidebar, [{"name": "estudo"}], [{"key": "waiting", "name": "Aguardando"}])
    assert [s["source"] for s in out["lists"]] == ["project:7"]          # a Caixa de entrada já está nas visões
    assert [s["source"] for s in out["filters"]] == ["filter:3", "builtin:waiting"]
    assert out["tags"] == [{"source": "tag:estudo", "name": "#estudo"}]
    assert {s["source"] for s in out["views"]} == {"view:myday", "view:today", "view:next7", "view:inbox"}


def test_eventos_do_google_entram_na_agenda():
    events = [
        {"summary": "Reunião", "start": "2026-12-02T14:30:00-03:00", "end": "2026-12-02T15:00:00-03:00"},
        {"summary": "Viagem", "start": "2026-12-03", "end": "2026-12-05"},          # dia inteiro, fim exclusivo: dias 3 e 4
        {"summary": "Fora", "start": "2026-12-20T10:00:00-03:00", "end": "2026-12-20T11:00:00-03:00"},
    ]
    items = w.gcal_hub_items(events, date(2026, 12, 2), 7)
    assert [(i["date"], i["title"]) for i in items] == [("2026-12-02", "Reunião"), ("2026-12-03", "Viagem"), ("2026-12-04", "Viagem")]
    out = w.build_agenda(date(2026, 12, 2), 7, {"event"}, [], items)
    assert [(i["kind"], i["time"]) for i in out[0]["items"]] == [("event", "14:30")]
    assert out[1]["items"][0]["time"] is None  # dia inteiro


def test_compromisso_da_kaguya_e_evento_nao_tarefa():
    tasks = [{"id": 1, "title": "Consulta", "type": "event", "due_date": "2026-12-02", "due_time": "09:00"},
             {"id": 2, "title": "Pagar", "type": "task", "due_date": "2026-12-02"}]
    so_eventos = w.build_agenda(date(2026, 12, 2), 1, {"event"}, tasks, [])
    assert [i["title"] for i in so_eventos[0]["items"]] == ["Consulta"]
    so_tarefas = w.build_agenda(date(2026, 12, 2), 1, {"task"}, tasks, [])
    assert [i["title"] for i in so_tarefas[0]["items"]] == ["Pagar"]


def test_agenda_do_google_falhando_nao_derruba(client, token):
    with patch(f"{ROTA}.list_tasks_in_range", return_value=[]), patch(f"{ROTA}.aggregate", return_value={"items": [], "errors": []}),          patch("agents.kaguya.gcal.list_events", side_effect=RuntimeError("sem credencial")):
        r = client.get("/api/widgets/agenda?days=3&sources=gcal", headers=_h(token))
    assert r.status_code == 200 and r.json()["errors"] == ["gcal"]
    assert len(r.json()["days"]) == 1  # só hoje: dias vazios não vão na resposta


def test_agenda_sem_limite_de_7_dias_e_tudo_por_padrao(client, token):
    """Sem `sources` entram tarefas, Google e o hub (visíveis nas prefs do Calendário); o limite de dias é 180."""
    hub = {"items": [{"cal": "frieren", "date": "2026-12-09", "title": "Ler"}, {"cal": "violet", "date": "2026-12-09", "title": "Diário"}], "errors": []}
    with patch(f"{ROTA}.list_tasks_in_range", return_value=[]) as lt, patch(f"{ROTA}.aggregate", return_value=hub) as ag,          patch(f"{ROTA}.today_sp", return_value=date(2026, 12, 2)),          patch("agents.kaguya.gcal.list_events", return_value=[]), patch("agents.kaguya.gcal.list_calendars", return_value=[]), \
         patch("agents.kaguya.calendar_prefs.get_calendar_prefs", return_value=[]):
        r = client.get("/api/widgets/agenda?days=60", headers=_h(token))
        assert client.get("/api/widgets/agenda?days=181", headers=_h(token)).status_code == 422
    assert r.status_code == 200
    assert ag.call_args.kwargs["sources"] is None  # None = só as fontes visíveis nas prefs do usuário
    lt.assert_called_once()
    j = r.json()
    assert [d["date"] for d in j["days"]] == ["2026-12-02", "2026-12-09"]  # hoje (vazio) + o dia com itens
    assert {i["kind"] for i in j["days"][1]["items"]} == {"reading", "diary"}  # Frieren e Violet agora entram


def test_agenda_so_das_fontes_marcadas(client, token):
    with patch(f"{ROTA}.list_tasks_in_range", return_value=[]) as lt, patch(f"{ROTA}.aggregate", return_value={"items": [], "errors": []}) as ag:
        r = client.get("/api/widgets/agenda?days=7&sources=nami,komi", headers=_h(token))
    assert r.status_code == 200
    lt.assert_not_called()                                   # "tasks" desmarcado
    assert ag.call_args.kwargs["sources"] == ["komi", "nami"]  # só as do hub marcadas; sem Google


def test_calendarios_ocultos_e_escolha_do_widget():
    prefs = [{"calendar_id": "gcal:abc@group", "visible": False}, {"calendar_id": "def", "visible": True}, {"calendar_id": "nami", "visible": False}]
    hidden = w.hidden_calendars(prefs)
    assert hidden == {"gcal:abc@group", "nami"}
    # Sem escolha (ou "gcal"): vale o que o Calendário da Kaguya mostra; o oculto lá fica de fora.
    assert w.wants_gcal("abc@group", None, hidden) is False and w.wants_gcal("outro", None, hidden) is True
    assert w.wants_gcal("abc@group", {"gcal"}, hidden) is False
    # Com calendários escolhidos: só eles — e a escolha do widget vale mesmo se lá estiver oculto.
    assert w.wants_gcal("abc@group", {"gcal:abc@group"}, hidden) is True
    assert w.wants_gcal("outro", {"gcal:abc@group"}, hidden) is False


def test_fontes_da_agenda_com_cor_e_grupo():
    sources = [
        {"id": "kaguya", "name": "Kaguya", "account": "makima", "color": "oklch(0.62 0.19 290)", "visible": True},
        {"id": "nami", "name": "Nami", "account": "makima", "color": "#B04100", "visible": False},
        {"id": "gcal:cal1", "name": "Trabalho", "account": "Google", "kind": "integration", "color": "#4285F4", "visible": True},
        {"id": "gcal:hab", "name": "Kaguya · Hábitos", "account": "makima", "kind": "base", "color": None, "visible": True},
    ]
    out = {s_["id"]: s_ for s_ in w.build_agenda_sources(sources)}
    assert out["tasks"]["name"] == "Tarefas e compromissos" and out["tasks"]["color"].startswith("#")
    assert out["nami"] == {"id": "nami", "name": "Nami", "group": "Makima", "color": "#B04100", "on": False}
    assert out["gcal:cal1"]["group"] == "Google" and out["gcal:cal1"]["on"] is True
    assert out["gcal:hab"]["group"] == "Makima"  # os alertas de hábito moram na seção Makima, como na barra lateral


def test_cor_do_calendario_vira_hex():
    assert w.color_hex("#4285f4") == "#4285F4"
    assert w.color_hex("#abc") == "#AABBCC"
    assert w.color_hex("oklch(0.62 0.19 290)") == "#886BEE"
    assert w.color_hex("oklch(62% 0.19 290 / 0.5)") == "#886BEE"
    assert w.color_hex("banana") is None and w.color_hex(None) is None


def test_evento_do_google_traz_cor_horario_de_fim_e_local():
    events = [{"summary": "Reunião", "start": "2026-12-02T14:30:00-03:00", "end": "2026-12-02T15:15:00-03:00", "location": "Sala 2", "calendar_id": "cal1"}]
    items = w.gcal_hub_items(events, date(2026, 12, 2), 3, {"cal1": "#039BE5"})
    out = w.build_agenda(date(2026, 12, 2), 3, {"event"}, [], items)
    got = out[0]["items"][0]
    assert (got["time"], got["end"], got["loc"], got["color"], got["source"]) == ("14:30", "15:15", "Sala 2", "#039BE5", "gcal:cal1")


def test_atrasadas_entram_no_topo_da_agenda(client, token):
    hoje = [{"id": 1, "title": "Velha", "type": "task", "due_date": "2026-10-16", "priority": 3},
            {"id": 2, "title": "Ontem", "type": "task", "due_date": "2026-11-30"},
            {"id": 3, "title": "Evento passado", "type": "event", "due_date": "2026-11-20"},      # compromisso nunca atrasa
            {"id": 4, "title": "Feita", "type": "task", "due_date": "2026-11-01", "completed_at": "x"},
            {"id": 5, "title": "De hoje", "type": "task", "due_date": "2026-12-02"}]               # hoje não é atrasada
    with patch(f"{ROTA}.list_tasks_in_range", return_value=[]), patch(f"{ROTA}.aggregate", return_value={"items": [], "errors": []}), \
         patch(f"{ROTA}.today_sp", return_value=date(2026, 12, 2)), patch(f"{ROTA}.tools_tasks.list_tasks_today", return_value={"overdue": hoje, "today": []}), \
         patch("agents.kaguya.gcal.list_events", return_value=[]), patch("agents.kaguya.gcal.list_calendars", return_value=[]), \
         patch("agents.kaguya.calendar_prefs.get_calendar_prefs", return_value=[]), patch("webapp.backend.hub_week.private_ids", return_value=set()):
        r = client.get("/api/widgets/agenda?days=7", headers=_h(token)).json()
        sem = client.get("/api/widgets/agenda?days=7&overdue=false", headers=_h(token)).json()
        so_nami = client.get("/api/widgets/agenda?days=7&sources=nami", headers=_h(token)).json()
    assert [(t["id"], t["due"]) for t in r["overdue"]] == [(1, "2026-10-16"), (2, "2026-11-30")]  # mais antiga primeiro
    assert sem["overdue"] == [] and so_nami["overdue"] == []  # desligado, ou "tasks" desmarcado


def test_agenda_so_dos_calendarios_escolhidos(client, token):
    evs = [{"summary": "A", "start": "2026-12-02T10:00:00-03:00", "end": "2026-12-02T11:00:00-03:00", "calendar_id": "c1"},
           {"summary": "B", "start": "2026-12-02T12:00:00-03:00", "end": "2026-12-02T13:00:00-03:00", "calendar_id": "c2"}]
    with patch(f"{ROTA}.list_tasks_in_range", return_value=[]), patch(f"{ROTA}.aggregate", return_value={"items": [], "errors": []}), \
         patch(f"{ROTA}.today_sp", return_value=date(2026, 12, 2)), \
         patch("agents.kaguya.gcal.list_events", return_value=evs), patch("agents.kaguya.gcal.list_calendars", return_value=[{"id": "c1", "bg_color": "#7986CB"}]), \
         patch("agents.kaguya.calendar_prefs.get_calendar_prefs", return_value=[{"calendar_id": "gcal:c2", "visible": True, "color": "oklch(0.62 0.19 290)"}]):
        r = client.get("/api/widgets/agenda?days=3&sources=gcal:c1,gcal:c2", headers=_h(token))
        so_c2 = client.get("/api/widgets/agenda?days=3&sources=gcal:c2", headers=_h(token))
    items = r.json()["days"][0]["items"]
    assert [(i["title"], i["color"]) for i in items] == [("A", "#7986CB"), ("B", "#886BEE")]  # nativa do Google × a escolhida na Kaguya
    assert [i["title"] for i in so_c2.json()["days"][0]["items"]] == ["B"]


def test_mudar_cor_do_calendario_grava_as_prefs_da_kaguya(client, token):
    with patch("agents.kaguya.calendar_prefs.set_calendar_pref", return_value={"status": "ok"}) as sp:
        assert client.post("/api/widgets/calendars/gcal:abc@group.calendar.google.com", json={"color": "#039be5"}, headers=_h(token)).status_code == 200
        assert client.post("/api/widgets/calendars/tasks", json={"visible": False}, headers=_h(token)).status_code == 200
        assert client.post("/api/widgets/calendars/nami", json={"color": "azul"}, headers=_h(token)).status_code == 400
    assert sp.call_args_list[0].args[0] == "gcal:abc@group.calendar.google.com" and sp.call_args_list[0].kwargs["color"] == "#039BE5"
    assert sp.call_args_list[1].args[0] == "kaguya"  # "tasks" é a fonte `kaguya` do Calendário


def test_agenda_respeita_os_tipos_pedidos():
    hub = [{"cal": "komi", "date": "2026-12-02", "title": "Bia"}, {"cal": "gcal", "date": "2026-12-02", "title": "Reunião"}]
    out = w.build_agenda(date(2026, 12, 2), 1, {"event"}, [], hub)
    assert [i["title"] for i in out[0]["items"]] == ["Reunião"]


# ─── aviso silencioso ────────────────────────────────────────────────────────

def test_aviso_junta_mudancas_e_sai_no_maximo_um_por_minuto(monkeypatch):
    """Dez gravações seguidas no site viram um aviso só, sem nome nem valor, e o próximo espera um minuto."""
    from webapp.backend import widget_signal as ws

    marcados, enviados = [], []

    class Relogio:
        """Faz as vezes do timer: guarda o que foi marcado para o teste disparar na mão."""

        def __init__(self, espera, fn):
            marcados.append((espera, fn))

        def start(self):
            """Não conta tempo de verdade."""

    monkeypatch.setattr(ws.threading, "Timer", Relogio)
    monkeypatch.setattr(ws, "_last_sent", float("-inf"))
    # Um teste anterior pode ter deixado um aviso marcado: aqui começa do zero.
    monkeypatch.setattr(ws, "_timer", None)
    monkeypatch.setattr(ws, "_pending", set())
    monkeypatch.setattr("scheduler.notify_channels.push_silent", enviados.append)
    for _ in range(10):
        ws.changed(ws.sources_for("POST", "/api/tasks/5/complete"))
    ws.changed(ws.sources_for("POST", "/api/maomao/meals"))
    assert len(marcados) == 1
    marcados[0][1]()
    assert enviados == [{"kind": "widgets_changed", "sources": '["agenda", "care", "now", "tasks"]'}]
    ws.changed({"tasks"})
    assert marcados[1][0] > 55  # o segundo espera o minuto fechar
    marcados[1][1]()
    # Ler não muda nada, e o que o próprio widget grava não volta como aviso.
    assert not ws.sources_for("GET", "/api/tasks") and not ws.sources_for("POST", "/api/widgets/undo")
