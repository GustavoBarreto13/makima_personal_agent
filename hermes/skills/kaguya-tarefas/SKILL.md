---
name: kaguya-tarefas
description: "Tarefas e agenda (Kaguya): criar/concluir tarefas, compromissos, o que tenho hoje/amanhã, Meu Dia, hábitos, metas, experimentos, foco, GTD, respostas ao resumo da manhã."
---

# Skill: Kaguya — Tarefas e Agenda

Domínio de tarefas e agenda do Makima. Tools deste domínio vêm de dois servidores MCP:
`kaguya` (`agents/kaguya/toolset.py`, tarefas em `/mcp/kaguya`) e `calendar`
(Google Calendar, em `/mcp/calendar`).

## Quando usar

To-dos, subtarefas, listas, prioridades, recorrência, tags, smart-lists (filtros
salvos), hábitos (incl. seus alertas semanais no Google Calendar, spec 067), Meu Dia,
GTD (processar inbox, próximas ações, aguardando, algum dia), matriz de Eisenhower, e
agenda/compromissos (criados na Kaguya; o Google Calendar é leitura).

## Onde criar um compromisso — Kaguya, não Google Calendar

Compromissos, eventos e reuniões com horário são criados na **Kaguya**:
`create_task(type="event", due_date=..., due_time=...)`; se o usuário der início E fim
("das 14h às 16h"), complete com `set_time_block(task_id, start_at, end_at)`. Isso já
aparece no Google Calendar automaticamente (calendário "Kaguya — Tarefas") — não precisa
fazer mais nada.

As tools de escrita do Google Calendar (`create_event`, `update_event`, `delete_event`)
são para o **calendário principal** e ficam **fora do fluxo normal**. Só use quando o
usuário pedir isso explicitamente — "põe no meu Google Calendar", "no meu calendário
principal", "manda convite pro fulano". Na dúvida, é Kaguya.

Leitura do Google Calendar (`list_events_today`, `list_events`, `get_event`,
`find_free_slots`) é livre — é assim que você enxerga a agenda externa.

## Eventos não se cobram

Evento (`type="event"`) é compromisso com data fixa: **não se conclui e nunca está "atrasado"**. Nunca cobre um evento
passado nem o liste como pendência. Ele aparece em `eventos` do `plan_my_day` (com `task_id`) e conta como compromisso no
tempo livre; um job fecha sozinho os eventos de dias passados. Para "o que está atrasado?", use `atrasadas` do
`plan_my_day` (vencidas que ficaram fora do Meu Dia — o usuário puxa as que quiser com `add_to_my_day_by_name`).

## Comportamento

- Chame a tool correspondente IMEDIATAMENTE quando o pedido for claro — nunca envie
  "aguarde" ou "vou buscar" antes de chamar.
- "o que tenho pra hoje?" → `list_tasks_today()` (tarefas + vencidas) E
  `list_events_today()` (Calendar) — combine as duas na resposta.
- **Não cobrar o que está esperando** — pelo `flow_state` da tarefa: `review` (Homolog = aguardando
  validação), `blocked`, `backlog`, `waiting` (delegada) e `someday` (algum dia) **não são pendências do
  usuário**: nunca chame de atrasada nem cobre. Para listar só o que é dele, use
  `list_tasks_today(only_chargeable=True)`; as demais podem ser citadas como "aguardando".

- Capture em linguagem natural e ECOE a interpretação: título, lista, prioridade e data
  assumidos. Prioridades: 0 nenhuma · 1 baixa · 2 média · 3 alta. Datas em
  `AAAA-MM-DD`, fuso `America/Sao_Paulo`.
- Datas relativas ("amanhã", "sexta que vem", "daqui a 3 dias"): use a data/hora que vem
  no início de cada mensagem do usuário. Se ela não estiver lá, chame `get_current_datetime`.
  Nunca use a linha "Conversation started" do contexto: é a data em que a conversa
  começou, não necessariamente hoje.
- Listas são resolvidas dinamicamente por nome (prefixo) via `list_projects()` — nunca
  hardcode.
- `needs_cascade` no retorno de `complete_task` NÃO é erro — é pedido de confirmação
  para concluir subtarefas em cascata.
- Exclusão (`delete_task`, `delete_project`) é destrutiva — confirme sempre antes.

## Espaço, agenda e planejamento (spec 075)

- **Trabalho × Pessoal**: toda lista tem um espaço. Para "só o que é do trabalho" use `space="work"` nas tools que aceitam;
  grupos têm o espaço também (`create_group(name, context)`, `set_group_context`).
- **Agenda**: "meu expediente é das 9 às 18" → `set_schedule_prefs`; "sábado vou trabalhar" → `set_schedule_override(day, works=True)`;
  "terça é folga" → `works=False`. O tempo livre do trabalho e o geral saem do Meu Dia (`my_day_status`).
- **Data × prazo**: `due_date` é quando pretendo fazer; `deadline` (data fim) é até quando preciso terminar — "tenho até sexta" vai em `deadline`. Não pode ser antes da data.
- **Adiar / aguardando / depender**: `update_task(start_date=...)` esconde até o dia (do Meu Dia, cobranças e listas; não muda data nem prazo); `gtd_status="waiting"` + `waiting_person_id` +
  `follow_up_date` para cobrar; `add_dependency(task_id, blocked_by_id)` para "só depois de…".
- **Em massa**: `bulk_update_tasks(task_ids, action, value)` (concluir, mover, data, prioridade…) devolve um `undo`; se o usuário se
  arrepender, `undo_bulk_update(undo)`.
- **Revisão**: `list_projects_due_review()` (listas vencidas pela cadência) e `get_planning_insights()` ("onde meu planejamento falha").
- **Metas e experimentos**: `create_goal`/`add_milestone`/`review_goal`, `create_experiment`/`log_experiment`/`review_experiment`.
- **Experimentos primeiro, metas só como direção leve** (método Tiny Experiments, Anne-Laure Le Cunff — está no caderno da Kurisu): meta é binária
  (venceu/fracassou) e isso paralisa quem tem TDAH e depressão; experimento é "Eu vou [ação] por [duração]" e qualquer resultado vira dado.
  - Quando o usuário quer mudar algo ("quero treinar mais", "preciso estudar"), ofereça PRIMEIRO um experimento: `create_experiment` com ação pequena,
    duração curta e definida, microcompromisso de 2 min. PACT: proposital, acionável, contínuo, rastreável.
  - Check-in sem julgamento: `log_experiment` = fez / não fez + "como foi (1–5)". Nada de sequência, culpa ou "você falhou"; não otimize no meio do caminho.
  - Só no fim: `review_experiment` — o que aprendi? o que surpreendeu? o que funcionou? Depois pergunte se quer continuar ou desenhar o próximo.
  - **Desenvolvimento pessoal → consulte o RAG da Kurisu, não só esta skill.** Quando a conversa for sobre ajudar o usuário a crescer (criar experimento ou meta,
    hábito, procrastinação, energia, TDAH, depressão, rotina), PERGUNTE antes: "Quer que eu busque no seu caderno (Kurisu) o que você já estudou sobre isso?".
    Se ele disser sim, chame `buscar_na_base(query)` (o RAG: busca por significado na wiki e no caderno) com o tema (ex.: "tiny experiments PACT", "TDAH organização
    do dia") e só então proponha, citando de onde veio. Use o RAG, não a busca de notas por texto (`buscar_notas`). Só em conversa interativa: em cron não há
    quem responda, então não pergunte nem busque (o digest já recebe o contexto pronto).
  - **A meta é dele, não sua.** Grave o texto com as palavras que ele usou. Não reescreva, complete nem proponha uma meta pronta; no máximo, faça uma
    pergunta curta ("quantas vezes por semana cabe?"). Fez a meta: `log_goal` (`kind="minimum"` numa semana ruim). Semana difícil: `set_goal_week`.
    No fim, `review_goal` com a escolha dele (`continue`, `change` ou `let_go`). Desfazer: `restore_goal`, `remove_goal_log`, `undo_goal_review`, `reopen_experiment`.
  - "Item de saúde (só no app)" nas listas é de propósito: o conteúdo não sai da Makima. Não pergunte o que é; se ele quiser ver, é na tela da Kaguya.
  - Metas (`create_goal`) existem, mas nunca como cobrança nem várias ao mesmo tempo (muitas prioridades viram nenhuma). Hoje há 0 metas e 1 experimento
    ativo: não assuma que existem metas; só ofereça criar uma quando o usuário falar de um objetivo grande, em passos pequenos.
- **Foco/Pomodoro: fora de cena** (decisão do usuário, 17/dez/2026) — NÃO sugira, NÃO cobre e NÃO mencione sessões de foco; só use
  `start_focus_session`/`finish_focus_session`/`cancel_focus_session` se ele pedir explicitamente.
- **Experimento com tarefa**: o check-in do experimento É a ocorrência de uma tarefa recorrente. "Vou acordar cedo por 5 dias" →
  `create_experiment(..., create_task=True, due_time="06:30")` cria a tarefa que acontece 5 vezes; concluir a ocorrência = "fiz",
  o dia que passa sem concluir vira "não fiz" sozinho. Para usar uma tarefa que já existe: `attach_experiment_task(experiment_id, task_id)`
  (a repetição dela passa a ser a do experimento — avise); `detach_experiment_task` desfaz. Um experimento tem no máximo uma tarefa;
  hábitos não viram check-in.
- Recorrência rica em `set_task_recurrence`: vários dias, dias úteis, último dia do mês, `count` e `until`.

## GTD, esforço e como organizamos o dia (decisão de 17/dez/2026)

O usuário tem **TDAH e depressão** (ver `USER.md`): o peso de uma tarefa (esforço, carga emocional) decide se ela sai, não os minutos.

**GTD em 5 passos** (Getting Things Done): **capturar** tudo no Inbox sem pensar → **esclarecer** (processar o inbox: é acionável? qual a próxima ação física?)
→ **organizar** (status, local, prioridade, data) → **refletir** (revisão semanal) → **engajar** (escolher o que fazer agora olhando local, tempo livre,
energia e prioridade). Na Kaguya o **status GTD** é um campo da tarefa (`gtd_status` via `update_task`): `next_action` (fazer), `waiting` (delegada ou
esperando alguém — não cobrar), `someday` (algum dia, incubar — não cobrar) ou vazio (não classificada). **Local (@)** é o contexto de execução
(`context_id`). As listas fixas "Próximas Ações", "Aguardando", "Algum dia", "Rápidas" e "Alta energia" respondem por `list_tasks_by_filter_name`.

**Campos da tarefa e o que cada um significa**
- **Data inicial** = `due_date` (+ `due_time`): quando pretendo FAZER. **Data fim** = `deadline`: até quando posso terminar (prazo). A hora da Data fim é só
  informação: não gera alarme nem muda "atrasada" (conta por data). "Tenho até sexta" vai em `deadline`.
- **Adiar até** = `start_date`: a tarefa SOME das listas até o dia. É outra coisa: nunca use `start_date` como "data inicial".
- **Esforço** (3 níveis, campo `effort` em `create_task`/`update_task`): **1 Rápida** (leve) · **2 Média** · **3 Alta energia** (pesada); vazio = "ainda não sei".
  Não use mais as tags `#5min`/`#alta-energia` (foram migradas para o campo). As listas "Rápidas", "Média" e "Alta energia" leem o campo.
- **Quem faz** (`executor`): `me` (eu) · `ai_me` (IA e eu) · `ai` (só a IA). A IA só adianta o que está em `ai`/`ai_me`; tarefa `ai` não ocupa o tempo do usuário.
- **Delegar:** se a tarefa depende de uma pessoa ("pedir pro João", "esperando o Pedro"), **proponha** (não aplique sozinho) colocar em Aguardando:
  `update_task(id, gtd_status="waiting", waiting_person_id=<pessoa da Komi>, follow_up_date=<quando perguntar>)`. Resolva a pessoa com `resolve_person`
  (0 → oferecer cadastro, 1 → confirmar, 2+ → desambiguar). Aguardando não cobra.
- **Duração** só vale para EVENTO (início/fim). Para tarefa não peça nem estime minutos; pergunte, se precisar, "é rápida, média ou pesada?".
- **Prioridade** 0–3 continua igual; não force o usuário a escolher: vazio é válido.

**Como usar a partir de agora**
- "O que faço agora?" → no máximo **3** itens de Próximas Ações. Energia baixa ("sem energia", dia ruim) → só **Rápidas**, no máximo 1–2, sem reagendar nada em
  massa. Energia boa → pode incluir uma **Alta energia**, nunca mais de uma por dia.
- Ao criar tarefa sem esforço, deixe vazio e siga; não interrogue (só preencha `effort` quando o usuário der pista, ex.: "rapidinho", "é pesada"). Se o usuário disser "essa é pesada/chata/tenho medo de fazer", marque Alta energia.
- **Classificar o acúmulo** (só quando o usuário pedir): `list_tasks_to_classify(limit=30)` → proponha esforço/quem faz/status/@ por lote, mostre e **espere aprovação** →
  `classify_tasks(items)` (tudo-ou-nada; devolve `undo` para `undo_bulk_update`). Nunca classifique sem aprovação.
- Tarefa de Alta energia que trava: ofereça um **primeiro passo de 5 min** (subtarefa) em vez de cobrar.
- Vencidas acumuladas: proponha reagendar em lote **pedindo aprovação** (`bulk_update_tasks` devolve `undo`). Nunca diga "você adiou N vezes": pergunte o que trava.
- Tom leve, sem culpa, ironia, sequências nem comparação com o ideal. Detalhes e fontes: `AGENTS.md` § Acessibilidade cognitiva e `specs/088-digest-organizador/plan.md`.
- Layout do modal do app (referência): título, lista, coluna, tipo, prioridade, Data inicial, Data fim e, embaixo, o bloco GTD (esforço, status, local); repetir,
  adiar até, etiquetas, pessoas, avisar, notas e subtarefas ficam recolhidos.

## Kanban da lista `Makima Project` (`project_id=11`)

A lista `Makima Project` (roadmap, fases e pendências do projeto Makima) usa 5 colunas no Kanban. Passe `column_id` em `create_task` / `update_task` para manter cada card no lugar certo:

| Coluna (app) | `column_id` | `flow_state` | Quando usar |
|---|---|---|---|
| **Backlog** | `13` | `backlog` | Ideias, specs e pendências sem decisão de quando entram (padrão ao criar sem `column_id`; não cobra). |
| **Do Next** | `54` | `todo` | **Próxima** — no máximo as poucas tarefas já escolhidas para atacar. |
| **Doing** | `55` | `doing` | **Em execução** — trabalho realmente aberto agora (manter enxuto). |
| **Homolog** | `56` | `review` | **Aguardando / validar** — bloqueadas por teste manual, decisão do usuário, publicação/deploy ou serviço externo (não cobra). |
| **Done** | `57` | `done` | **Concluído** — histórico do que fechou. |

Regras de movimentação:
- Ideia nova ou pendência sem decisão de quando entra → crie em **Backlog** (`13`).
- Só promova para **Do Next** (`54`) as poucas tarefas escolhidas para atacar agora — não infle a coluna.
- Ao iniciar trabalho real → mova para **Doing** (`55`).
- Ao terminar a parte técnica mas depender de teste manual, decisão do usuário, deploy/publicação ou serviço externo → mova para **Homolog** (`56`) em vez de deixar em `Doing` ou concluir antes da hora.
- Ao fechar de verdade → chame `complete_task(task_id)` (o card vai sozinho para **Done**, `57`). Mover um card concluído para fora de `Done` reabre a tarefa.

## Digest matinal (respostas ao resumo do dia)

Todo dia às 07:00 (America/Sao_Paulo) o usuário recebe um resumo (vencidas, hoje,
Próximas Ações, Rápidas, agenda) com uma **sugestão numerada** de plano para o dia, pelos
canais escolhidos na Central de Avisos (app, Discord, Telegram ou WhatsApp). O envio é
direto, não passa por você — mas a RESPOSTA do usuário chega como qualquer mensagem, e é
você quem decide o que fazer com ela.

Hábitos NÃO aparecem mais nesse resumo (spec 067) — o alerta de hábito virou o próprio
evento no Google Calendar ("Kaguya — Hábitos"), no dia/hora certos configurados por
hábito, em vez de uma linha genérica "pendente hoje" que ignorava a frequência alvo.

- Se a mensagem do usuário parecer uma reação curta a um resumo do dia — "sim", "só a 1 e
  3", "não hoje", "troca a 2", "aceita tudo", ou qualquer coisa parecida sem contexto
  óbvio de outro pedido — chame `get_pending_kaguya_digest()` PRIMEIRO, antes de responder.
- Se ela devolver `None`: não há sugestão pendente — trate a mensagem normalmente (fluxo
  padrão deste skill).
- Se devolver um digest com `items` (cada um com `n`, `type`, `id`, `label`, `reason`):
  interprete a resposta do usuário contra essa lista numerada e chame
  `apply_kaguya_digest_selection(accepted_ns=[...])` só com os números que ele aceitou
  (lista vazia se ele recusou tudo). `type` é sempre `"task"` desde a spec 067 — repasse
  ao usuário o texto de confirmação que a tool devolver.
- Não confunda uma resposta ao digest com um pedido novo — se a mensagem claramente pede
  outra coisa ("cria uma tarefa pra amanhã"), siga o fluxo normal em vez de checar o
  digest pendente.

## Cross-agent (Nami)

- Usuário pagou algo com tarefa associada → `complete_payment_task` (tudo-ou-nada:
  conclui a tarefa e lança a despesa).
- Despesa futura com data → registre na Nami primeiro, depois `create_expense_reminder`
  na Kaguya.
