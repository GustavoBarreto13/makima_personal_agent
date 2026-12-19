-- Schema da Maomao (spec 084) — nutrição e cuidado alimentar.
-- Idempotente: pode rodar quantas vezes quiser (CREATE ... IF NOT EXISTS).
-- Datas "do dia" são DATE locais (America/Sao_Paulo); momentos exatos são TIMESTAMPTZ.

-- Estado do dia: fase do intestino + contexto opcional (quando a Violet não tem o dado).
CREATE TABLE IF NOT EXISTS maomao_daily_state (
    day            DATE PRIMARY KEY,
    gut_state      TEXT NOT NULL DEFAULT 'estavel' CHECK (gut_state IN ('estavel', 'sensivel', 'crise')),
    sleep_quality  SMALLINT CHECK (sleep_quality BETWEEN 1 AND 3),   -- 1=ruim 2=ok 3=bom
    stress_level   SMALLINT CHECK (stress_level BETWEEN 1 AND 3),    -- 1=baixo 2=médio 3=alto
    fatigue_level  SMALLINT CHECK (fatigue_level BETWEEN 1 AND 3),   -- 1=baixo 2=médio 3=alto
    notes          TEXT DEFAULT '',
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Fotos de pratos: só os metadados; o arquivo fica no GCS privado.
CREATE TABLE IF NOT EXISTS maomao_photos (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    sha256      TEXT NOT NULL UNIQUE,
    gcs_path    TEXT NOT NULL,
    mime_type   TEXT NOT NULL,
    size_bytes  INTEGER NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Receitas e preparos modulares (Fatia 2). Criada antes das refeições só por organização.
CREATE TABLE IF NOT EXISTS maomao_recipes (
    id                   SERIAL PRIMARY KEY,
    name                 TEXT NOT NULL,
    category             TEXT NOT NULL CHECK (category IN ('carboidrato', 'proteina', 'legume_complemento', 'prato_completo', 'resgate')),
    digestibility_tags   TEXT[] NOT NULL DEFAULT '{}',
    prep_energy          TEXT NOT NULL DEFAULT 'rapida' CHECK (prep_energy IN ('zero_esforco', 'rapida', 'fim_de_semana')),
    flavor_pref          TEXT DEFAULT '',
    texture_note         TEXT DEFAULT '',
    thaw_acceptance      TEXT CHECK (thaw_acceptance IN ('otima', 'boa', 'melhor_fresco', 'nao_testado')),
    sensitive_adaptation TEXT DEFAULT '',
    is_safe_food         BOOLEAN NOT NULL DEFAULT FALSE,
    is_lifesaver_kit     BOOLEAN NOT NULL DEFAULT FALSE,
    ingredients          JSONB NOT NULL DEFAULT '[]'::jsonb,
    steps                TEXT[] NOT NULL DEFAULT '{}',
    servings_base        NUMERIC(4,1) NOT NULL DEFAULT 1.0,
    deleted              BOOLEAN NOT NULL DEFAULT FALSE
);

-- Refeições / blocos do dia.
CREATE TABLE IF NOT EXISTS maomao_meals (
    id                  SERIAL PRIMARY KEY,
    day                 DATE NOT NULL,
    block               TEXT NOT NULL CHECK (block IN ('cafe_manha', 'almoco', 'cafe_tarde', 'janta', 'pequena_dose')),
    status              TEXT NOT NULL DEFAULT 'planejado' CHECK (status IN ('planejado', 'consumido', 'resgate', 'pulado')),
    title               TEXT NOT NULL DEFAULT '',
    portion_eaten       TEXT CHECK (portion_eaten IN ('tudo', 'metade', 'poucas_garfadas', 'nao_consegui')),
    source              TEXT NOT NULL DEFAULT 'webapp' CHECK (source IN ('webapp', 'hermes')),
    photo_id            UUID REFERENCES maomao_photos(id) ON DELETE SET NULL,
    vision_json         JSONB DEFAULT '{}'::jsonb,
    emotion_chips       TEXT[] NOT NULL DEFAULT '{}',
    digestive_feedback  TEXT CHECK (digestive_feedback IN ('caiu_bem', 'desconforto_leve', 'dor')),
    recipe_ids          INTEGER[] NOT NULL DEFAULT '{}',
    freezer_decremented BOOLEAN NOT NULL DEFAULT FALSE,
    notes               TEXT DEFAULT '',
    eaten_at            TIMESTAMPTZ DEFAULT NOW(),
    deleted             BOOLEAN NOT NULL DEFAULT FALSE,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_maomao_meals_day ON maomao_meals (day, block) WHERE NOT deleted;
CREATE INDEX IF NOT EXISTS idx_maomao_meals_eaten_at ON maomao_meals (eaten_at DESC) WHERE NOT deleted;

-- Sintomas intestinais: independentes de refeição (orientação da nutricionista).
CREATE TABLE IF NOT EXISTS maomao_symptoms (
    id            SERIAL PRIMARY KEY,
    day           DATE NOT NULL,
    recorded_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    gases         SMALLINT CHECK (gases BETWEEN 0 AND 3),
    distensao     SMALLINT CHECK (distensao BETWEEN 0 AND 3),
    dor           SMALLINT CHECK (dor BETWEEN 0 AND 3),
    frequencia    SMALLINT CHECK (frequencia >= 0),
    consistencia  TEXT CHECK (consistencia IN ('dura', 'normal', 'pastosa', 'liquida')),
    source        TEXT NOT NULL DEFAULT 'webapp' CHECK (source IN ('webapp', 'hermes')),
    notes         TEXT DEFAULT '',
    deleted       BOOLEAN NOT NULL DEFAULT FALSE
);
CREATE INDEX IF NOT EXISTS idx_maomao_symptoms_day ON maomao_symptoms (day DESC, recorded_at DESC) WHERE NOT deleted;

-- Suplementos e seus registros de "tomei" (sem streaks).
CREATE TABLE IF NOT EXISTS maomao_supplements (
    id               SERIAL PRIMARY KEY,
    name             TEXT NOT NULL,
    dose_note        TEXT DEFAULT '',
    suggested_block  TEXT CHECK (suggested_block IN ('cafe_manha', 'almoco', 'cafe_tarde', 'janta', 'qualquer')),
    reminder_time    TIME,
    active           BOOLEAN NOT NULL DEFAULT TRUE
);
CREATE TABLE IF NOT EXISTS maomao_supplement_logs (
    id             SERIAL PRIMARY KEY,
    supplement_id  INTEGER NOT NULL REFERENCES maomao_supplements(id) ON DELETE CASCADE,
    day            DATE NOT NULL,
    taken_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (supplement_id, day)
);
-- Lembretes já enviados (anti-duplicação do scheduler). Fica separado do "tomei": existir uma linha
-- no log significa que a pessoa tomou, e o lembrete pode sair antes disso.
CREATE TABLE IF NOT EXISTS maomao_supplement_reminders (
    supplement_id  INTEGER NOT NULL REFERENCES maomao_supplements(id) ON DELETE CASCADE,
    day            DATE NOT NULL,
    sent_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (supplement_id, day)
);

-- Garrafas do usuário, hidratação (sem meta) e peso (avulso).
CREATE TABLE IF NOT EXISTS maomao_bottles (
    id         SERIAL PRIMARY KEY,
    name       TEXT NOT NULL DEFAULT '',
    volume_ml  INTEGER NOT NULL CHECK (volume_ml BETWEEN 50 AND 5000),
    active     BOOLEAN NOT NULL DEFAULT TRUE
);
CREATE TABLE IF NOT EXISTS maomao_hydration_logs (
    id           SERIAL PRIMARY KEY,
    day          DATE NOT NULL,
    bottle_id    INTEGER REFERENCES maomao_bottles(id) ON DELETE SET NULL,
    quantity     NUMERIC(3,2) NOT NULL DEFAULT 1 CHECK (quantity > 0 AND quantity <= 5),
    volume_ml    INTEGER NOT NULL CHECK (volume_ml BETWEEN 1 AND 5000),
    kind         TEXT NOT NULL DEFAULT 'agua' CHECK (kind IN ('agua', 'caldo', 'shake', 'cha', 'outro')),
    source       TEXT NOT NULL DEFAULT 'webapp' CHECK (source IN ('webapp', 'hermes')),
    recorded_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted      BOOLEAN NOT NULL DEFAULT FALSE
);
CREATE INDEX IF NOT EXISTS idx_maomao_bottles_active ON maomao_bottles (id) WHERE active;
CREATE INDEX IF NOT EXISTS idx_maomao_hydration_day ON maomao_hydration_logs (day) WHERE NOT deleted;
CREATE TABLE IF NOT EXISTS maomao_weight_logs (
    id         SERIAL PRIMARY KEY,
    day        DATE NOT NULL,
    weight_kg  NUMERIC(5,2) NOT NULL CHECK (weight_kg BETWEEN 20 AND 400),
    source     TEXT NOT NULL DEFAULT 'webapp' CHECK (source IN ('webapp', 'hermes')),
    notes      TEXT DEFAULT '',
    deleted    BOOLEAN NOT NULL DEFAULT FALSE
);
CREATE INDEX IF NOT EXISTS idx_maomao_weight_day ON maomao_weight_logs (day DESC) WHERE NOT deleted;

-- Estoque leve do freezer (Fatia 2).
CREATE TABLE IF NOT EXISTS maomao_freezer_stock (
    id                  SERIAL PRIMARY KEY,
    recipe_id           INTEGER NOT NULL REFERENCES maomao_recipes(id) ON DELETE CASCADE,
    portions_available  INTEGER NOT NULL DEFAULT 0 CHECK (portions_available >= 0),
    low_threshold       INTEGER NOT NULL DEFAULT 2,
    prepared_at         DATE NOT NULL DEFAULT ((NOW() AT TIME ZONE 'America/Sao_Paulo')::date),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Baixa do freezer já feita nesta refeição (nunca baixa duas vezes, mesmo voltando para planejado).
ALTER TABLE maomao_meals ADD COLUMN IF NOT EXISTS freezer_decremented BOOLEAN NOT NULL DEFAULT FALSE;
