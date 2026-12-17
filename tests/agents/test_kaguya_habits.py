"""Testes da camada de lógica de hábitos da Kaguya — ``tools_habits`` (Fase 4 / fatia 014).

São testes de **integração** contra um PostgreSQL real (mesmo padrão de ``test_kaguya_tags.py``):
o valor está em comportamentos que só o banco verdadeiro exercita — a constraint
``UNIQUE (habit_id, date)`` (um check-in por dia, com upsert), o cascade ao excluir e o
soft delete por ``archived_at``. A força em si já é coberta sem banco por
``test_kaguya_habit_strength.py``; aqui validamos que a lógica lê/escreve certo.

Como rodar:
    export DATABASE_URL="postgresql://postgres:test@localhost:55432/makima_test"
    pytest tests/agents/test_kaguya_habits.py -v

Sem ``DATABASE_URL`` o módulo inteiro é **pulado** (skip).
"""

import os
from datetime import date, timedelta

import pytest

# Sem banco configurado, não há o que testar de integração: pula o módulo inteiro.
if not os.environ.get("DATABASE_URL"):
    pytest.skip("DATABASE_URL não definida — testes de integração da Kaguya pulados.", allow_module_level=True)

from agents.db import get_conn  # noqa: E402
from agents.kaguya.tz import today_sp  # noqa: E402
from agents.kaguya import tools_habits as H  # noqa: E402

# Caminho absoluto do schema (a partir deste arquivo: tests/agents/ → raiz do repo).
_SCHEMA_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "agents", "kaguya", "schema_tasks_pg.sql",
)

# Tabelas do domínio, na ordem de drop (dependentes primeiro) — igual a test_kaguya_tags.
_TASK_TABLES = (
    "habit_checkins habits task_filters task_tag_links task_tags "
    "task_recurrences tasks task_columns task_projects task_project_groups"
)


@pytest.fixture()
def clean_db():
    """Reseta as tabelas do domínio e reaplica o schema antes de cada teste.

    Cada teste começa do zero, isolado (sem hábitos nem check-ins residuais).
    """
    with open(_SCHEMA_PATH, encoding="utf-8") as f:
        schema_sql = f.read()
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(f"DROP TABLE IF EXISTS {_TASK_TABLES.replace(' ', ', ')} CASCADE")
            cur.execute(schema_sql)
    yield


# ──────────────────────────────────────────────────────────────────────────────
# CRUD
# ──────────────────────────────────────────────────────────────────────────────
def test_criar_e_listar_habito(clean_db):
    """Criar um hábito o faz aparecer na listagem com força inicial zero (sem check-ins)."""
    r = H.create_habit("Meditar", freq_num=5, freq_den=7, icon="🧘")
    assert r["status"] == "ok"
    habitos = H.list_habits()
    assert len(habitos) == 1
    assert habitos[0]["name"] == "Meditar"
    assert habitos[0]["freq_num"] == 5 and habitos[0]["freq_den"] == 7
    assert habitos[0]["consistency"] == 0         # sem check-ins → consistência zero
    assert habitos[0]["done_today"] is False


def test_frequencia_invalida_rejeitada(clean_db):
    """freq_num > freq_den é rejeitado com erro amigável (mesma invariante da CHECK)."""
    r = H.create_habit("Impossível", freq_num=8, freq_den=7)
    assert r["status"] == "error"


def test_update_parcial(clean_db):
    """Editar só o nome não mexe na frequência."""
    hid = H.create_habit("Ler", freq_num=3, freq_den=7)["id"]
    assert H.update_habit(hid, name="Ler 20 páginas")["status"] == "ok"
    h = H.get_habit(hid)
    assert h["name"] == "Ler 20 páginas"
    assert h["freq_num"] == 3 and h["freq_den"] == 7


def test_archive_some_da_listagem_mas_preserva(clean_db):
    """Arquivar (soft delete) tira o hábito da listagem, mas o histórico fica e reativa."""
    hid = H.create_habit("Correr")["id"]
    H.check_in(hid)                                  # um check-in para virar histórico
    assert H.archive_habit(hid)["status"] == "ok"
    assert H.list_habits() == []                      # sumiu da lista de ativos
    # Reativa e o check-in continua lá (força > 0).
    assert H.unarchive_habit(hid)["status"] == "ok"
    assert len(H.list_habits()) == 1


# ──────────────────────────────────────────────────────────────────────────────
# Check-ins
# ──────────────────────────────────────────────────────────────────────────────
def test_um_checkin_por_dia_upsert(clean_db):
    """Refazer o check-in do mesmo dia ATUALIZA o valor (não estoura a constraint UNIQUE)."""
    hid = H.create_habit("Ler", target_value=20, unit="páginas")["id"]
    hoje = today_sp().isoformat()
    H.check_in(hid, date_iso=hoje, value=10)
    H.check_in(hid, date_iso=hoje, value=30)          # corrige o valor do mesmo dia
    hist = H.get_habit_history(hid, today_sp().year)
    assert len(hist) == 1                              # ainda um único check-in no dia
    assert hist[0]["value"] == 30                      # com o valor atualizado
    assert hist[0]["done"] is True                     # 30 >= meta 20 → cumprido


def test_checkin_mensuravel_abaixo_da_meta_nao_conta(clean_db):
    """AC2 ao contrário: valor abaixo da meta registra o check-in mas não conta como cumprido."""
    hid = H.create_habit("Ler", target_value=20, unit="páginas")["id"]
    H.check_in(hid, value=15)                          # leu 15, meta 20
    hist = H.get_habit_history(hid, today_sp().year)
    assert hist[0]["done"] is False
    # done_today deve ser False porque a meta não foi alcançada.
    assert H.get_habit(hid)["done_today"] is False


def test_checkin_sim_nao_basta_existir(clean_db):
    """Hábito sim/não: o check-in de hoje marca done_today=True."""
    hid = H.create_habit("Meditar")["id"]
    H.check_in(hid)
    assert H.get_habit(hid)["done_today"] is True


def test_remover_checkin(clean_db):
    """Remover o check-in desfaz o cumprimento do dia."""
    hid = H.create_habit("Meditar")["id"]
    H.check_in(hid)
    assert H.remove_check_in(hid)["status"] == "ok"
    assert H.get_habit(hid)["done_today"] is False
    # Remover de novo (nada para remover) devolve erro amigável.
    assert H.remove_check_in(hid)["status"] == "error"


def test_history_filtra_por_ano(clean_db):
    """O histórico anual só traz os check-ins do ano pedido."""
    hid = H.create_habit("Meditar")["id"]
    H.check_in(hid, date_iso="2025-12-31")
    H.check_in(hid, date_iso="2026-01-01")
    assert len(H.get_habit_history(hid, 2025)) == 1
    assert len(H.get_habit_history(hid, 2026)) == 1


def test_consistencia_sobe_com_checkins_recentes(clean_db):
    """Vários check-ins seguidos elevam a consistência acima de zero (integração leitura↔motor)."""
    hid = H.create_habit("Meditar", freq_num=1, freq_den=1)["id"]
    # 10 dias seguidos até hoje.
    for i in range(10):
        H.check_in(hid, date_iso=(today_sp() - timedelta(days=i)).isoformat())
    assert H.get_habit(hid)["consistency"] > 0


# ──────────────────────────────────────────────────────────────────────────────
# Alertas de hábito no Google Calendar (spec 067) — set_habit_schedule
# ──────────────────────────────────────────────────────────────────────────────
# gcal_sync.push_habit é chamado dentro de um try/except Exception: pass (best-effort,
# igual ao padrão de gcal_sync.push_task em tools_tasks.py) — mesmo sem as bibliotecas
# Google instaladas neste ambiente, a falha do import lazy é engolida e não afeta a
# camada de lógica testada aqui.
def test_set_habit_schedule_basico(clean_db):
    """Define dois alertas e eles aparecem em get_habit, com o horário certo."""
    hid = H.create_habit("Academia")["id"]
    r = H.set_habit_schedule(hid, [
        {"weekday": "MO", "time": "07:00"},
        {"weekday": "WE", "time": "07:00"},
    ])
    assert r["status"] == "ok"

    h = H.get_habit(hid)
    schedules = {s["weekday"]: s["time"] for s in h["schedules"]}
    assert schedules == {"MO": "07:00", "WE": "07:00"}


def test_set_habit_schedule_sem_hora_aceito(clean_db):
    """Item com time=None é válido — marca o dia como evento de dia inteiro, sem erro."""
    hid = H.create_habit("Academia")["id"]
    r = H.set_habit_schedule(hid, [{"weekday": "SA", "time": None}])
    assert r["status"] == "ok"
    h = H.get_habit(hid)
    assert h["schedules"] == [{"weekday": "SA", "time": None}]


def test_set_habit_schedule_dia_duplicado_rejeitado(clean_db):
    """No máximo um horário por dia da semana — repetir o mesmo dia é erro (400, não 500)."""
    hid = H.create_habit("Academia")["id"]
    r = H.set_habit_schedule(hid, [
        {"weekday": "MO", "time": "07:00"},
        {"weekday": "MO", "time": "19:00"},
    ])
    assert r["status"] == "error"
    # Nada foi gravado (validação corre ANTES de tocar o banco).
    assert H.get_habit(hid)["schedules"] == []


def test_set_habit_schedule_dia_invalido_rejeitado(clean_db):
    """Código de dia fora de MO..SU é erro amigável, nunca um IntegrityError cru."""
    hid = H.create_habit("Academia")["id"]
    r = H.set_habit_schedule(hid, [{"weekday": "XX", "time": "07:00"}])
    assert r["status"] == "error"


def test_set_habit_schedule_horario_invalido_rejeitado(clean_db):
    """Horário fora do formato HH:MM é erro amigável."""
    hid = H.create_habit("Academia")["id"]
    r = H.set_habit_schedule(hid, [{"weekday": "MO", "time": "7am"}])
    assert r["status"] == "error"


def test_set_habit_schedule_habito_inexistente(clean_db):
    """Hábito inexistente devolve erro (não IntegrityError)."""
    r = H.set_habit_schedule(999999, [{"weekday": "MO", "time": "07:00"}])
    assert r["status"] == "error"


def test_set_habit_schedule_substitui_conjunto(clean_db):
    """Semântica de SET: a segunda chamada substitui a primeira por inteiro, não soma."""
    hid = H.create_habit("Academia")["id"]
    H.set_habit_schedule(hid, [{"weekday": "MO", "time": "07:00"}, {"weekday": "WE", "time": "07:00"}])
    H.set_habit_schedule(hid, [{"weekday": "FR", "time": "18:00"}])

    h = H.get_habit(hid)
    assert h["schedules"] == [{"weekday": "FR", "time": "18:00"}]


def test_set_habit_schedule_vazio_remove_todos(clean_db):
    """Enviar uma lista vazia remove todos os alertas do hábito."""
    hid = H.create_habit("Academia")["id"]
    H.set_habit_schedule(hid, [{"weekday": "MO", "time": "07:00"}])
    r = H.set_habit_schedule(hid, [])
    assert r["status"] == "ok"
    assert H.get_habit(hid)["schedules"] == []


def test_archive_habit_reflete_em_get_habit(clean_db):
    """Arquivar não apaga as schedules do histórico (soft delete) — só o CRUD de hábito muda."""
    hid = H.create_habit("Academia")["id"]
    H.set_habit_schedule(hid, [{"weekday": "MO", "time": "07:00"}])
    H.archive_habit(hid)
    h = H.get_habit(hid)
    assert h["schedules"] == [{"weekday": "MO", "time": "07:00"}]


def test_create_habit_com_schedules_reminder_e_duration(clean_db):
    """create_habit aceita schedules/reminder_lead_min/duration_min de uma vez."""
    r = H.create_habit(
        "Academia", schedules=[{"weekday": "MO", "time": "07:00"}],
        reminder_lead_min=15, duration_min=90,
    )
    assert r["status"] == "ok"
    h = H.get_habit(r["id"])
    assert h["schedules"] == [{"weekday": "MO", "time": "07:00"}]
    assert h["reminder_lead_min"] == 15
    assert h["duration_min"] == 90


def test_update_habit_duration_e_reminder(clean_db):
    """update_habit atualiza reminder_lead_min/duration_min; clear_duration remove a duração."""
    hid = H.create_habit("Academia")["id"]
    H.update_habit(hid, reminder_lead_min=20, duration_min=60)
    h = H.get_habit(hid)
    assert h["reminder_lead_min"] == 20
    assert h["duration_min"] == 60

    H.update_habit(hid, clear_duration=True)
    assert H.get_habit(hid)["duration_min"] is None


def test_update_habit_sem_schedules_preserva_conjunto_atual(clean_db):
    """schedules=None (não enviado) em update_habit preserva o conjunto atual — não apaga."""
    hid = H.create_habit("Academia")["id"]
    H.set_habit_schedule(hid, [{"weekday": "MO", "time": "07:00"}])
    H.update_habit(hid, name="Academia — segunda")   # não envia schedules
    h = H.get_habit(hid)
    assert h["name"] == "Academia — segunda"
    assert h["schedules"] == [{"weekday": "MO", "time": "07:00"}]


def test_consistency_nao_muda_com_schedules_ou_duration(clean_db):
    """O gate da decisão de produto: schedules/duration_min são INDEPENDENTES do score.

    Cria um hábito, faz check-ins, mede a consistência; adiciona alertas e duração;
    a consistência tem que ser EXATAMENTE a mesma — só freq_num/freq_den entram no motor.
    """
    hid = H.create_habit("Meditar", freq_num=3, freq_den=7)["id"]
    for i in range(6):
        H.check_in(hid, date_iso=(today_sp() - timedelta(days=i * 2)).isoformat())
    antes = H.get_habit(hid)["consistency"]

    H.set_habit_schedule(hid, [{"weekday": "MO", "time": "07:00"}, {"weekday": "SA", "time": None}])
    H.update_habit(hid, reminder_lead_min=30, duration_min=45)

    depois = H.get_habit(hid)["consistency"]
    assert depois == antes


# ──────────────────────────────────────────────────────────────────────────────
# Meu Dia (spec 067) — add_habit_to_my_day / remove_habit_from_my_day
# ──────────────────────────────────────────────────────────────────────────────
def test_add_habit_to_my_day_marca_in_my_day(clean_db):
    """Selecionar o hábito para o Meu Dia de hoje reflete em in_my_day na leitura."""
    hid = H.create_habit("Academia")["id"]
    assert H.get_habit(hid)["in_my_day"] is False

    r = H.add_habit_to_my_day(hid)
    assert r["status"] == "ok"
    assert H.get_habit(hid)["in_my_day"] is True


def test_add_habit_to_my_day_data_futura_nao_marca_hoje(clean_db):
    """Selecionar para uma data que NÃO é hoje não marca in_my_day (que é sempre 'hoje')."""
    hid = H.create_habit("Academia")["id"]
    futuro = (today_sp() + timedelta(days=5)).isoformat()
    H.add_habit_to_my_day(hid, date_str=futuro)
    assert H.get_habit(hid)["in_my_day"] is False


def test_remove_habit_from_my_day(clean_db):
    """Tirar do Meu Dia zera my_day_date sem arquivar o hábito."""
    hid = H.create_habit("Academia")["id"]
    H.add_habit_to_my_day(hid)
    assert H.get_habit(hid)["in_my_day"] is True

    r = H.remove_habit_from_my_day(hid)
    assert r["status"] == "ok"
    assert H.get_habit(hid)["in_my_day"] is False
    # Continua existindo e ativo — só saiu do Meu Dia.
    assert len(H.list_habits()) == 1


def test_add_habit_to_my_day_habito_arquivado_rejeitado(clean_db):
    """Hábito arquivado não pode ser adicionado ao Meu Dia."""
    hid = H.create_habit("Academia")["id"]
    H.archive_habit(hid)
    r = H.add_habit_to_my_day(hid)
    assert r["status"] == "error"
