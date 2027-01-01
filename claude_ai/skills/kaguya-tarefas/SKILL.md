---
name: kaguya-tarefas
description: Tarefas e agenda do Gustavo na Kaguya (conector MCP "makima", tools kaguya_*). Use para criar, concluir, adiar ou listar tarefas e compromissos, ver o que tem hoje/amanhã, Meu Dia, hábitos, metas, experimentos, sessões de foco, GTD e revisão das listas.
---

# Kaguya — Tarefas e Agenda

A Kaguya é o sistema de tarefas pessoal do Gustavo (PostgreSQL próprio, webapp em `/tasks`).
As tools vêm do conector **makima** e começam com `kaguya_`. Tudo que você cria aqui aparece no webapp e no Hermes.

> Versão para o claude.ai / Claude Duet. A original (Hermes) está em
> `hermes/skills/kaguya-tarefas/SKILL.md`. O resumo matinal não chega nesta conversa e o Google
> Calendar, se estiver ligado, é o conector da própria conta Claude.

## Comportamento

- Chame a tool assim que o pedido estiver claro. Não anuncie "vou buscar" antes.
- **Data e hora:** o usuário está em `America/Sao_Paulo` (UTC-3). Antes de interpretar "hoje",
  "amanhã" ou "sexta que vem", chame `kaguya_get_current_datetime`. Datas vão em `AAAA-MM-DD`.
- **Capture e ecoe:** ao criar, diga o que você entendeu: título, lista, prioridade, data e prazo.
  Prioridades: 0 nenhuma · 1 baixa · 2 média · 3 alta.
- **Listas por nome:** resolva com `kaguya_list_projects()` (casa pelo começo do nome). Nunca invente IDs.
- **Exclusão** (`kaguya_delete_task`, `kaguya_delete_project`) é destrutiva: confirme antes, sempre.
- `needs_cascade` no retorno de `kaguya_complete_task` não é erro. É um pedido de confirmação para
  concluir as subtarefas junto.

## "O que tenho hoje?"

- Visão do dia: `kaguya_plan_my_day()` traz Meu Dia, `eventos` (compromissos com `task_id`) e `atrasadas`.
- Só a lista: `kaguya_list_tasks_today(only_chargeable=True)` mostra só o que depende dele.
- Semana com a agenda (Calendar Hub: tarefas, aniversários da Komi, eventos do Google já
  espelhados): `kaguya_list_week_with_hub()`.
- Para a agenda do Google além disso, use o conector Google Calendar da conta, se estiver ligado.

## Compromissos são criados na Kaguya

Reunião, consulta ou evento com horário: `kaguya_create_task(type="event", due_date=..., due_time=...)`.
Com início e fim ("das 14h às 16h"), complete com `kaguya_set_time_block(task_id, start_at, end_at)`.
A Kaguya já espelha isso no Google Calendar (calendário "Kaguya — Tarefas"). **Não** crie o mesmo
evento de novo pelo conector do Google Calendar, a menos que ele peça explicitamente "no meu
calendário principal" ou "manda convite".

## Esforço e quem faz (spec 088)

- **Esforço** (`effort` em `kaguya_create_task`/`kaguya_update_task`): 1 Rápida · 2 Média · 3 Alta energia; vazio = ainda não sei. Não use as tags antigas `#5min`/`#alta-energia`.
- **Quem faz** (`executor`): `me` · `ai_me` (IA e eu) · `ai` (só a IA, não ocupa o tempo do usuário).
- Não peça minutos para tarefa: pergunte "é rápida, média ou pesada?" só se precisar. Tarefa pesada que trava → proponha um primeiro passo de 5 minutos.
- Classificar o acúmulo só a pedido: `kaguya_list_tasks_to_classify` → propor por lote → esperar aprovação → `kaguya_classify_tasks` (tem desfazer: `kaguya_undo_bulk_update`).
- Tarefa que depende de uma pessoa: proponha Aguardando (`gtd_status="waiting"`, `waiting_person_id`, `follow_up_date`); nunca aplique sozinho.

## O que não se cobra

- **Evento** (`type="event"`) não se conclui e nunca está atrasado. Não liste evento passado como
  pendência.
- Tarefas com `flow_state` `review` (Homolog), `blocked`, `backlog`, `waiting` (delegada) ou
  `someday` **não são pendências dele**: nunca chame de atrasadas. Pode citá-las como "aguardando".
- "O que está atrasado?" → `atrasadas` do `kaguya_plan_my_day`. Ele escolhe quais puxar para o dia com
  `kaguya_add_to_my_day_by_name`.

## Kanban da lista `Makima Project` (`project_id=11`)

A lista `Makima Project` usa 5 colunas no Kanban. Passe `column_id` em `kaguya_create_task` / `kaguya_update_task`:

| Coluna (app) | `column_id` | `flow_state` | Quando usar |
|---|---|---|---|
| **Backlog** | `13` | `backlog` | Ideias, specs e pendências sem decisão de quando entram (padrão ao criar sem `column_id`; não cobra). |
| **Do Next** | `54` | `todo` | **Próxima** — no máximo as poucas tarefas já escolhidas para atacar. |
| **Doing** | `55` | `doing` | **Em execução** — trabalho realmente aberto agora (manter enxuto). |
| **Homolog** | `56` | `review` | **Aguardando / validar** — bloqueadas por teste manual, decisão do Gustavo, publicação/deploy ou serviço externo (não cobra). |
| **Done** | `57` | `done` | **Concluído** — histórico do que fechou. |

- Ideia ou pendência sem decisão → **Backlog** (`13`). Só suba para **Do Next** (`54`) poucas tarefas escolhidas.
- Trabalho realmente aberto agora → **Doing** (`55`).
- Esperando teste manual, decisão, deploy ou serviço externo → **Homolog** (`56`), não `Doing` nem concluída.
- Fechou de verdade → `kaguya_complete_task(task_id)` (move automaticamente para **Done**, `57`). Mover para fora de `Done` reabre.

## Espaço, agenda e planejamento

- **Trabalho × Pessoal:** toda lista tem um espaço. "Só o trabalho" → `space="work"` nas tools que
  aceitam. Grupos também têm espaço (`kaguya_create_group(name, context)`, `kaguya_set_group_context`).
- **Expediente:** "trabalho das 9 às 18" → `kaguya_set_schedule_prefs`. "Sábado vou trabalhar" →
  `kaguya_set_schedule_override(day, works=True)`; "terça é folga" → `works=False`. O tempo livre sai
  de `kaguya_my_day_status`.
- **Data × prazo:** `due_date` é quando ele pretende fazer; `deadline` é até quando precisa
  terminar ("tenho até sexta" → `deadline`). O prazo não pode ser antes da data.
- **Adiar:** `kaguya_update_task(start_date=...)` esconde a tarefa até o dia, sem mudar data nem prazo.
- **Aguardando alguém:** `gtd_status="waiting"` + `waiting_person_id` + `follow_up_date`.
- **Depender de outra:** `kaguya_add_dependency(task_id, blocked_by_id)` ("só depois de…").
- **Em massa:** `kaguya_bulk_update_tasks(task_ids, action, value)` devolve um `undo`. Se ele se
  arrepender, `kaguya_undo_bulk_update(undo)`.
- **Revisão:** `kaguya_list_projects_due_review()` (listas vencidas pela cadência) e
  `kaguya_get_planning_insights()` ("onde meu planejamento falha").
- **Recorrência:** `kaguya_set_task_recurrence` aceita vários dias, dias úteis, último dia do mês,
  `count` e `until`.

## Hábitos, metas, experimentos e foco

- Hábitos: `kaguya_list_habits`, `kaguya_check_in_habit`, `kaguya_habit_status`, `kaguya_create_habit`, `kaguya_set_habit_reminders`.
- Metas: `kaguya_create_goal`, `kaguya_add_milestone`, `kaguya_review_goal`. **A meta é dele:** grave com as palavras que ele usou;
  não reescreva nem proponha uma pronta. Fez a meta: `kaguya_log_goal` (`kind="minimum"` numa semana ruim). Semana difícil: `kaguya_set_goal_week`.
  Desfazer: `kaguya_restore_goal`, `kaguya_remove_goal_log`, `kaguya_undo_goal_review`, `kaguya_reopen_experiment`.
  "Item de saúde (só no app)" é de propósito: não pergunte o que é.
- Experimentos: `kaguya_create_experiment`, `kaguya_log_experiment`, `kaguya_review_experiment`. O check-in de um
  experimento é a ocorrência de uma tarefa recorrente: "vou acordar cedo por 5 dias" →
  `kaguya_create_experiment(..., create_task=True, due_time="06:30")`. Concluir a ocorrência = "fiz";
  o dia que passa sem concluir vira "não fiz" sozinho. Para usar uma tarefa que já existe:
  `kaguya_attach_experiment_task` (avise que a repetição dela passa a ser a do experimento).
- Foco: `kaguya_start_focus_session`, `kaguya_finish_focus_session`, `kaguya_cancel_focus_session`. Uma sessão ativa
  por vez.

## Pagamentos

- Pagou algo que tinha tarefa → `kaguya_complete_payment_task`. Conclui a tarefa **e** lança a despesa
  nas finanças (Nami) numa transação só.
- Conta futura com data → lance a despesa com `nami_create_transaction` quando for paga e crie o
  lembrete com `kaguya_create_expense_reminder`, que cria só a tarefa. Avise que o lembrete sozinho não
  lança a despesa.

## Resumo da manhã

O resumo das 07:00 chega pelos canais da Makima, não nesta conversa. Só se ele citar "o resumo de
hoje" ou responder algo como "aceita a 1 e a 3", chame `kaguya_get_pending_kaguya_digest()` e aplique com
`kaguya_apply_kaguya_digest_selection(accepted_ns=[...])`.
