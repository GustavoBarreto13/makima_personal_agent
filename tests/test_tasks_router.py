"""Testes do router de tarefas (webapp/backend/routers/tasks.py).

Usa o TestClient do FastAPI e **mocka** as funções da camada de lógica
(``agents.kaguya.tools_*``) — não toca no banco. O foco é o contrato HTTP:
roteamento, parsing de body Pydantic, mapeamento status→HTTP e o caso especial
do ``needs_cascade`` (que NÃO pode virar 400).

Execute com:
    pytest tests/test_tasks_router.py -v
"""

from unittest.mock import patch

from fastapi.testclient import TestClient

from webapp.backend.main import app
from webapp.backend.deps import require_user


# Autenticação: substitui require_user por um usuário fixo (sem cookie real).
def _mock_user():
    """Retorna um usuário de teste (evita exigir cookie assinado)."""
    return {"email": "test@example.com", "name": "Test User"}


app.dependency_overrides[require_user] = _mock_user
client = TestClient(app, raise_server_exceptions=True)

# Prefixo do router de tarefas (registrado em main.py).
_BASE = "/api/tasks"


# ─────────────────────────────────────────────────────────────────────────────
# Listagens (não passam por _check_result — retornam dado direto)
# ─────────────────────────────────────────────────────────────────────────────
@patch("webapp.backend.routers.tasks.get_sidebar")
def test_get_sidebar(mock_sidebar):
    """GET /sidebar retorna o payload da sidebar (listagem, sem 'status')."""
    mock_sidebar.return_value = {"groups": [], "projects": [{"id": 1, "name": "Inbox", "is_inbox": True}]}
    resp = client.get(f"{_BASE}/sidebar")
    assert resp.status_code == 200
    assert resp.json()["projects"][0]["name"] == "Inbox"


@patch("webapp.backend.routers.tasks.list_tasks")
def test_list_tasks(mock_list):
    """GET / lista as tarefas de uma lista."""
    mock_list.return_value = [{"id": 10, "title": "t", "subtasks": []}]
    resp = client.get(f"{_BASE}?project_id=1")
    assert resp.status_code == 200
    assert resp.json()[0]["id"] == 10
    mock_list.assert_called_once_with(1, False, False)   # adiadas ficam de fora por padrão (spec 075)


@patch("webapp.backend.routers.tasks.list_tasks")
def test_list_tasks_include_deferred(mock_list):
    """GET /?include_deferred=true traz também as adiadas."""
    mock_list.return_value = []
    resp = client.get(f"{_BASE}?project_id=1&include_deferred=true")
    assert resp.status_code == 200
    mock_list.assert_called_once_with(1, False, True)


@patch("webapp.backend.routers.tasks.list_tasks_today")
def test_today(mock_today):
    """GET /today retorna {overdue, today}."""
    mock_today.return_value = {"overdue": [], "today": []}
    resp = client.get(f"{_BASE}/today")
    assert resp.status_code == 200
    assert "overdue" in resp.json() and "today" in resp.json()


# ─────────────────────────────────────────────────────────────────────────────
# Mutações felizes (status ok → 200/201)
# ─────────────────────────────────────────────────────────────────────────────
@patch("webapp.backend.routers.tasks.create_task")
def test_create_task_ok(mock_create):
    """POST / cria tarefa e devolve 201."""
    mock_create.return_value = {"status": "ok", "id": 42, "project_id": 1}
    resp = client.post(_BASE, json={"title": "nova", "priority": 2})
    assert resp.status_code == 201
    assert resp.json()["id"] == 42
    # exclude_unset garante que só os campos enviados chegam à tool
    mock_create.assert_called_once_with(allow_empty_title=True, title="nova", priority=2)


@patch("webapp.backend.routers.tasks.create_project")
def test_create_project_ok(mock_create):
    """POST /projects cria lista e devolve 201."""
    mock_create.return_value = {"status": "ok", "id": 5}
    resp = client.post(f"{_BASE}/projects", json={"name": "Casa"})
    assert resp.status_code == 201
    assert resp.json()["id"] == 5


@patch("webapp.backend.routers.tasks.update_task")
def test_update_task_ok(mock_update):
    """PATCH /{id} edita e devolve 200."""
    mock_update.return_value = {"status": "ok"}
    resp = client.patch(f"{_BASE}/42", json={"priority": 3})
    assert resp.status_code == 200
    mock_update.assert_called_once_with(42, priority=3)


# ─────────────────────────────────────────────────────────────────────────────
# Caso especial: needs_cascade NÃO vira 400
# ─────────────────────────────────────────────────────────────────────────────
@patch("webapp.backend.routers.tasks.complete_task")
def test_complete_needs_cascade_is_200(mock_complete):
    """POST /{id}/complete com subtarefas abertas → 200 + needs_cascade (não 400)."""
    mock_complete.return_value = {"status": "error", "needs_cascade": True, "open_subtasks": 2, "message": "..."}
    resp = client.post(f"{_BASE}/42/complete", json={})
    assert resp.status_code == 200
    assert resp.json()["needs_cascade"] is True


@patch("webapp.backend.routers.tasks.complete_task")
def test_complete_ok(mock_complete):
    """POST /{id}/complete sem subtarefas → 200 ok."""
    mock_complete.return_value = {"status": "ok", "message": "Tarefa concluída."}
    resp = client.post(f"{_BASE}/42/complete", json={"cascade": True})
    assert resp.status_code == 200
    # Agora a tool recebe também end_series (default False).
    mock_complete.assert_called_once_with(42, True, False)


# ─────────────────────────────────────────────────────────────────────────────
# Erros de negócio → 400 com mensagem em português
# ─────────────────────────────────────────────────────────────────────────────
@patch("webapp.backend.routers.tasks.delete_project")
def test_delete_inbox_is_400(mock_delete):
    """DELETE /projects/{id} no Inbox → 400 (indelével)."""
    mock_delete.return_value = {"status": "error", "message": "O Inbox não pode ser excluído."}
    resp = client.delete(f"{_BASE}/projects/1?mode=move_to_inbox")
    assert resp.status_code == 400
    assert "Inbox" in resp.json()["detail"]


@patch("webapp.backend.routers.tasks.create_task")
def test_create_task_nonexistent_project_is_400(mock_create):
    """POST / com lista inexistente → 400."""
    mock_create.return_value = {"status": "error", "message": "Lista não encontrada."}
    resp = client.post(_BASE, json={"title": "x", "project_id": 999})
    assert resp.status_code == 400


def test_delete_project_requires_mode():
    """DELETE /projects/{id} sem ?mode= → 422 (query obrigatória do Pydantic/FastAPI)."""
    resp = client.delete(f"{_BASE}/projects/5")
    assert resp.status_code == 422


@patch("webapp.backend.routers.tasks.reorder_task")
def test_reorder_ok(mock_reorder):
    """POST /{id}/position reordena e devolve 200."""
    mock_reorder.return_value = {"status": "ok", "position": 1500}
    resp = client.post(f"{_BASE}/42/position", json={"after_id": 10, "before_id": 11})
    assert resp.status_code == 200
    mock_reorder.assert_called_once_with(42, 10, 11)


@patch("webapp.backend.routers.tasks.restore_task")
def test_restore_ok(mock_restore):
    """POST /{id}/restore restaura e devolve 200."""
    mock_restore.return_value = {"status": "ok"}
    resp = client.post(f"{_BASE}/42/restore")
    assert resp.status_code == 200


# ─────────────────────────────────────────────────────────────────────────────
# Recorrência (fatia 012): recurrence no body, end_series, scope, endpoints próprios
# ─────────────────────────────────────────────────────────────────────────────
@patch("webapp.backend.routers.tasks.create_task")
def test_create_task_with_recurrence(mock_create):
    """POST / com recurrence aninhada → a tool recebe o dict {rrule, mode}."""
    mock_create.return_value = {"status": "ok", "id": 7, "project_id": 1}
    body = {"title": "aluguel", "due_date": "2026-06-05",
            "recurrence": {"rrule": "FREQ=MONTHLY;BYMONTHDAY=5", "mode": "fixed"}}
    resp = client.post(_BASE, json=body)
    assert resp.status_code == 201
    # O modelo aninhado vira dict no model_dump → a tool recebe recurrence como dict.
    mock_create.assert_called_once_with(
        allow_empty_title=True, title="aluguel", due_date="2026-06-05",
        recurrence={"rrule": "FREQ=MONTHLY;BYMONTHDAY=5", "mode": "fixed"},
    )


@patch("webapp.backend.routers.tasks.create_task")
def test_create_task_with_column(mock_create):
    """POST / com column_id → a tool recebe a coluna (criar direto no Kanban)."""
    mock_create.return_value = {"status": "ok", "id": 9, "project_id": 3}
    resp = client.post(_BASE, json={"title": "no board", "project_id": 3, "column_id": 8})
    assert resp.status_code == 201
    mock_create.assert_called_once_with(allow_empty_title=True, title="no board", project_id=3, column_id=8)


@patch("webapp.backend.routers.tasks.complete_task")
def test_complete_end_series(mock_complete):
    """POST /{id}/complete com end_series=true encerra a série."""
    mock_complete.return_value = {"status": "ok", "generated_task_id": None, "series_ended": True}
    resp = client.post(f"{_BASE}/42/complete", json={"end_series": True})
    assert resp.status_code == 200
    mock_complete.assert_called_once_with(42, False, True)


@patch("webapp.backend.routers.tasks.complete_task")
def test_complete_recurring_returns_generated(mock_complete):
    """POST /{id}/complete numa recorrente devolve o id gerado e a próxima data."""
    mock_complete.return_value = {"status": "ok", "generated_task_id": 99, "next_due_date": "2026-07-05"}
    resp = client.post(f"{_BASE}/42/complete", json={})
    assert resp.status_code == 200
    assert resp.json()["generated_task_id"] == 99
    assert resp.json()["next_due_date"] == "2026-07-05"


@patch("webapp.backend.routers.tasks.delete_task")
def test_delete_task_default_scope_this(mock_delete):
    """DELETE /{id} sem scope → 'this' (default)."""
    mock_delete.return_value = {"status": "ok"}
    resp = client.delete(f"{_BASE}/42")
    assert resp.status_code == 200
    mock_delete.assert_called_once_with(42, "this")


@patch("webapp.backend.routers.tasks.delete_task")
def test_delete_task_scope_series(mock_delete):
    """DELETE /{id}?scope=series encerra a série."""
    mock_delete.return_value = {"status": "ok"}
    resp = client.delete(f"{_BASE}/42?scope=series")
    assert resp.status_code == 200
    mock_delete.assert_called_once_with(42, "series")


@patch("webapp.backend.routers.tasks.set_recurrence")
def test_set_recurrence_endpoint(mock_set):
    """POST /{id}/recurrence anexa a regra."""
    mock_set.return_value = {"status": "ok", "message": "Recorrência definida."}
    resp = client.post(f"{_BASE}/42/recurrence", json={"rrule": "FREQ=YEARLY", "mode": "fixed"})
    assert resp.status_code == 200
    mock_set.assert_called_once_with(42, "FREQ=YEARLY", "fixed")


@patch("webapp.backend.routers.tasks.clear_recurrence")
def test_clear_recurrence_endpoint(mock_clear):
    """DELETE /{id}/recurrence remove a regra."""
    mock_clear.return_value = {"status": "ok"}
    resp = client.delete(f"{_BASE}/42/recurrence")
    assert resp.status_code == 200
    mock_clear.assert_called_once_with(42)


# ─────────────────────────────────────────────────────────────────────────────
# Tags (etiquetas) — fatia 013
# ─────────────────────────────────────────────────────────────────────────────
@patch("webapp.backend.routers.tasks.create_task")
def test_create_task_with_tags(mock_create):
    """POST / com tags → a tool recebe a lista de nomes."""
    mock_create.return_value = {"status": "ok", "id": 7, "project_id": 1}
    resp = client.post(_BASE, json={"title": "comprar pão", "tags": ["mercado", "5min"]})
    assert resp.status_code == 201
    mock_create.assert_called_once_with(allow_empty_title=True, title="comprar pão", tags=["mercado", "5min"])


@patch("webapp.backend.routers.tasks.list_tags")
def test_list_tags(mock_list):
    """GET /tags lista as tags (listagem — sem 'status')."""
    mock_list.return_value = [{"id": 1, "name": "mercado", "color": None}]
    resp = client.get(f"{_BASE}/tags")
    assert resp.status_code == 200
    assert resp.json()[0]["name"] == "mercado"


@patch("webapp.backend.routers.tasks.create_tag")
def test_create_tag_ok(mock_create):
    """POST /tags cria a tag e devolve 201."""
    mock_create.return_value = {"status": "ok", "id": 3}
    resp = client.post(f"{_BASE}/tags", json={"name": "foco"})
    assert resp.status_code == 201
    assert resp.json()["id"] == 3
    mock_create.assert_called_once_with(name="foco")


@patch("webapp.backend.routers.tasks.create_tag")
def test_create_tag_duplicate_is_400(mock_create):
    """POST /tags com nome duplicado → 400 (status error vira HTTP 400)."""
    mock_create.return_value = {"status": "error", "message": "Já existe uma tag 'foco'."}
    resp = client.post(f"{_BASE}/tags", json={"name": "foco"})
    assert resp.status_code == 400


@patch("webapp.backend.routers.tasks.update_tag")
def test_update_tag_ok(mock_update):
    """PATCH /tags/{id} renomeia/recolore a tag."""
    mock_update.return_value = {"status": "ok"}
    resp = client.patch(f"{_BASE}/tags/3", json={"name": "foco-total"})
    assert resp.status_code == 200
    mock_update.assert_called_once_with(3, name="foco-total")


@patch("webapp.backend.routers.tasks.delete_tag")
def test_delete_tag_ok(mock_delete):
    """DELETE /tags/{id} exclui a tag (vínculos somem, tarefas ficam)."""
    mock_delete.return_value = {"status": "ok"}
    resp = client.delete(f"{_BASE}/tags/3")
    assert resp.status_code == 200
    mock_delete.assert_called_once_with(3)


@patch("webapp.backend.routers.tasks.list_tasks_by_tag")
def test_tasks_by_tag(mock_by_tag):
    """GET /by-tag?name= lista as tarefas com aquela tag."""
    mock_by_tag.return_value = [{"id": 5, "title": "comprar pão"}]
    resp = client.get(f"{_BASE}/by-tag?name=mercado")
    assert resp.status_code == 200
    assert resp.json()[0]["id"] == 5
    mock_by_tag.assert_called_once_with("mercado")


# ─────────────────────────────────────────────────────────────────────────────
# Hábitos arquivados (spec 075): listar e restaurar
# ─────────────────────────────────────────────────────────────────────────────
@patch("webapp.backend.routers.tasks.list_archived_habits")
def test_list_archived_habits(mock_list):
    """GET /habits/archived NÃO cai em /habits/{id} e devolve a listagem."""
    mock_list.return_value = [{"id": 3, "name": "Meditar", "icon": None, "archived_at": "2026-06-01T10:00:00-03:00"}]
    resp = client.get(f"{_BASE}/habits/archived")
    assert resp.status_code == 200
    assert resp.json()[0]["name"] == "Meditar"


@patch("webapp.backend.routers.tasks.unarchive_habit")
def test_restore_habit(mock_restore):
    """POST /habits/{id}/restore reativa; erro de negócio vira 400."""
    mock_restore.return_value = {"status": "ok", "message": "Hábito reativado."}
    assert client.post(f"{_BASE}/habits/3/restore").status_code == 200
    mock_restore.assert_called_once_with(3)
    mock_restore.return_value = {"status": "error", "message": "Hábito não encontrado ou já está ativo."}
    assert client.post(f"{_BASE}/habits/3/restore").status_code == 400


# ─────────────────────────────────────────────────────────────────────────────
# Kanban: filtro avulso do board (POST /kanban-board)
# ─────────────────────────────────────────────────────────────────────────────
@patch("webapp.backend.routers.tasks.filter_board")
def test_kanban_board_filtro_avulso(mock_board):
    """POST /kanban-board devolve só a lista de tarefas e repassa lista + regras."""
    mock_board.return_value = {"status": "ok", "tasks": [{"id": 7, "title": "x"}]}
    rules = {"combinator": "and", "conditions": [{"field": "priority", "op": "gte", "value": 2}]}
    resp = client.post(f"{_BASE}/kanban-board", json={"project_id": 3, "rules": rules})
    assert resp.status_code == 200
    assert resp.json() == [{"id": 7, "title": "x"}]
    mock_board.assert_called_once_with(3, rules)


@patch("webapp.backend.routers.tasks.filter_board")
def test_kanban_board_regra_invalida_vira_400(mock_board):
    """DSL inválida = 400 com a mensagem da camada de lógica (nunca 500)."""
    mock_board.return_value = {"status": "error", "message": "Campo inválido."}
    resp = client.post(f"{_BASE}/kanban-board", json={"project_id": 3, "rules": {"combinator": "and", "conditions": [{"field": "x", "op": "y"}]}})
    assert resp.status_code == 400


@patch("webapp.backend.routers.tasks.filter_group_board_ids")
def test_group_board_filter_devolve_ids(mock_ids):
    mock_ids.return_value = {"status": "ok", "ids": [4, 9]}
    rules = {"combinator": "or", "conditions": [{"field": "tag", "op": "has", "value": "x"}]}
    resp = client.post(f"{_BASE}/groups/3/board-filter", json={"rules": rules})
    assert resp.status_code == 200 and resp.json()["ids"] == [4, 9]
    mock_ids.assert_called_once_with(3, rules)


@patch("webapp.backend.routers.tasks.filter_task_ids")
def test_filter_ids_devolve_ids_e_repassa_espaco(mock_ids):
    mock_ids.return_value = {"status": "ok", "ids": [4, 9]}
    rules = {"combinator": "and", "conditions": [{"field": "priority", "op": "gte", "value": 2}]}
    resp = client.post(f"{_BASE}/filter-ids", json={"rules": rules, "space": "work"})
    assert resp.status_code == 200 and resp.json()["ids"] == [4, 9]
    mock_ids.assert_called_once_with(rules, "work")


@patch("webapp.backend.routers.tasks.filter_task_ids")
def test_filter_ids_regra_invalida_vira_400(mock_ids):
    mock_ids.return_value = {"status": "error", "message": "Campo inválido."}
    resp = client.post(f"{_BASE}/filter-ids", json={"rules": {"combinator": "and", "conditions": [{"field": "x", "op": "y"}]}})
    assert resp.status_code == 400


# ─────────────────────────────────────────────────────────────────────────────
# Agenda de trabalho: PATCH /schedule não pode ser engolido por PATCH /{task_id}
# ─────────────────────────────────────────────────────────────────────────────
@patch("webapp.backend.routers.tasks.set_schedule_prefs")
def test_patch_schedule_nao_cai_em_task_id(mock_set):
    """Regressão do 422: 'schedule' não é um id; a rota literal precisa ser a que responde."""
    mock_set.return_value = {"status": "ok", "prefs": {"work_days": [1, 2, 3]}}
    resp = client.patch(f"{_BASE}/schedule", json={"work_days": [1, 2, 3], "work_start": "09:00"})
    assert resp.status_code == 200
    mock_set.assert_called_once_with(work_days=[1, 2, 3], work_start="09:00")


@patch("webapp.backend.routers.tasks.set_schedule_prefs")
def test_patch_schedule_erro_da_logica_vira_400(mock_set):
    mock_set.return_value = {"status": "error", "message": "Dias de trabalho devem ir de 1 a 7."}
    resp = client.patch(f"{_BASE}/schedule", json={"work_days": [9]})
    assert resp.status_code == 400


def test_id_nao_numerico_nao_casa_com_task_id():
    """Com o conversor int, 'abc' não é tarefa: 404/405, nunca um 422 enganoso de validação."""
    assert client.patch(f"{_BASE}/abc", json={"title": "x"}).status_code in (404, 405)


def test_rotas_literais_de_um_segmento_nao_sao_engolidas_por_task_id():
    """Para cada rota literal de um segmento (/schedule, /bulk…), a primeira rota do router que casa é a própria."""
    from starlette.routing import Match

    from webapp.backend.routers.tasks import router

    routes = [r for r in router.routes if hasattr(r, "methods")]
    checadas = 0
    for r in routes:
        if r.path.count("/") != 1 or "{" in r.path:
            continue  # só literais de um segmento
        for method in r.methods:
            scope = {"type": "http", "path": r.path, "method": method, "root_path": "", "query_string": b"", "headers": []}
            first = next((x for x in routes if method in x.methods and x.matches(scope)[0] == Match.FULL), None)
            assert first is r, f"{method} {r.path} é respondida por {first.path if first else None}"
            checadas += 1
    assert checadas > 10  # o guarda não pode ficar vazio de novo


# ─────────────────────────────────────────────────────────────────────────────
# Tiny Experiments — a tarefa do check-in (uma série recorrente por experimento)
# ─────────────────────────────────────────────────────────────────────────────
@patch("webapp.backend.routers.tasks.create_experiment")
def test_create_experiment_com_tarefa_repassa_os_campos(mock_create):
    mock_create.return_value = {"status": "ok", "id": 5, "task_id": 40}
    resp = client.post(f"{_BASE}/experiments", json={
        "title": "Acordar cedo", "start_date": "2026-12-07", "end_date": "2026-12-11",
        "create_task": True, "due_time": "06:30",
    })
    assert resp.status_code == 201
    kwargs = mock_create.call_args.kwargs
    assert kwargs["create_task"] is True and kwargs["due_time"] == "06:30"
    assert "task_title" not in kwargs  # exclude_unset: o padrão fica com a camada de lógica


@patch("webapp.backend.routers.tasks.attach_experiment_task")
def test_attach_experiment_task_route(mock_attach):
    mock_attach.return_value = {"status": "ok", "message": "Tarefa virou o check-in."}
    resp = client.post(f"{_BASE}/experiments/5/task", json={"task_id": 9})
    assert resp.status_code == 200
    mock_attach.assert_called_once_with(5, 9)


@patch("webapp.backend.routers.tasks.attach_experiment_task")
def test_attach_experiment_task_erro_vira_400(mock_attach):
    mock_attach.return_value = {"status": "error", "message": "O experimento já tem tarefa."}
    resp = client.post(f"{_BASE}/experiments/5/task", json={"task_id": 9})
    assert resp.status_code == 400


@patch("webapp.backend.routers.tasks.detach_experiment_task")
def test_detach_experiment_task_route(mock_detach):
    mock_detach.return_value = {"status": "ok", "message": "Desvinculada."}
    resp = client.delete(f"{_BASE}/experiments/5/task")
    assert resp.status_code == 200
    mock_detach.assert_called_once_with(5)


@patch("webapp.backend.routers.tasks.get_task_experiment")
def test_task_experiment_route(mock_get):
    mock_get.return_value = {"experiment": None, "available": [{"id": 5, "title": "Acordar cedo"}]}
    resp = client.get(f"{_BASE}/9/experiment")
    assert resp.status_code == 200
    assert resp.json()["available"][0]["id"] == 5
    mock_get.assert_called_once_with(9)
