-- agents/nami/schema_pg.sql
-- Schema das tabelas financeiras da Nami no PostgreSQL.
-- Substitui o schema BigQuery (agents/nami/schema.sql).
-- Rodar via: python scripts/setup_schemas.py

-- Tabela de transações (gastos, receitas, transferências)
CREATE TABLE IF NOT EXISTS transactions (
    id           TEXT PRIMARY KEY,
    name         TEXT        NOT NULL,
    valor        NUMERIC     NOT NULL,
    tipo         TEXT        NOT NULL,   -- 'Receita' | 'Despesa' | 'Transferencia' (inicial maiúscula, como o código grava)
    categoria    TEXT        NOT NULL,
    conta        TEXT        NOT NULL,
    account_id   TEXT,
    card_id      TEXT,
    data         DATE        NOT NULL,
    notes        TEXT,
    subscription_id     TEXT,
    installment_group_id TEXT,
    transfer_id  TEXT,        -- Colunas adicionadas na spec 043 (Transferências) — vincula
                               -- o par débito/crédito de uma transferência entre contas.
    source       TEXT,
    created_at   TIMESTAMPTZ DEFAULT NOW(),
    updated_at   TIMESTAMPTZ DEFAULT NOW(),
    deleted      BOOLEAN     DEFAULT FALSE
);
-- Vencimento que o pagamento quita (spec 092): pagar dia 30/12 o que vence dia 1/1 quita janeiro, embora o gasto seja de
-- dezembro. NULL nos lançamentos antigos, que continuam valendo pela `data`.
ALTER TABLE transactions ADD COLUMN IF NOT EXISTS subscription_due DATE;
-- Índices substituem PARTITION BY e CLUSTER BY do BigQuery
CREATE INDEX IF NOT EXISTS idx_transactions_data      ON transactions(data);
CREATE INDEX IF NOT EXISTS idx_transactions_categoria ON transactions(categoria);
CREATE INDEX IF NOT EXISTS idx_transactions_conta     ON transactions(conta);
CREATE INDEX IF NOT EXISTS idx_transactions_deleted   ON transactions(deleted);

-- Tabela de assinaturas recorrentes (Netflix, Spotify, etc.)
CREATE TABLE IF NOT EXISTS subscriptions (
    id           TEXT PRIMARY KEY,
    name         TEXT        NOT NULL,
    valor        NUMERIC     NOT NULL,
    ciclo        TEXT        NOT NULL,   -- 'mensal' | 'anual' | 'trimestral'
    next_billing DATE,
    conta        TEXT,
    categoria    TEXT,
    status       TEXT        DEFAULT 'ativa',
    notes        TEXT,
    created_at   TIMESTAMPTZ DEFAULT NOW(),
    updated_at   TIMESTAMPTZ DEFAULT NOW(),
    deleted      BOOLEAN     DEFAULT FALSE
);
CREATE INDEX IF NOT EXISTS idx_subscriptions_status ON subscriptions(status);

-- Colunas adicionadas na reforma da Nami (spec 040) — idempotentes para bancos existentes.
-- account_id/card_id seguem a regra de transactions: mutuamente exclusivos
-- (assinatura debitada em conta OU cobrada no cartão, nunca os dois).
ALTER TABLE subscriptions ADD COLUMN IF NOT EXISTS account_id TEXT;
ALTER TABLE subscriptions ADD COLUMN IF NOT EXISTS card_id    TEXT;

-- Colunas adicionadas na spec 044 (Contas Fixas) — idempotentes. Reaproveita a mesma
-- estrutura de recorrência para "conta fixa" (luz, água, aluguel): kind distingue o
-- comportamento (conta fixa exige confirmação de valor ao pagar), auto_lancar indica se
-- o job agendado (spec 048, futuro) pode lançar sem confirmação. Defaults preservam o
-- comportamento das assinaturas existentes (kind='assinatura', auto_lancar=TRUE).
ALTER TABLE subscriptions ADD COLUMN IF NOT EXISTS kind        TEXT    DEFAULT 'assinatura';
ALTER TABLE subscriptions ADD COLUMN IF NOT EXISTS auto_lancar BOOLEAN DEFAULT TRUE;

-- Tabela de grupos de parcelamento (compras divididas em X vezes)
CREATE TABLE IF NOT EXISTS installment_groups (
    id            TEXT PRIMARY KEY,
    name          TEXT        NOT NULL,
    total_valor   NUMERIC     NOT NULL,
    num_parcelas  INTEGER     NOT NULL,
    valor_parcela NUMERIC     NOT NULL,
    conta         TEXT,
    categoria     TEXT,
    first_due     DATE,
    notes         TEXT,
    created_at    TIMESTAMPTZ DEFAULT NOW(),
    deleted       BOOLEAN     DEFAULT FALSE
);

-- Colunas adicionadas na spec 041 (Parcelamentos) — idempotentes para bancos existentes.
-- Mesma regra de transactions/subscriptions: account_id e card_id são mutuamente exclusivos.
ALTER TABLE installment_groups ADD COLUMN IF NOT EXISTS account_id TEXT;
ALTER TABLE installment_groups ADD COLUMN IF NOT EXISTS card_id    TEXT;

-- Tabela de contas bancárias (corrente, poupança, dinheiro, investimento)
CREATE TABLE IF NOT EXISTS accounts (
    id              TEXT PRIMARY KEY,
    name            TEXT        NOT NULL,
    institution     TEXT,
    type            TEXT,   -- 'corrente' | 'poupança' | 'dinheiro' | 'investimento'
    balance_inicial NUMERIC     DEFAULT 0,
    data_inicio     DATE,
    status          TEXT        DEFAULT 'ativa',
    notes           TEXT,
    created_at      TIMESTAMPTZ DEFAULT NOW(),
    updated_at      TIMESTAMPTZ DEFAULT NOW()
);

-- Tabela de cartões de crédito
CREATE TABLE IF NOT EXISTS credit_cards (
    id                  TEXT PRIMARY KEY,
    name                TEXT        NOT NULL,
    account_id          TEXT        REFERENCES accounts(id),
    limite              NUMERIC,
    taxa_juros_mensal   NUMERIC,
    closing_day         INTEGER,    -- dia de fechamento da fatura
    due_day             INTEGER,    -- dia de vencimento da fatura
    status              TEXT        DEFAULT 'ativo',
    notes               TEXT,
    created_at          TIMESTAMPTZ DEFAULT NOW(),
    updated_at          TIMESTAMPTZ DEFAULT NOW()
);

-- Tabela de empréstimos e financiamentos
CREATE TABLE IF NOT EXISTS loans (
    id                   TEXT PRIMARY KEY,
    name                 TEXT        NOT NULL,
    tipo                 TEXT,
    sistema_amortizacao  TEXT,   -- 'PRICE' | 'SAC'
    valor_original       NUMERIC,
    taxa_juros_mensal    NUMERIC,
    num_parcelas_total   INTEGER,
    parcelas_pagas       INTEGER     DEFAULT 0,
    valor_parcela        NUMERIC,
    primeiro_vencimento  DATE,
    conta                TEXT,
    desconto_folha       BOOLEAN     DEFAULT FALSE,
    status               TEXT        DEFAULT 'ativo',
    notes                TEXT,
    created_at           TIMESTAMPTZ DEFAULT NOW(),
    updated_at           TIMESTAMPTZ DEFAULT NOW(),
    deleted              BOOLEAN     DEFAULT FALSE
);

-- Tabela de listas de compras (spec 045) — múltiplas listas nomeadas, ativa/arquivada.
-- transaction_id é gravado quando a lista é finalizada (vínculo com a despesa criada).
CREATE TABLE IF NOT EXISTS shopping_lists (
    id             TEXT PRIMARY KEY,
    name           TEXT        NOT NULL,
    status         TEXT        DEFAULT 'ativa',   -- 'ativa' | 'arquivada'
    transaction_id TEXT,
    created_at     TIMESTAMPTZ DEFAULT NOW(),
    updated_at     TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_shopping_lists_status ON shopping_lists(status);

-- Itens de uma lista de compras (spec 045). quantidade/unidade são texto livre
-- (o que não parsear da frase do usuário vira parte do próprio nome — ver
-- _parse_item_text em agents/nami/tools_shopping.py). ordem é a posição de inserção.
CREATE TABLE IF NOT EXISTS shopping_list_items (
    id              TEXT PRIMARY KEY,
    list_id         TEXT        NOT NULL,
    name            TEXT        NOT NULL,
    quantidade      TEXT,
    unidade         TEXT,
    preco_estimado  NUMERIC,
    checked         BOOLEAN     DEFAULT FALSE,
    ordem           INTEGER     DEFAULT 0,
    created_at      TIMESTAMPTZ DEFAULT NOW(),
    updated_at      TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_shopping_list_items_list_id ON shopping_list_items(list_id);

-- Colunas adicionadas na spec 046 (Unificação de dívidas) — idempotentes.
-- account_id formaliza um drift encontrado na pesquisa: register_loan() já gravava essa
-- coluna sem ela existir aqui (mesmo padrão de drift já visto em installment_groups antes
-- da spec 041). financing_source_id é a chave de idempotência da migração
-- financings→loans (scripts/migrate_financings_to_loans.py) — permite reprocessar sem
-- duplicar.
ALTER TABLE loans ADD COLUMN IF NOT EXISTS account_id           TEXT;
ALTER TABLE loans ADD COLUMN IF NOT EXISTS financing_source_id  TEXT;

-- Coluna adicionada na spec 048 (Jobs financeiros agendados) — idempotente.
-- Trava de "já avisei hoje" para o job process_recurring_charges: guarda a última data
-- (fuso São Paulo) em que um aviso D-3 ou D0 foi enviado para esta recorrência. Como os
-- dois avisos caem em dias de calendário diferentes, essa única coluna evita duplicar
-- notificações em reexecuções do job no mesmo dia (FR-002).
ALTER TABLE subscriptions ADD COLUMN IF NOT EXISTS last_notice_date DATE;

-- Tabela de orçamento mensal por categoria
CREATE TABLE IF NOT EXISTS budgets (
    id         TEXT PRIMARY KEY,
    month      TEXT    NOT NULL,   -- formato 'YYYY-MM'
    categoria  TEXT    NOT NULL,
    limite     NUMERIC NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE(month, categoria)       -- cada categoria tem só um orçamento por mês
);

-- ─── Colunas que só existiam em scripts/migrate_nami_webapp.py ───────────────────────────────
-- O webapp já lia e gravava estas colunas, mas um banco criado só por este arquivo ficava sem elas.
-- Mesmos tipos da migração, para o arquivo e o banco em uso baterem. Idempotentes.
ALTER TABLE accounts      ADD COLUMN IF NOT EXISTS color            TEXT;
ALTER TABLE accounts      ADD COLUMN IF NOT EXISTS short            VARCHAR(2);
ALTER TABLE accounts      ADD COLUMN IF NOT EXISTS icon_url         TEXT;
ALTER TABLE credit_cards  ADD COLUMN IF NOT EXISTS brand            TEXT;
ALTER TABLE credit_cards  ADD COLUMN IF NOT EXISTS last4            VARCHAR(4);   -- final do cartão ("1234")
ALTER TABLE credit_cards  ADD COLUMN IF NOT EXISTS grad             TEXT;
ALTER TABLE subscriptions ADD COLUMN IF NOT EXISTS color            TEXT;
ALTER TABLE subscriptions ADD COLUMN IF NOT EXISTS icon_url         TEXT;
ALTER TABLE subscriptions ADD COLUMN IF NOT EXISTS next_billing_day INTEGER;      -- dia do mês, estável entre ciclos

-- ─── Nami sem esforço (spec 092) ─────────────────────────────────────────────────────────────
-- Caixa "Pra conferir": movimentação que chegou de fora e espera o "Tá certo" do dono.
-- account_id e card_id seguem a regra de transactions: nunca os dois ao mesmo tempo.
CREATE TABLE IF NOT EXISTS nami_inbox (
    id                   TEXT PRIMARY KEY,
    kind                 TEXT NOT NULL CHECK (kind IN ('gasto', 'entrada', 'estorno', 'nao_entendi')),
    source               TEXT NOT NULL DEFAULT 'banco',
    app_package          TEXT,
    raw_title            TEXT,                 -- texto original: é só dado, nunca instrução
    raw_text             TEXT,
    fingerprint          TEXT NOT NULL,        -- resumo (hash) de app + título + texto, para achar repetição
    valor                NUMERIC,              -- total da compra, também quando é parcelada
    merchant             TEXT,                 -- nome mostrado (o dono pode corrigir)
    merchant_norm        TEXT,                 -- nome como o banco manda, sem acento: chave da regra da loja
    forma                TEXT,                 -- credito | debito | pix | boleto
    installments         INTEGER NOT NULL DEFAULT 1,
    card_last4           TEXT,
    occurred_at          TIMESTAMPTZ NOT NULL,
    has_quando           BOOLEAN NOT NULL DEFAULT FALSE,   -- a hora veio do celular (e não da chegada)
    data                 DATE NOT NULL,        -- dia da compra em America/Sao_Paulo
    categoria            TEXT NOT NULL DEFAULT 'Inbox',
    categoria_origem     TEXT NOT NULL DEFAULT 'nenhuma',  -- regra | parecido | lista | nenhuma
    account_id           TEXT,
    card_id              TEXT,
    status               TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'accepted', 'ignored')),
    transaction_id       TEXT,                 -- lançamento criado (a 1ª parcela, se for parcelada)
    installment_group_id TEXT,
    resolved_at          TIMESTAMPTZ,
    action_seq           INTEGER NOT NULL DEFAULT 0,       -- número da última ação: um recibo de Desfazer velho não vale
    burst_notified       BOOLEAN NOT NULL DEFAULT FALSE,   -- 1ª de uma sequência: o resumo "Chegaram mais compras" já saiu
    created_at           TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);
-- Bancos de teste que já tinham a primeira versão da tabela.
ALTER TABLE nami_inbox ADD COLUMN IF NOT EXISTS has_quando BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE nami_inbox ADD COLUMN IF NOT EXISTS action_seq INTEGER NOT NULL DEFAULT 0;
ALTER TABLE nami_inbox ADD COLUMN IF NOT EXISTS burst_notified BOOLEAN NOT NULL DEFAULT FALSE;
CREATE INDEX IF NOT EXISTS idx_nami_inbox_status      ON nami_inbox(status, occurred_at);
CREATE INDEX IF NOT EXISTS idx_nami_inbox_fingerprint ON nami_inbox(fingerprint);
CREATE INDEX IF NOT EXISTS idx_nami_inbox_merchant    ON nami_inbox(merchant_norm) WHERE status = 'accepted';
CREATE INDEX IF NOT EXISTS idx_nami_inbox_transaction ON nami_inbox(transaction_id) WHERE transaction_id IS NOT NULL;

-- O que o dono já ensinou sobre cada loja. É recalculada das pendências confirmadas, então
-- desfazer uma confirmação devolve a regra ao que era, em qualquer ordem.
CREATE TABLE IF NOT EXISTS nami_merchant_rules (
    merchant_norm TEXT PRIMARY KEY,
    categoria     TEXT,
    account_id    TEXT,
    card_id       TEXT,
    confirmations INTEGER     NOT NULL DEFAULT 1,
    updated_at    TIMESTAMPTZ NOT NULL
);

-- Preferências da Nami: sempre uma linha só (id = 1).
CREATE TABLE IF NOT EXISTS nami_settings (
    id             SMALLINT PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    tracking_since DATE,                       -- os números do Início contam a partir daqui
    setup_done     BOOLEAN NOT NULL DEFAULT FALSE,
    setup_skipped  BOOLEAN NOT NULL DEFAULT FALSE
);
INSERT INTO nami_settings (id) VALUES (1) ON CONFLICT DO NOTHING;

-- Memória do Desfazer do começo, do recomeço e do "Paguei": guarda como estava antes.
CREATE TABLE IF NOT EXISTS nami_undo (
    token      TEXT PRIMARY KEY,
    seq        BIGSERIAL,                      -- ordem em que as ações aconteceram
    action     TEXT NOT NULL,                  -- setup | skip | restart | pay
    payload    JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    undone_at  TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_nami_undo_action ON nami_undo(action, seq);
