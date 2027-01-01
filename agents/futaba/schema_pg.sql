-- Schema PostgreSQL da Futaba — Agente Tracker de Games (spec 083)
-- 100% idempotente (IF NOT EXISTS). Aplicado por agents/futaba/schema.py::ensure_schema().

CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- 1. Catálogo Unificado de Jogos
CREATE TABLE IF NOT EXISTS games (
    id TEXT PRIMARY KEY,
    igdb_id INTEGER,
    steam_appid INTEGER,
    xbox_title_id TEXT,
    xbox_scid TEXT,
    hltb_id INTEGER,
    title TEXT NOT NULL,
    normalizado TEXT NOT NULL,
    release_date DATE,
    release_year INTEGER,
    developers TEXT[] NOT NULL DEFAULT '{}',
    publishers TEXT[] NOT NULL DEFAULT '{}',
    franchise TEXT,
    genres TEXT[] NOT NULL DEFAULT '{}',
    platforms_available TEXT[] NOT NULL DEFAULT '{}',
    game_modes TEXT[] NOT NULL DEFAULT '{}',
    cover_url TEXT,
    backdrop_url TEXT,
    overview TEXT,
    hltb_main_hours NUMERIC(6,1),
    hltb_extra_hours NUMERIC(6,1),
    hltb_completionist_hours NUMERIC(6,1),
    status TEXT NOT NULL DEFAULT 'backlog' CHECK (
        status IN (
            'jogando', 'backlog', 'zerado', 'continuo',
            'pausado', 'abandonado', 'wishlist', 'biblioteca'
        )
    ),
    completed_100 BOOLEAN NOT NULL DEFAULT FALSE,
    date_completed_100 DATE,
    platform_played TEXT NOT NULL DEFAULT 'pc',
    via_gamepass BOOLEAN NOT NULL DEFAULT FALSE,
    price_paid NUMERIC(10,2) CHECK (price_paid IS NULL OR price_paid >= 0),
    steam_minutes INTEGER NOT NULL DEFAULT 0,
    xbox_minutes INTEGER NOT NULL DEFAULT 0,
    manual_minutes INTEGER NOT NULL DEFAULT 0,
    achievements_unlocked INTEGER NOT NULL DEFAULT 0,
    achievements_total INTEGER NOT NULL DEFAULT 0,
    gamerscore_unlocked INTEGER NOT NULL DEFAULT 0,
    gamerscore_total INTEGER NOT NULL DEFAULT 0,
    rating NUMERIC(2,1) CHECK (rating IS NULL OR (rating >= 0.5 AND rating <= 5.0)),
    liked BOOLEAN NOT NULL DEFAULT FALSE,
    tags TEXT[] NOT NULL DEFAULT '{}',
    review TEXT,
    notes TEXT,
    abandon_reason TEXT,
    backlog_added_at TIMESTAMPTZ,
    date_started DATE,
    date_finished DATE,
    date_abandoned DATE,
    last_played_date DATE,
    is_replaying BOOLEAN NOT NULL DEFAULT FALSE,
    replay_count INTEGER NOT NULL DEFAULT 0,
    current_cycle INTEGER NOT NULL DEFAULT 1 CHECK (current_cycle >= 1),
    replay_dates DATE[] NOT NULL DEFAULT '{}',
    source TEXT NOT NULL DEFAULT 'manual',
    deleted BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_games_igdb
    ON games(igdb_id) WHERE igdb_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS idx_games_steam
    ON games(steam_appid) WHERE steam_appid IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS idx_games_xbox
    ON games(xbox_title_id) WHERE xbox_title_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_games_status
    ON games(status) WHERE deleted = FALSE;
CREATE INDEX IF NOT EXISTS idx_games_normalizado
    ON games(normalizado) WHERE deleted = FALSE;

-- 2. Diário de Sessões
CREATE TABLE IF NOT EXISTS play_logs (
    id TEXT PRIMARY KEY,
    game_id TEXT NOT NULL REFERENCES games(id),
    game_title TEXT NOT NULL,
    played_date DATE NOT NULL,
    duration_minutes INTEGER NOT NULL DEFAULT 0 CHECK (duration_minutes >= 0),
    platform TEXT NOT NULL DEFAULT 'pc',
    cycle INTEGER NOT NULL DEFAULT 1,
    is_replay BOOLEAN NOT NULL DEFAULT FALSE,
    milestone TEXT CHECK (
        milestone IS NULL OR milestone IN ('started', 'beaten', '100_percent', 'abandoned')
    ),
    rating NUMERIC(2,1) CHECK (rating IS NULL OR (rating >= 0.5 AND rating <= 5.0)),
    notes TEXT,
    source TEXT NOT NULL DEFAULT 'manual',
    deleted BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Quantos minutos a exclusão da sessão tirou de games.manual_minutes (NULL = sessão ativa). É o que o
-- Desfazer devolve: pode ser menos que a duração, porque o total nunca fica negativo.
ALTER TABLE play_logs ADD COLUMN IF NOT EXISTS minutes_taken INTEGER;

CREATE INDEX IF NOT EXISTS idx_play_logs_game_cycle
    ON play_logs(game_id, cycle) WHERE deleted = FALSE;
CREATE INDEX IF NOT EXISTS idx_play_logs_date
    ON play_logs(played_date DESC, created_at DESC) WHERE deleted = FALSE;
CREATE UNIQUE INDEX IF NOT EXISTS idx_play_logs_sync_day
    ON play_logs(game_id, played_date, source)
    WHERE source IN ('steam_sync', 'xbox_sync') AND deleted = FALSE;

-- 3. Descritor de Runs / New Game+
CREATE TABLE IF NOT EXISTS game_runs (
    game_id TEXT NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    cycle INTEGER NOT NULL CHECK (cycle >= 1),
    label TEXT NOT NULL,
    build_notes TEXT,
    started_at DATE,
    finished_at DATE,
    PRIMARY KEY (game_id, cycle)
);

-- 4. Cofre de Builds, Guias e Wikis
CREATE TABLE IF NOT EXISTS game_vault_items (
    id TEXT PRIMARY KEY,
    game_id TEXT NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('build', 'guia', 'wiki', 'video', 'mod', 'outro')),
    title TEXT NOT NULL,
    url TEXT NOT NULL,
    notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Link excluído só fica marcado, para o Desfazer conseguir trazê-lo de volta.
ALTER TABLE game_vault_items ADD COLUMN IF NOT EXISTS deleted BOOLEAN NOT NULL DEFAULT FALSE;

CREATE INDEX IF NOT EXISTS idx_game_vault_game
    ON game_vault_items(game_id, created_at DESC);

-- 5. Listas Personalizadas e Vitrine de Favoritos (max 4)
CREATE TABLE IF NOT EXISTS game_lists (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL,
    description TEXT,
    accent TEXT,
    ranked BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS game_list_items (
    game_id TEXT NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    list_id UUID NOT NULL REFERENCES game_lists(id) ON DELETE CASCADE,
    position INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (game_id, list_id)
);

CREATE TABLE IF NOT EXISTS game_favorites (
    game_id TEXT PRIMARY KEY REFERENCES games(id) ON DELETE CASCADE,
    position INTEGER NOT NULL CHECK (position BETWEEN 1 AND 4)
);

-- 6. Singletons de Sincronização (tokens OAuth nunca ficam em .env)
CREATE TABLE IF NOT EXISTS xbox_sync_state (
    id INTEGER PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    xuid TEXT,
    gamertag TEXT,
    access_token TEXT,
    refresh_token TEXT,
    uhs TEXT,
    xsts_token TEXT,
    expires_at TIMESTAMPTZ,
    last_sync_at TIMESTAMPTZ,
    last_error TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS steam_sync_state (
    id INTEGER PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    steam_id64 TEXT,
    playtime_snapshot JSONB NOT NULL DEFAULT '{}'::jsonb,
    last_sync_at TIMESTAMPTZ,
    last_error TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Imagens enviadas pelo usuário (capa e fundo). Ficam no banco, e não em disco, porque o container
-- web não tem volume de uploads: arquivos em disco sumiriam a cada redeploy.
CREATE TABLE IF NOT EXISTS game_images (
    game_id TEXT NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('cover', 'backdrop')),
    mime TEXT NOT NULL,
    data BYTEA NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (game_id, kind)
);

-- Foto trocada ou removida: fica aqui por um dia, só para o Desfazer conseguir trazê-la de volta. Cada troca nova apaga
-- as que passaram do prazo, então a tabela não cresce sem limite. `updated_at` é o da foto original e diz qual é qual.
CREATE TABLE IF NOT EXISTS game_images_old (
    game_id TEXT NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    mime TEXT NOT NULL,
    data BYTEA NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL,
    saved_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (game_id, kind, updated_at)
);
