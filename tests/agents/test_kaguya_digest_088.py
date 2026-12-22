"""Testes do digest organizador (spec 088, Fases 2 e 3): memória das sugestões e contexto do Hermes.

Dois blocos:

1. **Puro** (sempre roda): desfecho de uma sugestão, plano montado a partir do contexto, diário de ontem
   e o texto do aviso em dia sem tarefa.
2. **Integração** (pula sem ``DATABASE_URL``): gravar sugestões, registrar a resposta, avaliar o desfecho
   pelo que aconteceu na tarefa e resumir o histórico para o Hermes.

Como rodar (bloco de integração):
    export DATABASE_URL="postgresql://postgres:test@127.0.0.1:55432/makima_test"
    pytest tests/agents/test_kaguya_digest_088.py -v
"""

import os
from datetime import date, timedelta

import pytest

from agents.kaguya import digest_hermes as H
from agents.kaguya import digest_memory as M

HAS_DB = bool(os.environ.get("DATABASE_URL"))
requires_db = pytest.mark.skipif(not HAS_DB, reason="DATABASE_URL não definida — integração pulada.")
HOJE = date(2026, 12, 18)


# ── Bloco 1 — puro ──────────────────────────────────────────────────────────
def test_desfecho_concluida_no_dia_e_depois():
    """Concluída no dia da sugestão = 'concluida'; até 7 dias depois = 'concluida_depois'; mais tarde, não conta."""
    assert M.classificar_desfecho(["completed"], HOJE, HOJE) == "concluida"
    assert M.classificar_desfecho([], HOJE + timedelta(days=3), HOJE) == "concluida_depois"
    assert M.classificar_desfecho([], HOJE + timedelta(days=30), HOJE) == "sem_mudanca"


def test_desfecho_reagendada_meu_dia_e_sem_mudanca():
    """Sem conclusão: reagendou, colocou no Meu Dia ou nada mudou."""
    assert M.classificar_desfecho(["rescheduled"], None, HOJE) == "reagendada"
    assert M.classificar_desfecho(["my_day_in"], None, HOJE) == "no_meu_dia"
    assert M.classificar_desfecho([], None, HOJE) == "sem_mudanca"


def _ctx(**kw):
    """Contexto mínimo de ``build_digest_context`` para o plano."""
    base = {"today": "2026-12-18", "is_weekend": False, "events": [], "overdue": [], "today_tasks": [],
            "next_actions": [], "quick": [], "journal_notes": []}
    base.update(kw)
    return base


def _tarefa(i, **kw):
    t = {"id": i, "title": f"t{i}", "context": "personal", "type": "task", "priority": 0, "effort": 1,
         "executor": "me", "due_date": "2026-12-18"}
    t.update(kw)
    return t


def test_plano_do_digest_tem_normal_e_baixa_energia():
    """O contexto devolve os dois planos e as janelas como texto, já calculados pelo código."""
    ctx = _ctx(today_tasks=[_tarefa(1), _tarefa(2, effort=3)], overdue=[_tarefa(3, due_date="2026-12-01")])
    plano = H._montar_plano(ctx, HOJE, None)
    assert set(plano) == {"janelas", "normal", "baixa_energia"}
    assert {p["id"] for p in plano["normal"]["prioridades"]} == {1, 2}
    assert [p["id"] for p in plano["baixa_energia"]["prioridades"]] == [1]       # só a rápida
    assert [p["id"] for p in plano["normal"]["reagendar_proposta"]] == [3]       # vencida só como proposta
    assert plano["janelas"]["work"] and plano["janelas"]["livre"]


def test_evento_nao_entra_como_candidato():
    """Compromisso com hora já está na agenda: não vira prioridade."""
    ctx = _ctx(today_tasks=[_tarefa(1, type="event"), _tarefa(2)])
    assert [t["id"] for t in H._candidatos(ctx)] == [2]


def test_fim_de_semana_sem_agenda_cai_so_em_livre():
    """Sem a agenda do usuário e em fim de semana, não há janela de trabalho."""
    plano = H._montar_plano(_ctx(is_weekend=True, today_tasks=[_tarefa(1)]), HOJE, None)
    assert plano["janelas"]["work"] == []


def test_ontem_pega_so_o_dia_anterior():
    """O diário de ontem vem separado, com texto e emoções; outro dia não conta."""
    ctx = _ctx(journal_notes=[{"date": "2026-12-16", "text": "antes", "emotions": []},
                              {"date": "2026-12-17", "text": "dia pesado", "emotions": ["cansaço (4)"]}])
    assert H._ontem(ctx, HOJE) == {"data": "2026-12-17", "texto": "dia pesado", "emocoes": ["cansaço (4)"]}
    assert H._ontem(_ctx(), HOJE) is None


def test_texto_do_dia_sem_tarefa_nao_pede_resposta_por_numero():
    """Sem itens, o aviso é só a narrativa (agenda e aniversários), sem 'responda com os números'."""
    assert H._montar_texto("Dia livre.", [], responder=True) == "Dia livre."


def test_salvar_digest_aceita_lista_vazia_e_manda_a_agenda(monkeypatch):
    """Dia sem tarefa: lista vazia + texto manda o aviso (antes dava erro e o digest ficava calado)."""
    enviados = []
    monkeypatch.setattr(H, "motor", lambda job: "hermes")
    import agents.avisos.toolset as AV
    monkeypatch.setattr(AV, "enviar_aviso", lambda **kw: enviados.append(kw) or {"status": "success"})
    r = H.salvar_digest_dia([], "Hoje não tem nada marcado. Dia leve.")
    assert r["status"] == "success" and r["itens"] == 0 and r["persistido"] is False
    assert enviados and "Dia leve" in enviados[0]["texto"]


def test_salvar_digest_com_ids_inexistentes_continua_dando_erro(monkeypatch):
    """O modelo não pode inventar ids: itens preenchidos mas inválidos ainda são recusados."""
    monkeypatch.setattr(H, "motor", lambda job: "hermes")
    monkeypatch.setattr(H, "_ids_existentes", lambda ids: set())
    r = H.salvar_digest_dia([{"id": 999, "label": "x"}], "texto")
    assert r["status"] == "error"


# ── Bloco 2 — integração ────────────────────────────────────────────────────
if HAS_DB:
    from agents.db import get_conn  # noqa: E402
    from agents.kaguya import tools_tasks as T  # noqa: E402
    from agents.kaguya.tz import today_sp  # noqa: E402

    _SCHEMA_PATH = os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
        "agents", "kaguya", "schema_tasks_pg.sql",
    )
    _TASK_TABLES = (
        "kaguya_digest_itens task_activity habit_checkins habits task_filters task_tag_links task_tags task_contexts "
        "task_recurrences tasks task_columns task_projects task_project_groups"
    )


@pytest.fixture()
def banco():
    """Recria as tabelas da Kaguya e a da memória do digest antes de cada teste."""
    with open(_SCHEMA_PATH, encoding="utf-8") as f:
        schema_sql = f.read()
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(f"DROP TABLE IF EXISTS {_TASK_TABLES.replace(' ', ', ')} CASCADE")
            cur.execute(schema_sql)
    M._tabela_ok = False          # a tabela foi apagada: obriga a recriar
    yield


@requires_db
def test_registrar_e_atualizar_a_mesma_sugestao_do_dia(banco):
    """Rodar o digest de novo no mesmo dia atualiza o motivo, sem duplicar a linha."""
    tid = T.create_task("ir ao hospital")["id"]
    assert M.registrar_sugestoes("2026-12-18", [{"id": tid, "reason": "vence hoje"}]) == 1
    M.registrar_sugestoes("2026-12-18", [{"id": tid, "reason": "prazo chegando"}])
    r = M.resumo_por_tarefa([tid])
    assert r[tid]["vezes"] == 1


@requires_db
def test_sugerida_tres_vezes_sem_sair_pede_para_perguntar_o_que_trava(banco):
    """Três sugestões seguidas sem mudança ligam a marca para perguntar o que trava (sem número no texto)."""
    tid = T.create_task("ir ao hospital")["id"]
    for dia in ("2026-12-10", "2026-12-11", "2026-12-12"):
        M.registrar_sugestoes(dia, [{"id": tid, "reason": "ir"}])
    r = M.resumo_por_tarefa([tid])[tid]
    assert r["perguntar_o_que_trava"] is True and r["concluida"] is False
    # o resumo guarda só marcas e datas: nenhuma frase pronta de cobrança
    assert "adiou" not in str(r).lower()


@requires_db
def test_concluir_zera_a_marca_de_travada(banco):
    """Uma sugestão que deu certo encerra a contagem de paradas."""
    tid = T.create_task("pagar luz")["id"]
    for dia in ("2026-12-10", "2026-12-11"):
        M.registrar_sugestoes(dia, [{"id": tid}])
    M.registrar_sugestoes("2026-12-12", [{"id": tid}])
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE kaguya_digest_itens SET outcome='concluida' WHERE suggested_for='2026-12-12'")
    r = M.resumo_por_tarefa([tid])[tid]
    assert r["concluida"] is True and r["perguntar_o_que_trava"] is False


@requires_db
def test_desfecho_vem_do_que_aconteceu_na_tarefa(banco):
    """A tarefa concluída no dia da sugestão fica 'concluida'; a que nada mudou espera a janela de 7 dias."""
    feita = T.create_task("rápida")["id"]
    parada = T.create_task("parada")["id"]
    dia = today_sp()
    M.registrar_sugestoes(dia.isoformat(), [{"id": feita}, {"id": parada}])
    T.complete_task(feita)
    r = M.resolver_desfechos(hoje=dia + timedelta(days=1))
    assert r["por_desfecho"] == {"concluida": 1}                  # a parada ainda está dentro da janela
    r2 = M.resolver_desfechos(hoje=dia + timedelta(days=9))
    assert r2["por_desfecho"] == {"sem_mudanca": 1}               # passou a janela: virou sem mudança
    assert M.resolver_desfechos(hoje=dia + timedelta(days=9))["avaliadas"] == 0   # idempotente


@requires_db
def test_registrar_resposta_marca_aceitou_e_ignorou(banco):
    """'Só a 1 e 3': as aceitas ficam 'aceitou' e as outras 'ignorou'."""
    a, b = T.create_task("a")["id"], T.create_task("b")["id"]
    M.registrar_sugestoes("2026-12-18", [{"id": a}, {"id": b}])
    M.registrar_resposta("2026-12-18", [a], [a, b])
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT task_id, response FROM kaguya_digest_itens ORDER BY task_id")
            assert dict(cur.fetchall()) == {a: "aceitou", b: "ignorou"}


def test_aviso_estruturado_tem_secoes_fixas():
    """O aviso sai em seções (agenda, prioridades com esforço, janelas, aniversários) e some o que está vazio."""
    ctx = {"hoje": "2026-12-18", "fim_de_semana": False,
           "agenda": [{"summary": "Daily", "start": "2026-12-18T11:30:00-03:00", "end": "2026-12-18T12:00:00-03:00"}],
           "aniversarios": [{"name": "Bruno", "nickname": "Brunão", "in_days": 2, "turning": 27}],
           "plano": {"janelas": {"work": ["14:00-16:30"], "livre": ["19:00-23:00"]},
                     "normal": {"prioridades": [{"id": 1, "esforco": 1, "janela": "livre"}], "ia_pode_adiantar": [], "reagendar_total": 3}}}
    itens = [{"n": 1, "id": 1, "label": "Pagar luz", "reason": "vence hoje"}]
    texto = H._montar_texto("Dia leve.", itens, secoes=H._secoes_do_dia(ctx, itens))
    assert "**Sexta, 18/12**" in texto and "**Agenda**\n- 11:30" in texto and "Daily" in texto
    assert "1. **Pagar luz** _(rápida · fora do expediente)_ — vence hoje" in texto
    assert "Brunão — em 2 dias (27 anos)" in texto and "Reorganizar?" in texto
    assert "A IA pode adiantar" not in texto  # seção vazia não aparece
    assert '(ex.: "só a 1").' in texto and texto.endswith('ajusto o dia._')  # energia 1–5 opcional no fim (T031)
