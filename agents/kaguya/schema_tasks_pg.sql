-- ============================================================================
-- schema_tasks_pg.sql — Schema PostgreSQL do sistema de tarefas próprio (Kaguya)
-- ============================================================================
--
-- Transcrição fiel do data-model da spec master
-- (specs/010-kaguya-tasks-app/data-model.md). TODO o schema é aplicado de uma
-- vez (FR-001) — inclusive tabelas que só ganham UI em fases futuras
-- (recorrência, filtros, hábitos) — para evitar migrações depois.
--
-- Princípio central: "uma tarefa, várias views" — a mesma linha em `tasks`
-- vira lista, Kanban, calendar, Eisenhower e Meu Dia.
--
-- Convenções do repo:
--   - Idempotente: tudo com IF NOT EXISTS (pode rodar várias vezes sem erro).
--   - Sem ENUM do Postgres — usamos CHECK em TEXT/SMALLINT (mais fácil de evoluir).
--   - Soft delete (deleted_at) e arquivamento (archived_at) no que o usuário cria.
--   - Posições esparsas ×1000 em toda ordenação manual (mesma ideia do Journal).
--   - Timestamps sempre com timezone (TIMESTAMPTZ); exibição em America/Sao_Paulo.
--
-- Aplicado por scripts/setup_schemas.py (de dentro do container makima-web no VPS).
-- ============================================================================


-- ----------------------------------------------------------------------------
-- task_project_groups — grupos de listas (as "pastas" da sidebar)
-- ----------------------------------------------------------------------------
-- 1 nível só (sem aninhamento). Ex.: "Pessoal", "Crescimento", "Vida prática".
CREATE TABLE IF NOT EXISTS task_project_groups (
    id          SERIAL PRIMARY KEY,
    name        TEXT NOT NULL,                  -- nome do grupo exibido na sidebar
    position    BIGINT NOT NULL DEFAULT 0,      -- ordem manual na sidebar (esparsa ×1000)
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);


-- ----------------------------------------------------------------------------
-- task_projects — "Listas" / contextos GTD (na UI: "Listas"; no modelo: project)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS task_projects (
    id          SERIAL PRIMARY KEY,
    -- Grupo ao qual a lista pertence. ON DELETE SET NULL: apagar o grupo não
    -- apaga as listas — elas só ficam "soltas" (sem grupo).
    group_id    INT REFERENCES task_project_groups(id) ON DELETE SET NULL,
    name        TEXT NOT NULL,
    color       TEXT,                           -- cor de exibição (hex ou oklch)
    icon        TEXT,                           -- emoji ou nome de ícone
    -- Inbox: lista-semente indelével que recebe toda captura sem lista definida.
    is_inbox      BOOLEAN NOT NULL DEFAULT FALSE,
    -- Aniversários: lista gerenciada pelo sync Komi↔Kaguya (fase 026).
    -- Criada dinamicamente pelo helper _get_birthdays_list_id() — nunca no SEED.
    is_birthdays  BOOLEAN NOT NULL DEFAULT FALSE,
    position    BIGINT NOT NULL DEFAULT 0,      -- ordem manual na sidebar (esparsa ×1000)
    archived_at TIMESTAMPTZ,                    -- lista arquivada some das views, preserva dados
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Garante que só pode existir UM Inbox no sistema inteiro.
-- Índice único parcial: só vale para linhas onde is_inbox = TRUE.
CREATE UNIQUE INDEX IF NOT EXISTS uq_task_projects_inbox
    ON task_projects (is_inbox) WHERE is_inbox;

-- NOTA (fase 026): o índice único de is_birthdays (uq_task_projects_birthdays)
-- NÃO fica aqui — ele foi movido para a seção de migrações, logo APÓS o
-- "ALTER TABLE task_projects ADD COLUMN ... is_birthdays".
-- Motivo: o índice depende da coluna is_birthdays. Em um banco PRÉ-EXISTENTE,
-- o "CREATE TABLE IF NOT EXISTS" acima é no-op (a tabela já existe sem a coluna),
-- então a coluna só passa a existir depois do ALTER lá embaixo. Criar o índice
-- aqui quebrava o setup_schemas em produção com "column is_birthdays does not exist".
-- (O índice de is_inbox acima funciona porque is_inbox é coluna ANTIGA, já presente.)


-- ----------------------------------------------------------------------------
-- task_columns — colunas de Kanban (board) por lista
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS task_columns (
    id              SERIAL PRIMARY KEY,
    -- Lista dona da coluna. ON DELETE CASCADE: apagar a lista apaga suas colunas.
    project_id      INT NOT NULL REFERENCES task_projects(id) ON DELETE CASCADE,
    name            TEXT NOT NULL,
    position        BIGINT NOT NULL DEFAULT 0,       -- ordem das colunas no board (esparsa ×1000)
    -- Coluna "concluído": soltar um card aqui = completar a tarefa.
    is_done_column  BOOLEAN NOT NULL DEFAULT FALSE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- No máximo UMA coluna "done" por lista (mesma ideia do índice parcial do Inbox).
CREATE UNIQUE INDEX IF NOT EXISTS uq_task_columns_done
    ON task_columns (project_id) WHERE is_done_column;

-- Tipo semântico da coluna (backlog/blocked/todo/doing/review/done): é o que diz às IAs e aos
-- alarmes que "Homolog" é espera por validação, não pendência do usuário. NULL = não reconhecida
-- (tratada como cobrável, como era antes). Preenchido pelo nome em create/update_column e pelo
-- script scripts/migrate_kaguya_column_kind.py nas colunas antigas (regra: agents/kaguya/task_state.py).
ALTER TABLE task_columns ADD COLUMN IF NOT EXISTS kind TEXT;
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'task_columns_kind_check'
    ) THEN
        ALTER TABLE task_columns ADD CONSTRAINT task_columns_kind_check
            CHECK (kind IS NULL OR kind IN ('backlog', 'blocked', 'todo', 'doing', 'review', 'done'));
    END IF;
END $$;
-- A coluna "concluído" já é conhecida pelo flag; idempotente (só preenche o que está vazio).
UPDATE task_columns SET kind = 'done' WHERE is_done_column AND kind IS NULL;


-- ----------------------------------------------------------------------------
-- tasks — o núcleo do sistema
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS tasks (
    id              SERIAL PRIMARY KEY,
    -- Lista da tarefa (obrigatória; sem lista → cai no Inbox na camada de lógica).
    project_id      INT NOT NULL REFERENCES task_projects(id),
    -- Coluna do Kanban. ON DELETE SET NULL: apagar a coluna não apaga a tarefa.
    column_id       INT REFERENCES task_columns(id) ON DELETE SET NULL,
    -- Subtarefa: aponta para a tarefa-pai. ON DELETE CASCADE: apagar a pai apaga as filhas.
    -- A regra de "1 nível só" é garantida na camada de lógica (o banco permitiria mais).
    parent_id       INT REFERENCES tasks(id) ON DELETE CASCADE,

    title           TEXT NOT NULL,
    description     TEXT,                               -- notas (a UI rotula como "Notas")
    -- Tipo da tarefa: task (padrão) | event (com hora) | birthday (recorrência anual).
    -- São tarefas próprias, distintas dos eventos lidos do Google Calendar.
    type            TEXT NOT NULL DEFAULT 'task'
                    CHECK (type IN ('task', 'event', 'birthday')),
    -- Prioridade em 4 níveis: 0=nenhuma 1=baixa 2=média 3=alta.
    priority        SMALLINT NOT NULL DEFAULT 0
                    CHECK (priority BETWEEN 0 AND 3),

    -- Datas (a UI avançada é da Fase 2+, mas os campos já existem):
    due_date        DATE,                               -- dia de vencimento
    due_time        TIME,                               -- hora opcional (NULL = dia inteiro)
    start_at        TIMESTAMPTZ,                        -- início do bloco (time-blocking, Fase 3)
    end_at          TIMESTAMPTZ,                        -- fim do bloco
    duration_min    INT,                                -- estimativa de duração (ritual Meu Dia)
    my_day_date     DATE,                               -- selecionada para "Meu Dia" desta data (Fase 3)
    google_event_id TEXT,                               -- id do evento espelho no calendário "Kaguya — Tarefas" (fatia 019)

    -- GTD real (spec 034): NULL = não classificada. waiting_since é gerido pela
    -- transição para 'waiting' (reseta a cada nova entrada em espera — nunca setado à mão).
    gtd_status      TEXT CHECK (gtd_status IN ('next_action', 'waiting', 'someday')),
    waiting_note    TEXT,                                -- por quem/o quê espera (só usado com gtd_status='waiting')
    waiting_since   TIMESTAMPTZ,                         -- desde quando está aguardando

    -- Ordenação manual: posições esparsas ×1000 (padrão validado no Journal).
    -- Inserir entre 1000 e 2000 vira 1500, sem renumerar a lista inteira.
    position        BIGINT NOT NULL DEFAULT 0,

    -- Ciclo de vida com timestamps (nunca booleans) — viram histórico de graça.
    completed_at    TIMESTAMPTZ,                        -- NULL = aberta
    deleted_at      TIMESTAMPTZ,                        -- soft delete; NULL = viva
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),

    -- Um bloco de tempo precisa de início para ter fim.
    CHECK (end_at IS NULL OR start_at IS NOT NULL),
    -- Uma hora de vencimento exige um dia de vencimento.
    CHECK (due_time IS NULL OR due_date IS NOT NULL)
);

-- Índices guiados pelas queries reais das views (sempre filtrando tarefas vivas).
CREATE INDEX IF NOT EXISTS idx_tasks_project   ON tasks (project_id)  WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_tasks_due       ON tasks (due_date)    WHERE deleted_at IS NULL AND completed_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_tasks_parent    ON tasks (parent_id)   WHERE parent_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_tasks_completed ON tasks (completed_at) WHERE completed_at IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_tasks_my_day    ON tasks (my_day_date) WHERE my_day_date IS NOT NULL;

-- (o índice de gtd_status nasce mais abaixo, junto do ALTER TABLE que segue a migração —
-- mesmo motivo do context_id: em bancos pré-existentes a coluna só nasce naquele ALTER,
-- então criar o índice aqui falharia com "column gtd_status does not exist".)


-- ----------------------------------------------------------------------------
-- Migrações idempotentes — bancos pré-existentes
-- ----------------------------------------------------------------------------
-- ATENÇÃO: CREATE TABLE IF NOT EXISTS é no-op numa tabela que já existe.
-- Qualquer coluna acrescentada DEPOIS da criação original do banco precisa de
-- um ALTER TABLE ... ADD COLUMN IF NOT EXISTS próprio para ser adicionada em
-- produção. A declaração dentro do CREATE TABLE cobre apenas bancos novos.
-- Padrão: toda coluna nova → entra no CREATE TABLE (banco novo) E aqui (banco existente).

-- fatia 019: id do evento espelho no Google Calendar "Kaguya — Tarefas"
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS google_event_id TEXT;

-- spec 034: status GTD real + campos de espera (colunas novas em banco pré-existente).
-- O CHECK não pode vir no ADD COLUMN de forma IF NOT EXISTS; adiciona a coluna solta aqui
-- e a constraint em bloco condicional separado (idempotente via pg_constraint).
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS gtd_status TEXT;
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS waiting_note TEXT;
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS waiting_since TIMESTAMPTZ;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'tasks_gtd_status_check'
    ) THEN
        ALTER TABLE tasks ADD CONSTRAINT tasks_gtd_status_check
            CHECK (gtd_status IN ('next_action', 'waiting', 'someday'));
    END IF;
END $$;

-- Índice de gtd_status — DEVE vir DEPOIS do ALTER acima: em bancos pré-existentes a
-- coluna só nasce naquele ALTER, então criar o índice antes falharia com "column
-- gtd_status does not exist" (mesmo bug já corrigido para is_birthdays logo abaixo).
-- Em bancos novos a coluna já vem do CREATE TABLE, então a ordem aqui também funciona.
CREATE INDEX IF NOT EXISTS idx_tasks_gtd_status ON tasks (gtd_status)
    WHERE deleted_at IS NULL AND completed_at IS NULL;

-- fase 026: lista "Aniversários" — gerenciada pelo sync Komi↔Kaguya
ALTER TABLE task_projects ADD COLUMN IF NOT EXISTS is_birthdays BOOLEAN NOT NULL DEFAULT FALSE;

-- Índice único parcial da lista "Aniversários" (fase 026).
-- DEVE vir DEPOIS do ALTER acima: em bancos pré-existentes a coluna is_birthdays
-- só nasce naquele ALTER, então criar o índice antes falharia com
-- "column is_birthdays does not exist". Em bancos novos a coluna já vem do
-- CREATE TABLE, então a ordem aqui também funciona.
-- Garante (igual ao Inbox) que só pode existir UMA lista is_birthdays no sistema.
CREATE UNIQUE INDEX IF NOT EXISTS uq_task_projects_birthdays
    ON task_projects (is_birthdays) WHERE is_birthdays;


-- ----------------------------------------------------------------------------
-- task_recurrences — regra de recorrência (1:1 com a tarefa viva da série)
-- ----------------------------------------------------------------------------
-- Tabela criada agora, mas só ganha lógica/UI na Fase 2 (012). Adormecida no MVP.
CREATE TABLE IF NOT EXISTS task_recurrences (
    id          SERIAL PRIMARY KEY,
    -- UNIQUE: cada tarefa tem no máximo uma regra. CASCADE: some com a tarefa.
    task_id     INT NOT NULL UNIQUE REFERENCES tasks(id) ON DELETE CASCADE,
    rrule       TEXT NOT NULL,                  -- regra iCal RFC 5545 (ex.: 'FREQ=MONTHLY;BYMONTHDAY=5')
    -- fixed = âncora fixa; after_completion = conta a partir da conclusão real.
    mode        TEXT NOT NULL DEFAULT 'fixed'
                CHECK (mode IN ('fixed', 'after_completion')),
    anchor_date DATE NOT NULL,                  -- âncora da série (DTSTART) — base do cálculo em modo fixed
    active      BOOLEAN NOT NULL DEFAULT TRUE,  -- FALSE = série encerrada ("complete forever"); preserva histórico
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);


-- ----------------------------------------------------------------------------
-- task_tags + task_tag_links — etiquetas N:N
-- ----------------------------------------------------------------------------
-- Criadas agora; a UI de tags (e o token #tag no quick-add) é da Fase 2.
CREATE TABLE IF NOT EXISTS task_tags (
    id          SERIAL PRIMARY KEY,
    name        TEXT NOT NULL,                  -- ex.: 'high-energy', '5min', 'donext'
    color       TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Nome único ignorando caixa (mesmo padrão de journal_emotions).
CREATE UNIQUE INDEX IF NOT EXISTS uq_task_tags_name ON task_tags (LOWER(name));

CREATE TABLE IF NOT EXISTS task_tag_links (
    task_id     INT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    tag_id      INT NOT NULL REFERENCES task_tags(id) ON DELETE CASCADE,
    PRIMARY KEY (task_id, tag_id)              -- chave composta evita link duplicado
);


-- ----------------------------------------------------------------------------
-- task_filters — smart lists (filtros salvos como objetos de primeira classe)
-- ----------------------------------------------------------------------------
-- Criada agora; lógica/UI de smart lists é da Fase 2 (012). Adormecida no MVP.
CREATE TABLE IF NOT EXISTS task_filters (
    id           SERIAL PRIMARY KEY,
    name         TEXT NOT NULL,
    icon         TEXT,
    rules        JSONB NOT NULL,                 -- regras declarativas (DSL — ver data-model.md)
    default_view TEXT NOT NULL DEFAULT 'list'
                 CHECK (default_view IN ('list', 'kanban', 'calendar', 'eisenhower')),
    position     BIGINT NOT NULL DEFAULT 0,      -- ordem na sidebar
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);


-- ----------------------------------------------------------------------------
-- kanban_views — views de board configuráveis (spec 024)
-- ----------------------------------------------------------------------------
-- Views salvas e nomeadas, GLOBAIS (sem project_id) e reutilizáveis em qualquer
-- board. Cada view captura: (a) configuração de exibição (adornos visíveis +
-- métricas dos 3 slots do rodapé) e (b) um filtro opcional (FilterRules inline,
-- mesmo DSL das smart-lists — avaliado por tools_filters._build_where_from_rules).
-- A view ativa por lista é estado de UI (localStorage), não vive aqui.
CREATE TABLE IF NOT EXISTS kanban_views (
    id          SERIAL PRIMARY KEY,
    name        TEXT NOT NULL,
    -- Built-in "Completa": semente de sistema, não deletável nem renomeável.
    is_builtin  BOOLEAN NOT NULL DEFAULT FALSE,
    display     JSONB NOT NULL,                 -- {adornos:{...}, slots:[m1,m2,m3]}
    filter      JSONB,                          -- herdado da spec 024; vira filtro salvo logo abaixo (spec 110)
    position    BIGINT NOT NULL DEFAULT 0,      -- ordem no seletor (esparsa ×1000)
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- No máximo UMA view built-in (mesma ideia do índice parcial do Inbox/done).
-- Permite o seed idempotente da "Completa" via ON CONFLICT DO NOTHING.
CREATE UNIQUE INDEX IF NOT EXISTS uq_kanban_views_builtin
    ON kanban_views (is_builtin) WHERE is_builtin;

-- Spec 110: a view cuida só da APARÊNCIA; quem guarda filtro é a smart-list (task_filters).
-- O filtro de uma view antiga vira um filtro salvo com o mesmo nome e sai da view, tudo no mesmo
-- comando (ou acontecem os dois, ou nenhum). Rodar de novo não duplica: a view já está sem filtro.
WITH antigas AS (
    SELECT id, name, filter, ROW_NUMBER() OVER (ORDER BY position, id) AS ordem
    FROM kanban_views WHERE filter IS NOT NULL
), salvas AS (
    INSERT INTO task_filters (name, rules, default_view, position)
    SELECT name, filter, 'kanban', (SELECT COALESCE(MAX(position), 0) FROM task_filters) + ordem * 1000
    FROM antigas
)
UPDATE kanban_views SET filter = NULL WHERE id IN (SELECT id FROM antigas);


-- ----------------------------------------------------------------------------
-- habits + habit_checkins — módulo de hábitos
-- ----------------------------------------------------------------------------
-- Criados agora; lógica/UI de hábitos é da Fase 4 (014). Adormecidos no MVP.
CREATE TABLE IF NOT EXISTS habits (
    id           SERIAL PRIMARY KEY,
    name         TEXT NOT NULL,
    icon         TEXT,
    color        TEXT,
    -- Frequência alvo: freq_num vezes a cada freq_den dias (ex.: 5/7 = 5x por semana).
    freq_num     SMALLINT NOT NULL DEFAULT 1,
    freq_den     SMALLINT NOT NULL DEFAULT 1,
    -- Hábito mensurável: meta numérica por check-in (NULL = sim/não).
    target_value NUMERIC,
    unit         TEXT,                           -- ex.: 'páginas', 'min'
    archived_at  TIMESTAMPTZ,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (freq_num >= 1 AND freq_den >= 1 AND freq_num <= freq_den)
);

CREATE TABLE IF NOT EXISTS habit_checkins (
    id          SERIAL PRIMARY KEY,
    habit_id    INT NOT NULL REFERENCES habits(id) ON DELETE CASCADE,
    date        DATE NOT NULL,
    value       NUMERIC,                         -- valor medido (NULL em hábito sim/não)
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (habit_id, date)                      -- um check-in por dia por hábito
);

CREATE INDEX IF NOT EXISTS idx_habit_checkins_date ON habit_checkins (habit_id, date);


-- ----------------------------------------------------------------------------
-- calendar_prefs — preferências de calendário (visibilidade + cor por calendário)
-- ----------------------------------------------------------------------------
-- Persistidas entre sessões. Alimentadas pelo calendar_hub (fatia 019).
-- calendar_id corresponde ao id do CalendarItem/SOURCE (ex.: 'kaguya', 'nami', 'gcal').
CREATE TABLE IF NOT EXISTS calendar_prefs (
    calendar_id  TEXT PRIMARY KEY,            -- id do calendário conectado
    visible      BOOL NOT NULL DEFAULT TRUE,  -- mostrar/ocultar no grid e no mês
    color        TEXT,                        -- cor OKLCH sobrescrita (NULL = cor padrão do cal.)
    position     INT  NOT NULL DEFAULT 0      -- ordem na coluna lateral
);


-- ----------------------------------------------------------------------------
-- birthday_sync_links — ponte 1:1 entre person_dates (Komi) e tasks type=birthday (Kaguya)
-- Criada na fase 026 para o sync bidirecional de aniversários.
-- ----------------------------------------------------------------------------
-- Cada linha mapeia exatamente um person_date a uma task de aniversário.
-- FKs:
--   person_date_id → person_dates(id): CASCADE — apagar o person_date remove o link
--   task_id → tasks(id): CASCADE — apagar a task (hard delete) remove o link
--     (soft delete em tasks NÃO dispara cascade — o link persiste para que o sync
--      saiba que a tarefa foi soft-deletada e não tente criar uma nova)
-- komi_label: cópia do label original para o log/diagnóstico.
CREATE TABLE IF NOT EXISTS birthday_sync_links (
    person_date_id  INT NOT NULL UNIQUE REFERENCES person_dates(id) ON DELETE CASCADE,
    task_id         INT NOT NULL UNIQUE REFERENCES tasks(id) ON DELETE CASCADE,
    komi_label      TEXT NOT NULL DEFAULT 'aniversário',  -- cópia do label (para diagnóstico)
    created_at      TIMESTAMPTZ DEFAULT now()
);

-- Índice no task_id para acelerar a consulta Kaguya→Komi (push_birthday lê por task_id).
-- person_date_id já tem índice implícito pelo UNIQUE.
CREATE INDEX IF NOT EXISTS idx_bsl_task ON birthday_sync_links (task_id);


-- ----------------------------------------------------------------------------
-- tiny_experiments + tiny_experiment_logs — Tiny Experiments (spec 029)
-- ----------------------------------------------------------------------------
-- Um "experimento" é uma prática testável COM PRAZO ("Vou [ação] por [duração]"),
-- com check-ins periódicos (fez? / sensação / nota) cuja aderência PERDOA falhas
-- (razão simples cumpridos/esperados, calculada na leitura pelo motor puro
-- experiment_adherence.py — nunca persistida). Difere do hábito (contínuo, sem fim):
-- o experimento é curto, tem início/fim e encerra com uma revisão (veredicto +
-- aprendizado). Ver specs/029-tasks-tiny-experiments/data-model.md.
CREATE TABLE IF NOT EXISTS tiny_experiments (
    id                  SERIAL PRIMARY KEY,
    title               TEXT NOT NULL,                  -- a fórmula "Vou [ação] por [duração]" (FR-001)
    why                 TEXT,                           -- porquê/motivação (opcional, FR-002)
    hypothesis          TEXT,                           -- "talvez se eu __, então __" (opcional, FR-002)
    -- Cadência do check-in: diária (um por dia) ou semanal (um por semana de calendário).
    cadence             TEXT NOT NULL DEFAULT 'daily'
                        CHECK (cadence IN ('daily', 'weekly')),
    start_date          DATE NOT NULL,                  -- início (FR-001)
    end_date            DATE NOT NULL,                  -- fim (FR-001)
    -- Ciclo de vida: ativo → pausado ⇄ ativo → concluído (terminal). Ver data-model.md.
    status              TEXT NOT NULL DEFAULT 'active'
                        CHECK (status IN ('active', 'paused', 'completed')),
    -- Pausa (D4): data em que entrou em pausa (NULL quando ativo/concluído) + acumulador
    -- de dias já pausados. Juntos descontam os períodos pausados da aderência (FR-017).
    paused_at           DATE,
    paused_period_days  INTEGER NOT NULL DEFAULT 0,
    -- Revisão de encerramento (FR-010): veredicto + aprendizado.
    verdict             TEXT CHECK (verdict IN ('persist', 'pause', 'pivot')),
    review              TEXT,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- O fim nunca pode ser antes do início (edge case da spec).
    CHECK (end_date >= start_date)
);

-- Índice parcial da lista de ativos/pausados (a listagem padrão exclui concluídos).
CREATE INDEX IF NOT EXISTS idx_tiny_experiments_open
    ON tiny_experiments (status) WHERE status <> 'completed';

-- Um check-in por período de um experimento (o "tracker").
CREATE TABLE IF NOT EXISTS tiny_experiment_logs (
    id            SERIAL PRIMARY KEY,
    experiment_id INTEGER NOT NULL REFERENCES tiny_experiments(id) ON DELETE CASCADE,  -- hard delete (D3)
    -- O dia (cadência diária) ou a SEGUNDA-FEIRA da semana (cadência semanal, D2).
    period_date   DATE NOT NULL,
    done          BOOLEAN NOT NULL,                     -- fez? (obrigatório, FR-005)
    feeling       SMALLINT CHECK (feeling BETWEEN 1 AND 5),  -- sensação 1–5 (opcional, FR-005)
    note          TEXT,                                 -- nota livre (opcional, FR-005)
    auto_logged   BOOLEAN NOT NULL DEFAULT FALSE,       -- TRUE quando gerado por task/hábito vinculado
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- Um único check-in por período (FR-006) — habilita o upsert ON CONFLICT.
    UNIQUE (experiment_id, period_date)
);

-- Bancos existentes: garante a coluna auto_logged (CREATE TABLE IF NOT EXISTS é no-op).
ALTER TABLE tiny_experiment_logs ADD COLUMN IF NOT EXISTS auto_logged BOOLEAN NOT NULL DEFAULT FALSE;

-- Vínculo N:N Experimento ↔ Tasks/Hábitos (checkpoints planejáveis do experimento).
-- Excluir o experimento remove só os vínculos (ON DELETE CASCADE), nunca as tarefas ou hábitos.
CREATE TABLE IF NOT EXISTS tiny_experiment_links (
    id            SERIAL PRIMARY KEY,
    experiment_id INTEGER NOT NULL REFERENCES tiny_experiments(id) ON DELETE CASCADE,
    item_type     TEXT NOT NULL CHECK (item_type IN ('task', 'habit')),
    item_id       INTEGER NOT NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (experiment_id, item_type, item_id)
);
CREATE INDEX IF NOT EXISTS idx_tiny_experiment_links_exp
    ON tiny_experiment_links (experiment_id);
CREATE INDEX IF NOT EXISTS idx_tiny_experiment_links_item
    ON tiny_experiment_links (item_type, item_id);
-- LEGADO desde "check-in = ocorrência": não é mais lido nem escrito. O experimento aponta para a série
-- da tarefa (tiny_experiments.series_id, abaixo); scripts/migrate_kaguya_experiment_series.py converte.


-- ----------------------------------------------------------------------------
-- goals + goal_milestones — Metas (spec 030)
-- ----------------------------------------------------------------------------
-- Uma "meta" é a camada de DIREÇÃO com prazo à qual os experimentos/tarefas/hábitos
-- (os "movimentos") se vinculam. O progresso combina uma métrica-alvo (atual/alvo) e
-- marcos (concluídos/total), calculado na leitura pelo motor puro goal_progress.py —
-- nunca persistido. Encerra com uma revisão (desfecho + aprendizado). Ver
-- specs/030-tasks-metas/data-model.md.
CREATE TABLE IF NOT EXISTS goals (
    id              SERIAL PRIMARY KEY,
    title           TEXT NOT NULL,                  -- título específico (FR-001)
    why             TEXT,                           -- porquê/motivação/valor (opcional, FR-002)
    life_area       TEXT,                           -- área da vida (etiqueta livre opcional, FR-003)
    -- Métrica-alvo (opcional): NULL = meta sem métrica numérica (progresso só por marcos/desfecho).
    metric_target   NUMERIC,
    metric_unit     TEXT,                           -- unidade da métrica (ex.: "livros")
    metric_current  NUMERIC NOT NULL DEFAULT 0,     -- valor atual da métrica (FR-005)
    deadline        DATE NOT NULL,                  -- prazo (FR-001)
    anti_goals      TEXT,                           -- o que evitar no caminho (opcional, FR-006)
    accountability  TEXT,                           -- nota de responsabilização (opcional, FR-006)
    -- Ciclo de vida: ativa → encerrada (terminal). Ver data-model.md.
    status          TEXT NOT NULL DEFAULT 'active'
                    CHECK (status IN ('active', 'closed')),
    -- Revisão de encerramento (FR-013): desfecho + aprendizado.
    outcome         TEXT CHECK (outcome IN ('achieved', 'missed', 'revise')),
    review          TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Índice parcial da lista de ativas (a listagem padrão exclui as encerradas).
CREATE INDEX IF NOT EXISTS idx_goals_active
    ON goals (status) WHERE status = 'active';

-- Um marco nomeado dentro de uma meta (contribui para o progresso por marcos).
CREATE TABLE IF NOT EXISTS goal_milestones (
    id          SERIAL PRIMARY KEY,
    goal_id     INTEGER NOT NULL REFERENCES goals(id) ON DELETE CASCADE,  -- some com a meta (D4)
    title       TEXT NOT NULL,                      -- nome do marco (FR-004)
    done        BOOLEAN NOT NULL DEFAULT FALSE,     -- concluído/pendente (FR-005)
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()  -- ordena a lista (ASC)
);

CREATE INDEX IF NOT EXISTS idx_goal_milestones_goal ON goal_milestones (goal_id);

-- Vínculo Meta↔Movimento (D1): uma coluna goal_id nullable em cada tabela de execução da
-- Kaguya. Cardinalidade "um item ↔ no máximo uma meta" imposta pela coluna única. FK
-- ON DELETE SET NULL ⇒ excluir a meta DESVINCULA sem apagar o item (FR-010/SC-005).
-- Idempotente (bancos pré-existentes). As tabelas goals/goal_milestones acima já existem
-- neste ponto, então as FKs abaixo resolvem. tiny_experiments é a coluna reservada pela 029 (D5).
ALTER TABLE tiny_experiments ADD COLUMN IF NOT EXISTS goal_id INTEGER REFERENCES goals(id) ON DELETE SET NULL;
ALTER TABLE tasks            ADD COLUMN IF NOT EXISTS goal_id INTEGER REFERENCES goals(id) ON DELETE SET NULL;
ALTER TABLE habits           ADD COLUMN IF NOT EXISTS goal_id INTEGER REFERENCES goals(id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS idx_tiny_experiments_goal ON tiny_experiments (goal_id) WHERE goal_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_tasks_goal            ON tasks (goal_id)            WHERE goal_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_habits_goal           ON habits (goal_id)           WHERE goal_id IS NOT NULL;


-- ----------------------------------------------------------------------------
-- goal_external_links + metric_mode + habits.source_provider_id — spec 036
-- ----------------------------------------------------------------------------
-- Vínculo Meta↔item de OUTRO agente (ex.: livro da Frieren) e fonte automática de
-- check-in de hábito (ex.: diário da Violet). Nada aqui referencia tabelas de outros
-- agentes por FK — o dono do dado (Frieren/Journal) é resolvido em runtime por um
-- registry de provedores (agents/kaguya/goal_link_providers.py e
-- habit_source_providers.py), nunca por SQL direto entre agentes (Constitution I/III).
-- Ver specs/036-goal-habit-links/data-model.md.

-- Modo da métrica de uma meta: 'manual' (comportamento atual, editável) ou 'auto'
-- (valor calculado na leitura a partir dos vínculos externos — nunca persistido).
ALTER TABLE goals ADD COLUMN IF NOT EXISTS metric_mode TEXT NOT NULL DEFAULT 'manual'
    CHECK (metric_mode IN ('manual', 'auto'));

-- Vínculo genérico meta ↔ entidade externa. NÃO exclusivo (o mesmo item pode contar
-- para mais de uma meta — diferente do vínculo de movimentos internos da 030, que é
-- 1:1 via coluna goal_id). provider_id é a chave do registry (ex.: 'frieren_books');
-- entity_id é sempre TEXT para absorver UUID e SERIAL (mesmo padrão de person_links
-- da Komi). ON DELETE CASCADE: excluir a meta remove os vínculos, nunca a entidade de
-- origem (FR-011).
CREATE TABLE IF NOT EXISTS goal_external_links (
    id          SERIAL PRIMARY KEY,
    goal_id     INTEGER NOT NULL REFERENCES goals(id) ON DELETE CASCADE,
    provider_id TEXT NOT NULL,
    entity_id   TEXT NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (goal_id, provider_id, entity_id)
);

CREATE INDEX IF NOT EXISTS idx_goal_external_links_goal ON goal_external_links (goal_id);

-- Fonte automática de check-in de um hábito: chave do registry de
-- habit_source_providers (ex.: 'violet_diary', 'frieren_reading'), ou NULL (hábito
-- manual, comportamento atual). Sem FK/CHECK contra o registry — um provedor removido
-- degrada para "sem atividade" (best-effort), nunca erro. Check-ins automáticos NUNCA
-- são gravados em habit_checkins (calculados na leitura, mesclados em memória).
ALTER TABLE habits ADD COLUMN IF NOT EXISTS source_provider_id TEXT;


-- ----------------------------------------------------------------------------
-- task_contexts — contextos de execução dedicados (spec 034)
-- ----------------------------------------------------------------------------
-- Etiqueta de execução gerenciável (nome, ícone opcional, ordem) — NÃO é tag (N:N);
-- é campo dedicado, no máximo um contexto por tarefa. Sem SEED: o usuário começa com
-- zero contextos e cria os seus pela UI (clarificação da spec). Criada aqui (depois de
-- `tasks`) para que a FK de `tasks.context_id` abaixo resolva.
CREATE TABLE IF NOT EXISTS task_contexts (
    id          SERIAL PRIMARY KEY,
    name        TEXT NOT NULL,
    icon        TEXT,
    position    BIGINT NOT NULL DEFAULT 0,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Nome único ignorando caixa (mesmo padrão de task_tags / journal_emotions).
CREATE UNIQUE INDEX IF NOT EXISTS uq_task_contexts_name ON task_contexts (LOWER(name));

-- Coluna em `tasks` (idempotente — banco novo ou pré-existente). ON DELETE SET NULL:
-- excluir um contexto apenas desassocia as tarefas, nunca as apaga.
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS context_id INT REFERENCES task_contexts(id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS idx_tasks_context ON tasks (context_id)
    WHERE context_id IS NOT NULL;


-- ----------------------------------------------------------------------------
-- Migração — tags reservadas (#aguardando/#algum-dia) → gtd_status real (spec 034)
-- ----------------------------------------------------------------------------
-- Idempotente: o "WHERE t.gtd_status IS NULL" garante que rodar de novo não sobrescreve
-- nem duplica — na 2ª execução as tags já foram removidas pelos DELETEs abaixo, então os
-- UPDATEs não casam mais nada. Ver specs/034-tasks-gtd-core/data-model.md.
--
-- "desde quando" (waiting_since) usa o timestamp desta migração (fallback) — o schema
-- NUNCA guardou quando uma tag foi vinculada a uma tarefa (task_tag_links não tem
-- created_at), então o timestamp real de quando a tag foi adicionada não é rastreável
-- (research.md R3). Instrumentar isso agora só serviria a esta migração one-shot, para
-- um dado que deixa de existir quando as tags somem logo abaixo.
UPDATE tasks t SET gtd_status = 'waiting', waiting_since = now()
FROM task_tag_links l JOIN task_tags g ON g.id = l.tag_id
WHERE l.task_id = t.id AND LOWER(g.name) = 'aguardando' AND t.gtd_status IS NULL;

UPDATE tasks t SET gtd_status = 'someday'
FROM task_tag_links l JOIN task_tags g ON g.id = l.tag_id
WHERE l.task_id = t.id AND LOWER(g.name) = 'algum-dia' AND t.gtd_status IS NULL;

-- Remove os vínculos e as próprias tags reservadas (FR-010 — "MUST remover" após a conversão).
DELETE FROM task_tag_links WHERE tag_id IN (
    SELECT id FROM task_tags WHERE LOWER(name) IN ('aguardando', 'algum-dia')
);
DELETE FROM task_tags WHERE LOWER(name) IN ('aguardando', 'algum-dia');


-- ----------------------------------------------------------------------------
-- task_weekly_reviews — revisão semanal guiada (spec 035)
-- ----------------------------------------------------------------------------
-- Registro leve de UM ritual: início, fim (NULL enquanto aberta), passos já vistos
-- (subconjunto de _ALL_STEPS em tools_review.py) e uma nota final opcional. Os DADOS
-- exibidos em cada passo NUNCA são snapshotados aqui — são sempre consultados ao vivo
-- (data-model.md § "Consultas derivadas dos passos").
CREATE TABLE IF NOT EXISTS task_weekly_reviews (
    id           SERIAL PRIMARY KEY,
    started_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at TIMESTAMPTZ,
    steps_seen   TEXT[] NOT NULL DEFAULT '{}',
    note         TEXT
);

-- No máximo UMA revisão aberta por vez (FR-005) — garantia de SCHEMA, não só de
-- aplicação: iniciar uma revisão com outra aberta sempre retoma (nunca faz um 2º INSERT).
CREATE UNIQUE INDEX IF NOT EXISTS uq_task_weekly_reviews_open
    ON task_weekly_reviews ((true)) WHERE completed_at IS NULL;

-- Histórico ordenado por conclusão — serve o indicador "última revisão há N dias" (US4).
CREATE INDEX IF NOT EXISTS idx_task_weekly_reviews_completed_at
    ON task_weekly_reviews (completed_at DESC) WHERE completed_at IS NOT NULL;

-- Marca de "última revisão" por LISTA (passo 4 do ritual) — propriedade da lista, não da
-- revisão (pode ser marcada revisada fora do wizard também). Idempotente em bancos existentes.
ALTER TABLE task_projects ADD COLUMN IF NOT EXISTS last_reviewed_at TIMESTAMPTZ;


-- ----------------------------------------------------------------------------
-- SEED — Inbox indelével (a única lista que nasce com o sistema)
-- ----------------------------------------------------------------------------
-- ON CONFLICT DO NOTHING + índice único parcial uq_task_projects_inbox garantem
-- que rodar o schema de novo não cria um segundo Inbox.
INSERT INTO task_projects (name, is_inbox, icon)
VALUES ('Inbox', TRUE, '📥')
ON CONFLICT DO NOTHING;


-- ----------------------------------------------------------------------------
-- SEED — view de Kanban built-in "Completa" (spec 024)
-- ----------------------------------------------------------------------------
-- Todos os adornos ligados + slots default. É a view default de qualquer board
-- sem seleção prévia e o baseline de fidelidade visual (A1/A8). ON CONFLICT DO
-- NOTHING + uq_kanban_views_builtin garantem que rodar de novo não duplica.
INSERT INTO kanban_views (name, is_builtin, display, filter, position)
VALUES (
    'Completa', TRUE,
    '{"adornos":{"capacity_meter":true,"subtask_ring":true,"summary_footer":true,"card_chips":true},"slots":["abertas","tempo_estimado","em_andamento"]}'::jsonb,
    NULL, 1000
)
ON CONFLICT DO NOTHING;


-- ----------------------------------------------------------------------------
-- focus_sessions + focus_prefs — Foco / Pomodoro (spec 037)
-- ----------------------------------------------------------------------------
-- Registro atômico de uma sessão de foco. Tudo mais (tempo restante, fase,
-- estatísticas do dia/semana) é CALCULADO NA LEITURA a partir de started_at —
-- nunca um cronômetro persistido nem contado no cliente (mesmo princípio de
-- "nada persistido derivado" das specs 029/030/036). Ver
-- specs/037-tasks-focus-pomodoro/data-model.md.
CREATE TABLE IF NOT EXISTS focus_sessions (
    id                   SERIAL PRIMARY KEY,
    -- Tarefa vinculada (opcional — sessão "avulsa" quando NULL). ON DELETE SET NULL:
    -- apagar a tarefa não apaga a sessão, ela só vira avulsa (edge case do spec.md).
    task_id              INTEGER REFERENCES tasks(id) ON DELETE SET NULL,
    -- Hábito vinculado (opcional, spec 062) — "focar NO hábito X". Concluir a sessão
    -- faz o check-in do hábito na mesma transação (ver tools_habits._check_in_on_cursor).
    habit_id             INTEGER REFERENCES habits(id) ON DELETE SET NULL,
    started_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    ended_at             TIMESTAMPTZ,                 -- NULL = sessão ativa (aberta)
    duration_planned_min INTEGER NOT NULL,             -- foco planejado, congelado no início
    break_planned_min    INTEGER NOT NULL,             -- pausa planejada, congelada no início
    -- Desfecho (spec 062, substitui o antigo `completed` booleano — distinguir desistência
    -- de abandono é o que torna "onde falhei" visível). NULL enquanto a sessão está aberta.
    outcome              TEXT CHECK (outcome IN ('completed', 'cancelled', 'abandoned')),
    cancel_reason         TEXT,                        -- livre, opcional — só quando outcome='cancelled'
    note                 TEXT
);

-- No máximo UMA sessão aberta por vez (FR-003) — garantia de schema (mesmo padrão
-- de uq_task_weekly_reviews_open da spec 035).
CREATE UNIQUE INDEX IF NOT EXISTS uq_focus_sessions_open
    ON focus_sessions ((true)) WHERE ended_at IS NULL;

-- Histórico por dia/semana (agregação usa ended_at quando existe, senão started_at).
CREATE INDEX IF NOT EXISTS idx_focus_sessions_started_at ON focus_sessions (started_at DESC);

-- Preferência de duração (foco/pausa) lembrada entre sessões — tabela de 1 linha,
-- mesmo padrão de calendar_prefs (fatia 019), mas com uma linha fixa (id=1) em vez
-- de uma linha por fonte, já que aqui só existe UMA preferência global.
CREATE TABLE IF NOT EXISTS focus_prefs (
    id        INTEGER PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    focus_min INTEGER NOT NULL DEFAULT 25,
    break_min INTEGER NOT NULL DEFAULT 5
);

INSERT INTO focus_prefs (id, focus_min, break_min) VALUES (1, 25, 5)
ON CONFLICT (id) DO NOTHING;

-- ----------------------------------------------------------------------------
-- focus_sessions.outcome/cancel_reason/habit_id — Foco gameficado (spec 062)
-- ----------------------------------------------------------------------------
-- Bancos pré-existentes: colunas soltas primeiro (padrão do arquivo, ver nota da
-- linha ~160), constraint em bloco condicional, backfill, e só então remoção da
-- coluna antiga — em qualquer ordem que essa migração rode, ela é idempotente.
ALTER TABLE focus_sessions ADD COLUMN IF NOT EXISTS habit_id INTEGER REFERENCES habits(id) ON DELETE SET NULL;
ALTER TABLE focus_sessions ADD COLUMN IF NOT EXISTS outcome TEXT;
ALTER TABLE focus_sessions ADD COLUMN IF NOT EXISTS cancel_reason TEXT;
-- Hora da pausa em andamento (spec 093); NULL = correndo. Ao retomar, `started_at` anda pelo tempo parado.
ALTER TABLE focus_sessions ADD COLUMN IF NOT EXISTS paused_at TIMESTAMPTZ;
-- Foco com o nome de uma leitura, estudo ou jogo (spec 100): `book`, `game` ou `deck` e o id; `free` e o nome escrito à mão. Vazias = foco comum.
ALTER TABLE focus_sessions ADD COLUMN IF NOT EXISTS activity_kind TEXT;
ALTER TABLE focus_sessions ADD COLUMN IF NOT EXISTS activity_ref TEXT;
-- Cronômetro: conta para cima, sem fim marcado. `duration_planned_min` guarda só o limite de 12 horas.
ALTER TABLE focus_sessions ADD COLUMN IF NOT EXISTS count_up BOOLEAN NOT NULL DEFAULT FALSE;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'focus_sessions_outcome_check'
    ) THEN
        ALTER TABLE focus_sessions ADD CONSTRAINT focus_sessions_outcome_check
            CHECK (outcome IN ('completed', 'cancelled', 'abandoned'));
    END IF;
END $$;

-- Backfill do antigo `completed` booleano: true -> completed, false -> cancelled.
-- Não há como recuperar retroativamente quais eram abandonos (a distinção só passou
-- a existir com o outcome) — sessões passadas encerradas por timeout ficam como
-- 'cancelled', não 'abandoned'. Só roda em bancos que ainda têm a coluna antiga.
DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_name = 'focus_sessions' AND column_name = 'completed'
    ) THEN
        UPDATE focus_sessions SET outcome = 'completed' WHERE completed IS TRUE AND outcome IS NULL;
        UPDATE focus_sessions SET outcome = 'cancelled' WHERE completed IS FALSE AND outcome IS NULL;
        ALTER TABLE focus_sessions DROP COLUMN completed;
    END IF;
END $$;

-- Agregação por hábito (overview de foco + provider kaguya_focus) — spec 062.
-- DEVE vir DEPOIS do ALTER acima: em bancos pré-existentes a coluna habit_id só
-- nasce naquele ALTER (o CREATE TABLE IF NOT EXISTS é no-op numa tabela que já
-- existe), então criar o índice antes falharia com "column habit_id does not
-- exist" (mesmo bug já corrigido para gtd_status/is_birthdays acima).
CREATE INDEX IF NOT EXISTS idx_focus_sessions_habit ON focus_sessions (habit_id)
    WHERE habit_id IS NOT NULL;


-- ----------------------------------------------------------------------------
-- task_projects.context + calendar_prefs.context — Meu Dia Trabalho/Pessoal (spec 038)
-- ----------------------------------------------------------------------------
-- O contexto de uma TAREFA nunca é uma coluna própria — é sempre herdado por JOIN
-- da lista atual (task_projects.context). Isso torna "mover de lista" atualizar o
-- contexto automaticamente, sem trigger nem risco de divergência. Ver
-- specs/038-meudia-work-context/data-model.md.
ALTER TABLE task_projects ADD COLUMN IF NOT EXISTS context TEXT NOT NULL DEFAULT 'personal';

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'task_projects_context_check'
    ) THEN
        ALTER TABLE task_projects ADD CONSTRAINT task_projects_context_check
            CHECK (context IN ('personal', 'work'));
    END IF;
    -- Garantia de SCHEMA (não só aplicação): o Inbox é sempre Pessoal.
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'task_projects_inbox_personal_check'
    ) THEN
        ALTER TABLE task_projects ADD CONSTRAINT task_projects_inbox_personal_check
            CHECK (NOT is_inbox OR context = 'personal');
    END IF;
END $$;

-- Contexto por calendário conectado (reaproveita a tabela de prefs da fatia 019 —
-- mesmo lugar de visible/color/position, não uma tabela nova).
ALTER TABLE calendar_prefs ADD COLUMN IF NOT EXISTS context TEXT NOT NULL DEFAULT 'personal';

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'calendar_prefs_context_check'
    ) THEN
        ALTER TABLE calendar_prefs ADD CONSTRAINT calendar_prefs_context_check
            CHECK (context IN ('personal', 'work'));
    END IF;
END $$;


-- ----------------------------------------------------------------------------
-- tasks.due_reminder_sent_at — lembrete pontual de vencimento (spec 064, notificações)
-- ----------------------------------------------------------------------------
-- Trava de "já notifiquei esta ocorrência" para o job kaguya_due_reminders (scheduler/,
-- a cada 5 min): NULL = ainda não avisou; timestamp = já avisou, não repete. Reagendar
-- (due_date/due_time mudam em update_task) zera de volta pra NULL — rearma o alarme.
-- Tarefas recorrentes não precisam de reset especial: cada ocorrência já nasce como uma
-- linha NOVA (modelo "completar-e-gerar", agents/kaguya/CLAUDE.md § Recorrência).
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS due_reminder_sent_at TIMESTAMPTZ;


-- ----------------------------------------------------------------------------
-- myday_prefs — modo férias: ocultar contexto Trabalho no Meu Dia + digest (spec 065)
-- ----------------------------------------------------------------------------
-- Preferência global de 1 linha (mesmo padrão de focus_prefs) — persistida no banco
-- (não localStorage) para sobreviver entre sessões/dispositivos e ser lida também pelo
-- digest matinal (WhatsApp, agents/kaguya/digest.py). Quando hide_work=true, list_my_day()
-- e build_digest_context() excluem itens com contexto 'work' (tarefas + eventos).
CREATE TABLE IF NOT EXISTS myday_prefs (
    id        INTEGER PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    hide_work BOOLEAN NOT NULL DEFAULT FALSE
);

INSERT INTO myday_prefs (id, hide_work) VALUES (1, FALSE)
ON CONFLICT (id) DO NOTHING;


-- ----------------------------------------------------------------------------
-- habit_schedules + habits.reminder_lead_min/duration_min/my_day_date — spec 067
-- ----------------------------------------------------------------------------
-- Alertas de hábito no Google Calendar ("Kaguya — Hábitos", calendário dedicado,
-- separado de "Kaguya — Tarefas") + seleção do hábito para o Meu Dia. Deliberadamente
-- INDEPENDENTE de freq_num/freq_den (a régua de consistência do habit_strength) — os
-- dias marcados aqui são só o alarme, nunca entram no cálculo da força do hábito.
ALTER TABLE habits ADD COLUMN IF NOT EXISTS reminder_lead_min SMALLINT NOT NULL DEFAULT 0;
ALTER TABLE habits ADD COLUMN IF NOT EXISTS duration_min      INT;   -- NULL = sem duração declarada
ALTER TABLE habits ADD COLUMN IF NOT EXISTS my_day_date       DATE;  -- selecionado p/ o Meu Dia desta data (mesmo padrão de tasks.my_day_date)

CREATE INDEX IF NOT EXISTS idx_habits_my_day ON habits (my_day_date) WHERE my_day_date IS NOT NULL;

-- No máximo UM horário de alerta por dia da semana, por hábito. Cada linha vira um
-- evento recorrente semanal no calendário "Kaguya — Hábitos" (agents/kaguya/gcal_sync.py).
-- weekday guarda o código iCal (MO..SU), não um índice numérico — o repo tem duas
-- convenções conflitantes de índice de dia (recurrence.py: segunda=0; dateUtils.ts
-- WEEKDAY_1: domingo=0) e o código iCal é literalmente o valor que vai pro BYDAY da
-- RRULE, sem conversão no caminho crítico.
CREATE TABLE IF NOT EXISTS habit_schedules (
    id              SERIAL PRIMARY KEY,
    habit_id        INT  NOT NULL REFERENCES habits(id) ON DELETE CASCADE,
    weekday         TEXT NOT NULL,          -- código iCal: MO, TU, WE, TH, FR, SA, SU
    time_of_day     TIME,                   -- wall-clock local (America/Sao_Paulo); NULL = evento de dia inteiro
    google_event_id TEXT,                   -- id do evento recorrente espelho (NULL = ainda não sincronizado)
    UNIQUE (habit_id, weekday),
    CHECK (weekday IN ('MO','TU','WE','TH','FR','SA','SU'))
);
CREATE INDEX IF NOT EXISTS idx_habit_schedules_habit ON habit_schedules (habit_id);


-- ============================================================================
-- SPEC 075 — Kaguya no Design System + app de tarefas completo
-- ----------------------------------------------------------------------------
-- Tudo idempotente. O bloco entre os marcadores BEGIN/END abaixo é lido também por
-- scripts/migrate_kaguya_ds.py (fonte única do DDL; o script só acrescenta os backfills).
-- ============================================================================
-- BEGIN SPEC 075

-- ── Espaço Trabalho/Pessoal: o GRUPO guarda o espaço e as listas novas herdam dele ──────────────
-- (task_projects.context já existe — spec 038. Só o grupo ganha o campo; a herança é da camada de lógica.)
ALTER TABLE task_project_groups ADD COLUMN IF NOT EXISTS context TEXT NOT NULL DEFAULT 'personal';

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'task_project_groups_context_check'
    ) THEN
        ALTER TABLE task_project_groups ADD CONSTRAINT task_project_groups_context_check
            CHECK (context IN ('personal', 'work'));
    END IF;
END $$;

-- ── Listas: excluir ≠ arquivar, cadência de revisão e projeto sequencial ─────────────────────────
-- deleted_at: lista EXCLUÍDA (some de tudo, restaurável pela lixeira). archived_at continua sendo
-- "arquivada" (some das views, aparece em Arquivadas). Antes, excluir só gravava archived_at.
ALTER TABLE task_projects ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMPTZ;
-- A cada quantos dias a lista precisa de revisão (NULL = sem cadência). Alimenta "precisa revisar".
ALTER TABLE task_projects ADD COLUMN IF NOT EXISTS review_interval_days INT
    CHECK (review_interval_days IS NULL OR review_interval_days > 0);
-- Projeto sequencial: só a próxima ação (a primeira tarefa aberta, por posição) aparece nas visões.
ALTER TABLE task_projects ADD COLUMN IF NOT EXISTS sequential BOOLEAN NOT NULL DEFAULT FALSE;

-- ── Tarefas: data de início (adiar), aguardando com pessoa e série de recorrência ────────────────
-- start_date: a tarefa só aparece nas visões a partir deste dia (defer date do OmniFocus/Things).
-- Diferente de start_at, que é o bloco de horário do calendário.
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS start_date DATE;
-- Aguardando com pessoa: id da pessoa na Komi (people.id é TEXT/UUID). Sem FK de propósito — a
-- integridade é da camada de lógica, como em person_links (a Komi pode nem estar aplicada).
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS waiting_person_id TEXT;
-- Quando cobrar: no dia, a tarefa "aguardando" cai no Meu Dia.
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS follow_up_date DATE;
-- Identidade da série de uma recorrente: todas as ocorrências (concluídas e a viva) compartilham.
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS series_id UUID;

-- deadline: prazo final (data fim). due_date = quando pretendo fazer; deadline = até quando posso terminar.
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS deadline DATE;
CREATE INDEX IF NOT EXISTS idx_tasks_deadline ON tasks (deadline)
    WHERE deadline IS NOT NULL AND deleted_at IS NULL AND completed_at IS NULL;

CREATE INDEX IF NOT EXISTS idx_tasks_start_date ON tasks (start_date)
    WHERE start_date IS NOT NULL AND deleted_at IS NULL AND completed_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_tasks_follow_up ON tasks (follow_up_date)
    WHERE follow_up_date IS NOT NULL AND deleted_at IS NULL AND completed_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_tasks_series ON tasks (series_id) WHERE series_id IS NOT NULL;

-- ── Agenda do usuário: expediente, almoço, acordar/dormir (linha única, como myday_prefs) ────────
-- Base dos DOIS "tempos livres": o do trabalho (expediente − almoço − compromissos) e o geral
-- (acordar→dormir − expediente − compromissos). weekday em ISO (1=segunda … 7=domingo; Python
-- isoweekday) — o repo mistura outras convenções, então este campo é documentado explicitamente.
-- sleep_time menor que wake_time = dorme depois da meia-noite (ex.: acorda 07:00, dorme 01:00).
CREATE TABLE IF NOT EXISTS kaguya_schedule_prefs (
    id            INTEGER PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    work_days     SMALLINT[] NOT NULL DEFAULT '{1,2,3,4,5}',
    work_start    TIME NOT NULL DEFAULT '09:00',
    work_end      TIME NOT NULL DEFAULT '18:00',
    lunch_start   TIME DEFAULT '12:00',
    lunch_end     TIME DEFAULT '13:00',
    -- TRUE = o almoço conta como tempo livre; FALSE (padrão) = é descontado do expediente.
    lunch_is_free BOOLEAN NOT NULL DEFAULT FALSE,
    wake_time     TIME NOT NULL DEFAULT '07:00',
    sleep_time    TIME NOT NULL DEFAULT '23:00',
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (work_end > work_start),
    CHECK (lunch_start IS NULL OR lunch_end IS NULL OR lunch_end > lunch_start)
);

INSERT INTO kaguya_schedule_prefs (id) VALUES (1) ON CONFLICT (id) DO NOTHING;

-- Exceções pontuais: "vou trabalhar neste sábado" (works = TRUE) ou "folga nesta terça" (works = FALSE).
-- work_start/work_end NULL = usa o horário padrão da agenda.
CREATE TABLE IF NOT EXISTS kaguya_schedule_overrides (
    day         DATE PRIMARY KEY,
    works       BOOLEAN NOT NULL,
    work_start  TIME,
    work_end    TIME,
    note        TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK ((work_start IS NULL) = (work_end IS NULL)),
    CHECK (work_start IS NULL OR work_end > work_start)
);

-- ── Dependências: "esta tarefa só pode começar depois daquela" ───────────────────────────────────
-- Bloqueada = tem pelo menos uma dependência com blocked_by_id ainda aberta. Ciclos são barrados
-- pela camada de lógica (como o anti-ciclo de parent_id).
CREATE TABLE IF NOT EXISTS task_dependencies (
    task_id        INT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    blocked_by_id  INT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (task_id, blocked_by_id),
    CHECK (task_id <> blocked_by_id)
);

CREATE INDEX IF NOT EXISTS idx_task_dependencies_blocker ON task_dependencies (blocked_by_id);

-- ── Templates de tarefa e de lista (duplicar e reaplicar) ────────────────────────────────────────
-- payload: snapshot em JSON (tarefa com subtarefas/tags/estimativa; lista com colunas e tarefas),
-- com datas RELATIVAS ao momento da aplicação (ex.: due_offset_days).
CREATE TABLE IF NOT EXISTS task_templates (
    id          SERIAL PRIMARY KEY,
    kind        TEXT NOT NULL CHECK (kind IN ('task', 'project')),
    name        TEXT NOT NULL,
    context     TEXT NOT NULL DEFAULT 'personal' CHECK (context IN ('personal', 'work')),
    payload     JSONB NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_task_templates_kind_name ON task_templates (kind, LOWER(name));

-- ── Histórico de eventos da tarefa ────────────────────────────────────────────────────────────────
-- Base do logbook (concluídas), do painel Histórico e das estatísticas de planejamento (quantas vezes
-- uma tarefa foi empurrada, planejado × feito no Meu Dia). Append-only; gravado na MESMA transação
-- da ação que o gerou. from_value/to_value são texto (data ISO, id de lista, etc.).
CREATE TABLE IF NOT EXISTS task_activity (
    id          BIGSERIAL PRIMARY KEY,
    task_id     INT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    kind        TEXT NOT NULL CHECK (kind IN (
                    'created', 'completed', 'reopened', 'rescheduled',
                    'my_day_in', 'my_day_out', 'deferred', 'moved', 'deleted', 'restored', 'skipped')),
    from_value  TEXT,
    to_value    TEXT,
    at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_task_activity_task ON task_activity (task_id, at DESC);
CREATE INDEX IF NOT EXISTS idx_task_activity_kind_at ON task_activity (kind, at DESC);

-- END SPEC 075


-- ============================================================================
-- Lembretes nativos do app (push) — antecedência por tarefa + trava de envio
-- ----------------------------------------------------------------------------
-- O job `app_reminders` (scheduler/, a cada minuto) avisa tarefas, eventos, hábitos, aniversários e
-- reuniões do Google por PUSH, sem depender do app Google Calendar (agents/kaguya/reminder_engine.py).
-- ============================================================================

-- Antecedência do aviso, em minutos antes do horário da tarefa/evento.
--   NULL = padrão do motor (10 min) · 0 = na hora · -1 = sem aviso · N>0 = N min antes (até 7 dias).
-- Só vale para tarefas COM horário (due_time) ou com bloco (start_at); tarefa só com data entra no resumo das 7h30.
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS reminder_lead_min SMALLINT;
-- NULL conserva a antecedência única. Array vazio desativa todos os avisos.
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS reminder_leads_min SMALLINT[]
    CHECK (0 <= ALL(reminder_leads_min) AND 10080 >= ALL(reminder_leads_min));

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'tasks_reminder_lead_min_check') THEN
        ALTER TABLE tasks ADD CONSTRAINT tasks_reminder_lead_min_check
            CHECK (reminder_lead_min IS NULL OR reminder_lead_min BETWEEN -1 AND 10080);
    END IF;
END $$;

-- Trava de "já avisei": a chave identifica UM lembrete de UMA ocorrência (ex.: task:12:2026-11-06T14:00:10).
-- O job grava a chave ANTES de enviar (at-most-once) e a apaga se o push falhar, para tentar de novo.
-- Reagendar muda a chave, então o aviso se rearma sozinho. Linhas com mais de 7 dias são limpas pelo job.
CREATE TABLE IF NOT EXISTS app_reminder_log (
    key      TEXT        PRIMARY KEY,
    fire_at  TIMESTAMPTZ NOT NULL,      -- instante em que o aviso deveria sair
    sent_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_app_reminder_log_sent ON app_reminder_log (sent_at);


-- ============================================================================
-- Experimento ↔ série da tarefa: o check-in É a ocorrência
-- ----------------------------------------------------------------------------
-- Um experimento tem no máximo UMA tarefa recorrente (a série, tasks.series_id). Cada ocorrência é o
-- check-in do seu período: concluir = "fiz"; virar o dia sem concluir = "não fiz" (a ocorrência é
-- encerrada como pulada e a próxima nasce). Ver agents/kaguya/tools_experiments.py.
-- ============================================================================
ALTER TABLE tiny_experiments ADD COLUMN IF NOT EXISTS series_id UUID;
CREATE INDEX IF NOT EXISTS idx_tiny_experiments_series ON tiny_experiments (series_id)
    WHERE series_id IS NOT NULL;

-- A ocorrência que originou o check-in (para desfazer ao reabrir e para abrir a tarefa do período).
ALTER TABLE tiny_experiment_logs ADD COLUMN IF NOT EXISTS task_id INTEGER;
CREATE INDEX IF NOT EXISTS idx_tiny_experiment_logs_task ON tiny_experiment_logs (task_id)
    WHERE task_id IS NOT NULL;

-- Ocorrência encerrada sem ter sido feita ("não fiz"). Tem completed_at (sai das listas abertas),
-- mas não conta como concluída em estatísticas, logbook e foco.
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS skipped BOOLEAN NOT NULL DEFAULT FALSE;

-- Histórico ganha o evento 'skipped'.
ALTER TABLE task_activity DROP CONSTRAINT IF EXISTS task_activity_kind_check;
ALTER TABLE task_activity ADD CONSTRAINT task_activity_kind_check CHECK (kind IN (
    'created', 'completed', 'reopened', 'rescheduled', 'my_day_in', 'my_day_out', 'deferred',
    'moved', 'deleted', 'restored', 'skipped'));

-- spec 088: esforço (escala do GTD), quem faz e hora informativa da Data fim.
-- effort: 1 = rápida, 2 = média, 3 = alta energia; NULL = ainda não avaliado (vazio é válido).
-- executor: 'me' (padrão) | 'ai' (a IA faz e eu aprovo) | 'ai_me' (a IA prepara e eu decido).
-- deadline_time: só informa; NÃO dispara alarme nem muda o "atrasada" (que continua por data).
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS effort SMALLINT;
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS executor TEXT NOT NULL DEFAULT 'me';
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS deadline_time TIME;
-- Dado de saúde (spec 092, US 11): esta tarefa e as subtarefas dela nunca são espelhadas no Google Agenda.
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS privada BOOLEAN NOT NULL DEFAULT FALSE;
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'tasks_effort_check') THEN
        ALTER TABLE tasks ADD CONSTRAINT tasks_effort_check CHECK (effort IN (1, 2, 3));
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'tasks_executor_check') THEN
        ALTER TABLE tasks ADD CONSTRAINT tasks_executor_check CHECK (executor IN ('me', 'ai', 'ai_me'));
    END IF;
END $$;
-- As listas "Rápidas" e "Alta energia" antes eram tags (#5min / #alta-energia): migra o que já estava marcado.
-- Idempotente: só toca em tarefas ainda sem esforço.
UPDATE tasks t SET effort = 1
 WHERE t.effort IS NULL AND EXISTS (
    SELECT 1 FROM task_tag_links l JOIN task_tags g ON g.id = l.tag_id
     WHERE l.task_id = t.id AND LOWER(g.name) = '5min');
UPDATE tasks t SET effort = 3
 WHERE t.effort IS NULL AND EXISTS (
    SELECT 1 FROM task_tag_links l JOIN task_tags g ON g.id = l.tag_id
     WHERE l.task_id = t.id AND LOWER(g.name) = 'alta-energia');


-- ============================================================================
-- Metas que combinam com os valores (spec 113)
-- ----------------------------------------------------------------------------
-- Tudo aqui é opcional e pode rodar de novo sem mudar nada: nenhuma meta antiga é convertida.
-- O texto do valor NUNCA é copiado para a meta: fica só a chave da área (ex.: 'carreira').
-- ============================================================================
ALTER TABLE goals ADD COLUMN IF NOT EXISTS value_area     TEXT;         -- uma das 12 áreas da Avaliação dos Valores
ALTER TABLE goals ADD COLUMN IF NOT EXISTS about_health   BOOLEAN;      -- "é sobre saúde?" (NULL = não perguntado)
ALTER TABLE goals ADD COLUMN IF NOT EXISTS weekly_target  SMALLINT CHECK (weekly_target BETWEEN 1 AND 7);
ALTER TABLE goals ADD COLUMN IF NOT EXISTS weekly_current SMALLINT CHECK (weekly_current BETWEEN 0 AND 7);
ALTER TABLE goals ADD COLUMN IF NOT EXISTS minimum_text   TEXT;         -- a versão mínima, para a semana ruim
ALTER TABLE goals ADD COLUMN IF NOT EXISTS starter_text   TEXT;         -- o começo de 2 minutos
ALTER TABLE goals ADD COLUMN IF NOT EXISTS obstacle_text  TEXT;         -- "se travar, então"
ALTER TABLE goals ADD COLUMN IF NOT EXISTS deleted_at     TIMESTAMPTZ;  -- lixeira: o Desfazer traz tudo de volta

-- Meta pode nascer como rascunho ("quero testar antes") e pode ser "deixada ir".
ALTER TABLE goals DROP CONSTRAINT IF EXISTS goals_status_check;
ALTER TABLE goals ADD CONSTRAINT goals_status_check CHECK (status IN ('draft', 'active', 'closed'));
ALTER TABLE goals DROP CONSTRAINT IF EXISTS goals_outcome_check;
ALTER TABLE goals ADD CONSTRAINT goals_outcome_check CHECK (outcome IN ('achieved', 'missed', 'revise', 'let_go'));

-- Cada dia em que a meta foi feita. Um registro por dia: toque repetido não conta duas vezes.
CREATE TABLE IF NOT EXISTS goal_logs (
    goal_id     INTEGER NOT NULL REFERENCES goals(id) ON DELETE CASCADE,
    done_on     DATE NOT NULL,                      -- dia em São Paulo
    kind        TEXT NOT NULL DEFAULT 'normal' CHECK (kind IN ('normal', 'minimum')),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (goal_id, done_on)
);

-- O que a pessoa disse sobre uma semana (segunda a domingo). Semana "cuidada" não é gravada: é calculada.
CREATE TABLE IF NOT EXISTS goal_weeks (
    goal_id     INTEGER NOT NULL REFERENCES goals(id) ON DELETE CASCADE,
    week_start  DATE NOT NULL,                      -- sempre uma segunda-feira
    hard        BOOLEAN NOT NULL DEFAULT FALSE,     -- semana difícil: vale o mínimo
    note        TEXT,                               -- "o que atrapalhou?" ('' = preferiu não responder)
    PRIMARY KEY (goal_id, week_start)
);

-- A pergunta leve do mês e do fim do prazo. Dispensar também grava uma linha, para não voltar antes da hora.
CREATE TABLE IF NOT EXISTS goal_reviews (
    id          SERIAL PRIMARY KEY,
    goal_id     INTEGER NOT NULL REFERENCES goals(id) ON DELETE CASCADE,
    feels_good  BOOLEAN,                            -- "está te fazendo bem?" (opcional)
    note        TEXT,
    decision    TEXT CHECK (decision IN ('continue', 'change', 'let_go')),  -- NULL = dispensada
    previous    JSONB NOT NULL DEFAULT '{}'::jsonb, -- como a meta estava antes, para o Desfazer
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_goal_reviews_goal ON goal_reviews (goal_id, id DESC);

-- Fim do experimento: respostas opcionais, leitura da IA (só se pedida) e a foto para reabrir.
ALTER TABLE tiny_experiments ADD COLUMN IF NOT EXISTS about_health        BOOLEAN;
ALTER TABLE tiny_experiments ADD COLUMN IF NOT EXISTS review_surprise     TEXT;
ALTER TABLE tiny_experiments ADD COLUMN IF NOT EXISTS review_compare      TEXT
    CHECK (review_compare IN ('better', 'same', 'worse'));
ALTER TABLE tiny_experiments ADD COLUMN IF NOT EXISTS ai_reading          JSONB;
ALTER TABLE tiny_experiments ADD COLUMN IF NOT EXISTS closed_on           DATE;  -- a conta de dias para aqui
ALTER TABLE tiny_experiments ADD COLUMN IF NOT EXISTS close_snapshot      JSONB; -- como estava antes de encerrar
ALTER TABLE tiny_experiments ADD COLUMN IF NOT EXISTS invite_dismissed_at TIMESTAMPTZ;
