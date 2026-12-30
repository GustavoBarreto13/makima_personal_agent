"""Edição em massa de tarefas (spec 075) — uma transação só, com snapshot para "Desfazer".

``bulk_update_tasks`` aplica UMA ação a vários ids e devolve ``undo``: um snapshot JSON do estado
anterior que ``undo_bulk_update`` sabe reverter. Tudo-ou-nada: se qualquer id falhar, nada muda.

Ações: ``complete`` · ``reopen`` · ``delete`` · ``set_project`` · ``set_priority`` · ``set_due_date`` ·
``set_start_date`` · ``add_tag`` · ``remove_tag`` · ``add_to_my_day`` · ``remove_from_my_day`` ·
``set_effort`` · ``set_executor`` · ``set_gtd_status`` · ``set_context`` (spec 088: classificar em lote) ·
``postpone`` (spec 097: o "Adiar" do Hoje) · ``move_to_day`` (spec 109: mudar de dia levando o bloco de horário junto).
"""

from __future__ import annotations

from datetime import date
from typing import Any, Optional

from agents.db import get_conn
from agents.kaguya import tools_tasks as T

# Campos escalares que o snapshot sabe guardar e restaurar (allowlist: nunca interpola nome vindo de fora).
_RESTORABLE = {
    "project_id", "column_id", "priority", "due_date", "due_time", "start_date", "my_day_date",
    # spec 088: campos do GTD que o Hermes preenche em lote (e que o "Desfazer" precisa devolver).
    "effort", "executor", "gtd_status", "context_id",
    # spec 109: mudar de dia leva o bloco de horário junto. O aviso já enviado também volta, para não tocar duas vezes.
    "start_at", "end_at", "due_reminder_sent_at",
}

# Ações aceitas; qualquer outra é recusada antes de tocar no banco.
ACTIONS = (
    "complete", "reopen", "delete", "set_project", "set_priority", "set_due_date",
    "set_start_date", "postpone", "add_tag", "remove_tag", "add_to_my_day", "remove_from_my_day",
    "set_effort", "set_executor", "set_gtd_status", "set_context", "move_to_day",
)


def _iso(v: Any) -> Any:
    """Valores de data/hora do banco → texto, para o snapshot ser JSON."""
    return v.isoformat() if hasattr(v, "isoformat") else v


def _snapshot(cur, ids: list[int], fields: tuple[str, ...]) -> list[dict]:
    """Guarda o valor atual de ``fields`` (allowlist) para cada tarefa em ``ids``."""
    # Trava de segurança: os nomes de coluna entram no SQL por texto, então só os da allowlist passam.
    assert set(fields) <= _RESTORABLE, fields
    cur.execute(f"SELECT id, {', '.join(fields)} FROM tasks WHERE id = ANY(%s)", (ids,))
    return [{"id": r[0], **{f: _iso(v) for f, v in zip(fields, r[1:])}} for r in cur.fetchall()]


def _move_next_actions_to_todo(cur, ids: list[int]) -> None:
    """Levar do Backlog para To Do as tarefas que vão virar próxima ação

    Deve rodar **antes** de gravar o novo status: só se move quem ainda não era próxima ação.
    Quem chama guarda ``column_id`` no snapshot, para o Desfazer devolver a coluna.

    Args:
        cur: Cursor da transação em andamento.
        ids: Tarefas que vão receber ``next_action``.
    """
    cur.execute(
        "SELECT id, column_id FROM tasks WHERE id = ANY(%s) AND completed_at IS NULL "
        "AND gtd_status IS DISTINCT FROM 'next_action'",
        (ids,),
    )
    for task_id, column_id in cur.fetchall():
        # A regra de quais colunas contam mora em tools_tasks, para valer igual em todo lugar.
        todo = T._todo_column_for_backlog(cur, column_id)
        if todo is not None:
            cur.execute("UPDATE tasks SET column_id = %s WHERE id = %s", (todo["id"], task_id))


def _move_to_day(cur, ids: list[int], value: Any) -> dict:
    """Mudar tarefas de dia, levando o bloco de horário junto

    A data e o bloco mudam no mesmo comando: ou vai tudo, ou não vai nada. A hora (de São Paulo) e a duração ficam iguais.

    Args:
        cur: Cursor da transação em andamento.
        ids: Tarefas que vão mudar de dia.
        value: ``{"day": destino, "from": dia em que a tela via a tarefa}``; ``from`` é opcional.

    Returns:
        ``{"status": "ok", "undo": {...}}`` ou ``{"status": "error", "message": ...}`` sem gravar nada.
    """
    # O valor vem do navegador: só aceita um dia que exista de verdade no calendário.
    try:
        day = date.fromisoformat(value["day"]).isoformat()
    except (TypeError, KeyError, ValueError):
        return {"status": "error", "message": "Informe o dia."}
    # "Dia atual" é o do bloco de horário (em São Paulo) ou, sem bloco, a data da tarefa: o mesmo dia que o calendário mostra.
    # FOR UPDATE segura a tarefa até o fim da transação, para ninguém mudá-la entre a conferência e a gravação.
    cur.execute(
        "SELECT COALESCE((start_at AT TIME ZONE 'America/Sao_Paulo')::date, due_date), deadline "
        "FROM tasks WHERE id = ANY(%s) FOR UPDATE",
        (ids,),
    )
    for current, deadline in cur.fetchall():
        if "from" in value and _iso(current) != value["from"]:
            return {"status": "error", "message": "Essa tarefa mudou em outro lugar. Confira o dia dela."}
        if deadline is not None and deadline.isoformat() < day:
            return {"status": "error", "message": "O prazo não pode ser antes da data."}
    # Foto do estado anterior, para o Desfazer devolver tudo igual.
    snap = _snapshot(cur, ids, ("due_date", "start_at", "end_at", "gtd_status", "due_reminder_sent_at"))
    cur.execute(
        f"UPDATE tasks SET due_date = %(day)s::date, {T.block_to_day_sql()}, "
        # "Algum dia" quer dizer "sem data": ao ganhar um dia, a tarefa sai de lá.
        "gtd_status = CASE WHEN gtd_status = 'someday' THEN NULL ELSE gtd_status END, "
        # Dia novo: o aviso pode tocar de novo.
        "due_reminder_sent_at = NULL, updated_at = now() WHERE id = ANY(%(ids)s)",
        {"day": day, "ids": ids},
    )
    for row in snap:
        if row["due_date"] != day:
            T._log_activity(cur, row["id"], "rescheduled", from_value=row["due_date"], to_value=day)
    return {"status": "ok", "undo": {"kind": "restore_fields", "rows": snap}}


def bulk_update_tasks(task_ids: list[int], action: str, value: Any = None) -> dict:
    """Aplica ``action`` a todas as ``task_ids`` numa única transação.

    Args:
        task_ids: Tarefas-alvo (sem repetição; precisam existir e estar vivas).
        action: Uma de :data:`ACTIONS`.
        value: Parâmetro da ação — ``set_project``: id da lista; ``set_priority``: 0–3;
            ``set_due_date``/``set_start_date``/``add_to_my_day``: ``YYYY-MM-DD`` (ou ``None``:
            limpa a data / usa hoje no Meu Dia); ``complete``: ``"ask"`` devolve ``needs_cascade`` sem gravar quando há
            subtarefas abertas, para a tela perguntar antes; ``postpone``: ``YYYY-MM-DD``; ``add_tag``/``remove_tag``: nome da tag;
            ``move_to_day``: ``{"day": "YYYY-MM-DD", "from": "YYYY-MM-DD" ou None}``. ``from`` é o dia em que a tela via
            a tarefa; se ela já não estiver nele, nada é gravado. Sem a chave ``from``, não há essa conferência.

    Returns:
        ``{"status": "ok", "affected": n, "undo": {...}}`` — passe ``undo`` a
        :func:`undo_bulk_update` para reverter — ou ``{"status": "error", "message": ...}``.
    """
    # Conjunto remove ids repetidos; ordenar deixa o resultado previsível.
    ids = sorted({int(i) for i in task_ids})
    if not ids:
        return {"status": "error", "message": "Nenhuma tarefa selecionada."}
    if action not in ACTIONS:
        return {"status": "error", "message": f"Ação inválida: use uma de {', '.join(ACTIONS)}."}

    # Uma transação só: se qualquer passo falhar, nada fica pela metade (tudo-ou-nada).
    with get_conn() as conn:
        with conn.cursor() as cur:
            # Todas as tarefas precisam existir e estar vivas; se uma faltar, cancela tudo.
            cur.execute("SELECT id FROM tasks WHERE id = ANY(%s) AND deleted_at IS NULL", (ids,))
            if len(cur.fetchall()) != len(ids):
                return {"status": "error", "message": "Alguma tarefa não foi encontrada."}
            result = _apply(cur, ids, action, value)
            # Só uma pergunta para a pessoa: nada foi gravado, então não há o que espelhar nem desfazer.
            if result.get("needs_cascade"):
                return result
            # Erro no meio da ação: desfaz o que já tinha sido escrito nesta transação.
            if result["status"] == "error":
                conn.rollback()
                return result
    # Google Calendar fica FORA da transação (é acessório e pode falhar sem estragar o banco).
    _sync_calendar(ids, action, result)
    result["affected"] = len(ids)
    return result


def _apply(cur, ids: list[int], action: str, value: Any) -> dict:
    """Executa a ação no cursor aberto e devolve ``{"status", "undo"}``."""
    if action == "complete":
        # Concluir uma recorrente gera a próxima ocorrência; guardamos o par para o Desfazer limpar a gerada.
        pairs, done = [], []          # pairs: [original, ocorrência gerada] das recorrentes
        # Subtarefas abertas agora: serão concluídas junto, e o Desfazer precisa reabrir exatamente estas.
        cur.execute(
            T._DESCENDANTS_CTE.replace("parent_id = %s", "parent_id = ANY(%s)")
            + "SELECT id FROM tasks WHERE id IN (SELECT id FROM d) AND completed_at IS NULL", (ids,))
        subs = [r[0] for r in cur.fetchall() if r[0] not in ids]
        if subs and value == "ask":
            return {"status": "ok", "needs_cascade": True, "open_subtasks": len(subs)}
        # Concluir leva o card para a coluna "Concluído": guarda a coluna de antes.
        columns = _snapshot(cur, ids, ("column_id",))
        for tid in ids:
            # cascade=True: concluir em massa leva as subtarefas abertas junto (sem pedir confirmação por item).
            res = T._complete_task_on_cursor(cur, tid, cascade=True)
            if res["status"] == "error":
                return res
            done.append(tid)
            if res.get("generated_task_id"):
                pairs.append([tid, res["generated_task_id"]])
        return {"status": "ok", "undo": {
            "kind": "reopen", "ids": done, "pairs": pairs, "generated": [g for _, g in pairs],
            "subs": subs, "columns": columns}}

    if action == "reopen":
        cur.execute(
            "UPDATE tasks SET completed_at = NULL, updated_at = now() "
            # Só reabre quem estava concluída; RETURNING diz exatamente quais mudaram (base do Desfazer).
            "WHERE id = ANY(%s) AND completed_at IS NOT NULL RETURNING id",
            (ids,),
        )
        reopened = [r[0] for r in cur.fetchall()]
        for tid in reopened:
            T._log_activity(cur, tid, "reopened")
        return {"status": "ok", "undo": {"kind": "complete", "ids": reopened}}

    if action == "delete":
        # Exclusão suave (vai para a lixeira) e leva todos os descendentes pela consulta recursiva.
        for tid in ids:
            cur.execute(
                T._DESCENDANTS_CTE + "UPDATE tasks SET deleted_at = now(), updated_at = now() "
                "WHERE (id = %s OR id IN (SELECT id FROM d)) AND deleted_at IS NULL",
                (tid, tid),
            )
            T._log_activity(cur, tid, "deleted")
        return {"status": "ok", "undo": {"kind": "restore", "ids": ids}}

    if action == "set_project":
        # `value` chega do cliente: valida o tipo antes de usar.
        try:
            project_id = int(value)
        except (TypeError, ValueError):
            return {"status": "error", "message": "Informe a lista de destino."}
        cur.execute(
            "SELECT 1 FROM task_projects WHERE id = %s AND archived_at IS NULL AND deleted_at IS NULL",
            (project_id,),
        )
        if not cur.fetchone():
            return {"status": "error", "message": "Lista de destino não encontrada."}
        # Foto do estado anterior (lista e coluna) para o Desfazer.
        snap = _snapshot(cur, ids, ("project_id", "column_id"))
        # Na lista nova a tarefa cai na 1ª coluna do board (ou fica sem coluna se não houver board).
        first_col = T._first_column_id(cur, project_id)
        # As subtarefas acompanham a lista da tarefa-pai (por isso o CTE recursivo para vários pais).
        cur.execute(
            T._DESCENDANTS_CTE.replace("parent_id = %s", "parent_id = ANY(%s)")
            + "UPDATE tasks SET project_id = %s, updated_at = now() WHERE id IN (SELECT id FROM d)",
            (ids, project_id),
        )
        cur.execute(
            "UPDATE tasks SET project_id = %s, column_id = %s, updated_at = now() WHERE id = ANY(%s)",
            (project_id, first_col, ids),
        )
        for s in snap:
            if s["project_id"] != project_id:
                T._log_activity(cur, s["id"], "moved", from_value=s["project_id"], to_value=project_id)
        return {"status": "ok", "undo": {"kind": "restore_fields", "rows": snap, "cascade_project": True}}

    if action == "set_priority":
        # 0 nenhuma · 1 baixa · 2 média · 3 alta.
        if value not in (0, 1, 2, 3):
            return {"status": "error", "message": "Prioridade inválida (use 0, 1, 2 ou 3)."}
        snap = _snapshot(cur, ids, ("priority",))
        cur.execute("UPDATE tasks SET priority = %s, updated_at = now() WHERE id = ANY(%s)", (value, ids))
        return {"status": "ok", "undo": {"kind": "restore_fields", "rows": snap}}

    if action == "set_due_date":
        snap = _snapshot(cur, ids, ("due_date", "due_time", "start_at", "end_at"))
        # Sem data, a hora cai junto (CHECK: due_time exige due_date). O bloco de horário acompanha a data nos dois casos.
        cur.execute(
            "UPDATE tasks SET due_date = %(day)s, due_time = CASE WHEN %(day)s::date IS NULL THEN NULL ELSE due_time END, "
            f"{T.block_to_day_sql()}, due_reminder_sent_at = NULL, updated_at = now() WHERE id = ANY(%(ids)s)",
            {"day": value, "ids": ids},
        )
        for s in snap:
            if s["due_date"] != value:
                T._log_activity(cur, s["id"], "rescheduled", from_value=s["due_date"], to_value=value)
        return {"status": "ok", "undo": {"kind": "restore_fields", "rows": snap}}

    if action == "move_to_day":
        return _move_to_day(cur, ids, value)

    if action == "set_start_date":
        snap = _snapshot(cur, ids, ("start_date",))
        # O UPDATE só atinge tarefas em que a data de início não passa do vencimento; se alguma ficou de fora,
        # o rowcount será menor que o número de ids e a ação inteira é recusada (rollback em quem chamou).
        cur.execute(
            "UPDATE tasks SET start_date = %s, updated_at = now() WHERE id = ANY(%s) "
            "AND (%s::date IS NULL OR due_date IS NULL OR due_date >= %s::date)",
            (value, ids, value, value),
        )
        if cur.rowcount != len(ids):
            return {"status": "error", "message": "A data de início não pode ser depois do vencimento."}
        for tid in ids:
            T._log_activity(cur, tid, "deferred", to_value=value)
        return {"status": "ok", "undo": {"kind": "restore_fields", "rows": snap}}

    if action == "postpone":
        # "Adiar" do Hoje: a tarefa some até a data escolhida. Quem vence antes dela muda o vencimento; quem vence depois
        # (ou não vence) só fica escondida até lá. O prazo final (`deadline`) nunca muda.
        if not value:
            return {"status": "error", "message": "Informe até quando adiar."}
        snap = _snapshot(cur, ids, ("due_date", "start_date", "my_day_date", "start_at", "end_at"))
        # Horário reservado antes da data escolhida vai para ela. Tem de vir primeiro: olha o bloco como estava.
        cur.execute(
            f"UPDATE tasks SET {T.block_to_day_sql()} WHERE id = ANY(%(ids)s) "
            "AND (start_at AT TIME ZONE 'America/Sao_Paulo')::date < %(day)s::date",
            {"day": value, "ids": ids},
        )
        cur.execute(
            "UPDATE tasks SET due_date = CASE WHEN due_date < %(v)s::date THEN %(v)s::date ELSE due_date END, "
            "start_date = %(v)s::date, due_reminder_sent_at = NULL, updated_at = now(), "
            # Sai do Meu Dia de hoje, senão continuaria aparecendo.
            "my_day_date = CASE WHEN my_day_date < %(v)s::date THEN NULL ELSE my_day_date END WHERE id = ANY(%(ids)s)",
            {"v": value, "ids": ids},
        )
        for tid in ids:
            T._log_activity(cur, tid, "deferred", to_value=value)
        return {"status": "ok", "undo": {"kind": "restore_fields", "rows": snap}}

    if action in ("add_tag", "remove_tag"):
        # Tag vazia não faz sentido.
        name = (value or "").strip()
        if not name:
            return {"status": "error", "message": "Informe a tag."}
        cur.execute("SELECT task_id, tag_id FROM task_tag_links WHERE task_id = ANY(%s)", (ids,))
        # Guarda os vínculos anteriores (tarefa, tag) para restaurar exatamente no Desfazer.
        before = [[r[0], r[1]] for r in cur.fetchall()]
        for tid in ids:
            cur.execute("SELECT g.name FROM task_tag_links l JOIN task_tags g ON g.id = l.tag_id WHERE l.task_id = %s", (tid,))
            names = [r[0] for r in cur.fetchall()]
            # Tags são únicas ignorando caixa ("Mercado" == "mercado").
            lowered = {n.lower() for n in names}
            if action == "add_tag" and name.lower() not in lowered:
                names.append(name)
            elif action == "remove_tag":
                names = [n for n in names if n.lower() != name.lower()]
            else:
                # Nada a mudar (tag já existe / já não existe): pula sem regravar.
                continue
            T._set_task_tags(cur, tid, names)
        return {"status": "ok", "undo": {"kind": "restore_tag_links", "ids": ids, "links": before}}

    if action in ("add_to_my_day", "remove_from_my_day"):
        snap = _snapshot(cur, ids, ("my_day_date",))
        # Remover do Meu Dia = data nula; adicionar sem data informada = hoje (fuso de SP).
        target = None
        if action == "add_to_my_day":
            target = value or T._today_sp().isoformat()
        cur.execute("UPDATE tasks SET my_day_date = %s, updated_at = now() WHERE id = ANY(%s)", (target, ids))
        for s in snap:
            T._log_activity(cur, s["id"], "my_day_in" if target else "my_day_out",
                            from_value=s["my_day_date"], to_value=target)
        return {"status": "ok", "undo": {"kind": "restore_fields", "rows": snap}}

    # ── Classificação em lote (spec 088): esforço, quem faz, status GTD e local @ ──
    if action == "set_effort":
        if value is not None and value not in T._VALID_EFFORTS:
            return {"status": "error", "message": "Esforço inválido (use 1 rápida, 2 média, 3 alta energia ou vazio)."}
        snap = _snapshot(cur, ids, ("effort",))
        cur.execute("UPDATE tasks SET effort = %s, updated_at = now() WHERE id = ANY(%s)", (value, ids))
        return {"status": "ok", "undo": {"kind": "restore_fields", "rows": snap}}

    if action == "set_executor":
        if value not in T._VALID_EXECUTORS:
            return {"status": "error", "message": "Quem faz inválido (use me, ai ou ai_me)."}
        snap = _snapshot(cur, ids, ("executor",))
        cur.execute("UPDATE tasks SET executor = %s, updated_at = now() WHERE id = ANY(%s)", (value, ids))
        return {"status": "ok", "undo": {"kind": "restore_fields", "rows": snap}}

    if action == "set_gtd_status":
        # "waiting" fica de fora: ele precisa de waiting_since/pessoa e passa por update_task, tarefa a tarefa.
        if value not in (None, "next_action", "someday"):
            return {"status": "error", "message": "Em lote só vale next_action, someday ou vazio (aguardando/delegar é tarefa a tarefa)."}
        # Tarefa aguardando não é reclassificada em massa: o snapshot não devolveria o waiting_since.
        cur.execute("SELECT count(*) FROM tasks WHERE id = ANY(%s) AND gtd_status = 'waiting'", (ids,))
        if cur.fetchone()[0]:
            return {"status": "error", "message": "Há tarefa aguardando/delegada na seleção; tire-a do lote."}
        # A coluna entra no snapshot porque virar próxima ação pode tirar a tarefa do Backlog.
        next_action = value == "next_action"
        snap = _snapshot(cur, ids, ("gtd_status", "column_id") if next_action else ("gtd_status",))
        if next_action:
            _move_next_actions_to_todo(cur, ids)
        cur.execute("UPDATE tasks SET gtd_status = %s, updated_at = now() WHERE id = ANY(%s)", (value, ids))
        return {"status": "ok", "undo": {"kind": "restore_fields", "rows": snap}}

    if action == "set_context":
        if value is not None:
            cur.execute("SELECT 1 FROM task_contexts WHERE id = %s", (int(value),))
            if not cur.fetchone():
                return {"status": "error", "message": "Contexto @ não encontrado."}
        snap = _snapshot(cur, ids, ("context_id",))
        cur.execute("UPDATE tasks SET context_id = %s, updated_at = now() WHERE id = ANY(%s)", (value, ids))
        return {"status": "ok", "undo": {"kind": "restore_fields", "rows": snap}}

    return {"status": "error", "message": "Ação não implementada."}


def _sync_calendar(ids: list[int], action: str, result: dict) -> None:
    """Espelha no Google Calendar (best-effort, fora da transação) as tarefas afetadas."""
    # Import local e try/except: o espelho do Google é best-effort e nunca deve quebrar a edição em massa.
    try:
        from agents.kaguya import gcal_sync as _gs
        if action == "delete":
            for tid in ids:
                _gs.remove_task_event(tid)
            return
        # Inclui as próximas ocorrências geradas ao concluir recorrentes, que também precisam do evento.
        touched = list(ids) + list(result.get("undo", {}).get("generated", []))
        for tid in touched:
            _gs.push_task(tid)
    except Exception:  # noqa: BLE001 — espelho é acessório
        pass


def undo_bulk_update(undo: dict) -> dict:
    """Reverte uma ação em massa a partir do ``undo`` devolvido por :func:`bulk_update_tasks`.

    Args:
        undo: O snapshot (``kind`` + dados). Só aceita os tipos que a própria função gera.

    Returns:
        ``{"status": "ok"}`` ou erro.
    """
    # `kind` diz como desfazer; só os tipos gerados por bulk_update_tasks são aceitos (else no fim).
    kind = (undo or {}).get("kind")
    with get_conn() as conn:
        with conn.cursor() as cur:
            if kind == "reopen":
                from agents.kaguya.tools_experiments import _undo_checkin_on_cursor  # noqa: PLC0415
                cur.execute("UPDATE tasks SET completed_at = NULL, updated_at = now() WHERE id = ANY(%s)",
                            (undo["ids"] + undo.get("subs", []),))
                for row in undo.get("columns", []):
                    cur.execute("UPDATE tasks SET column_id = %s WHERE id = %s", (row["column_id"], row["id"]))
                for tid in undo["ids"]:
                    # Se a conclusão contou como "fiz" num experimento, esse registro também sai.
                    _undo_checkin_on_cursor(cur, tid)
                for tid, gid in undo.get("pairs", []):
                    # A ocorrência que a conclusão gerou volta para a lixeira (a série não duplica)
                    # e a regra de recorrência retorna à tarefa original.
                    cur.execute("UPDATE tasks SET deleted_at = now(), updated_at = now() WHERE id = %s", (gid,))
                    cur.execute("UPDATE task_recurrences SET task_id = %s WHERE task_id = %s", (tid, gid))
            elif kind == "complete":
                for tid in undo["ids"]:
                    T._complete_task_on_cursor(cur, tid, cascade=True)
            elif kind == "restore":
                for tid in undo["ids"]:
                    # O carimbo deleted_at identifica "esta exclusão": restaura só os descendentes apagados junto,
                    # sem ressuscitar subtarefas que o usuário apagou antes por conta própria.
                    cur.execute("SELECT deleted_at FROM tasks WHERE id = %s", (tid,))
                    row = cur.fetchone()
                    if row and row[0] is not None:
                        cur.execute(
                            "WITH RECURSIVE d AS (SELECT id FROM tasks WHERE parent_id = %s AND deleted_at = %s "
                            "UNION ALL SELECT t.id FROM tasks t JOIN d ON t.parent_id = d.id WHERE t.deleted_at = %s) "
                            "UPDATE tasks SET deleted_at = NULL, updated_at = now() WHERE id = %s OR id IN (SELECT id FROM d)",
                            (tid, row[0], row[0], tid),
                        )
            elif kind == "restore_fields":
                for row in undo["rows"]:
                    # Mesmo ao restaurar, só colunas da allowlist entram no SQL (o snapshot vem do cliente).
                    fields = [f for f in row if f != "id" and f in _RESTORABLE]
                    if fields:
                        sets = ", ".join(f"{f} = %s" for f in fields)
                        cur.execute(
                            f"UPDATE tasks SET {sets}, updated_at = now() WHERE id = %s",
                            [row[f] for f in fields] + [row["id"]],
                        )
                # Mover de lista também moveu as subtarefas: devolve-as à lista original da tarefa-pai.
                if undo.get("cascade_project"):
                    for row in undo["rows"]:
                        cur.execute(
                            T._DESCENDANTS_CTE + "UPDATE tasks SET project_id = %s WHERE id IN (SELECT id FROM d)",
                            (row["id"], row["project_id"]),
                        )
            elif kind == "restore_tag_links":
                # Apaga os vínculos atuais e recria os guardados (ON CONFLICT evita erro se algum já existir).
                cur.execute("DELETE FROM task_tag_links WHERE task_id = ANY(%s)", (undo["ids"],))
                for tid, tag_id in undo["links"]:
                    cur.execute(
                        "INSERT INTO task_tag_links (task_id, tag_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                        (tid, tag_id),
                    )
            else:
                return {"status": "error", "message": "Desfazer inválido."}
    _sync_calendar(list(undo.get("ids") or [r["id"] for r in undo.get("rows", [])]), "undo", {})
    return {"status": "ok", "message": "Alteração desfeita."}


# ─────────────────────────────────────────────────────────────────────────────
# Classificação em lote pelo Hermes (spec 088, Fase 0b)
# ─────────────────────────────────────────────────────────────────────────────
# Campos que a classificação pode preencher, e o nome do campo no banco.
_CLASSIFY_FIELDS = {"effort": "effort", "executor": "executor", "gtd_status": "gtd_status", "context_id": "context_id"}


def list_tasks_to_classify(limit: int = 30, after_id: int = 0) -> dict:
    """Listar um lote de tarefas abertas que ainda faltam classificar (só leitura).

    Entram as tarefas-raiz abertas, vivas, de lista não arquivada, sem esforço **ou** sem status GTD,
    que não estejam aguardando (essas passam por ``update_task``). O Hermes propõe esforço, quem faz,
    status e local para cada uma, mostra ao usuário e só então chama :func:`classify_tasks`.

    Args:
        limit: Tamanho do lote (1 a 50; padrão 30).
        after_id: Só traz ids maiores que este (para paginar o lote seguinte).

    Returns:
        ``{"status": "ok", "tasks": [...], "next_after_id": int|None, "remaining": int}``; cada tarefa traz
        ``id``, ``title``, ``project_name``, ``space``, ``priority``, ``due_date``, ``deadline``, ``effort``,
        ``gtd_status`` e ``people`` (nomes só do vínculo, para sugerir "delegar").
    """
    from agents.db import run_select  # noqa: PLC0415 — import tardio, igual às outras tools do módulo

    limit = max(1, min(int(limit or 30), 50))
    filtro = """
        t.completed_at IS NULL AND t.deleted_at IS NULL AND t.parent_id IS NULL AND t.type = 'task'
        AND p.archived_at IS NULL AND COALESCE(t.gtd_status, '') <> 'waiting'
        AND (t.effort IS NULL OR t.gtd_status IS NULL)
    """
    linhas = run_select(
        f"""
        SELECT t.id, t.title, p.name AS project_name, p.context AS space, t.priority, t.due_date, t.deadline,
               t.effort, t.gtd_status, t.context_id
          FROM tasks t JOIN task_projects p ON p.id = t.project_id
         WHERE {filtro} AND t.id > %(after)s
         ORDER BY t.id LIMIT %(lim)s
        """,
        {"after": int(after_id or 0), "lim": limit},
    )
    restante = run_select(
        f"SELECT count(*) AS n FROM tasks t JOIN task_projects p ON p.id = t.project_id WHERE {filtro} AND t.id > %(after)s",
        {"after": int(after_id or 0)},
    )[0]["n"]
    tarefas = [T._serialize_task(dict(r)) for r in linhas]
    return {
        "status": "ok",
        "tasks": tarefas,
        "next_after_id": tarefas[-1]["id"] if tarefas else None,
        "remaining": int(restante) - len(tarefas),
    }


def classify_tasks(items: list[dict]) -> dict:
    """Aplicar de uma vez a classificação aprovada pelo usuário, numa transação, com "Desfazer".

    Cada item é ``{"id": int, "effort"?: 1|2|3|None, "executor"?: "me"|"ai"|"ai_me", "gtd_status"?:
    "next_action"|"someday"|None, "context_id"?: int|None}``; só os campos presentes mudam. É tudo-ou-nada:
    se um item for inválido, nada é gravado. Tarefas aguardando/delegadas ficam de fora (use ``update_task``).
    **Só chame depois de o usuário aprovar a proposta.**

    Args:
        items: Classificações por tarefa (até 50).

    Returns:
        ``{"status": "ok", "affected": n, "undo": {...}}`` — passe ``undo`` a :func:`undo_bulk_update` para
        reverter — ou ``{"status": "error", "message": ...}``.
    """
    if not items or not isinstance(items, list) or len(items) > 50:
        return {"status": "error", "message": "Envie de 1 a 50 itens."}
    ids = []
    for it in items:
        if not isinstance(it, dict) or not isinstance(it.get("id"), int):
            return {"status": "error", "message": "Cada item precisa de um id inteiro."}
        campos = [c for c in it if c in _CLASSIFY_FIELDS]
        if not campos:
            return {"status": "error", "message": f"A tarefa {it['id']} não tem nenhum campo para mudar."}
        if "effort" in it and it["effort"] is not None and it["effort"] not in T._VALID_EFFORTS:
            return {"status": "error", "message": f"Esforço inválido na tarefa {it['id']} (use 1, 2, 3 ou vazio)."}
        if "executor" in it and it["executor"] not in T._VALID_EXECUTORS:
            return {"status": "error", "message": f"Quem faz inválido na tarefa {it['id']} (use me, ai ou ai_me)."}
        if "gtd_status" in it and it["gtd_status"] not in (None, "next_action", "someday"):
            return {"status": "error", "message": "Em lote o status GTD só pode ser next_action, someday ou vazio."}
        ids.append(it["id"])
    if len(set(ids)) != len(ids):
        return {"status": "error", "message": "Há tarefas repetidas no lote."}

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, gtd_status FROM tasks WHERE id = ANY(%s) AND deleted_at IS NULL", (ids,))
            existentes = {r[0]: r[1] for r in cur.fetchall()}
            if len(existentes) != len(ids):
                return {"status": "error", "message": "Alguma tarefa não foi encontrada."}
            snapshot: list[dict] = []
            for it in items:
                campos = [c for c in it if c in _CLASSIFY_FIELDS]
                if "gtd_status" in campos and existentes[it["id"]] == "waiting":
                    conn.rollback()
                    return {"status": "error", "message": f"A tarefa {it['id']} está aguardando/delegada; use update_task."}
                if it.get("context_id") is not None:
                    cur.execute("SELECT 1 FROM task_contexts WHERE id = %s", (it["context_id"],))
                    if not cur.fetchone():
                        conn.rollback()
                        return {"status": "error", "message": f"Contexto @ {it['context_id']} não encontrado."}
                # Próxima ação pode mudar a coluna (Backlog → To Do): guarda a de antes para o Desfazer.
                next_action = it.get("gtd_status") == "next_action"
                snapshot += _snapshot(cur, [it["id"]], (*campos, "column_id") if next_action else tuple(campos))
                if next_action:
                    _move_next_actions_to_todo(cur, [it["id"]])
                # Os nomes de coluna vêm da allowlist fixa (_CLASSIFY_FIELDS), nunca do usuário.
                sets = ", ".join(f"{_CLASSIFY_FIELDS[c]} = %s" for c in campos)
                cur.execute(f"UPDATE tasks SET {sets}, updated_at = now() WHERE id = %s", [it[c] for c in campos] + [it["id"]])
    return {"status": "ok", "affected": len(items), "undo": {"kind": "restore_fields", "rows": snapshot}}
