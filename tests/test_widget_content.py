"""Widgets do Android com banco de verdade: Desfazer, privacidade e a hora do toque (spec 098).

Precisa de um banco descartável:
    export DATABASE_URL="postgresql://postgres:<senha>@127.0.0.1:<porta>/postgres"
"""

import json
import os
from datetime import timedelta

import pytest

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL não definida — precisa de um banco descartável")

EMAIL = "teste@exemplo.com"


@pytest.fixture
def banco():
    """Devolver uma função que roda SQL no banco de teste, já com as tabelas da Maomao."""
    from agents.db import run_dml, run_select
    from agents.maomao.tools import ensure_schema

    ensure_schema()
    # O banco é descartável, mas pode ser reusado entre rodadas: sobra de ontem não pode mudar o resultado de hoje.
    for tabela in ("maomao_meals", "maomao_hydration_logs", "maomao_bottles", "tasks", "anime", "quick_captures"):
        if run_select("SELECT to_regclass(%(t)s) IS NOT NULL AS ok", {"t": tabela})[0]["ok"]:
            run_dml(f"TRUNCATE {tabela} CASCADE")
    return lambda sql, params=None: (run_select if sql.lstrip().upper().startswith("SELECT") else run_dml)(sql, params or {})


def _undo(feito):
    """Desfazer como o celular faz: o `undo` vai e volta como JSON, sem ninguém olhar dentro."""
    from webapp.backend import widget_content as c

    return c.undo(EMAIL, **json.loads(json.dumps(feito["undo"])))


def test_desfazer_recorrente_nao_deixa_duas_abertas(banco):
    from agents.kaguya.tools_tasks import create_task, set_recurrence, update_task
    from webapp.backend import widget_content as c

    hoje = c.today_sp().isoformat()
    tarefa = create_task(title="Regar as plantas", due_date=hoje)["id"]
    set_recurrence(tarefa, "FREQ=DAILY")
    abertas = lambda: [r["id"] for r in banco("SELECT id FROM tasks WHERE title = 'Regar as plantas' AND completed_at IS NULL AND deleted_at IS NULL")]

    feito = c.complete_task(tarefa, None)
    assert len(abertas()) == 1 and abertas() != [tarefa]
    _undo(feito)
    assert abertas() == [tarefa]
    _undo(feito)  # repetir não muda nada
    assert abertas() == [tarefa]

    # A repetição voltou junto: concluir de novo ainda cria a próxima. Mexida, ela impede o Desfazer.
    feito = c.complete_task(tarefa, None)
    proxima = abertas()[0]
    update_task(proxima, title="Regar as plantas", description="com adubo")
    with pytest.raises(c.WidgetError) as recusa:
        _undo(feito)
    assert recusa.value.status == 409 and abertas() == [proxima]


def test_maomao_so_mostra_o_combinado_e_respeita_o_dia_do_toque(banco):
    from agents.maomao import tools as maomao
    from webapp.backend import widget_content as c

    garrafa = maomao.create_bottle(1000, "Grande")["bottle"]["id"]
    maomao.log_meal(block="janta", title="Sopa secreta", status="planejado", notes="nota secreta")
    maomao.log_symptom(dor=2)

    plano = c.note_meal("janta", None, c.today_sp(), None)
    assert plano["undo"]["before"]["planned"]
    agua = c.note_water(garrafa, 0.5, c.today_sp(), None)
    visto = c.care()
    assert set(visto) == {"day", "blocks", "water_ml", "bottles", "updated_at"}
    assert {b["block"]: b["state"] for b in visto["blocks"]}["janta"] == "noted" and visto["water_ml"] == 500
    assert "secret" not in json.dumps(visto)
    _undo(plano)
    _undo(agua)
    visto = c.care()
    assert {b["block"]: b["state"] for b in visto["blocks"]}["janta"] == "planned" and visto["water_ml"] == 0

    # Toque de ontem às 23:50, enviado hoje: cai em ontem.
    ontem = (c.now_sp() - timedelta(days=1)).replace(hour=23, minute=50, second=0, microsecond=0)
    feito = c.note_meal("almoco", "metade", ontem.date(), ontem)
    linha = banco("SELECT day, eaten_at FROM maomao_meals WHERE id = %(id)s", {"id": feito["undo"]["ref"]})[0]
    assert linha["day"] == ontem.date() and linha["eaten_at"] == ontem
    # A pessoa completou a refeição no app: o Desfazer não pode levar isso embora.
    maomao.update_meal(feito["undo"]["ref"], title="Arroz")
    with pytest.raises(c.WidgetError) as recusa:
        _undo(feito)
    assert recusa.value.status == 409


def test_habito_volta_ao_valor_que_tinha(banco):
    from agents.kaguya.tools_habits import check_in, create_habit
    from webapp.backend import widget_content as c

    habito = create_habit("Ler um pouco")["id"]
    dia = c.today_sp()
    _undo(c.set_habit(habito, dia, True))
    assert not banco("SELECT 1 FROM habit_checkins WHERE habit_id = %(id)s", {"id": habito})
    check_in(habito, dia.isoformat(), 12)
    _undo(c.set_habit(habito, dia, True))
    assert float(banco("SELECT value FROM habit_checkins WHERE habit_id = %(id)s", {"id": habito})[0]["value"]) == 12
    _undo(c.set_habit(habito, dia, False))
    assert float(banco("SELECT value FROM habit_checkins WHERE habit_id = %(id)s", {"id": habito})[0]["value"]) == 12


def test_meu_dia_esconde_saude_e_limita_prioridades(banco):
    from agents.kaguya.tools_tasks import create_task
    from webapp.backend import widget_content as c

    hoje = c.today_sp()
    for n in range(5):
        create_task(title=f"Coisa {n}", due_date=hoje.isoformat())
    create_task(title="Consulta com a gastro", due_date=hoje.isoformat(), priority=3)
    create_task(title="Remédio da noite", due_date=(hoje + timedelta(days=1)).isoformat())
    dia = c.day()
    assert len(dia["priorities"]) == 3 and dia["more_count"] >= 3
    texto = json.dumps(dia, ensure_ascii=False)
    assert "gastro" not in texto and "Remédio" not in texto and texto.count("Item privado") == 2


def test_foco_captura_e_episodio_vao_e_voltam(banco):
    from webapp.backend import widget_content as c

    inicio = c.start_focus(None, 15, None)
    assert inicio["focus"]["minutes"] == 15
    with pytest.raises(c.WidgetError):  # só um foco por vez
        c.start_focus(None, 15, None)
    # O celular toca nos dois fins. Parado há 10 minutos, `ends_at - paused_at` ainda é o que faltava ao parar.
    c.pause_focus(inicio["focus"]["id"], True)
    banco("UPDATE focus_sessions SET started_at = NOW() - INTERVAL '12 minutes', paused_at = NOW() - INTERVAL '10 minutes' WHERE id = %(id)s", {"id": inicio["focus"]["id"]})
    hora = {k: c.datetime.fromisoformat(c.focus()[k]) for k in ("ends_at", "break_ends_at", "paused_at")}
    assert (hora["ends_at"] - hora["paused_at"]).total_seconds() == 13 * 60
    assert hora["break_ends_at"] > hora["ends_at"]
    fim = c.finish_focus(inicio["focus"]["id"])
    assert c.focus() is None
    _undo(fim)
    _undo(inicio)
    assert c.focus() is None

    # Sem internet só vai o texto: "amanhã" conta a partir do dia do toque.
    ontem = c.today_sp() - timedelta(days=1)
    feito = c.capture(EMAIL, "chave-1", "task", None, "Comprar café amanhã", ontem)
    linha = banco("SELECT id, title, due_date FROM tasks WHERE title ILIKE 'comprar café'")[0]
    assert linha["due_date"] == c.today_sp()
    assert c.capture(EMAIL, "chave-1", "task", None, "Comprar café amanhã", ontem)["undo"] == feito["undo"]  # reenvio não duplica
    _undo(feito)
    assert not banco("SELECT 1 FROM tasks WHERE id = %(id)s AND deleted_at IS NULL", {"id": linha["id"]})

    # O dia do widget (Meu dia, Agenda) só vale quando a pessoa não escreveu outro.
    dia = {"due_date": ontem.isoformat()}
    feito = c.capture(EMAIL, "chave-2", "task", dia, "Lavar a louça", ontem)
    assert banco("SELECT due_date FROM tasks WHERE title ILIKE 'lavar a louça'")[0]["due_date"] == ontem
    _undo(feito)
    _undo(c.capture(EMAIL, "chave-3", "task", dia, "Regar as plantas amanhã", ontem))
    assert banco("SELECT due_date FROM tasks WHERE title ILIKE 'regar as plantas'")[0]["due_date"] == c.today_sp()

    banco("INSERT INTO anime (id, title, normalizado, status, episodes_watched, episodes_total) VALUES ('a1', 'Um anime', 'um anime', 'assistindo', 0, 12) ON CONFLICT DO NOTHING")
    obra = next(i for i in c.works({"marin"})["items"] if i["ref"] == "a1")
    feito = c.advance("marin", "a1", obra["action"]["from"], c.today_sp())
    with pytest.raises(c.WidgetError) as recusa:  # o widget antigo não soma por cima
        c.advance("marin", "a1", obra["action"]["from"], c.today_sp())
    assert recusa.value.status == 409
    _undo(feito)
    assert next(i for i in c.works({"marin"})["items"] if i["ref"] == "a1")["progress"] == "Episódio 0 de 12"


def test_grade_do_mes_comeca_no_domingo():
    from webapp.backend.widget_content import month_window

    inicio, dias = month_window("2026-02")  # fevereiro de 2026 cabe em 4 semanas exatas
    assert inicio.isoformat() == "2026-02-01" and dias == 28
    assert month_window("2026-08")[1] == 42
