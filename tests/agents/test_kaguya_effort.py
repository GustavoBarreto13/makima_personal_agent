"""Testes dos campos novos da spec 088: esforço, quem faz e hora da Data fim.

Dois blocos:

1. **Puro** (sempre roda): a validação de esforço e de "quem faz".
2. **Integração** (pula sem ``DATABASE_URL``): criar/editar, edição em lote com "Desfazer",
   herança pela próxima ocorrência de tarefa recorrente e migração das tags antigas.

Como rodar (bloco de integração):
    export DATABASE_URL="postgresql://postgres:test@127.0.0.1:55432/makima_test"
    pytest tests/agents/test_kaguya_effort.py -v
"""

import os

import pytest

from agents.kaguya import tools_tasks as T

HAS_DB = bool(os.environ.get("DATABASE_URL"))
requires_db = pytest.mark.skipif(not HAS_DB, reason="DATABASE_URL não definida — integração pulada.")


# ── Bloco 1 — puro ──────────────────────────────────────────────────────────
def test_validacao_aceita_niveis_e_vazio():
    """Esforço 1–3 ou vazio, e os três 'quem faz', passam sem erro."""
    for effort in (None, 1, 2, 3):
        for executor in ("me", "ai", "ai_me"):
            assert T._check_effort_executor(effort, executor) is None


def test_validacao_recusa_esforco_e_executor_invalidos():
    """Esforço fora de 1–3 e 'quem faz' desconhecido viram mensagem amigável."""
    assert "Esforço inválido" in T._check_effort_executor(4, "me")
    assert "Esforço inválido" in T._check_effort_executor(0, "me")
    assert "Quem faz inválido" in T._check_effort_executor(1, "robo")


# ── Bloco 2 — integração ────────────────────────────────────────────────────
if HAS_DB:
    from agents.db import get_conn  # noqa: E402
    from agents.kaguya import tools_bulk as B  # noqa: E402

    _SCHEMA_PATH = os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
        "agents", "kaguya", "schema_tasks_pg.sql",
    )
    _TASK_TABLES = (
        "habit_checkins habits task_filters task_tag_links task_tags task_contexts "
        "task_recurrences tasks task_columns task_projects task_project_groups"
    )


@pytest.fixture()
def banco() -> int:
    """Recria as tabelas da Kaguya e devolve o id do Inbox."""
    with open(_SCHEMA_PATH, encoding="utf-8") as f:
        schema_sql = f.read()
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(f"DROP TABLE IF EXISTS {_TASK_TABLES.replace(' ', ', ')} CASCADE")
            cur.execute(schema_sql)
            cur.execute("SELECT id FROM task_projects WHERE is_inbox")
            return cur.fetchone()[0]


@requires_db
def test_criar_com_esforco_e_executor(banco):
    """A tarefa nasce com esforço e 'quem faz', e a leitura devolve os dois."""
    r = T.create_task("rodar migração", effort=3, executor="ai_me")
    assert r["status"] == "ok"
    t = T.get_task(r["id"])
    assert t["effort"] == 3 and t["executor"] == "ai_me"


@requires_db
def test_padrao_sem_esforco_e_eu_faco(banco):
    """Sem informar nada: esforço vazio ('ainda não sei') e quem faz = eu."""
    t = T.get_task(T.create_task("comprar pão")["id"])
    assert t["effort"] is None and t["executor"] == "me"


@requires_db
def test_criar_recusa_valor_invalido(banco):
    """Esforço 9 e executor desconhecido são recusados antes de gravar."""
    assert T.create_task("x", effort=9)["status"] == "error"
    assert T.create_task("x", executor="robo")["status"] == "error"


@requires_db
def test_editar_e_limpar_esforco(banco):
    """update_task muda o esforço e None volta a 'ainda não sei'; omitir não mexe."""
    tid = T.create_task("ler artigo", effort=1)["id"]
    assert T.update_task(tid, effort=2)["status"] == "ok"
    assert T.get_task(tid)["effort"] == 2
    T.update_task(tid, title="ler artigo novo")          # omitido = não mexe
    assert T.get_task(tid)["effort"] == 2
    T.update_task(tid, effort=None)                      # None = limpa
    assert T.get_task(tid)["effort"] is None
    assert T.update_task(tid, executor="robo")["status"] == "error"


@requires_db
def test_hora_da_data_fim_exige_data_fim_e_cai_junto(banco):
    """A hora do prazo só existe com data fim; limpar a data fim limpa a hora."""
    assert T.create_task("a", deadline_time="18:00")["status"] == "error"
    tid = T.create_task("entregar relatório", due_date="2026-12-20", deadline="2026-12-22", deadline_time="18:00")["id"]
    assert T.get_task(tid)["deadline_time"] == "18:00"
    T.update_task(tid, deadline=None)
    assert T.get_task(tid)["deadline_time"] is None


@requires_db
def test_hora_da_data_fim_nao_muda_o_atrasada(banco):
    """A hora do prazo é só informativa: 'atrasada' continua decidida pela data (COALESCE(deadline, due_date))."""
    assert T.OVERDUE_DATE_SQL == "COALESCE(t.deadline, t.due_date)"


@requires_db
def test_lote_define_esforco_e_desfaz(banco):
    """bulk set_effort grava para várias tarefas e o Desfazer devolve o valor anterior."""
    ids = [T.create_task(f"t{i}")["id"] for i in range(3)]
    r = B.bulk_update_tasks(ids, "set_effort", 1)
    assert r["status"] == "ok" and r["affected"] == 3
    assert {T.get_task(i)["effort"] for i in ids} == {1}
    assert B.undo_bulk_update(r["undo"])["status"] == "ok"
    assert {T.get_task(i)["effort"] for i in ids} == {None}


@requires_db
def test_lote_recusa_esforco_invalido_e_nada_muda(banco):
    """Valor inválido recusa a ação inteira (tudo-ou-nada)."""
    tid = T.create_task("t")["id"]
    assert B.bulk_update_tasks([tid], "set_effort", 7)["status"] == "error"
    assert T.get_task(tid)["effort"] is None


@requires_db
def test_lote_executor_e_status_gtd(banco):
    """Lote de 'quem faz' e de status GTD; 'waiting' fica de fora do lote."""
    a, b = T.create_task("a")["id"], T.create_task("b")["id"]
    assert B.bulk_update_tasks([a, b], "set_executor", "ai")["status"] == "ok"
    assert T.get_task(a)["executor"] == "ai"
    assert B.bulk_update_tasks([a, b], "set_gtd_status", "next_action")["status"] == "ok"
    assert T.get_task(b)["gtd_status"] == "next_action"
    assert B.bulk_update_tasks([a], "set_gtd_status", "waiting")["status"] == "error"
    # tarefa aguardando não é reclassificada em massa
    T.update_task(a, gtd_status="waiting")
    assert B.bulk_update_tasks([a], "set_gtd_status", "someday")["status"] == "error"


@requires_db
def test_lote_define_contexto_e_recusa_inexistente(banco):
    """set_context aceita um @ que existe e recusa um que não existe."""
    from agents.kaguya import tools_contexts as C
    cid = C.create_context("casa")["id"]
    tid = T.create_task("lavar roupa")["id"]
    assert B.bulk_update_tasks([tid], "set_context", cid)["status"] == "ok"
    assert T.get_task(tid)["context_id"] == cid
    assert B.bulk_update_tasks([tid], "set_context", 99999)["status"] == "error"


@requires_db
def test_proxima_ocorrencia_herda_esforco_e_executor(banco):
    """A tarefa recorrente concluída gera a próxima com o mesmo esforço e 'quem faz'."""
    tid = T.create_task("regar plantas", due_date="2026-12-20", effort=1, executor="me",
                        recurrence={"rrule": "FREQ=DAILY", "mode": "fixed"})["id"]
    T.complete_task(tid)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT effort, executor FROM tasks WHERE completed_at IS NULL AND title = 'regar plantas'")
            assert cur.fetchone() == (1, "me")


@requires_db
def test_schema_migra_tags_antigas_para_esforco(banco):
    """Reaplicar o schema leva #5min → esforço 1 e #alta-energia → esforço 3 (só se vazio)."""
    r = T.create_task("trocar lâmpada", tags=["5min"])
    e = T.create_task("escrever ensaio", tags=["alta-energia"])
    with open(_SCHEMA_PATH, encoding="utf-8") as f:
        schema_sql = f.read()
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(schema_sql)                      # o schema é idempotente
    assert T.get_task(r["id"])["effort"] == 1
    assert T.get_task(e["id"])["effort"] == 3


# ── Spec 088 F0b — classificação em lote ────────────────────────────────────
@requires_db
def test_list_e_classify_tasks_em_lote_com_desfazer(banco):
    """Lista só o que falta classificar, aplica tudo-ou-nada e desfaz com undo_bulk_update."""
    from agents.kaguya import tools_bulk as B

    a = T.create_task("a")["id"]
    b = T.create_task("b")["id"]
    lote = B.list_tasks_to_classify(limit=10)
    assert {t["id"] for t in lote["tasks"]} >= {a, b}
    r = B.classify_tasks([{"id": a, "effort": 1, "gtd_status": "next_action"}, {"id": b, "executor": "ai"}])
    assert r["status"] == "ok" and r["affected"] == 2
    assert T.get_task(a)["effort"] == 1 and T.get_task(b)["executor"] == "ai"
    # tudo-ou-nada: um item inválido não grava nenhum
    assert B.classify_tasks([{"id": a, "effort": 2}, {"id": b, "effort": 9}])["status"] == "error"
    assert T.get_task(a)["effort"] == 1
    assert B.undo_bulk_update(r["undo"])["status"] == "ok"
    assert T.get_task(a)["effort"] is None and T.get_task(b)["executor"] == "me"


@requires_db
def test_ensure_default_contexts_e_idempotente(banco):
    """Cria casa/escritório/celular uma vez; rodar de novo não duplica."""
    from agents.kaguya import tools_contexts as C

    assert C.ensure_default_contexts()["created"] == ["casa", "escritório", "celular"]
    assert C.ensure_default_contexts()["created"] == []
