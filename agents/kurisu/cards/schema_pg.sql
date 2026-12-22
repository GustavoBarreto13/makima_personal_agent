-- Flashcards da Kurisu (spec 089) — 10 tabelas PostgreSQL idempotentes
-- Padrão do repo: CREATE TABLE IF NOT EXISTS + seeds idempotentes.
-- Todas as datas em TIMESTAMPTZ; dia local derivado com AT TIME ZONE 'America/Sao_Paulo'.

CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- 1. Configuração global da coleção (singleton id = 1)
CREATE TABLE IF NOT EXISTS anki_config (
    id                        SMALLINT PRIMARY KEY CHECK (id = 1),
    rollover_hour             SMALLINT NOT NULL DEFAULT 4 CHECK (rollover_hour BETWEEN 0 AND 23),
    learn_ahead_min           INTEGER  NOT NULL DEFAULT 20 CHECK (learn_ahead_min >= 0),
    two_button_mode           BOOLEAN  NOT NULL DEFAULT FALSE,
    show_intervals_on_buttons BOOLEAN  NOT NULL DEFAULT TRUE,
    sound_fx_enabled          BOOLEAN  NOT NULL DEFAULT TRUE,
    low_energy_batch_size     SMALLINT NOT NULL DEFAULT 5 CHECK (low_energy_batch_size BETWEEN 1 AND 50),
    default_tts_voices        JSONB    NOT NULL DEFAULT '{"ja":"ja-JP-NanamiNeural","en":"en-US-AriaNeural","pt":"pt-BR-FranciscaNeural"}'::jsonb,
    updated_at                TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 2. Presets reutilizáveis de FSRS-6 e Scheduler v3
CREATE TABLE IF NOT EXISTS anki_deck_presets (
    id                               BIGSERIAL PRIMARY KEY,
    name                             TEXT NOT NULL UNIQUE,
    new_per_day                      INTEGER NOT NULL DEFAULT 15 CHECK (new_per_day >= 0),
    reviews_per_day                  INTEGER NOT NULL DEFAULT 200 CHECK (reviews_per_day >= 0),
    learning_steps_sec               INTEGER[] NOT NULL DEFAULT ARRAY[60, 600],
    relearning_steps_sec             INTEGER[] NOT NULL DEFAULT ARRAY[600],
    desired_retention                DOUBLE PRECISION NOT NULL DEFAULT 0.90 CHECK (desired_retention >= 0.70 AND desired_retention <= 0.99),
    fsrs_weights                     DOUBLE PRECISION[] NOT NULL DEFAULT ARRAY[
        0.212, 1.2931, 2.3065, 8.2956, 6.4133, 0.8334, 3.0194,
        0.001, 1.8722, 0.1666, 0.796, 1.4835, 0.0614, 0.2629,
        1.6483, 0.6014, 1.8729, 0.5425, 0.0912, 0.0658, 0.1542
    ],
    fsrs_optimized_at                TIMESTAMPTZ,
    max_interval_days                INTEGER NOT NULL DEFAULT 36500 CHECK (max_interval_days >= 1),
    easy_days                        JSONB NOT NULL DEFAULT '[1,1,1,1,1,1,1]'::jsonb,
    bury_new_siblings                BOOLEAN NOT NULL DEFAULT TRUE,
    bury_review_siblings             BOOLEAN NOT NULL DEFAULT TRUE,
    bury_interday_learning_siblings  BOOLEAN NOT NULL DEFAULT TRUE,
    leech_threshold                  INTEGER NOT NULL DEFAULT 8 CHECK (leech_threshold >= 1),
    leech_action                     TEXT NOT NULL DEFAULT 'tag_only' CHECK (leech_action IN ('tag_only', 'suspend')),
    review_sort_order                TEXT NOT NULL DEFAULT 'due_asc' CHECK (review_sort_order IN ('due_asc', 'retrievability_desc', 'retrievability_asc', 'difficulty_asc', 'interval_asc', 'random')),
    new_mix_mode                     TEXT NOT NULL DEFAULT 'after' CHECK (new_mix_mode IN ('before', 'mix', 'after')),
    autoplay_audio                   BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at                       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Pesos FSRS-6 sempre válidos: forma canônica (1 dimensão, índices 1..21, sem NULL, finitos) e os 21
-- limites idênticos ao WEIGHT_BOUNDS de fsrs.py. Rejeita '{}', '[22:42]={...}', NULL e fora de faixa (ex.: w5=1000).
-- ALTER separado (DROP + ADD) para a regra também valer em bancos onde a tabela já existia.
ALTER TABLE anki_deck_presets DROP CONSTRAINT IF EXISTS chk_anki_presets_fsrs_weights;
ALTER TABLE anki_deck_presets ADD CONSTRAINT chk_anki_presets_fsrs_weights CHECK (COALESCE(
    -- COALESCE: em '{}' array_ndims/array_lower/array_upper dão NULL e um CHECK com NULL passaria.
    array_ndims(fsrs_weights) = 1
    AND array_lower(fsrs_weights, 1) = 1
    AND array_upper(fsrs_weights, 1) = 21
    AND array_position(fsrs_weights, NULL) IS NULL
    AND fsrs_weights[1] BETWEEN 0.01 AND 100.0
    AND fsrs_weights[2] BETWEEN 0.01 AND 100.0
    AND fsrs_weights[3] BETWEEN 0.01 AND 100.0
    AND fsrs_weights[4] BETWEEN 0.01 AND 100.0
    AND fsrs_weights[5] BETWEEN 1.0 AND 10.0
    AND fsrs_weights[6] BETWEEN 0.001 AND 4.0
    AND fsrs_weights[7] BETWEEN 0.001 AND 4.0
    AND fsrs_weights[8] BETWEEN 0.001 AND 0.75
    AND fsrs_weights[9] BETWEEN 0.0 AND 4.5
    AND fsrs_weights[10] BETWEEN 0.0 AND 0.8
    AND fsrs_weights[11] BETWEEN 0.001 AND 3.5
    AND fsrs_weights[12] BETWEEN 0.001 AND 5.0
    AND fsrs_weights[13] BETWEEN 0.001 AND 0.25
    AND fsrs_weights[14] BETWEEN 0.001 AND 0.9
    AND fsrs_weights[15] BETWEEN 0.0 AND 4.0
    AND fsrs_weights[16] BETWEEN 0.0 AND 1.0
    AND fsrs_weights[17] BETWEEN 1.0 AND 6.0
    AND fsrs_weights[18] BETWEEN 0.0 AND 2.0
    AND fsrs_weights[19] BETWEEN 0.0 AND 2.0
    AND fsrs_weights[20] BETWEEN 0.0 AND 0.8
    AND fsrs_weights[21] BETWEEN 0.01 AND 0.8,
    FALSE)
);

-- 3. Baralhos (árvore Pai::Filho + Filtered Decks temporários)
CREATE TABLE IF NOT EXISTS anki_decks (
    id                 BIGSERIAL PRIMARY KEY,
    name               TEXT NOT NULL UNIQUE,
    parent_id          BIGINT REFERENCES anki_decks(id) ON DELETE CASCADE,
    preset_id          BIGINT NOT NULL REFERENCES anki_deck_presets(id),
    lang               TEXT,
    description_md     TEXT NOT NULL DEFAULT '',
    is_filtered        BOOLEAN NOT NULL DEFAULT FALSE,
    filter_query       TEXT,
    filter_limit       INTEGER,
    filter_reschedule  BOOLEAN NOT NULL DEFAULT TRUE,
    rag_indexed        BOOLEAN NOT NULL DEFAULT TRUE,
    today_new_override INTEGER,
    today_rev_override INTEGER,
    override_date      DATE,
    collapsed          BOOLEAN NOT NULL DEFAULT FALSE,
    deleted_at         TIMESTAMPTZ,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_anki_decks_parent ON anki_decks(parent_id);
CREATE INDEX IF NOT EXISTS idx_anki_decks_updated ON anki_decks(updated_at);

-- 4. Modelos de nota (NoteTypes: Basic, Reversed, Type-in, Cloze, Image Occlusion e importados)
CREATE TABLE IF NOT EXISTS anki_notetypes (
    id             BIGSERIAL PRIMARY KEY,
    anki_mid       BIGINT,
    name           TEXT NOT NULL,
    kind           TEXT NOT NULL DEFAULT 'standard' CHECK (kind IN ('standard', 'cloze', 'image_occlusion')),
    lang           TEXT,
    fields         JSONB NOT NULL DEFAULT '[]'::jsonb,
    templates      JSONB NOT NULL DEFAULT '[]'::jsonb,
    css            TEXT NOT NULL DEFAULT '',
    sort_field_idx SMALLINT NOT NULL DEFAULT 0,
    deleted_at     TIMESTAMPTZ,
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_anki_notetypes_anki_mid
    ON anki_notetypes(anki_mid) WHERE anki_mid IS NOT NULL AND deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_anki_notetypes_updated ON anki_notetypes(updated_at);

-- 5. Notas (conteúdo do conhecimento; gera 1..N cards)
CREATE TABLE IF NOT EXISTS anki_notes (
    id           BIGSERIAL PRIMARY KEY,
    guid         TEXT NOT NULL UNIQUE,
    notetype_id  BIGINT NOT NULL REFERENCES anki_notetypes(id),
    fields       JSONB NOT NULL DEFAULT '{}'::jsonb,
    kurisu_notes TEXT NOT NULL DEFAULT '',
    sort_field   TEXT NOT NULL DEFAULT '',
    checksum     BIGINT NOT NULL DEFAULT 0,
    tags         TEXT[] NOT NULL DEFAULT '{}',
    source_ref   JSONB,
    search_text  TEXT NOT NULL DEFAULT '',
    deleted_at   TIMESTAMPTZ,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_anki_notes_tags ON anki_notes USING GIN(tags);
CREATE INDEX IF NOT EXISTS idx_anki_notes_checksum ON anki_notes(checksum);
CREATE INDEX IF NOT EXISTS idx_anki_notes_notetype ON anki_notes(notetype_id);
CREATE INDEX IF NOT EXISTS idx_anki_notes_updated ON anki_notes(updated_at);
CREATE INDEX IF NOT EXISTS idx_anki_notes_fts ON anki_notes USING GIN(to_tsvector('simple', search_text));

-- 6. Cards (unidade agendada pelo FSRS-6 e Scheduler v3)
CREATE TABLE IF NOT EXISTS anki_cards (
    id               BIGSERIAL PRIMARY KEY,
    note_id          BIGINT NOT NULL REFERENCES anki_notes(id) ON DELETE CASCADE,
    template_ord     SMALLINT NOT NULL DEFAULT 0,
    deck_id          BIGINT NOT NULL REFERENCES anki_decks(id),
    orig_deck_id     BIGINT REFERENCES anki_decks(id),
    queue            TEXT NOT NULL DEFAULT 'new' CHECK (queue IN ('new', 'learn', 'review', 'day_learn', 'suspended', 'user_buried', 'sched_buried')),
    prev_queue       TEXT,
    buried_until_day DATE,
    buried_by_revlog_id BIGINT,
    step_index       SMALLINT NOT NULL DEFAULT 0,
    due_at           TIMESTAMPTZ,
    due_order        BIGINT NOT NULL DEFAULT 0,
    interval_days    DOUBLE PRECISION NOT NULL DEFAULT 0,
    stability        DOUBLE PRECISION,
    difficulty       DOUBLE PRECISION,
    last_review_at   TIMESTAMPTZ,
    reps             INTEGER NOT NULL DEFAULT 0,
    lapses           INTEGER NOT NULL DEFAULT 0,
    flag             SMALLINT NOT NULL DEFAULT 0 CHECK (flag BETWEEN 0 AND 7),
    legacy_ease      DOUBLE PRECISION NOT NULL DEFAULT 2.5,
    deleted_at       TIMESTAMPTZ,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (note_id, template_ord)
);

-- Bancos já criados: a coluna que identifica QUAL revisão enterrou o card (o Undo só desenterra o próprio enterro).
ALTER TABLE anki_cards ADD COLUMN IF NOT EXISTS buried_by_revlog_id BIGINT;
-- Último "Esquecer"/"Reagendar": resposta offline anterior a este instante nunca muda o agendamento.
ALTER TABLE anki_cards ADD COLUMN IF NOT EXISTS manual_at TIMESTAMPTZ;

CREATE INDEX IF NOT EXISTS idx_anki_cards_deck_queue_due ON anki_cards(deck_id, queue, due_at) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_anki_cards_deck_new_order ON anki_cards(deck_id, due_order) WHERE queue = 'new' AND deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_anki_cards_orig_deck ON anki_cards(orig_deck_id) WHERE orig_deck_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_anki_cards_updated ON anki_cards(updated_at);

-- 7. Histórico append-only de revisões (CRDT via client_rev_id UUID)
CREATE TABLE IF NOT EXISTS anki_revlog (
    id                BIGSERIAL PRIMARY KEY,
    client_rev_id     UUID NOT NULL UNIQUE DEFAULT gen_random_uuid(),
    card_id           BIGINT NOT NULL REFERENCES anki_cards(id) ON DELETE CASCADE,
    deck_id           BIGINT NOT NULL,
    reviewed_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    rating            SMALLINT NOT NULL CHECK (rating BETWEEN 1 AND 4),
    review_type       TEXT NOT NULL CHECK (review_type IN ('learn', 'review', 'relearn', 'filtered', 'manual')),
    interval_days     DOUBLE PRECISION NOT NULL DEFAULT 0,
    last_interval_days DOUBLE PRECISION NOT NULL DEFAULT 0,
    stability_before  DOUBLE PRECISION,
    stability_after   DOUBLE PRECISION,
    difficulty_before DOUBLE PRECISION,
    difficulty_after  DOUBLE PRECISION,
    elapsed_days      DOUBLE PRECISION NOT NULL DEFAULT 0,
    duration_ms       INTEGER NOT NULL DEFAULT 0 CHECK (duration_ms >= 0),
    state_before_json JSONB,
    undone_at         TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_anki_revlog_card_time ON anki_revlog(card_id, reviewed_at);
CREATE INDEX IF NOT EXISTS idx_anki_revlog_active_time ON anki_revlog(reviewed_at) WHERE undone_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_anki_revlog_deck_time ON anki_revlog(deck_id, reviewed_at) WHERE undone_at IS NULL;

-- 8. Catálogo de mídias deduplicado por SHA-256 (bucket KURISU_ATTACHMENTS_BUCKET)
CREATE TABLE IF NOT EXISTS anki_media (
    id         BIGSERIAL PRIMARY KEY,
    filename   TEXT NOT NULL UNIQUE,
    sha256     TEXT NOT NULL,
    mime_type  TEXT NOT NULL,
    size_bytes BIGINT NOT NULL CHECK (size_bytes >= 0),
    gcs_key    TEXT NOT NULL,
    kind       TEXT NOT NULL CHECK (kind IN ('audio', 'image', 'font', 'other')),
    source     TEXT NOT NULL DEFAULT 'import' CHECK (source IN ('import', 'upload', 'tts', 'recording')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_anki_media_sha256 ON anki_media(sha256);

-- 9. Relação nota ↔ mídia (para Check Media e prefetch offline por deck)
CREATE TABLE IF NOT EXISTS anki_note_media (
    note_id    BIGINT NOT NULL REFERENCES anki_notes(id) ON DELETE CASCADE,
    media_id   BIGINT NOT NULL REFERENCES anki_media(id) ON DELETE CASCADE,
    field_name TEXT NOT NULL,
    PRIMARY KEY (note_id, media_id, field_name)
);

CREATE INDEX IF NOT EXISTS idx_anki_note_media_media ON anki_note_media(media_id);

-- 10. Snapshots e propostas de melhorias (humanas ou da Kurisu) com rollback em 1 clique
CREATE TABLE IF NOT EXISTS anki_note_revisions (
    id          BIGSERIAL PRIMARY KEY,
    batch_id    UUID NOT NULL,
    note_id     BIGINT REFERENCES anki_notes(id) ON DELETE CASCADE,
    notetype_id BIGINT REFERENCES anki_notetypes(id) ON DELETE CASCADE,
    actor       TEXT NOT NULL CHECK (actor IN ('user', 'agent')),
    reason      TEXT NOT NULL DEFAULT '',
    before_json JSONB NOT NULL,
    after_json  JSONB NOT NULL,
    status      TEXT NOT NULL DEFAULT 'proposed' CHECK (status IN ('proposed', 'applied', 'reverted', 'rejected')),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    applied_at  TIMESTAMPTZ,
    reverted_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_anki_note_revisions_batch ON anki_note_revisions(batch_id);
CREATE INDEX IF NOT EXISTS idx_anki_note_revisions_status ON anki_note_revisions(status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_anki_note_revisions_note ON anki_note_revisions(note_id, created_at DESC);

-- ── Seeds idempotentes ──────────────────────────────────────────────────────

INSERT INTO anki_config (id) VALUES (1) ON CONFLICT (id) DO NOTHING;

INSERT INTO anki_deck_presets (name) VALUES ('Padrão') ON CONFLICT (name) DO NOTHING;

-- NoteTypes nativos (usando anki_mid negativo reservado para idempotência sem colidir com IDs positivos do Anki)
INSERT INTO anki_notetypes (anki_mid, name, kind, fields, templates, css, sort_field_idx)
VALUES (
    -1,
    'Básico',
    'standard',
    '[{"ord":0,"name":"Frente","sticky":false,"rtl":false},{"ord":1,"name":"Verso","sticky":false,"rtl":false}]'::jsonb,
    '[{"ord":0,"name":"Cartão 1","qfmt":"{{Frente}}","afmt":"{{FrontSide}}<hr id=answer>{{Verso}}"}]'::jsonb,
    '.card { font-family: system-ui, sans-serif; font-size: 20px; text-align: center; line-height: 1.5; }',
    0
) ON CONFLICT DO NOTHING;

INSERT INTO anki_notetypes (anki_mid, name, kind, fields, templates, css, sort_field_idx)
VALUES (
    -2,
    'Básico (e cartão invertido)',
    'standard',
    '[{"ord":0,"name":"Frente","sticky":false,"rtl":false},{"ord":1,"name":"Verso","sticky":false,"rtl":false}]'::jsonb,
    '[{"ord":0,"name":"Frente → Verso","qfmt":"{{Frente}}","afmt":"{{FrontSide}}<hr id=answer>{{Verso}}"},{"ord":1,"name":"Verso → Frente","qfmt":"{{Verso}}","afmt":"{{FrontSide}}<hr id=answer>{{Frente}}"}]'::jsonb,
    '.card { font-family: system-ui, sans-serif; font-size: 20px; text-align: center; line-height: 1.5; }',
    0
) ON CONFLICT DO NOTHING;

INSERT INTO anki_notetypes (anki_mid, name, kind, fields, templates, css, sort_field_idx)
VALUES (
    -3,
    'Básico (digitar resposta)',
    'standard',
    '[{"ord":0,"name":"Frente","sticky":false,"rtl":false},{"ord":1,"name":"Verso","sticky":false,"rtl":false}]'::jsonb,
    '[{"ord":0,"name":"Digitar","qfmt":"{{Frente}}<br>{{type:Verso}}","afmt":"{{Frente}}<hr id=answer>{{type:Verso}}"}]'::jsonb,
    '.card { font-family: system-ui, sans-serif; font-size: 20px; text-align: center; line-height: 1.5; }',
    0
) ON CONFLICT DO NOTHING;

INSERT INTO anki_notetypes (anki_mid, name, kind, fields, templates, css, sort_field_idx)
VALUES (
    -4,
    'Omissão de palavras (Cloze)',
    'cloze',
    '[{"ord":0,"name":"Texto","sticky":false,"rtl":false},{"ord":1,"name":"Verso extra","sticky":false,"rtl":false}]'::jsonb,
    '[{"ord":0,"name":"Cloze","qfmt":"{{cloze:Texto}}","afmt":"{{cloze:Texto}}<br>{{Verso extra}}"}]'::jsonb,
    '.card { font-family: system-ui, sans-serif; font-size: 20px; text-align: center; line-height: 1.5; } .cloze { font-weight: 700; }',
    0
) ON CONFLICT DO NOTHING;

INSERT INTO anki_notetypes (anki_mid, name, kind, fields, templates, css, sort_field_idx)
VALUES (
    -5,
    'Oclusão de imagem (Image Occlusion)',
    'image_occlusion',
    '[{"ord":0,"name":"Oclusão","sticky":false,"rtl":false},{"ord":1,"name":"Imagem","sticky":false,"rtl":false},{"ord":2,"name":"Cabeçalho","sticky":false,"rtl":false},{"ord":3,"name":"Verso extra","sticky":false,"rtl":false},{"ord":4,"name":"Comentários","sticky":false,"rtl":false}]'::jsonb,
    '[{"ord":0,"name":"Oclusão de imagem","qfmt":"{{#Cabeçalho}}<div>{{Cabeçalho}}</div>{{/Cabeçalho}}{{cloze:Oclusão}}<div>{{Imagem}}</div>","afmt":"{{#Cabeçalho}}<div>{{Cabeçalho}}</div>{{/Cabeçalho}}{{cloze:Oclusão}}<div>{{Imagem}}</div>{{#Verso extra}}<hr id=answer>{{Verso extra}}{{/Verso extra}}"}]'::jsonb,
    '.card { font-family: system-ui, sans-serif; font-size: 18px; text-align: center; }',
    2
) ON CONFLICT DO NOTHING;
