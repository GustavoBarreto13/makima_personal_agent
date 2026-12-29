"""Testes complementares: fontes de lembretes da Kaguya, resumo de IA da Komi e a tool stub da Nami.

  * ``agents/kaguya/reminder_sources.py`` — de onde saem os lembretes por push (cada fonte é isolada:
    uma que falha nunca derruba as outras). Sem banco; as consultas são trocadas por dublês.
  * ``agents/komi/summaries.py`` — cache do resumo de IA da Memória de uma pessoa (PostgreSQL real).
  * ``agents/nami/tools_rag.py`` — tool "pendente" (a base financeira ainda não existe).

Como rodar:
    pytest tests/agents/test_kaguya_nami_komi_complementar.py -v
    # os testes do resumo da Komi precisam de DATABASE_URL (banco descartável); sem ela são pulados.
"""

import os
from datetime import date, datetime, time, timezone
from unittest.mock import patch

import pytest

from agents.kaguya import reminder_sources as fontes
from agents.nami.tools_rag import consult_financial_knowledge

# 30/11/2026 12:00 em São Paulo (15:00 UTC).
AGORA = datetime(2026, 11, 30, 15, 0, tzinfo=timezone.utc)


# ─── fontes de lembretes ──────────────────────────────────────────────────────

def test_cinco_fontes_registradas_com_nomes_unicos():
    nomes = [n for n, _ in fontes.SOURCES]
    assert nomes == ["tarefas", "habitos", "komi", "google", "resumo"]


def test_coletar_tudo_isola_a_falha_de_uma_fonte():
    def quebra(now):
        raise RuntimeError("Google fora do ar")

    fake_fontes = (("tarefas", lambda now: ["a"]), ("google", quebra), ("resumo", lambda now: ["b"]))
    with patch.object(fontes, "SOURCES", fake_fontes):
        lembretes, falhas = fontes.collect_all(AGORA)
    # As fontes boas entregaram; a ruim só foi registrada como falha.
    assert lembretes == ["a", "b"] and falhas == ["google"]


def test_tarefas_e_habitos_sem_linhas_nao_geram_lembretes():
    with patch.object(fontes, "run_select", return_value=[]):
        assert fontes.collect_tasks(AGORA) == []
        assert fontes.collect_habits(AGORA) == []


def test_consulta_de_tarefas_usa_o_dia_local_de_sao_paulo():
    # 01:00 UTC de 01/12 ainda é 22:00 de 30/11 em São Paulo (UTC-3) — "hoje" tem que ser dia 30.
    quase_meia_noite_utc = datetime(2026, 12, 1, 1, 0, tzinfo=timezone.utc)
    with patch.object(fontes, "run_select", return_value=[]) as consulta:
        fontes.collect_tasks(quase_meia_noite_utc)
    assert consulta.call_args.args[1]["hoje"] == date(2026, 11, 30)


def test_habitos_consultam_o_dia_da_semana_local():
    with patch.object(fontes, "run_select", return_value=[]) as consulta:
        fontes.collect_habits(AGORA)          # 30/11/2026 é segunda-feira
    assert consulta.call_args.args[1]["dia"] == "MO"


def test_habito_cumprido_pela_fonte_automatica_nao_avisa():
    def linha(meta):
        return [{"id": 6, "name": "Fechar o dia", "time_of_day": time(22, 15), "reminder_lead_min": 0,
                 "source_provider_id": "maomao_day", "target_value": meta, "checked_today": False}]

    def avisos(atividade, meta=None):
        with patch.object(fontes, "run_select", return_value=linha(meta)), \
                patch.object(fontes, "get_activity", return_value=atividade):
            return len(fontes.collect_habits(AGORA))

    assert avisos({"2026-11-30": 1.0}) == 0           # já cumprido: silêncio
    assert avisos({}) == 1                            # ainda aberto (ou fonte fora do ar): avisa
    assert avisos({"2026-11-30": 5.0}, meta=15) == 1  # leu 5 de 15 páginas: a meta ainda não foi batida


def test_fonte_do_google_pede_hoje_e_amanha_sem_os_calendarios_espelho():
    with patch("agents.kaguya.gcal.list_events", return_value=[]) as listar:
        assert fontes.collect_google(AGORA) == []
    assert listar.call_args.args == ("2026-11-30", "2026-12-01")
    assert "Kaguya — Hábitos" in listar.call_args.kwargs["exclude"]


def test_fonte_da_komi_olha_28_dias_a_frente():
    with patch("agents.komi.calendar_provider.list_calendar_events", return_value=[]) as listar:
        assert fontes.collect_komi(AGORA) == []
    assert listar.call_args.args == ("2026-11-30", "2026-12-28")


def test_resumo_das_730_junta_contagens_e_primeiro_compromisso():
    dados = {"today": [{"title": "Reunião", "due_time": "10:00:00"}, {"title": "Mercado", "due_time": None}],
             "overdue": [{"title": "velha"}]}
    with patch("agents.kaguya.tools_tasks.list_tasks_today", return_value=dados):
        resumo = fontes.collect_summary(AGORA)
    assert len(resumo) == 1


def test_resumo_das_730_nao_acorda_o_celular_com_dia_vazio():
    with patch("agents.kaguya.tools_tasks.list_tasks_today", return_value={"today": [], "overdue": []}):
        assert fontes.collect_summary(AGORA) == []


# ─── tool stub da Nami ────────────────────────────────────────────────────────

def test_base_de_conhecimento_financeiro_ainda_esta_pendente():
    resposta = consult_financial_knowledge("como sair das dívidas?")
    assert resposta["status"] == "pendente" and "ainda não configurada" in resposta["message"]


# ─── resumo de IA da Komi (PostgreSQL real) ───────────────────────────────────

@pytest.fixture
def komi_db():
    """Banco temporário com o schema da Komi e uma pessoa cadastrada; devolve (módulo, id da pessoa)."""
    if not os.environ.get("DATABASE_URL"):
        pytest.skip("DATABASE_URL não definida — testes do resumo da Komi pulados.")
    from agents.komi import schema, summaries
    from agents.db import run_dml, run_select
    from tests.agents.db_testing import banco_temporario
    with banco_temporario("komi_resumo_pytest", ["agents/komi/schema_pg.sql"]):
        schema.reset_for_tests()
        run_dml("INSERT INTO people (id, name, normalizado) VALUES ('p1', 'Bia', 'bia')")
        yield summaries, "p1"
        schema.reset_for_tests()


def test_resumo_inexistente_devolve_none(komi_db):
    summaries, pessoa = komi_db
    assert summaries.get_cached_summary(pessoa, "all", check_stale=False) is None


def test_salvar_e_ler_o_resumo_sem_checar_se_esta_velho(komi_db):
    summaries, pessoa = komi_db
    summaries.save_summary(pessoa, "all", {"resumo": "Amiga da faculdade"}, "hash1")
    lido = summaries.get_cached_summary(pessoa, "all", check_stale=False)
    assert lido["summary"] == {"resumo": "Amiga da faculdade"}
    assert lido["source_hash"] == "hash1" and lido["stale"] is None


def test_salvar_de_novo_substitui_o_resumo_do_mesmo_espaco(komi_db):
    summaries, pessoa = komi_db
    summaries.save_summary(pessoa, "work", {"resumo": "v1"}, "h1")
    summaries.save_summary(pessoa, "work", {"resumo": "v2"}, "h2")
    assert summaries.get_cached_summary(pessoa, "work", check_stale=False)["summary"]["resumo"] == "v2"


def test_espaco_invalido_e_recusado(komi_db):
    summaries, pessoa = komi_db
    with pytest.raises(ValueError):
        summaries.save_summary(pessoa, "ferias", {}, "h")
    assert summaries.memory_for_ai(pessoa, "ferias")["status"] == "error"


def test_resumo_fica_velho_quando_a_memoria_mudou(komi_db):
    summaries, pessoa = komi_db
    summaries.save_summary(pessoa, "all", {"resumo": "x"}, "hash-antigo")
    # A "impressão digital" da Memória de agora é outra → o resumo guardado está desatualizado.
    with patch.object(summaries, "memory_for_ai", return_value={"status": "ok", "items": []}), \
         patch.object(summaries.integration, "memory_fingerprint", return_value="hash-novo"):
        assert summaries.get_cached_summary(pessoa, "all")["stale"] is True
    with patch.object(summaries, "memory_for_ai", return_value={"status": "ok", "items": []}), \
         patch.object(summaries.integration, "memory_fingerprint", return_value="hash-antigo"):
        assert summaries.get_cached_summary(pessoa, "all")["stale"] is False


def test_limpar_resumos_apaga_todos_os_espacos_da_pessoa(komi_db):
    summaries, pessoa = komi_db
    summaries.save_summary(pessoa, "all", {"r": 1}, "h")
    summaries.save_summary(pessoa, "work", {"r": 2}, "h")
    summaries.clear_summaries(pessoa)
    assert summaries.get_cached_summary(pessoa, "all", check_stale=False) is None
    assert summaries.get_cached_summary(pessoa, "work", check_stale=False) is None
