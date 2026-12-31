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
-- 5 = "quinto dia útil": a data é calculada em cada mês. NULL = vale o dia fixo acima.
ALTER TABLE subscriptions ADD COLUMN IF NOT EXISTS dia_util         INTEGER;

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

-- Memória do Desfazer do começo, do recomeço, do "Paguei" e das ações de dívidas: guarda como estava antes.
CREATE TABLE IF NOT EXISTS nami_undo (
    token      TEXT PRIMARY KEY,
    seq        BIGSERIAL,                      -- ordem em que as ações aconteceram
    action     TEXT NOT NULL,                  -- setup | skip | restart | pay | loan_pay | debt_* | invoice_plan | ...
    payload    JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    undone_at  TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_nami_undo_action ON nami_undo(action, seq);

-- ─── Minhas dívidas e plano de quitação (spec 092, US 10) ────────────────────────────────────
-- Vínculos de lançamento com parcela de empréstimo ou dívida com pessoa: evitam contar a parcela duas vezes
-- e permitem desfazer qualquer pagamento de forma reversível.
ALTER TABLE transactions ADD COLUMN IF NOT EXISTS loan_id           TEXT;
ALTER TABLE transactions ADD COLUMN IF NOT EXISTS loan_due          DATE;
ALTER TABLE transactions ADD COLUMN IF NOT EXISTS personal_loan_id  TEXT;
ALTER TABLE transactions ADD COLUMN IF NOT EXISTS personal_loan_due DATE;
CREATE INDEX IF NOT EXISTS idx_transactions_loan          ON transactions(loan_id)          WHERE loan_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_transactions_personal_loan ON transactions(personal_loan_id) WHERE personal_loan_id IS NOT NULL;

-- Amortização extraordinária acumulada no empréstimo (paga via plano de dívidas ou extra).
ALTER TABLE loans ADD COLUMN IF NOT EXISTS amortizacao_extra NUMERIC NOT NULL DEFAULT 0;
-- Até que dia as parcelas saíram do salário, gravado ao trocar de folha para conta. Mantém no "livre" do mês da troca a
-- parcela que já tinha sido descontada da renda (spec 092, FR-050).
ALTER TABLE loans ADD COLUMN IF NOT EXISTS folha_ate DATE;

-- Garante que `personal_loans` (antes só em scripts/migrate_nami_webapp.py) exista num banco criado por este arquivo,
-- e adiciona data/valor mensal opcionais (FR-055) e status/valor já pago.
CREATE TABLE IF NOT EXISTS personal_loans (
    id                TEXT PRIMARY KEY,
    direction         TEXT NOT NULL CHECK (direction IN ('lent', 'borrowed')),
    person_name       TEXT NOT NULL,
    total_amount      NUMERIC(12, 2) NOT NULL,
    installments      INTEGER NOT NULL DEFAULT 1,
    paid_installments INTEGER NOT NULL DEFAULT 0,
    next_due_day      INTEGER CHECK (next_due_day BETWEEN 1 AND 28),
    note              TEXT,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted           BOOLEAN NOT NULL DEFAULT FALSE
);
ALTER TABLE personal_loans ADD COLUMN IF NOT EXISTS due_date       DATE;
ALTER TABLE personal_loans ADD COLUMN IF NOT EXISTS monthly_amount NUMERIC(12, 2);
ALTER TABLE personal_loans ADD COLUMN IF NOT EXISTS paid_amount    NUMERIC(12, 2) NOT NULL DEFAULT 0;
ALTER TABLE personal_loans ADD COLUMN IF NOT EXISTS status         TEXT NOT NULL DEFAULT 'ativo';
ALTER TABLE personal_loans ADD COLUMN IF NOT EXISTS account_id     TEXT;

-- Parcelamento de fatura de cartão (FR-054): tira a fatura do atraso e espalha as parcelas nos meses seguintes.
CREATE TABLE IF NOT EXISTS card_invoice_plans (
    id                   TEXT PRIMARY KEY,
    card_id              TEXT NOT NULL,
    invoice_id           TEXT NOT NULL,        -- 'AAAA-MM' da fatura parcelada
    valor_fatura         NUMERIC NOT NULL,     -- restante da fatura na hora do parcelamento
    num_parcelas         INTEGER NOT NULL,
    valor_parcela        NUMERIC NOT NULL,
    total_parcelado      NUMERIC NOT NULL,
    taxa_juros_mensal    NUMERIC,
    first_due            DATE NOT NULL,
    settlement_tx_id     TEXT NOT NULL,        -- crédito interno no cartão que zera a fatura atrasada (não mexe na conta)
    installment_group_id TEXT NOT NULL,        -- grupo de parcelas futuras no cartão
    status               TEXT NOT NULL DEFAULT 'ativo' CHECK (status IN ('ativo', 'desfeito')),
    created_at           TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX IF NOT EXISTS idx_card_invoice_plans_card ON card_invoice_plans(card_id, invoice_id);

-- Plano de quitação de dívidas: sempre uma linha (id = 1). Guarda ritmo, ordem, dívida congelada do cartão e folga.
CREATE TABLE IF NOT EXISTS nami_debt_plan (
    id                   SMALLINT PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    ativo                BOOLEAN NOT NULL DEFAULT FALSE,
    ordem                TEXT NOT NULL DEFAULT 'mais_cara' CHECK (ordem IN ('mais_cara', 'menor_primeiro')),
    ritmo                TEXT NOT NULL DEFAULT 'equilibrado' CHECK (ritmo IN ('leve', 'equilibrado', 'rapido', 'personalizado')),
    extra_mensal         NUMERIC NOT NULL DEFAULT 0,
    folga_mensal         NUMERIC,              -- NULL = usa o padrão (10% da renda)
    gasto_dia_a_dia      NUMERIC,              -- informado pelo dono quando ainda não há histórico
    divida_inicial_total NUMERIC NOT NULL DEFAULT 0,
    cartoes_congelados   JSONB NOT NULL DEFAULT '{}'::jsonb, -- {card_id: {name, taxa_juros_mensal, congelado_data, congelado_em}}: o corte, nunca um saldo
    origem_perguntada    BOOLEAN NOT NULL DEFAULT FALSE,     -- FR-074: pergunta uma vez só, sem insistir
    origem_nota          TEXT,
    started_at           DATE,
    updated_at           TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);
INSERT INTO nami_debt_plan (id) VALUES (1) ON CONFLICT DO NOTHING;

-- Situação mensal do plano de dívidas: "Este mês só o mínimo" e pagamentos a pessoas. Pagamento de cartão e extra de
-- empréstimo ficam só em `transactions` (source = 'plano_dividas'), para existir uma anotação só.
CREATE TABLE IF NOT EXISTS nami_debt_plan_months (
    month      TEXT PRIMARY KEY,               -- 'AAAA-MM'
    modo       TEXT NOT NULL DEFAULT 'normal' CHECK (modo IN ('normal', 'minimo')),
    pagamentos JSONB NOT NULL DEFAULT '[]'::jsonb, -- [{id, tipo: 'pessoa', debt_id, valor, valor_previsto, transaction_id, data, ativo}]
    updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

-- ─── Metas: juntar, comprar e quitar dívida (spec 092, US 5) ─────────────────────────────────
-- Uma linha por meta. Quanto já foi guardado nunca fica aqui: sai sempre da soma de `nami_goal_entries`. Na meta de
-- dívida, o progresso sai da dívida de verdade; aqui fica só de onde ela partiu.
CREATE TABLE IF NOT EXISTS nami_goals (
    id             TEXT PRIMARY KEY,
    seq            BIGSERIAL,                      -- ordem de criação (desempata metas com a mesma data)
    tipo           TEXT NOT NULL CHECK (tipo IN ('juntar', 'comprar', 'divida')),
    name           TEXT NOT NULL,
    icon           TEXT NOT NULL DEFAULT 'goal',
    valor          NUMERIC(12, 2) NOT NULL CHECK (valor > 0),  -- na dívida: quanto se devia ao criar a meta
    data_alvo      DATE,                           -- com data, ela manda no valor da semana
    valor_semanal  NUMERIC(12, 2),                 -- só vale sem data; NULL = separa quando der
    parcelas       INTEGER,                        -- compra: em quantas vezes a loja divide (para comparar)
    valor_parcela  NUMERIC(12, 2),
    divida_tipo    TEXT CHECK (divida_tipo IN ('cartao', 'emprestimo', 'pessoa')),
    divida_id      TEXT,
    divida_corte   JSONB,                          -- cartão: dia e momento do corte, no formato de `cartoes_congelados`
    trip_id        TEXT,                           -- viagem da Yato que deu origem à meta
    archived_at    TIMESTAMPTZ,
    celebrated_at  TIMESTAMPTZ,                    -- a comemoração aparece uma vez só
    deleted        BOOLEAN NOT NULL DEFAULT FALSE, -- criação desfeita
    request_id     TEXT UNIQUE,                    -- toque duplo ou reenvio não cria duas
    created_at     TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);
-- Uma meta aberta por viagem e por dívida, mesmo com dois pedidos ao mesmo tempo.
CREATE UNIQUE INDEX IF NOT EXISTS idx_nami_goals_trip   ON nami_goals(trip_id)
    WHERE trip_id IS NOT NULL AND archived_at IS NULL AND NOT deleted;
CREATE UNIQUE INDEX IF NOT EXISTS idx_nami_goals_divida ON nami_goals(divida_tipo, divida_id)
    WHERE divida_id IS NOT NULL AND archived_at IS NULL AND NOT deleted;

-- Dinheiro separado (positivo), devolvido ao livre ou usado na compra (os dois negativos). Separar e devolver não são
-- gasto e não existem em `transactions`. "Usar" aponta para o gasto lançado junto e só vale enquanto ele não for apagado.
CREATE TABLE IF NOT EXISTS nami_goal_entries (
    id           TEXT PRIMARY KEY,
    goal_id      TEXT NOT NULL REFERENCES nami_goals(id),
    tipo         TEXT NOT NULL CHECK (tipo IN ('separar', 'devolver', 'usar')),
    valor        NUMERIC(12, 2) NOT NULL,
    data         DATE NOT NULL,
    transaction_id TEXT,                           -- o gasto do "Usei o dinheiro da meta"
    deleted      BOOLEAN NOT NULL DEFAULT FALSE,
    request_id   TEXT UNIQUE,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    CHECK ((tipo = 'separar') = (valor > 0) AND valor <> 0 AND (tipo = 'usar') = (transaction_id IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS idx_nami_goal_entries_goal ON nami_goal_entries(goal_id, data);

-- ─── Instruções do dono e dicas da base de conhecimento (spec 092, US 12 e 13) ───────────────
-- Só o que NÃO é número do plano: folga, ritmo, ordem e gasto do dia a dia continuam em `nami_debt_plan`, uma vez só.
-- O histórico e o Desfazer ficam em `nami_undo` (action = 'instruction' e 'debt_plan' com "campos").
CREATE TABLE IF NOT EXISTS nami_instructions (
    id         TEXT PRIMARY KEY,
    tipo       TEXT NOT NULL CHECK (tipo IN ('conversa', 'gasto_protegido')),
    texto      TEXT NOT NULL,                  -- a instrução, ou o nome do gasto protegido
    valor      NUMERIC(14, 2) CHECK (valor IS NULL OR valor > 0), -- gasto protegido: quanto por mês (opcional)
    ativa      BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

-- Leitura semanal pausada pelo dono (FR-084).
ALTER TABLE nami_settings ADD COLUMN IF NOT EXISTS dicas_pausadas BOOLEAN NOT NULL DEFAULT FALSE;

-- Notas já entregues ao Hermes e em que versão: é o que evita ler a mesma coisa duas vezes.
CREATE TABLE IF NOT EXISTS nami_tip_sources (
    source_ref  TEXT PRIMARY KEY,              -- identidade da nota no índice da Kurisu ('note:<id>')
    versao      TEXT NOT NULL,                 -- resumo do conteúdo da nota quando foi entregue
    fonte       TEXT NOT NULL,                 -- título para mostrar
    lote        TEXT NOT NULL,                 -- qual preparo entregou: o salvar só aceita o mesmo lote
    lida        BOOLEAN NOT NULL DEFAULT FALSE,
    prepared_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

-- No máximo uma dica por nota. A que o dono removeu fica guardada como 'removida' e impede a volta.
CREATE TABLE IF NOT EXISTS nami_tips (
    id         TEXT PRIMARY KEY,
    source_ref TEXT NOT NULL UNIQUE,
    versao     TEXT NOT NULL,
    fonte      TEXT NOT NULL,
    texto      TEXT NOT NULL,
    situacao   TEXT NOT NULL DEFAULT '',       -- quando a dica ajuda ("mês apertado")
    status     TEXT NOT NULL DEFAULT 'ativa' CHECK (status IN ('ativa', 'removida')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

-- No máximo uma sugestão por semana: a segunda-feira da semana é única (FR-082).
CREATE TABLE IF NOT EXISTS nami_tip_suggestions (
    id         TEXT PRIMARY KEY,
    semana     DATE NOT NULL UNIQUE,
    source_ref TEXT NOT NULL,
    fonte      TEXT NOT NULL,
    motivo     TEXT NOT NULL,                  -- o texto da dica que levou à sugestão
    regra      TEXT NOT NULL CHECK (regra IN ('folga', 'ritmo', 'ordem')),
    valor      TEXT NOT NULL,
    status     TEXT NOT NULL DEFAULT 'aberta' CHECK (status IN ('aberta', 'aplicada', 'dispensada')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

-- ─── Entradas: e-mail, boletos e importação (spec 092, US 2, 9 e 11) ─────────────────────────
-- Comprovante: cada aviso, e-mail ou linha de arquivo que a Nami já leu, e a que gasto ele se refere. A chave
-- (source, ref) é o que impede o mesmo e-mail ou a mesma linha de entrar duas vezes.
CREATE TABLE IF NOT EXISTS nami_comprovantes (
    id             TEXT PRIMARY KEY,
    source         TEXT NOT NULL,              -- banco | email | import
    ref            TEXT NOT NULL,              -- id do e-mail ou impressão digital da linha do arquivo
    inbox_id       TEXT,                       -- pendência a que se refere (ou que nasceu dele)
    transaction_id TEXT,                       -- ou lançamento digitado a que se refere
    criou          BOOLEAN NOT NULL DEFAULT FALSE,   -- foi ele que criou a pendência
    batch_id       TEXT,                       -- importação de que faz parte
    outro          TEXT,                       -- quando não é gasto: "conta:<recorrência>" ou "boleto:<id>"
    parcela        INTEGER,                    -- a linha era "Loja 3/12": qual parcela da compra ela comprova
    data           DATE,
    valor          NUMERIC,
    merchant       TEXT,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (source, ref)
);
CREATE INDEX IF NOT EXISTS idx_nami_comprovantes_inbox ON nami_comprovantes(inbox_id)       WHERE inbox_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_nami_comprovantes_tx    ON nami_comprovantes(transaction_id) WHERE transaction_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_nami_comprovantes_batch ON nami_comprovantes(batch_id)       WHERE batch_id IS NOT NULL;

-- "Talvez seja o mesmo que...": {kind: inbox|transaction, id}. É só a pergunta; nada é juntado sozinho.
ALTER TABLE nami_inbox ADD COLUMN IF NOT EXISTS talvez_de JSONB;
-- Compra parcelada que a Nami conheceu no meio: 4 quer dizer que `data` é o dia da 4ª parcela e as 3 primeiras ficaram para trás.
ALTER TABLE nami_inbox ADD COLUMN IF NOT EXISTS parcela_inicial INTEGER NOT NULL DEFAULT 1;
CREATE INDEX IF NOT EXISTS idx_nami_inbox_data ON nami_inbox(data);

-- Valor que a conta fixa vai ter SÓ naquele mês (a conta de luz que chegou). O valor cadastrado não muda.
CREATE TABLE IF NOT EXISTS nami_valores_esperados (
    subscription_id TEXT NOT NULL,
    mes             DATE NOT NULL,             -- primeiro dia do mês do vencimento
    valor           NUMERIC NOT NULL CHECK (valor > 0),
    origem          TEXT,                      -- de onde veio: "email:<id>" ou "boleto:<id>"
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (subscription_id, mes)
);

-- Boletos que chegaram por e-mail. O PDF fica aqui; só vai ao Drive depois do toque e se não for de saúde.
CREATE TABLE IF NOT EXISTS nami_boletos (
    id              TEXT PRIMARY KEY,
    chave           TEXT NOT NULL UNIQUE,      -- linha digitável ou resumo do PDF: o mesmo boleto reenviado não repete
    email_ref       TEXT,
    cobrador        TEXT,
    valor           NUMERIC,
    vencimento      DATE,
    linha           TEXT,                      -- linha digitável, só dígitos e já conferida
    saude           TEXT NOT NULL DEFAULT 'duvida' CHECK (saude IN ('sim', 'nao', 'duvida')),   -- dúvida vale como saúde
    saude_dono      BOOLEAN NOT NULL DEFAULT FALSE,        -- foi o dono quem respondeu; só isso libera um nome desconhecido
    suspeita        BOOLEAN NOT NULL DEFAULT TRUE,         -- o texto do boleto sugere saúde, ou não deu para ler
    subscription_id TEXT,                      -- conta fixa que ele paga
    status          TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'accepted', 'ignored')),
    pdf             BYTEA,
    pdf_nome        TEXT,
    drive_status    TEXT NOT NULL DEFAULT 'nao_enviado',   -- nao_enviado | desligado | saude | enviado | falhou | sem_pdf
    drive_file_id   TEXT,
    drive_link      TEXT,
    task_id         BIGINT,                    -- lembrete na Kaguya
    task_nossa      BOOLEAN NOT NULL DEFAULT FALSE,        -- o lembrete foi criado aqui (o Desfazer pode apagar)
    pago_por        TEXT,                      -- pendência do banco que pagou o boleto e fechou o lembrete
    valor_antes     JSONB,                     -- valor esperado da conta antes do aceite, para o Desfazer
    action_seq      INTEGER NOT NULL DEFAULT 0,
    resolved_at     TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX IF NOT EXISTS idx_nami_boletos_status ON nami_boletos(status, vencimento);

-- Lembrete de boleto de saúde é uma tarefa `privada` da Kaguya. A coluna também está em agents/kaguya/schema_tasks_pg.sql;
-- aqui ela é garantida no primeiro uso, porque sem ela o lembrete não pode ser criado.
DO $$
BEGIN
    IF to_regclass('tasks') IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = 'tasks' AND column_name = 'privada') THEN
        ALTER TABLE tasks ADD COLUMN privada BOOLEAN NOT NULL DEFAULT FALSE;
    END IF;
END $$;

-- ─── Ritual da semana, aviso de vencimento e leitor do celular (spec 092, US 7 e US 1) ─────────
-- Dia e hora do aviso semanal. O dia segue o Python: 0 = segunda … 6 = domingo.
ALTER TABLE nami_settings ADD COLUMN IF NOT EXISTS review_on   BOOLEAN  NOT NULL DEFAULT TRUE;
ALTER TABLE nami_settings ADD COLUMN IF NOT EXISTS review_dow  SMALLINT NOT NULL DEFAULT 6 CHECK (review_dow BETWEEN 0 AND 6);
ALTER TABLE nami_settings ADD COLUMN IF NOT EXISTS review_time TIME     NOT NULL DEFAULT '19:00';
-- Só vale horário marcado depois da última mudança: trocar o dia nunca dispara um aviso "atrasado" na hora.
ALTER TABLE nami_settings ADD COLUMN IF NOT EXISTS review_changed_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp();

-- Registro de cada aviso: quem grava a chave primeiro manda, mesmo com dois agendadores ligados. 'sending' que nunca virou
-- 'sent' é um processo que caiu no meio: não se sabe se o aviso saiu, e na dúvida ele NÃO é repetido.
CREATE TABLE IF NOT EXISTS nami_notice_log (
    key        TEXT PRIMARY KEY,               -- 'semana:<dia>T<hora>', 'vence:<tipo>:<id>:<vencimento>:<1|2|resposta>', 'lancado:<id>'…
    form       TEXT NOT NULL DEFAULT 'push',   -- 'push' (pergunta com botões), 'resumo' (linha do resumo), 'semana', 'resposta'
    day        DATE NOT NULL,                  -- dia em São Paulo: é por ele que se conta o limite de perguntas do dia
    status     TEXT NOT NULL DEFAULT 'sending' CHECK (status IN ('sending', 'sent', 'none', 'failed')),
    attempts   INTEGER NOT NULL DEFAULT 1,
    claimed_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

-- Por onde cada pendência do banco chegou (webhook do MacroDroid ou leitor do app). É o que impede a mesma compra de
-- entrar duas vezes com os dois ligados, sem juntar duas compras iguais de verdade.
CREATE TABLE IF NOT EXISTS nami_bank_arrivals (
    inbox_id   TEXT NOT NULL,
    canal      TEXT NOT NULL CHECK (canal IN ('hook', 'app')),
    event_id   TEXT,                           -- número próprio que o app dá a cada notificação
    arrived_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (inbox_id, canal)
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_nami_bank_arrivals_event ON nami_bank_arrivals(event_id) WHERE event_id IS NOT NULL;

-- ─── Guia no app (spec 092, US 8) ────────────────────────────────────────────────────────────
-- O passeio já apareceu uma vez (ou o convite para ele): não volta sozinho. Rever fica em "Como funciona".
ALTER TABLE nami_settings ADD COLUMN IF NOT EXISTS tour_visto BOOLEAN NOT NULL DEFAULT FALSE;
