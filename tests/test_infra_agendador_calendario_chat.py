"""Testes da infraestrutura que ainda não tinha teste: agendador, servidor MCP do Calendar, histórico
do chat do app e o coordinator legado.

  * ``scheduler/registry.py`` e ``scheduler/main.py`` — a lista de jobs agendados e os modos --list/--run;
  * ``mcp_servers/calendar/server.py`` — o Google Calendar (cliente simulado, nada vai ao Google);
  * ``webapp/backend/chat_store.py`` — histórico do chat (PostgreSQL real, banco temporário);
  * ``coordinator/agent.py`` — a montagem da Makima.

Como rodar:
    pytest tests/test_infra_agendador_calendario_chat.py -v
    # os testes do chat precisam de DATABASE_URL (banco descartável); sem ela são pulados.
"""

import os
import sys
from unittest.mock import MagicMock, patch

import pytest
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from scheduler import main as scheduler_main
from scheduler import registry
from scheduler.registry import JOBS, ScheduledJob, daily_at, every, weekly_at


# ─── agendador: gatilhos ──────────────────────────────────────────────────────

def test_gatilhos_usam_o_fuso_de_sao_paulo():
    # "03:00" quer dizer 03:00 em São Paulo, não no relógio do servidor (UTC).
    assert isinstance(daily_at(3, 30), CronTrigger)
    assert str(daily_at(3, 30).timezone) == "America/Sao_Paulo"
    assert str(weekly_at("sun", 20).timezone) == "America/Sao_Paulo"


def test_gatilho_diario_e_semanal_tem_os_campos_pedidos():
    campos = {c.name: str(c) for c in daily_at(3, 30).fields}
    assert campos["hour"] == "3" and campos["minute"] == "30"
    semanal = {c.name: str(c) for c in weekly_at("sun", 20, 15).fields}
    assert semanal["day_of_week"] == "sun" and semanal["hour"] == "20" and semanal["minute"] == "15"


def test_gatilho_de_intervalo_soma_horas_e_minutos():
    t = every(hours=1, minutes=30)
    assert isinstance(t, IntervalTrigger) and t.interval.total_seconds() == 5400


# ─── agendador: lista de jobs ─────────────────────────────────────────────────

def test_jobs_registrados_tem_nomes_unicos_e_funcoes_chamaveis():
    nomes = [j.name for j in JOBS]
    assert nomes and len(nomes) == len(set(nomes))
    for job in JOBS:
        assert isinstance(job, ScheduledJob) and callable(job.func) and job.description


def test_jobs_importantes_estao_agendados():
    assert {"backup_postgres", "lucy_digest", "kaguya_digest", "app_reminders"} <= {j.name for j in JOBS}


def test_job_de_alta_frequencia_e_silencioso_no_sucesso():
    # app_reminders roda a cada minuto: sem "quiet_success" seriam 1440 linhas por dia no banco.
    lembretes = next(j for j in JOBS if j.name == "app_reminders")
    assert lembretes.quiet_success is True


# ─── agendador: modos de linha de comando ─────────────────────────────────────

def test_modo_list_mostra_os_jobs_sem_tocar_no_banco(capsys):
    with patch.object(sys, "argv", ["scheduler", "--list"]), \
         patch.object(scheduler_main, "_garantir_schema", side_effect=AssertionError("não devia tocar no banco")):
        assert scheduler_main.main() == 0
    assert JOBS[0].name in capsys.readouterr().out


def test_modo_run_com_job_inexistente_devolve_1_e_lista_os_disponiveis(capsys):
    assert scheduler_main._rodar_um_job("nao_existe") == 1
    assert JOBS[0].name in capsys.readouterr().err


def test_modo_run_executa_o_job_pela_casca_de_log():
    job = JOBS[0]
    with patch.object(scheduler_main, "execute_with_logging") as executar:
        assert scheduler_main._rodar_um_job(job.name) == 0
    executar.assert_called_once_with(job)


# ─── servidor MCP do Google Calendar ──────────────────────────────────────────

@pytest.fixture
def calendario(monkeypatch):
    """Trocar o cliente do Google por um dublê e definir o calendário principal."""
    from mcp_servers.calendar import server
    monkeypatch.setenv("GOOGLE_CALENDAR_MAIN_CALENDAR_ID", "principal@exemplo.com")
    servico = MagicMock()
    with patch.object(server, "_get_service", return_value=servico):
        yield server, servico


def test_calendario_principal_exige_a_variavel_de_ambiente(monkeypatch):
    from mcp_servers.calendar import server
    monkeypatch.delenv("GOOGLE_CALENDAR_MAIN_CALENDAR_ID", raising=False)
    with pytest.raises(EnvironmentError):
        server._main_calendar_id()


def test_listar_calendarios_marca_o_principal(calendario):
    server, servico = calendario
    servico.calendarList().list().execute.return_value = {"items": [
        {"id": "principal@exemplo.com", "summary": "Meu", "accessRole": "owner"},
        {"id": "outro@exemplo.com", "summary": "Outro", "accessRole": "reader"},
    ]}
    cals = server.list_calendars()
    assert [c["is_main"] for c in cals] == [True, False]


def test_formatar_evento_aceita_dia_inteiro_e_evento_sem_titulo():
    from mcp_servers.calendar.server import _format_event
    dia_inteiro = _format_event({"id": "1", "start": {"date": "2026-12-01"}, "end": {"date": "2026-12-02"}})
    assert dia_inteiro["start"] == "2026-12-01" and dia_inteiro["summary"] == "(sem título)"
    com_hora = _format_event({"start": {"dateTime": "2026-12-01T10:00:00-03:00"}, "attendees": [{"email": "a@b.c"}]})
    assert com_hora["start"].startswith("2026-12-01T10") and com_hora["attendees"] == ["a@b.c"]


def test_criar_evento_monta_o_corpo_no_fuso_de_sao_paulo(calendario):
    server, servico = calendario
    servico.events().insert().execute.return_value = {"id": "e1", "summary": "Reunião", "htmlLink": "http://x"}
    resposta = server.create_event("Reunião", "2026-12-01T15:00:00", "2026-12-01T16:00:00",
                                   location="Sala 1", attendees=["a@b.c"])
    assert resposta == {"id": "e1", "link": "http://x", "summary": "Reunião"}
    corpo = servico.events().insert.call_args.kwargs["body"]
    assert corpo["start"]["timeZone"] == "America/Sao_Paulo"
    assert corpo["location"] == "Sala 1" and corpo["attendees"] == [{"email": "a@b.c"}]
    assert servico.events().insert.call_args.kwargs["calendarId"] == "principal@exemplo.com"


def test_remover_evento_so_age_no_calendario_principal(calendario):
    server, servico = calendario
    assert server.delete_event("e1") == {"status": "deleted", "event_id": "e1"}
    servico.events().delete.assert_called_with(calendarId="principal@exemplo.com", eventId="e1")


# ─── coordinator legado ───────────────────────────────────────────────────────

def test_makima_pode_ser_montada_com_uma_lista_reduzida_de_agentes():
    from coordinator.agent import create_makima
    makima = create_makima(sub_agents=[])
    assert makima.name == "makima" and list(makima.sub_agents) == []


def test_makima_nao_tem_ferramentas_proprias():
    # Regra do projeto: a Makima só delega; toda a lógica fica nos especialistas.
    from coordinator.agent import create_makima
    assert not create_makima(sub_agents=[]).tools


# ─── histórico do chat (PostgreSQL real) ──────────────────────────────────────

@pytest.fixture
def chat():
    """Banco temporário vazio + módulo do chat com o "já criei a tabela" zerado."""
    if not os.environ.get("DATABASE_URL"):
        pytest.skip("DATABASE_URL não definida — testes do chat pulados.")
    from tests.agents.db_testing import banco_temporario
    from webapp.backend import chat_store
    with banco_temporario("chat_pytest", []):
        chat_store._READY = False
        yield chat_store
        chat_store._READY = False


def test_chat_grava_e_lista_na_ordem_cronologica(chat):
    chat.add_message("eu@x.com", "user", "oi")
    chat.add_message("eu@x.com", "assistant", "olá!", actions=[{"tipo": "abrir", "id": 1}])
    msgs = chat.list_messages("eu@x.com")
    assert [m["role"] for m in msgs] == ["user", "assistant"]
    assert msgs[1]["actions"] == [{"tipo": "abrir", "id": 1}] and msgs[0]["actions"] == []


def test_chat_isola_o_historico_de_cada_usuario(chat):
    chat.add_message("a@x.com", "user", "segredo da A")
    assert chat.list_messages("b@x.com") == []


def test_chat_limita_a_quantidade_e_mantem_as_mais_recentes(chat):
    for i in range(5):
        chat.add_message("eu@x.com", "user", f"m{i}")
    assert [m["content"] for m in chat.list_messages("eu@x.com", limit=2)] == ["m3", "m4"]


def test_chat_limpar_apaga_so_o_historico_do_usuario(chat):
    chat.add_message("a@x.com", "user", "1")
    chat.add_message("a@x.com", "user", "2")
    chat.add_message("b@x.com", "user", "3")
    assert chat.clear_messages("a@x.com") == 2
    assert chat.list_messages("a@x.com") == [] and len(chat.list_messages("b@x.com")) == 1


def test_chat_recusa_papel_invalido(chat):
    import psycopg2
    with pytest.raises(psycopg2.errors.CheckViolation):
        chat.add_message("a@x.com", "sistema", "x")
