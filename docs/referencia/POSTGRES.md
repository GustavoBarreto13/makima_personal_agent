# Estrutura do PostgreSQL — makima_personal_agent

Referência completa do banco de dados PostgreSQL do Makima: todas as tabelas, coluna a coluna, com
índices, chaves estrangeiras (FKs), constraints e regras de negócio.

> **Como ler este documento:** cada tabela tem uma frase de propósito, uma tabela coluna-a-coluna,
> e listas de índices/FKs/CHECKs quando existem. Termos técnicos são explicados em linguagem simples.

---

## 1. Visão geral

O Makima usa **um único banco PostgreSQL compartilhado** por todos os agentes. Não há um banco por
agente — todos os domínios (finanças, livros, tarefas) vivem no mesmo banco, em tabelas com prefixos
diferentes.

- **Acesso ao banco:** centralizado em `agents/db.py`. Esse módulo expõe:
  - `get_conn()` — abre uma conexão psycopg2 com *commit* automático ao sair e *rollback* em caso de
    erro (é um *context manager*, usado com `with`).
  - `run_select(sql, params)` — executa um `SELECT` e devolve uma lista de dicionários (cada linha
    vira um `dict {coluna: valor}`). Campos `NUMERIC` são convertidos de `Decimal` para `float`
    automaticamente, para o código dos agentes poder fazer aritmética sem erro de tipo.
  - `run_dml(sql, params)` — executa `INSERT`/`UPDATE`/`DELETE` e devolve o número de linhas afetadas.
  - A conexão vem de `DATABASE_URL`. O ADK às vezes adiciona um sufixo de driver assíncrono
    (`+asyncpg`) na URL; o `_get_dsn()` remove esse sufixo porque as tools usam psycopg2 **síncrono**.

- **Criação das tabelas:** há **duas formas** de as tabelas nascerem:
  - O script `scripts/setup_schemas.py` aplica **doze** arquivos `.sql`, nesta ordem:
    `agents/nami/schema_pg.sql` (finanças) → `agents/frieren/schema_pg.sql` (livros) →
    `agents/kaguya/schema_tasks_pg.sql` (tarefas/hábitos/experimentos/metas/foco/agenda) →
    `agents/akane/schema_pg.sql` (filmes) → `agents/marin/schema_pg.sql` (animes) →
    `agents/mai/schema_pg.sql` (séries de TV) → `agents/komi/schema_pg.sql` (pessoas) →
    `scheduler/schema_pg.sql` (agendador de jobs) → `agents/lucy/schema_pg.sql` (email) →
    `agents/yato/schema_pg.sql` (viagens) → `webapp/backend/schema_pg.sql` (app Android e chat) →
    `notifications/schema_pg.sql` (Central de Avisos).
  - Outros módulos **não** passam pelo `setup_schemas.py` e criam suas tabelas **sob demanda** com
    lock consultivo ou `_ensure_tables()`: **Journal + Valores** (`agents/journal/tools.py`, `values.py`),
    **IA da Violet / Tutor** (`agents/kurisu/tutor.py`, `counsel.py`, `weekly_review.py`, `emotion_analysis.py`),
    **Caderno da Kurisu** (`agents/kurisu/notes/schema.py`), **Digest da Kaguya** (`agents/kaguya/digest.py`)
    e **`personal_loans`** (`scripts/migrate_nami_webapp.py`).
  - As tabelas de **sessão do ADK** (histórico de conversa do Telegram legado) são criadas e gerenciadas
    pelo próprio `DatabaseSessionService` do ADK (ex.: `sessions`, `events`, `app_states`,
    `user_states`) — não estão em nenhum schema do repo e não são documentadas aqui.

  Todos os schemas do repo são **idempotentes** (`CREATE TABLE IF NOT EXISTS`,
  `CREATE INDEX IF NOT EXISTS`), então rodar de novo não dá erro nem duplica dados.

### Visão por domínio (133 tabelas ativas no total)

| Domínio / Bloco | Onde | Tabelas |
|---|---|---|
| **Finanças** | Agente Nami | `transactions`, `nami_inbox`, `nami_merchant_rules`, `nami_settings`, `nami_undo`, `card_invoice_plans`, `nami_debt_plan`, `nami_debt_plan_months`, `nami_goals`, `nami_goal_entries`, `nami_instructions`, `nami_tip_sources`, `nami_tips`, `nami_tip_suggestions`, `nami_comprovantes`, `nami_valores_esperados`, `nami_boletos`, `nami_notice_log`, `nami_bank_arrivals`, `subscriptions`, `installment_groups`, `accounts`, `credit_cards`, `loans`, `budgets`, `shopping_lists`, `shopping_list_items`, `personal_loans` *(+ `financings` legada, migrada p/ `loans` na spec 046)* |
| **Livros** | Agente Frieren | `books`, `reading_logs`, `shelves`, `book_shelves`, `book_bullets`, `book_favorites`, `frieren_mal_state` |
| **Tarefas / hábitos / experimentos / metas / foco / digest** | Agente Kaguya | `task_project_groups`, `task_projects`, `task_columns`, `tasks`, `task_recurrences`, `task_tags`, `task_tag_links`, `task_filters`, `kanban_views`, `habits`, `habit_checkins`, `habit_schedules`, `calendar_prefs`, `birthday_sync_links`, `tiny_experiments`, `tiny_experiment_logs`, `goals`, `goal_milestones`, `goal_logs`, `goal_weeks`, `goal_reviews`, `goal_external_links`, `task_contexts`, `task_weekly_reviews`, `focus_sessions`, `focus_prefs`, `myday_prefs`, `kaguya_schedule_prefs`, `kaguya_schedule_overrides`, `task_dependencies`, `task_templates`, `task_activity`, `app_reminder_log`, `kaguya_digests` |
| **Filmes** | Agente Akane | `movies`, `movie_watch_locations`, `diary_entries`, `movie_diary_removed`, `movie_lists`, `movie_list_items`, `movie_vault_items`, `movie_people`, `movie_favorites`, `akane_cinemas`, `akane_showtime_alerts` |
| **Animes** | Agente Marin | `anime`, `watch_logs`, `episodes`, `mal_sync_state`, `anime_lists`, `anime_list_items`, `anime_favorites` |
| **Séries de TV** | Agente Mai | `series`, `seasons`, `series_episodes`, `series_episode_watches`, `series_watch_logs` |
| **Pessoas** | Agente Komi | `people`, `person_aliases`, `person_dates`, `person_links`, `person_categories`, `person_notes`, `person_interactions`, `person_memory_summaries`, `person_relation_kinds`, `person_relations`, `person_groups`, `person_group_members`, `komi_migrations` |
| **Diário + Valores** (Violet) | `agents/journal` | `journal_types`, `journal_pages`, `journal_bullets`, `journal_mentions`, `journal_refs`, `journal_emotions`, `journal_emotion_logs`, `journal_letters`, `journal_unsaid`, `journal_values_assessments`, `journal_values_areas`, `journal_values_commitments`, `journal_values_checkins` |
| **Tutor de Idiomas** (cross-domain — FK p/ `journal_bullets`) | Agente Kurisu | `journal_tutor_analyses`, `journal_tutor_events`, `journal_tutor_guides`, `journal_tutor_skills` |
| **Conselho do Dia, revisão semanal e leitura emocional** (IA da Violet) | Agente Kurisu | `journal_counsel`, `journal_counsel_messages`, `journal_weekly_reviews`, `journal_emotion_analyses` |
| **Caderno da Kurisu** (notas Markdown, anexos e espelho Git) | `agents/kurisu/notes` | `kurisu_notes`, `kurisu_folders`, `kurisu_note_tags`, `kurisu_note_versions`, `kurisu_note_links`, `kurisu_note_refs`, `kurisu_meta`, `kurisu_note_entities`, `kurisu_entity_sync_log`, `kurisu_attachments`, `kurisu_git_state`, `kurisu_merges`, `kurisu_folder_prefs`, `kurisu_tag_prefs`, `kurisu_word_log`, `kurisu_undo`, `kurisu_undo_texts` |
| **RAG local da Kurisu** (índice pgvector, spec 085; exige extensão `vector` ≥ 0.8) | `agents/kurisu/rag_local` | `rag_chunks`, `rag_sync_runs`, `rag_query_log`, `rag_query_daily`, `rag_eval_runs` (schema em `agents/kurisu/rag_local/schema_pg.sql`; só hash da pergunta no log, retenção de 90 dias) |
| **Email** | Agente Lucy | `lucy_emails` |
| **Viagens** | Agente Yato | `trips`, `trip_items`, `mobility_dossiers`, `mobility_checks`, `trip_mobility_snapshots`, `mobility_apps`, `trip_checklist_items`, `trip_budget_items` |
| **Central de Avisos** | `notifications/` | `notifications`, `notification_prefs`, `newsletter_senders` |
| **Infraestrutura** (agendador de jobs) | `scheduler/` | `scheduler_runs` |
| **Webapp e App Android** (aparelhos, push, idempotência, chat) | `webapp/backend/` | `mobile_devices`, `device_handoffs`, `resume_points`, `desktop_login_codes`, `push_devices`, `idempotency_keys`, `quick_captures`, `inbox_items`, `hub_pins`, `app_chat_messages`, `app_chat_sessions` |

---

## 2. Diagrama de relacionamentos (ER)

O diagrama abaixo mostra as ligações entre as tabelas. Algumas ligações da Nami são **convenções de
código** (a coluna guarda o ID, mas não há `REFERENCES` declarado no banco) — estão anotadas como
"(lógica)". As demais são FKs declaradas de verdade no schema.

```mermaid
erDiagram
    %% ---------- Finanças (Nami) ----------
    accounts ||--o{ credit_cards : "account_id (FK)"
    accounts ||--o{ transactions : "account_id (lógica)"
    credit_cards ||--o{ transactions : "card_id (lógica)"
    subscriptions ||--o{ transactions : "subscription_id (lógica)"
    installment_groups ||--o{ transactions : "installment_group_id (lógica)"

    %% ---------- Livros (Frieren) ----------
    books ||--o{ reading_logs : "book_id (FK)"
    books ||--o{ book_shelves : "book_id (FK)"
    shelves ||--o{ book_shelves : "shelf_id (FK)"

    %% ---------- Tarefas / hábitos / experimentos / metas (Kaguya) ----------
    task_project_groups ||--o{ task_projects : "group_id (FK)"
    task_projects ||--o{ task_columns : "project_id (FK)"
    task_projects ||--o{ tasks : "project_id (FK)"
    task_columns ||--o{ tasks : "column_id (FK)"
    tasks ||--o{ tasks : "parent_id (subtarefa)"
    tasks ||--|| task_recurrences : "task_id (1:1)"
    tasks ||--o{ task_tag_links : "task_id (FK)"
    task_tags ||--o{ task_tag_links : "tag_id (FK)"
    habits ||--o{ habit_checkins : "habit_id (FK)"
    habits ||--o{ habit_schedules : "habit_id (FK)"
    tiny_experiments ||--o{ tiny_experiment_logs : "experiment_id (FK)"
    goals ||--o{ goal_milestones : "goal_id (FK)"
    goals ||--o{ goal_logs : "goal_id (FK)"
    goals ||--o{ goal_weeks : "goal_id (FK)"
    goals ||--o{ goal_reviews : "goal_id (FK)"
    goals ||--o{ tiny_experiments : "goal_id (FK)"
    goals ||--o{ tasks : "goal_id (FK)"
    goals ||--o{ habits : "goal_id (FK)"
    person_dates ||--|| birthday_sync_links : "person_date_id (1:1)"
    tasks ||--|| birthday_sync_links : "task_id (1:1)"

    %% ---------- Filmes (Akane) ----------
    movies ||--o{ diary_entries : "movie_id (FK)"
    movies ||--o{ movie_list_items : "movie_id (FK)"
    movie_lists ||--o{ movie_list_items : "list_id (FK)"
    movies ||--o{ movie_vault_items : "movie_id (FK)"
    movies ||--o{ movie_people : "movie_id (FK)"
    movies ||--|| movie_favorites : "movie_id (1:1)"

    %% ---------- Animes (Marin) ----------
    anime ||--o{ watch_logs : "anime_id (FK)"
    anime ||--o{ episodes : "anime_id (FK)"

    %% ---------- Séries de TV (Mai) ----------
    series ||--o{ seasons : "series_id (FK)"
    series ||--o{ series_episodes : "series_id (FK)"
    series ||--o{ series_watch_logs : "series_id (FK)"

    %% ---------- Pessoas (Komi) ----------
    people ||--o{ person_aliases : "person_id (FK)"
    people ||--o{ person_dates : "person_id (FK)"
    people ||--o{ person_links : "person_id (FK)"
    people ||--o{ person_notes : "person_id (FK)"
    people ||--o{ person_interactions : "person_id (FK)"
    people ||--o{ person_memory_summaries : "person_id (FK)"
    people ||--o{ person_relations : "person_a / person_b (FK)"
    people ||--o{ person_group_members : "person_id (FK)"
    person_groups ||--o{ person_group_members : "group_id (FK)"
    person_relation_kinds ||--o{ person_relations : "kind (FK)"

    %% ---------- Diário (Journal, webapp-only) ----------
    journal_types ||--o{ journal_pages : "type_id (FK)"
    journal_pages ||--o{ journal_bullets : "page_id (FK)"
    journal_bullets ||--o{ journal_mentions : "bullet_id (FK)"
    journal_pages ||--o{ journal_emotion_logs : "page_id (FK)"
    journal_emotions ||--o{ journal_emotion_logs : "emotion_id (FK)"
    journal_pages ||--o{ journal_letters : "page_id (FK)"
    journal_pages ||--o{ journal_unsaid : "page_id (FK)"

    %% ---------- Caderno da Kurisu (spec 080) ----------
    kurisu_notes ||--o{ kurisu_note_tags : "note_id (FK)"
    kurisu_notes ||--o{ kurisu_note_versions : "note_id (FK)"
    kurisu_notes ||--o{ kurisu_note_links : "source_id / target_id (FK)"
    kurisu_notes ||--o{ kurisu_note_refs : "note_id (FK)"
    kurisu_notes ||--o{ kurisu_note_entities : "note_id (FK)"
    kurisu_notes ||--o{ kurisu_entity_sync_log : "note_id (FK)"

    %% ---------- Viagens (Yato, spec 066) ----------
    trips ||--o{ trip_items : "trip_id (FK)"
    trips ||--o{ trip_checklist_items : "trip_id (FK)"
    trips ||--o{ trip_budget_items : "trip_id (FK)"
    trips ||--o{ trip_mobility_snapshots : "trip_id (FK)"
    mobility_dossiers ||--o{ mobility_checks : "dossier_id (FK)"
    mobility_dossiers ||--o{ trip_mobility_snapshots : "dossier_id (FK)"

    %% ---------- Lista de compras (Nami) e Central de Avisos ----------
    shopping_lists ||--o{ shopping_list_items : "list_id (lógica)"
    newsletter_senders ||--o{ notifications : "sender_id (lógica)"
```

> `||--o{` = um-para-muitos · `||--||` = um-para-um · tabelas de ligação N:N (muitos-para-muitos):
> `task_tag_links` (tasks ↔ task_tags), `book_shelves` (books ↔ shelves) e `movie_list_items`
> (movies ↔ movie_lists). `person_links` liga pessoas a itens de **qualquer** domínio sem FK de
> banco para o item (o `entity_id` é TEXT — a integridade fica na camada de aplicação).
> `task_filters`, `kanban_views`, `calendar_prefs` e `mal_sync_state` não aparecem no diagrama
> porque não têm relação com outras tabelas — são independentes.

---

## 3. Domínio Nami — Finanças

Fonte: `agents/nami/schema_pg.sql`. Todos os IDs aqui são `TEXT` (UUIDs gerados no código, não pelo
banco).

### `transactions`

O coração do domínio financeiro: todo gasto, receita ou transferência é uma linha aqui.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | Identificador único (UUID gerado no código). |
| `name` | TEXT | NÃO | — | Nome/descrição da transação. |
| `valor` | NUMERIC | NÃO | — | Valor em reais. Positivo em `Receita`/`Despesa`; em `Transferencia` **tem sinal**: negativo na origem, positivo no destino (spec 071). |
| `tipo` | TEXT | NÃO | — | `Receita` \| `Despesa` \| `Transferencia` (inicial maiúscula, como o código grava). |
| `categoria` | TEXT | NÃO | — | Categoria (ex.: Alimentacao, Lazer). Default lógico: `Inbox`. |
| `conta` | TEXT | NÃO | — | Nome da conta **ou** do cartão (campo *display* denormalizado, evita JOIN). |
| `account_id` | TEXT | SIM | — | FK lógica para `accounts.id`. Preenchido só em transação de **conta bancária**. |
| `card_id` | TEXT | SIM | — | FK lógica para `credit_cards.id`. Preenchido só em transação de **cartão**. |
| `data` | DATE | NÃO | — | Data da transação. |
| `notes` | TEXT | SIM | — | Anotações livres. |
| `subscription_id` | TEXT | SIM | — | Liga a uma assinatura (`subscriptions.id`), se a transação for a cobrança de uma. |
| `subscription_due` | DATE | SIM | — | Vencimento que este pagamento quita (spec 092). Pode ser do mês vizinho ao de `data`. NULL em lançamento antigo ou ligado à mão: aí vale `data`. |
| `installment_group_id` | TEXT | SIM | — | Liga a um grupo de parcelamento (`installment_groups.id`). |
| `loan_id` | TEXT | SIM | — | Liga a um empréstimo (`loans.id`) quando o lançamento é pagamento de parcela ou amortização extra (spec 092, US 10). |
| `loan_due` | DATE | SIM | — | Vencimento da parcela de empréstimo quitada; evita contar em dobro no plano do mês (spec 092). |
| `personal_loan_id` | TEXT | SIM | — | Liga a uma dívida com pessoa (`personal_loans.id`) quando paga com lançamento (spec 092). |
| `personal_loan_due` | DATE | SIM | — | Vencimento quitado da dívida com pessoa (spec 092). |
| `transfer_id` | TEXT | SIM | — | Liga as duas pontas de uma transferência ou pagamento de fatura (spec 043/071). As duas são criadas e apagadas juntas. Têm um lado só o ajuste de saldo (`source='ajuste_saldo'`) e, às vezes, o pagamento importado (`source='importacao_fatura'`). |
| `source` | TEXT | SIM | — | Origem do registro (ex.: "telegram"). |
| `created_at` | TIMESTAMPTZ | SIM | `NOW()` | Quando foi criada. |
| `updated_at` | TIMESTAMPTZ | SIM | `NOW()` | Última atualização. |
| `deleted` | BOOLEAN | SIM | `FALSE` | *Soft delete* — `TRUE` esconde a linha sem apagá-la. |

**Índices:** `idx_transactions_data` (data), `idx_transactions_categoria` (categoria),
`idx_transactions_conta` (conta), `idx_transactions_deleted` (deleted).

**Regra de ouro:** `account_id` e `card_id` são **mutuamente exclusivos** — nunca os dois ao mesmo
tempo. Conta bancária (débito, Pix, dinheiro) → `account_id` preenchido, `card_id` NULL. Cartão de
crédito (compra ou pagamento de fatura) → `card_id` preenchido, `account_id` NULL. A tabela
`transactions` é a **única fonte da verdade** para o saldo dos cartões (não existe tabela separada de
dívida de cartão).

**Transferência tem sinal (spec 071).** `tipo='Transferencia'` guarda `valor` negativo na ponta de origem (sai da conta) e positivo no
destino (entra na conta, ou abate a dívida do cartão, caso em que a ponta tem `card_id`). Não é receita nem despesa: os relatórios a
ignoram; o saldo da conta e a dívida do cartão a somam. **Pagar fatura é uma transferência conta → cartão** (antes era uma `Receita` no
cartão, o que inflava a renda e não debitava a conta). A dívida do cartão é acumulada: `Despesa − Receita(estorno) − Transferencia`,
até hoje. Renda é `Receita` em conta (`card_id IS NULL`). Migração dos dados antigos: `scripts/migrate_nami_signed_transfers.py`.

### `subscriptions`

Assinaturas recorrentes (Netflix, Spotify, etc.).

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | UUID. |
| `name` | TEXT | NÃO | — | Nome da assinatura. |
| `valor` | NUMERIC | NÃO | — | Valor por ciclo. |
| `ciclo` | TEXT | NÃO | — | `mensal` \| `anual` \| `trimestral`. |
| `next_billing` | DATE | SIM | — | Data da próxima cobrança. |
| `conta` | TEXT | SIM | — | Nome de exibição legado da conta/cartão usado para pagar. |
| `account_id` | TEXT | SIM | — | FK lógica para `accounts.id` — pagador real, se resolvido como conta bancária (spec 040). Mutuamente exclusivo com `card_id`. |
| `card_id` | TEXT | SIM | — | FK lógica para `credit_cards.id` — pagador real, se resolvido como cartão (spec 040). Mutuamente exclusivo com `account_id`. |
| `categoria` | TEXT | SIM | — | Categoria do gasto. |
| `status` | TEXT | SIM | `'ativa'` | `ativa` / pausada / cancelada. |
| `kind` | TEXT | SIM | `'assinatura'` | `assinatura` \| `conta_fixa` \| `renda` (spec 044/071). `renda` é entrada recorrente (salário): confirmar grava `Receita` e fica fora do custo fixo. Sem CHECK: não exigiu migração. |
| `auto_lancar` | BOOLEAN | SIM | `TRUE` | Lança sozinho no vencimento (padrão: só assinatura; conta fixa e renda pedem confirmação do valor — spec 044/048). |
| `next_billing_day` | INTEGER | SIM | — | Dia do mês da cobrança. É a âncora do vencimento: dia 31 volta ao 31 nos meses que têm (só existe em bancos que rodaram a migração do webapp). |
| `dia_util` | INTEGER | SIM | — | `5` = cai no quinto dia útil (1 a 15): a data é calculada em cada mês e vale no lugar de `next_billing_day`. NULL = dia fixo. |
| `notes` | TEXT | SIM | — | Anotações. |
| `created_at` | TIMESTAMPTZ | SIM | `NOW()` | Criação. |
| `updated_at` | TIMESTAMPTZ | SIM | `NOW()` | Atualização. |
| `deleted` | BOOLEAN | SIM | `FALSE` | *Soft delete*. |
| `last_notice_date` | DATE | SIM | — | Último dia em que o aviso de vencimento saiu; evita aviso duplicado se o job rodar de novo no mesmo dia (spec 044). |

**Índices:** `idx_subscriptions_status` (status).

### `installment_groups`

Cabeçalho de uma compra parcelada. As parcelas em si são linhas em `transactions` ligadas por
`installment_group_id`.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | UUID do grupo. |
| `name` | TEXT | NÃO | — | Nome da compra. |
| `total_valor` | NUMERIC | NÃO | — | Valor total (soma das parcelas). |
| `num_parcelas` | INTEGER | NÃO | — | Quantidade de parcelas. |
| `valor_parcela` | NUMERIC | NÃO | — | Valor de cada parcela. |
| `conta` | TEXT | SIM | — | Nome de exibição da origem (conta ou cartão). |
| `account_id` | TEXT | SIM | — | FK lógica para `accounts.id` — origem real, se conta bancária (spec 041). Mutuamente exclusivo com `card_id`. |
| `card_id` | TEXT | SIM | — | FK lógica para `credit_cards.id` — origem real, se cartão de crédito (spec 041). Mutuamente exclusivo com `account_id`. |
| `categoria` | TEXT | SIM | — | Categoria. |
| `first_due` | DATE | SIM | — | Vencimento da 1ª parcela. |
| `notes` | TEXT | SIM | — | Anotações. |
| `created_at` | TIMESTAMPTZ | SIM | `NOW()` | Criação. |
| `deleted` | BOOLEAN | SIM | `FALSE` | *Soft delete*. |

### `accounts`

Contas financeiras — a fonte canônica de "onde está o dinheiro". **Cartões de crédito NÃO são contas**
(ficam em `credit_cards`).

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | UUID da conta. |
| `name` | TEXT | NÃO | — | Nome da conta. |
| `institution` | TEXT | SIM | — | Banco/instituição. |
| `type` | TEXT | SIM | — | `corrente` \| `poupança` \| `dinheiro` \| `investimento`. |
| `balance_inicial` | NUMERIC | SIM | `0` | Saldo na data de início do rastreamento (base do cálculo de saldo atual). |
| `data_inicio` | DATE | SIM | — | A partir de quando o saldo é rastreado. |
| `status` | TEXT | SIM | `'ativa'` | `ativa` / encerrada. |
| `notes` | TEXT | SIM | — | Anotações. |
| `created_at` | TIMESTAMPTZ | SIM | `NOW()` | Criação. |
| `updated_at` | TIMESTAMPTZ | SIM | `NOW()` | Atualização. |

> Saldo atual = `balance_inicial` + receitas − despesas (calculado a partir de `transactions`).

### `credit_cards`

Cartões de crédito. Cada cartão é vinculado a uma conta (a conta de onde a fatura é paga).

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | UUID do cartão. |
| `name` | TEXT | NÃO | — | Nome do cartão. |
| `account_id` | TEXT | SIM | — | **FK declarada** → `accounts(id)`. Conta que paga a fatura. |
| `limite` | NUMERIC | SIM | — | Limite de crédito. |
| `taxa_juros_mensal` | NUMERIC | SIM | — | Juros mensal (para simulações de dívida). |
| `closing_day` | INTEGER | SIM | — | Dia de fechamento da fatura. |
| `due_day` | INTEGER | SIM | — | Dia de vencimento da fatura. |
| `last4` | VARCHAR(4) | SIM | — | Final do cartão ("1234"): liga a notificação do banco ao cartão (spec 092). |
| `status` | TEXT | SIM | `'ativo'` | `ativo` / inativo. |
| `notes` | TEXT | SIM | — | Anotações. |
| `created_at` | TIMESTAMPTZ | SIM | `NOW()` | Criação. |
| `updated_at` | TIMESTAMPTZ | SIM | `NOW()` | Atualização. |

**FKs:** `account_id → accounts(id)`.

### `loans`

Empréstimos e financiamentos, com suporte a dois sistemas de amortização (PRICE = parcela fixa;
SAC = amortização fixa, juros decrescem).

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | UUID. |
| `name` | TEXT | NÃO | — | Nome do empréstimo. |
| `tipo` | TEXT | SIM | — | Tipo (ex.: veiculo, pessoal, imovel). |
| `sistema_amortizacao` | TEXT | SIM | — | `PRICE` \| `SAC`. |
| `valor_original` | NUMERIC | SIM | — | Valor contratado. |
| `taxa_juros_mensal` | NUMERIC | SIM | — | Juros mensal. |
| `num_parcelas_total` | INTEGER | SIM | — | Total de parcelas. |
| `parcelas_pagas` | INTEGER | SIM | `0` | Quantas já foram pagas (avança em cada pagamento). |
| `valor_parcela` | NUMERIC | SIM | — | Valor da parcela (em PRICE; em SAC é a inicial). |
| `amortizacao_extra` | NUMERIC | NÃO | `0` | Soma de amortizações extraordinárias pagas pelo plano de dívidas; abatida do saldo devedor (spec 092). |
| `primeiro_vencimento` | DATE | SIM | — | Vencimento da 1ª parcela. |
| `conta` | TEXT | SIM | — | Conta de pagamento. |
| `desconto_folha` | BOOLEAN | SIM | `FALSE` | Se é descontado direto na folha de pagamento. |
| `status` | TEXT | SIM | `'ativo'` | `ativo` / quitado. |
| `notes` | TEXT | SIM | — | Anotações. |
| `created_at` | TIMESTAMPTZ | SIM | `NOW()` | Criação. |
| `updated_at` | TIMESTAMPTZ | SIM | `NOW()` | Atualização. |
| `deleted` | BOOLEAN | SIM | `FALSE` | *Soft delete*. |

### `budgets`

Orçamento mensal por categoria.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | UUID. |
| `month` | TEXT | NÃO | — | Mês no formato `YYYY-MM`. |
| `categoria` | TEXT | NÃO | — | Categoria orçada. |
| `limite` | NUMERIC | NÃO | — | Limite de gasto no mês. |
| `created_at` | TIMESTAMPTZ | SIM | `NOW()` | Criação. |
| `updated_at` | TIMESTAMPTZ | SIM | `NOW()` | Atualização. |

**Constraints:** `UNIQUE(month, categoria)` — cada categoria tem no máximo um orçamento por mês.

### `shopping_lists` *(spec 045)*

Listas de compras nomeadas (Mercado, Farmácia…); ao finalizar uma compra (`finish_shopping`), a lista é arquivada com `transaction_id` e uma nova ativa nasce herdando os itens não marcados.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | UUID. |
| `name` | TEXT | NÃO | — | Nome da lista. |
| `status` | TEXT | SIM | `'ativa'` | `ativa` \| `arquivada`. |
| `transaction_id` | TEXT | SIM | — | ID lógico da transação criada na finalização. |
| `created_at` / `updated_at` | TIMESTAMPTZ | SIM | `NOW()` | Criação / atualização. |

**Índices:** `idx_shopping_lists_status` em `(status)`.

### `shopping_list_items` *(spec 045)*

Itens dentro de uma lista de compras.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | UUID. |
| `list_id` | TEXT | NÃO | — | ID lógico de `shopping_lists(id)`. |
| `name` | TEXT | NÃO | — | Nome do item. |
| `quantidade` / `unidade` | TEXT | SIM | — | Quantidade e unidade em texto livre. |
| `preco_estimado` | NUMERIC | SIM | — | Estimativa de preço. |
| `checked` | BOOLEAN | SIM | `FALSE` | Marcado no carrinho. |
| `ordem` | INTEGER | SIM | `0` | Posição na lista. |
| `created_at` / `updated_at` | TIMESTAMPTZ | SIM | `NOW()` | Criação / atualização. |

**Índices:** `idx_shopping_list_items_list_id` em `(list_id)`.

### `personal_loans` *(specs 046 e 092 — agora também em `agents/nami/schema_pg.sql`)*

Empréstimos pessoa-a-pessoa (emprestei / peguei emprestado), separados da tabela `loans` (PRICE/SAC).

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | UUID. |
| `direction` | TEXT | NÃO | — | `lent` \| `borrowed` (CHECK). |
| `person_name` | TEXT | NÃO | — | Nome da pessoa. |
| `total_amount` | NUMERIC(12,2) | NÃO | — | Valor total. |
| `installments` | INTEGER | NÃO | `1` | Total de parcelas. |
| `paid_installments` | INTEGER | NÃO | `0` | Parcelas pagas. |
| `next_due_day` | INTEGER | SIM | — | Dia do vencimento (CHECK `1..28`). |
| `due_date` | DATE | SIM | — | Data opcional de vencimento (1ª parcela ou pagamento único — FR-055). |
| `monthly_amount` | NUMERIC(12,2) | SIM | — | Valor mensal opcional combinado (FR-055). |
| `paid_amount` | NUMERIC(12,2) | NÃO | `0` | Valor total já pago (spec 092). |
| `status` | TEXT | NÃO | `'ativo'` | `ativo` \| `quitado` \| `resolvido` (perdoada/paga por fora sem lançar gasto). |
| `account_id` | TEXT | SIM | — | Conta opcional quando paga lançando despesa. |
| `note` | TEXT | SIM | — | Observação. |
| `created_at` | TIMESTAMPTZ | NÃO | `NOW()` | Criação. |
| `deleted` | BOOLEAN | NÃO | `FALSE` | *Soft delete*. |

> **Nota sobre `financings`:** criada originalmente em `scripts/migrate_nami_webapp.py` e unificada dentro de `loans` na spec 046 (`scripts/migrate_financings_to_loans.py`, coluna `financing_source_id`); a tabela antiga fica preservada apenas como backup histórico.

### `nami_inbox` *(spec 092)*

Caixa "Pra conferir": movimentação que chegou de fora (hoje, notificação do Nubank) e espera o "Tá certo" do dono.
Nada daqui conta como lançamento até ser aceito. As quatro tabelas da spec 092 são criadas pelo `schema_pg.sql` e, num
banco antigo, por `agents/nami/schema.py` (`ensure_schema`) no primeiro uso.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | UUID. |
| `kind` | TEXT | NÃO | — | `gasto` \| `entrada` \| `estorno` \| `nao_entendi` (CHECK). |
| `source` | TEXT | NÃO | `'banco'` | De onde veio. |
| `app_package` | TEXT | SIM | — | Pacote do app que notificou. |
| `raw_title` / `raw_text` | TEXT | SIM | — | Texto original, cortado em 200 / 1000 caracteres. É dado, nunca instrução; não vai para o log. |
| `fingerprint` | TEXT | NÃO | — | Hash de app + título + texto: o mesmo aviso não entra de novo (mesma hora do celular; sem ela, até 2 minutos). |
| `valor` | NUMERIC | SIM | — | Valor **total** (também quando é parcelada). |
| `merchant` | TEXT | SIM | — | Nome mostrado; o dono pode corrigir. |
| `merchant_norm` | TEXT | SIM | — | Nome como o banco manda, sem acento: chave de `nami_merchant_rules`. |
| `forma` | TEXT | SIM | — | `credito` \| `debito` \| `pix` \| `boleto`. |
| `installments` | INTEGER | NÃO | `1` | Número de parcelas. |
| `card_last4` | TEXT | SIM | — | Final do cartão citado no aviso. |
| `occurred_at` | TIMESTAMPTZ | NÃO | — | Hora da compra. |
| `has_quando` | BOOLEAN | NÃO | `FALSE` | A hora veio do celular (e não da chegada). |
| `parcela_inicial` | INTEGER | NÃO | `1` | Parcela em que a Nami conheceu a compra; `data` é o dia dela. 4 = a fatura trouxe "4 de 6". |
| `data` | DATE | NÃO | — | Dia da compra em `America/Sao_Paulo`. |
| `categoria` | TEXT | NÃO | `'Inbox'` | Categoria sugerida ou escolhida. |
| `categoria_origem` | TEXT | NÃO | `'nenhuma'` | `regra` \| `parecido` \| `lista` \| `nenhuma`. |
| `account_id` / `card_id` | TEXT | SIM | — | FK lógica para a origem. Nunca os dois. |
| `status` | TEXT | NÃO | `'pending'` | `pending` \| `accepted` \| `ignored` (CHECK). |
| `transaction_id` | TEXT | SIM | — | Lançamento criado (a 1ª parcela, se parcelada). |
| `installment_group_id` | TEXT | SIM | — | Grupo criado, se parcelada. |
| `resolved_at` | TIMESTAMPTZ | SIM | — | Quando foi aceita ou ignorada. |
| `action_seq` | INTEGER | NÃO | `0` | Número da última ação, usado no recibo de Desfazer. Nunca volta. |
| `burst_notified` | BOOLEAN | NÃO | `FALSE` | Na primeira compra de uma sequência: o resumo "Chegaram mais compras" já saiu no celular. |
| `created_at` | TIMESTAMPTZ | NÃO | `clock_timestamp()` | Chegada. |

"Parece repetido" e "parece conta cadastrada" **não** são colunas: são calculados na leitura (`agents/nami/pareamento.py`).

**Índices:** `(status, occurred_at)`, `(fingerprint)`, `(merchant_norm)` nas aceitas e `(transaction_id)`.

### `nami_merchant_rules` *(spec 092)*

O que o dono já ensinou sobre cada loja. É **recalculada** das pendências aceitas a cada aceite ou desfazer; não editar à mão.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `merchant_norm` | TEXT | PK | — | Nome da loja, sem acento. |
| `categoria` | TEXT | SIM | — | Categoria mais recente. |
| `account_id` / `card_id` | TEXT | SIM | — | Origem mais recente. |
| `confirmations` | INTEGER | NÃO | `1` | Quantas pendências aceitas. |
| `updated_at` | TIMESTAMPTZ | NÃO | — | Último aceite. |

### `nami_settings` *(spec 092)*

Preferências da Nami: sempre uma linha só (`id = 1`).

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SMALLINT | PK | `1` | CHECK `id = 1`. |
| `tracking_since` | DATE | SIM | — | Começo ou último "Recomeçar de hoje". |
| `setup_done` | BOOLEAN | NÃO | `FALSE` | O começo em 3 passos foi concluído. |
| `setup_skipped` | BOOLEAN | NÃO | `FALSE` | O dono tocou em "Pular por agora". |
| `tour_visto` | BOOLEAN | NÃO | `FALSE` | O passeio do guia (ou o convite) já apareceu. |
| `dicas_pausadas` | BOOLEAN | NÃO | `FALSE` | Leitura semanal da base pausada pelo dono. |
| `review_on` / `review_dow` / `review_time` / `review_changed_at` | — | — | ligado, domingo, 19h | Aviso da semana: se está ligado, dia (0 = segunda), hora e última mudança. |

### `nami_undo` *(spec 092)*

Memória do Desfazer do começo, do pular, do recomeço, do "Paguei" e das ações de Minhas dívidas.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `token` | TEXT | PK | — | Token do Desfazer; no "Paguei" de assinatura, é o `transactions.id`. |
| `seq` | BIGSERIAL | NÃO | — | Ordem das ações: permite desfazer em qualquer ordem. |
| `action` | TEXT | NÃO | — | `setup` \| `skip` \| `restart` \| `pay` \| `installment_refund` \| `loan_pay` \| `debt_plan` \| `debt_month_mode` \| `debt_pay_card` \| `debt_pay_loan_extra` \| `personal_loan_pay` \| `personal_loan_resolve` \| `invoice_plan`. |
| `payload` | JSONB | NÃO | — | Estado anterior/criado para desfazer de forma idempotente. |
| `created_at` | TIMESTAMPTZ | NÃO | `clock_timestamp()` | Quando aconteceu. |
| `undone_at` | TIMESTAMPTZ | SIM | — | Quando foi desfeita. |

### `card_invoice_plans` *(spec 092, FR-054)*

Registro de parcelamento de fatura de cartão de crédito.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | UUID do parcelamento. |
| `card_id` | TEXT | NÃO | — | Cartão (`credit_cards.id`). |
| `invoice_id` | TEXT | NÃO | — | Fatura parcelada (`AAAA-MM`). |
| `valor_fatura` | NUMERIC | NÃO | — | Restante da fatura na hora do parcelamento. |
| `num_parcelas` | INTEGER | NÃO | — | Quantidade de parcelas. |
| `valor_parcela` | NUMERIC | NÃO | — | Valor de cada parcela. |
| `total_parcelado` | NUMERIC | NÃO | — | Total das parcelas (`num_parcelas × valor_parcela`). |
| `taxa_juros_mensal` | NUMERIC | SIM | — | Taxa mensal informada (opcional). |
| `first_due` | DATE | NÃO | — | Data da 1ª parcela. |
| `settlement_tx_id` | TEXT | NÃO | — | Lançamento `Transferencia` interno no cartão que zera a fatura atrasada sem debitar conta. |
| `installment_group_id` | TEXT | NÃO | — | Grupo em `installment_groups` com as parcelas futuras no cartão. |
| `status` | TEXT | NÃO | `'ativo'` | `ativo` \| `desfeito` (CHECK). |
| `created_at` | TIMESTAMPTZ | NÃO | `clock_timestamp()` | Criação. |

**Índices:** `idx_card_invoice_plans_card` em `(card_id, invoice_id)`.

### `nami_debt_plan` *(spec 092, US 10)*

Plano de quitação de dívidas ativo: sempre uma linha só (`id = 1`).

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SMALLINT | PK | `1` | CHECK `id = 1`. |
| `ativo` | BOOLEAN | NÃO | `FALSE` | Se há um plano salvo e ativo. |
| `ordem` | TEXT | NÃO | `'mais_cara'` | `mais_cara` \| `menor_primeiro` (CHECK). |
| `ritmo` | TEXT | NÃO | `'equilibrado'` | `leve` \| `equilibrado` \| `rapido` \| `personalizado` (CHECK). |
| `extra_mensal` | NUMERIC | NÃO | `0` | Valor extra mensal combinado além das parcelas obrigatórias. |
| `folga_mensal` | NUMERIC | SIM | — | Folga fixa em reais; NULL usa o padrão (10% da renda). |
| `gasto_dia_a_dia` | NUMERIC | SIM | — | Gasto mensal do dia a dia informado quando não há histórico. |
| `divida_inicial_total` | NUMERIC | NÃO | `0` | Total devido no início do plano (calcula quanto já diminuiu — FR-073). |
| `cartoes_congelados` | JSONB | NÃO | `'{}'` | Corte por cartão, nunca um saldo (`{card_id: {name, taxa_juros_mensal, congelado_data, congelado_em}}` — FR-071). A dívida antiga é recalculada dos lançamentos vivos (`agents/nami/card_ledger.py`). |
| `origem_perguntada` | BOOLEAN | NÃO | `FALSE` | Se a pergunta única da FR-074 já foi feita. |
| `origem_nota` | TEXT | SIM | — | Anotação opcional sobre o que levou à dívida. |
| `started_at` | DATE | SIM | — | Dia de início do plano (America/Sao_Paulo). |
| `updated_at` | TIMESTAMPTZ | NÃO | `clock_timestamp()` | Última alteração. |

### `nami_debt_plan_months` *(spec 092, US 10)*

Situação mensal do plano de dívidas: modo "Este mês só o mínimo" e pagamentos da parte do mês.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `month` | TEXT | PK | — | Mês `AAAA-MM`. |
| `modo` | TEXT | NÃO | `'normal'` | `normal` \| `minimo` (CHECK). |
| `pagamentos` | JSONB | NÃO | `'[]'` | Só pagamentos a pessoas, com ou sem despesa. Pagamento de cartão e extra de empréstimo ficam em `transactions` (`source='plano_dividas'`). |
| `updated_at` | TIMESTAMPTZ | NÃO | `clock_timestamp()` | Última alteração. |

### `nami_goals` *(spec 092, US 5)*

Metas de juntar, comprar e quitar dívida. O que já foi guardado sai sempre da soma de `nami_goal_entries`.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | — |
| `seq` | BIGSERIAL | NÃO | — | Ordem de criação (desempata metas com a mesma data). |
| `tipo` | TEXT | NÃO | — | CHECK `tipo IN ('juntar', 'comprar', 'divida')`. |
| `name` | TEXT | NÃO | — | — |
| `icon` | TEXT | NÃO | `'goal'` | — |
| `valor` | NUMERIC(12, 2) | NÃO | — | Na dívida: quanto se devia ao criar a meta. CHECK `valor > 0`. |
| `data_alvo` | DATE | SIM | — | Com data, ela manda no valor da semana. |
| `valor_semanal` | NUMERIC(12, 2) | SIM | — | Só vale sem data; NULL = separa quando der. |
| `parcelas` | INTEGER | SIM | — | Compra: em quantas vezes a loja divide (para comparar). |
| `valor_parcela` | NUMERIC(12, 2) | SIM | — | — |
| `divida_tipo` | TEXT | SIM | — | CHECK `divida_tipo IN ('cartao', 'emprestimo', 'pessoa')`. |
| `divida_id` | TEXT | SIM | — | — |
| `divida_corte` | JSONB | SIM | — | Cartão: dia e momento do corte, no formato de `cartoes_congelados`. |
| `trip_id` | TEXT | SIM | — | Viagem da Yato que deu origem à meta. |
| `archived_at` | TIMESTAMPTZ | SIM | — | — |
| `celebrated_at` | TIMESTAMPTZ | SIM | — | A comemoração aparece uma vez só. |
| `deleted` | BOOLEAN | NÃO | `FALSE` | Criação desfeita. |
| `request_id` | TEXT | SIM | — | Toque duplo ou reenvio não cria duas. Único. |
| `created_at` | TIMESTAMPTZ | NÃO | `clock_timestamp()` | — |

**Índices:** `idx_nami_goals_trip` em `(trip_id)`; `idx_nami_goals_divida` em `(divida_tipo, divida_id)`.

### `nami_goal_entries` *(spec 092, US 5)*

Dinheiro separado, devolvido ou usado numa compra. Separar e devolver não existem em `transactions`.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | — |
| `goal_id` | TEXT | NÃO | — | — |
| `tipo` | TEXT | NÃO | — | CHECK `tipo IN ('separar', 'devolver', 'usar')`. |
| `valor` | NUMERIC(12, 2) | NÃO | — | — |
| `data` | DATE | NÃO | — | — |
| `transaction_id` | TEXT | SIM | — | O gasto do "Usei o dinheiro da meta". |
| `deleted` | BOOLEAN | NÃO | `FALSE` | — |
| `request_id` | TEXT | SIM | — | Único. |
| `created_at` | TIMESTAMPTZ | NÃO | `clock_timestamp()` | — |

**Índices:** `idx_nami_goal_entries_goal` em `(goal_id, data)`.

### `nami_instructions` *(spec 092, US 12)*

Instruções de conversa e gastos protegidos. Folga, ritmo, ordem e gasto do dia a dia ficam só em `nami_debt_plan`.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | — |
| `tipo` | TEXT | NÃO | — | CHECK `tipo IN ('conversa', 'gasto_protegido')`. |
| `texto` | TEXT | NÃO | — | A instrução, ou o nome do gasto protegido. |
| `valor` | NUMERIC(14, 2) | SIM | — | Gasto protegido: quanto por mês (opcional). CHECK `valor IS NULL OR valor > 0`. |
| `ativa` | BOOLEAN | NÃO | `TRUE` | — |
| `created_at` | TIMESTAMPTZ | NÃO | `clock_timestamp()` | — |
| `updated_at` | TIMESTAMPTZ | NÃO | `clock_timestamp()` | — |

### `nami_tip_sources` *(spec 092, US 13)*

Notas da Kurisu já entregues ao Hermes, e em que versão.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `source_ref` | TEXT | PK | — | Identidade da nota no índice da Kurisu ('note:<id>'). |
| `versao` | TEXT | NÃO | — | Resumo do conteúdo da nota quando foi entregue. |
| `fonte` | TEXT | NÃO | — | Título para mostrar. |
| `lote` | TEXT | NÃO | — | Qual preparo entregou: o salvar só aceita o mesmo lote. |
| `lida` | BOOLEAN | NÃO | `FALSE` | — |
| `prepared_at` | TIMESTAMPTZ | NÃO | `clock_timestamp()` | — |

### `nami_tips` *(spec 092, US 13)*

Dicas da base, no máximo uma por nota. A removida pelo dono não volta.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | — |
| `source_ref` | TEXT | NÃO | — | Único. |
| `versao` | TEXT | NÃO | — | — |
| `fonte` | TEXT | NÃO | — | — |
| `texto` | TEXT | NÃO | — | — |
| `situacao` | TEXT | NÃO | `''` | Quando a dica ajuda ("mês apertado"). |
| `status` | TEXT | NÃO | `'ativa'` | CHECK `status IN ('ativa', 'removida')`. |
| `created_at` | TIMESTAMPTZ | NÃO | `clock_timestamp()` | — |
| `updated_at` | TIMESTAMPTZ | NÃO | `clock_timestamp()` | — |

### `nami_tip_suggestions` *(spec 092, US 13)*

Sugestão da semana, no máximo uma.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | — |
| `semana` | DATE | NÃO | — | Único. |
| `source_ref` | TEXT | NÃO | — | — |
| `fonte` | TEXT | NÃO | — | — |
| `motivo` | TEXT | NÃO | — | O texto da dica que levou à sugestão. |
| `regra` | TEXT | NÃO | — | CHECK `regra IN ('folga', 'ritmo', 'ordem')`. |
| `valor` | TEXT | NÃO | — | — |
| `status` | TEXT | NÃO | `'aberta'` | CHECK `status IN ('aberta', 'aplicada', 'dispensada')`. |
| `created_at` | TIMESTAMPTZ | NÃO | `clock_timestamp()` | — |

### `nami_comprovantes` *(spec 092, US 2 e 9)*

Cada aviso, e-mail ou linha de arquivo já lido e o gasto a que se refere. Impede a mesma fonte de entrar duas vezes.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | — |
| `source` | TEXT | NÃO | — | Banco \| email \| import. |
| `ref` | TEXT | NÃO | — | Id do e-mail ou impressão digital da linha do arquivo. |
| `inbox_id` | TEXT | SIM | — | Pendência a que se refere (ou que nasceu dele). |
| `transaction_id` | TEXT | SIM | — | Ou lançamento digitado a que se refere. |
| `criou` | BOOLEAN | NÃO | `FALSE` | Foi ele que criou a pendência. |
| `batch_id` | TEXT | SIM | — | Importação de que faz parte. |
| `outro` | TEXT | SIM | — | Quando não é gasto: "conta:<recorrência>" ou "boleto:<id>". |
| `parcela` | INTEGER | SIM | — | A linha era "Loja 3/12": qual parcela da compra ela comprova. |
| `data` | DATE | SIM | — | — |
| `valor` | NUMERIC | SIM | — | — |
| `merchant` | TEXT | SIM | — | — |
| `created_at` | TIMESTAMPTZ | NÃO | `clock_timestamp()` | — |

**Índices:** `idx_nami_comprovantes_inbox` em `(inbox_id)`; `idx_nami_comprovantes_tx` em `(transaction_id)`; `idx_nami_comprovantes_batch` em `(batch_id)`.

### `nami_valores_esperados` *(spec 092, US 2)*

Valor de uma conta fixa só naquele mês (a conta que chegou). O cadastrado não muda.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `subscription_id` | TEXT | PK | — | — |
| `mes` | DATE | PK | — | Primeiro dia do mês do vencimento. |
| `valor` | NUMERIC | NÃO | — | CHECK `valor > 0`. |
| `origem` | TEXT | SIM | — | De onde veio: "email:<id>" ou "boleto:<id>". |
| `updated_at` | TIMESTAMPTZ | NÃO | `clock_timestamp()` | — |

### `nami_boletos` *(spec 092, US 11)*

Boletos do e-mail. O PDF fica aqui; só vai ao Drive com o toque do dono e se não for de saúde nem dúvida.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | — |
| `chave` | TEXT | NÃO | — | Linha digitável ou resumo do PDF: o mesmo boleto reenviado não repete. Único. |
| `email_ref` | TEXT | SIM | — | — |
| `cobrador` | TEXT | SIM | — | — |
| `valor` | NUMERIC | SIM | — | — |
| `vencimento` | DATE | SIM | — | — |
| `linha` | TEXT | SIM | — | Linha digitável, só dígitos e já conferida. |
| `saude` | TEXT | NÃO | `'duvida'` | Dúvida vale como saúde. CHECK `saude IN ('sim', 'nao', 'duvida')`. |
| `saude_dono` | BOOLEAN | NÃO | `FALSE` | Foi o dono quem respondeu; só isso libera um nome desconhecido. |
| `suspeita` | BOOLEAN | NÃO | `TRUE` | O texto do boleto sugere saúde, ou não deu para ler. |
| `subscription_id` | TEXT | SIM | — | Conta fixa que ele paga. |
| `status` | TEXT | NÃO | `'pending'` | CHECK `status IN ('pending', 'accepted', 'ignored')`. |
| `pdf` | BYTEA | SIM | — | — |
| `pdf_nome` | TEXT | SIM | — | — |
| `drive_status` | TEXT | NÃO | `'nao_enviado'` | Nao_enviado \| desligado \| saude \| enviado \| falhou \| sem_pdf. |
| `drive_file_id` | TEXT | SIM | — | — |
| `drive_link` | TEXT | SIM | — | — |
| `task_id` | BIGINT | SIM | — | Lembrete na Kaguya. |
| `task_nossa` | BOOLEAN | NÃO | `FALSE` | O lembrete foi criado aqui (o Desfazer pode apagar). |
| `pago_por` | TEXT | SIM | — | Pendência do banco que pagou o boleto e fechou o lembrete. |
| `valor_antes` | JSONB | SIM | — | Valor esperado da conta antes do aceite, para o Desfazer. |
| `action_seq` | INTEGER | NÃO | `0` | — |
| `resolved_at` | TIMESTAMPTZ | SIM | — | — |
| `created_at` | TIMESTAMPTZ | NÃO | `clock_timestamp()` | — |

**Índices:** `idx_nami_boletos_status` em `(status, vencimento)`.

### `nami_notice_log` *(spec 092, US 7)*

Reserva de cada aviso, para dois agendadores ou uma queda não repetirem.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `key` | TEXT | PK | — | 'semana:<dia>T<hora>', 'vence:<tipo>:<id>:<vencimento>:<1\|2\|resposta>', 'lancado:<id>'…. |
| `form` | TEXT | NÃO | `'push'` | 'push' (pergunta com botões), 'resumo' (linha do resumo), 'semana', 'resposta'. |
| `day` | DATE | NÃO | — | Dia em São Paulo: é por ele que se conta o limite de perguntas do dia. |
| `status` | TEXT | NÃO | `'sending'` | CHECK `status IN ('sending', 'sent', 'none', 'failed')`. |
| `attempts` | INTEGER | NÃO | `1` | — |
| `claimed_at` | TIMESTAMPTZ | NÃO | `clock_timestamp()` | — |

### `nami_bank_arrivals` *(spec 092, US 1)*

Por onde cada pendência do banco chegou (MacroDroid ou leitor do app). Impede a compra de entrar duas vezes.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `inbox_id` | TEXT | PK | — | — |
| `canal` | TEXT | PK | — | CHECK `canal IN ('hook', 'app')`. |
| `event_id` | TEXT | SIM | — | Número próprio que o app dá a cada notificação. |
| `arrived_at` | TIMESTAMPTZ | NÃO | `clock_timestamp()` | — |

**Índices:** `idx_nami_bank_arrivals_event` em `(event_id)`.

---

## 4. Domínio Frieren — Livros

Fonte: `agents/frieren/schema_pg.sql`. IDs de `books`/`reading_logs` são `TEXT` (UUID do código);
`shelves` usa `UUID` gerado pelo banco (`gen_random_uuid()`).

### `books`

Catálogo pessoal de livros com estado de leitura.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | UUID da entrada. |
| `google_books_id` | TEXT | SIM | — | ID na Google Books API (para capa e metadados). |
| `title` | TEXT | NÃO | — | Título. |
| `author` | TEXT | SIM | — | Autor(es), separados por vírgula. |
| `total_pages` | INTEGER | SIM | — | **Total NA UNIDADE do livro** (`progress_unit`): páginas, capítulos ou volumes. O nome é histórico — não foi renomeado para não quebrar hub, calendário e estatísticas. |
| `format` | TEXT | NÃO | `'fisico'` | `fisico` \| `ebook` \| `audiobook` \| `quadrinho` (mangá/HQ). CHECK `books_format_check`. Sugere a unidade ao cadastrar. |
| `progress_unit` | TEXT | NÃO | `'pages'` | Unidade em que o progresso é contado: `pages` \| `chapters` \| `volumes`. CHECK `books_progress_unit_check`. Com sessões em `reading_logs`, só muda com confirmação explícita (modal Editar livro). |
| `first_unit` | INTEGER | NÃO | `1` | Número da primeira unidade do livro (capítulo/volume inicial), para mangás de numeração contínua entre volumes (Vol. 2 do cap. 24 ao 36 ⇒ `first_unit = 24`, `total_pages = 36`). A posição base é `first_unit - 1`; a quantidade é `total_pages - first_unit + 1`. Sempre 1 em livros em páginas. CHECK `books_first_unit_check` (`>= 1`). |
| `mal_manga_id` | INTEGER | SIM | — | Id da **série** no MyAnimeList quando o livro está sincronizado com a lista de mangás de lá. Índice único parcial `idx_books_mal_manga` (um mangá do MAL = no máximo um livro). Livros de volume avulso (`first_unit > 1`) ficam sem vínculo. |
| `mal_updated_at` | TIMESTAMPTZ | SIM | — | `list_status.updated_at` do MAL na última leitura (o pull sempre grava). |
| `local_updated_at` | TIMESTAMPTZ | SIM | — | Última mudança **local** (leitura, status, nota, exclusão de sessão). Só as tools gravam; o pull nunca. Junto com `mal_updated_at`, decide quem vence um conflito de status/nota. |
| `isbn` | TEXT | SIM | — | ISBN-13 (preferido) ou ISBN-10. |
| `cover_url` | TEXT | SIM | — | URL da capa. |
| `description` | TEXT | SIM | — | Sinopse. |
| `genre` | TEXT | SIM | — | Gênero/categorias. |
| `language` | TEXT | SIM | — | Código do idioma (ex.: "pt", "en"). |
| `published_year` | INTEGER | SIM | — | Ano de publicação. |
| `status` | TEXT | SIM | `'quero_ler'` | `lendo` \| `lido` \| `quero_ler` \| `estante` \| `wishlist` \| `pausado` \| `abandonado`. |
| `date_started` | DATE | SIM | — | Início da leitura. |
| `date_finished` | DATE | SIM | — | Conclusão. |
| `rating` | NUMERIC | SIM | — | Avaliação pessoal (1.0 a 5.0). |
| `notes` | TEXT | SIM | — | Anotações/resenha. |
| `store_url` | TEXT | SIM | — | URL do anúncio na loja (Amazon, Estante Virtual). |
| `price` | NUMERIC | SIM | — | Preço visto na loja (útil para *wishlist*). |
| `source` | TEXT | SIM | — | Origem (ex.: "telegram"). |
| `created_at` | TIMESTAMPTZ | SIM | `NOW()` | Criação. |
| `updated_at` | TIMESTAMPTZ | SIM | `NOW()` | Atualização. |
| `deleted` | BOOLEAN | SIM | `FALSE` | *Soft delete*. |
| `is_rereading` | BOOLEAN | NÃO | `FALSE` | Está relendo (o status segue `lido`). |
| `reread_count` | INTEGER | NÃO | `0` | Quantas releituras já concluiu. |
| `current_cycle` | INTEGER | NÃO | `1` | Rodada ativa; `current_page` deriva dos logs dessa rodada. |
| `reread_dates` | DATE[] | NÃO | `'{}'` | Datas em que terminou cada releitura. |

**Índices:** `idx_books_status` (status), `idx_books_deleted` (deleted), `idx_books_created_at` (created_at).

### `reading_logs`

Sessões de leitura — registro **imutável** (só inserido, nunca atualizado). Cada linha é "quanto li
naquele dia".

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | UUID do log. |
| `book_id` | TEXT | SIM | — | **FK declarada** → `books(id)`. |
| `book_title` | TEXT | SIM | — | Título denormalizado (evita JOIN em consultas históricas). |
| `date` | DATE | NÃO | — | Data da sessão. |
| `page_start` | INTEGER | SIM | — | Posição ANTES da sessão, na unidade do livro (`books.progress_unit`: página, capítulo ou volume). |
| `page_end` | INTEGER | SIM | — | Posição APÓS a sessão, na mesma unidade. |
| `pages_read` | INTEGER | SIM | — | Avanço (`page_end - page_start`), na mesma unidade. Só se soma entre livros da mesma unidade. |
| `session_notes` | TEXT | SIM | — | Anotações da sessão. |
| `source` | TEXT | NÃO | `'manual'` | Origem: `manual` (registrada por você) ou `mal_sync` (sessão de ajuste criada pelo pull do MyAnimeList). |
| `created_at` | TIMESTAMPTZ | SIM | `NOW()` | Quando o log foi inserido. |
| `cycle` | INTEGER | NÃO | `1` | Rodada de leitura a que a sessão pertence. |
| `is_reread` | BOOLEAN | NÃO | `FALSE` | A sessão é de releitura. |

**Índices:** `idx_reading_logs_date` (date), `idx_reading_logs_book_id` (book_id).
**FKs:** `book_id → books(id)`.


### `frieren_mal_state`

Estado do sync **delta** de mangá com o MyAnimeList. Singleton (`id = 1`). Os tokens OAuth NÃO ficam aqui: continuam em
`mal_sync_state` (Marin), compartilhados — um token cobre anime e mangá.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | INTEGER | PK | — | Sempre 1 (`CHECK (id = 1)`). |
| `last_sync_at` | TIMESTAMPTZ | SIM | — | Início do último sync de mangá bem-sucedido (ponto de corte do delta). |
| `updated_at` | TIMESTAMPTZ | NÃO | `NOW()` | Última gravação. |

### `shelves`

Estantes para organizar livros (agrupamento temático). Usa `UUID` gerado pelo banco.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | UUID | PK | `gen_random_uuid()` | ID gerado pelo banco. |
| `name` | TEXT | NÃO | — | Nome da estante. |
| `description` | TEXT | NÃO | `''` | Descrição. |
| `accent` | TEXT | NÃO | `'oklch(0.58 0.085 195)'` | Cor de destaque (formato oklch). |
| `created_at` | TIMESTAMPTZ | NÃO | `NOW()` | Criação. |

### `book_shelves`

Tabela de ligação N:N entre livros e estantes (um livro pode estar em várias estantes e vice-versa).

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `book_id` | TEXT | PK (composta) | — | **FK** → `books(id)` `ON DELETE CASCADE`. |
| `shelf_id` | UUID | PK (composta) | — | **FK** → `shelves(id)` `ON DELETE CASCADE`. |

**Chave primária:** `(book_id, shelf_id)` — evita o mesmo livro duplicado na mesma estante.
**Índices:** `idx_book_shelves_shelf` (shelf_id).
**FKs:** ambas com `ON DELETE CASCADE` — apagar o livro ou a estante remove o vínculo automaticamente.

### `book_bullets`

Marcações coloridas que o leitor salva na página de cada livro (trechos, citações,
anotações). Consumida apenas pelo webapp (`/api/books/{id}/bullets`), não é tool do agente.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | UUID gerado na tool. |
| `book_id` | TEXT | NÃO | — | **FK** → `books(id)` `ON DELETE CASCADE`. |
| `content` | TEXT | NÃO | — | Texto da marcação. |
| `color` | TEXT | NÃO | — | Cor: `rosa` \| `amarelo` \| `verde` \| `azul` \| `laranja` (CHECK). |
| `page_number` | INTEGER | SIM | — | Página de referência (opcional). |
| `position` | INTEGER | NÃO | `0` | Ordenação estável (MAX+1 no insert). |
| `created_at` | TIMESTAMPTZ | NÃO | `NOW()` | Criação. |
| `updated_at` | TIMESTAMPTZ | NÃO | `NOW()` | Última atualização. |

**Índices:** `idx_book_bullets_book` (book_id).

### `book_favorites` *(spec 073)*

Vitrine de até 4 livros escolhidos para o Início da Frieren (independente de `books.liked`).

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `book_id` | TEXT | PK | — | **FK** → `books(id)` `ON DELETE CASCADE`. |
| `position` | INTEGER | NÃO | `0` | Ordem na vitrine. |

### `frieren_mal_state`

Tabela singleton (`CHECK (id = 1)`) com o `last_sync_at` do delta sync de mangás com o MyAnimeList (os tokens OAuth são compartilhados na tabela `mal_sync_state` da Marin).

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | INTEGER | PK | `1` | Sempre `1` (`CHECK (id = 1)`). |
| `last_sync_at` | TIMESTAMPTZ | SIM | — | Último delta sync de mangá concluído. |
| `updated_at` | TIMESTAMPTZ | NÃO | `NOW()` | Última atualização. |

---

## 5. Domínio Kaguya — Tarefas, hábitos, experimentos e metas

Fonte: `agents/kaguya/schema_tasks_pg.sql`. Princípio central: **"uma tarefa, várias views"** — a
mesma linha em `tasks` aparece como lista, Kanban, calendário, Eisenhower e "Meu Dia". IDs são
`SERIAL` (inteiros auto-incrementais gerados pelo banco). Várias tabelas nasceram **"adormecidas"**
no MVP (spec 011) — criadas antes da lógica/UI para evitar migrações — mas hoje **todas estão
ativas** (recorrência na fatia 012, tags e filtros na 013, hábitos na 014). As fatias seguintes
adicionaram tabelas novas: `calendar_prefs` (019), `kanban_views` (024), `birthday_sync_links`
(026), `tiny_experiments`/`tiny_experiment_logs` (029) e `goals`/`goal_milestones` (030).

### `task_project_groups`

Grupos de listas — as "pastas" da barra lateral (um nível só, sem aninhamento).

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | ID. |
| `name` | TEXT | NÃO | — | Nome do grupo na sidebar. |
| `position` | BIGINT | NÃO | `0` | Ordem manual (posição esparsa ×1000). |
| `context` | TEXT | NÃO | `'personal'` | *(spec 075)* Espaço do grupo: `personal` \| `work` (`CHECK`). As listas criadas depois nele **herdam**; `set_group_context` aplica às que já existem. |
| `created_at` | TIMESTAMPTZ | NÃO | `NOW()` | Criação. |

### `task_projects`

As "Listas" (contextos GTD). Inclui o **Inbox** indelével.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | ID. |
| `group_id` | INT | SIM | — | **FK** → `task_project_groups(id)` `ON DELETE SET NULL` (apagar o grupo solta as listas, não as apaga). |
| `name` | TEXT | NÃO | — | Nome da lista. |
| `color` | TEXT | SIM | — | Cor de exibição (hex ou oklch). |
| `icon` | TEXT | SIM | — | Emoji ou nome de ícone. |
| `is_inbox` | BOOLEAN | NÃO | `FALSE` | Marca a lista-semente Inbox (recebe toda captura sem lista). |
| `is_birthdays` | BOOLEAN | NÃO | `FALSE` | Marca a lista "Aniversários", gerenciada pelo sync Komi↔Kaguya (fase 026). Criada sob demanda pela lógica — nunca semeada pelo schema. |
| `position` | BIGINT | NÃO | `0` | Ordem manual (esparsa ×1000). |
| `archived_at` | TIMESTAMPTZ | SIM | — | Se preenchida, a lista está arquivada (some das views, preserva dados). |
| `deleted_at` | TIMESTAMPTZ | SIM | — | *(spec 075)* Lista **excluída** (some de tudo; restaurável pela Lixeira). Antes, excluir só gravava `archived_at` — agora são coisas distintas. |
| `review_interval_days` | INT | SIM | — | *(spec 075)* A cada quantos dias a lista precisa de revisão (`> 0`; NULL = sem cadência). Alimenta "precisa revisar" na revisão semanal. |
| `sequential` | BOOLEAN | NÃO | `FALSE` | *(spec 075)* Projeto sequencial: só a próxima ação (primeira aberta por posição) aparece nas visões. |
| `created_at` | TIMESTAMPTZ | NÃO | `NOW()` | Criação. |
| `last_reviewed_at` | TIMESTAMPTZ | SIM | — | Última revisão da lista (passo 4 da revisão semanal, spec 035); propriedade da lista, não da revisão. |

**Índices:** `uq_task_projects_inbox` — índice **único parcial** em `(is_inbox) WHERE is_inbox`, ou
seja, só pode existir **um** Inbox no sistema inteiro. `uq_task_projects_birthdays` — mesmo padrão
em `(is_birthdays) WHERE is_birthdays`: só pode existir **uma** lista "Aniversários".

### `task_columns`

Colunas de Kanban (board) por lista.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | ID. |
| `project_id` | INT | NÃO | — | **FK** → `task_projects(id)` `ON DELETE CASCADE` (apagar a lista apaga as colunas). |
| `name` | TEXT | NÃO | — | Nome da coluna. |
| `position` | BIGINT | NÃO | `0` | Ordem no board (esparsa ×1000). |
| `is_done_column` | BOOLEAN | NÃO | `FALSE` | Coluna "concluído": soltar um card aqui completa a tarefa. |
| `kind` | TEXT | SIM | — | Tipo semântico da coluna: `backlog`/`blocked`/`todo`/`doing`/`review`/`done` (CHECK). Inferido do nome (`agents/kaguya/task_state.py`); `NULL` = nome não reconhecido (cobrável). `backlog`/`blocked`/`review` não entram nas cobranças de IA e alarmes. |
| `created_at` | TIMESTAMPTZ | NÃO | `NOW()` | Criação. |

**Índices:** `uq_task_columns_done` — índice único parcial em `(project_id) WHERE is_done_column`:
no máximo **uma** coluna "done" por lista.

### `tasks`

O núcleo do sistema. Uma linha vira tarefa, subtarefa, evento ou aniversário.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | ID. |
| `project_id` | INT | NÃO | — | **FK** → `task_projects(id)`. Lista da tarefa (sem lista → Inbox na lógica). |
| `column_id` | INT | SIM | — | **FK** → `task_columns(id)` `ON DELETE SET NULL`. Coluna no Kanban. |
| `parent_id` | INT | SIM | — | **FK** → `tasks(id)` `ON DELETE CASCADE`. Aponta para a tarefa-pai (subtarefa). Subtarefas podem aninhar; a lógica limita a profundidade a 12 níveis (spec 025). |
| `title` | TEXT | NÃO | — | Título. |
| `description` | TEXT | SIM | — | Notas. |
| `type` | TEXT | NÃO | `'task'` | `task` \| `event` \| `birthday`. |
| `priority` | SMALLINT | NÃO | `0` | 0=nenhuma, 1=baixa, 2=média, 3=alta. |
| `due_date` | DATE | SIM | — | Dia de vencimento. |
| `due_time` | TIME | SIM | — | Hora opcional (NULL = dia inteiro). |
| `start_at` | TIMESTAMPTZ | SIM | — | Início do bloco de tempo (*time-blocking*). |
| `end_at` | TIMESTAMPTZ | SIM | — | Fim do bloco. |
| `duration_min` | INT | SIM | — | Estimativa de duração (ritual "Meu Dia"). |
| `my_day_date` | DATE | SIM | — | Selecionada para "Meu Dia" desta data. |
| `google_event_id` | TEXT | SIM | — | ID do evento espelho no calendário Google "Kaguya — Tarefas" (fatia 019). |
| `goal_id` | INT | SIM | — | **FK** → `goals(id)` `ON DELETE SET NULL`. Meta à qual a tarefa está vinculada (spec 030); excluir a meta desvincula, não apaga. |
| `position` | BIGINT | NÃO | `0` | Ordem manual (esparsa ×1000). |
| `completed_at` | TIMESTAMPTZ | SIM | — | NULL = aberta; preenchida = concluída. |
| `deleted_at` | TIMESTAMPTZ | SIM | — | *Soft delete* (NULL = viva). |
| `start_date` | DATE | SIM | — | *(spec 075)* **Adiar até**: a tarefa só aparece nas visões a partir deste dia. Diferente de `start_at` (bloco de horário). |
| `deadline` | DATE | SIM | — | **Data fim / prazo**: até quando a tarefa precisa estar pronta (`due_date` = quando pretendo fazer). Não pode ser antes de `due_date`; "atrasada" no Meu Dia e no filtro `overdue` usa `COALESCE(deadline, due_date)`. |
| `waiting_person_id` | TEXT | SIM | — | *(spec 075)* Pessoa (id da Komi, `people.id`) de quem se espera uma resposta. Sem FK de propósito (como `person_links`). |
| `follow_up_date` | DATE | SIM | — | *(spec 075)* Quando cobrar: no dia, a tarefa "aguardando" cai no Meu Dia. |
| `series_id` | UUID | SIM | — | *(spec 075)* Identidade da série de uma recorrente: todas as ocorrências (concluídas e a viva) compartilham. Também liga a série ao experimento (`tiny_experiments.series_id`). |
| `skipped` | BOOLEAN | NÃO | `FALSE` | Ocorrência do check-in de um experimento encerrada **sem fazer** ("não fiz"): tem `completed_at`, mas não conta como concluída — estatísticas, logbook e foco filtram `NOT skipped`; o logbook mostra "Não fiz". |
| `reminder_lead_min` | SMALLINT | SIM | — | *(lembretes do app)* Antecedência do **aviso por push**, em minutos antes do horário (`due_time` ou bloco `start_at`). `NULL` = padrão do motor (10 min) · `0` = na hora · `-1` = sem aviso · até 10080 (7 dias). Tarefa só com data não tem aviso próprio (entra no resumo das 07:30). |
| `reminder_leads_min` | SMALLINT[] | SIM | — | Antecedências distintas em minutos (0 a 10080). NULL usa o campo único. Lista vazia desativa avisos. |
| `created_at` | TIMESTAMPTZ | NÃO | `NOW()` | Criação. |
| `updated_at` | TIMESTAMPTZ | NÃO | `NOW()` | Atualização. |
| `gtd_status` | TEXT | SIM | — | Status GTD (`waiting`/`someday`…; `NULL` = sem status). Tira a tarefa das cobranças (ver `task_state.py`). |
| `waiting_note` | TEXT | SIM | — | Nota do "aguardando" (de quem/o quê). Preservada ao sair de `waiting`. |
| `waiting_since` | TIMESTAMPTZ | SIM | — | Desde quando está aguardando; zera ao entrar em `waiting` e é limpa ao sair. |
| `due_reminder_sent_at` | TIMESTAMPTZ | SIM | — | Quando o alarme "venceu" foi enviado (evita repetir). Cada ocorrência recorrente nasce em linha nova, sem reset. |

**CHECKs:**
- `type IN ('task','event','birthday')`.
- `reminder_lead_min IS NULL OR reminder_lead_min BETWEEN -1 AND 10080` (`tasks_reminder_lead_min_check`).
- `priority BETWEEN 0 AND 3`.
- `end_at IS NULL OR start_at IS NOT NULL` — um bloco precisa de início para ter fim.
- `due_time IS NULL OR due_date IS NOT NULL` — hora de vencimento exige dia de vencimento.

**Índices** (todos parciais, guiados pelas queries reais das views):
- `idx_tasks_project` — `(project_id) WHERE deleted_at IS NULL`.
- `idx_tasks_due` — `(due_date) WHERE deleted_at IS NULL AND completed_at IS NULL`.
- `idx_tasks_parent` — `(parent_id) WHERE parent_id IS NOT NULL`.
- `idx_tasks_completed` — `(completed_at) WHERE completed_at IS NOT NULL`.
- `idx_tasks_my_day` — `(my_day_date) WHERE my_day_date IS NOT NULL`.
- `idx_tasks_goal` — `(goal_id) WHERE goal_id IS NOT NULL`.
- `idx_tasks_start_date` / `idx_tasks_follow_up` *(spec 075)* e `idx_tasks_deadline` — parciais, só abertas e vivas.
- `idx_tasks_series` *(spec 075)* — `(series_id) WHERE series_id IS NOT NULL`.

### `task_recurrences` *(ativa desde a fatia 012)*

Regra de recorrência, 1:1 com a tarefa viva da série.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | ID. |
| `task_id` | INT | NÃO, **UNIQUE** | — | **FK** → `tasks(id)` `ON DELETE CASCADE`. Cada tarefa tem no máximo uma regra. |
| `rrule` | TEXT | NÃO | — | Regra iCal RFC 5545 (ex.: `FREQ=MONTHLY;BYMONTHDAY=5`). |
| `mode` | TEXT | NÃO | `'fixed'` | `fixed` (âncora fixa) \| `after_completion` (conta da conclusão real). |
| `anchor_date` | DATE | NÃO | — | Âncora da série (DTSTART) — base do cálculo no modo *fixed*. |
| `active` | BOOLEAN | NÃO | `TRUE` | `FALSE` = série encerrada (preserva histórico). |
| `created_at` | TIMESTAMPTZ | NÃO | `NOW()` | Criação. |

### `task_tags` *(ativa desde a fatia 013)*

Etiquetas (tags).

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | ID. |
| `name` | TEXT | NÃO | — | Nome (ex.: `high-energy`, `5min`). |
| `color` | TEXT | SIM | — | Cor. |
| `created_at` | TIMESTAMPTZ | NÃO | `NOW()` | Criação. |

**Índices:** `uq_task_tags_name` — único em `LOWER(name)` (nome único ignorando maiúsc./minúsc.).

### `task_tag_links` *(ativa desde a fatia 013)*

Ligação N:N entre tarefas e tags.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `task_id` | INT | PK (composta) | — | **FK** → `tasks(id)` `ON DELETE CASCADE`. |
| `tag_id` | INT | PK (composta) | — | **FK** → `task_tags(id)` `ON DELETE CASCADE`. |

**Chave primária:** `(task_id, tag_id)` — evita vínculo duplicado.

### `task_filters` *(ativa desde a fatia 013)*

Smart lists (filtros salvos como objetos de primeira classe).

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | ID. |
| `name` | TEXT | NÃO | — | Nome do filtro. |
| `icon` | TEXT | SIM | — | Ícone. |
| `rules` | JSONB | NÃO | — | Regras declarativas (DSL — ver `data-model.md`). |
| `default_view` | TEXT | NÃO | `'list'` | `list` \| `kanban` \| `calendar` \| `eisenhower`. |
| `position` | BIGINT | NÃO | `0` | Ordem na sidebar. |
| `created_at` | TIMESTAMPTZ | NÃO | `NOW()` | Criação. |

**CHECKs:** `default_view IN ('list','kanban','calendar','eisenhower')`.

### `kanban_views` *(spec 024)*

Views de board configuráveis — salvas, nomeadas e **globais** (sem `project_id`): a mesma view
pode ser aplicada a qualquer board. A view ativa por lista é estado de UI (localStorage do
webapp), não vive no banco.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | ID. |
| `name` | TEXT | NÃO | — | Nome da view. |
| `is_builtin` | BOOLEAN | NÃO | `FALSE` | Marca a view de sistema "Completa" (não deletável nem renomeável). |
| `display` | JSONB | NÃO | — | Configuração de exibição: `{adornos: {...}, slots: [m1, m2, m3]}`. |
| `filter` | JSONB | SIM | — | Herança da spec 024, sempre NULL desde a spec 110: ao aplicar o schema, o filtro de uma view vira linha em `task_filters` com o mesmo nome. |
| `position` | BIGINT | NÃO | `0` | Ordem no seletor (esparsa ×1000). |
| `created_at` | TIMESTAMPTZ | NÃO | `NOW()` | Criação. |

**Índices:** `uq_kanban_views_builtin` — único parcial em `(is_builtin) WHERE is_builtin`: no
máximo **uma** view built-in (permite o seed idempotente da "Completa").

### `habits` *(ativa desde a fatia 014)*

Hábitos. Um hábito NÃO é tarefa — não tem `due_date`, vira check-in diário.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | ID. |
| `name` | TEXT | NÃO | — | Nome. |
| `icon` | TEXT | SIM | — | Ícone. |
| `color` | TEXT | SIM | — | Cor. |
| `freq_num` | SMALLINT | NÃO | `1` | Numerador da frequência alvo. |
| `freq_den` | SMALLINT | NÃO | `1` | Denominador (ex.: `freq_num=5, freq_den=7` = 5x por semana). |
| `target_value` | NUMERIC | SIM | — | Meta numérica por check-in (NULL = hábito sim/não). |
| `unit` | TEXT | SIM | — | Unidade da meta (ex.: "páginas", "min"). |
| `goal_id` | INT | SIM | — | **FK** → `goals(id)` `ON DELETE SET NULL`. Meta vinculada (spec 030). |
| `reminder_lead_min` | SMALLINT | NÃO | `0` | Antecedência do popup (min) nos alertas COM hora (spec 067). |
| `duration_min` | INT | SIM | — | Duração do bloco no evento dos alertas COM hora (spec 067); `NULL` = 30min padrão só no evento. |
| `my_day_date` | DATE | SIM | — | Selecionado para o Meu Dia desta data (spec 067) — mesma semântica de `tasks.my_day_date`. |
| `archived_at` | TIMESTAMPTZ | SIM | — | *Soft delete* (arquivamento). |
| `created_at` | TIMESTAMPTZ | NÃO | `NOW()` | Criação. |
| `source_provider_id` | TEXT | SIM | — | Fonte automática de check-in (registry da spec 036, ex.: `violet_diary`); nunca gravada em `habit_checkins`. |

**CHECKs:** `freq_num >= 1 AND freq_den >= 1 AND freq_num <= freq_den`.
**Índices:** `idx_habits_goal` — `(goal_id) WHERE goal_id IS NOT NULL`; `idx_habits_my_day` —
`(my_day_date) WHERE my_day_date IS NOT NULL`.

### `habit_checkins` *(ativa desde a fatia 014)*

Marcações diárias de um hábito.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | ID. |
| `habit_id` | INT | NÃO | — | **FK** → `habits(id)` `ON DELETE CASCADE`. |
| `date` | DATE | NÃO | — | Dia do check-in. |
| `value` | NUMERIC | SIM | — | Valor medido (NULL em hábito sim/não). |
| `created_at` | TIMESTAMPTZ | NÃO | `NOW()` | Criação. |

**Constraints:** `UNIQUE(habit_id, date)` — um check-in por dia por hábito.
**Índices:** `idx_habit_checkins_date` em `(habit_id, date)`.

### `habit_schedules` *(spec 067)*

Alertas semanais de um hábito no Google Calendar — cada linha vira um evento recorrente no
calendário dedicado "Kaguya — Hábitos" (separado de "Kaguya — Tarefas"). Independente de
`freq_num`/`freq_den`: os dias marcados aqui são só o alarme, nunca entram no cálculo do score.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | ID. |
| `habit_id` | INT | NÃO | — | **FK** → `habits(id)` `ON DELETE CASCADE`. |
| `weekday` | TEXT | NÃO | — | Código iCal do dia (`MO`..`SU`) — mesma convenção de `recurrence.py`, evita a ambiguidade entre segunda=0 (Python) e domingo=0 (JS). |
| `time_of_day` | TIME | SIM | — | Wall-clock local (America/Sao_Paulo); `NULL` = evento de dia inteiro (sem push — limitação do Google Calendar). |
| `google_event_id` | TEXT | SIM | — | ID do evento recorrente espelho; `NULL` = ainda não sincronizado. |

**Constraints:** `UNIQUE(habit_id, weekday)` — no máximo um horário por dia da semana, por hábito.
`CHECK (weekday IN ('MO','TU','WE','TH','FR','SA','SU'))`.
**Índices:** `idx_habit_schedules_habit` em `(habit_id)`.

### `focus_sessions` *(spec 037 — Foco/Pomodoro; `outcome`/`cancel_reason`/`habit_id` desde a spec 062)*

Registro atômico de uma sessão de foco. Tudo mais (tempo restante, fase, streak, espécie da
árvore, estatísticas) é **calculado na leitura** a partir de `started_at` — nada persistido
derivado (motores puros `focus_stats.py`/`focus_achievements.py`, sem banco).

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | ID. |
| `task_id` | INT | SIM | — | **FK** → `tasks(id)` `ON DELETE SET NULL`. Tarefa vinculada (`NULL` = avulsa ou vinculada só a um hábito). |
| `habit_id` | INT | SIM | — | **FK** → `habits(id)` `ON DELETE SET NULL`. Hábito vinculado (spec 062) — concluir a sessão faz o check-in do hábito na mesma transação. |
| `started_at` | TIMESTAMPTZ | NÃO | `NOW()` | Início da sessão. |
| `ended_at` | TIMESTAMPTZ | SIM | — | `NULL` = sessão ativa (aberta). |
| `paused_at` | TIMESTAMPTZ | SIM | — | Preenchido = pausada (spec 093). Ao retomar, `started_at` avança o tempo da pausa e o campo volta a `NULL`. |
| `duration_planned_min` | INT | NÃO | — | Minutos de foco planejados (congelado no início). |
| `break_planned_min` | INT | NÃO | — | Minutos de pausa planejados (congelado no início). |
| `count_up` | BOOLEAN | NÃO | `FALSE` | `TRUE` = cronômetro, que conta para cima. Nele `duration_planned_min` é só o limite de 12 h (720) e `break_planned_min` é 0. |
| `outcome` | TEXT | SIM | — | `'completed'` \| `'cancelled'` \| `'abandoned'`; `NULL` enquanto aberta. **Substitui o antigo `completed` booleano (spec 062)** — distingue desistência ativa do usuário (`cancelled`, com `cancel_reason` opcional) de fechamento automático por timeout (`abandoned`, via `_close_if_over`, sem job/cron). Desde a spec 112, quem chega ao fim do foco vira `completed` mesmo sem tocar em nada; `abandoned` ficou só para a pausa esquecida antes do fim. |
| `cancel_reason` | TEXT | SIM | — | Motivo livre e opcional ("o que te tirou do foco?"), só preenchido quando `outcome='cancelled'`. |
| `note` | TEXT | SIM | — | Nota opcional ao concluir. |

**CHECK:** `outcome IN ('completed', 'cancelled', 'abandoned')`.
**Índices:** `uq_focus_sessions_open` — único parcial `((true)) WHERE ended_at IS NULL` (no máximo
uma sessão ativa por vez); `idx_focus_sessions_started_at` — `(started_at DESC)`;
`idx_focus_sessions_habit` — `(habit_id) WHERE habit_id IS NOT NULL`.

### `focus_prefs` *(spec 037 — Foco/Pomodoro)*

Preferência de duração (foco/pausa) lembrada entre sessões — tabela de 1 linha fixa (`id=1`),
mesmo padrão de `calendar_prefs` mas com uma única preferência global.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | INT | PK | `1` | Sempre `1` (`CHECK (id = 1)`). |
| `focus_min` | INT | NÃO | `25` | Minutos de foco do último preset usado. |
| `break_min` | INT | NÃO | `5` | Minutos de pausa do último preset usado. |

### `myday_prefs` *(spec 065 — Modo férias)*

Preferência global de 1 linha (mesmo padrão de `focus_prefs`): liga/desliga o modo férias,
que esconde tudo com contexto Trabalho (spec 038) no Meu Dia e no digest matinal por
WhatsApp. Lida por `list_my_day()`/`my_day_status()` (`agents/kaguya/tools_tasks.py` +
`tools.py`) e por `digest.py::build_digest_context()`. Detalhes em `agents/kaguya/CLAUDE.md`.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | INT | PK | `1` | Sempre `1` (`CHECK (id = 1)`). |
| `hide_work` | BOOL | NÃO | `FALSE` | `TRUE` = esconde tarefas/eventos de contexto Trabalho no Meu Dia e no digest. |

### `calendar_prefs` *(fatia 019 — Calendar Hub)*

Preferências de exibição por fonte de calendário (visibilidade + cor), persistidas entre sessões.
Alimentada pelo Calendar Hub — os detalhes da fatia vivem em `agents/kaguya/CLAUDE.md`.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `calendar_id` | TEXT | PK | — | ID da fonte de calendário conectada (ex.: `kaguya`, `nami`, `gcal`). |
| `visible` | BOOL | NÃO | `TRUE` | Mostrar/ocultar a fonte no grid e no mês. |
| `color` | TEXT | SIM | — | Cor OKLCH sobrescrita (NULL = cor padrão da fonte). |
| `position` | INT | NÃO | `0` | Ordem na coluna lateral. |
| `context` | TEXT | NÃO | `'personal'` | `personal`\|`work` (spec 038, via `ALTER … ADD COLUMN IF NOT EXISTS` + CHECK) — decide contra qual capacity do Meu Dia os eventos da fonte contam. |

### `birthday_sync_links` *(fase 026)*

Ponte **1:1** entre uma data importante da Komi (`person_dates` com label de aniversário) e a
tarefa `type=birthday` correspondente na Kaguya. É como o sync bidirecional de aniversários sabe
que os dois registros são o mesmo aniversário.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `person_date_id` | INT | NÃO, **UNIQUE** | — | **FK** → `person_dates(id)` `ON DELETE CASCADE` (apagar a data da Komi remove o link). |
| `task_id` | INT | NÃO, **UNIQUE** | — | **FK** → `tasks(id)` `ON DELETE CASCADE`. Só o hard delete aciona o CASCADE — o *soft delete* preserva o link de propósito, para o sync saber que a tarefa foi excluída e não criar outra. |
| `komi_label` | TEXT | NÃO | `'aniversário'` | Cópia do label original (para diagnóstico). |
| `created_at` | TIMESTAMPTZ | SIM | `NOW()` | Criação. |

**Índices:** `idx_bsl_task` em `(task_id)` — acelera a direção Kaguya→Komi (`person_date_id` já
tem índice implícito pelo UNIQUE).

### `tiny_experiments` *(spec 029)*

Tiny Experiments — uma prática testável **com prazo** ("Vou [ação] por [duração]"), com check-ins
periódicos cuja aderência perdoa falhas. Difere do hábito (contínuo, sem fim): tem início/fim,
pode ser pausado/retomado e encerra com uma revisão (veredicto + aprendizado). A aderência é
calculada **na leitura** pelo motor puro `experiment_adherence.py` — nunca persistida.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | ID. |
| `title` | TEXT | NÃO | — | A fórmula "Vou [ação] por [duração]". |
| `why` | TEXT | SIM | — | Porquê/motivação. |
| `hypothesis` | TEXT | SIM | — | Hipótese: "talvez se eu __, então __". |
| `cadence` | TEXT | NÃO | `'daily'` | `daily` (um check-in por dia) \| `weekly` (um por semana de calendário). |
| `start_date` | DATE | NÃO | — | Início do experimento. |
| `end_date` | DATE | NÃO | — | Fim do experimento. |
| `status` | TEXT | NÃO | `'active'` | Ciclo de vida: `active` ⇄ `paused` → `completed` (terminal). |
| `paused_at` | DATE | SIM | — | Data em que entrou em pausa (NULL quando ativo/concluído). |
| `paused_period_days` | INTEGER | NÃO | `0` | Acumulador de dias já pausados — desconta os períodos pausados da aderência. |
| `verdict` | TEXT | SIM | — | Veredicto da revisão: `persist` \| `pause` \| `pivot`. |
| `review` | TEXT | SIM | — | Aprendizado registrado na revisão. |
| `goal_id` | INTEGER | SIM | — | **FK** → `goals(id)` `ON DELETE SET NULL`. Meta vinculada (spec 030). |
| `series_id` | UUID | SIM | — | Série da **tarefa do check-in** (= `tasks.series_id`): cada ocorrência é o check-in do período do seu vencimento. NULL = check-in manual. No máximo uma tarefa por experimento. |
| `created_at` | TIMESTAMPTZ | NÃO | `NOW()` | Criação. |
| `updated_at` | TIMESTAMPTZ | NÃO | `NOW()` | Atualização. |

**Colunas da spec 113** (todas opcionais): `about_health` BOOLEAN (NULL = não perguntado) · `review_surprise` TEXT · `review_compare` TEXT
(`better`/`same`/`worse`) · `ai_reading` JSONB (leitura da IA, só se pedida) · `closed_on` DATE (a conta de dias para aqui) · `close_snapshot` JSONB
(como estava antes de encerrar, para reabrir) · `invite_dismissed_at` TIMESTAMPTZ (convite do Meu Dia dispensado).

**CHECKs:** `cadence IN ('daily','weekly')` · `status IN ('active','paused','completed')` ·
`verdict IN ('persist','pause','pivot')` · `end_date >= start_date`.

**Índices:** `idx_tiny_experiments_open` — parcial em `(status) WHERE status <> 'completed'`
(a listagem padrão exclui concluídos) · `idx_tiny_experiments_goal` — `(goal_id) WHERE goal_id IS NOT NULL` ·
`idx_tiny_experiments_series` — `(series_id) WHERE series_id IS NOT NULL`.

> **Legado:** `tiny_experiment_links` (vínculos N:N com tarefas/hábitos, os antigos "checkpoints") não é mais lida nem
> escrita. `scripts/migrate_kaguya_experiment_series.py` converte os vínculos de tarefa em `series_id`; os de hábito ficam ignorados.

### `tiny_experiment_logs` *(spec 029)*

Check-ins de um experimento (o "tracker") — no máximo um por período.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | ID. |
| `experiment_id` | INTEGER | NÃO | — | **FK** → `tiny_experiments(id)` `ON DELETE CASCADE` (o delete do experimento é *hard* e leva os check-ins junto). |
| `period_date` | DATE | NÃO | — | O dia (cadência diária) ou a **segunda-feira** da semana (cadência semanal). |
| `done` | BOOLEAN | NÃO | — | Fez? (obrigatório). |
| `feeling` | SMALLINT | SIM | — | Sensação 1–5 (CHECK). |
| `note` | TEXT | SIM | — | Nota livre. |
| `auto_logged` | BOOLEAN | NÃO | `FALSE` | Gravado pela tarefa do check-in (concluir = fiz; período encerrado sem concluir = não fiz), não à mão. |
| `task_id` | INTEGER | SIM | — | Ocorrência da tarefa que originou o check-in (sem FK; índice `idx_tiny_experiment_logs_task`). Reabrir a ocorrência desfaz o check-in. |
| `created_at` | TIMESTAMPTZ | NÃO | `NOW()` | Criação. |
| `updated_at` | TIMESTAMPTZ | NÃO | `NOW()` | Atualização. |

**Constraints:** `UNIQUE(experiment_id, period_date)` — um check-in por período (habilita o
upsert com `ON CONFLICT`).

### `goals` *(spec 030)*

Metas — a camada de **direção** com prazo à qual experimentos, tarefas e hábitos (os
"movimentos") se vinculam via `goal_id`. O progresso combina uma métrica-alvo (atual/alvo) e
marcos (concluídos/total), calculado **na leitura** pelo motor puro `goal_progress.py` — nunca
persistido. Encerra com uma revisão (desfecho + aprendizado).

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | ID. |
| `title` | TEXT | NÃO | — | Título específico da meta. |
| `why` | TEXT | SIM | — | Porquê/motivação/valor. |
| `life_area` | TEXT | SIM | — | Área da vida (etiqueta livre). |
| `metric_target` | NUMERIC | SIM | — | Alvo da métrica (NULL = meta sem métrica numérica; progresso só por marcos). |
| `metric_unit` | TEXT | SIM | — | Unidade da métrica (ex.: "livros"). |
| `metric_current` | NUMERIC | NÃO | `0` | Valor atual da métrica. |
| `deadline` | DATE | NÃO | — | Prazo da meta. |
| `anti_goals` | TEXT | SIM | — | O que evitar no caminho. |
| `accountability` | TEXT | SIM | — | Nota de responsabilização. |
| `status` | TEXT | NÃO | `'active'` | `draft` (guardada enquanto testa) → `active` → `closed` (a revisão pode ser desfeita). |
| `outcome` | TEXT | SIM | — | Desfecho: `let_go` (spec 113) ou, nas antigas, `achieved` \| `missed` \| `revise`. |
| `review` | TEXT | SIM | — | Aprendizado registrado na revisão. |
| `created_at` | TIMESTAMPTZ | NÃO | `NOW()` | Criação. |
| `updated_at` | TIMESTAMPTZ | NÃO | `NOW()` | Atualização. |
| `metric_mode` | TEXT | NÃO | `'manual'` | `manual` (editável) ou `auto` (valor calculado na leitura a partir dos vínculos externos, spec 036). |
| `value_area` | TEXT | SIM | — | *(spec 113)* Chave da área da Avaliação dos Valores. O texto do valor nunca é copiado. |
| `about_health` | BOOLEAN | SIM | — | *(spec 113)* "É sobre saúde?" (NULL = não perguntado). |
| `weekly_target` / `weekly_current` | SMALLINT | SIM | — | *(spec 113)* Vezes por semana: o que quer (1–7) e o que já faz (0–7). |
| `minimum_text` / `starter_text` / `obstacle_text` | TEXT | SIM | — | *(spec 113)* O mínimo da semana ruim, o começo de 2 minutos e o "se travar, então". |
| `deleted_at` | TIMESTAMPTZ | SIM | — | *(spec 113)* Lixeira: o Desfazer traz tudo de volta. |

**CHECKs:** `status IN ('draft','active','closed')` · `outcome IN ('achieved','missed','revise','let_go')`.
**Índices:** `idx_goals_active` — parcial em `(status) WHERE status = 'active'`.

**Vínculo meta↔movimento:** as tabelas `tiny_experiments`, `tasks` e `habits` ganharam uma coluna
`goal_id` (FK → `goals(id)` `ON DELETE SET NULL`). Um item pertence a **no máximo uma** meta, e
excluir a meta apenas **desvincula** os itens — nunca os apaga.

### `goal_logs`, `goal_weeks` e `goal_reviews` *(spec 113)*

O dia a dia da meta. As três somem com a meta (`ON DELETE CASCADE`).

| Tabela | Chave | Colunas |
|---|---|---|
| `goal_logs` | (`goal_id`, `done_on`) | `kind` (`normal` \| `minimum`), `created_at`. Um registro por dia (America/Sao_Paulo). |
| `goal_weeks` | (`goal_id`, `week_start`) | `week_start` é sempre segunda; `hard` (semana difícil); `note` (o que atrapalhou; `''` = preferiu não responder). |
| `goal_reviews` | `id` | `feels_good`, `note`, `decision` (`continue` \| `change` \| `let_go`; NULL = dispensada), `previous` JSONB (para o Desfazer), `created_at`. Índice `idx_goal_reviews_goal`. |

### `goal_milestones` *(spec 030)*

Marcos nomeados dentro de uma meta (contribuem para o progresso por marcos).

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | ID. |
| `goal_id` | INTEGER | NÃO | — | **FK** → `goals(id)` `ON DELETE CASCADE` (some junto com a meta). |
| `title` | TEXT | NÃO | — | Nome do marco. |
| `done` | BOOLEAN | NÃO | `FALSE` | Concluído/pendente. |
| `created_at` | TIMESTAMPTZ | NÃO | `NOW()` | Criação (ordena a lista, ASC). |

**Índices:** `idx_goal_milestones_goal` em `(goal_id)`.

### `goal_external_links` *(spec 036)*

Vínculos não-exclusivos entre uma meta e itens de **outros agentes** (ex.: livros da Frieren) resolvidos em runtime por `agents/kaguya/goal_link_providers.py`, sem FK cross-domínio.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | ID. |
| `goal_id` | INTEGER | NÃO | — | **FK** → `goals(id)` `ON DELETE CASCADE`. |
| `provider_id` | TEXT | NÃO | — | Chave do registry (ex.: `frieren_books`). |
| `entity_id` | TEXT | NÃO | — | ID da entidade externa em formato texto. |
| `created_at` | TIMESTAMPTZ | NÃO | `now()` | Criação. |

**Constraints/Índices:** `UNIQUE (goal_id, provider_id, entity_id)` · `idx_goal_external_links_goal (goal_id)`.

### `task_contexts` *(spec 034 — GTD)*

Contextos de execução dedicados (no máximo um por tarefa via `tasks.context_id`, `ON DELETE SET NULL`). Sem seed inicial.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | ID. |
| `name` | TEXT | NÃO | — | Nome do contexto (único case-insensitive: `uq_task_contexts_name`). |
| `icon` | TEXT | SIM | — | Ícone opcional. |
| `position` | BIGINT | NÃO | `0` | Ordenação. |
| `created_at` | TIMESTAMPTZ | NÃO | `now()` | Criação. |

### `task_weekly_reviews` *(spec 035 — GTD)*

Registro leve de cada ritual de revisão semanal; os dados exibidos nos passos são sempre consultados ao vivo.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | ID. |
| `started_at` | TIMESTAMPTZ | NÃO | `now()` | Início da revisão. |
| `completed_at` | TIMESTAMPTZ | SIM | — | Conclusão (`NULL` enquanto aberta). |
| `steps_seen` | TEXT[] | NÃO | `'{}'` | Passos já visitados no wizard. |
| `note` | TEXT | SIM | — | Nota final opcional. |

**Índices:** `uq_task_weekly_reviews_open` (`UNIQUE ((true)) WHERE completed_at IS NULL` — no máximo 1 revisão aberta) · `idx_task_weekly_reviews_completed_at (completed_at DESC)`.

### `kaguya_schedule_prefs` *(spec 075 — agenda de trabalho)*

Preferência global de 1 linha (como `myday_prefs`). É a base dos **dois tempos livres**: o do trabalho
(expediente − almoço − compromissos) e o geral (acordar→dormir − expediente − compromissos), usados
pelo Meu Dia, pelo digest e pelas estatísticas de sobrecarga (`capacity.compute_free_time`).

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | INT | PK | `1` | Sempre `1` (`CHECK (id = 1)`). |
| `work_days` | SMALLINT[] | NÃO | `{1,2,3,4,5}` | Dias de trabalho em **ISO** (1 = segunda … 7 = domingo; `isoweekday`). |
| `work_start` / `work_end` | TIME | NÃO | `09:00` / `18:00` | Expediente (`work_end > work_start`). |
| `lunch_start` / `lunch_end` | TIME | SIM | `12:00` / `13:00` | Almoço, dentro do expediente (`lunch_end > lunch_start`). |
| `lunch_is_free` | BOOLEAN | NÃO | `FALSE` | `TRUE` = o almoço conta como tempo livre; `FALSE` = é descontado do expediente. |
| `wake_time` / `sleep_time` | TIME | NÃO | `07:00` / `23:00` | Acordar e dormir. `sleep_time < wake_time` = dorme depois da meia-noite. |
| `updated_at` | TIMESTAMPTZ | NÃO | `NOW()` | Atualização. |

### `kaguya_schedule_overrides` *(spec 075)*

Exceções pontuais à agenda: "vou trabalhar neste sábado" (`works = TRUE`) ou "folga nesta terça" (`works = FALSE`).

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `day` | DATE | PK | — | O dia da exceção (fuso America/Sao_Paulo). |
| `works` | BOOLEAN | NÃO | — | Trabalha neste dia? |
| `work_start` / `work_end` | TIME | SIM | — | Horário só deste dia; ambos NULL = usa o padrão (`CHECK`: os dois ou nenhum, `end > start`). |
| `note` | TEXT | SIM | — | Observação. |
| `created_at` | TIMESTAMPTZ | NÃO | `NOW()` | Criação. |

### `task_dependencies` *(spec 075)*

"Esta tarefa só pode começar depois daquela." Bloqueada = tem ao menos uma dependência cujo bloqueador ainda está aberto e vivo. Ciclos são barrados pela camada de lógica.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `task_id` | INT | PK | — | **FK** → `tasks(id)` `ON DELETE CASCADE`. A tarefa bloqueada. |
| `blocked_by_id` | INT | PK | — | **FK** → `tasks(id)` `ON DELETE CASCADE`. A tarefa que precisa terminar antes (`CHECK task_id <> blocked_by_id`). |
| `created_at` | TIMESTAMPTZ | NÃO | `NOW()` | Criação. |

**Índices:** `idx_task_dependencies_blocker` em `(blocked_by_id)`.

### `task_templates` *(spec 075)*

Templates de tarefa e de lista (duplicar/reaplicar). O `payload` guarda um instantâneo com datas **relativas** ao momento da aplicação (ex.: `due_offset_days`).

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | ID. |
| `kind` | TEXT | NÃO | — | `task` \| `project` (`CHECK`). |
| `name` | TEXT | NÃO | — | Nome (único por `kind`, sem diferenciar caixa: `uq_task_templates_kind_name`). |
| `context` | TEXT | NÃO | `'personal'` | `personal` \| `work`. |
| `payload` | JSONB | NÃO | — | Instantâneo: tarefa com subtarefas/etiquetas/estimativa; lista com colunas e tarefas. |
| `created_at` / `updated_at` | TIMESTAMPTZ | NÃO | `NOW()` | Criação / atualização. |

### `task_activity` *(spec 075)*

Histórico de eventos da tarefa, *append-only*, gravado na **mesma transação** da ação que o gerou. Base do logbook (Concluídas), da aba Histórico do painel e das estatísticas de planejamento (quantas vezes uma tarefa foi empurrada, planejado × feito).

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | BIGSERIAL | PK | — | ID. |
| `task_id` | INT | NÃO | — | **FK** → `tasks(id)` `ON DELETE CASCADE`. |
| `kind` | TEXT | NÃO | — | `created` \| `completed` \| `reopened` \| `rescheduled` \| `my_day_in` \| `my_day_out` \| `deferred` \| `moved` \| `deleted` \| `restored` \| `skipped` (`CHECK`). |
| `from_value` / `to_value` | TEXT | SIM | — | Valor antes/depois como texto (data ISO, id de lista…). |
| `at` | TIMESTAMPTZ | NÃO | `NOW()` | Quando. |

**Índices:** `idx_task_activity_task` em `(task_id, at DESC)`; `idx_task_activity_kind_at` em `(kind, at DESC)`.

> **Migração** — `scripts/migrate_kaguya_ds.py` (dry-run por padrão, `--apply` grava, idempotente) aplica o bloco
> `-- BEGIN SPEC 075 … -- END SPEC 075` de `schema_tasks_pg.sql` e faz o *backfill* de `series_id` a partir das regras
> vivas. Rodar **antes** do deploy do backend: as colunas novas entram nos `SELECT`.

### Seeds iniciais

O schema da Kaguya termina com dois `INSERT`s idempotentes (protegidos por `ON CONFLICT DO
NOTHING` + os índices únicos parciais correspondentes):

- a lista **Inbox** (`is_inbox = TRUE`, ícone 📥) — rodar o schema de novo nunca cria um segundo Inbox;
- a view de Kanban built-in **"Completa"** (`is_builtin = TRUE`, spec 024) — todos os adornos
  ligados + slots default; é a view padrão de qualquer board sem seleção prévia.

---

## 6. Domínio Akane — Filmes

Fonte: `agents/akane/schema_pg.sql` (spec 015 — as 7 tabelas nascem de uma vez). IDs de `movies`,
`diary_entries`, `movie_vault_items`, `movie_people` e `movie_watch_locations` são `TEXT` (UUID gerado no código);
`movie_lists` usa `UUID` gerado pelo banco (`gen_random_uuid()`), como `shelves` da Frieren.

### `movies`

Catálogo pessoal de filmes (watchlist + assistidos). Dedup por `letterboxd_uri` (filmes vindos do
Letterboxd) ou `tmdb_id` (buscados via TMDB); entradas manuais podem não ter nenhum dos dois.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | UUID gerado no código. |
| `tmdb_id` | INTEGER | SIM | — | ID do filme no TMDB — dedup secundária e metadados. |
| `imdb_id` | TEXT | SIM | — | ID IMDb (`ttXXXXXXX`), quando o TMDB fornece. |
| `letterboxd_uri` | TEXT | SIM | — | URL do filme no Letterboxd — chave de dedup do sync RSS/CSV. |
| `title` | TEXT | NÃO | — | Título de exibição. |
| `normalizado` | TEXT | NÃO | — | Título minúsculo sem acentos — busca fuzzy. |
| `year` | INTEGER | SIM | — | Ano de lançamento. |
| `director` | TEXT[] | SIM | — | Diretor(es) — créditos do TMDB. |
| `genres` | TEXT[] | SIM | — | Gêneros (TMDB). |
| `runtime` | INTEGER | SIM | — | Duração em minutos. |
| `original_language` | TEXT | SIM | — | Idioma original (ISO 639-1: `en`, `ja`…) — TMDB (spec 072). `''` = consultado, o TMDB não informa. |
| `countries` | TEXT[] | SIM | — | Países de produção (ISO 3166-1: `US`, `JP`…) — TMDB (spec 072). |
| `watchlist_added_at` | TIMESTAMPTZ | SIM | — | Quando entrou no Quero ver (spec 072); NULL = nunca esteve. Preservada ao ver o filme; renovada ao voltar para a lista; a 1ª sessão em até 5 min da criação a zera (fluxo "logar direto"). |
| `overview` | TEXT | SIM | — | Sinopse (truncada em 2000 chars). |
| `poster_url` | TEXT | SIM | — | URL do pôster TMDB (`w500`); NULL → pôster tipográfico na UI. |
| `backdrop_url` | TEXT | SIM | — | URL do backdrop TMDB (`w1280`) — hero da página. |
| `poster_palette` | TEXT | SIM | — | Paleta do pôster tipográfico de fallback (hash do título). |
| `status` | TEXT | SIM | `'watchlist'` | `watchlist` \| `watched`. |
| `rating` | NUMERIC(2,1) | SIM | — | Nota atual (0.5–5.0, escala Letterboxd); validada na lógica. |
| `rating_source` | TEXT | SIM | — | `letterboxd` \| `own` \| NULL (selo "via Letterboxd"). |
| `liked` | BOOLEAN | SIM | `FALSE` | Coração (curtir). |
| `tags` | TEXT[] | SIM | — | Etiquetas de nível-filme. |
| `notes` | TEXT | SIM | — | Anotações soltas (≠ review da sessão). |
| `last_watched_date` | DATE | SIM | — | Data da sessão mais recente. |
| `times_watched` | INTEGER | SIM | `0` | Nº de sessões (incrementa em cada `log_watch`). |
| `source` | TEXT | SIM | — | `manual` \| `letterboxd_rss` \| `letterboxd_csv`. |
| `created_at` | TIMESTAMPTZ | SIM | `NOW()` | Criação. |
| `updated_at` | TIMESTAMPTZ | SIM | `NOW()` | Atualização. |
| `deleted` | BOOLEAN | SIM | `FALSE` | *Soft delete*. |

**Índices:** `idx_movies_letterboxd` — **único parcial** em `(letterboxd_uri) WHERE letterboxd_uri
IS NOT NULL` (dedup do sync; entradas manuais sem URI não são afetadas) · `idx_movies_tmdb` ·
`idx_movies_status` · `idx_movies_deleted` · `idx_movies_last_watched`.

### `diary_entries`

Diário de sessões — uma linha por **vez** que um filme foi assistido (suporta rewatch).
Denormaliza `movie_title` para listar sem JOIN (mesmo padrão de `reading_logs` da Frieren).

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | UUID. |
| `movie_id` | TEXT | NÃO | — | **FK** → `movies(id)`. |
| `movie_title` | TEXT | SIM | — | Título denormalizado. |
| `watched_date` | DATE | NÃO | — | Data da sessão. |
| `rating` | NUMERIC(2,1) | SIM | — | Nota daquela sessão (NULL = assistiu sem avaliar). |
| `rewatch` | BOOLEAN | SIM | `FALSE` | TRUE se já havia sessão anterior do mesmo filme. |
| `review` | TEXT | SIM | — | Texto da review (Letterboxd ou manual). |
| `tags` | TEXT[] | SIM | — | Tags da sessão. |
| `letterboxd_uri` | TEXT | SIM | — | URI do filme (dedup junto com `watched_date`). |
| `source` | TEXT | SIM | — | `manual` \| `letterboxd_rss` \| `letterboxd_csv`. |
| `created_at` | TIMESTAMPTZ | SIM | `NOW()` | Criação. |

**Índices:** `idx_diary_dedup` — **único parcial** em `(letterboxd_uri, watched_date) WHERE
letterboxd_uri IS NOT NULL` (mesma URI + mesma data = mesma sessão; sessões manuais podem repetir
o dia) · `idx_diary_movie` · `idx_diary_watched`.

**Contexto da sessão:** `watch_location_id` é uma FK opcional para `movie_watch_locations(id)` com `ON DELETE SET NULL`; acompanhantes usam `person_links` da Komi com `entity_type='movie_diary_entry'`.

### `movie_diary_removed`

Sessões apagadas ou mudadas de dia na Akane. Permite desfazer a exclusão e impede o Letterboxd de trazê-las de volta. Criada no primeiro uso por `agents/akane/diary_undo.py`.

| Coluna | Tipo | Descrição |
|---|---|---|
| `diary_id` | `TEXT` PK | ID da sessão apagada, ou `moved-…` quando ela só mudou de dia |
| `movie_id` | `TEXT` | Filme da sessão |
| `watched_date` | `DATE` | Dia em que ela estava |
| `letterboxd_uri` | `TEXT` | Endereço no Letterboxd |
| `entry` | `JSONB` | Sessão, pessoas e contagem do filme; `NULL` se só mudou de dia |
| `created_at` | `TIMESTAMPTZ` | Quando foi guardada |

### `movie_watch_locations`

Locais reutilizáveis de sessão. O nome normalizado elimina duplicatas por caixa, acento e espaços.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | UUID gerado no código. |
| `name` | TEXT | NÃO | — | Nome de exibição do local. |
| `normalizado` | TEXT | NÃO | — | Nome sem caixa/acentos, único. |
| `kind` | TEXT | NÃO | — | `cinema` ou `streaming` (CHECK). |
| `created_at` | TIMESTAMPTZ | SIM | `NOW()` | Criação. |
| `updated_at` | TIMESTAMPTZ | SIM | `NOW()` | Última atualização. |

### `akane_cinemas`

Cinemas favoritos onde a Akane procura sessões (spec 086). `UNIQUE (source, external_id)`.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | Id interno. |
| `source` | TEXT | NÃO | `'ingresso'` | Fonte de programação (`showtimes/sources.py`). |
| `external_id` | TEXT | NÃO | — | Id do cinema na fonte (ex.: `409`). |
| `city_id` | TEXT | NÃO | `'1'` | Cidade na fonte (1 = São Paulo na Ingresso.com). |
| `name` | TEXT | NÃO | — | Nome oficial. |
| `alias` | TEXT | SIM | — | Apelido curto para filtrar ("eldorado"). |
| `chain` | TEXT | SIM | — | Rede ("Cinemark"). |
| `active` | BOOLEAN | NÃO | `TRUE` | FALSE = não consultar. |
| `created_at` | TIMESTAMPTZ | NÃO | `NOW()` | Criação. |

### `akane_showtime_alerts`

Controle do aviso "entrou em cartaz" (job `akane_em_cartaz`): um filme por linha.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `movie_id` | TEXT | PK | — | FK `movies(id)` com `ON DELETE CASCADE`. |
| `first_seen_on` | DATE | NÃO | — | Primeira vez avisado/visto em cartaz. |
| `last_seen_on` | DATE | NÃO | — | Última vez visto em cartaz (>30 dias fora → pode avisar de novo). |
| `notified_at` | TIMESTAMPTZ | SIM | — | Quando o aviso foi enviado. |

### `movie_lists`

Coleções temáticas estilo Letterboxd ("Melhores de 2024"). Espelha `shelves` da Frieren.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | UUID | PK | `gen_random_uuid()` | ID gerado pelo banco. |
| `name` | TEXT | NÃO | — | Nome da lista. |
| `description` | TEXT | NÃO | `''` | Descrição. |
| `accent` | TEXT | SIM | — | Cor de acento OKLCH para o card da lista. |
| `ranked` | BOOLEAN | SIM | `FALSE` | Lista ordenada (ranking), como no Letterboxd. |
| `created_at` | TIMESTAMPTZ | NÃO | `NOW()` | Criação. |

### `movie_list_items`

Ligação N:N entre filmes e listas (espelha `book_shelves` da Frieren).

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `movie_id` | TEXT | PK (composta) | — | **FK** → `movies(id)` `ON DELETE CASCADE`. |
| `list_id` | UUID | PK (composta) | — | **FK** → `movie_lists(id)` `ON DELETE CASCADE`. |
| `position` | INTEGER | SIM | — | Ordem na lista (para listas *ranked*). |

**Chave primária:** `(movie_id, list_id)`. **Índices:** `idx_list_items_list` em `(list_id)`.

### `movie_vault_items`

Cofre de conteúdos: links salvos **sobre** um filme (vídeos-ensaio, artigos, críticas).

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | UUID. |
| `movie_id` | TEXT | NÃO | — | **FK** → `movies(id)` `ON DELETE CASCADE`. |
| `type` | TEXT | NÃO | — | `video` \| `article` \| `essay` \| `review`. |
| `title` | TEXT | NÃO | — | Título do conteúdo. |
| `url` | TEXT | SIM | — | URL (opcional — alguns itens são só título/anotação). |
| `source` | TEXT | SIM | — | Domínio exibido (ex.: youtube.com). |
| `created_at` | TIMESTAMPTZ | SIM | `NOW()` | Criação. |

**Índices:** `idx_vault_movie` em `(movie_id)`.

### `movie_people`

Direção, elenco e equipe-chave de cada filme (local ao domínio de filmes).

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | UUID. |
| `movie_id` | TEXT | NÃO | — | **FK** → `movies(id)` `ON DELETE CASCADE`. |
| `name` | TEXT | NÃO | — | Nome da pessoa (ex.: Satoshi Kon). |
| `normalizado` | TEXT | NÃO | — | Minúsculo sem acento — dedup e fuzzy. |
| `role` | TEXT | SIM | — | Papel (Direção, Roteiro, Fotografia, etc.). |
| `is_person_tag` | BOOLEAN | SIM | `FALSE` | TRUE se também é etiqueta de pessoa em `movies.tags`. |
| `person_id` | TEXT | SIM | — | **Reservado** (sempre NULL por enquanto) — FK futura para `people(id)` da Komi. |

**Índices:** `idx_people_movie` em `(movie_id)` · `idx_people_norm` em `(normalizado)`.

### `movie_favorites`

Vitrine do perfil: os 4 (ou menos) filmes em destaque. Persistida no servidor (não em
localStorage) para paridade de canais; `set_favorites()` substitui o conjunto inteiro em transação.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `movie_id` | TEXT | PK | — | **FK** → `movies(id)` `ON DELETE CASCADE`. |
| `position` | INTEGER | NÃO | — | Ordem na vitrine (0–3). |

---

## 7. Domínio Marin — Animes

Fonte: `agents/marin/schema_pg.sql` (spec 021 — as 4 tabelas nascem de uma vez). IDs são `TEXT`
(UUID gerado no código), exceto `mal_sync_state` (singleton com `id = 1`).

### `anime`

Catálogo de animes. Dedup principal por `mal_id` (quando o anime foi encontrado no MyAnimeList).

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | UUID gerado no código. |
| `mal_id` | INTEGER | SIM | — | ID no MyAnimeList — dedup e ponto de sync. |
| `anilist_id` | INTEGER | SIM | — | ID no AniList (resolvido via GraphQL). |
| `tmdb_id` | INTEGER | SIM | — | ID no TMDB (resolvido via bridge ARM). |
| `title` | TEXT | NÃO | — | Título de exibição (pt-BR ou romaji). |
| `title_english` | TEXT | SIM | — | Título em inglês (Jikan). |
| `title_japanese` | TEXT | SIM | — | Título em japonês. |
| `normalizado` | TEXT | NÃO | — | Minúsculo sem acentos — busca fuzzy. |
| `media_type` | TEXT | SIM | — | `tv` \| `movie` \| `ova` \| `special` \| `ona`. |
| `season` | TEXT | SIM | — | Temporada de estreia (ex.: "winter 2024"). |
| `studio` | TEXT | SIM | — | Estúdio de animação principal. |
| `episodes_total` | INTEGER | SIM | — | Total de episódios; NULL se em exibição/indefinido. |
| `episodes_watched` | INTEGER | NÃO | `0` | Soma dos `episodes_count` de todos os `watch_logs`. |
| `status` | TEXT | NÃO | `'quero_assistir'` | `assistindo` \| `completo` \| `quero_assistir` \| `pausado` \| `abandonado`. |
| `airing_status` | TEXT | SIM | — | `no_ar` \| `finalizado` \| `nao_lancado`. |
| `score` | NUMERIC(3,1) | SIM | — | Nota do usuário 0.0–10.0 (escala MAL, meia nota). |
| `poster_url` | TEXT | SIM | — | URL do pôster (CDN do MAL via Jikan). |
| `banner_url` | TEXT | SIM | — | URL do banner de alta resolução (AniList/TMDB). |
| `overview` | TEXT | SIM | — | Sinopse (truncada em 2000 chars). |
| `genres` | TEXT[] | SIM | — | Gêneros. |
| `tags` | TEXT[] | SIM | — | Tags livres do usuário. |
| `notes` | TEXT | SIM | — | Anotações soltas (≠ `watch_logs.notes`, que é por sessão). |
| `date_started` | DATE | SIM | — | Data da primeira sessão (inferida pelo `log_watch`). |
| `date_finished` | DATE | SIM | — | Data em que `episodes_watched >= episodes_total` (inferida). |
| `source` | TEXT | SIM | — | `manual` \| `mal_sync` \| `jikan`. |
| `mal_updated_at` | TIMESTAMPTZ | SIM | — | `list_status.updated_at` do MAL — habilita o *delta sync*. |
| `local_updated_at` | TIMESTAMPTZ | SIM | — | Última mutação **local** (log/status/nota); decide o vencedor de um conflito com o MAL (spec 053). |
| `liked` | BOOLEAN | NÃO | `FALSE` | Coração ("Curti") — spec 074. |
| `date_abandoned` | DATE | SIM | — | Dia local (America/Sao_Paulo) em que o anime foi abandonado; gravada ao entrar em `abandonado` e limpa ao sair. Alimenta "dropados no período" das estatísticas — spec 074. |
| `created_at` | TIMESTAMPTZ | NÃO | `NOW()` | Criação. |
| `updated_at` | TIMESTAMPTZ | NÃO | `NOW()` | Atualização. |
| `deleted` | BOOLEAN | NÃO | `FALSE` | *Soft delete*. |

**Índices:** `idx_anime_mal` — **único parcial** em `(mal_id) WHERE mal_id IS NOT NULL` (dedup do
sync; entradas manuais sem `mal_id` convivem) · `idx_anime_tmdb` · `idx_anime_status` ·
`idx_anime_deleted` · `idx_anime_norm` · `idx_anime_airing_status`.

### `watch_logs`

Diário de sessões de episódios — uma linha por sessão (suporta rewatch, sem índice único).

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | UUID. |
| `anime_id` | TEXT | NÃO | — | **FK** → `anime(id)`. |
| `anime_title` | TEXT | SIM | — | Título denormalizado (lista o diário sem JOIN). |
| `watched_date` | DATE | NÃO | — | Data da sessão. |
| `ep_start` | INTEGER | SIM | — | Primeiro episódio da sessão. |
| `ep_end` | INTEGER | SIM | — | Último episódio da sessão. |
| `episodes_count` | INTEGER | SIM | — | Episódios assistidos na sessão (`ep_end - ep_start + 1` ou manual). |
| `rating` | NUMERIC(3,1) | SIM | — | Nota da sessão 0.0–10.0 (NULL = sem avaliação). |
| `notes` | TEXT | SIM | — | Observações da sessão. |
| `source` | TEXT | SIM | — | `manual` \| `mal_sync`. |
| `created_at` | TIMESTAMPTZ | NÃO | `NOW()` | Criação. |

**Índices:** `idx_logs_anime` em `(anime_id)` · `idx_logs_date` em `(watched_date)`.

### `episodes`

Cache *best-effort* de metadados por episódio (alimentado por Jikan + AniList + TMDB). Pode estar
incompleto para séries longas ou sem dados nas APIs.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | UUID. |
| `anime_id` | TEXT | NÃO | — | **FK** → `anime(id)` `ON DELETE CASCADE`. |
| `number` | INTEGER | NÃO | — | Número do episódio dentro da série. |
| `title` | TEXT | SIM | — | Título do episódio (Jikan). |
| `aired` | DATE | SIM | — | Data de lançamento. |
| `synopsis` | TEXT | SIM | — | Sinopse (truncada em 2000 chars). |
| `thumbnail_url` | TEXT | SIM | — | Still do episódio (TMDB, `w780`). |
| `airing_status` | TEXT | SIM | `'agendado'` | `lancado` (aired ≤ hoje) \| `agendado` (aired > hoje). |
| `watched` | BOOLEAN | NÃO | `FALSE` | TRUE quando marcado como assistido pelo `log_watch`. |
| `watched_date` | DATE | SIM | — | Quando foi marcado como assistido. |

**Constraints:** `UNIQUE(anime_id, number)` — permite upsert sem duplicar.
**Índices:** `idx_eps_anime` · `idx_eps_airing` em `(aired, airing_status)` · `idx_eps_watched`
em `(anime_id, watched)`.

### `anime_lists` e `anime_list_items`

Coleções nomeadas de animes (spec 054), na mesma forma de `movie_lists`/`movie_list_items`.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `anime_lists.id` | UUID | PK | `gen_random_uuid()` | PK própria. |
| `anime_lists.name` | TEXT | NÃO | — | Nome da lista. |
| `anime_lists.description` | TEXT | NÃO | `''` | Descrição opcional. |
| `anime_lists.accent` | TEXT | SIM | — | Cor de destaque. |
| `anime_lists.ranked` | BOOLEAN | NÃO | `FALSE` | `TRUE` = ranking (a posição importa). |
| `anime_list_items.anime_id` | TEXT | NÃO | — | **FK** → `anime(id)` `ON DELETE CASCADE`. |
| `anime_list_items.list_id` | UUID | NÃO | — | **FK** → `anime_lists(id)` `ON DELETE CASCADE`. |
| `anime_list_items.position` | INTEGER | SIM | — | Posição na lista (ranking). |

**Constraints:** PK composta `(anime_id, list_id)`. **Índice:** `idx_anime_list_items_list`.

### `anime_favorites`

Vitrine de até 4 favoritos do Início da Marin (spec 074; antes vivia só no `localStorage` do navegador).
`set_favorites()` substitui o conjunto inteiro numa transação e recusa mais de 4 ou repetidos.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `anime_id` | TEXT | PK | — | **FK** → `anime(id)` `ON DELETE CASCADE`. |
| `position` | INTEGER | NÃO | — | Ordem na vitrine (0 a 3). |

> Anime apagado (soft delete) some da vitrine na leitura e volta a ela se for restaurado.

### `mal_sync_state`

Tabela **singleton** (só existe a linha `id = 1`, garantido por `CHECK (id = 1)`): tokens OAuth do
MyAnimeList + timestamp do último sync. Os tokens vivem no banco (não em arquivo) porque o
container não preserva arquivos entre redeploys.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | INTEGER | PK | `1` | Sempre 1 — `CHECK (id = 1)` impede uma segunda linha. |
| `access_token` | TEXT | SIM | — | Token de acesso OAuth atual (expira em ~1h). |
| `refresh_token` | TEXT | SIM | — | Token de refresh — rotacionado a cada uso pelo MAL. |
| `expires_at` | TIMESTAMPTZ | SIM | — | Quando o `access_token` expira. |
| `last_sync_at` | TIMESTAMPTZ | SIM | — | Último sync bem-sucedido — base do *delta sync*. |
| `updated_at` | TIMESTAMPTZ | NÃO | `NOW()` | Última atualização da linha. |

> **Seed:** o schema insere a linha `id = 1` vazia com `ON CONFLICT DO NOTHING` — reaplicar o
> schema nunca sobrescreve tokens já gravados.

---

## 8. Domínio Mai — Séries de TV

Fonte: `agents/mai/schema_pg.sql` (spec 022 — as 4 tabelas nascem de uma vez). IDs são `TEXT`
(UUID gerado no código). As tabelas `series_episodes` e `series_watch_logs` levam o prefixo
`series_` para **não colidir** com `episodes` e `watch_logs` da Marin (o banco é compartilhado).

### `series`

Catálogo de séries de TV. Dedup por `tmdb_id` quando disponível.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | UUID gerado no código. |
| `tmdb_id` | INTEGER | SIM | — | ID da série no TMDB — dedup e metadados. |
| `imdb_id` | TEXT | SIM | — | IMDb ID (`tt...`), via TMDB `external_ids`. |
| `title` | TEXT | NÃO | — | Título de exibição (pt-BR quando disponível). |
| `title_original` | TEXT | SIM | — | Título no idioma de origem. |
| `normalizado` | TEXT | NÃO | — | Minúsculo sem acentos — busca fuzzy. |
| `first_air_date` | DATE | SIM | — | Data do primeiro episódio exibido. |
| `last_air_date` | DATE | SIM | — | Data do último episódio; NULL se em exibição. |
| `series_status` | TEXT | SIM | — | `no_ar` \| `finalizada` \| `cancelada` \| `nao_lancada` (do TMDB). |
| `network` | TEXT | SIM | — | Rede/plataforma principal (ex.: "Netflix"). |
| `seasons_count` | INTEGER | SIM | — | Total de temporadas (atualizado no sync). |
| `episodes_count` | INTEGER | SIM | — | Total de episódios da série. |
| `episodes_watched` | INTEGER | NÃO | `0` | Acumulador de episódios assistidos. |
| `status` | TEXT | NÃO | `'quero_assistir'` | `quero_assistir` \| `assistindo` \| `concluida` \| `pausada` \| `abandonada`. |
| `rating` | NUMERIC(2,1) | SIM | — | Nota 0.5–5.0 em passos de 0.5 (escala Letterboxd). |
| `rating_source` | TEXT | SIM | — | `own` quando dada manualmente; NULL sem nota. |
| `poster_url` | TEXT | SIM | — | Pôster TMDB (`w500`); NULL → pôster tipográfico na UI. |
| `backdrop_url` | TEXT | SIM | — | Backdrop TMDB (`w1280`); NULL → gradiente na UI. |
| `overview` | TEXT | SIM | — | Sinopse (truncada em 2000 chars). |
| `genres` | TEXT[] | SIM | — | Gêneros. |
| `tags` | TEXT[] | SIM | — | Tags livres do usuário. |
| `notes` | TEXT | SIM | — | Anotações sobre a série inteira (≠ review por sessão). |
| `date_started` | DATE | SIM | — | Primeira sessão (inferida pelo `log_watch`). |
| `date_finished` | DATE | SIM | — | Quando `episodes_watched >= episodes_count` (inferida). |
| `date_abandoned` | DATE | SIM | — | Dia em que virou `abandonada`; limpa ao sair dessa situação (spec 106). |
| `source` | TEXT | SIM | — | `manual` \| `tmdb_sync`. |
| `created_at` | TIMESTAMPTZ | NÃO | `NOW()` | Criação. |
| `updated_at` | TIMESTAMPTZ | NÃO | `NOW()` | Atualização. |
| `deleted` | BOOLEAN | NÃO | `FALSE` | *Soft delete* (preserva os `series_watch_logs`). |

**Índices:** `idx_series_tmdb` — **único parcial** em `(tmdb_id) WHERE tmdb_id IS NOT NULL` ·
`idx_series_status` · `idx_series_deleted` · `idx_series_norm`.

### `series_favorites` *(spec 106)*

Até 4 séries favoritas do Início da Mai. Antes ficavam só no navegador.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `series_id` | TEXT | PK | — | **FK** → `series(id)`. |
| `position` | INTEGER | NÃO | — | Ordem na prateleira. |

### `seasons`

Cache de metadados de temporadas (alimentado pelo TMDB). Temporadas especiais
(`season_number = 0`, "Specials") são excluídas na camada de aplicação.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | UUID. |
| `series_id` | TEXT | NÃO | — | **FK** → `series(id)`. |
| `season_number` | INTEGER | NÃO | — | Número da temporada (sempre ≥ 1). |
| `name` | TEXT | SIM | — | Nome da temporada. |
| `episode_count` | INTEGER | SIM | — | Total de episódios da temporada. |
| `air_date` | DATE | SIM | — | Data de estreia da temporada. |
| `overview` | TEXT | SIM | — | Sinopse (frequentemente NULL no TMDB). |
| `poster_url` | TEXT | SIM | — | Pôster específico da temporada. |

**Constraints:** `UNIQUE(series_id, season_number)` — habilita o upsert.
**Índices:** `idx_seasons_series` em `(series_id)` · `idx_seasons_air` em `(air_date)`.

### `series_episodes`

Cache *best-effort* de metadados de episódios (TMDB).

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | UUID. |
| `series_id` | TEXT | NÃO | — | **FK** → `series(id)` `ON DELETE CASCADE`. |
| `season_number` | INTEGER | NÃO | — | Temporada (denormalizada — evita JOIN em `seasons`). |
| `episode_number` | INTEGER | NÃO | — | Número do episódio dentro da temporada. |
| `title` | TEXT | SIM | — | Título do episódio. |
| `air_date` | DATE | SIM | — | Data de exibição; NULL se não anunciado. |
| `overview` | TEXT | SIM | — | Sinopse (truncada em 2000 chars). |
| `still_url` | TEXT | SIM | — | Still/screenshot do episódio (TMDB, `w780`). |
| `airing_status` | TEXT | SIM | — | `lancado` \| `agendado` \| NULL (data desconhecida) — derivado de `air_date`. |
| `watched` | BOOLEAN | NÃO | `FALSE` | TRUE quando o usuário logou o episódio como assistido. |
| `watched_date` | DATE | SIM | — | Quando foi marcado como assistido. |

**Constraints:** `UNIQUE(series_id, season_number, episode_number)` — habilita o upsert.
**Índices:** `idx_eps_series` · `idx_eps_air` em `(air_date, airing_status)` · `idx_eps_watched`
em `(series_id, season_number, watched)`.

### `series_watch_logs`

Diário de sessões de episódios — uma linha por sessão (suporta rewatch, sem índice único).
Fonte de verdade para `series.episodes_watched` (recomputado via `COUNT`, nunca `+1`).

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | UUID. |
| `series_id` | TEXT | NÃO | — | **FK** → `series(id)`. |
| `series_title` | TEXT | SIM | — | Título denormalizado (lista o diário sem JOIN). |
| `watched_date` | DATE | NÃO | — | Data da sessão. |
| `season_number` | INTEGER | SIM | — | Temporada assistida (NULL = sessão sem temporada definida). |
| `ep_start` | INTEGER | SIM | — | Primeiro episódio da sessão. |
| `ep_end` | INTEGER | SIM | — | Último episódio da sessão. |
| `episodes_count` | INTEGER | SIM | — | Episódios assistidos na sessão. |
| `rating` | NUMERIC(2,1) | SIM | — | Nota da sessão 0.5–5.0 (NULL = sem avaliação). |
| `review` | TEXT | SIM | — | Impressões da sessão (≠ `series.notes`, que é atemporal). |
| `source` | TEXT | SIM | — | Origem do registro (ex.: `manual`). |
| `created_at` | TIMESTAMPTZ | NÃO | `NOW()` | Criação. |

**Índices:** `idx_wlogs_series` em `(series_id)` · `idx_wlogs_date` em `(watched_date)`.

**Colunas de rewatch (reassistida):** `cycle` INTEGER NOT NULL DEFAULT 1 (rodada em que a sessão foi feita) e
`is_rewatch` BOOLEAN NOT NULL DEFAULT FALSE. Índice `idx_wlogs_series_cycle` em `(series_id, cycle)`.

**Colunas de rewatch em `series`:** `is_rewatching` BOOLEAN NOT NULL DEFAULT FALSE (a série segue `concluida`
enquanto reassiste), `rewatch_count` INTEGER NOT NULL DEFAULT 0, `current_cycle` INTEGER NOT NULL DEFAULT 1
(`episodes_watched` guarda o progresso só da rodada ativa) e `rewatch_dates` DATE[] NOT NULL DEFAULT `'{}'`.

### `series_episode_watches`

Caixas marcadas de episódios **nas rodadas de rewatch** (`cycle > 1`). Existe para a reassistida não mexer em
`series_episodes.watched`, que continua guardando a 1ª assistida. Fonte: `agents/mai/schema_pg.sql`.

| Coluna | Tipo | Nulo? | Padrão | Descrição |
|---|---|---|---|---|
| `series_id` | TEXT | NÃO | — | **PK (1/4)** · **FK** → `series(id)` `ON DELETE CASCADE`. |
| `cycle` | INTEGER | NÃO | — | **PK (2/4)** · rodada de rewatch. |
| `season_number` | INTEGER | NÃO | — | **PK (3/4)** · temporada. |
| `episode_number` | INTEGER | NÃO | — | **PK (4/4)** · episódio. |
| `watched_date` | DATE | SIM | — | Dia em que foi marcado nessa rodada. |

**Índices:** `idx_ep_watches_cycle` em `(series_id, cycle, season_number)`.

---

## 9. Domínio Komi — Pessoas

Fonte: `agents/komi/schema_pg.sql` (spec 014; reformado na **spec 077**). `people.id` é `TEXT` (UUID gerado no
código, padrão Nami/Frieren); as demais tabelas usam `SERIAL`. O schema é **idempotente** e também é aplicado
sob demanda por `agents/komi/schema.py::ensure_schema()` (lock consultivo + `lock_timeout` de 5 s), então um
agente que só importa `agents.komi` nunca encontra tabela faltando. Etapas de **dados** (não de estrutura) ficam
em `scripts/migrate_komi_ds.py` e são registradas em `komi_migrations`.

### `people`

Identidade canônica de cada pessoa. Os três nomes têm uma coluna `_norm` (minúsculo, sem acento, gerada no
código) que é a chave de resolução: **Nome, Apelido, Nome completo e "outras formas" resolvem a mesma pessoa em
qualquer agente**, por isso nenhum deles pode colidir com o de outra pessoa viva (checado pela aplicação).

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | UUID gerado no código. |
| `name` | TEXT | NÃO | — | **Nome** — o que o dono escolhe; aparece em todo lugar. |
| `normalizado` | TEXT | NÃO | — | `name` normalizado. |
| `nickname` | TEXT | SIM | — | **Apelido** *(spec 077)*. |
| `nickname_norm` | TEXT | SIM | — | Apelido normalizado. |
| `full_name` | TEXT | SIM | — | **Nome completo** *(spec 077)*. |
| `full_name_norm` | TEXT | SIM | — | Nome completo normalizado. |
| `relationship` | TEXT | SIM | — | Texto livre: "mãe", "colega de equipe". |
| `category` | TEXT | SIM | `'outros'` | **Slug** de `person_categories` (relacionamento). |
| `context` | TEXT | NÃO | `'personal'` | Espaço da pessoa: `personal` \| `work` \| `both` (CHECK) *(spec 077)*. A Kaguya filtra por ele (`people_space.py`). |
| `phone` / `email` / `instagram` / `telegram` | TEXT | SIM | — | Contatos. |
| `city` | TEXT | SIM | — | Cidade. |
| `avatar_url` | TEXT | SIM | — | URL do avatar; a UI cai para iniciais se NULL. |
| `birth_day` | SMALLINT | SIM | — | Dia do aniversário *(spec 077)*. |
| `birth_month` | SMALLINT | SIM | — | Mês do aniversário. |
| `birth_year` | SMALLINT | SIM | — | Ano (opcional: sem ele não há idade). |
| `birthday_remind_days` | INT | SIM | `1` | Dias antes para lembrar; `0` = no dia; `NULL` = sem lembrete. |
| `notes` | TEXT | SIM | — | **Legado**: a migração 077 move o conteúdo para `person_notes` (`nota`, pessoal). |
| `merged_into` | TEXT | SIM | — | Se a pessoa foi absorvida numa mescla, o id de quem ficou (rastro; impede restaurar). |
| `created_at` / `updated_at` | TIMESTAMPTZ | SIM | `NOW()` | Criação / atualização. |
| `deleted` | BOOLEAN | SIM | `FALSE` | *Soft delete* — nunca apaga fisicamente. |

**Constraints:** `people_context_check` (`context` válido) · `people_birth_check` (dia e mês juntos; ano só com
dia/mês; faixas 1–12 e 1–31 — dia 31 em mês de 30 dias é barrado pela aplicação).
**Índices:** `idx_people_normalizado_vivo` e `idx_people_nickname_vivo` — **únicos parciais**
(`WHERE deleted = FALSE`) · `idx_people_fullname_norm` · `idx_people_context` · `idx_people_deleted`.

### `person_categories`

**Relacionamentos** (família, amigos…) como lista configurável *(spec 077)*. Semeada com Família / Amigos /
Trabalho / Outros (`ON CONFLICT DO NOTHING`: renomear ou arquivar não é desfeito). `people.category` guarda o `slug`.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | ID. |
| `slug` | TEXT | NÃO, **UNIQUE** | — | Chave estável (`familia`, `amigos`…). |
| `label` | TEXT | NÃO | — | Nome mostrado. |
| `icon` | TEXT | NÃO | `'person'` | Nome do registro de ícones do Design System. |
| `position` | INT | NÃO | `0` | Ordem no menu. |
| `archived` | BOOLEAN | NÃO | `FALSE` | Arquivado (a aplicação pede para onde mover as pessoas). |

### `person_aliases`

"Outras formas" de chamar — nomes alternativos que resolvem para a mesma pessoa ("Betinha" → Beatriz). Mostradas só
em "Mais detalhes"; o Apelido principal é `people.nickname`.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | ID. |
| `person_id` | TEXT | NÃO | — | **FK** → `people(id)` `ON DELETE CASCADE`. |
| `alias` | TEXT | NÃO | — | Como exibido. |
| `normalizado` | TEXT | NÃO | — | Normalizado (chave de busca). |

**Índices:** `idx_alias_normalizado` — **único GLOBAL** em `(normalizado)` · `idx_alias_person`.

### `person_dates`

**Outras** datas importantes (casamento, formatura…). **O aniversário não mora aqui**: é campo de `people`
(a migração 077 trouxe os antigos para lá). Nada disso vira tarefa: aparece no Calendar Hub da Kaguya como evento.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | ID. |
| `person_id` | TEXT | NÃO | — | **FK** → `people(id)` `ON DELETE CASCADE`. |
| `label` | TEXT | NÃO | — | "casamento", "formatura"… |
| `date` | DATE | NÃO | — | A data. |
| `recurring` | BOOLEAN | SIM | `TRUE` | Repete todo ano? |
| `remind_days_before` | INT | SIM | `1` | Dias antes do lembrete; `0` = no dia; `NULL` = sem lembrete *(spec 077)*. |

**Índices:** `idx_dates_person` em `(person_id)`.

### `person_links`

Vínculo **polimórfico** N:N entre uma pessoa e um item de qualquer agente. Não há FK de banco para o item (IDs de
origem com tipos divergentes), então `entity_id` é `TEXT` e a integridade é da aplicação (`integration.py`).

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | ID. |
| `person_id` | TEXT | NÃO | — | **FK** → `people(id)` `ON DELETE CASCADE`. |
| `entity_type` | TEXT | NÃO | — | Tipo **livre**, validado só por formato (`^[a-z][a-z0-9_]{1,40}$`): `transaction`, `task`, `book`, `journal_bullet`, `journal_letter`, `movie_diary_entry`… Agente novo cria o seu *(spec 077 removeu o CHECK com lista fixa)*. |
| `entity_id` | TEXT | NÃO | — | ID do item vinculado. |
| `created_at` | TIMESTAMPTZ | SIM | `NOW()` | Criação do vínculo. |

**Constraints:** `uq_person_link UNIQUE (person_id, entity_type, entity_id)` · `person_links_entity_type_format`.
**Índices:** `idx_links_entity` em `(entity_type, entity_id)` · `idx_links_person` em `(person_id)`.

### `person_notes` *(spec 077)*

Anotações da pessoa. A IA pode **sugerir** (`source='ia'`, `status='sugerida'`, com os backlinks de origem em
`source_refs`); nada vira `ativa` sem o dono aceitar. `descartada` fica guardada (`text_norm`) para a IA não repetir.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | ID. |
| `person_id` | TEXT | NÃO | — | **FK** → `people(id)` `ON DELETE CASCADE`. |
| `kind` | TEXT | NÃO | `'nota'` | `presente` \| `gosta` \| `nao_gosta` \| `nota` (CHECK). |
| `context` | TEXT | NÃO | `'personal'` | `personal` \| `work` (CHECK) — nunca `both`. |
| `text` / `text_norm` | TEXT | NÃO | — | Texto e versão normalizada (anti-repetição). |
| `source` | TEXT | NÃO | `'manual'` | `manual` \| `ia`. |
| `source_refs` | JSONB | NÃO | `'[]'` | Backlinks que originaram a sugestão. |
| `status` | TEXT | NÃO | `'ativa'` | `ativa` \| `sugerida` \| `descartada`. |
| `created_at` / `updated_at` | TIMESTAMPTZ | SIM | `NOW()` | Datas. |
| `deleted` | BOOLEAN | SIM | `FALSE` | Soft delete (a lixeira tem Desfazer). |

**Índices:** `idx_person_notes_person` em `(person_id) WHERE deleted = FALSE`.

### `person_interactions` *(spec 077)*

"Falei com fulano": alimenta "sem contato há N dias", o heatmap das estatísticas e a Memória.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | ID. |
| `person_id` | TEXT | NÃO | — | **FK** → `people(id)` `ON DELETE CASCADE`. |
| `kind` | TEXT | NÃO | `'outro'` | `mensagem` \| `ligacao` \| `encontro` \| `video` \| `outro` (CHECK). |
| `context` | TEXT | NÃO | `'personal'` | `personal` \| `work` (CHECK). |
| `happened_at` | TIMESTAMPTZ | NÃO | `NOW()` | Quando foi (o dia local usa `AT TIME ZONE 'America/Sao_Paulo'`). |
| `note` | TEXT | SIM | — | Uma linha sobre o contato. |
| `created_at` | TIMESTAMPTZ | SIM | `NOW()` | Criação. |
| `deleted` | BOOLEAN | SIM | `FALSE` | Soft delete. |

**Índices:** `idx_person_interactions_person` em `(person_id, happened_at DESC) WHERE deleted = FALSE`.

### `person_memory_summaries` *(spec 077)*

Cache do resumo de IA da Memória. `source_hash` é o hash dos backlinks usados: se a Memória muda, a tela mostra
"desatualizado" em vez de regerar sozinha (e gastar IA).

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `person_id` | TEXT | NÃO | — | **FK** → `people(id)` `ON DELETE CASCADE`. |
| `context` | TEXT | NÃO | `'all'` | `all` \| `personal` \| `work` (CHECK). **PK** `(person_id, context)`. |
| `summary` | JSONB | NÃO | — | `{resumo, pontos[], pendencias[], sugestoes[]}`, cada item com suas fontes. |
| `source_hash` | TEXT | NÃO | — | Impressão digital da Memória usada. |
| `generated_at` | TIMESTAMPTZ | NÃO | `NOW()` | Geração. |

### `person_relation_kinds` / `person_relations` / `person_groups` / `person_group_members` *(spec 077)*

- `person_relation_kinds(slug PK, label, inverse_slug, position)` — tipos configuráveis com inverso
  (`pai_mae` ↔ `filho`; igual ao próprio slug = simétrica). Sementes: irmão, pai/mãe, filho, cônjuge, amigo,
  colega, chefe, subordinado, outra relação.
- `person_relations(id, person_a, person_b, kind, created_at)` — "A é `kind` de B"; só a forma canônica é gravada
  (`CHECK person_a <> person_b`, `UNIQUE (person_a, person_b, kind)`), então o mesmo par nunca aparece duas vezes.
  `person_a`/`person_b` são **FK** → `people(id)` `ON DELETE CASCADE`.
- `person_groups(id, name, normalizado UNIQUE, created_at)` — grupos livres ("turma da faculdade").
- `person_group_members(group_id, person_id)` — **PK composta**; FKs com `CASCADE`; `idx_group_members_person`.

### `komi_migrations` *(spec 077)*

`name TEXT PK`, `applied_at TIMESTAMPTZ` — etapas de **dados** já aplicadas por `scripts/migrate_komi_ds.py`
(`context_from_category`, `nickname_from_alias`, `birthday_from_dates`, `notes_to_person_notes`), para uma etapa
one-time nunca rodar duas vezes e desfazer uma escolha posterior do dono.

> `birthday_sync_links` (Kaguya, spec 026) **não é mais usada**: aniversário deixou de ser tarefa. A tabela fica no
> banco como histórico; o código que a alimentava foi removido.

---

## 10. Domínio Journal — Diário (webapp-only)

Fonte: `agents/journal/tools.py` (função `_ensure_tables()`, roda na importação do módulo). **Não**
faz parte do `setup_schemas.py`. É um domínio **sem agente no Telegram** — só existe pela webapp
(router `webapp/backend/routers/journal.py`). É um *bullet journal* com registro emocional (TCC). IDs
são `SERIAL`.

### `journal_types`

Tipos de diário (pessoal, profissional, viagem…). Vem com o tipo `personal` (id=1) semeado.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | ID. |
| `name` | TEXT | NÃO | — | Nome do tipo. |
| `icon` | TEXT | NÃO | — | Emoji. |
| `color` | TEXT | NÃO | — | Cor (hex). |

### `journal_pages`

Uma página por (tipo, dia).

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | ID. |
| `type_id` | INT | SIM | `1` | **FK** → `journal_types(id)`. |
| `date` | DATE | NÃO | — | Dia da página. |
| `dream` | TEXT | SIM | — | Registro de sonho (adicionado depois via `set_dream`). |
| `font` | TEXT | SIM | — | Fonte do dia: `normal` \| `roteiro` \| `cursiva` (CHECK); NULL = a fonte padrão das preferências (spec 076). |
| `created_at` / `updated_at` | TIMESTAMPTZ | SIM | `NOW()` | Auditoria. |

**Constraints:** `UNIQUE(type_id, date)` — uma página por tipo por dia.
**Spec 076:** ler um dia não cria a página (`get_page`); ela nasce no primeiro registro. "Dia com conteúdo" (Arquivo,
número do dia, heatmap) = bullet não vazio, sonho não vazio, registro emocional ou carta (não apagada). Páginas vazias antigas:
`scripts/cleanup_violet_empty_pages.py`.

### `journal_bullets`

Linhas (bullets) de cada página, com busca full-text em português.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | ID. |
| `page_id` | INT | SIM | — | **FK** → `journal_pages(id)` `ON DELETE CASCADE`. |
| `content` | TEXT | NÃO | `''` | Texto do bullet. |
| `position` | INT | NÃO | — | Ordem na página (esparsa ×1000). |
| `kind` | TEXT | NÃO | `'bullet'` | `bullet`/`highlight`/`dream`/`idea`/`wisdom`/`note` (CHECK). |
| `favorite` | BOOLEAN | NÃO | `FALSE` | Marcado como favorito. |
| `search_vec` | TSVECTOR | — | GERADO | Coluna **gerada** pelo banco a partir de `content` (`to_tsvector('portuguese', content)`). Nunca escrever à mão. |
| `created_at` | TIMESTAMPTZ | SIM | `NOW()` | Criação. |

**Constraints:** `UNIQUE(page_id, position)` (necessário para o upsert por posição).
**Índices:** `idx_bullets_search` — índice GIN sobre `search_vec` (busca full-text rápida).

### `journal_mentions`

`@pessoas` e `#tags` extraídas automaticamente do conteúdo dos bullets.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | ID. |
| `bullet_id` | INT | SIM | — | **FK** → `journal_bullets(id)` `ON DELETE CASCADE`. |
| `kind` | TEXT | NÃO | — | `person` \| `tag` (CHECK). |
| `value` | TEXT | NÃO | — | Nome/tag sem o símbolo (`@`/`#`). Para o token `@[Ana Lima](komi:id)`, o nome inteiro. |
| `person_id` | TEXT | SIM | — | ID da pessoa na Komi quando a menção foi resolvida (token com id ou `@Nome` com match exato e único). Spec 076. |

**Índices:** `idx_mentions_kind_value` em `(kind, value)`; `idx_mentions_person` em `(person_id)`.

### `journal_refs` *(spec 076)*

Itens de outros agentes citados nos bullets com `/` — o token `[Rótulo](agente:tipo:id)` vira uma linha aqui.
Base dos backlinks futuros (ex.: "este filme aparece no diário em 3 dias"). Delete + insert a cada upsert do bullet.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | ID. |
| `bullet_id` | INT | NÃO | — | **FK** → `journal_bullets(id)` `ON DELETE CASCADE`. |
| `agent` | TEXT | NÃO | — | `kaguya` \| `akane` \| `frieren` \| `marin` \| `mai` \| `yato`. |
| `entity_type` | TEXT | NÃO | — | `task`/`habit`/`goal` (Kaguya), `movie`, `book`, `anime`, `series`, `trip`. |
| `entity_id` | TEXT | NÃO | — | ID do item no agente dono (sem FK — polimórfico). |
| `label` | TEXT | NÃO | — | Rótulo escrito no texto. |

**Constraints:** `UNIQUE(bullet_id, agent, entity_type, entity_id)`. **Índices:** `idx_journal_refs_target` em `(agent, entity_type, entity_id)`.

### `journal_emotions`

Vocabulário de emoções (registro emocional TCC). Vem com 8 emoções base semeadas.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | ID. |
| `name` | TEXT | NÃO | — | Nome da emoção. |
| `is_predefined` | BOOLEAN | NÃO | `FALSE` | TRUE nas 8 base da TCC; FALSE nas criadas pelo usuário. |

**Índices:** `idx_emotions_name_lower` — único em `LOWER(name)` (dedupe ignorando caixa).

### `journal_emotion_logs`

Registros de pensamento da TCC, ancorados num dia. **Ortogonais aos bullets** (não contam como
bullet, não afetam heatmap/busca).

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | ID. |
| `page_id` | INT | SIM | — | **FK** → `journal_pages(id)` `ON DELETE CASCADE`. |
| `emotion_id` | INT | SIM | — | **FK** → `journal_emotions(id)`. |
| `intensity` | SMALLINT | NÃO | — | Intensidade 0–10 (CHECK). |
| `situation` | TEXT | SIM | — | Situação que disparou a emoção. |
| `automatic_thought` | TEXT | SIM | — | Pensamento automático. |
| `adaptive_response` | TEXT | SIM | — | Resposta adaptativa (reenquadramento). |
| `reappraised_intensity` | SMALLINT | SIM | — | Intensidade após reavaliar, 0–10 (CHECK). |
| `distortions` | TEXT[] | SIM | — | Distorções cognitivas do pensamento automático (`catastrofizacao`, `leitura_mental`…; catálogo em `agents/journal/emotion_patterns.py`), classificadas best-effort pela IA ao salvar. NULL = ainda não classificado. Spec 076. |
| `created_at` | TIMESTAMPTZ | SIM | `NOW()` | Criação. |

**Índices:** `idx_emotion_logs_page` em `(page_id)`.

### `journal_letters`

Cartas da Violet — texto longo endereçado a alguém, ancorado num dia. Um rascunho (`draft`) é
editável; ao lacrar (`sealed`) a carta vira um registro fechado e imutável. Cartas podem ser
vinculadas a pessoas da Komi (`person_links` com `entity_type = 'journal_letter'`).

**Carta para o futuro:** *escondida* = lacrada, `deliver_on` depois de hoje (America/Sao_Paulo) e `opened_at` vazio
(regra única em `tools.py::_letter_hidden_sql`). Enquanto escondida, as leituras devolvem `body = ''` e `hidden = true`,
e a busca não olha o corpo. **Apagar** só preenche `deleted_at` (os vínculos em `person_links` ficam, para restaurar).

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | ID. |
| `page_id` | INT | SIM | — | **FK** → `journal_pages(id)` `ON DELETE CASCADE`. |
| `recipient` | TEXT | NÃO | — | Destinatário da carta. |
| `title` | TEXT | SIM | — | Título opcional. |
| `body` | TEXT | NÃO | — | Corpo da carta. |
| `status` | TEXT | NÃO | `'draft'` | `draft` (rascunho editável) \| `sealed` (lacrada, imutável) — CHECK. |
| `sealed_at` | TIMESTAMPTZ | SIM | — | Momento em que foi lacrada (NULL enquanto rascunho). |
| `font` | TEXT | NÃO | `'normal'` | Fonte da carta: `normal` \| `roteiro` \| `cursiva` (CHECK). Spec 076. |
| `deliver_on` | DATE | SIM | — | Dia da entrega da carta para o futuro (NULL = carta comum). |
| `opened_at` | TIMESTAMPTZ | SIM | — | Primeira vez que o dono abriu antes da data. |
| `delivered_at` | TIMESTAMPTZ | SIM | — | Quando o aviso de chegada saiu (job `violet_future_letters`). |
| `deleted_at` | TIMESTAMPTZ | SIM | — | Exclusão reversível; preenchido = carta apagada. |
| `created_at` / `updated_at` | TIMESTAMPTZ | SIM | `NOW()` | Auditoria. |

**Índices:** `idx_letters_page` em `(page_id)`.

### `journal_unsaid`

"Não ditos" da Violet — o que a pessoa queria dizer a alguém e não disse, ancorado num dia. Tem motivo
e desfecho. Vinculável a pessoas da Komi (`person_links` com `entity_type = 'journal_unsaid'`); o texto
**nunca** vai para a Memória da Komi nem para o resumo por IA dela (só "Algo não dito · data").

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | ID. |
| `page_id` | INT | SIM | — | **FK** → `journal_pages(id)` `ON DELETE CASCADE`. |
| `recipient` | TEXT | NÃO | — | Para quem (nome da pessoa da Komi ou texto livre). |
| `body` | TEXT | NÃO | — | O que queria dizer. |
| `reason` | TEXT | NÃO | — | `nao_posso` \| `nao_quero` \| `nao_consigo` (CHECK). |
| `why` | TEXT | SIM | — | O que impede de dizer (opcional). |
| `status` | TEXT | NÃO | `'kept'` | `kept` (guardado) \| `said` (acabei falando) \| `let_go` (deixei ir) — CHECK. |
| `outcome_note` | TEXT | SIM | — | Como foi (ao dar o desfecho). |
| `resolved_at` | TIMESTAMPTZ | SIM | — | Quando recebeu o desfecho (NULL se guardado). |
| `created_at` / `updated_at` | TIMESTAMPTZ | SIM | `NOW()` | Auditoria. |

**Índices:** `idx_unsaid_page` em `(page_id)`, `idx_unsaid_status` em `(status)`.

> Os vínculos pessoa ↔ carta usam `person_links` (Komi) com `entity_type = 'journal_letter'`. Desde a
> spec 077 o `entity_type` é livre (só o formato é validado), então o Journal **não altera mais** nenhuma
> constraint da Komi — os vínculos passam por `agents.komi.integration`.

### Avaliação dos Valores — `journal_values_*` *(spec 076, `agents/journal/values.py`)*

#### `journal_values_assessments`

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | ID. |
| `status` | TEXT | NÃO | `'draft'` | `draft` \| `complete` (CHECK). No máximo um rascunho (`uq_values_assessment_draft`). |
| `started_at` | TIMESTAMPTZ | NÃO | `NOW()` | Início. |
| `completed_at` | TIMESTAMPTZ | SIM | — | Conclusão. Refazer cria uma avaliação nova (histórico). |
| `summary_md` | TEXT | SIM | — | Resumo determinístico gravado ao concluir. |

#### `journal_values_areas`

Uma linha por área (12 domínios: `familia`, `intimidade`, `parentalidade`, `amizades`, `carreira`, `educacao`,
`lazer`, `espiritualidade`, `comunidade`, `saude`, `ambiente`, `arte`). **PK** `(assessment_id, domain_key)`,
FK `journal_values_assessments(id) ON DELETE CASCADE`.

| Coluna | Tipo | Nulo? | Descrição |
|---|---|---|---|
| `description` | TEXT | SIM | Fase I — o "você ideal" na área. |
| `narrative` | TEXT | SIM | Fase III — a frase de direção. |
| `skipped` | BOOLEAN | NÃO (`FALSE`) | Área pulada. |
| `possibility`, `importance_now`, `importance_general`, `action`, `satisfaction`, `concern` | SMALLINT | SIM | Fase II — notas 1–10 (CHECK). `action`/`satisfaction` são da semana passada. |

#### `journal_values_commitments`

`id`, `assessment_id` (FK CASCADE), `domain_key`, `text`, `task_id` (INT, tarefa da Kaguya — sem FK), `created_at`.

#### `journal_values_checkins`

Check-in semanal leve: `id`, `week_start` (DATE, segunda), `domain_key`, `action`/`satisfaction` (1–10),
`created_at`. **Constraints:** `UNIQUE(week_start, domain_key)`.

### Tutor de Idiomas — `journal_tutor_*` (dono: agente **Kurisu**, spec 031)

Cross-domain **intencional**: o tutor é a persona da Kurisu aplicada à escrita da Violet, então
as tabelas têm FK para `journal_bullets` mas são **criadas e mantidas por `agents/kurisu/tutor.py`**
(não pelo Journal). Quem compõe os dois domínios é o router do webapp — ver `agents/kurisu/CLAUDE.md`.

#### `journal_tutor_analyses`

Uma linha por análise de escrita pedida.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | ID. |
| `bullet_id` | INT | NÃO | — | **FK** → `journal_bullets(id)` `ON DELETE CASCADE`. |
| `language` | TEXT | NÃO | — | Idioma-alvo (ex.: `'en'`). |
| `original_text` | TEXT | NÃO | — | Instantâneo do texto analisado (não muda se o bullet for editado depois). |
| `corrected_text` | TEXT | NÃO | — | Correção gramatical mínima — alimenta o toggle do bullet. |
| `natural_rewrite` | TEXT | SIM | — | Reescrita natural/idiomática — só exibida no painel de análise. |
| `errors_json` | JSONB | NÃO | `'[]'` | `[{concept_slug, concept_label, wrong, right, explanation, severity}]`. |
| `summary` | TEXT | NÃO | — | Resumo do aprendizado, voz Kurisu, PT-BR. |
| `score` | INT | NÃO | — | Nota 0–100. |
| `created_at` | TIMESTAMPTZ | NÃO | `NOW()` | Criação. |

**Índices:** `idx_tutor_analyses_bullet` em `(bullet_id)`; `idx_tutor_analyses_lang_created` em
`(language, created_at DESC)`.

#### `journal_tutor_events`

Fonte da verdade do progresso — 1 linha por (análise × conceito tocado).

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | ID. |
| `analysis_id` | INT | NÃO | — | **FK** → `journal_tutor_analyses(id)` `ON DELETE CASCADE`. |
| `language` | TEXT | NÃO | — | Denormalizado para consulta por idioma. |
| `concept_slug` | TEXT | NÃO | — | Slug da lista canônica (`CONCEPTS_EN`) ou `'outros'`. |
| `concept_label` | TEXT | NÃO | — | Rótulo PT-BR. |
| `correct` | BOOLEAN | NÃO | — | `TRUE` = usado corretamente · `FALSE` = erro. |
| `created_at` | TIMESTAMPTZ | NÃO | `NOW()` | Herda o momento da análise. |

**Índices:** `idx_tutor_events_series` em `(language, concept_slug, created_at)` — a série
temporal usada pelo motor puro `tutor_mastery.py`.

#### `journal_tutor_skills`

Cache materializado por conceito — recomputado a cada análise, sempre recomputável a partir
dos `events`.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | ID. |
| `language` | TEXT | NÃO | — | Idioma. |
| `concept_slug` | TEXT | NÃO | — | Slug do conceito. |
| `concept_label` | TEXT | NÃO | — | Rótulo PT-BR. |
| `mastery` | REAL | NÃO | `0` | Maestria 0–1 (EMA). |
| `prev_mastery` | REAL | NÃO | `0` | Valor anterior (frase de evolução). |
| `trend` | TEXT | NÃO | `'flat'` | `up` \| `down` \| `flat` — só significativo com `samples >= 3`. |
| `samples` | INT | NÃO | `0` | Total de sinais registrados. |
| `correct` | INT | NÃO | `0` | Quantos foram corretos. |
| `last_seen` | TIMESTAMPTZ | SIM | — | Último aparecimento numa análise. |
| `updated_at` | TIMESTAMPTZ | NÃO | `NOW()` | Auditoria. |

**Constraints:** `UNIQUE(language, concept_slug)`.

#### `journal_tutor_guides`

Guia de estudo direcionável (US4) — no máximo um ativo por idioma.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | ID. |
| `language` | TEXT | NÃO | — | Idioma. |
| `description` | TEXT | NÃO | — | Foco livre (livro/método/tópico). |
| `target_concepts` | JSONB | NÃO | `'[]'` | Slugs-alvo da lista canônica. |
| `active` | BOOLEAN | NÃO | `TRUE` | Só um ativo por idioma. |
| `created_at` / `updated_at` | TIMESTAMPTZ | NÃO | `NOW()` | Auditoria. |

**Índices:** `uq_tutor_guides_active` — único parcial em `(language) WHERE active`, garante
no máximo um guia ativo por idioma. Trocar de guia = desativar o anterior + inserir o novo,
na mesma transação.

---

### `journal_counsel` (spec 061 — Conselho do Dia, cross-domain FK p/ `journal_pages`)

Uma linha por dia (`UNIQUE page_id`) — o conselho gerado pela Violet a partir do RAG da
Kurisu. "Regerar" faz `UPSERT` (`ON CONFLICT (page_id) DO UPDATE`), nunca acumula versões.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | ID interno. |
| `page_id` | INT | NÃO | — | FK `journal_pages(id) ON DELETE CASCADE`, **UNIQUE** — garante uma análise por dia. |
| `mirror` | TEXT | NÃO | — | Bloco "Espelho do dia" — resumo empático do que foi lido. |
| `toolkit_json` | JSONB | NÃO | `'[]'` | Bloco "Da sua base: ferramentas e curadoria" (o centro do produto): `[{titulo, porque, como, exemplo_hoje, lembrete, fonte, uri, origem}]`. `origem ∈ {"base","web"}`, decidida no servidor. |
| `actions_json` | JSONB | NÃO | `'[]'` | Bloco "Ações sugeridas": `[{texto, motivo, task_id}]`. `task_id` começa `null`; preenchido ao converter em tarefa. |
| `signals_json` | JSONB | NÃO | `'{}'` | Snapshot leve do que foi lido na coleta (auditoria/depuração). |
| `used_web` | BOOLEAN | NÃO | `FALSE` | Atalho: `TRUE` se algum item do toolkit veio da busca web complementar. |
| `model` | TEXT | SIM | — | Nome do modelo Gemini usado na síntese. |
| `tokens_in` / `tokens_out` | INT | SIM | — | Soma de `usage_metadata` de **todas** as chamadas Gemini do conselho, quando a SDK devolve a metadata. Exibido pequeno no rodapé do card. |
| `essay_md` | TEXT | SIM | — | **Spec 076** — o conselho em Markdown (800–1.200 palavras) com citações `[N]`. NULL nos conselhos antigos (formato `toolkit_json`). |
| `sources_json` | JSONB | NÃO | `'[]'` | Notas citadas, validadas no servidor: `[{n, fonte, uri, titulo}]`. |
| `digest_json` | JSONB | NÃO | `'{}'` | Resumo estruturado (`humor`, `observacoes`, `principios`, `cobrancas`, `evolucao`, `fontes_citadas`, `recomendacoes`) lido pelos conselhos dos 7 dias seguintes. |
| `created_at` | TIMESTAMPTZ | NÃO | `NOW()` | 1ª geração — preservado nas regenerações. |
| `updated_at` | TIMESTAMPTZ | NÃO | `NOW()` | Atualizado a cada regeneração. |

**Índices:** `idx_counsel_created` em `(created_at DESC)` — serve o histórico e a leitura
dos 3 conselhos anteriores usados para continuidade.

**Sem FK para `tasks`/`habits` (Kaguya)** — lidos por consulta simples, não por relação
declarada (Kaguya não sabe que o conselho existe — Self-Contained Agents).

**Coluna `question` removida (2026-07-27).** O bloco "Pergunta para refletir" foi retirado
do produto — a profundidade foi redirecionada para o toolkit (`exemplo_hoje`/`lembrete`
novos). `_ensure_counsel_tables()` roda `ALTER TABLE ... DROP COLUMN IF EXISTS question`
idempotente para bancos que já tinham a coluna.

### `journal_counsel_draft` *(spec 088 — trechos entregues ao Hermes antes de salvar o conselho)*
`page_id` (INT PK → `journal_pages`, CASCADE), `trechos_json` (JSONB), `created_at`. Apagada quando o conselho é salvo.
`journal_counsel.digest_json.memorias` guarda até 2 observações duráveis por conselho (só dentro da Makima).

### `kaguya_digest_itens` *(spec 088 — memória das sugestões do digest da Kaguya)*
`id`, `suggested_for` (DATE), `task_id` (sem FK), `kind`, `reason`, `modo` (`shadow`|`hermes`), `response`
(`aceitou`|`ignorou`|NULL), `outcome` (`concluida`|`concluida_depois`|`reagendada`|`no_meu_dia`|`sem_mudanca`|NULL),
`outcome_at`, `created_at`; `UNIQUE (suggested_for, task_id)`. Criada sob demanda por `digest_memory.py`; o job `digest_outcomes` (03:50) preenche `outcome`.

### `tasks` — colunas da spec 088
`effort` SMALLINT (1 rápida, 2 média, 3 alta energia; NULL = ainda não sei), `executor` TEXT (`me`|`ai`|`ai_me`, padrão `me`), `deadline_time` TIME (hora do prazo, informativa).

### `journal_counsel_messages` *(conversa sobre o Conselho do Dia — Kurisu, `counsel_chat.py`)*

A conversa do dia com a Violet sobre o conselho: um fio por conselho (= por dia). Criada por
`counsel._ensure_counsel_tables()` (idempotente). Regerar o conselho preserva o `id` da linha de
`journal_counsel` e, se já havia mensagens, insere um `marker` na mesma transação.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | SERIAL | PK | — | ID interno; também a ordem do fio. |
| `counsel_id` | INT | NÃO | — | FK `journal_counsel(id) ON DELETE CASCADE`. |
| `role` | TEXT | NÃO | — | `CHECK IN ('user','violet','marker')` — fala dele, resposta da Violet ou divisória "Conselho regerado". |
| `content_md` | TEXT | NÃO | — | Texto (Markdown na resposta da Violet, com citações `[N]` já validadas). |
| `sources_json` | JSONB | NÃO | `'[]'` | Só `violet`: notas citadas na mensagem, `[{n, fonte, uri, titulo}]` (numeração própria de cada mensagem). |
| `model` | TEXT | SIM | — | Modelo usado na resposta (`VIOLET_MODEL`). |
| `tokens_in` / `tokens_out` | INT | SIM | — | Soma das chamadas Gemini da resposta (buscas + resposta). |
| `created_at` | TIMESTAMPTZ | NÃO | `NOW()` | Quando foi escrita (a UI mostra em America/Sao_Paulo). |

**Índices:** `idx_counsel_msgs` em `(counsel_id, id)`. A mensagem dele e a resposta são gravadas juntas,
numa transação, só depois que a IA respondeu (falha não grava nada).

### `journal_weekly_reviews` *(spec 076 — Revisão semanal, Kurisu)*

Uma linha por semana. `week_start` (DATE, segunda) **UNIQUE**; `verdict`, `tone` (`tapa_na_cara` \| `guia`),
`essay_md` (NÃO nulo), `digest_json`, `sources_json`, `actions_json` (`[{texto, motivo, task_id}]`),
`metrics_json` (força, dias escritos, emoção, foco), `sent_at` (enviada pelo Hermes), `model`,
`tokens_in`/`tokens_out`, `created_at`/`updated_at`.

### `journal_emotion_analyses` *(spec 076 — leitura emocional da Violet, Kurisu)*

Cache por período: `since`/`until` (DATE, **UNIQUE** juntos), `essay_md`, `experiments_json`, `sources_json`,
`findings_json` (a camada 1 no momento da leitura), `log_count`, `model`, `tokens_in`/`tokens_out`, `created_at`.

---

## 11. Padrões transversais

Convenções que aparecem em mais de um domínio — entender uma vez vale para o banco todo.

- **Soft delete (apagar sem apagar):** nada é removido fisicamente. A Nami/Frieren usam um booleano
  `deleted`; a Kaguya usa timestamps `deleted_at` (lixeira) e `archived_at` (arquivamento). Vantagem:
  dá pra restaurar e o histórico não some.
- **Posições esparsas ×1000:** toda ordenação manual (`position`) usa saltos de 1000. Para inserir
  um item entre o de posição 1000 e o de 2000, basta gravar 1500 — sem renumerar a lista inteira.
- **Índices únicos parciais:** garantem regras como "só um Inbox" e "só uma coluna *done* por lista"
  usando `CREATE UNIQUE INDEX ... WHERE condição`. A restrição vale só para as linhas que batem na
  condição.
- **Timestamps com fuso (`TIMESTAMPTZ`):** todos os carimbos de tempo guardam o fuso; a exibição é
  sempre convertida para `America/Sao_Paulo`.
- **Sem ENUM do Postgres:** valores fixos (status, tipo, prioridade) são `TEXT`/`SMALLINT` com uma
  constraint `CHECK`, em vez de tipo `ENUM`. É mais fácil de evoluir (adicionar um valor novo não
  exige `ALTER TYPE`).
- **Denormalização proposital:** colunas como `transactions.conta` e `reading_logs.book_title`
  duplicam um nome que já existe em outra tabela. É de propósito: evita JOIN em consultas de leitura
  frequentes. O custo é manter a cópia em sincronia na escrita.

---

## 12. Notas e pegadinhas

Pontos que confundem quem olha o repositório pela primeira vez:

- **Schemas BigQuery legados:** existem `agents/nami/schema.sql` e `agents/frieren/schema.sql` (sem o
  sufixo `_pg`). Esses são os schemas **antigos do BigQuery** (com `PARTITION BY` / `CLUSTER BY`).
  Foram **substituídos** pelos arquivos `*_pg.sql` e **não fazem parte** do PostgreSQL atual — o
  `setup_schemas.py` nem os menciona. Ignore-os ao pensar no banco de hoje.
- **Journal não está no `setup_schemas.py`:** as tabelas `journal_*` (inclusive as da Avaliação dos Valores, criadas por `agents/journal/values.py`) são reais, mas são criadas
  **sob demanda** por `agents/journal/tools.py` (`_ensure_tables()`) na importação do módulo — não por
  um arquivo `.sql` nem pelo `setup_schemas.py`. Por isso não aparecem ao olhar só os schemas `.sql`.
  É um domínio **webapp-only** (sem agente no Telegram).
- **`account_id` vs `card_id`:** em `transactions`, esses dois campos são **mutuamente exclusivos**.
  É a regra mais importante da arquitetura da Nami. Transação de conta bancária preenche `account_id`
  (e deixa `card_id` NULL); transação de cartão preenche `card_id` (e deixa `account_id` NULL).
- **Cartão não é conta:** cartões de crédito vivem em `credit_cards`, nunca em `accounts`. Não existe
  conta do tipo "cartao_credito".
- **Dívida de cartão = transações:** não há tabela separada de dívida de cartão. A dívida inicial é
  uma transação Despesa com `card_id`; o pagamento da fatura é uma transação Receita com `card_id`. A
  tabela `transactions` é a única fonte da verdade para o saldo dos cartões.
- **Tabelas "adormecidas" da Kaguya (hoje todas ativas):** `task_recurrences`, `task_tags`,
  `task_tag_links`, `task_filters`, `habits` e `habit_checkins` foram criadas todas de uma vez no
  MVP (spec 011) para evitar migrações depois, mas a lógica/UI de cada uma só entrou em fases
  posteriores (recorrência na 012, tags e filtros na 013, hábitos na 014). Hoje **todas estão em
  uso** pelos módulos `tools_*.py` da Kaguya. Estar no schema não significa que a feature já
  estava ativa quando a tabela foi criada.
- **`watch_logs`/`episodes` (Marin) vs `series_watch_logs`/`series_episodes` (Mai):** como o banco
  é um só, a Mai prefixa as tabelas dela com `series_` para não colidir com as tabelas de mesmo
  propósito da Marin. Ao ler uma query, o prefixo diz de qual domínio a tabela é.
- **`person_links` não tem FK para os itens vinculados:** `entity_id` é `TEXT` de propósito
  (absorve os UUIDs da Nami/Frieren e os SERIALs da Kaguya/Journal). A integridade desse vínculo é
  garantida pela camada de aplicação, não pelo banco.
- **FK cross-domínio fora de ordem no `setup_schemas.py`:** `birthday_sync_links` (no schema da
  Kaguya) referencia `person_dates` (Komi), mas o schema da Komi é aplicado **depois** do da
  Kaguya. Em bancos existentes isso nunca aparece (a `person_dates` já existe de rodadas
  anteriores); num banco 100% novo o schema da Kaguya falharia nesse `CREATE TABLE`. Se um dia
  precisar recriar o banco do zero, aplique `agents/komi/schema_pg.sql` manualmente **antes** e
  então rode o `setup_schemas.py` normalmente (tudo é idempotente).

---

### `app_reminder_log` *(lembretes do app por push)*

Trava de "já avisei" do job `app_reminders` (`scripts/send_app_reminders.py`, a cada minuto). Criada junto do schema da
Kaguya (`agents/kaguya/schema_tasks_pg.sql`). O job grava a chave **antes** de enviar (`INSERT ... ON CONFLICT DO NOTHING`:
no máximo um aviso por lembrete) e a apaga se o push falhar, para tentar de novo no minuto seguinte. Linhas com mais de
7 dias são limpas pelo próprio job.

| Coluna | Tipo | Nulo? | Padrão | Descrição |
|---|---|---|---|---|
| `key` | TEXT | NÃO | — | **PK.** Identifica UM lembrete de UMA ocorrência: `task:<id>:<início ISO>:<antecedência>`, `habit:<id>:<dia>:<hora>:<antecedência>`, `komi:<tipo>:<ref>:<dia>:<min>`, `gcal:<evento>:<início>:<antecedência>`, `summary:<dia>`. Reagendar muda a chave e rearma o aviso. |
| `fire_at` | TIMESTAMPTZ | NÃO | — | Instante em que o aviso deveria sair. |
| `sent_at` | TIMESTAMPTZ | NÃO | `NOW()` | Quando foi reservado/enviado (base da limpeza de 7 dias). |

**Índices:** `idx_app_reminder_log_sent (sent_at)`.

## 13. Domínio Lucy — Email (spec 032)

### `lucy_emails`

Histórico de cada email processado pelo digest matinal e sua classificação (Gemini).
Autocontida — sem FKs para outras tabelas do repo (Princípio III). É a única novidade
de storage em relação ao script base do n8n (que era stateless).

| Coluna | Tipo | Regras / propósito |
|---|---|---|
| `id` | `TEXT PRIMARY KEY` | UUID (`str(uuid.uuid4())`) gerado em Python. |
| `gmail_uid` | `TEXT UNIQUE NOT NULL` | **X-GM-MSGID** (id permanente do Gmail) — chave natural do upsert idempotente. |
| `from_name` / `from_addr` | `TEXT` | Remetente (nome decodificado RFC2047 / endereço). |
| `subject` | `TEXT` | Assunto decodificado. |
| `category` | `TEXT NOT NULL` | Uma das 10 categorias fixas (`Art / Hobbies`, `Finance`, `Knowledge`, `Shopping`, `Personal`, `Health`, `Security`, `Work`, `Junk`, `Other`). |
| `subcategory` | `TEXT` | Sub-categoria (ex.: `'Newsletter'` quando detectada como newsletter; mantém `category='Knowledge'`). |
| `list_id` / `list_unsubscribe` | `TEXT` | Cabeçalhos `List-Id` e `List-Unsubscribe` capturados pelo digest/backfill. |
| `priority` | `TEXT` | `high` \| `medium` \| `low`. |
| `summary` | `TEXT` | Resumo de 1 linha gerado pela IA. |
| `action` | `TEXT` | `arquivar` \| `responder` \| `ler` \| `agir` \| `ignorar`. |
| `received_date` | `DATE` | Data local (`America/Sao_Paulo`) de recebimento. |
| `classified_at` | `TIMESTAMPTZ NOT NULL` | `DEFAULT NOW()`. Momento da classificação; atualizado no upsert. |
| `reservado` | `BOOLEAN` | E-mail de saúde, ou que pode ser: não vai ao Gemini, e o Hermes só recebe a contagem (spec 092). |

**Índice:** `idx_lucy_emails_cat_date (category, received_date DESC)` — consulta por
categoria/período.

**Upsert:** `INSERT ... ON CONFLICT (gmail_uid) DO UPDATE SET ...` — reexecutar o digest
para o mesmo dia sobrescreve o registro existente, nunca duplica linhas.

---

## 14. Domínio Yato — Viagens (spec 066)

Fonte: `agents/yato/schema_pg.sql` (8 tabelas aplicadas via `scripts/setup_schemas.py`). IDs `TEXT` (`str(uuid.uuid4())`); enums como `TEXT` sem `CHECK`/`ENUM` nativo; `updated_at` atualizado manualmente nas tools.

### `trips`

Raiz da viagem (uma cidade/UF por viagem).

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | UUID. |
| `title` | TEXT | SIM | — | Título livre (se vazio, a UI exibe `"Cidade/UF"`). |
| `city` / `state_uf` | TEXT | NÃO | — | Cidade e UF (2 letras maiúsculas). |
| `start_date` / `end_date` | DATE | NÃO | — | Intervalo da viagem (`end_date >= start_date`, máximo 60 dias validado em `tools.py`). |
| `profile` | TEXT | NÃO | `'equilibrado'` | `economia` \| `equilibrado` \| `conforto`. |
| `status` | TEXT | NÃO | `'planejando'` | `planejando` \| `confirmada` \| `em_curso` \| `concluida` \| `cancelada`. |
| `notes` | TEXT | SIM | — | Observações. |
| `created_at` / `updated_at` | TIMESTAMPTZ | NÃO | `NOW()` | Criação / atualização. |
| `deleted` | BOOLEAN | NÃO | `FALSE` | *Soft delete*. |

**Índices:** `idx_trips_deleted (deleted)` · `idx_trips_status (status)` · `idx_trips_dates (start_date, end_date)`.

### `trip_items`

Roteiro dia a dia — uma linha por atividade.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | UUID. |
| `trip_id` | TEXT | NÃO | — | **FK** → `trips(id)`. |
| `day_date` | DATE | SIM | — | Data dentro de `[trips.start_date, trips.end_date]`. NULL = lugar sem dia (spec 107). |
| `period` | TEXT | SIM | — | `manha` \| `tarde` \| `noite`. NULL = sem dia. |
| `start_time` | TIME | SIM | — | Horário opcional. |
| `title` | TEXT | NÃO | — | Nome da atividade. |
| `address` | TEXT | SIM | — | Endereço em texto livre. |
| `transport_mode` | TEXT | SIM | — | `a_pe` \| `transporte_publico` \| `app_corrida` \| `taxi` \| `mototaxi` \| `transfer` \| `outro`. |
| `cost_estimate` | NUMERIC(10,2) | SIM | — | Custo estimado. |
| `notes` | TEXT | SIM | — | Notas. |
| `position` | INTEGER | NÃO | `0` | Ordem dentro do par `(day_date, period)`. |
| `deleted_at` | TIMESTAMPTZ | SIM | — | Lixeira por 30 dias (spec 107). |
| `created_at` / `updated_at` | TIMESTAMPTZ | NÃO | `NOW()` | Criação / atualização. |

**Índices:** `idx_trip_items_trip (trip_id)` · `idx_trip_items_day (trip_id, day_date)`.

### `mobility_dossiers`

Dossiê de mobilidade global por cidade (`UNIQUE (city, state_uf)`), reaproveitado entre viagens.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | UUID. |
| `city` / `state_uf` | TEXT | NÃO | — | Cidade e UF (`UNIQUE (city, state_uf)`). |
| `city_size` | TEXT | SIM | — | `capital` \| `media` \| `pequena`. |
| `pedestrian_scale` | BOOLEAN | NÃO | `FALSE` | Cidade de escala pedonal (ex.: Jericoacoara). |
| `summary` | TEXT | SIM | — | Resumo do dossiê. |
| `last_checked_at` | TIMESTAMPTZ | SIM | — | Última checagem. |
| `created_at` / `updated_at` | TIMESTAMPTZ | NÃO | `NOW()` | Criação / atualização. |

**Índices:** `idx_mobility_dossiers_last_checked (last_checked_at)`.

### `mobility_checks`

Cada passo do protocolo de 7 passos de honestidade epistêmica por dossiê.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | UUID. |
| `dossier_id` | TEXT | NÃO | — | **FK** → `mobility_dossiers(id)`. |
| `check_key` | TEXT | NÃO | — | `porte_cidade` \| `uber` \| `99` \| `indrive` \| `transporte_publico` \| `hospedagem_transfer` \| `deslocamentos`. |
| `verdict` | TEXT | NÃO | `'pendente'` | `confirmado` \| `ausente` \| `inconclusivo` \| `pendente`. |
| `source` | TEXT | SIM | — | `simulacao_in_app` \| `pagina_oficial` \| `google_maps` \| `moovit` \| `contato_hospedagem` \| `relato_local` \| `outro`. |
| `evidence` | TEXT | SIM | — | Evidência observada. |
| `checked_at` | TIMESTAMPTZ | SIM | — | Quando foi verificado. |

**Constraints/Índices:** `UNIQUE (dossier_id, check_key)` · `idx_mobility_checks_dossier (dossier_id)`.

### `trip_mobility_snapshots`

Cópia congelada dos 7 checks no momento em que a viagem é confirmada.

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | UUID. |
| `trip_id` | TEXT | NÃO | — | **FK** → `trips(id)`. |
| `dossier_id` | TEXT | NÃO | — | **FK** → `mobility_dossiers(id)`. |
| `snapshot_at` | TIMESTAMPTZ | NÃO | `NOW()` | Momento do congelamento. |
| `checks_payload` | JSONB | NÃO | — | Array dos 7 checks congelados `[{check_key, verdict, source, evidence, checked_at}]`. |

**Índices:** `idx_trip_mobility_snapshots_trip (trip_id)`.

### `mobility_apps`

Base de conhecimento de cobertura **declarada** de apps regionais (semeada por `scripts/seed_mobility_apps.py`).

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | ID. |
| `name` | TEXT | NÃO | — | Nome do app. |
| `kind` | TEXT | NÃO | — | `app_corrida` \| `transporte_publico` \| `taxi`. |
| `coverage_scope` | TEXT | NÃO | — | `nacional` \| `regiao` \| `uf` \| `cidades`. |
| `coverage_values` | TEXT[] | SIM | — | Regiões, UFs ou cidades cobertas. |
| `url` / `notes` | TEXT | SIM | — | Link oficial e observações. |
| `source_updated_at` | DATE | SIM | — | Data da fonte. |

**Índices:** `idx_mobility_apps_kind (kind)`.

### `trip_checklist_items`

Checklist pré-embarque (semeado do dossiê ou manual).

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | UUID. |
| `trip_id` | TEXT | NÃO | — | **FK** → `trips(id)`. |
| `label` | TEXT | NÃO | — | Descrição do item. |
| `category` | TEXT | SIM | — | Categoria livre (`app`, `documento`, `contato`…). |
| `done` | BOOLEAN | NÃO | `FALSE` | Concluído. |
| `position` | INTEGER | NÃO | `0` | Ordem. |
| `deleted_at` | TIMESTAMPTZ | SIM | — | Lixeira por 30 dias (spec 107). |
| `origin` | TEXT | NÃO | `'manual'` | `dossie` \| `manual`. |
| `created_at` | TIMESTAMPTZ | NÃO | `NOW()` | Criação. |

**Índices:** `idx_trip_checklist_items_trip (trip_id)`.

### `trip_budget_items`

Orçamento estimado × realizado por categoria, com vínculo aos lançamentos criados na Nami (`log_trip_expense`).

| Coluna | Tipo | Nulo? | Default | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | UUID. |
| `trip_id` | TEXT | NÃO | — | **FK** → `trips(id)`. |
| `category` | TEXT | NÃO | — | `transporte_ida` \| `transporte_volta` \| `hospedagem` \| `alimentacao` \| `mobilidade_local` \| `passeios` \| `outros`. |
| `estimated` / `actual` | NUMERIC(10,2) | NÃO | `0` | Estimado e realizado. |
| `nami_transaction_ids` | TEXT[] | SIM | — | IDs lógicos das transações correspondentes na Nami. |
| `updated_at` | TIMESTAMPTZ | NÃO | `NOW()` | Última atualização. |

**Constraints/Índices:** `UNIQUE (trip_id, category)` · `idx_trip_budget_items_trip (trip_id)`.

---

## 15. Domínio Kaguya — Digest matinal (`kaguya_digests`)

### `kaguya_digests`

Histórico do digest matinal de tarefas/agenda (`agents/kaguya/digest.py`) e estado da
sugestão pendente de resposta. Autocontida — sem FKs (Princípio III).

| Coluna | Tipo | Regras / propósito |
|---|---|---|
| `id` | `SERIAL PRIMARY KEY` | |
| `digest_date` | `DATE NOT NULL` | Data do digest. |
| `sent_at` | `TIMESTAMPTZ NOT NULL` | `DEFAULT now()`. Momento do envio. |
| `suggested_items` | `JSONB NOT NULL` | `[{n, type: "task", id, label, reason}, ...]` — a sugestão numerada gerada pelo Gemini. `type: "habit"` só aparece em digests gravados antes da spec 067 (hábitos saíram do digest — o alerta virou o próprio evento no Google Calendar). |
| `status` | `TEXT NOT NULL` | `DEFAULT 'pending'`. Um de: `pending`, `resolved`, `expired`. |
| `resolved_at` | `TIMESTAMPTZ` | Momento em que o Hermes aplicou a resposta do usuário. |
| `resolution_summary` | `TEXT` | Texto de confirmação devolvido por `apply_kaguya_digest_selection`. |

**Índice:** `idx_kaguya_digests_status_sent (status, sent_at DESC)` — achar rápido o
digest `pending` mais recente.

**Ciclo de vida:** `pending` → `resolved` (usuário respondeu, via
`apply_kaguya_digest_selection`) **ou** `expired` (mais velho que 20h sem resposta,
marcado sozinho na próxima leitura de `get_pending_kaguya_digest`) — nunca fica pendente
pra sempre.

---

## 16. Central de Avisos (`notifications/`, spec 078)

Definição em `notifications/schema_pg.sql` (aplicada por `scripts/setup_schemas.py` e, sob demanda, por `notifications.schema.ensure_schema`).

### `notifications`

Cada aviso enviado por um agente. Sem FKs.

| Campo | Tipo | Descrição |
|---|---|---|
| `id` | BIGSERIAL PK | |
| `kind` | TEXT | Tipo do catálogo `notifications/kinds.py` (`kaguya_digest`, `lucy_digest`, `newsletter`, `reminder`…) |
| `agent` | TEXT | Agente de origem (`kaguya`, `lucy`, `nami`, `violet`, `makima`) |
| `title` / `summary` | TEXT | Título e resumo em texto puro (~280 caracteres) |
| `body` | TEXT | Texto inteiro, **já sanitizado** |
| `body_format` | TEXT | `telegram_html` (HTML simples, quebras de linha) ou `html` (newsletter) |
| `link` | TEXT | Deep link `makima://agente/…` |
| `source_ref` | TEXT | Referência livre à origem (X-GM-MSGID, semana…) |
| `sender_id` | BIGINT | `newsletter_senders.id` (só `kind='newsletter'`; sem FK) |
| `dedup_key` | TEXT UNIQUE | Impede gravar duas vezes o mesmo aviso (ex.: `lucy_digest:2026-12-01`) |
| `action` | JSONB | Item que os botões do aviso alteram (spec 093). `NULL` = aviso sem botões |
| `subject` | TEXT | Assunto (`task:42`): junta avisos do mesmo item e retira todos ao resolver (spec 100) |
| `resolved_at` | TIMESTAMPTZ | Resolvido em qualquer aparelho |
| `remind_at` / `reminded_at` | TIMESTAMPTZ | "Lembrar depois", uma vez só |
| `held_until` / `held_push` | TIMESTAMPTZ / JSONB | Push do celular esperando resposta no computador em uso (spec 103) |
| `created_at` / `read_at` / `archived_at` | TIMESTAMPTZ | Lida = `read_at` preenchido; arquivada = `archived_at` |

Índices: feed `(archived_at, id DESC)`, não lidas (parcial) e por `kind`. Retenção (`notifications_purge`): lembretes lidos há mais de 7 dias vão para o arquivo; arquivados há mais de 180 dias são apagados.

### `notification_deliveries`

`notification_id` · `device_id` · `delivered_at`. Diz que o aviso já apareceu naquele computador, para não repetir (Makima Desktop, spec 093).

### `notification_device_prefs`

`device_id` · `kind` · `enabled` (**PK** `device_id, kind`). Tipo ligado ou desligado num aparelho só (spec 100). Sem linha, vale a regra geral.

### `notification_prefs`

`kind` (PK) · `channels TEXT[]` (canais extras além da central; vazio = só a central) · `updated_at`. Sem linha, vale o padrão do catálogo ou as envs `NOTIFY_*`.

### `newsletter_senders`

`id` · `from_addr` (UNIQUE) · `from_name` · `list_id` · `list_unsubscribe` · `list_unsubscribe_post` (BOOL, one-click) · `hidden_at` · `unsubscribed_at` · `last_seen_at`.

---

## 17. Caderno da Kurisu (spec 080)

Criadas sob demanda por `agents/kurisu/notes/schema.py` (`ensure_schema()`, lock consultivo) — não passam pelo `setup_schemas.py`.

### `kurisu_notes`
| Coluna | Tipo | Notas |
|---|---|---|
| `id` | TEXT PK | UUID gerado em Python |
| `path` | TEXT | `Pasta/Sub/Título.md` (identidade no espelho Git); único entre notas ativas, sem diferenciar maiúsculas (`uq_kurisu_notes_path_ativa`) |
| `folder` | TEXT | pasta (`''` = raiz), derivada de `path` |
| `title` / `title_norm` | TEXT | derivados do texto; `title_norm` = minúsculo sem acento (seletor rápido) |
| `preview` | TEXT | primeira linha de texto depois do título (lista) |
| `body_md` | TEXT | texto cru, **fonte da verdade** (inclui frontmatter) |
| `frontmatter` | JSONB | chaves conhecidas do bloco `---` |
| `content_hash` | TEXT | SHA-256 do `body_md` — base da concorrência otimista |
| `search_text` / `search_vec` | TEXT / TSVECTOR | título + corpo normalizados; `to_tsvector('portuguese', …)` com índice GIN |
| `pinned` | BOOLEAN | fixada no topo |
| `word_count` | INTEGER | cache para a faixa de informações |
| `last_source` | TEXT | origem da última escrita (`web`/`git`/`ai`/`hermes`/`agent`/`restore`) — regra de snapshot |
| `created_at` / `updated_at` / `deleted_at` | TIMESTAMPTZ | `deleted_at` NULL = ativa; preenchido = lixeira |

### `kurisu_folders`
`path` TEXT PK (sem barra final), `created_at`. Só para pasta **vazia**; pasta com nota é implícita.

### `kurisu_note_tags`
`(note_id → kurisu_notes ON DELETE CASCADE, tag)` PK composta; `tag` minúscula `a/b/c`. Reconstruída a cada salvamento a partir do texto.

### `kurisu_note_versions`
`id` TEXT PK, `note_id` (CASCADE), `body_md` (texto **anterior**), `source`, `created_at`; índice `(note_id, created_at DESC)`.

### Fatia 2 — links, referências e o título que conduz o arquivo

Colunas novas em `kurisu_notes` (adicionadas por `ALTER … IF NOT EXISTS`; a migração 1→2 as preenche e reindexa as notas, uma vez, sob o lock):

| Coluna | Tipo | Notas |
|---|---|---|
| `link_key` | TEXT | nome do arquivo sem `.md`, NFC e minúsculo (acento mantido) — a chave que `[[Nota]]` procura; índice parcial entre notas ativas |
| `follow_title` | BOOLEAN | o nome do arquivo acompanha o `# Título` (liga ao criar pela web; desliga em renome manual, cópia de conflito e modelos) |
| `has_people` | BOOLEAN | o texto tem `@[Nome](komi:id)`; evita chamar a Komi a cada salvamento de quem nunca citou ninguém |

### `kurisu_note_links`
`[[links]]` e `![[embeds]]` extraídos do texto a cada salvamento. PK `(source_id, target_text, kind, heading)`; `source_id` → `kurisu_notes` ON DELETE CASCADE; `target_id` → `kurisu_notes` ON DELETE SET NULL (`NULL` = link pendente, resolvido quando a nota é criada, renomeada ou restaurada). `kind` = `wikilink`/`embed`; `heading` = `''` quando não há `#título`; `context` = a linha em volta (painel de backlinks); `link_key` = chave do alvo. Índices em `target_id` e (pendentes) em `link_key`.

### `kurisu_note_refs`
`[Rótulo](agente:tipo:id)` extraídos do texto (mesmo padrão de `journal_refs`). PK `(note_id → kurisu_notes ON DELETE CASCADE, agent, entity_type, entity_id)`, `label`; índice por `(agent, entity_type, entity_id)`.

### `kurisu_meta`
`(key, value)` — guarda `schema_version` (hoje 12); as subidas de versão rodam uma vez sob lock.

### `kurisu_note_entities`
Ligação entre uma nota e o item de agente de que ela é o texto (fatia 3). `note_id` → `kurisu_notes` ON DELETE CASCADE; `agent` (CHECK: `frieren`/`akane`/`marin`/`mai`/`komi`/`futaba`), `entity_type` (CHECK: `book`/`movie`/`anime`/`series`/`person`/`game`), `entity_id` (TEXT). A **migração v12** troca os dois CHECKs para aceitar `futaba`/`game` (spec 083) — idempotente, roda sob o lock do schema. **Dois únicos:** `(agent, entity_type, entity_id)` (um item tem uma nota) e `note_id` (uma nota serve a um item). `created_at`. Nota na lixeira mantém o vínculo (nada é criado por cima).

### `kurisu_entity_sync_log`
Últimos resultados do espelhamento nota ↔ agente, para a faixa do item mostrar o último erro. `id`, `note_id` → `kurisu_notes` ON DELETE CASCADE, `agent`, `entity_id`, `direction` (`note_to_agent`/`agent_to_note`), `ok`, `message`, `created_at`; guarda as 10 últimas por nota.

### `kurisu_attachments`
Imagens e PDFs colados no Caderno (fatia 4, schema v4). O arquivo mora no GCS (`KURISU_ATTACHMENTS_BUCKET`, prefixo `caderno/anexos/`); a linha guarda só os metadados. `id` (TEXT, PK), `path` (`anexos/<nome>`, como aparece em `![[…]]`; único sem diferenciar maiúsculas — `uq_kurisu_attachments_path`), `gcs_key` (`caderno/anexos/<sha[:2]>/<sha>.<ext>`), `mime`, `size` (bytes, até 20 MB), `sha256` (único — `uq_kurisu_attachments_sha`: o mesmo conteúdo reaproveita a linha e o objeto), `private` (v15: verdadeiro = nunca vai para o espelho Git), `created_at`. Sem FK: o texto só cita o caminho, e apagar a nota não apaga o anexo.

### Espelho Git (fatia 5, schema v5)
Colunas novas em `kurisu_notes` (`ALTER … IF NOT EXISTS`): `git_blob_sha` (sha do arquivo no repositório no último sync — também é como se busca o texto-base do merge), `git_synced_hash` (`content_hash` da nota naquele momento) e `git_path` (caminho que a nota tinha; detecta renomear/mover). Nota com `git_path` nulo ainda não foi espelhada.

### `kurisu_git_state`
Linha única (`id = 1`). `enabled` (só vira `TRUE` quando o dono conecta na tela), `last_commit_sha` (último commit visto; igual ao atual e sem nota pendente = ciclo ocioso), `synced_at`, `last_error`/`last_error_at`, `running_since` (trava mole de um ciclo por vez; vence em 10 min), `last_stats` JSONB (do último ciclo: enviadas, atualizadas, importadas, conflitos, ignoradas…), `history` JSONB (v6: últimos 20 ciclos — data, status, contagens, erro), `pending` JSONB (envio anotado antes de a branch avançar: `{commit, notes: [[id, sha, hash, caminho]]}`; o ciclo seguinte confere se o commit entrou e termina de gravar as notas; `NULL` = nada pela metade). O token e o repositório ficam só nas variáveis de ambiente, nunca aqui.

### `kurisu_merges` (fatia 5c, schema v7)
Uma linha por conflito do espelho Git que a IA juntou: `id` BIGSERIAL, `note_id` (FK `kurisu_notes` ON DELETE CASCADE), `path`, `ours` (texto do Caderno antes), `theirs` (texto do Obsidian antes), `merged` (o que a IA devolveu e foi gravado), `restored` (`'ours'`/`'theirs'` quando o dono voltou a uma delas; `NULL` = ficou a mescla), `created_at`. Poda: linhas com mais de 60 dias saem a cada nova mescla. Índice `idx_kurisu_merges_created`.

### `kurisu_folder_prefs` e `kurisu_tag_prefs` (fatia 7a, schema v9)
Preferências da barra lateral do Caderno, **chaveadas pelo caminho** (nunca criam pasta nem tag; linha cujo caminho já não existe é ignorada na leitura).
- `kurisu_folder_prefs`: `path` TEXT PK, `position` INTEGER (ordem manual entre irmãs; `NULL` = alfabética, depois das posicionadas), `space` TEXT (`'personal'`/`'work'`; `NULL` = herda da pasta-mãe; a raiz é Pessoal) com CHECK.
- `kurisu_tag_prefs`: `tag` TEXT PK, `position` INTEGER NOT NULL (só ordem; tag não tem espaço).
Renomear/mover/excluir pasta pelo Caderno leva ou apaga as linhas. Sem migração de dados (tabelas vazias = comportamento anterior). Ordem e espaço **não** vão para o espelho Git (fica alfabético).

### `kurisu_word_log` (contador e meta do dia, schema v11)
Palavras escritas por dia: uma linha por nota × dia local. `note_id` TEXT (FK `kurisu_notes` ON DELETE CASCADE), `day` DATE (dia em America/Sao_Paulo), `start_words` INTEGER (contagem antes da primeira gravação do dia), `end_words` INTEGER (contagem depois da última), `updated_at` TIMESTAMPTZ. PK (`note_id`, `day`); índice `idx_kurisu_word_log_day`. Gravada por `tools.update_note` só nas origens `web`, `hermes` e `ai` (Git e pontes dos agentes não contam). "Hoje" = soma de `GREATEST(0, end_words - start_words)`. Só tabela nova (sem migração de dados).

### `kurisu_undo` e `kurisu_undo_texts` (Desfazer da organização, schema v13)
`kurisu_undo`: uma linha por ação feita na tela. `id` BIGSERIAL PK, `kind` TEXT (`note_move`, `folder_trash`…), `label` TEXT (frase para a tela), `keys` TEXT[] (o que foi tocado: `note:<id>`, `folder:<caminho>`, `tag:<tag>`), `changes` JSONB (só os campos que mudaram, com o valor de antes e o de depois; nunca texto de nota), `redo` BOOLEAN (a linha refaz algo desfeito), `created_at` TIMESTAMPTZ, `undone_at` TIMESTAMPTZ (já desfeita), `redo_id` BIGINT (a linha que refaz esta). Índice parcial `idx_kurisu_undo_abertas`. Linhas com mais de 30 dias saem no próximo registro.
`kurisu_undo_texts`: texto que a ação deixou na nota (linkar, IA, restaurar versão, ligar a item). `undo_id` BIGINT (FK `kurisu_undo` ON DELETE CASCADE), `note_id` TEXT (FK `kurisu_notes` ON DELETE CASCADE), `version_id` TEXT (versão com o texto de antes), `after_text` TEXT. PK (`undo_id`, `note_id`). Só tabelas novas (sem migração de dados).

As menções `@[Nome](komi:id)` do Caderno viram `person_links` com `entity_type = 'kurisu_note'` (contrato da Komi, ver `agents/kurisu/komi_provider.py`).

---

## 18. Infraestrutura, Scheduler e App Android

### `scheduler_runs`

Histórico de execuções do **agendador de jobs** (pacote `scheduler/`, container
`makima-scheduler`). Cada vez que um job agendado roda, grava-se aqui uma linha:
começa como `running` e termina como `success` ou `error`.

| Coluna | Tipo | Regras / propósito |
|---|---|---|
| `id` | `BIGSERIAL` | PK. Inteiro crescente gerado pelo banco. |
| `job_name` | `TEXT NOT NULL` | Nome do job (ex.: `backup_postgres`) — o mesmo `name` do `scheduler/registry.py`. |
| `started_at` | `TIMESTAMPTZ NOT NULL` | `DEFAULT NOW()`. Início da execução. |
| `finished_at` | `TIMESTAMPTZ` | Término. `NULL` enquanto o job ainda roda. |
| `status` | `TEXT NOT NULL` | `DEFAULT 'running'`. Um de: `running`, `success`, `error`. |
| `error` | `TEXT` | Traceback quando `status='error'`; `NULL` em sucesso. |
| `duration_ms` | `INTEGER` | Duração da execução em milissegundos. |

**Índices:** `idx_scheduler_runs_job (job_name, started_at DESC)`.

### Webapp & App Android (`webapp/backend/schema_pg.sql`)

Aplicadas por `scripts/setup_schemas.py`. Usadas pelo login do app (`webapp/backend/mobile_auth.py`),
canal `push` (`scheduler/notify_channels.py`), fila offline (`idempotency.py`) e aba Conversar (`chat_store.py`).

#### `mobile_devices`

| Coluna | Tipo | Regras / propósito |
|---|---|---|
| `id` | `TEXT` | PK. UUID (hex) gerado no Python; vai embutido no refresh token (`<id>.<segredo>`). |
| `email` | `TEXT NOT NULL` | Dono do aparelho (hoje sempre `ALLOWED_EMAIL`). |
| `name` | `TEXT NOT NULL` | `DEFAULT 'Android'`. Nome amigável ("aparelhos conectados"). |
| `refresh_hash` | `TEXT NOT NULL` | SHA-256 do refresh token **atual**. Muda a cada renovação. |
| `created_at` / `last_used_at` | `TIMESTAMPTZ NOT NULL` | `DEFAULT NOW()`. Base da expiração deslizante de 90 dias. |
| `revoked_at` | `TIMESTAMPTZ` | `NULL` = ativo. Preenchido no logout, ao "desconectar" ou reuso de refresh. |
| `platform` | `TEXT NOT NULL` | `DEFAULT 'android'`. `android` (app do celular) ou `windows` (Makima Desktop, spec 093). |
| `quiet_until` | `TIMESTAMPTZ` | Silêncio só deste aparelho até essa hora (spec 100). |
| `unlock_until` | `TIMESTAMPTZ` | Permissão, dada por outro aparelho, para criar um código novo da Makima. Usada uma vez (spec 100). |
| `accepts_items` / `accepts_push` | `BOOLEAN NOT NULL` | `DEFAULT TRUE`. Se recebe conteúdo e avisos (spec 103). |
| `only_active` | `BOOLEAN NOT NULL` | `DEFAULT FALSE`. "Avisar só no aparelho em uso"; igual em todas as linhas da conta (spec 103). |
| `active_at` | `TIMESTAMPTZ` | Último uso. Só preenchido com a opção acima ligada. |

**Índice:** `idx_mobile_devices_email (email) WHERE revoked_at IS NULL`.

#### `desktop_login_codes`

Código de uso único do login do Makima Desktop (`webapp/backend/desktop_auth.py`, spec 093). Os vencidos são apagados a cada login novo.

| Coluna | Tipo | Regras / propósito |
|---|---|---|
| `code_hash` | `TEXT` | PK. SHA-256 do código; o código nunca é gravado. |
| `challenge` | `TEXT NOT NULL` | Resumo PKCE (S256) do segredo do programa. |
| `email` / `name` | `TEXT NOT NULL` | Conta confirmada pelo Google. |
| `device_name` | `TEXT NOT NULL` | `DEFAULT 'Windows'`. |
| `expires_at` | `TIMESTAMPTZ NOT NULL` | Criação + 60 s. |
| `used_at` | `TIMESTAMPTZ` | Preenchido na primeira tentativa de troca, certa ou errada. |

#### `device_handoffs`

`id` · `email` · `from_device` · `from_name` · `to_device` · `path` · `title` · `status` (`pending`, `accepted`, `refused`, `cancelled`, `saved`) · `kind` (`screen` ou `item`) · `inbox_id` (item enviado, spec 103) · `created_at` · `answered_at` · `expires_at` (24 h). Telas enviadas de um aparelho para outro (spec 093). Os dois aparelhos são **FK** → `mobile_devices(id) ON DELETE CASCADE`. **Índice:** `idx_device_handoffs_to (to_device) WHERE status = 'pending'`.

#### `resume_points`

Onde a pessoa parou (spec 103, `webapp/backend/resume.py`; criada também sob demanda). **PK** `(email, kind, ref_id)` · `kind` (`note`, `pdf`, `chat`) · `position` JSONB · `device_id` · `updated_at`. Só o ponto mais recente; some com 60 dias. Nunca diário, saúde ou pasta Privado.

#### `push_devices`

| Coluna | Tipo | Regras / propósito |
|---|---|---|
| `id` | `TEXT` | PK (UUID hex). |
| `fcm_token` | `TEXT NOT NULL UNIQUE` | Endereço do aparelho no FCM (upsert por este campo). |
| `device_name` | `TEXT NOT NULL` | `DEFAULT 'Android'`. |
| `mobile_device_id` | `TEXT` | **FK** → `mobile_devices(id) ON DELETE SET NULL`. |
| `created_at` / `last_used_at` | `TIMESTAMPTZ NOT NULL` | `DEFAULT NOW()`. |

**Índice:** `idx_push_devices_mobile (mobile_device_id)`. Tokens recusados pelo FCM (`UNREGISTERED`) são apagados no envio.

#### `idempotency_keys`

Reenvio seguro das escritas feitas offline (`webapp/backend/idempotency.py`).

| Coluna | Tipo | Regras / propósito |
|---|---|---|
| `key` | `TEXT` | PK. Valor do cabeçalho `Idempotency-Key`. |
| `email` | `TEXT` | Conta do pedido: só ela consulta a chave (spec 102). Criada no primeiro uso. |
| `route` | `TEXT NOT NULL` | Rota que reservou a chave (só depuração). |
| `status` | `INTEGER` | `NULL` = em andamento; preenchido (2xx) quando terminou. |
| `response` | `TEXT` | Corpo JSON da resposta, devolvido idêntico nos reenvios. |
| `created_at` | `TIMESTAMPTZ NOT NULL` | `DEFAULT NOW()`. Linhas > 30 dias são apagadas no próprio uso. |

**Índice:** `idx_idempotency_keys_created (created_at)`.

#### `quick_captures`

Histórico do painel Registrar (spec 097, `webapp/backend/capture_store.py`; criada também sob demanda). O item em si vive no agente dono.

| Coluna | Tipo | Regras / propósito |
|---|---|---|
| `id` | `TEXT` | PK. Igual ao `Idempotency-Key` do aparelho: um reenvio encontra a mesma linha. |
| `email` | `TEXT NOT NULL` | Dono do registro (e-mail da sessão). |
| `kind` | `TEXT NOT NULL` | `expense` \| `income` \| `task` \| `note`. |
| `ref_id` | `TEXT` | Id do item criado (`transactions`, `tasks` ou `kurisu_notes`; ligação lógica). `NULL` = gravação não terminou. |
| `fields` | `JSONB NOT NULL` | Retrato do item como o painel o deixou, para editar e notar mudança posterior. Nota: só título e hash, nunca o texto. |
| `status` | `TEXT NOT NULL` | `pending` \| `saved` \| `undone`. |
| `created_at` | `TIMESTAMPTZ NOT NULL` | `DEFAULT NOW()`. A lista mostra 30 dias. |
| `undone_at` | `TIMESTAMPTZ` | Quando foi desfeito. |

**Índice:** `idx_quick_captures_email (email, created_at DESC)`.

#### `inbox_items`

Caixa de entrada (spec 099, `webapp/backend/inbox_store.py`; criada também sob demanda).

| Coluna | Tipo | Regras / propósito |
|---|---|---|
| `id` | `TEXT` | PK. Igual ao `Idempotency-Key` do aparelho. |
| `email` | `TEXT NOT NULL` | Dono. |
| `kind` | `TEXT NOT NULL` | `link` \| `text` \| `pdf` \| `image` \| `bank`. |
| `title` / `url` / `body` | `TEXT` | Conteúdo recebido. |
| `attachment_id` | `TEXT` | Arquivo em `kurisu_attachments` (ligação lógica). |
| `source` | `TEXT NOT NULL` | De onde veio. |
| `fingerprint` | `TEXT NOT NULL` | Link normalizado ou sha256: reconhece o repetido. |
| `private` | `BOOLEAN NOT NULL` | Saúde: fora de busca, Chat, Hoje, widgets e avisos. |
| `project_id` | `BIGINT` | Lista da Kaguya escolhida. |
| `status` | `TEXT NOT NULL` | `open` \| `sent` \| `archived` \| `deleted`. |
| `sent_to` / `sent_ref` / `sent_snapshot` | `TEXT` / `TEXT` / `JSONB` | Destino e retrato do item criado, para o Desfazer notar mudança. |
| `created_at` / `changed_at` | `TIMESTAMPTZ NOT NULL` | `DEFAULT NOW()`. |

**Índices:** `idx_inbox_items_email (email, status, created_at DESC)` e `uq_inbox_items_open (email, fingerprint) WHERE status = 'open'`.

#### `hub_pins`

Itens fixados no Hoje e em Apps (spec 097, `webapp/backend/hub_pins.py`; criada também sob demanda). O nome não é copiado: é lido no agente dono a cada consulta.

| Coluna | Tipo | Regras / propósito |
|---|---|---|
| `id` | `BIGSERIAL` | PK. |
| `email` | `TEXT NOT NULL` | Dono do atalho (e-mail da sessão). |
| `kind` | `TEXT NOT NULL` | Tipo do item (`hub_search.SOURCES`). |
| `ref_id` | `TEXT NOT NULL` | Id no agente dono (ligação lógica). |
| `position` | `INTEGER NOT NULL` | `DEFAULT 0`. Ordem escolhida. |
| `created_at` | `TIMESTAMPTZ NOT NULL` | `DEFAULT NOW()`. |
| `deleted_at` | `TIMESTAMPTZ` | Preenchido ao retirar; o Desfazer limpa. |

**Único:** `(email, kind, ref_id)`.

#### `app_chat_messages`

Histórico da aba **Conversar** (conversa própria do app com o Hermes, separada de WhatsApp/Telegram; também garantida sob demanda por `webapp/backend/chat_store.py`).

| Coluna | Tipo | Nulo | Padrão | Descrição |
|---|---|---|---|---|
| `id` | BIGSERIAL | PK | — | ID da mensagem. |
| `email` | TEXT | NÃO | — | Dono da conversa (e-mail da sessão). |
| `role` | TEXT | NÃO | — | `user` \| `assistant`. |
| `content` | TEXT | NÃO | — | Texto da mensagem. |
| `actions` | JSONB | NÃO | `'[]'` | Cartões do que os agentes fizeram nesta resposta: `[{agent, tool, label, call_id?, state?}]`. `state` = `confirmed` (resultado estruturado de sucesso; no pagamento conjunto exige `tx_id`) ou `failed`; ausente = sem comprovante (spec 087). |
| `created_at` | TIMESTAMPTZ | NÃO | `NOW()` | Criação. |
| `images` | JSONB | NÃO | `'[]'` | Fotos da mensagem: ids em `kurisu_attachments` (spec 099). |
| `thread_id` | TEXT | SIM | — | `NULL` = chat principal; `aviso-<id>` = conversa "Conversar sobre isso" de um aviso (spec 082); `s-<32 hex>` = sessão pessoal (`app_chat_sessions`, spec 087). Índice `idx_app_chat_messages_thread (email, thread_id, id DESC)`. |

**Índice:** `idx_app_chat_messages_email (email, id DESC)`.

#### `app_chat_sessions`

Sessões pessoais do chat do Hub (spec 087, história 4): conversas por assunto, além do chat principal e das conversas de aviso.
Criada sob demanda por `webapp/backend/chat_store.py::ensure_table()` (mesma definição em `webapp/backend/schema_pg.sql`); nada a migrar à mão.

| Coluna | Tipo | Nulo | Padrão | Descrição |
|---|---|---|---|---|
| `id` | TEXT | PK | — | `s-` + 32 hex (uuid4); é o `thread_id` das mensagens da sessão. |
| `email` | TEXT | NÃO | — | Dono. Toda leitura/alteração filtra por ele (sessão alheia = 404). |
| `title` | TEXT | NÃO | — | Título (1–100 caracteres). |
| `archived` | BOOLEAN | NÃO | `FALSE` | Arquivada: lê, mas não envia até restaurar. |
| `seed` | TEXT | SIM | — | Mensagem citada como contexto inicial ("Continuar em nova sessão"), até 4000 caracteres; vai ao Hermes só na 1ª mensagem. |
| `created_at` | TIMESTAMPTZ | NÃO | `NOW()` | Criação. |

**Índice:** `app_chat_sessions_owner (email, created_at DESC)`. Excluir a sessão apaga só as mensagens dela, na mesma transação.

---

## 21. Kurisu Flashcards — tabelas `anki_*` (spec 089)

Definidas em `agents/kurisu/cards/schema_pg.sql` e registradas em `scripts/setup_schemas.py` (idempotente, `CREATE TABLE IF NOT EXISTS` + seeds de NoteTypes e preset Padrão). Dez tabelas:

| Tabela | Papel |
|---|---|
| `anki_config` | Configuração global (ex.: `rollover_hour`, padrão 04:00 São Paulo). |
| `anki_deck_presets` | Presets de estudo; `fsrs_weights` com os 21 pesos FSRS-6 (CHECK de limites `WEIGHT_BOUNDS`). |
| `anki_decks` | Decks em hierarquia `Pai::Filho`. |
| `anki_notetypes` | Modelos de nota (Basic, Reversed, Type-in, Cloze, Image Occlusion). |
| `anki_notes` | Notas (`guid`, `kurisu_notes`). |
| `anki_cards` | Cards 1..N por nota; fila, estado FSRS, `buried_by_revlog_id`, `manual_at` (último Esquecer/Reagendar; piso do sync offline). |
| `anki_revlog` | Log de revisões append-only; `client_rev_id` UUID para idempotência/sync offline. |
| `anki_media` | Mídias. |
| `anki_note_media` | Vínculo nota ↔ mídia. |
| `anki_note_revisions` | Antes/depois para Desfazer e propostas. `reason` diz o tipo: editor (`note_create`, `note_update`, `note_delete`, `field_sticky`), `deck_create` (sem `note_id` nem `notetype_id`) e melhorias (`melhoria_card`, `melhoria_deck`, `melhoria_template`), e ações em massa do navegador (`bulk_<ação>`, sem `note_id` nem `notetype_id`: só as colunas que mudaram, por id); `status` `proposed`\|`applied`\|`reverted`\|`rejected`; `batch_id` agrupa o lote. `reverted_at` nunca é zerado: igual ao `deleted_at` de um card, marca que foi um Desfazer que o removeu (ele pode voltar). |

**Colunas** (a fonte exata, com padrões e CHECKs, é `agents/kurisu/cards/schema_pg.sql`). Datas são `TIMESTAMPTZ`, salvo `DATE` indicado.

| Tabela | Colunas |
|---|---|
| `anki_config` | `id` (sempre 1), `rollover_hour` (4), `learn_ahead_min` (20), `two_button_mode`, `show_intervals_on_buttons`, `sound_fx_enabled`, `low_energy_batch_size` (5; 1–50), `default_tts_voices` JSONB, `updated_at` |
| `anki_deck_presets` | `id`, `name` UNIQUE, `new_per_day` (15), `reviews_per_day` (200), `learning_steps_sec` INTEGER[], `relearning_steps_sec` INTEGER[], `desired_retention` (0,90; 0,70–0,99), `fsrs_weights` FLOAT[21], `fsrs_optimized_at`, `max_interval_days`, `easy_days` JSONB (7), `bury_new_siblings`, `bury_review_siblings`, `bury_interday_learning_siblings`, `leech_threshold` (8), `leech_action` (`tag_only`/`suspend`), `review_sort_order`, `new_mix_mode` (`before`/`mix`/`after`), `autoplay_audio`, `updated_at` |
| `anki_decks` | `id`, `name` UNIQUE, `parent_id`, `preset_id`, `lang`, `description_md`, `is_filtered`, `filter_query`, `filter_limit`, `filter_reschedule`, `rag_indexed` (padrão `TRUE`), `today_new_override`, `today_rev_override`, `override_date` DATE, `collapsed`, `deleted_at`, `created_at`, `updated_at` |
| `anki_notetypes` | `id`, `anki_mid` (único entre os vivos; negativo = nativo), `name`, `kind` (`standard`/`cloze`/`image_occlusion`), `lang`, `fields` JSONB, `templates` JSONB, `css`, `sort_field_idx`, `deleted_at`, `updated_at` |
| `anki_notes` | `id`, `guid` UNIQUE, `notetype_id`, `fields` JSONB, `kurisu_notes`, `sort_field`, `checksum`, `tags` TEXT[], `source_ref` JSONB (origem da ponte), `search_text`, `deleted_at`, `created_at`, `updated_at` |
| `anki_cards` | `id`, `note_id` → notas (CASCADE), `template_ord` (UNIQUE com `note_id`), `deck_id`, `orig_deck_id` (casa de card emprestado a filtrado), `queue` (`new`/`learn`/`review`/`day_learn`/`suspended`/`user_buried`/`sched_buried`), `prev_queue`, `buried_until_day` DATE, `buried_by_revlog_id`, `step_index`, `due_at`, `due_order`, `interval_days`, `stability`, `difficulty`, `last_review_at`, `reps`, `lapses`, `flag` (0–7), `legacy_ease`, `manual_at`, `deleted_at`, `created_at`, `updated_at` |
| `anki_revlog` | `id`, `client_rev_id` UUID UNIQUE, `card_id` → cards (CASCADE), `deck_id`, `reviewed_at`, `rating` (1–4), `review_type` (`learn`/`review`/`relearn`/`filtered`/`manual`), `interval_days`, `last_interval_days`, `stability_before`/`_after`, `difficulty_before`/`_after`, `elapsed_days`, `duration_ms`, `state_before_json`, `undone_at` |
| `anki_media` | `id`, `filename` UNIQUE, `sha256`, `mime_type`, `size_bytes`, `gcs_key`, `kind` (`audio`/`image`/`font`/`other`), `source` (`import`/`upload`/`tts`/`recording`), `created_at` |
| `anki_note_media` | PK (`note_id`, `media_id`, `field_name`), ambos com CASCADE |
| `anki_note_revisions` | `id`, `batch_id` UUID, `note_id`, `notetype_id`, `actor` (`user`/`agent`), `reason`, `before_json`, `after_json`, `status`, `created_at`, `applied_at`, `reverted_at` |

## 19. Como (re)criar o banco

```bash
python scripts/setup_schemas.py
```

Isso aplica os treze `*_pg.sql` na ordem do script (Nami → Frieren → Kaguya → Akane → Marin →
Mai → Komi → scheduler → Lucy → Yato → webapp → notifications → flashcards da Kurisu). É idempotente — pode rodar
quantas vezes quiser. As tabelas criadas **sob demanda** (Journal/Valores, IA da Violet,
Caderno da Kurisu e `kaguya_digests`) nascem automaticamente no primeiro uso dos respectivos módulos.

**No VPS:** o hostname do PostgreSQL (`personal-agent-makimadb-k3bxg9`) é um nome de serviço Docker
Swarm e **não resolve na shell do host**. Rode os scripts **de dentro do container `makima-web`**:

```bash
docker exec makima-web sh -c "cd /app && python -m scripts.setup_schemas"
```

(Se o script não estiver na imagem, copie antes com `docker cp scripts/setup_schemas.py
makima-web:/app/scripts/`.)

### `play_logs` e `game_vault_items`: colunas de Desfazer (Futaba)

| Coluna | Tipo | Descrição |
|---|---|---|
| `play_logs.minutes_taken` | `INTEGER` | Minutos que a exclusão da sessão tirou de `games.manual_minutes`; `NULL` = sessão ativa. O Desfazer devolve exatamente esse valor |
| `game_vault_items.deleted` | `BOOLEAN NOT NULL DEFAULT FALSE` | Link excluído só fica marcado, para poder voltar |

### `game_images` (Futaba)

Capa e fundo enviados pelo usuário. PK `(game_id, kind)`; `game_id` → `games` ON DELETE CASCADE; `kind` (CHECK: `cover`/`backdrop`); `mime` (`image/jpeg|png|webp`, detectado pelo conteúdo); `data` BYTEA (≤ 2 MB); `updated_at`. Fica no banco porque o container web não tem volume de uploads. `games.cover_url`/`backdrop_url` apontam para `/media/games/{id}/{kind}?v=<timestamp>`.

### `game_images_old` (Futaba)

Foto trocada ou removida, guardada por um dia só para o Desfazer. PK `(game_id, kind, updated_at)`; `game_id` → `games` ON DELETE CASCADE; `kind`, `mime`, `data` BYTEA e `updated_at` como em `game_images` (o `updated_at` é o da foto original); `saved_at`. Cada troca nova apaga as que passaram de um dia.

## 20. Domínio Maomao — Nutrição (spec 084)

Schema em `agents/maomao/schema_pg.sql` (idempotente; criado no 1º acesso por `ensure_schema()` ou por `python -m scripts.migrate_maomao`). Datas "do dia" são `DATE` em `America/Sao_Paulo`; momentos exatos são `TIMESTAMPTZ`. Nada aqui guarda meta, sequência ou contagem de falha.

### `maomao_daily_state`
Fase do dia. PK `day`; `gut_state` (CHECK: `estavel`/`sensivel`/`crise`, padrão `estavel`); `sleep_quality` (1 ruim a 3 bom), `stress_level` e `fatigue_level` (1 baixo a 3 alto), todos opcionais; `notes`; `updated_at`.

### `maomao_photos`
Metadados da foto do prato (o arquivo fica no GCS privado). PK `id` UUID; `sha256` UNIQUE (dedup); `gcs_path`, `mime_type`, `size_bytes`, `created_at`.

### `maomao_recipes`
Receitas modulares. `name`; `category` (CHECK: `carboidrato`/`proteina`/`legume_complemento`/`prato_completo`/`resgate`); `digestibility_tags` TEXT[] (`segura_crise`, `macia`, `alta_densidade`, `dias_estaveis`); `prep_energy` (`zero_esforco`/`rapida`/`fim_de_semana`); `flavor_pref`, `texture_note`; `thaw_acceptance` (`otima`/`boa`/`melhor_fresco`/`nao_testado`); `sensitive_adaptation`; `is_safe_food`, `is_lifesaver_kit`; `ingredients` JSONB (`[{name, qty, unit}]`); `steps` TEXT[]; `servings_base` NUMERIC(4,1); `deleted` (soft delete).

### `maomao_meals`
Blocos do dia. `day`, `block` (CHECK: `cafe_manha`/`almoco`/`cafe_tarde`/`janta`/`pequena_dose`), `status` (`planejado`/`consumido`/`resgate`/`pulado`), `title`, `portion_eaten` (`tudo`/`metade`/`poucas_garfadas`/`nao_consegui`), `source` (`webapp`/`hermes`), `photo_id` → `maomao_photos` ON DELETE SET NULL, `vision_json` JSONB, `emotion_chips` TEXT[], `digestive_feedback` (`caiu_bem`/`desconforto_leve`/`dor`), `recipe_ids` INTEGER[], `freezer_decremented` (impede baixa dupla do freezer), `notes`, `eaten_at`, `deleted`, `created_at`, `updated_at`. Índices parciais `(day, block)` e `(eaten_at DESC)` `WHERE NOT deleted`.

### `maomao_symptoms`
Sintomas independentes de refeição. `day`, `recorded_at`, `gases`/`distensao`/`dor` (0 a 3), `frequencia` (≥ 0), `consistencia` (`dura`/`normal`/`pastosa`/`liquida`), `source`, `notes`, `deleted`.

### `maomao_supplements`, `maomao_supplement_logs`, `maomao_supplement_reminders`
Suplementos (`name`, `dose_note`, `suggested_block`, `reminder_time` TIME, `active`). O log é um "tomei" por `(supplement_id, day)` UNIQUE (ON DELETE CASCADE; desmarcar apaga a linha, sem registrar falha). `maomao_supplement_reminders` (PK `(supplement_id, day)`) só evita lembrete duplicado.

### `maomao_bottles`, `maomao_hydration_logs`, `maomao_weight_logs`
Garrafas (`name`, `volume_ml` 50–5000, `active`); hidratação (`day`, `bottle_id` ON DELETE SET NULL, `quantity` NUMERIC(3,2) até 5, `volume_ml` gravado no registro, `kind` `agua`/`caldo`/`shake`/`cha`/`outro`, `source`, `deleted`); peso avulso (`day`, `weight_kg` 20–400, `source`, `notes`, `deleted`). Sem meta.

### `maomao_freezer_stock`
Estoque leve. `recipe_id` → `maomao_recipes` ON DELETE CASCADE; `portions_available` (CHECK ≥ 0); `low_threshold` (padrão 2); `prepared_at` (padrão hoje em São Paulo, base do FIFO); `updated_at`.

**Fatia 3 não cria tabelas:** os experimentos semanais vivem na Kaguya (`tiny_experiments` + tarefa recorrente em `tasks`, na lista "Nutrição"), e a Violet é só lida (`journal_emotion_logs`).
