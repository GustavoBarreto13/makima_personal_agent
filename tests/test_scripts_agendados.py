"""Testes dos scripts que o agendador (``scheduler/``) roda sozinho: cobranças, alertas e backup.

Esses scripts mexem com dinheiro, mandam mensagem no WhatsApp e fazem backup do banco, então um erro
passa despercebido por dias. Aqui o banco, o envio de notificação, o ``pg_dump`` e o Google Cloud
Storage são trocados por dublês: o teste confere só a DECISÃO (enviar ou ficar quieto, lançar ou
avisar, sair com 0 ou 1).

Como rodar:
    pytest tests/test_scripts_agendados.py -v
"""

import json
import contextlib
from datetime import date
from unittest.mock import MagicMock, patch

import pytest

from scripts import (
    backup_postgres,
    process_recurring_charges,
    send_budget_alert,
    send_kaguya_due_reminders,
    send_monthly_report,
    send_violet_weekly_review,
    send_weekly_review_reminder,
)

HOJE = date(2026, 11, 30)


# ─── alerta de orçamento ──────────────────────────────────────────────────────

def _envelope(categoria="Mercado", gasto=95.0, limite=100.0, pct=95.0, estourado=False) -> dict:
    return {"categoria": categoria, "gasto": gasto, "limite": limite, "pct_usado": pct, "estourado": estourado}


def test_alerta_de_orcamento_distingue_passou_do_limite_de_perto_do_limite():
    texto = send_budget_alert._build_message(
        [
            _envelope("Mercado", 95, 100, 95),
            _envelope("Lazer", 120, 100, 120, estourado=True),
        ],
        today=date(2026, 11, 20),
    )
    assert "perto do limite" in texto and "passou do limite" in texto and "Lazer" in texto
    assert "Passo pequeno:" in texto
    assert "ESTOUROU" not in texto and "alerta de orçamento!" not in texto


def test_alerta_de_orcamento_fica_quieto_quando_tudo_esta_dentro_do_limite():
    status = {"status": "ok", "envelopes": [_envelope(pct=40)]}
    with patch.object(send_budget_alert, "_today_date", return_value=HOJE), \
         patch.object(send_budget_alert, "get_budget_status", return_value=status), \
         patch.object(send_budget_alert, "send_notification") as enviar:
        assert send_budget_alert.main() == 0
    enviar.assert_not_called()


def test_alerta_de_orcamento_envia_so_as_categorias_a_partir_de_90_por_cento():
    status = {"status": "ok", "envelopes": [_envelope("Mercado", pct=95), _envelope("Lazer", pct=50)]}
    with patch.object(send_budget_alert, "_today_date", return_value=HOJE), \
         patch.object(send_budget_alert, "get_budget_status", return_value=status), \
         patch.object(send_budget_alert, "send_notification", return_value=True) as enviar:
        assert send_budget_alert.main() == 0
    mensagem = enviar.call_args.args[0]
    assert "Mercado" in mensagem and "Lazer" not in mensagem


def test_alerta_de_orcamento_falha_com_1_se_o_banco_ou_o_envio_falham():
    with patch.object(send_budget_alert, "_today_date", return_value=HOJE):
        with patch.object(send_budget_alert, "get_budget_status", side_effect=RuntimeError("banco")):
            assert send_budget_alert.main() == 1
        with patch.object(send_budget_alert, "get_budget_status", return_value={"status": "error", "message": "x"}):
            assert send_budget_alert.main() == 1
        status = {"status": "ok", "envelopes": [_envelope(pct=99)]}
        with patch.object(send_budget_alert, "get_budget_status", return_value=status), \
             patch.object(send_budget_alert, "send_notification", return_value=False):
            assert send_budget_alert.main() == 1


# ─── relatório mensal ─────────────────────────────────────────────────────────

@pytest.mark.parametrize("ano, mes, esperado", [(2026, 1, "2025-12"), (2026, 12, "2026-11"), (2026, 3, "2026-02")])
def test_mes_anterior_vira_o_ano_em_janeiro(ano, mes, esperado):
    assert send_monthly_report._prev_month_str(ano, mes) == esperado


def test_ultimo_mes_fechado_e_o_mes_anterior_a_hoje():
    with patch.object(send_monthly_report, "_today_date", return_value=date(2026, 1, 15)):
        assert send_monthly_report._last_closed_month() == "2025-12"
    with patch.object(send_monthly_report, "_today_date", return_value=HOJE):
        assert send_monthly_report._last_closed_month() == "2026-10"


def test_relatorio_mensal_mostra_total_variacao_top_categorias_e_saude():
    resumos = {
        "2026-10": {"status": "ok", "total": 1100.0, "summary": {"Mercado": 600.0, "Lazer": 300.0, "Casa": 200.0}},
        "2026-09": {"status": "ok", "total": 1000.0, "summary": {}},
    }
    with patch.object(send_monthly_report, "_today_date", return_value=HOJE), \
         patch.object(send_monthly_report, "get_spending_summary", side_effect=lambda period, group_by: resumos[period]), \
         patch.object(send_monthly_report, "get_financial_health_score", return_value={"status": "ok", "score": 80, "message": "bom"}):
        texto = send_monthly_report.build_report()
    assert "R$1100.00" in texto and "+10.0%" in texto and "📈" in texto
    assert texto.index("Mercado") < texto.index("Lazer") < texto.index("Casa")      # ordenadas pelo valor
    assert "80/100" in texto


def test_relatorio_mensal_sem_mes_anterior_nao_calcula_percentual():
    resumos = {"2026-10": {"status": "ok", "total": 500.0, "summary": {}}, "2026-09": {"status": "error"}}
    with patch.object(send_monthly_report, "_today_date", return_value=HOJE), \
         patch.object(send_monthly_report, "get_spending_summary", side_effect=lambda period, group_by: resumos[period]), \
         patch.object(send_monthly_report, "get_financial_health_score", return_value={"status": "error"}):
        texto = send_monthly_report.build_report()
    assert "%" not in texto and "Saúde" not in texto


def test_relatorio_mensal_main_codigos_de_saida():
    with patch.object(send_monthly_report, "build_report", side_effect=RuntimeError("banco")):
        assert send_monthly_report.main() == 1
    with patch.object(send_monthly_report, "build_report", return_value="<b>x</b>"), \
         patch.object(send_monthly_report, "_today_date", return_value=HOJE):
        with patch.object(send_monthly_report, "send_notification", return_value=True):
            assert send_monthly_report.main() == 0
        with patch.object(send_monthly_report, "send_notification", return_value=False):
            assert send_monthly_report.main() == 1


# ─── lembrete da revisão semanal ──────────────────────────────────────────────

def test_lembrete_da_revisao_so_envia_quando_deve():
    resumo = {"should_send": True, "inbox_count": 4, "stale_waiting_count": 2}
    assert "4 item(ns) no inbox" in send_weekly_review_reminder._build_message(resumo)
    with patch.object(send_weekly_review_reminder, "get_reminder_summary", return_value={**resumo, "should_send": False}), \
         patch.object(send_weekly_review_reminder, "send_notification") as enviar:
        assert send_weekly_review_reminder.main() == 0
    enviar.assert_not_called()
    with patch.object(send_weekly_review_reminder, "get_reminder_summary", return_value=resumo):
        with patch.object(send_weekly_review_reminder, "send_notification", return_value=True):
            assert send_weekly_review_reminder.main() == 0
        with patch.object(send_weekly_review_reminder, "send_notification", return_value=False):
            assert send_weekly_review_reminder.main() == 1
    with patch.object(send_weekly_review_reminder, "get_reminder_summary", side_effect=RuntimeError("banco")):
        assert send_weekly_review_reminder.main() == 1


# ─── lembrete de vencimento da Kaguya ─────────────────────────────────────────

def test_lembrete_de_vencimento_marca_atrasada_e_mostra_a_hora():
    tarefa = {"id": 1, "title": "Pagar luz", "due_date": "2020-01-01", "due_time": "09:30", "project_name": "Casa"}
    texto = send_kaguya_due_reminders._format_task(tarefa, "2026-11-30")
    assert "Atrasada" in texto and "09:30" in texto and "Pagar luz" in texto
    hoje = {**tarefa, "due_date": "2026-11-30", "due_time": None}
    assert "Vence agora" in send_kaguya_due_reminders._format_task(hoje, "2026-11-30")


def test_lembrete_de_vencimento_so_marca_como_avisada_depois_de_enviar():
    tarefas = [{"id": 7, "title": "x", "due_date": "2026-11-30", "due_time": None, "project_name": "p"}]
    with patch.object(send_kaguya_due_reminders, "list_tasks_due_for_reminder", return_value=tarefas), \
         patch.object(send_kaguya_due_reminders, "send_notification", return_value=False), \
         patch.object(send_kaguya_due_reminders, "mark_due_reminder_sent") as marcar:
        assert send_kaguya_due_reminders.main() == 1
    # Envio falhou: NÃO marca como avisada, para tentar de novo no próximo ciclo.
    marcar.assert_not_called()
    with patch.object(send_kaguya_due_reminders, "list_tasks_due_for_reminder", return_value=tarefas), \
         patch.object(send_kaguya_due_reminders, "send_notification", return_value=True), \
         patch.object(send_kaguya_due_reminders, "mark_due_reminder_sent") as marcar:
        assert send_kaguya_due_reminders.main() == 0
    marcar.assert_called_once_with([7])


def test_lembrete_de_vencimento_sem_tarefas_ou_com_banco_fora():
    with patch.object(send_kaguya_due_reminders, "list_tasks_due_for_reminder", return_value=[]):
        assert send_kaguya_due_reminders.main() == 0
    with patch.object(send_kaguya_due_reminders, "list_tasks_due_for_reminder", side_effect=RuntimeError("x")):
        assert send_kaguya_due_reminders.main() == 1


# ─── cobranças recorrentes (assinaturas e contas fixas) ───────────────────────

def _assinatura(nome="Netflix", vencimento="2026-11-30", auto=True, valor=39.9, aviso=None) -> dict:
    return {"id": "s1", "name": nome, "valor": valor, "ciclo": "mensal", "next_billing": vencimento,
            "kind": "assinatura", "auto_lancar": auto, "last_notice_date": aviso}


def _processar(assinaturas, pago=None):
    """Rodar ``process()`` com o banco e o lançamento simulados; devolver (resumo, dml, lancar)."""
    pago = pago or {"status": "ok"}
    with patch.object(process_recurring_charges, "_today_date", return_value=HOJE), \
         patch.object(process_recurring_charges, "run_select", return_value=assinaturas), \
         patch.object(process_recurring_charges, "itens_a_pagar", return_value={}), \
         patch.object(process_recurring_charges, "run_dml") as dml, \
         patch.object(process_recurring_charges, "mark_subscription_paid", return_value=pago) as lancar:
        return process_recurring_charges.process(), dml, lancar


def test_cobranca_que_vence_hoje_e_lancada_com_a_data_devida():
    resumo, _, lancar = _processar([_assinatura(vencimento="2026-11-28")])      # atrasada 2 dias
    assert resumo["launched"] == 1
    # Lança com a data DEVIDA (28/11), não com a de hoje.
    assert lancar.call_args.kwargs["data"] == "2026-11-28"


def test_cobranca_sem_lancamento_automatico_vira_pergunta_e_grava_a_trava():
    resumo, dml, lancar = _processar([_assinatura(auto=False)])
    # Spec 092 (FR-040): a pergunta com "Paguei" entra no lugar da linha do resumo, sem aviso a mais.
    assert [p["name"] for p in resumo["perguntas"]] == ["Netflix"]
    assert resumo["pending_confirmation"] == 0 and resumo["launched"] == 0 and resumo["html"] == ""
    lancar.assert_not_called()
    dml.assert_called_once()                       # gravou last_notice_date


def test_cobranca_pendente_nao_avisa_duas_vezes_no_mesmo_dia():
    resumo, dml, _ = _processar([_assinatura(auto=False, aviso=HOJE.isoformat())])
    assert resumo["pending_confirmation"] == 0 and resumo["perguntas"] == [] and resumo["html"] == ""
    dml.assert_not_called()


def test_aviso_de_3_dias_so_acontece_a_exatamente_3_dias_do_vencimento():
    assert _processar([_assinatura(vencimento="2026-12-03")])[0]["warned_d3"] == 1
    assert _processar([_assinatura(vencimento="2026-12-04")])[0]["warned_d3"] == 0
    assert _processar([_assinatura(vencimento="2026-12-02")])[0]["warned_d3"] == 0


def test_cobranca_sem_data_de_vencimento_e_ignorada():
    resumo, _, lancar = _processar([_assinatura(vencimento=None)])
    assert resumo["html"] == ""
    lancar.assert_not_called()


def test_erro_ao_lancar_aparece_na_mensagem_e_conta_como_erro():
    resumo, _, _ = _processar([_assinatura()], pago={"status": "error", "message": "sem conta"})
    assert resumo["errors"] == 1 and "sem conta" in resumo["html"]


def test_cobrancas_main_codigos_de_saida(monkeypatch):
    # A trava "um processo por vez" precisa de banco; ela é provada em tests/agents/nami/test_ritual_pg.py.
    monkeypatch.setattr(process_recurring_charges, "_um_por_vez", contextlib.nullcontext)
    vazio = {"html": "", "launched": 0, "warned_d3": 0, "pending_confirmation": 0, "errors": 0}
    with patch.object(process_recurring_charges, "process", return_value=vazio), \
         patch.object(process_recurring_charges, "send_notification") as enviar:
        assert process_recurring_charges.main() == 0
    enviar.assert_not_called()
    com_erro = {**vazio, "html": "x", "errors": 1}
    with patch.object(process_recurring_charges, "process", return_value=com_erro), \
         patch.object(process_recurring_charges, "send_notification", return_value=True):
        assert process_recurring_charges.main() == 1            # enviou, mas houve erro de lançamento
    with patch.object(process_recurring_charges, "process", side_effect=RuntimeError("banco")):
        assert process_recurring_charges.main() == 1


# ─── revisão semanal da Violet ────────────────────────────────────────────────

def test_url_publica_vem_da_variavel_propria_ou_do_callback_do_oauth(monkeypatch):
    monkeypatch.delenv("WEBAPP_PUBLIC_URL", raising=False)
    monkeypatch.delenv("OAUTH_REDIRECT_URL", raising=False)
    assert send_violet_weekly_review._public_url() is None
    monkeypatch.setenv("OAUTH_REDIRECT_URL", "https://makima.app/auth/callback")
    assert send_violet_weekly_review._public_url() == "https://makima.app"
    monkeypatch.setenv("WEBAPP_PUBLIC_URL", "https://outro.app/")
    assert send_violet_weekly_review._public_url() == "https://outro.app"


# ─── backup do banco ──────────────────────────────────────────────────────────

def test_url_do_banco_vira_variaveis_do_pg_dump():
    env = backup_postgres._database_url_to_env("postgresql://usuario:senha@db.exemplo:5433/makima")
    assert env == {"PGHOST": "db.exemplo", "PGPORT": "5433", "PGUSER": "usuario",
                   "PGPASSWORD": "senha", "PGDATABASE": "makima"}


def test_url_do_banco_sem_porta_usa_5432_e_aceita_driver_asyncpg():
    env = backup_postgres._database_url_to_env("postgresql+asyncpg://u:p@host/db")
    assert env["PGPORT"] == "5432" and env["PGHOST"] == "host"


def test_backup_aborta_com_codigo_1_quando_o_pg_dump_falha(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@h:5432/d")
    falha = MagicMock(returncode=1, stderr="sem permissão")
    with patch.object(backup_postgres.subprocess, "run", return_value=falha), \
         patch.object(backup_postgres, "_gcs_client") as gcs:
        with pytest.raises(SystemExit) as saida:
            backup_postgres.run_backup()
    assert saida.value.code == 1
    gcs.assert_not_called()          # nada foi enviado para a nuvem


def test_backup_bem_sucedido_envia_o_arquivo_comprimido(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@h:5432/d")
    monkeypatch.setenv("GCS_BACKUP_BUCKET", "bucket-teste")

    def falso_run(cmd, **kwargs):
        # pg_dump "gera" o arquivo; gzip "comprime" (renomeia) — o teste só precisa que o .gz exista.
        if cmd[0] == "pg_dump":
            destino = next(c for c in cmd if c.startswith("--file=")).split("=", 1)[1]
            open(destino, "w").write("SELECT 1;")
            return MagicMock(returncode=0, stderr="")
        open(cmd[-1] + ".gz", "w").write("gz")
        return MagicMock(returncode=0)

    cliente = MagicMock()
    cliente.list_blobs.return_value = []
    with patch.object(backup_postgres.subprocess, "run", side_effect=falso_run), \
         patch.object(backup_postgres, "_gcs_client", return_value=cliente):
        backup_postgres.run_backup()
    blob = cliente.bucket.return_value.blob
    assert blob.call_args.args[0].startswith("backups/backup_") and blob.call_args.args[0].endswith(".sql.gz")
    blob.return_value.upload_from_filename.assert_called_once()


def test_cliente_gcs_le_as_credenciais_do_json_da_variavel(monkeypatch):
    monkeypatch.setenv("GCP_CREDENTIALS_JSON", json.dumps({"type": "service_account"}))
    monkeypatch.setenv("GCP_PROJECT_ID", "meu-projeto")
    with patch.object(backup_postgres.service_account.Credentials, "from_service_account_info") as cria, \
         patch.object(backup_postgres.storage, "Client") as cliente:
        backup_postgres._gcs_client()
    cria.assert_called_once()
    assert cliente.call_args.kwargs["project"] == "meu-projeto"
