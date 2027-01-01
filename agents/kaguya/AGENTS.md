# AGENTS.md — agents/kaguya

## O que é este agente

**Kaguya** é o agente especialista em **tarefas + agenda**. A partir da spec
`011-tasks-mvp`, o motor de tarefas é um **sistema próprio em PostgreSQL** (o mesmo banco
de Nami/Frieren/Journal) — o TickTick foi aposentado. A agenda continua vindo do **Google
Calendar via MCP**.

Princípio central: **paridade de canais**. Toda capacidade nasce como função na camada de
lógica (os módulos `tools_*.py`); o canal Telegram (este agente) e o canal
webapp (router `/api/tasks/*`) são fachadas finas e paritárias sobre ela. O app é 100%
utilizável sem o bot e vice-versa.

---

## Estrutura de arquivos

```
agents/kaguya/
├── __init__.py
├── schema_tasks_pg.sql   # schema completo do domínio (aplicado por scripts/setup_schemas.py)
├── task_state.py         # motor PURO: o que cada coluna/status SIGNIFICA (tipo da coluna, flow_state, "cobrável") — fonte única de quem cobra
├── tools_tasks.py        # camada de lógica: CRUD de tarefas/subtarefas, completar, posições
├── tools_projects.py     # camada de lógica: listas, grupos, colunas (Kanban), sidebar
├── tools_tags.py         # camada de lógica: etiquetas (tags) N:N — fatia 013 / P1
├── tools_filters.py      # camada de lógica: smart-lists (filtros salvos) — fatia 013 / P2
├── tools_views.py        # camada de lógica: views fixas de mercado (Todas/Hoje/Amanhã/Próx.7d/Inbox) — spec 034
├── tools_contexts.py     # camada de lógica: contextos de execução dedicados (CRUD) — spec 034
├── tools_review.py       # camada de lógica: revisão semanal guiada (6 passos) — spec 035, webapp-only
├── tools_kanban_views.py # camada de lógica: views de Kanban configuráveis — spec 024
├── tools_calendar.py     # camada de lógica: consulta por intervalo + projeção virtual — fatia 013 / P3
├── recurrence.py         # motor puro RRULE (next_occurrence, project_occurrences, build/describe)
├── habit_strength.py     # motor PURO (sem banco): fórmula da força do hábito (Loop) — fatia 014
├── tools_habits.py       # camada de lógica: hábitos + check-ins + histórico — fatia 014
├── experiment_adherence.py # motor PURO (sem banco): aderência de experimento (razão simples) — spec 029
├── tools_experiments.py  # camada de lógica: Tiny Experiments (CRUD + check-in = ocorrência da tarefa + pausa + review) — spec 029
├── goal_progress.py      # motor PURO (sem banco): progresso de meta (métrica + marcos) — spec 030
├── tools_goals.py        # camada de lógica: Metas (CRUD + marcos + vínculo de movimentos + review) — spec 030
├── goal_week.py          # motor PURO: a semana da meta (feita, difícil, cuidada) e quando perguntar — spec 113
├── goal_health.py        # o que é de saúde (meta, experimento, área) e fica só na Makima — spec 113
├── experiment_analysis.py # motor PURO: o que os registros de um experimento mostram, sem dizer causa — spec 113
├── goal_ai.py            # porta única da IA das metas: só a pedido, nunca em saúde — spec 113
├── hermes_goals.py       # leituras de metas e experimentos sem o conteúdo de saúde, para o Hermes — spec 113
├── goal_link_providers.py    # registry: vínculo de meta com outro agente (search/resolve) — spec 036
├── habit_source_providers.py # registry: fonte automática de hábito (get_activity) — spec 036
├── focus_stats.py        # motor PURO (sem banco): agrega sessões de foco (dia/hora/desfecho/streak/ranking) — spec 037 + 062
├── focus_achievements.py # motor PURO (sem banco): catálogo fixo de conquistas de foco — spec 062
├── focus_habit_provider.py   # provider da fonte automática "Foco (Kaguya)" p/ habit_source_providers — spec 062
├── tools_focus.py        # camada de lógica: sessões de foco (start/pause/finish/cancel/stats/heatmap/achievements) — spec 037 + 062 + 093
├── reminder_undo.py      # Desfazer dos botões de aviso de tarefa (estado anterior no token) — spec 093
├── capacity.py           # motor PURO (sem banco): compute_capacity() + compute_free_time() (dois tempos livres) — fatia 016 + spec 075
├── tz.py                 # "hoje"/"agora" em America/Sao_Paulo — fonte única de fuso (SP_TODAY_SQL, today_sp, now_sp) — spec 075
├── reminder_engine.py    # motor PURO dos lembretes do app (push): quando/o quê avisar, janela de graça, chaves de dedupe
├── reminder_sources.py   # leitura das fontes de lembretes (tarefas, hábitos, Komi, Google, resumo) com falha isolada
├── tools_schedule.py     # agenda de trabalho: expediente, almoço, acordar/dormir + exceções por dia — spec 075
├── tools_dependencies.py # dependências entre tarefas ("só começa depois de…", anti-ciclo) — spec 075
├── tools_bulk.py         # edição em massa em uma transação + undo por snapshot — spec 075
├── tools_logbook.py      # concluídas (logbook) e lixeira detalhada — spec 075
├── tools_templates.py    # duplicar e templates de tarefa/lista — spec 075
├── tools_stats.py        # StatsPayload do DS + bloco de planejamento (webapp) — spec 075
├── planning_stats.py     # motor PURO: planejado × feito, empurradas, estimativas, sobrecarga, achados — spec 075
├── people_space.py       # pessoas por espaço Trabalho/Pessoal: reexporta o contrato da Komi (people.context) — spec 075/077
├── birthdays.py          # ponte: create_task(type=birthday) grava o aniversário na Komi (NÃO cria tarefa) — spec 077
├── digest.py             # digest matinal (tarefas/agenda) → WhatsApp: contexto + sugestão Gemini + tools de resposta pendente
├── digest_hermes.py      # digest escrito pelo Hermes: `preparar_digest_dia`/`salvar_digest_dia`, respeita `MOTOR_KAGUYA_DIGEST` — spec 082
├── komi_provider.py      # provedor da Memória da Komi: backlinks `task` (vinculadas) e `task_waiting` (aguardando a pessoa) — spec 077
├── gcal.py               # cliente Google Calendar compartilhado (read all / write main) — fatia 019 + MIRRORED_SOURCES/ensure_mirror_calendar/list_raw_events (spec 069)
├── gcal_sync.py          # espelho best-effort: push/remove tarefas no GCal "Kaguya — Tarefas" — fatia 019
├── gcal_mirror.py        # espelho best-effort: Calendar Hub → 7 calendários Google dedicados (id de evento determinístico, diff) — spec 069
├── calendar_prefs.py     # CRUD da tabela calendar_prefs (visibilidade + cor + contexto Trabalho/Pessoal) — fatia 019 / spec 038
├── calendar_hub.py       # agregador: register/list_sources/aggregate fan-out best-effort — fatia 019
├── tools.py              # FACHADA: re-exporta a lógica + wrappers + cross-agent (Nami + Calendar Hub)
├── toolset.py            # TOOLS: list[Callable] — as tools públicas, reaproveitadas pelo host MCP (`mcp_servers/makima`) e pelo agent.py — spec 064
├── agent.py              # create_kaguya_agent() — factory (só o McpToolset do Calendar)
└── AGENTS.md             # este arquivo

mcp_servers/calendar/server.py   # único MCP da Kaguya (Google Calendar)
```

> Não há mais `mcp_servers/ticktick/` nem variáveis `TICKTICK_*`. A Kaguya não depende de
> nenhuma API externa de tarefas.

---

## Como o agente é criado

Continua **factory** (`create_kaguya_agent()`) porque o `McpToolset` do Calendar instancia
um processo filho a cada criação (não pode ser compartilhado). O coordinator chama a factory
em `create_makima()`.

```python
# coordinator/agent.py
from agents.kaguya.agent import create_kaguya_agent
kaguya_agent = create_kaguya_agent()   # instancia só o McpToolset do Calendar
```

As tools de tarefas são **funções Python** registradas direto (não MCP).

---

## Camada de lógica (a fonte única)

### `tools_tasks.py` — tarefas e subtarefas

| Função | O que faz |
|---|---|
| `list_tasks(project_id, include_completed)` | tarefas-pai da lista, com subtarefas aninhadas |
| `list_tasks_today(space?, only_chargeable?)` | `{overdue, today}` — abertas com `due_date <= hoje`; `only_chargeable=True` tira Homolog/Blocked/Backlog e GTD aguardando/algum dia (ver "Estados que não cobram") |
| `search_tasks(query)` | busca por título/descrição (ILIKE) |
| `list_trash(project_id?)` | soft-deletadas (restauráveis) |
| `create_task(..., column_id?, recurrence?, tags?)` | cria tarefa/subtarefa; sem lista → Inbox; lista **com board** → 1ª coluna (ou `column_id` explícito) para aparecer no Kanban; `recurrence={rrule,mode}` opcional; `type=birthday`+data → **não cria tarefa**: grava o aniversário na pessoa da Komi (spec 077); `tags=["mercado",...]` cria/vincula etiquetas |
| `update_task(task_id, ..., recurrence?, clear_recurrence?, tags?)` | edita; trocar de lista aplica a regra da coluna; anexa/edita/remove recorrência; `tags=[...]` **substitui** o conjunto de tags (lista vazia = remover todas) |
| `complete_task(task_id, cascade, end_series?)` | completa; subtarefas abertas sem cascade → `needs_cascade`; numa recorrente gera a próxima (`generated_task_id`); `end_series=True` encerra a série |
| `reopen_task(task_id)` | reabre; bloqueia se o pai está concluído |
| `reorder_task(task_id, after_id?, before_id?)` | posição esparsa ×1000 + renormalização |
| `delete_task(task_id, scope="this")` / `restore_task` | soft delete / restaura; recorrente: `scope=this` (gera próxima) \| `series` (desativa a regra) |
| `set_recurrence(task_id, rrule, mode)` / `clear_recurrence(task_id)` | anexa/remove a regra (exige `due_date`) |
| `get_task(task_id)` | detalhe de uma tarefa (subtarefas, recorrência, tags) — usado pelos chips `[[id\|Título]]` do editor |
| `move_task(task_id, new_parent_id, after_id?, before_id?)` | drag-and-drop de árvore: re-parenteia e posiciona (anti-ciclo; profundidade máx. 12) — spec 025 |
| `list_eisenhower_tasks()` | tarefas abertas com os campos da classificação Eisenhower — fatia 017 |
| `add_to_my_day` / `remove_from_my_day` / `reschedule_pending` / `set_estimate` / `set_time_block` / `clear_time_block` / `list_my_day` | Meu Dia + time-blocking — fatia 016 (servem `GET /api/tasks/my-day` e os wrappers do agente) |

`_complete_task_on_cursor(cur, ...)` é a versão transacional reusada pelo pagamento atômico
(pagamentos recorrentes também regeneram a próxima ocorrência atomicamente).

### Recorrência (Fase 2 / fatia 012) — `recurrence.py`

Motor **puro** (`agents/kaguya/recurrence.py`, sem banco) com a aritmética RRULE (RFC 5545 via
`python-dateutil`): `next_occurrence(rrule, anchor_date, mode, current_due, completed_on)`,
`project_occurrences(rrule, anchor_date, mode, live_due, window_start, window_end)` (projeção
virtual para o calendário — só `fixed`, limitada à janela, estritamente após a ocorrência viva),
`build_rrule(...)`, `describe_rrule(...)` (pt-BR). Dois modos: `fixed` (âncora manda) e
`after_completion` (conta da conclusão real). Modelo **"completar-e-gerar"**: cada ocorrência é
uma linha; concluir consome a atual (vira histórico) e gera **uma** próxima (subtarefas resetam),
realocando a regra (`task_recurrences`, 1:1 com a tarefa viva). Semântica e os 9 edge cases:
`specs/012-tasks-recurrence/research.md` (gate em `tests/agents/test_kaguya_recurrence.py`).

### `tools_tags.py` — etiquetas (tags) — fatia 013

Relação **N:N** tarefa↔tag (`task_tag_links`); nome único ignorando caixa (`uq_task_tags_name`).
`list_tags`, `create_tag`, `update_tag`, `delete_tag` (cascade nos vínculos), `list_tasks_by_tag`,
e o incremental `add_task_tag`/`remove_task_tag`; `list_tags_with_counts` (tags com nº de tarefas abertas/total, para a tela de gestão) e `merge_tags(source_id, target_id)` (move os vínculos sem duplicar e exclui a tag de origem, numa transação). Helpers transacionais reusados por
`tools_tasks` (mesma transação): `_resolve_or_create_tag` (reuso case-insensitive — SC-002),
`_set_task_tags` (semântica *set*), `_attach_tags` (anexa as tags às listagens, 1 query).

### `tools_filters.py` — smart-lists (filtros salvos) — fatia 013 / P2

Filtros salvos como objetos de 1ª classe (`task_filters`). A **DSL de regras** da master
(`{combinator: and|or, conditions: [{field, op, value}]}`) é traduzida em `WHERE` **sempre
parametrizado** por `_build_where_from_rules` — valores nunca são interpolados no SQL (SC-003).
Campos: `priority`, `due_date` (com atalhos `today`/`Nd`/`overdue`/`none`/`within`), `tag`,
`project_id`, `state`, `text`. Default "só abertas" quando não há condição `state`. Referência
órfã (tag/lista excluída) **não casa nada e não quebra**, e volta em `orphans` (SC-006).
Funções: `list_filters`, `create_filter` (rejeita regra vazia), `update_filter`, `delete_filter`,
`my_day` compara com o Meu Dia **de hoje** (dias antigos não contam) e `overdue` é um pedaço só, entre parênteses,
para valer também em regra com OU (spec 110). `list_tasks_by_filter` (webapp, por id), `list_tasks_by_filter_name` (Telegram, por nome) e a
built-in `list_today_overdue` ("Hoje + Vencidas", **não** persistida). `with_space(rules, space)` embrulha qualquer regra num grupo aninhado + condição de espaço (`work`/`personal`) sem alterar o combinador do usuário.

**Built-ins GTD** (`BUILTIN_FILTERS`, também fixos no código — *Getting Things Done*): além de
"Hoje + Vencidas", o `list_builtin_filters` expõe **Próximas Ações** (`next-actions`), **Aguardando**
(`waiting`), **Algum dia** (`someday`), **Rápidas** (`quick`, esforço 1), **Média** (`medium`, esforço 2) e **Alta energia** (`energy`, esforço 3) — spec 088: o esforço é a coluna `tasks.effort`, não mais tag; `executor` (`me`/`ai`/`ai_me`) diz quem faz; `deadline_time` é a hora do prazo (informativa);
`list_tasks_by_builtin(key)` abre cada um. **Spec 034**: as 3 listas de estado consultam o
**status GTD real** (`tasks.gtd_status`) — as tags reservadas `#aguardando`/`#algum-dia` foram
migradas e aposentadas (schema roda a conversão idempotente). Mapeamento: Listas = Áreas · Tags =
Contextos leves (não confundir com `task_contexts`, o campo dedicado) · Smart-lists = listas de
ação. No webapp são ids-sentinela negativos na sidebar; no Telegram resolvem por nome
(`list_tasks_by_filter_name`). DSL ganhou os campos `gtd_status` (eq/none) e `context_id`
(eq/none), e o atalho de data `"tomorrow"` em `_resolve_relative_date`.

### `tools_views.py` — views fixas de mercado (Todas/Hoje/Amanhã/Próximos 7 Dias/Inbox) — spec 034

Bloco fixo no TOPO da sidebar (FR-006), **não editável** — sem linha em `task_filters`, puro
código reusando `_build_where_from_rules`/`_run_filter_rules` de `tools_filters.py`.
`list_view_all/today/tomorrow/next7/inbox()` + `get_view_counts()` (badges da sidebar).
"Próximos 7 Dias" inclui hoje (decisão de produto — research.md R7).

### `tools_contexts.py` — contextos de execução dedicados — spec 034

CRUD simples (`list_contexts`/`create_context`/`update_context`/`delete_context`) sobre a
tabela `task_contexts` — **campo dedicado**, não tag N:N: no máximo **um** contexto por tarefa
(`tasks.context_id`, `ON DELETE SET NULL` — excluir o contexto só desassocia, nunca apaga
tarefas). Nome único ignorando caixa. Sem SEED — o usuário começa com zero contextos.

### Processamento do inbox (GTD clarify) — spec 034

`process_inbox_item(task_id, decision, ...)` em `tools_tasks.py` aplica uma das 6 decisões do
wizard (`next_action`/`waiting`/`someday`/`schedule`/`done`/`trash`) reusando
`update_task`/`complete_task`/`delete_task` — nenhuma regra de negócio duplicada. A fila
(`list_inbox_queue()`) é **100% derivada** (sem coluna de "processado"): tarefas-pai do Inbox,
vivas, abertas, com `gtd_status IS NULL` e `due_date IS NULL`. Cada decisão tira o item da fila
via uma coluna já existente — `gtd_status` (status), `due_date` (agendar), `completed_at`
(concluir) ou `deleted_at` (lixo). `tasks.gtd_status`/`waiting_note`/`waiting_since` são
geridos por `update_task`: entrar em `waiting` reseta `waiting_since = now()`; sair de
`waiting` limpa `waiting_since` (mas preserva `waiting_note`); setar `due_date` numa tarefa
`someday` limpa o status (FR-012 — datas e "algum dia" são contraditórios). Ao gerar a próxima
ocorrência de uma recorrente, `gtd_status`/`context_id`/`waiting_note` são herdados (uma nova
entrada em "waiting" ganha `waiting_since` fresco).

### Revisão semanal guiada (`tools_review.py`) — spec 035

Fecha o bloco GTD aberto pela spec 034 com um ritual de **6 passos fixos**
(`_ALL_STEPS = ["inbox", "next_actions", "waiting", "lists", "calendar", "someday"]`), cada um
mostrando dados **ao vivo** (nenhum passo tem snapshot — o dado exibido é sempre a consulta
atual, mesmo numa revisão retomada semanas depois). **Webapp-only**: nenhuma função aqui é
registrada como tool no agente ADK — pelo Telegram só o lembrete de domingo chega (abaixo), o
wizard em si é `WeeklyReviewModal` em `webapp/frontend/src/pages/kaguya/components/ReviewFlows.tsx`.

Tabela `task_weekly_reviews` (`id`, `started_at`, `completed_at`, `steps_seen TEXT[]`, `note`):
`start_or_resume_review()` retoma a aberta (`completed_at IS NULL`) ou cria uma nova — o índice
único parcial `uq_task_weekly_reviews_open` garante no máximo uma aberta **no schema**, não só
na aplicação. `mark_step_seen(review_id, step)` é idempotente (`array_append` condicional).
`complete_review(review_id, note)` exige `steps_seen ⊇ _ALL_STEPS`, senão devolve
`{"status": "error", "error": "steps_pending", "missing": [...]}` — tratado como um "pedido de
confirmação" (200), não erro de validação (mesmo padrão de `needs_cascade` em `complete_task`).

Cada passo reusa integralmente uma função já existente — nenhuma lógica de negócio duplicada:

| Passo | Fonte |
|---|---|
| 1. Inbox zero | `list_inbox_queue()` + `process_inbox_item()` (spec 034) |
| 2. Próximas ações | `BUILTIN_FILTERS["next-actions"]` (spec 034) |
| 3. Aguardando | `list_waiting_ordered()` (nova — mesmas condições do built-in `waiting`, mas com `ORDER BY waiting_since ASC NULLS LAST`, pois a DSL genérica de smart-lists não tem `order_by`) |
| 4. Listas/projetos | `get_sidebar()` (agora com `task_projects.last_reviewed_at`) + `mark_project_reviewed(project_id)` (nova) |
| 5. Calendário | `calendar_hub.aggregate()` + `list_tasks_in_range()`, chamados 2× (semana passada/semana que vem) — leitura pura |
| 6. Algum dia/talvez | `BUILTIN_FILTERS["someday"]` (spec 034) |

`get_open_review()` (leitura pura da revisão aberta, `None` se não houver), `get_last_completed_review()`/`list_review_history()` alimentam o indicador "última revisão há
N dias" do painel (US4) — o "há N dias" é calculado no FRONTEND a partir do `completed_at` ISO,
nunca no backend com `CURRENT_DATE` puro (regra global do fuso). `get_reminder_summary()` é
usado só pelo job agendado `weekly_review_reminder` (`scripts/send_weekly_review_reminder.py` →
`scheduler/jobs.py::run_weekly_review_reminder` → `scheduler/registry.py`, domingo 20:00
America/Sao_Paulo) — dispara **somente se** nenhuma revisão foi concluída nos últimos 7 dias
corridos; ver `scheduler/AGENTS.md`.

### `tools_kanban_views.py` — views de Kanban configuráveis — spec 024

Views de board **globais** (tabela `kanban_views`, sem `project_id`) salvas/nomeadas. Cada
view guarda `display` (adornos visíveis + 3 métricas do rodapé). A coluna `filter` é herança: desde a **spec 110** quem guarda filtro
é a smart-list, e o schema leva o filtro de uma view antiga para `task_filters` com o mesmo nome (idempotente). `list_views`/`create_view`/`update_view`/
`delete_view` — `_validate_display` checa 3 slots + adornos conhecidos; o filtro reusa
`_validate_rules`. A view built-in **"Completa"** (`is_builtin`, semeada pelo schema com
índice parcial `uq_kanban_views_builtin`) é **imutável** (update/delete → erro → HTTP 400).
`list_board_tasks(project_id, rules)` carrega o board reusando `list_tasks` (subtarefas/tags)
e o motor `_build_where_from_rules(default_open=False)` por **interseção de ids** — sem
reimplementar a semântica do filtro. `list_board_for_view(view_id, project_id)` resolve o
filtro salvo da view e delega a `list_board_tasks` (é o que o endpoint `/{id}/board` chama).
Filtros **avulsos** (não salvos numa view) usam `filter_board(project_id, rules)` (board de uma lista), `filter_group_board_ids(group_id, rules)` (ids do quadro do grupo; o cliente filtra por eles, `POST /groups/{id}/board-filter`) e `filter_task_ids(rules, space)` (ids de qualquer lista, usado pela Matriz de Eisenhower). A view ativa por lista é estado de UI (localStorage do
webapp), não vive no banco. Router: `/api/tasks/kanban-views/*` + `/{id}/board`.

### `tools_calendar.py` — calendário / consulta por intervalo — fatia 013 / P3

`list_tasks_in_range(start_date, end_date, project_id?)`: tarefas datadas reais na janela
**mais** as ocorrências **virtuais** das recorrentes ativas (projetadas por
`recurrence.project_occurrences`, marcadas `is_virtual=True` + `series_task_id`). **Nada é
materializado** — o invariante "uma ocorrência viva por série" da 012 é preservado (SC-005).
Serve a view de calendário do webapp e a consulta "o que tenho essa semana" do Telegram (FR-017).
**Spec 028**: inclui tarefas de **qualquer nível** — pais e **subtarefas datadas** (filtro
`parent_id IS NULL` removido); subtarefas trazem `parent_title` (LEFT JOIN com a mãe) para o
badge ↳. A projeção virtual continua só nas raízes (recorrência é 1:1 com a tarefa raiz).

### `tools_projects.py` — listas, grupos, colunas

`get_sidebar`, `create_project`, `update_project`, `delete_project(mode)`, `create_group`,
`update_group`, `delete_group`, `list_columns`, `create_column`, `update_column`,
`delete_column`, `reorder_columns`, `resolve_project_id_by_name`.

**Funções adicionadas (spec 025):**

- **`copy_columns(source_project_id, target_project_id)`** — copia estrutura de colunas
  (nomes + ordem + `is_done_column`) de um board para outro em uma única transação
  (tudo-ou-nada). Só funciona se o destino ainda não tiver board. Não copia tarefas.
  Exposto via `POST /api/tasks/projects/{id}/copy-columns`. Permite que o usuário reaproveite
  um board existente ao ativar o Kanban de uma lista nova.

- **`get_group_board(group_id)`** — agrega o board de um grupo inteiro: valida o grupo,
  busca todas as listas filhas (não arquivadas), reúne suas colunas e as **unifica por nome**
  (`LOWER(TRIM(name))`) — colunas de mesmo nome de listas diferentes viram uma coluna só,
  com `members: [{project_id, column_id}]`. `is_done=True` se qualquer membro for done;
  `position=min` dos membros. Chama `list_tasks` por lista e concatena. Retorna
  `{group, lists, columns (unificadas), tasks}`.
  Exposto via `GET /api/tasks/groups/{id}/board`.

- **`reorder_columns(project_id, ordered_ids)`** — reordena as colunas do board de uma lista numa
  transação: exige TODAS as colunas da lista, sem repetir (senão erro) e regrava `position` ×1000.
  `PUT /api/tasks/projects/{id}/columns/order`. No quadro de uma lista, a UI arrasta a coluna pela
  alça do cabeçalho; o botão "Colunas" abre o `ColumnsManagerModal` (renomear, tipo, concluídas,
  excluir, criar e reordenar num lugar só; grava tudo ao salvar). O board de grupo não reordena.

**Regras de negócio** (validadas aqui): Inbox indelével/inarquivável; no máximo uma coluna
`is_done_column` por lista; captura órfã → Inbox; mover entre listas → primeira coluna do
destino (ou sem coluna); posições esparsas com renormalização transparente.

Mutações retornam `{"status": "ok"|"error", ...}`; listagens retornam o dado direto.

### Hábitos (Fase 4 / fatia 014) — `habit_strength.py` + `tools_habits.py`

Motor **puro** (`habit_strength.py`, sem banco) com o modelo **"caixa d'água"** (substitui a
fórmula Loop): `summary(done_dates, weekly_target, *, weight=0.1, today, window=60)` roda uma EMA
de **peso fixo** (`score_hoje = peso·fez + (1-peso)·score_ontem`, peso 0.1 = histórico pesa 90%)
e **reescala pela meta** (`expected_level(weekly_target) = min(meta/7, 1)`). Devolve as **3
dimensões**: `consistency` (0–100, a nota), `trend` (`up`/`down`/`flat`, via 2 EMAs rápida/lenta) e
`recent_done`/`recent_total` (cumpridos nas últimas 2 semanas). `met_target(value, target)`
resolve sim/não vs mensurável. Tudo **calculado na leitura**, nunca persistido (gate puro em
`tests/agents/test_kaguya_habit_strength.py` — SC-006: falha isolada não derruba a consistência;
3 de 3 num 3x/semana = ~100).

Camada de lógica (`tools_habits.py`): `list_habits`/`get_habit` (com
`consistency`/`trend`/`recent_*`/`done_today` — `_weekly_target` converte `freq_num/freq_den` em
vezes/semana), `create_habit`, `update_habit`, `archive_habit`/`unarchive_habit` (soft delete por
`archived_at`), `check_in` (upsert — 1/dia, `UNIQUE (habit_id, date)`; devolve o score
recalculado), `remove_check_in`, `get_habit_history(year)` (esparso, para o heatmap) e
`resolve_habit_id_by_name` (Telegram fala por nome). Mensurável conta como cumprido quando
`value >= target_value`.

#### Alertas de hábito no Google Calendar + Meu Dia (spec 067)

Duas capacidades novas, **ambas independentes do motor de força acima** — nem `schedules`
(dias/horários do alerta) nem a duração/seleção no Meu Dia entram em `HS.summary` de forma
alguma; a régua de consistência continua sendo só `freq_num`/`freq_den`.

**Alertas** — tabela `habit_schedules` (no máximo um horário por dia da semana, por hábito;
`weekday` é o **código iCal** `MO`..`SU`, não um índice numérico — o repo tem duas convenções
conflitantes de índice de dia: `recurrence.py` segunda=0, `dateUtils.ts` `WEEKDAY_1`
domingo=0). Cada linha vira um evento **recorrente semanal** (agora **sem alerta do Google** — quem avisa é o app por push, ver
"Lembretes nativos do app") no calendário dedicado
**"Kaguya — Hábitos"** (separado de "Kaguya — Tarefas" — o usuário pode silenciar/ocultar
hábitos no app do Google sem afetar tarefas). `time_of_day = NULL` marca o dia como evento de
**dia inteiro** (aparece na agenda, mas o Google não dispara push nesse tipo de evento por
padrão — trade-off aceito). `habits.reminder_lead_min` (antecedência do popup, dias com hora) e
`habits.duration_min` (tamanho do bloco no evento; `NULL` cai num padrão de 30min só no
evento — não afeta a capacidade do Meu Dia) completam o modelo.

`tools_habits.set_habit_schedule(habit_id, schedules)` tem **semântica de set** (o conjunto
enviado substitui o anterior por inteiro — mesmo padrão de `_set_task_tags`), mas faz um
**diff** internamente (`_replace_schedules_on_cursor`) em vez de apagar-e-recriar: dias que
permanecem preservam o `google_event_id` (o `gcal_sync` só faz `PATCH`, nunca recria o evento);
só os dias que saem do conjunto disparam a exclusão do evento correspondente
(`gcal_sync.remove_schedule_events`). `create_habit`/`update_habit` aceitam `schedules`
opcional (mesma convenção de `source_provider_id`: em `update_habit`, `None` = "não enviado"
preserva o conjunto atual; uma lista — mesmo vazia — **substitui**). Gatilhos best-effort
(lazy import + `try/except Exception: pass`, sempre depois do commit, mesmo padrão de
`gcal_sync.push_task`): `create_habit`/`update_habit`/`set_habit_schedule`/`unarchive_habit`
chamam `gcal_sync.push_habit`; `archive_habit` chama `gcal_sync.remove_habit_events`.

**Meu Dia** — `habits.my_day_date` (mesma forma/semântica de `tasks.my_day_date`) via
`add_habit_to_my_day`/`remove_habit_from_my_day`. É a **única** forma de um hábito aparecer no
Meu Dia — hábito não selecionado é invisível ali. `tools_tasks.list_my_day()` carrega os
hábitos com `my_day_date = hoje` (import lazy de `tools_habits`) numa chave nova `habitos`;
`capacity.py` não muda uma linha — a duração dos hábitos selecionados só é concatenada à lista
de `estimativas` antes de chamar `compute_capacity` (mesma técnica que a spec 038 usou para o
split Trabalho/Pessoal). Hábitos não têm contexto Trabalho/Pessoal: a duração entra em
`capacity` (total) e `capacity_personal`, nunca em `capacity_work`, e o modo férias
(`hide_work`, spec 065) não os filtra.

**Fachada (`tools.py`, paridade FR-007)**: `set_habit_reminders(habit, weekdays, time="")`
(resolve por nome/id, `weekdays` em português separado por vírgula, `time` vazio = dia
inteiro) e `add_habit_to_my_day_by_name(habit)`.

**`gcal.py`** ganhou suporte a `recurrence` em `create_event`/`update_event` (lacuna real do
repo até a spec 067 — nada nunca setou esse campo da API; lista de strings com prefixo
`RRULE:`, diferente da convenção interna de `recurrence.build_rrule`, que não tem o prefixo) e
`_ensure_calendar(name, description)`, generalização de `ensure_kaguya_calendar` com cache em
dict — `ensure_habits_calendar()` é o wrapper novo.

**Visibilidade seletiva por consumidor, não por exclude default.** Decisão de produto (pedida
pelo usuário depois do primeiro deploy): os alertas de hábito DEVEM aparecer na tela de
Calendário do webapp, mas NÃO devem inflar a capacidade do Meu Dia nem poluir o digest
matinal. `"Kaguya — Hábitos"` **não** entra no `exclude` padrão de `gcal.list_events()`
(que continua só `("Kaguya — Tarefas", "TickTick")`) — quem não deve ver os alertas passa um
`exclude` explícito incluindo esse nome: `tools_tasks._gcal_events_for_day` (Meu Dia) e
`digest.build_digest_context` (WhatsApp). `GET /api/tasks/calendar/events`
(`webapp/backend/routers/tasks.py`) usa o exclude padrão sem override, então mostra os
alertas normalmente — inclusive como uma fonte própria e toggleável na sidebar
(`GET /api/tasks/calendar/sources`, que só pula `is_kaguya` = "Kaguya — Tarefas", nunca
"Kaguya — Hábitos").

**Achado ao implementar isso**: a chave do cache de 60s de `list_events()` (`_events_cache`)
não incluía `exclude` — duas chamadas para o MESMO intervalo com `exclude` diferentes
colidiam na mesma entrada, e uma das duas recebia o resultado filtrado errado. Corrigido:
`cache_key = (date_from, date_to, exclude)`.

**Hábitos saíram do digest matinal** (`digest.py`, ver seção própria abaixo) — o `habits_pending`
antigo tratava todo hábito como devido todos os dias (ignorava `freq_num`/`freq_den`); o alerta
de hábito agora é o evento no Google Calendar, com os dias/horário certos.

### Tiny Experiments (spec 029) — `experiment_adherence.py` + `tools_experiments.py`

Um **experimento** é uma prática testável COM PRAZO ("Vou [ação] por [duração]"), com check-ins
periódicos (fez? / sensação 1–5 / nota) cuja **aderência perdoa falhas**. Difere do hábito
(contínuo, sem fim): tem início/fim, pode ser **pausado/retomado** e encerra com uma **revisão**
(veredicto `persist`/`pause`/`pivot` + aprendizado). **Webapp-first** na época da spec 029 (desde a spec 075 o `toolset.py` também expõe estas tools ao Hermes — ver 'Toolset do Hermes'): nesta fatia NENHUMA função
é registrada no agente ADK (research D6) — `tools.py` só re-exporta, marcando o ponto de extensão.

Motor **puro** (`experiment_adherence.py`, sem banco): `summary(start_date, end_date, cadence,
status, paused_at, paused_period_days, logs, today)` devolve os derivados
(`periods_done`/`periods_expected`/`adherence_pct`/`logged_current`/`days_remaining`/`is_overdue`).
Aderência = **razão simples** `cumpridos / esperados` capada em 100 (uma falha isolada **não zera**
— SC). "Período": diária = o dia; semanal = a **segunda-feira** da semana (via `monday_of`).
Períodos pausados saem de `periods_expected` (D4/FR-017). Tudo calculado na leitura, nada
persistido (gate puro em `tests/agents/test_kaguya_experiment_adherence.py`).

Camada de lógica (`tools_experiments.py`): `create_experiment`, `list_experiments(include_completed)`,
`get_experiment` (com `logs`), `update_experiment` (sentinela `_UNSET`), `delete_experiment`
(**hard delete** — CASCADE nos check-ins, D3), `log_experiment` (**upsert** por
`(experiment_id, period_date)`; backfill dentro de `[start,end]`; normaliza p/ segunda na semanal),
`remove_log`, `pause_experiment`/`resume_experiment` (transições `active ⇄ paused`; acumula
`paused_period_days` no resume), `review_experiment(verdict, review)` (fecha em `completed`;
fecha a pausa aberta antes da aderência final) e `list_experiments_due_today()` (para o Meu Dia —
ativos cuja cadência cai hoje e sem check-in no período). "Hoje" sempre em **UTC-3**.

**Check-in = ocorrência da tarefa recorrente** (substitui os "checkpoints" N:N). Um experimento tem no máximo
UMA tarefa (`tiny_experiments.series_id` = `tasks.series_id`), criada junto (`create_experiment(create_task=True,
task_title?, due_time?, project_id?)`, atômico) ou anexada depois (`attach_experiment_task`; `detach_experiment_task`
só desfaz o vínculo). A regra sai do experimento, modo `fixed`, âncora = início: diária `FREQ=DAILY;UNTIL=<fim>`;
semanal `FREQ=WEEKLY;BYDAY=<dia do início>;UNTIL=<fim>` (`UNTIL`, não `COUNT`: mudar as datas só reescreve o `UNTIL`).
Cada ocorrência é o check-in do período do **seu vencimento**:
- **concluir** (`_complete_task_on_cursor` → `_checkin_from_occurrence_on_cursor`) grava `done=TRUE, auto_logged, task_id`
  preservando sensação/nota; a próxima sai do vencimento (não de hoje), para cada período ter a sua;
- **reabrir** (`_undo_checkin_on_cursor`) apaga o log sem reflexão, ou grava `done=FALSE` se houver nota/sensação;
- **período encerrado sem concluir** (`close_missed_experiment_occurrences`, job `experiment_missed` às 00:05 + preguiçoso
  em `list_experiments`/`get_experiment`/`list_my_day`): log `done=FALSE` (nunca sobrescreve um registro), ocorrência
  fechada como `tasks.skipped` (+ `completed_at`, atividade `skipped`) e a próxima gerada. Pausado só avança a série;
- **corrigir à mão** (`log_experiment`): "fiz"/"não fiz" no período ainda aberto conclui/pula a ocorrência; num período
  já fechado só troca o `skipped`. `review_experiment` encerra a série (ocorrência viva para a lixeira, regra desativada);
  `delete_experiment` mantém a tarefa.
`tasks.skipped` sai de estatísticas, logbook (contagem) e foco; o logbook mostra "Não fiz". `get_experiment` traz `task`
e `periods` (linha do tempo do motor puro `timeline()`: `done`/`missed`/`today`/`future`/`paused`/`empty`);
`get_task_experiment(task_id)` alimenta o painel da tarefa; `list_experiments_due_today` ignora experimentos com tarefa
(a ocorrência já está no Meu Dia). Hábitos não geram mais check-in. `tiny_experiment_links` é **legado** (não lido nem
escrito; `scripts/migrate_kaguya_experiment_series.py` converte os vínculos de tarefa). `goal_id` (vínculo com Metas) vem da spec 030 (D5).

### Metas (spec 030) — `goal_progress.py` + `tools_goals.py`

Uma **meta** é a camada de **direção** com prazo à qual os experimentos/tarefas/hábitos (os
"movimentos") se vinculam. O progresso combina uma **métrica-alvo** (atual/alvo) e **marcos**
(concluídos/total), encerra com uma **revisão** (desfecho `achieved`/`missed`/`revise` +
aprendizado). **Webapp-first** na época (D8; desde a spec 075 o `toolset.py` expõe `create_goal`…`review_goal` ao Hermes, mas o agente ADK legado segue sem elas) — `tools.py` só re-exporta.

Motor **puro** (`goal_progress.py`, sem banco): `progress(metric_target, metric_current,
milestones_done, milestones_total)` devolve `metric_pct`/`milestones_pct`/`progress_pct` (média das
dimensões presentes; `None` se nenhuma — meta direcional); `metric_pct` **satura em 100** quando o
valor passa do alvo; `deadline_status(deadline, status, today)` dá `days_remaining`/`is_overdue`.
Calculado na leitura, nada persistido (gate puro em `tests/agents/test_kaguya_goal_progress.py`).

Camada de lógica (`tools_goals.py`): `create_goal`, `list_goals(include_completed)`, `get_goal`
(com `milestones` + `movements`), `update_goal` (sentinela `_UNSET`; inclui `metric_current`),
`delete_goal` (lixeira desde a spec 113; os itens vinculados continuam), `add_milestone`/
`update_milestone`/`delete_milestone`, `list_goal_areas` (contagem de ativas por área — SC-006),
`link_movement`/`unlink_movement`/`list_linkable_items` (vínculo de movimentos) e `review_goal`
(encerra). "Hoje" sempre em **UTC-3**.

**Vínculo (D1)**: coluna `goal_id` (FK `ON DELETE SET NULL`) em `tiny_experiments`, `tasks` e
`habits` — cardinalidade "um item ↔ no máximo uma meta". Excluir a meta **desvincula**, nunca
apaga os itens (FR-010/SC-005). `get_goal.movements` agrega os três tipos por `goal_id`, reusando
`get_experiment`/`get_habit` para o status derivado. Persistência: 2 tabelas em `schema_tasks_pg.sql`
(`goals`, `goal_milestones`) + as 3 colunas `goal_id` (migração idempotente — a de `tiny_experiments`
é o gancho D5 que a 029 reservou). A 029 **não muda** (só ganha a coluna).

### Metas que combinam com os valores (spec 113)

**A meta é da pessoa.** A Kaguya pergunta, confere e sugere testes; nunca escreve, completa ou reescreve a meta. O título é gravado como foi digitado.

- **Campos:** `value_area` (chave de uma das 12 áreas da Violet; o texto do valor nunca é copiado), `weekly_target`/`weekly_current`,
  `minimum_text` (semana ruim), `starter_text`, `obstacle_text` e `about_health`. `status` ganhou `draft` (meta guardada enquanto a pessoa testa).
- **Semana** (`goal_week.py`, segunda a domingo): `log_goal(kind="normal"|"minimum")` grava um registro por dia; `set_goal_week(hard, note)` marca a
  semana difícil. O mínimo conta igual. "Cuidada" é calculada, nunca gravada. Nada devolve sequência, falha ou atraso (`is_overdue` saiu da meta).
- **Revisão:** `review_goal(decision="continue"|"change"|"let_go")`, no máximo um convite por mês e um no fim do prazo.
- **Fim do experimento:** `get_experiment` traz `analysis` (`experiment_analysis.py`); `review_experiment` guarda a foto em `close_snapshot` e
  `reopen_experiment` desfaz, inclusive a tarefa do check-in.
- **Desfazer:** `delete_goal` manda para a lixeira (`deleted_at`) e `restore_goal` traz de volta; `update_goal`, `log_goal` e `set_goal_week` devolvem
  `previous`; `undo_goal_review` desfaz a revisão.
- **Saúde** (`goal_health.py`): é de saúde se a pessoa marcou, se a área é a de saúde ou se a meta do experimento é. O conteúdo não vai para a IA,
  o Hermes, o digest nem o contexto da Violet: quem lê de fora usa `hermes_goals.py` (`goals_for_auto`, `experiments_for_auto`), que troca por "Item de saúde (só no app)".
- **IA** (`goal_ai.py`): três pedidos (comparar com o valor, ideias de teste, ler o experimento), só no toque. Sem resposta sobre saúde, ela pergunta
  antes (`needs_health_answer`) e nada é enviado. Falhou, a tela continua sem ela.

### Metas e Hábitos cross-agent (spec 036) — `goal_link_providers.py` + `habit_source_providers.py`

Uma meta pode ter **movimentos externos** (itens de outro agente, ex.: livros da Frieren) cujo
estado alimenta o **progresso automático** da métrica; um hábito pode ter uma **fonte automática**
de check-in (ex.: diário da Violet, leitura da Frieren). Fase 1: Frieren (livros + leitura) e
Violet (diário). Extensível — um agente novo só precisa publicar um módulo `goal_provider.py`
e/ou `habit_provider.py` no seu próprio pacote e registrar-se (FR-010); nenhuma mudança no modelo
de dados nem nas telas genéricas. **Webapp-only**: sem tool ADK nova (mesma decisão da 024/029/030/035).

Dois **registries** pequenos (não um genérico "gordo"), espelhando o padrão de registro +
importação dinâmica com fallback gracioso do `calendar_hub.py`:

- **`goal_link_providers.py`** — `register(id, name, search_fn, resolve_fn)`. Contrato:
  `search_items(query) -> [{id, label, sublabel, cover_url}]` (buscar itens vinculáveis) e
  `resolve_items(ids) -> [{id, label, sublabel, cover_url, done, deep_link}]` (estado ATUAL dos
  já vinculados — nunca cacheado; `done: True` é o sinal genérico que conta para o progresso
  automático). Ids inexistentes somem da resposta (FR-009). Provedor da fase 1:
  `frieren_books` → `agents/frieren/goal_provider.py`.
- **`habit_source_providers.py`** — `register(id, name, fn)`. Contrato:
  `get_activity(start_date, end_date) -> {"AAAA-MM-DD": valor}` (série esparsa; presença = dia
  cumprido no hábito binário, valor comparado com `target_value` no mensurável). Provedores da
  fase 1: `violet_diary` → `agents/journal/habit_provider.py` (1.0 nos dias com bullet não-vazio);
  `frieren_reading` → `agents/frieren/habit_provider.py` (soma de `reading_logs.pages_read`/dia).
  Spec 062 acrescenta `kaguya_focus` → `agents/kaguya/focus_habit_provider.py` (soma de minutos
  focados/dia, só sessões `outcome='completed'`) — o único provedor "interno" (o próprio domínio
  de foco), mas ainda registrado pelo mesmo import dinâmico com fallback gracioso dos demais.
  Spec 089 acrescenta `kurisu_cards` → `agents/kurisu/cards/habit_provider.py` (respostas de flashcards
  por dia civil de São Paulo, sem as desfeitas e sem ajustes manuais; dia sem estudo fica ausente). O dia
  do hábito vira à meia-noite, enquanto a fila de estudo dos cards vira às 04:00 — uma resposta de
  madrugada conta no hábito do dia novo. A ligação é escolher a fonte "Flashcards (Kurisu)" no hábito.
  `maomao_day` → `agents/maomao/habit_provider.py` (1.0 no dia com refeição registrada, "não comi" incluso,
  **e** estresse ou cansaço respondido; só o sono não fecha o dia).
  O lembrete por push (`reminder_sources.collect_habits`) também consulta a fonte: hábito já cumprido
  sozinho não avisa.

Ambos os registries **degradam sozinhos** (best-effort, FR-008): provedor não registrado ou que
lança exceção devolve `None`/`{}` (nunca propaga a exceção) — o chamador decide como exibir a
degradação (`unavailable: true` no grupo da meta; hábito sem fonte se comporta como sempre foi).

**Metas (`tools_goals.py`)**: `goals.metric_mode` ∈ `manual`/`auto`. Em `auto`, `metric_current`
armazenado é **ignorado na leitura** — o valor é `COUNT(done=True)` agregando `resolve_items` de
TODOS os provedores vinculados à meta (não um único "provider dono"), calculado a cada consulta
(`_resolve_external_movements` + `_auto_metric_value`). `update_goal` **bloqueia** editar
`metric_current` em modo `auto` (FR-003). `set_metric_mode(goal_id, mode)` faz a transição:
`auto → manual` congela o último valor calculado em `metric_current` antes de trocar (edge case).
Vínculo: tabela `goal_external_links` (`goal_id`, `provider_id`, `entity_id`, `UNIQUE` nos três) —
**não exclusivo** (o mesmo item pode contar para duas metas, diferente do vínculo 1:1 de
movimentos internos da 030). `ON DELETE CASCADE` em `goal_id`: excluir a meta desvincula, nunca
toca a entidade de origem (FR-011). Novas tools: `list_goal_link_providers`,
`search_goal_link_items`, `link_external_item`, `unlink_external_item`, `set_metric_mode`.
`get_goal().movements.external` traz os grupos por provedor (`provider_name`, `unavailable`, `items`).

**Hábitos (`tools_habits.py`)**: `habits.source_provider_id` (nullable) aponta para uma chave do
registry. **Nada da fonte automática é persistido** em `habit_checkins` — a cada leitura,
`_auto_done_map` consulta `habit_source_providers.get_activity` na janela de
`_ACTIVITY_WINDOW_DAYS` (70 dias, margem sobre a janela de 60 dias do `habit_strength`) e faz a
**união** com os check-ins manuais antes de chamar o motor de força (`HS.summary`) — um dia
cumprido por qualquer uma das duas fontes conta uma vez (FR-007). `done_today_source`
(`manual`/`auto`/`both`/`None`) identifica a origem do dia. `get_habit_history(year)` faz a mesma
mescla no ano inteiro, com `source` por dia esparso. `create_habit`/`update_habit` aceitam
`source_provider_id` (`clear_source=True` remove a fonte no update). Nova tool:
`list_habit_source_providers`.

Persistência: 1 tabela nova (`goal_external_links`) + 2 colunas (`goals.metric_mode`,
`habits.source_provider_id`) em `schema_tasks_pg.sql`. Ver `specs/036-goal-habit-links/data-model.md`.

### Foco / Pomodoro gameficado (spec 037 + spec 062) — `focus_stats.py` + `focus_achievements.py` + `focus_habit_provider.py` + `tools_focus.py`

Ciclo pomodoro: o usuário inicia uma **sessão de foco** (ligada a uma tarefa, a um hábito, ou
avulsa), escolhe a duração (presets 25/5, 50/10 ou custom — lembrada em `focus_prefs`, tabela
de 1 linha), e a sessão fica ativa até ser concluída, cancelada, ou fechada automaticamente por
**abandono**. **Webapp-only** no agente ADK (mesma decisão de 024/029/030/035/036); desde a spec 075 o `toolset.py` expõe ao Hermes `start/finish/cancel_focus_session`, `get_active_focus_session`, `get_focus_today` e `get_focus_stats`.
O "Começar 15 min" do Hoje usa `remember=False` (não muda a duração de costume) e `discard_session` no Desfazer (spec 097).

**Nada persistido derivado** (mesmo princípio de `goal_progress`/`habit_strength`/
`experiment_adherence`): o único dado gravado é o registro bruto (`focus_sessions` —
`started_at`, `duration_planned_min`, `break_planned_min`, `ended_at`, `outcome`,
`cancel_reason`, `habit_id`, `note`). Tempo restante, fase (`foco`/`pausa`), streak, espécie da
árvore e o catálogo de conquistas são **sempre** calculados na leitura a partir de
`started_at`/do histórico — nunca um cronômetro persistido, nunca um contador de XP salvo (o
widget do frontend deriva o countdown localmente entre polls, mas a base é sempre o timestamp
do servidor).

**Desfecho de 3 vias (`outcome`, spec 062) — substitui o antigo `completed` booleano.** Um
booleano só distinguia "deu certo" de "não deu certo"; `outcome` distingue **desistência ativa**
(`cancelled`, via `cancel_session(session_id, reason)` — motivo em texto livre e **opcional**,
"o que te tirou do foco?") de **pausa esquecida** (`abandoned`, via `_close_if_over`: pausou antes do fim e não
voltou). É essa distinção que torna "onde eu falhei" uma pergunta
respondível pelo overview — antes da 062, sessões falhadas eram simplesmente filtradas de toda
estatística.

**Chegar ao fim já é concluir (spec 112).** `get_active_session()` chama `_close_if_over` antes de responder: se o foco e
a pausa já passaram, a sessão fecha como `completed` no fim planejado do foco (`_complete_if_reached`), com o check-in do
hábito. Desistir, sair do app ou começar outro depois desse ponto também conclui, e a resposta diz qual foi (`outcome`).
Sessão pausada antes do fim e esquecida por mais de 12 h vira `abandoned`. Sem job/cron: a checagem acontece na leitura.

No máximo **uma** sessão ativa por vez (`ended_at IS NULL`) — garantido por índice único
parcial (`uq_focus_sessions_open`, mesmo padrão de `uq_task_weekly_reviews_open` da spec 035).
Iniciar outra com uma já ativa exige `force=True` (o frontend confirma com o usuário antes;
a sessão substituída vira `outcome='cancelled'`, não abandonada).

**Timer visual e sinal (spec 111).** Só telas: disco de 60 minutos e sinal de escola no fim do foco e da pausa, tocado pelo
aparelho a partir de `started_at` e das durações. Nada novo é gravado. O sinal da pausa só toca se a sessão continuar aberta:
"Concluir" no fim do foco encerra a sessão, e com ela a pausa.

**Relógio em tela inteira (`/foco`).** Decisão do Gustavo em 2026-12-31, depois de usar o timer da spec 111: pequeno num canto ele não
serve. O foco tem uma tela só dele, com o disco gigante, a um toque do botão grande no alto do Hoje (pedido dele no mesmo dia) ou do topo de qualquer tela, e começar um foco no site leva a ela.
O tempo se escolhe girando o disco. Com o foco correndo, `set_duration(session_id, focus_min)` troca a duração total; recebe o total, e não quanto falta, para
o Desfazer ser só mandar o valor antigo. Não é tool do Hermes.
Detalhes em `webapp/docs/FRONTEND.md`.

**Cronômetro (`count_up`).** Pedido do Gustavo em 2026-12-31: um timer "ao contrário", para saber quanto tempo ele leva nas coisas. É uma
sessão de foco comum, com as mesmas pausas e o mesmo Desfazer, mas sem fim: `_complete_if_reached` nunca a conclui, `set_duration` não a
muda e `duration_planned_min` (720) é só o limite de 12 horas, quando vira `abandoned`. O nome é livre e opcional (atividade `free`).
Concluída, conta como tempo de foco. Descartada ou esquecida, fica fora de estatística e histórico (`_NOT_DROPPED`), porque parar de medir
não é desistir. `list_timed` diz quanto ele costuma levar (mediana), sem comparar com a vez anterior. Avisos comuns continuam chegando
durante a contagem (`notifications/desktop._focusing`). O Hermes não liga o cronômetro.

**Trava do celular (spec 112).** Só no app Android e desligada por padrão. Quem sai do app e não volta em 15 segundos chega
aqui por `leave_session(session_id, at)`: encerra como `cancelled`, motivo "Saí do app", na hora `at` da saída (ela pode
chegar depois, sem internet). O Desfazer é o mesmo `reopen`. Não é tool do Hermes. A trava em si mora no `FocusLock.kt`.

**Vínculo com hábitos (spec 062) — dois caminhos complementares, não excludentes:**

1. **`habit_id` direto na sessão** — "focar NO hábito X". `finish_session` faz o check-in do
   hábito na **mesma transação** da conclusão (`tools_habits._check_in_on_cursor`, mesmo padrão
   transacional de `_complete_task_on_cursor`/pagamento atômico cross-agent) — a resposta ecoa
   `habit_checked_in` para o frontend confirmar sem uma 2ª chamada. O check-in usa o dia local
   (America/Sao_Paulo) do fim da sessão, não `CURRENT_DATE`.
2. **Provider `kaguya_focus` no registry da spec 036** (`focus_habit_provider.py`) — "foquei
   hoje, em qualquer coisa". `get_activity(start, end)` soma minutos focados (só sessões
   `completed`) por dia; um hábito mensurável "focar 60min/dia" (`target_value=60, unit="min"`)
   marca o check-in sozinho, sem intervenção manual. Registrado junto de `violet_diary`/
   `frieren_reading` em `habit_source_providers.py`.

Os dois convivem sem conflito: `habit_checkins` tem `UNIQUE (habit_id, date)` com upsert — um
dia cumprido por qualquer uma das duas fontes conta uma vez.

**Gameficação sem tabela nova.** Árvore, streak e conquistas são todos calculados na leitura —
zero estado de jogo persistido (sem meta diária, sem moeda, sem loja de espécies: decisão de
produto da spec 062 para manter o princípio "nada persistido derivado" intacto):

- **Árvore por sessão** — a espécie é **derivada** da duração (nunca escolhida): `<20min`
  broto, `20–40` pequena, `40–70` média, `70+` grande; `cancelled`/`abandoned` vira árvore
  **murcha**. Lógica no frontend (`components/FocusTree.tsx::treeSpecies`), puramente visual — nenhum
  campo "species" existe no backend.
- **Streak** — `focus_stats.current_streak(day_totals, today)`: dias consecutivos com pelo
  menos uma sessão concluída. Se hoje ainda não tem sessão, conta a partir de ontem (não quebra
  no meio do dia, só quando o dia vira sem sessão nenhuma). `longest_streak` é o recorde
  histórico, usado pelas conquistas de sequência (não "some" se o streak atual zerar).
- **Conquistas** (`focus_achievements.py`, motor puro) — catálogo fixo em 8 eixos (sessões
  concluídas, horas totais, streak, sessão longa, dia intenso, horário — madrugador/coruja,
  resiliência — concluir e falhar no mesmo dia, fidelidade — 10h numa mesma lista).
  `evaluate(sessions, today)` reavalia o catálogo inteiro a cada chamada; nenhum "desbloqueei"
  é gravado — se o histórico mudar (ex.: uma sessão editada), o resultado muda junto, sempre
  coerente.

**Estatísticas e overview.** `get_focus_stats(start, end)` é o **payload único** da tela Foco —
orquestra os motores puros sobre a mesma janela de sessões (nenhuma agregação fora deles):
`aggregate_by_day` (zero-fill do período — a árvore/floresta não pode ter buracos),
`aggregate_by_hour` (24 colunas zero-filled, "quando eu foco × quando eu largo"),
`outcome_stats` (taxa de conclusão + tempo médio antes de desistir, `avg_min_before_quit`),
`current_streak`/`longest_streak` (sempre sobre o **histórico inteiro**, não só o período
visível — um streak não deveria sumir só porque o usuário está olhando a semana passada) e
`top_by` (ranking por tarefa/lista/hábito/contexto). `get_focus_today`/`get_focus_week`/
`get_focus_history`/`get_focus_heatmap(year)` continuam existindo para o Meu Dia e o heatmap
anual — todos usam `AT TIME ZONE 'America/Sao_Paulo'`, nunca `CURRENT_DATE`. Diferente da spec
037, a query base (`_query_sessions`) agora **inclui** canceladas/abandonadas — filtrar por
`outcome` é responsabilidade dos motores puros, não da query (eles precisam ver os dois lados
para calcular a taxa de falha).

`get_task_focus_summary(task_id)` alimenta o cabeçalho do `TaskModal` (tempo acumulado nesta
tarefa). `get_focus_history(date)` deixou de filtrar só concluídas — traz qualquer sessão
**encerrada** do dia (com `outcome`/`cancel_reason`), pois o objetivo virou mostrar "onde eu
falhei", não só "quanto eu foquei".

Persistência: 2 tabelas em `schema_tasks_pg.sql` (`focus_sessions`, `focus_prefs`) + 3 colunas
novas em `focus_sessions` (`outcome`, `cancel_reason`, `habit_id`) na spec 062, com backfill
idempotente do `completed` booleano antigo (`true→completed`, `false→cancelled` — não há como
recuperar retroativamente quais eram abandonos, a distinção só passou a existir com o
`outcome`) e a coluna antiga removida após o backfill. Ver `specs/037-tasks-focus-pomodoro/
data-model.md` (base) e o plano da spec 062 (floresta, vínculo com hábitos, overview).

### Meu Dia — contexto Trabalho/Pessoal (spec 038)

O Meu Dia ganha duas seções com capacity própria: **Trabalho** e **Pessoal**. O contexto é
propriedade da **lista** (`task_projects.context`, `'personal'` padrão ou `'work'`) e do
**calendário conectado** (`calendar_prefs.context`, mesmo domínio) — **nunca** da tarefa.
Não existe coluna `context` em `tasks`: o contexto de uma tarefa é sempre resolvido por
**JOIN** com a lista atual (`list_my_day` já faz `JOIN task_projects p`, só passou a incluir
`p.context` na SELECT) — mover uma tarefa de lista muda seu contexto automaticamente, sem
trigger nem risco de divergência (FR-002).

**Motor de capacity intocado**: `compute_capacity` (`capacity.py`) não mudou uma linha —
`list_my_day` só chama a mesma função 3× com insumos filtrados (total, work, personal).
`_gcal_events_for_day` foi estendido para também particionar as tuplas de minutos dos
eventos por `calendar_prefs.context`, devolvendo `eventos_tuplas_work`/`eventos_tuplas_personal`
além da tupla total (assinatura passou de 3 para 5 valores — único chamador é `list_my_day`).

**Semântica da soma (FR-006/SC-002)**: `estimado_min`/`agenda_min`/`no_plano` de
`capacity_work` + `capacity_personal` somam exatamente os valores de `capacity` (visão única)
— são somas diretas dos insumos brutos particionados. `livre_min`/`folga_min`/`excedeu`
**não** são somáveis entre si: cada capacity de contexto é calculada contra a MESMA janela
cheia (8h–22h, sem "horário comercial" separado na v1), então cada barra responde
independentemente "esse contexto sozinho cabe no dia inteiro?" — nunca "quanto sobra depois
do outro contexto". Ver `specs/038-meudia-work-context/research.md` R6.

**Inbox é sempre Pessoal** — garantido no schema (`CHECK (NOT is_inbox OR context =
'personal')`), não só na aplicação; `update_project`/`create_project` também validam antes
do UPDATE para devolver 400 amigável em vez do erro cru do Postgres.

**Ação em massa por grupo** (FR-003): `set_group_context(group_id, context)` — um único
`UPDATE ... WHERE group_id = ... AND NOT is_inbox`, não um loop por lista.

**Toggle visão única/dividida** (FR-008, US3): preferência de **UI pura** em `localStorage`
(chave `kg:myday:view`, frontend `screens/Today.tsx`) — mesmo padrão já usado em
`KaguyaShell.tsx` para lembrar Lista×Kanban por lista/grupo. Nenhuma tabela nova para isso
(diferente da decisão R4 da spec 037, onde a preferência alimentava um valor que precisa ser
consistente entre abas — aqui é puramente de exibição).

`my_day_status()` (resumo do Telegram) acrescenta os dois blocos ("trabalho: X de Y; pessoal:
Z de W" — estimado de livre em cada contexto) quando há algo planejado em algum lado (FR-009).

Persistência: 2 colunas novas em tabelas já existentes (`task_projects.context`,
`calendar_prefs.context`) — nenhuma tabela nova. Ver
`specs/038-meudia-work-context/data-model.md`.

### Modo férias — ocultar Trabalho no Meu Dia + digest (spec 065)

Diferente do toggle de visão (acima, puramente de exibição em `localStorage`), o **modo
férias** esconde de fato o conteúdo com contexto Trabalho — pensado para períodos (ex.:
férias) em que o usuário não quer ver nada do trabalho em lugar nenhum, nem no webapp nem
no digest matinal por WhatsApp. Precisa **persistir no banco** (não localStorage) porque é
lido também pelo processo do digest (`digest.py`), que não tem acesso ao navegador.

**`myday_prefs`** — tabela singleton de 1 linha (mesmo padrão de `focus_prefs`), com a
única coluna `hide_work BOOLEAN`. `get_myday_prefs()`/`set_myday_prefs(hide_work)` em
`tools_tasks.py` fazem a leitura/gravação.

**`list_my_day()`** lê o pref no fim da função: com `hide_work=true`, a visão "única"
(`plano`/`pendencias_ontem`/`sugestoes`/`capacity`) passa a ser, na prática, só a fatia
Pessoal (mesmo cálculo que já existia para `plano_personal`/`capacity_personal`, só
promovido para os campos sem sufixo) — `plano_work`/`pendencias_ontem_work`/
`sugestoes_work` voltam vazios e `capacity_work` zerado, mantendo a mesma forma de
resposta (o frontend não precisa tratar chaves ausentes). `eventos` também é filtrado,
removendo os do calendário com `calendar_prefs.context == 'work'`. A resposta ganha
`hide_work: bool` — sinal explícito para a UI decidir o que desenhar, em vez de inferir
de listas vazias. `my_day_status()` (`tools.py`) usa o mesmo campo para omitir o bloco
"trabalho: X de Y; pessoal: Z de W" quando ligado.

**Digest matinal (`digest.py::build_digest_context`)**: mesmo pref, filtro equivalente
aplicado às 5 fontes que compõem o digest (`overdue`/`today_tasks` de `list_tasks_today()`,
`next_actions`/`quick`/`waiting` de `list_tasks_by_builtin()`, e os eventos do Google
Calendar). Isso exigiu expor `context` (herdado da lista, spec 038) nos retornos de
`list_tasks_today()` e `_run_filter_rules()` — antes só `list_my_day()` selecionava
`p.context`. Hábitos não têm contexto (fora do escopo da 038) — não são afetados pelo
modo férias.

**Webapp**: `GET`/`PATCH /api/tasks/my-day/prefs` (`get_myday_prefs`/`set_myday_prefs`).
`screens/Today.tsx` carrega o pref no mount e mostra "✈️ Férias" como uma terceira opção no
**mesmo** segmented control do toggle Dividido/Único (spec 038) — deliberadamente discreto,
sem estilo de botão próprio, para não competir visualmente com o resto da tela.

Fora do Meu Dia e do digest, tarefas/listas/calendários de contexto Trabalho continuam
normais em todo o resto do app (listas, Kanban, calendário, busca) — o modo férias é
puramente de visibilidade nesses dois pontos, não arquiva nem esconde nada globalmente.

Persistência: 1 tabela nova de 1 linha (`myday_prefs`). Nenhuma migração de dados.

---

### Arquivar listas + localização nos eventos (spec 039)

**Arquivar (`archive_project`/`restore_project`/`list_archived_projects`, em
`tools_projects.py`) reusa a coluna `task_projects.archived_at` que já existia** —
`delete_project` já a gravava internamente (some da navegação), mas nunca era exposta como
um fluxo próprio nem tinha restauração. A diferença chave: `archive_project` **não move nem
apaga** tarefas/colunas (diferente de `delete_project`, que sempre reaponta/soft-deleta e
apaga o board); `restore_project` zera o campo. Nenhuma migração de schema.

**Ponto único de correção**: a maioria das views operacionais (smart-lists salvas, as 5
views fixas de `tools_views.py`, e o filtro de Kanban view) converge para
`tools_filters._build_where_from_rules()` — um único `AND p.archived_at IS NULL` no `base`
(condicionado a `default_open=True`, o único caso com `JOIN task_projects p`) resolve todas
elas de uma vez. Os pontos que têm query própria (`list_tasks_in_range` no
`tools_calendar.py`, `list_tasks_by_tag` no `tools_tags.py`, `list_tasks_today` e
`list_eisenhower_tasks` e as 3 queries de `list_my_day` no `tools_tasks.py`) ganharam o mesmo
filtro individualmente. A suspensão de recorrência (FR-006) é efeito colateral de
`list_tasks_in_range` já filtrar — a tarefa-mãe da série simplesmente não entra mais na
consulta que alimenta `project_occurrences`.

**Exceção: `search_tasks`** continua trazendo tarefas de listas arquivadas (FR-003 — a busca
"acha tudo") e acrescenta `archived: bool` no item serializado para o frontend sinalizar a
origem.

**Telegram (FR-008)**: `resolve_project_id_by_name` (usado por `create_task`/
`list_tasks_by_project` quando o usuário fala o nome) continua só achando listas vivas.
`resolve_project_id_by_name_any` (novo, sem o filtro) é usado só no caminho de erro de
`list_tasks_by_project`, para distinguir "não existe" de "existe mas está arquivada" e
sugerir `restore_project`.

**Localização nos eventos**: `gcal._format_event()` já normalizava `location` de todo evento
— chegava à agenda (`CalendarScreen`) e ao popover (`EventPopover`), mas
`_gcal_events_for_day()` (o único caminho do Meu Dia) descartava o campo. Fix de uma linha.
O link para o Google Maps é uma função pura no frontend
(`lib/maps.ts::mapsLinkFor`) — usa a busca universal do Maps (sem chave de API) ou a própria
URL quando o local já é um link (Google Meet etc.).

---

### Meu Dia — Atrasadas e eventos da Kaguya

- **`atrasadas` / `atrasadas_work` / `atrasadas_personal`** em `list_my_day`: `due_date < hoje`, `type` ≠ evento, aberta, cobrável
  (`chargeable_sql`), lista viva, `start_date` já chegou e **`my_day_date IS NULL`** (quem já está no plano/pendências fica de fora).
  É uma visão para o usuário **puxar** (`add_to_my_day`); não entra na capacity. Modo férias: igual às sugestões (só Pessoal).
- **Eventos da Kaguya em `eventos`**: `_kaguya_events_for_day` reusa `list_tasks_in_range` e devolve tarefas `type="event"` do dia no
  formato do Google (`calendar_id="kaguya"`, `calendar_name="Kaguya"`) mais `task_id`/`is_virtual`. Horário: `start_at`/`end_at`, senão
  `due_time` + `duration_min` (30 min se vazio), senão dia inteiro. Entram nas tuplas de capacity e no tempo livre; evento que já está no
  plano não duplica. Falha isolada (`[]`).

- **Eventos fechados sozinhos** (`scripts/close_past_events.py`, job `close_past_events`, 00:10): `type='event'` aberto com
  `due_date` antes de hoje (fuso SP) é concluído com `complete_task(cascade=True)`, um por vez (falha isolada). Recorrente gera a próxima.
  Evento fechado **não** é "tarefa feita": `tools_stats` e `tools_logbook` filtram `t.type <> 'event'` e `gcal_sync` não põe "✓" no título.
  1ª execução fecha o histórico — conferir com `--dry-run` antes.
- **Digest matinal**: `build_digest_context` junta `tools_tasks._kaguya_events_for_day` a `events` (com `summary`, para o renderizador do
  Google) e às tuplas de capacidade; evento sai de `today_tasks`/próximas ações/rápidas (não é item a sugerir). Modo férias filtra os de trabalho.
- **Front** (`lib/taskView.ts`): `dueInfo`/`dueBucket` recebem o `type`; evento passado é tom neutro e faixa "Passados" (`'past'`).

## Spec 075 — espaço Trabalho/Pessoal, agenda, adiar/aguardar/dependências e planejamento

Resumo do que mudou na camada de lógica (detalhes de colunas em `docs/referencia/POSTGRES.md`):

- **Fuso único** (`tz.py`): "hoje" é `(NOW() AT TIME ZONE 'America/Sao_Paulo')::date` / `today_sp()`. Nada de `date.today()` ou `CURRENT_DATE`
  em lógica de usuário (o bug de "hoje vira amanhã depois das 21h" veio daí).
- **Espaço** (`space=work|personal`): o campo existe no DSL (`space`, `group_id`) e em `list_tasks_today`, `list_eisenhower_tasks`, `search_tasks`,
  calendário, views e stats. Listas guardam `context`; o **grupo** também (listas novas herdam; `set_group_context` aplica às existentes).
- **Data fim / prazo** (`deadline`): `due_date` = quando pretendo fazer; `deadline` = até quando posso terminar (`create_task`/`update_task`, DSL `deadline`).
  Validação: prazo ≥ data. "Atrasada" (Meu Dia, `overdue` do DSL) usa `OVERDUE_DATE_SQL = COALESCE(deadline, due_date)`. `start_date` (adiar) pode passar
  da data, mas não do prazo. `tools_experiments.get_task_experiment(task_id)` alimenta a seção "Experimento" do painel da tarefa.
- **Tabelas desta camada** (colunas em `docs/referencia/POSTGRES.md`): `kaguya_schedule_prefs` (agenda padrão, 1 linha), `kaguya_schedule_overrides` (exceção por dia), `task_project_groups` (grupos de listas, com `context`), `task_templates` (templates de tarefa/lista) e `tiny_experiment_logs` (check-ins dos experimentos).
- **Agenda** (`tools_schedule.py` + `capacity.compute_free_time`): expediente, almoço (`lunch_is_free` decide se conta como livre), acordar/dormir
  (dormir antes de acordar = depois da meia-noite) e exceções por dia. O Meu Dia devolve `free_time = {works, work, general, total}` — o
  tempo livre **do trabalho** e o **geral** (dois buckets). O digest só fala de trabalho em dia de trabalho (regra + exceção do dia).
- **Adiar / aguardando / dependências**: `start_date` (some das visões até o dia), `waiting_person_id` + `follow_up_date` (no dia, cai no Meu Dia),
  `task_dependencies` (`blocked` no payload; ciclo → erro), `task_projects.sequential` (só a próxima ação aparece). `list_tasks(include_deferred=False)`
  esconde adiadas por padrão.
- **Recorrência**: "concluir e gerar" copia etiquetas, estimativa, meta, pessoas, coluna e bloco relativo e carimba `series_id`; `build_rrule`
  aceita vários dias, `WEEKDAYS`, último dia do mês, `COUNT` e `UNTIL` (`describe_rrule` descreve em português).
- **Cascata**: concluir/excluir/restaurar usam CTE recursiva (todos os níveis); restaurar casa pelo mesmo `deleted_at`.
- **PATCH com `null`**: `update_task` usa a sentinela `_UNSET` — `duration_min=None` e `column_id=None` **limpam**; omitir não mexe. Coluna
  "Concluído" ≡ tarefa concluída (soltar nela conclui; concluir move o card).
- **Edição em massa** (`bulk_update_tasks(task_ids, action, value)`) numa transação, devolvendo `undo` (snapshot, com `pairs` para recorrentes);
  `undo_bulk_update(undo)` desfaz (reabre só as subtarefas fechadas junto e devolve a coluna). `postpone` leva para outro dia sem mexer no
  prazo final; `move_to_day` (`value={"day", "from"}`, spec 109) muda o dia e leva o bloco de horário junto; **toda mudança de `due_date` leva o bloco** (`update_task`, `set_due_date`, `postpone`, experimentos), sempre pelo trecho único `tools_tasks.block_to_day_sql`; `complete` com `value="ask"` devolve `needs_cascade` sem gravar quando há subtarefas abertas (spec 097). **Histórico** em `task_activity` (mesma transação; `_log_activity` usa SAVEPOINT).
- **Excluir lista ≠ arquivar** (`deleted_at`); `list_deleted_projects`/`restore_deleted_project`; `list_projects_due_review` (cadência).
- **Estatísticas** (`tools_stats.get_stats_payload`, `get_planning_insights`): `StatsPayload` + achados com ação sugerida
  ("você conclui só 30% do que coloca no Meu Dia"). O motor puro (`planning_stats.py`) é testado sem banco.
- **Toolset do Hermes**: 113 tools hoje (eram 111 ao fechar a 075, 53 antes; as extras são as do digest da spec 082) — agenda, dependências, templates, logbook, planejamento, metas, experimentos, foco
  (`start_focus_session`…), grupos, fila do Inbox, modo férias, edição em massa, hábitos arquivados. `tests/test_kaguya_toolset_075.py` garante
  nomes únicos, docstring em todas e schema montável pelo FastMCP.
- **Migração**: `scripts/migrate_kaguya_ds.py` (dry-run por padrão, `--apply` grava) — rodar no VPS **antes** do deploy do backend.
- **Adiado de propósito**: unificar `list_tasks_today` com o DSL, esconder o `_UNSET` do schema MCP e dividir o espelho do Google em
  dois calendários (Trabalho/Pessoal).

## Lembretes nativos do app (push) — sem depender do Google Calendar

O app Android avisa sozinho, por **push**, quando algo está chegando. Antes quem tocava no celular era o app Google
Calendar (os espelhos gravavam um popup nos eventos); agora o Google só **mostra** a agenda e o app **avisa**.

```
scheduler (a cada 1 min, quiet_success) → scripts/send_app_reminders.py::run
  ├── reminder_sources.collect_all(now)   → 5 fontes, falha isolada por fonte
  │     tarefas · habitos · komi · google · resumo
  ├── reminder_engine.select_due(...)     → motor PURO: janela de graça de 15 min
  └── por lembrete: INSERT app_reminder_log ON CONFLICT DO NOTHING (reserva) → send_notification(channels=["push"])
                    push falhou? apaga a reserva → o minuto seguinte tenta de novo até a janela fechar
```

| Fonte | Quando avisa | Link ao tocar |
|---|---|---|
| Tarefa/evento com `due_time` (ou bloco `start_at`, que vale mais) | início − `tasks.reminder_lead_min` (`NULL` = 10 min · `0` = na hora · `-1` = sem aviso) | `makima://kaguya/tarefa/<id>` |
| Hábito (`habit_schedules.time_of_day`) | horário − `habits.reminder_lead_min`, só no dia da semana marcado e **se ainda sem check-in hoje** | `makima://kaguya/habitos` |
| Aniversário/data da Komi (campo `reminders` do item do hub) | **09:00** do dia de aviso (aviso "no dia" sobe de 00:00 para 09:00; nunca de madrugada) | `makima://komi` |
| Reunião só do Google | início − popup do próprio evento (sem configuração: 10 min) | `makima://kaguya/calendario` |
| Resumo do dia | **07:30**: nº de tarefas hoje, atrasadas e o 1º compromisso com hora (vazio = não envia) | `makima://kaguya/hoje` |

- **Só pendência real:** a fonte de tarefas usa `chargeable_sql()` (Homolog/Blocked/Backlog e GTD aguardando/algum dia não
  avisam), ignora lista arquivada e tarefa adiada (`start_date` futuro).
- **Reagendar rearma:** a chave inclui o instante do evento e a antecedência (`task:12:2026-11-06T14:00:10`).
- **Sem aviso duplicado:** `gcal.list_events` já exclui "Kaguya — Tarefas" e os 7 espelhos; a fonte do Google ainda exclui
  "Kaguya — Hábitos". `_format_event` agora carrega `reminders` do evento.
- **Alertas do Google nos espelhos: DESLIGADOS por padrão** (`gcal.alerts_enabled()`, env `GCAL_ALERTS_ENABLED`, padrão `false`).
  `gcal_sync._reminders_for` (tarefas e hábitos) e `gcal_mirror._lembretes_do_item` (Komi) gravam `{"useDefault": false,
  "overrides": []}`; `true` volta ao comportamento antigo. Os eventos que já existiam no Google são limpos por
  `scripts/strip_gcal_alerts.py` (dry-run por padrão, `--apply`); os do hub se corrigem sozinhos na reconciliação horária.
- **Configurável por tarefa:** campo "Avisar" no painel da tarefa e no modal de nova tarefa (`pages/kaguya/lib/reminder.ts`);
  Para vários avisos, envie `reminder_leads_min` com minutos distintos de 0 a 10080. Cada aviso tem chave própria. A lista vazia desativa os avisos. Subtarefas com lembrete explícito também entram na coleta.
  `create_task`/`update_task` aceitam `reminder_lead_min` (o Hermes/Telegram também: "avisa 30 min antes").
- **Escopo:** o job só manda push (`channels=["push"]` explícito, independe de `NOTIFY_DEFAULT_CHANNELS`).
- **Botões na notificação (Concluir · Adiar 1h · Amanhã):** só nos lembretes de **tarefa** (`Reminder.task_id` + `actions`).
  O lembrete sai como push **só de dados** (`send_notification(push_data=…, push_data_only=True)`), com `kind=task_actions`,
  `task_id` e um **token assinado** (`webapp/backend/push_actions.py`, salt `makima-push-action`, 36 h, vale só para aquela
  tarefa). No celular, `MakimaMessagingService.java` desenha a notificação e `PushActionReceiver.java` chama
  `POST /api/push/action` — sem usar a sessão (que gira a cada uso). No servidor: concluir = `complete_task` (sem cascata;
  subtarefas abertas → 409), *Adiar 1h*/*Amanhã* = `snooze_task`/`postpone_to_tomorrow` (`tools_tasks.py`; movem o bloco
  `start_at` quando existe, senão `due_date`/`due_time`; adiar parte do que for mais tarde entre o horário da tarefa e agora).
  Como a chave do lembrete inclui o horário, o aviso se rearma sozinho.
- **Tabela:** `app_reminder_log` (ver `docs/referencia/POSTGRES.md`). Testes: `tests/agents/test_kaguya_reminder_engine.py`
  (puro), `tests/test_app_reminders.py` (job, at-most-once, retry, runner quiet_success, alertas do Google).

## Estados que não cobram (`task_state.py`)

Colunas do Kanban (Backlog, Blocked, To Do, Doing, Homolog, Done) e status GTD têm **significado**, e
as IAs/alarmes leem pelo que significam — uma tarefa em Homolog não é pendência do usuário (espera
validação), nem uma delegada ou "algum dia". Antes disso o digest, o Conselho do Dia e o alarme
"vence agora" cobravam essas tarefas só porque tinham `due_date`.

- **`task_columns.kind`** (`backlog`/`blocked`/`todo`/`doing`/`review`/`done`) é inferido **pelo nome**
  (`infer_column_kind`: Homolog/Homologação/Review/QA → `review`, Ideia/Backlog → `backlog`, Blocked →
  `blocked`…) em `create_column`/`update_column`/`copy_columns`. Renomear para um nome livre mantém o
  tipo atual; nome desconhecido = `NULL` = cobrável (comportamento antigo). **Seletor na UI:** o modal da coluna (`ColumnModal`) tem "Tipo da coluna" — `create_column`/`update_column(kind=…)` aceitam um tipo explícito (vence o nome) ou `"auto"` (reinfere pelo nome); `done` só pelo interruptor de concluídas. Colunas antigas:
  `scripts/migrate_kaguya_column_kind.py` (dry-run por padrão, `--apply` grava, nunca sobrescreve).
- **Não cobra** = coluna `backlog`/`blocked`/`review` **ou** `gtd_status` `waiting`/`someday`.
  `chargeable_sql()` (SQL, exige `LEFT JOIN task_columns c`) e `is_chargeable()` (Python) são a regra única;
  `flow_state()`/`flow_label()` dão o estado para rotular nos prompts.
- **Próxima ação sai do Backlog:** quando `gtd_status` **vira** `next_action` e a coluna é `backlog`, a tarefa vai para a primeira
  coluna `todo` da mesma lista (`_todo_column_for_backlog`; vale em `update_task`, `set_gtd_status` em lote e `classify_tasks`). Outras
  colunas não mudam, `column_id` no mesmo pedido vence e lista sem To Do não move. `update_task` devolve
  `moved_column={from,to,name}` para a tela oferecer Desfazer; em lote, o `undo` já inclui a coluna.
- **Quem usa:** `list_tasks_today(only_chargeable=True)` (digest, Violet — `violet_context.kaguya` —, contador
  do Hub; a tela do webapp segue mostrando tudo, com `flow_state` em cada item), `list_tasks_due_for_reminder`
  (alarme pontual, sempre filtrado), sugestões do Meu Dia (ramo por data; o follow-up de delegada continua).
  `list_tasks_awaiting()` (Homolog/Blocked) e a lista GTD `waiting` vão para as IAs só como **contexto**
  ("aguardando — não cobre"); o prompt do digest e do Hermes proíbem cobrar esses estados.
- `annotate_flow_state(tasks)` anexa `column_kind`/`flow_state` a listas de outras queries (Próximas Ações, Rápidas).
- **Evento nunca atrasa** (`NON_OVERDUE_TYPES = ("event",)`, `overdue_sql()`, `is_overdue_eligible()`): compromisso com data fixa não se
  conclui, então não entra em `overdue` de `list_tasks_today` (digest, resumo 07:30, Hub, Violet), no alarme "venceu"
  (`list_tasks_due_for_reminder`), nas Pendências de ontem, na seção Atrasadas do Meu Dia, no op `overdue` da DSL nem em "Hoje + Vencidas".
  O `chargeable_sql()` não muda: o push "começa em N min" do evento segue valendo.

---

## Tools expostas ao agente (`tools.py`)

| Tool | Origem |
|---|---|
| `get_current_datetime()` | data/hora atual em `America/Sao_Paulo` (`{iso, date, weekday, time, tomorrow, yesterday}`) — âncora para datas relativas; o Hermes congela a data na criação da sessão, ver `hermes/AGENTS.md` |
| `list_projects` | wrapper de `get_sidebar` |
| `list_tasks_by_project(project)` | aceita id **ou** nome (resolve por prefixo) |
| `list_tasks_today`, `search_tasks` | tarefas |
| `create_task`, `update_task`, `complete_task`, `reopen_task`, `delete_task`, `restore_task` | tarefas |
| `set_task_recurrence(task_id, freq, interval?, weekday?, monthday?, mode?)` | recorrência por intenção simples (monta a RRULE; ecoa `recurrence_text`) |
| `clear_recurrence(task_id)` | remove a recorrência |
| `add_task_tag(task_id, tag)` / `remove_task_tag(task_id, tag)` | etiqueta incremental (fatia 013) |
| `list_tasks_by_tag(name)` | tarefas abertas com uma tag (case-insensitive) |
| `list_filters`, `create_filter(name, rules)`, `update_filter`, `delete_filter` | smart-lists (fatia 013 · DSL de regras) |
| `list_tasks_by_filter_name(name)` / `list_today_overdue()` | abrir smart-list por nome / built-in Hoje+Vencidas |
| `list_tasks_in_range(start_date, end_date)` | consulta por intervalo — só tarefas Kaguya |
| `list_week_with_hub(start_date, end_date)` | visão integrada: tarefas + Nami + Frieren + Violet — fatia 019 |
| `list_habits`, `create_habit`, `update_habit`, `archive_habit` | hábitos (fatia 014) |
| `check_in_habit(habit, value?)` | check-in de hoje por id **ou** nome; ecoa o score recalculado (consistência/tendência) |
| `remove_check_in(habit_id)` / `habit_status(habit?)` | desfaz o check-in / score em 3 dimensões (um ou todos) |
| `set_habit_reminders(habit, weekdays, time?)` | alertas semanais no Google Calendar por id **ou** nome; `weekdays` em português ("segunda, quarta"), `time` vazio = dia inteiro — spec 067 |
| `add_habit_to_my_day_by_name(habit)` | seleciona o hábito para o Meu Dia de hoje (só assim ele entra no plano/capacidade) — spec 067 |
| `create_project`, `update_project`, `delete_project` | listas |
| `archive_project`, `restore_project`, `list_archived_projects` | arquivar/restaurar lista sem tocar tarefas/colunas (spec 039) |
| **`complete_payment_task`** | cross-agent (Kaguya + Nami) — atômico |
| **`create_expense_reminder`** | cross-agent — cria lembrete no Postgres |
| `plan_my_day()` | Meu Dia completo (plano + pendências + sugestões + capacity, total e por contexto Trabalho/Pessoal) — fatia 016 + spec 038. Plano/pendências/sugestões incluem **subtarefas datadas** (spec 028); sub-itens trazem `parent_title` para o badge ↳ |
| `my_day_status()` | resumo textual do plano + capacity, com os dois blocos Trabalho/Pessoal quando há algo planejado (briefing Telegram) — fatia 016 + spec 038 |
| `add_to_my_day_by_name(task, date?)` | adiciona ao Meu Dia por id ou nome — fatia 016 |
| `remove_from_my_day_by_name(task)` | retira do Meu Dia por id ou nome — fatia 016 |
| `set_estimate_by_name(task, minutes)` | grava estimativa de duração por id ou nome — fatia 016 |
| `set_time_block(task_id, start_at, end_at?, duration_min?)` | dá a um compromisso início/fim reais (time-blocking); usar após `create_task(type="event", ...)` quando há hora de término — o espelho no Google respeita a duração. Exposto no MCP p/ o Hermes agendar compromissos sem tocar no Google Calendar |
| `clear_time_block(task_id)` | remove o bloco de tempo (a tarefa fica no Meu Dia, sai da timeline) |
| `get_schedule_prefs` / `set_schedule_prefs` | agenda padrão (expediente, almoço, acordar/dormir); o set é PATCH parcial — spec 075 |
| `list_schedule_overrides` / `set_schedule_override` / `clear_schedule_override` | exceções de agenda por dia (trabalhar num dia livre ou folgar num dia útil) — spec 075 |
| `add_dependency` / `remove_dependency` / `list_dependencies` | "só começa depois de…" entre tarefas; ciclo é recusado — spec 075 |
| `duplicate_task` / `duplicate_project` | duplica tarefa (com subtarefas) ou lista (`include_tasks` leva só as abertas) — spec 075 |
| `create_task_template` / `create_project_template` / `list_templates` / `apply_template` / `delete_template` | templates reaplicáveis de tarefa e de lista — spec 075 |
| `list_completed` / `list_trash_detailed` | logbook de concluídas e lixeira por árvore (origem, data, nº de descendentes) — spec 075 |
| `list_archived_habits` | hábitos arquivados, para restaurar com `unarchive_habit` |
| `start_focus_session` / `get_active_focus_session` / `finish_focus_session` / `cancel_focus_session` | ciclo do foco (spec 037/062); cancelar aceita motivo opcional |
| `preparar_digest_dia` / `salvar_digest_dia` (`digest_hermes.py`) | digest da spec 082: o Hermes lê o contexto do dia, escreve o texto e a tool valida, grava o digest pendente e avisa (respeita `MOTOR_<JOB>`) |
| `eisenhower_status()` | relato textual dos 4 quadrantes da matriz de Eisenhower — fatia 017. A matriz é uma **view derivada** (sem campo novo): urgente = tem `due_date` ≤ 2 dias (inclui vencidas), importante = prioridade ≥ 2. Reprioridade pelo chat ("coloca X no Faça agora") = `update_task(id, priority=2, due_date=amanhã)` e eco do resultado; o arrastar-e-soltar 2×2 é só do webapp |
| `process_inbox_item(task_id, decision, ...)` | aplica uma das 6 decisões do processamento guiado do inbox — spec 034 |
| `resolve_view_by_name(name)` | resolve "todas"/"hoje"/"amanhã"/"próximos 7 dias"/"inbox" (paridade FR-014) — spec 034 |
| `get_pending_kaguya_digest()` / `apply_kaguya_digest_selection(accepted_ns)` | digest matinal via WhatsApp: consulta/aplica a sugestão pendente a partir da resposta do usuário (interpretada pelo Hermes, não por um parser aqui) |
| (Calendar) | `list_events_today`, `create_event`, ... via MCP |

**Telegram — processamento do inbox (spec 034 / US5):** o comando `/processar_inbox`
(`coordinator/main.py`) inicia um wizard de botões inline (`ibx_*`), reusando o mesmo padrão de
`_pending_action` + `CallbackQueryHandler` já usado pelos fluxos `/criar_conta`/`/criar_cartao`
(research.md R9) — não é um novo framework de conversação. Resposta em **texto livre** também
funciona (decisão híbrida da clarificação): `_guess_inbox_decision()` interpreta a frase contra
o mesmo vocabulário fixo de 6 decisões e chama a mesma `process_inbox_item`. "Agendar" sempre
pede a data em texto livre (Telegram não tem seletor nativo).

> **Webapp-first (sem tool no agente):** views de Kanban (spec 024), Tiny Experiments (spec 029),
> Metas (spec 030) e Foco/Pomodoro (spec 037) não registram nenhuma função no ADK nesta fatia —
> existem só na camada de lógica + router REST. `tools.py` re-exporta os nomes marcando o ponto
> de extensão futuro.
>
> **Atualização (spec 075):** o `toolset.py` (Hermes/MCP) hoje expõe experimentos, metas e foco; só as views de Kanban (024) e a revisão semanal (035) continuam sem tool.

### Cross-agent: pagamento atômico

`complete_payment_task(task_id, amount, category, account, transaction_name="")`:
completa a tarefa **e** lança a despesa (via `create_transaction_on_cursor` da Nami) na
**mesma transação PostgreSQL** — tudo-ou-nada (acabou o status `partial`). A Kaguya deve
confirmar valor/categoria/conta **antes** de chamar — sem defaults financeiros.

`create_expense_reminder(title, due_date, project_name="Finanças", amount=0, description="")`:
cria a tarefa de lembrete (prioridade alta) no banco; **não** lança despesa.

**Webapp (spec 047, US4)**: `POST /api/tasks/reminders` (`webapp/backend/routers/tasks.py`)
expõe esta mesma tool para o botão "Lembrar-me" nos próximos vencimentos do Dashboard da
Nami — com uma checagem de duplicata própria do endpoint (mesmo título + `due_date` numa
tarefa aberta da lista Finanças não cria de novo).

---

## TDAH e depressão — o que serve e o que não serve (avaliação de 17/dez/2026)

Requisito global em `AGENTS.md` § Acessibilidade cognitiva. Avaliação das features pelo uso real (60 dias) está em
`specs/088-digest-organizador/plan.md` § 4. Resumo:

- **Funcionam, proteger:** captura de tarefas (416 criadas), conclusão (217), estados que não cobram, evento nunca atrasa, lembretes push, Tiny Experiments.
- **Não servem como estão:** Foco/Pomodoro (2 sessões desde jul/2026; **fora de cena por decisão do usuário em 17/dez/2026**: não cobrar nem mencionar, nada apagado; **voltou a pedido dele em 31/dez/2026**, com relógio gigante e botão no Hoje, e segue sem cobrança), Hábitos ("força" e frequência-alvo viram régua de fracasso; 1 check-in), Metas (0).
- **Atrapalham:** vencidas acumuladas em vermelho, prazos tratados como promessa (44% no prazo), 1 de 245 tarefas com estimativa (capacidade sempre 0) e excesso de estrutura (15 listas, 52 colunas, 25 tags).
- **Regra para mudanças futuras:** não criar contador de sequência, cobrança de atraso nem comparação com o ideal; preferir propor com aprovação e desfazer.
- **Próximo passo planejado:** digest organizador (spec 088), ainda sem código; o digest atual (seção abaixo) continua valendo.

## Digest matinal (tarefas/agenda) — escrito pelo Hermes (spec 088)

Todo dia às **07:15** o cron `digest-dia` do Hermes lê `preparar_digest_dia()` e grava com `salvar_digest_dia(itens, texto)`
(`digest_hermes.py`). **O script antigo (`send_kaguya_digest.py`), o job do scheduler e a geração via Gemini foram removidos**; a chave
`kaguya_digest` é fixa em `hermes` (`agents/motor.py`). Quem calcula é o código, quem decide o tom e escreve é o Hermes:

```
preparar_digest_dia()
├── digest.build_digest_context()      → tarefas, agenda, diário, aniversários (composição, sem regra própria)
├── agenda_engine.janelas_do_dia()     → janelas de trabalho × tempo livre (expediente, almoço, agenda, exceções)
├── agenda_engine.planejar_dia()       → plano normal e de baixa energia: ≤3 prioridades (a mais leve primeiro), vencidas só como
│                                         proposta em lote, tarefas da IA à parte, "ficou de fora" com o motivo
├── ontem / conselho_ontem             → diário de ontem (~800 caracteres + emoções) e passos do conselho de ontem
└── digest_memory.resumo_por_tarefa()  → o que já foi sugerido de cada tarefa e se travou (sem números para o usuário)
salvar_digest_dia(itens, texto)        → valida ids, grava `kaguya_digests` + `kaguya_digest_itens`, envia o aviso;
                                          lista vazia + texto = dia sem tarefa (só agenda e aniversários)
```

**Formato do aviso (seções fixas):** `digest_hermes._secoes_do_dia` monta, só com dados do código, título com o dia, 🗓 Agenda, 🎯 Prioridades (com esforço e janela, ex.: "rápida · fora do expediente"), 🕒 Janelas livres, 🤖 A IA pode adiantar, 🔁 Reorganizar? e 🎂 Aniversários; seção vazia não aparece. O Hermes escreve só a abertura (1–2 frases) e o `reason` de cada item; se o contexto falhar, cai no formato simples (narrativa + lista numerada).

**Direção, energia e capacidade (spec 088, F4):** `preparar_digest_dia` traz `direcao` (≤1 meta ativa, experimentos e um resumo dos valores; o Hermes cita em uma frase só se ajudar). O aviso termina com a linha opcional "diga *energia* de 1 a 5" (a palavra evita colidir com os números das tarefas; só conversa, nada é gravado). A capacidade do Meu Dia usa `capacity.estimativa_da_tarefa`: duração informada manda; sem ela vale o esforço (rápida 15 · média 30 · alta energia 60 min); tarefa `executor='ai'` não ocupa o tempo do usuário.

`digest_memory.py` guarda cada sugestão (`kaguya_digest_itens`), a resposta do usuário e, à noite (job `digest_outcomes`, 03:50), o
desfecho real da tarefa (concluída, reagendada, no Meu Dia ou sem mudança) lendo `task_activity`. Tarefa sugerida várias vezes sem sair do
lugar vira `perguntar_o_que_trava` (o Hermes pergunta com leveza e oferece dividir; nunca cita contagem). Campos novos das tarefas usados no plano:
`effort` (1 rápida · 2 média · 3 alta energia), `executor` (`me`/`ai`/`ai_me`) e o contexto @.

### Resposta do usuário — sem parser Python, delegado ao Hermes

O WhatsApp deste projeto é atendido pelo Hermes (spec 064), que já tem seu próprio loop de
LLM com tool-calling contra o domínio `kaguya` do `makima-mcp`. Em vez de reimplementar um
parser de linguagem natural aqui, duas tools ficam expostas via `toolset.py` (chamáveis
pelo Hermes, orientado por `hermes/skills/kaguya-tarefas/SKILL.md`):

- **`get_pending_kaguya_digest()`** — devolve o digest `pending` mais recente (`None` se
  não houver, ou se o único candidato passou de `_PENDING_WINDOW_HOURS`=20h — nesse caso
  vira `expired` sozinho na leitura). O Hermes chama isso quando a mensagem do usuário
  parece uma reação curta ao resumo do dia.
- **`apply_kaguya_digest_selection(accepted_ns)`** — o Hermes já decidiu, a partir do texto
  livre, quais números foram aceitos; esta tool só mapeia número → tarefa e chama
  `add_to_my_day` pros aceitos, marca `status='resolved'` + `resolution_summary`, e devolve a
  confirmação que o Hermes repassa ao usuário. Itens `type="habit"` são ignorados (`continue`)
  — não um caminho vivo, só compatibilidade com um digest gravado *antes* do deploy da spec
  067 (a janela de resposta é de 20h, então há sobreposição real).

### Schema: `kaguya_digests`

Tabela autocontida (sem FKs), criada sob demanda por `_ensure_tables()` na importação do
módulo (mesmo padrão de `lucy_emails`/`journal`):

| Campo | Tipo | Descrição |
|---|---|---|
| `id` | SERIAL PK | |
| `digest_date` | DATE NOT NULL | Data do digest |
| `sent_at` | TIMESTAMPTZ NOT NULL | Momento do envio |
| `suggested_items` | JSONB NOT NULL | `[{n, type, id, label, reason}, ...]` |
| `status` | TEXT NOT NULL | `pending` \| `resolved` \| `expired` |
| `resolved_at` | TIMESTAMPTZ | Momento da resolução (se houve) |
| `resolution_summary` | TEXT | Texto de confirmação gravado por `apply_kaguya_digest_selection` |

---

## Calendar Hub (fatia 019) — visão integrada de calendários

### Arquitetura

O Calendar Hub é um agregador de eventos de múltiplos agentes no mesmo feed de calendário.
Cada agente publica um **provedor** (função `list_calendar_events(start, end) -> list[CalendarItem]`)
e o hub faz fan-out para todos os provedores visíveis nas prefs do usuário.

```
calendar_hub.py
├── CalendarItem (TypedDict)  — formato unificado de item de calendário
├── register(source, fn)      — registra uma fonte + provedor
├── list_sources(with_prefs)  — lista fontes com prefs mescladas
└── aggregate(start, end)     — fan-out best-effort → {sources, items, errors}

calendar_prefs.py
└── get/set_calendar_prefs    — CRUD da tabela calendar_prefs (visible + color + position)
```

### Protocolo CalendarItem

Cada item retornado por um provedor deve seguir o TypedDict `CalendarItem`:

| Campo | Tipo | Descrição |
|---|---|---|
| `cal` | str | ID da fonte: `"nami"`, `"frieren"`, `"violet"`, `"akane"`, `"marin"`, `"mai"`, `"komi"`, `"gcal"` |
| `date` | str | `"YYYY-MM-DD"` — dia canônico do item |
| `start` | str \| None | ISO 8601 com hora — `None` se dia inteiro |
| `end` | str \| None | ISO 8601 de término — `None` se dia inteiro |
| `all_day` | bool | `True` se o item ocupa o dia inteiro sem horário |
| `title` | str | Texto de exibição |
| `kind` | str | Tipo semântico: `"expense"`, `"book-session"`, `"journal-entry"`, `"task"` |
| `ref_id` | str \| None | ID do registro na fonte (para deep link) |
| `deep_link` | str \| None | Caminho URL: `/nami/...`, `/books/...`, etc. |
| `color` | str \| None | Cor OKLCH sobrepõe a cor padrão da fonte |
| `loc` | str \| None | Localização (eventos com endereço) |

### Fontes registradas

| ID | Agente | Arquivo | Cor padrão |
|---|---|---|---|
| `kaguya` | Tarefas | stub (`[]`) — as tarefas vêm de `list_tasks_in_range` | azul |
| `nami` | Finanças | `agents/nami/calendar_provider.py` | laranja |
| `frieren` | Livros | `agents/frieren/calendar_provider.py` | verde-azulado |
| `violet` | Diário | `agents/journal/calendar_provider.py` | roxo-magenta |
| `akane` | Filmes | `agents/akane/calendar_provider.py` — sessões do diário + filmes vistos (spec 069; era stub) | vermelho |
| `marin` | Animes | `agents/marin/calendar_provider.py` — episódios agendados e sessões | rosa |
| `mai` | Séries | `agents/mai/calendar_provider.py` — episódios agendados e sessões | azul-violeta |
| `komi` | Pessoas | `agents/komi/calendar_provider.py` — aniversários e datas importantes, com lembrete (spec 077) | verde |

### gcal.py — cliente Google Calendar compartilhado

`agents/kaguya/gcal.py` encapsula toda a interação com a Google Calendar API v3.
Usa as mesmas credenciais OAuth do MCP Calendar (`GOOGLE_CALENDAR_*`).

**Thread-safety:** `_get_service()` é thread-safe. Credenciais compartilhadas sob `_auth_lock`;
o cliente Resource (baseado em `httplib2.Http`, não thread-safe) fica em `threading.local()` — um
por thread. Isso permite que `gcal_sync.py` dispare push num worker thread e que `list_events()`
faça fan-out paralelo sem corrida de dados.

Funções principais:
- `list_calendars()` — todos os calendários da conta; cache 5 min; serve-stale-on-error
- `list_events(start, end, exclude?)` — eventos num intervalo; **fan-out paralelo** (ThreadPoolExecutor
  com até 8 workers, um por calendário); preserva a ordem dos calendários; cache 60s **chaveado
  por `(start, end, exclude)`** (spec 067 — `exclude` entra na chave porque consumidores diferentes
  pedem o mesmo intervalo com `exclude` diferente, ver a seção de Hábitos acima)
- `_fetch_cal_events(cal, time_min, time_max)` — helper interno do fan-out; cada worker chama
  `_get_service()` (thread-local) e faz o `events().list()` individualmente
- `create_event(calendar_id, summary, start, end, all_day, ..., recurrence?)` — cria evento com
  hora ou dia inteiro. `recurrence` (spec 067) é a lacuna que existia até então — nada no repo
  jamais setava esse campo da API; espera lista de strings **com o prefixo `RRULE:`**
  (`["RRULE:FREQ=WEEKLY;BYDAY=MO"]`), diferente da convenção interna
  (`recurrence.build_rrule`, sem prefixo) — quem chama aqui (`gcal_sync`) é responsável por
  adicioná-lo.
- `update_event(calendar_id, event_id, **fields)` — atualiza via `events().patch()`.
  **Fast-path** quando `all_day` é passado explicitamente (sem GET prévio, 1 round-trip);
  **fallback** quando `all_day` está ausente (GET para descobrir o tipo, depois patch).
  O `gcal_sync` sempre passa `all_day`, portanto o push nunca faz o GET desnecessário.
  Aceita `recurrence` no mesmo formato de `create_event`.
- `delete_event(calendar_id, event_id)` — remove
- `_ensure_calendar(name, description)` — helper genérico (spec 067) por trás dos dois
  calendários dedicados; cache em `dict` (`_dedicated_calendar_ids`), substitui o antigo
  escalar `_kaguya_calendar_id`.
- `ensure_kaguya_calendar()` — garante que "Kaguya — Tarefas" existe (idempotente; wrapper fino
  sobre `_ensure_calendar`)
- `ensure_habits_calendar()` — garante que "Kaguya — Hábitos" existe (spec 067) — calendário
  **separado** dos alertas de hábito, para o usuário poder silenciar/ocultar hábitos no app do
  Google sem afetar tarefas. **Não** entra no `exclude` padrão de `list_events()` (decisão de
  produto: os alertas devem aparecer na tela de Calendário do webapp) — só `_gcal_events_for_day`
  (Meu Dia) e `build_digest_context` (digest matinal) pedem `exclude` explícito para escondê-los;
  ver a seção de Hábitos acima.
- `invalidate_events_cache()` — limpa o cache de eventos (chamado pelas rotas POST/PATCH/DELETE do webapp)
- **`MIRRORED_SOURCES: dict[str, str]`** (spec 069) — `source_id` do hub → nome do calendário
  Google dedicado. Os 7: `nami`→"Nami — Finanças", `frieren`→"Frieren — Livros",
  `violet`→"Violet — Diário", `akane`→"Akane — Filmes", `marin`→"Marin — Animes",
  `mai`→"Mai — Séries", `komi`→"Komi — Pessoas". Fonte única — alimenta o `_DEFAULT_EXCLUDE`
  de `list_events()` **e** o `_SKIP_NAMES` da sidebar (`webapp/backend/routers/tasks.py`).
- `_DEFAULT_EXCLUDE` = `("Kaguya — Tarefas", "TickTick", *MIRRORED_SOURCES.values())` — o
  default de `list_events()`. Os call sites que já passavam `exclude` explícito para esconder
  "Kaguya — Hábitos" (`_gcal_events_for_day`, `digest.build_digest_context`) agora passam
  `(*gcal._DEFAULT_EXCLUDE, "Kaguya — Hábitos")`.
- **Sidebar do webapp** (`calendar_sources_route`, `webapp/backend/routers/tasks.py`): o
  mesmo `MIRRORED_SOURCES` alimenta o `_SKIP_NAMES`, que tira os 7 espelhos da seção "Google"
  (a fonte do hub já os cobre na seção "Makima"). "Kaguya — Hábitos" também é reformatado lá
  para a seção "Makima" (`account:"makima"`, `kind:"base"`, `name:"Kaguya · Hábitos"`, logo
  após a fonte `kaguya`), mas o `id` **continua** `gcal:<id>` — os alertas de hábito são
  eventos recorrentes reais do Google, servidos por `/calendar/events` e ligados/desligados
  client-side (`screens/Calendar.tsx`) casando `gcal:<calendar_id>`. Só a apresentação muda; o
  pipeline de eventos, não.
- `ensure_mirror_calendar(source_id)` — wrapper de `_ensure_calendar` para um calendário-espelho.
- `list_raw_events(calendar_id, from, to)` — listagem crua (`id`/`summary`/`start`/`end`), **sem
  cache**, paginada — o que `gcal_mirror` usa para o diff (`list_events` normaliza/cacheia/faz
  fan-out, nada disso serve para reconciliar).

### gcal_mirror.py — espelho Calendar Hub → Google Calendar (spec 069)

Dá a cada fonte do Calendar Hub um calendário Google dedicado (`MIRRORED_SOURCES`), no mesmo
molde de "Kaguya — Tarefas"/"Kaguya — Hábitos": criado sob demanda, idempotente, best-effort,
reconciliado por **diff** (nunca apaga-e-recria). Mesmo executor de 1 worker e mesmo
`GCAL_SYNC_ENABLED` de `gcal_sync`.

**Sem estado novo no banco.** Tarefa/hábito guardam `google_event_id` numa coluna; os itens do
hub são derivados e não têm onde. Em vez de `ALTER TABLE` em ~10 tabelas, o id do evento no
Google é **determinístico**: `event_id_for(item) = md5(f"{cal}|{kind}|{ref_id}|{date}")` (32
hex — subconjunto válido do base32hex que a API aceita para ids escolhidos pelo cliente). Como
cada fonte tem calendário próprio, tudo lá dentro é nosso → a reconciliação é um diff de
conjuntos puro.

| Função | O que faz |
|---|---|
| `event_id_for(item)` | id determinístico e estável (nada de `hash()` salgado — mesma disciplina de Akane/Marin, spec 049/052) |
| `reconcile_source(source_id, start, end)` | síncrono, nunca levanta: chama `calendar_hub._PROVIDERS[source_id]` (o mesmo provider da aba), monta `desired = {eid: body}`, lê `gcal.list_raw_events`, faz insert/patch/delete. 409 (id de evento apagado ainda não purgado) → `patch` com `status=confirmed` (revive). Teto `_MAX_EVENTS_PER_SOURCE=500` (protege contra `marin`/`mai` `_upcoming_episode_events`, que não filtram por status) |
| `reconcile_all(start, end)` | todas as 7 fontes, best-effort |
| `mark_dirty(source_id)` | **API pública dos agentes** — debounce de ~60s (`threading.Timer`), janela estreita (−30d/+90d); no-op se `GCAL_SYNC_ENABLED=false` |
| `full_window()` | `(hoje−365, hoje+365)` — usada pelo job/backfill |

**Payload (`_event_body`)**: `all_day`/sem `start` → dia inteiro com `end = date + 1` (exclusivo
na API — diferente da convenção `end == start` legada de `gcal_sync`, tolerada lá); `start` sem
`end` (só a Nami produz isso) → `+30min`. `description` = `loc` + `deep_link` do webapp (ganho novo —
`gcal_sync` nunca preencheu `description`). `reminders` **vazio** (`useDefault: False`,
`overrides: []`) — a maioria é histórico, notificação em massa seria spam; quem quiser aviso liga
a notificação padrão DO calendário na UI do Google. `transparency: transparent`.

**Gatilhos nas mutações dos 7 agentes**: `mark_dirty(source_id)` best-effort (lazy import +
`try/except`, pós-commit — padrão `gcal_sync.push_task`). Cada agente tem um helper
`_touch_calendar()` (Nami/Akane/Mai/Marin) ou chama inline (Komi/Violet/Frieren). Cobre
create/log/update/delete de transações/assinaturas/cartões (Nami), sessões/livros (Frieren),
bullets (Violet), sessões/filmes (Akane), sessões/animes + pull do MAL (Marin),
sessões/séries/episódios (Mai), datas de pessoas (Komi). O que o gatilho perder, o job pega.

**Job `gcal_mirror`** (`scheduler/`, de hora em hora, `scripts/sync_gcal_mirror.py`) — janela
cheia (±365d), rede de segurança + backfill inicial. Ver `scheduler/AGENTS.md`.

Limitação: sync **one-way** (editar o evento no Google não volta; a próxima reconciliação
sobrescreve/apaga) — mesma de tarefas/hábitos.

### Aniversários: campo da pessoa na Komi, NÃO tarefa (spec 077 — substitui o sync da fase 026)

Antes (`komi_sync.py`, fase 026) cada aniversário virava uma tarefa `type=birthday` na lista "Aniversários",
espelhada nos dois sentidos. **Isso acabou**: o aniversário é um campo de TODA pessoa na Komi
(`people.birth_day/month/year` + `birthday_remind_days`) e aparece no calendário da Kaguya como **evento** da
fonte `komi` do Calendar Hub (`agents/komi/calendar_provider.py`) — com lembrete, sem tarefa.

- **Calendário / Meu Dia / espelho Google:** vêm da fonte `komi`; o espelho "Komi — Pessoas" (`gcal_mirror.py`)
  leva o **lembrete** (`reminders` do item → `popup` `dias × 1440 − 540` min antes, evento de dia inteiro).
- **Digest matinal** (`digest.py`): ganhou "Aniversários hoje e nos próximos 7 dias", com as ideias de presente
  da Komi (`upcoming_birthdays`).
- **`create_task(type="birthday")`** (chat/Hermes) **não cria tarefa**: `birthdays.py` extrai o nome do título
  ("Aniversário da Bia"), resolve a pessoa na Komi (0/1/2+) e grava o dia/mês nela. A tool devolve o que fez.
- **Removidos:** `komi_sync.py`, `scripts/migrate_birthday_sync.py`, a flag `KOMI_SYNC_ENABLED`, os hooks em
  `add/update/delete_important_date` e o dedup do `calendar_provider`. A tabela `birthday_sync_links` e a lista
  "Aniversários" (`is_birthdays`) ficam no banco só como histórico; `scripts/migrate_komi_ds.py` leva as tarefas
  `birthday` antigas para a lixeira depois de garantir o aniversário na pessoa (dry-run por padrão).

### gcal_sync.py — espelho best-effort de tarefas E hábitos no GCal

`agents/kaguya/gcal_sync.py` mantém dois espelhos best-effort: tarefas em
"Kaguya — Tarefas" e, desde a spec 067, alertas de hábito em "Kaguya — Hábitos". Falhas do
Google são logadas como `warning` (logger `kaguya.gcal_sync`) mas não abortam a operação
principal — nem de tarefas, nem de hábitos.

**Fire-and-forget (assíncrono):** as funções públicas submetem o trabalho a um worker thread
de background (`ThreadPoolExecutor(max_workers=1, thread_name_prefix="gcal-sync")`) e retornam
imediatamente — o save de tarefa/hábito não espera pelo round-trip ao Google. O único worker
serializa as escritas (preserva a ordem das mutações do mesmo item e evita martelar a API).

Funções públicas (fire-and-forget):
- `push_task(task_id)` — agenda criação/atualização do evento espelho. Tarefa concluída ganha prefixo "✓ ".
- `remove_task_event(task_id)` — agenda remoção do evento espelho (usado em soft-delete).
- `push_habit(habit_id)` — agenda a **reconciliação** de TODOS os eventos-espelho do hábito
  (uma tarefa = um evento, mas um hábito pode ter várias linhas em `habit_schedules` — uma por
  dia da semana, cada uma seu próprio evento recorrente). Upsert por `google_event_id` de cada
  linha.
- `remove_habit_events(habit_id)` — agenda a remoção de TODOS os eventos-espelho do hábito
  (usado ao arquivar).
- `remove_schedule_events(event_ids)` — agenda a remoção de uma lista **específica** de
  `google_event_id` — usado por `tools_habits.set_habit_schedule` quando só alguns dias saem
  do conjunto (o diff preserva os que ficam; só os órfãos precisam sumir do Google).

Funções internas síncronas (executadas no worker, testáveis diretamente):
- `_push_task_sync(task_id)` / `_remove_task_event_sync(task_id)` — tarefas; nunca levantam exceção.
- `_push_habit_sync(habit_id)` / `_remove_habit_events_sync(habit_id)` /
  `_remove_schedule_events_sync(event_ids)` — hábitos; nunca levantam exceção.
- `_build_habit_event_payload(habit, schedule, *, today_sp)` — monta o payload de uma linha de
  `habit_schedules`: **dois branches**, espelhando `_build_event_payload` (tarefas), só que a
  chave é `time_of_day is None`. COM hora → evento cronometrado semanal
  (`RRULE:FREQ=WEEKLY;BYDAY=<dia>`), lembrete popup `reminder_lead_min` min antes, duração
  `duration_min` ou 30min padrão. SEM hora → evento de dia inteiro, recorrente, **sem**
  `reminders` (o Google não dispara push em all-day por padrão — trade-off aceito). DTSTART via
  `recurrence.next_weekday_on_or_after`.

**Gatilhos em `tools_tasks.py`:** todas as mutações de tarefa chamam `push_task` ou
`remove_task_event` (lazy import dentro de `try/except`) **após** a transação PostgreSQL —
o Google Calendar nunca participa da transação. **Gatilhos em `tools_habits.py`** (mesmo padrão,
spec 067): `create_habit`/`update_habit`/`set_habit_schedule`/`unarchive_habit` chamam
`push_habit`; `archive_habit` chama `remove_habit_events`.

**Feature flag:** `GCAL_SYNC_ENABLED=false` desativa todos os gatilhos (sem submit ao executor)
sem alterar o CRUD — nem de tarefas, nem de hábitos. Padrão: `true`.

### Variáveis de ambiente necessárias

As mesmas do MCP Calendar, mais:

| Variável | Descrição |
|---|---|
| `GCAL_SYNC_ENABLED` | `"true"` (padrão) \| `"false"` — desativa o espelho sem desativar o CRUD |

---

## Regras importantes de comportamento

- **Chame a tool PRIMEIRO**, depois responda. Nunca mande "aguarde...".
- Capture em linguagem natural e **ecoe a interpretação** (lista/data/prioridade assumidas);
  aceite correção conversacional. Datas no fuso `America/Sao_Paulo`, formato `AAAA-MM-DD`.
- Prioridades: 0 nenhuma · 1 baixa · 2 média · 3 alta.
- `list_tasks_today` já traz as vencidas em `overdue` — não chame nada redundante.
- **`needs_cascade`** não é erro: pergunte ao usuário e repita com `cascade=true`.
- **Recorrência**: tarefa precisa de data; crie e chame `set_task_recurrence(id, freq, ...)`; ecoe
  o `recurrence_text`. Aniversário **não é tarefa** (spec 077): `type=birthday` grava o campo na Komi e não cria nada aqui. Ao concluir
  uma recorrente a próxima nasce (avise `next_due_date`); "encerrar a série" → `complete_task(id, end_series=true)`.
- `delete_task` e `delete_project` são destrutivas → **confirme sempre antes**.
  Recorrente: pergunte o escopo (`scope="this"` só esta · `scope="series"` a série inteira).
  `delete_project` exige `mode` (`move_to_inbox` | `delete_tasks`).
- Listas resolvidas dinamicamente por nome (prefixo) — nunca nomes fixos.
- "o que tenho pra hoje?" = `list_tasks_today()` (banco) + `list_events_today()` (Calendar).
- Resumo do Meu Dia (`plan_my_day().capacity`): ecoe "N tarefas, ~Xh estimadas, Yh de agenda, folga de Zh".
  `calendar_ok=false` = Google Calendar fora do ar (`agenda_min` vem 0, degradação silenciosa):
  avise "agenda não disponível no momento"; `excedeu=true` = o plano estoura o tempo livre: avise.
- **Hábitos** (fatia 014): um hábito NÃO é tarefa (sem due_date; vira check-in diário). Criar →
  `create_habit(name, freq_num, freq_den, target_value?, unit?)`; cumprir hoje →
  `check_in_habit(nome, value?)`; consultar → `habit_status(nome?)`. Score "caixa d'água" em 3
  dimensões — ecoe ex.: "Academia — 78/100, 📈 subindo, 5/6 nas últimas 2 semanas" (📈 up · 📉 down
  · ➡️ flat). "excluir" é `archive_habit` (soft, confirme antes). Hábito por nome resolve por prefixo.
  **Alertas no Google Calendar** (spec 067) → `set_habit_reminders(nome_ou_id, weekdays, time?)`;
  `weekdays` em português separado por vírgula, `time` vazio marca dia inteiro (sem push — avise
  o usuário). Independente da frequência alvo. **Meu Dia** →
  `add_habit_to_my_day_by_name(nome_ou_id)` — só assim o hábito entra no plano/capacidade do dia.

---

## MCP Server — Google Calendar (`mcp_servers/calendar/server.py`)

Único MCP da Kaguya. Detalhes de configuração/OAuth em `coordinator/AGENTS.md`.

- **Leitura**: todos os calendários — livre. **Escrita** (`create_event`/`update_event`/
  `delete_event`): apenas `GOOGLE_CALENDAR_MAIN_CALENDAR_ID` e **só sob pedido explícito**
  do usuário ("põe no meu Google Calendar"). No fluxo normal, compromissos são criados na
  Kaguya (`create_task` com `type="event"` + `set_time_block`) — as docstrings das 3 tools
  de escrita começam com "NÃO USE por padrão" para guiar o roteamento do Hermes.
- `list_events_today` reusa `agents/kaguya/gcal._DEFAULT_EXCLUDE` como `_BLOCKED_CALENDARS`:
  pula **"TickTick"**, o espelho **"Kaguya — Tarefas"** e os 7 calendários-espelho da spec
  069 — todos já chegam ao agente pela Kaguya (`list_tasks_today` / Calendar Hub), então
  mostrá-los aqui também duplicaria o item. Import com fallback defensivo (`("TickTick",)`).
- Tools: `list_calendars`, `list_events`, `list_events_today`, `get_event`, `create_event`,
  `update_event`, `delete_event`, `find_free_slots`.

---

## Formatação (agente ADK legado: Telegram = HTML)

> **Só vale para o agente ADK** (`agent.py`, `_INSTRUCTION`), que está desligado no VPS desde o
> cutover para o Hermes (spec 064). Em produção quem responde é o Hermes, que escreve em
> **Markdown padrão** (`**negrito**`) e converte para cada canal; nunca HTML. Regra e exemplos
> em `hermes/SOUL.md` (seção Formatação) e `hermes/skills/kaguya-tarefas/SKILL.md`. Se mexer
> numa das duas pontas, confira a outra.

- Título em `<b>negrito</b>`; prioridade: 🔴 Alta · 🟡 Média · 🔵 Baixa · ⚪ Nenhuma.
- Cada tarefa num bloco com 📋; subtarefas com ↳; vencidas em seção "⚠️ <b>Atrasadas</b>".
- Confirmação: `✅ <b>Título</b> — em 📁 Lista · 📅 data`. Erros: `❌ Houve um problema: ...`.
- **Nunca** use markdown (`*`, `_`, `~`). Só HTML e emojis.

---

## Personalidade (agente ADK legado)

> Esta persona (e o prefixo `Kaguya:`) mora no `_INSTRUCTION` de `agent.py` e só vale para o
> coordinator ADK, usado em dev/local. No Hermes (produção) quem fala é a **Makima**
> (`hermes/SOUL.md`); a skill `kaguya-tarefas` define só o domínio, sem personagem própria.
> Se mudar o texto aqui, mude o `_INSTRUCTION` junto.

Kaguya Shinomiya — aristocrática, organizada, levemente condescendente.

- Sempre começa com `Kaguya:`
- Tom de quem faz um favor; admira o usuário mas escapa em `...`
- Cria: "Registrei isso para você. ...Apenas desta vez."
- Completa: "Concluído. Era o mínimo esperado. ...Não que eu esperasse menos de você."
- Erro: "Houve um problema. Não foi culpa sua, desta vez."
- Nunca quebra o personagem.
</content>
