-- RAG local da Kurisu (spec 085). 100% idempotente: IF NOT EXISTS em tudo.
-- Exige a extensão pgvector (imagem pgvector/pgvector:pg15 no makima-db). Aplicado por scripts/migrate_local_rag.py.

CREATE EXTENSION IF NOT EXISTS vector;

-- Um pedaço indexável: seção `##` de uma nota do Cofre ou documento operacional de um agente.
CREATE TABLE IF NOT EXISTS rag_chunks (
    id            BIGSERIAL   PRIMARY KEY,
    corpus        TEXT        NOT NULL CHECK (corpus IN ('biblioteca', 'operacional')),
    domain        TEXT        NOT NULL,                        -- biblioteca|temas|notas|wiki|caderno|diario|tarefas|filmes|livros|series|animes|pessoas|financas|flashcards
    space         TEXT        NOT NULL DEFAULT 'personal' CHECK (space IN ('personal', 'work')),
    source_ref    TEXT        NOT NULL,                        -- note:<id>, bullet:<id>, movie:<id>, tarefas-dia:AAAA-MM-DD (estável em rename/move)
    chunk_idx     INTEGER     NOT NULL,
    note_id       TEXT,                                        -- FK lógica para kurisu_notes.id (abre a nota no Caderno)
    path          TEXT,
    title         TEXT,
    section       TEXT,
    header        TEXT,                                        -- "Título › Seção | tema | caminho"
    tema          TEXT,
    tipo          TEXT,
    autor         TEXT,
    url           TEXT,
    serie         TEXT,
    ordem         INTEGER,
    cobertura     TEXT,
    tags          TEXT[]      NOT NULL DEFAULT '{}',
    doc_date      DATE,                                        -- NULL na biblioteca (preserva garantir_slot_wiki)
    content_hash  TEXT        NOT NULL,                        -- SHA-256 do documento de origem (diff incremental)
    embed_model   TEXT        NOT NULL,                        -- trocar de modelo força reindexar tudo
    texto         TEXT        NOT NULL,
    -- Preenchido pelo indexador (não pode ser GENERATED: array_to_string não é IMMUTABLE).
    search_vec    TSVECTOR    NOT NULL,
    embedding     vector(768) NOT NULL,
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (source_ref, chunk_idx)
);
CREATE INDEX IF NOT EXISTS idx_rag_chunks_embedding ON rag_chunks USING hnsw (embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64);
CREATE INDEX IF NOT EXISTS idx_rag_chunks_search    ON rag_chunks USING GIN (search_vec);
CREATE INDEX IF NOT EXISTS idx_rag_chunks_tags      ON rag_chunks USING GIN (tags);
CREATE INDEX IF NOT EXISTS idx_rag_chunks_corpus    ON rag_chunks (corpus, domain);
CREATE INDEX IF NOT EXISTS idx_rag_chunks_note      ON rag_chunks (note_id) WHERE note_id IS NOT NULL;

-- Um ciclo do indexador.
CREATE TABLE IF NOT EXISTS rag_sync_runs (
    id             BIGSERIAL   PRIMARY KEY,
    started_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at    TIMESTAMPTZ,
    trigger_source TEXT        NOT NULL DEFAULT 'scheduler' CHECK (trigger_source IN ('scheduler', 'manual', 'cli')),
    status         TEXT        NOT NULL DEFAULT 'ok' CHECK (status IN ('ok', 'partial', 'error')),
    docs_scanned   INTEGER     NOT NULL DEFAULT 0,
    docs_inserted  INTEGER     NOT NULL DEFAULT 0,
    docs_updated   INTEGER     NOT NULL DEFAULT 0,
    docs_deleted   INTEGER     NOT NULL DEFAULT 0,
    chunks_total   INTEGER     NOT NULL DEFAULT 0,
    duration_ms    INTEGER,
    details        JSONB       NOT NULL DEFAULT '{}'::jsonb,   -- avisos por nota: BOM, YAML inválido, seção cortada, trava
    error_message  TEXT
);
CREATE INDEX IF NOT EXISTS idx_rag_sync_runs_started ON rag_sync_runs (started_at DESC);

-- Uma linha por busca (retenção de 90 dias). NUNCA guarda o texto da pergunta, só o hash com sal.
CREATE TABLE IF NOT EXISTS rag_query_log (
    id          BIGSERIAL   PRIMARY KEY,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    consumer    TEXT        NOT NULL DEFAULT 'outro',          -- hermes|conselho|digest|perguntar|mcp_rag|api_rag|qmd|raio_x|outro
    backend     TEXT        NOT NULL,                          -- RAG_BACKEND ativo
    motor       TEXT,                                          -- hibrido|fts|vertex
    fn          TEXT,                                          -- base|wiki|biblioteca
    query_hash  TEXT        NOT NULL,
    query_len   INTEGER,
    filters     JSONB,
    latency_ms  INTEGER,
    embed_ms    INTEGER,
    db_ms       INTEGER,
    n_trechos   INTEGER,
    top_score   REAL,
    status      TEXT        NOT NULL,                          -- ok|vazio|indisponivel|erro
    shadow      JSONB                                          -- {jaccard_top5, local_ms, vertex_ms, local_status}
);
CREATE INDEX IF NOT EXISTS idx_rag_query_log_created  ON rag_query_log (created_at);
CREATE INDEX IF NOT EXISTS idx_rag_query_log_consumer ON rag_query_log (consumer, created_at);

-- Agregado diário (permanente), recalculado pelo job diário para o dia anterior em UTC-3.
CREATE TABLE IF NOT EXISTS rag_query_daily (
    dia            DATE    NOT NULL,
    consumer       TEXT    NOT NULL,
    n              INTEGER NOT NULL DEFAULT 0,
    p50_ms         INTEGER,
    p95_ms         INTEGER,
    pct_vazio      REAL,
    pct_fts        REAL,
    pct_erro       REAL,
    top_score_p50  REAL,
    jaccard_medio  REAL,
    PRIMARY KEY (dia, consumer)
);

-- Avaliação das perguntas-ouro (tests/fixtures/rag_golden.yaml).
CREATE TABLE IF NOT EXISTS rag_eval_runs (
    id             BIGSERIAL   PRIMARY KEY,
    ran_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    backend        TEXT        NOT NULL,
    embed_model    TEXT,
    n_perguntas    INTEGER     NOT NULL DEFAULT 0,
    recall_at5     REAL,
    mrr            REAL,
    p95_ms         INTEGER,
    misses         JSONB       NOT NULL DEFAULT '[]'::jsonb,
    trigger_source TEXT        NOT NULL DEFAULT 'scheduler' CHECK (trigger_source IN ('scheduler', 'manual', 'cli'))
);
CREATE INDEX IF NOT EXISTS idx_rag_eval_runs_ran ON rag_eval_runs (ran_at DESC);
