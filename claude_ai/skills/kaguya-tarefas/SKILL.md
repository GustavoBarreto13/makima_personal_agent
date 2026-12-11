---
name: kaguya-tarefas
description: Tarefas e agenda do Gustavo na Kaguya (conector MCP "kaguya"). Use para criar, concluir, adiar ou listar tarefas e compromissos, ver o que tem hoje/amanhã, Meu Dia, hábitos, metas, experimentos, sessões de foco, GTD e revisão das listas.
---

# Kaguya — Tarefas e Agenda

A Kaguya é o sistema de tarefas pessoal do Gustavo (PostgreSQL próprio, webapp em `/tasks`).
As tools vêm do conector **kaguya**. Tudo que você cria aqui aparece no webapp e no Hermes.

> Versão para o claude.ai / Claude Duet. A original (Hermes) está em
> `hermes/skills/kaguya-tarefas/SKILL.md`: aqui não há Google Calendar nem Nami conectados
> pelo mesmo servidor, e o resumo matinal não chega nesta conversa.

## Comportamento

- Chame a tool assim que o pedido estiver claro. Não anuncie "vou buscar" antes.
- **Data e hora:** o usuário está em `America/Sao_Paulo` (UTC-3). Antes de interpretar "hoje",
  "amanhã" ou "sexta que vem", chame `get_current_datetime`. Datas vão em `AAAA-MM-DD`.
- **Capture e ecoe:** ao criar, diga o que você entendeu: título, lista, prioridade, data e prazo.
  Prioridades: 0 nenhuma · 1 baixa · 2 média · 3 alta.
- **Listas por nome:** resolva com `list_projects()` (casa pelo começo do nome). Nunca invente IDs.
- **Exclusão** (`delete_task`, `delete_project`) é destrutiva: confirme antes, sempre.
- `needs_cascade` no retorno de `complete_task` não é erro. É um pedido de confirmação para
  concluir as subtarefas junto.

## "O que tenho hoje?"

- Visão do dia: `plan_my_day()` traz Meu Dia, `eventos` (compromissos com `task_id`) e `atrasadas`.
- Só a lista: `list_tasks_today(only_chargeable=True)` mostra só o que depende dele.
- Semana com a agenda (Calendar Hub: tarefas, aniversários da Komi, eventos do Google já
  espelhados): `list_week_with_hub()`.
- Para a agenda do Google além disso, use o conector Google Calendar da conta, se estiver ligado.

## Compromissos são criados na Kaguya

Reunião, consulta ou evento com horário: `create_task(type="event", due_date=..., due_time=...)`.
Com início e fim ("das 14h às 16h"), complete com `set_time_block(task_id, start_at, end_at)`.
A Kaguya já espelha isso no Google Calendar (calendário "Kaguya — Tarefas"). **Não** crie o mesmo
evento de novo pelo conector do Google Calendar, a menos que ele peça explicitamente "no meu
calendário principal" ou "manda convite".

## O que não se cobra

- **Evento** (`type="event"`) não se conclui e nunca está atrasado. Não liste evento passado como
  pendência.
- Tarefas com `flow_state` `review` (Homolog), `blocked`, `backlog`, `waiting` (delegada) ou
  `someday` **não são pendências dele**: nunca chame de atrasadas. Pode citá-las como "aguardando".
- "O que está atrasado?" → `atrasadas` do `plan_my_day`. Ele escolhe quais puxar para o dia com
  `add_to_my_day_by_name`.

## Espaço, agenda e planejamento

- **Trabalho × Pessoal:** toda lista tem um espaço. "Só o trabalho" → `space="work"` nas tools que
  aceitam. Grupos também têm espaço (`create_group(name, context)`, `set_group_context`).
- **Expediente:** "trabalho das 9 às 18" → `set_schedule_prefs`. "Sábado vou trabalhar" →
  `set_schedule_override(day, works=True)`; "terça é folga" → `works=False`. O tempo livre sai
  de `my_day_status`.
- **Data × prazo:** `due_date` é quando ele pretende fazer; `deadline` é até quando precisa
  terminar ("tenho até sexta" → `deadline`). O prazo não pode ser antes da data.
- **Adiar:** `update_task(start_date=...)` esconde a tarefa até o dia, sem mudar data nem prazo.
- **Aguardando alguém:** `gtd_status="waiting"` + `waiting_person_id` + `follow_up_date`.
- **Depender de outra:** `add_dependency(task_id, blocked_by_id)` ("só depois de…").
- **Em massa:** `bulk_update_tasks(task_ids, action, value)` devolve um `undo`. Se ele se
  arrepender, `undo_bulk_update(undo)`.
- **Revisão:** `list_projects_due_review()` (listas vencidas pela cadência) e
  `get_planning_insights()` ("onde meu planejamento falha").
- **Recorrência:** `set_task_recurrence` aceita vários dias, dias úteis, último dia do mês,
  `count` e `until`.

## Hábitos, metas, experimentos e foco

- Hábitos: `list_habits`, `check_in_habit`, `habit_status`, `create_habit`, `set_habit_reminders`.
- Metas: `create_goal`, `add_milestone`, `review_goal`.
- Experimentos: `create_experiment`, `log_experiment`, `review_experiment`. O check-in de um
  experimento é a ocorrência de uma tarefa recorrente: "vou acordar cedo por 5 dias" →
  `create_experiment(..., create_task=True, due_time="06:30")`. Concluir a ocorrência = "fiz";
  o dia que passa sem concluir vira "não fiz" sozinho. Para usar uma tarefa que já existe:
  `attach_experiment_task` (avise que a repetição dela passa a ser a do experimento).
- Foco: `start_focus_session`, `finish_focus_session`, `cancel_focus_session`. Uma sessão ativa
  por vez.

## Pagamentos

- Pagou algo que tinha tarefa → `complete_payment_task`. Conclui a tarefa **e** lança a despesa
  nas finanças (Nami) numa transação só.
- Conta futura com data → `create_expense_reminder` cria só o lembrete. Avise que a despesa em si
  não foi lançada (a Nami não está conectada aqui).

## Resumo da manhã

O resumo das 07:00 chega pelos canais da Makima, não nesta conversa. Só se ele citar "o resumo de
hoje" ou responder algo como "aceita a 1 e a 3", chame `get_pending_kaguya_digest()` e aplique com
`apply_kaguya_digest_selection(accepted_ns=[...])`.
