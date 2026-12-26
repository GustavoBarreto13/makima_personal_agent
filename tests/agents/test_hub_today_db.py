"""O Hoje num PostgreSQL de verdade (spec 097, Entrega 3): o que entra como prioridade, o que fica privado e o Desfazer.

Roda num banco temporário; pula se não houver ``DATABASE_URL`` (nunca toca nos dados reais).

Execute com:
    pytest tests/agents/test_hub_today_db.py -v
"""

import os
from datetime import timedelta

import pytest

if not os.environ.get("DATABASE_URL"):
    pytest.skip("DATABASE_URL não configurada — pulando testes com banco", allow_module_level=True)

from agents.db import get_conn, run_select  # noqa: E402
from agents.kaguya import tools_focus as F  # noqa: E402
from agents.kaguya import tools_tasks as T  # noqa: E402
from agents.kaguya.tools_bulk import bulk_update_tasks, undo_bulk_update  # noqa: E402
from agents.kaguya.tz import today_sp  # noqa: E402
from tests.agents.db_testing import banco_temporario  # noqa: E402
from webapp.backend.hub_week import _resume_action, day_tasks  # noqa: E402

HOJE = today_sp().isoformat()


@pytest.fixture(scope="module", autouse=True)
def _banco():
    """Criar o banco temporário com Komi (pré-requisito), Kaguya, Mai e Marin."""
    with banco_temporario("hub_hoje_pytest", ["agents/komi/schema_pg.sql", "agents/kaguya/schema_tasks_pg.sql",
                                             "agents/mai/schema_pg.sql", "agents/marin/schema_pg.sql"]):
        yield


def _sql(comando: str, *valores) -> None:
    """Gravar direto no banco de teste."""
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(comando, valores)


def test_prioridades_do_dia_sem_saude_e_adiar_com_desfazer():
    comum = T.create_task("Revisar slides", due_date=HOJE)["id"]
    T.create_task("Abrir o arquivo", parent_id=comum)
    T.create_task("Pagar luz", due_date=HOJE)                      # pagamento abre a Nami, não vira prioridade
    privada = T.create_task("Consulta", due_date=HOJE, privada=True)["id"]
    filha = T.create_task("Levar pedido", parent_id=privada)["id"]
    _sql("UPDATE tasks SET my_day_date = %s WHERE id = %s", HOJE, filha)   # dentro de uma privada também é privada

    tarefas = day_tasks()
    assert [(t["id"], t["first_step"]) for t in tarefas] == [(comum, "Abrir o arquivo")]

    # Adiar tira do Hoje até amanhã, mesmo o que vence hoje e está no Meu Dia, sem mexer no prazo final.
    amanha = (today_sp() + timedelta(days=1)).isoformat()
    _sql("UPDATE tasks SET my_day_date = %s, deadline = %s WHERE id = %s", HOJE, HOJE, comum)
    campos = "SELECT due_date::text, start_date::text, my_day_date::text, deadline::text FROM tasks WHERE id = %s"
    antes = run_select(campos, (comum,))[0]
    adiada = bulk_update_tasks([comum], "postpone", amanha)
    assert adiada["status"] == "ok" and day_tasks() == []
    assert run_select(campos, (comum,))[0]["deadline"] == HOJE
    undo_bulk_update(adiada["undo"])
    assert run_select(campos, (comum,))[0] == antes and [t["id"] for t in day_tasks()] == [comum]


def test_comecar_por_15_minutos_nao_muda_o_padrao_e_desfazer_nao_deixa_rastro():
    sessao = F.start_session(focus_min=15, remember=False)
    assert F.get_focus_prefs()["focus_min"] == 25
    assert F.discard_session(sessao["id"])["status"] == "ok"
    assert run_select("SELECT id FROM focus_sessions") == []
    assert F.discard_session(sessao["id"])["status"] == "error"


def test_continuar_so_oferece_a_acao_que_da_para_desfazer():
    _sql("INSERT INTO series (id, title, normalizado, status) VALUES ('s', 'Série', 'serie', 'assistindo')")
    for n in (1, 2, 3):
        _sql("INSERT INTO series_episodes (id, series_id, season_number, episode_number, watched) VALUES (%s, 's', 1, %s, %s)", f"e{n}", n, n == 1)
    assert _resume_action("mai", "s")["label"] == "Vi T1 E2"
    # Com um episódio visto fora de ordem, o desfazer apagaria também o 3: melhor só abrir a série.
    _sql("UPDATE series_episodes SET watched = TRUE WHERE id = 'e3'")
    assert _resume_action("mai", "s") is None

    # Progresso vindo do MyAnimeList, sem sessões: registrar daqui perderia a contagem.
    _sql("INSERT INTO anime (id, title, normalizado, status, episodes_total, episodes_watched) VALUES ('a', 'Anime', 'anime', 'assistindo', 12, 4)")
    assert _resume_action("marin", "a") is None
    _sql("INSERT INTO watch_logs (id, anime_id, anime_title, watched_date, episodes_count) VALUES ('w', 'a', 'Anime', %s, 4)", HOJE)
    assert _resume_action("marin", "a")["payload"]["episode"] == 5


def test_desfazer_a_conclusao_reabre_as_subtarefas_que_foram_junto():
    mae = T.create_task("Arrumar a estante", due_date=HOJE)["id"]
    aberta, feita = (T.create_task(nome, parent_id=mae)["id"] for nome in ("Tirar tudo", "Limpar"))
    T.complete_task(feita)
    # Com subtarefa aberta, primeiro pergunta: nada é gravado.
    assert bulk_update_tasks([mae], "complete", "ask")["needs_cascade"] is True
    abertas = "SELECT id FROM tasks WHERE id = ANY(%s) AND completed_at IS NULL ORDER BY id"
    assert [r["id"] for r in run_select(abertas, ([mae, aberta, feita],))] == [mae, aberta]

    feito = bulk_update_tasks([mae], "complete")
    assert run_select(abertas, ([mae, aberta, feita],)) == []
    undo_bulk_update(feito["undo"])
    # Volta exatamente ao que era: a que já estava feita continua feita.
    assert [r["id"] for r in run_select(abertas, ([mae, aberta, feita],))] == [mae, aberta]
