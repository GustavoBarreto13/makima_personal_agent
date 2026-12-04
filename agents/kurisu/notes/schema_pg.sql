-- Caderno da Kurisu (spec 080, fatia 1). 100% idempotente: IF NOT EXISTS em tudo.
-- Aplicado sob demanda por agents/kurisu/notes/schema.py (lock consultivo), como o schema da Komi.
-- Sem extensões (unaccent/pg_trgm): a normalização de acentos é feita em Python (paths.normalize).

CREATE TABLE IF NOT EXISTS kurisu_notes (
    id            TEXT        PRIMARY KEY,                      -- UUID gerado em Python
    path          TEXT        NOT NULL,                         -- 'Pasta/Sub/Título.md' — identidade no espelho Git
    folder        TEXT        NOT NULL DEFAULT '',              -- pasta da nota ('' = raiz); derivada de path
    title         TEXT        NOT NULL,                         -- derivado do texto (primeiro "# Título")
    title_norm    TEXT        NOT NULL,                         -- minúsculo sem acento (seletor rápido)
    preview       TEXT        NOT NULL DEFAULT '',              -- primeira linha de texto depois do título (lista)
    body_md       TEXT        NOT NULL DEFAULT '',              -- texto cru, FONTE DA VERDADE (inclui frontmatter)
    frontmatter   JSONB       NOT NULL DEFAULT '{}'::jsonb,     -- chaves conhecidas do bloco ---
    content_hash  TEXT        NOT NULL,                         -- SHA-256 do body_md (concorrência otimista)
    search_text   TEXT        NOT NULL DEFAULT '',              -- título + corpo normalizados
    search_vec    TSVECTOR,                                     -- to_tsvector('portuguese', search_text)
    pinned        BOOLEAN     NOT NULL DEFAULT FALSE,
    word_count    INTEGER     NOT NULL DEFAULT 0,
    last_source   TEXT        NOT NULL DEFAULT 'web',           -- origem da última escrita (regra de snapshot)
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at    TIMESTAMPTZ                                   -- lixeira; NULL = ativa
);

-- Um caminho por nota ativa, sem diferenciar maiúsculas (o Obsidian no Windows não diferencia).
CREATE UNIQUE INDEX IF NOT EXISTS uq_kurisu_notes_path_ativa ON kurisu_notes (lower(path)) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_kurisu_notes_updated   ON kurisu_notes (updated_at DESC) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_kurisu_notes_folder    ON kurisu_notes (folder) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_kurisu_notes_title_norm ON kurisu_notes (title_norm) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_kurisu_notes_trash     ON kurisu_notes (deleted_at DESC) WHERE deleted_at IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_kurisu_notes_search    ON kurisu_notes USING GIN (search_vec);

-- Pastas vazias (pasta com nota é implícita).
CREATE TABLE IF NOT EXISTS kurisu_folders (
    path        TEXT        PRIMARY KEY,                        -- sem barra final
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Tags extraídas do texto a cada salvamento (nunca editadas à mão).
CREATE TABLE IF NOT EXISTS kurisu_note_tags (
    note_id  TEXT NOT NULL REFERENCES kurisu_notes(id) ON DELETE CASCADE,
    tag      TEXT NOT NULL,                                     -- minúscula, 'a/b/c'
    PRIMARY KEY (note_id, tag)
);
CREATE INDEX IF NOT EXISTS idx_kurisu_note_tags_tag ON kurisu_note_tags (tag);

-- Snapshots do texto ANTERIOR (regra: >= 10 min, troca de origem ou antes de restaurar).
CREATE TABLE IF NOT EXISTS kurisu_note_versions (
    id          TEXT        PRIMARY KEY,
    note_id     TEXT        NOT NULL REFERENCES kurisu_notes(id) ON DELETE CASCADE,
    body_md     TEXT        NOT NULL,
    source      TEXT        NOT NULL,                           -- 'web' | 'git' | 'ai' | 'hermes' | 'agent' | 'restore'
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_kurisu_note_versions_note ON kurisu_note_versions (note_id, created_at DESC);
