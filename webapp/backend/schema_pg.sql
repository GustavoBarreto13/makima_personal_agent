-- webapp/backend/schema_pg.sql
-- Tabelas do app Android (docs/planos/app_android). Aplicado por scripts/setup_schemas.py.
-- Idempotente (CREATE ... IF NOT EXISTS): pode rodar várias vezes sem estragar nada.

-- Um aparelho que fez login no app. Guarda só o HASH do refresh token (nunca o token em si),
-- então um vazamento do banco não permite entrar na conta.
CREATE TABLE IF NOT EXISTS mobile_devices (
    -- UUID gerado no Python (uuid4); faz parte do refresh token para localizar a linha.
    id            TEXT        PRIMARY KEY,
    -- E-mail dono do aparelho (hoje sempre o ALLOWED_EMAIL).
    email         TEXT        NOT NULL,
    -- Nome amigável mostrado na tela "aparelhos conectados" (ex.: "Pixel 8").
    name          TEXT        NOT NULL DEFAULT 'Android',
    -- SHA-256 do refresh token atual. Muda a cada renovação (rotação).
    refresh_hash  TEXT        NOT NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    -- Último uso do refresh token: base da expiração deslizante de 90 dias.
    last_used_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    -- Preenchido quando o aparelho é revogado (logout ou "desconectar"); NULL = ativo.
    revoked_at    TIMESTAMPTZ
);

-- Token FCM (Firebase Cloud Messaging) de um aparelho: o "endereço" para onde o push é enviado.
CREATE TABLE IF NOT EXISTS push_devices (
    id               TEXT        PRIMARY KEY,
    -- O mesmo token não pode ser cadastrado duas vezes (reinstalar o app gera um novo).
    fcm_token        TEXT        NOT NULL UNIQUE,
    device_name      TEXT        NOT NULL DEFAULT 'Android',
    -- Liga o push ao aparelho logado; se o aparelho for apagado, o push fica órfão (SET NULL) e segue funcionando.
    mobile_device_id TEXT        REFERENCES mobile_devices(id) ON DELETE SET NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_used_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- De onde o aparelho entra: 'android' (app do celular) ou 'windows' (Makima Desktop, spec 093).
ALTER TABLE mobile_devices ADD COLUMN IF NOT EXISTS platform TEXT NOT NULL DEFAULT 'android';

-- Login do Makima Desktop: código de uso único que o navegador entrega ao programa (spec 093).
-- Vale 60 segundos. Os vencidos são apagados a cada login novo.
CREATE TABLE IF NOT EXISTS desktop_login_codes (
    -- SHA-256 do código (o código em si nunca é gravado).
    code_hash   TEXT        PRIMARY KEY,
    -- Resumo do segredo que só o programa conhece (PKCE, S256).
    challenge   TEXT        NOT NULL,
    -- Conta já confirmada pelo Google.
    email       TEXT        NOT NULL,
    name        TEXT        NOT NULL DEFAULT '',
    device_name TEXT        NOT NULL DEFAULT 'Windows',
    expires_at  TIMESTAMPTZ NOT NULL,
    -- Preenchido na primeira tentativa de troca, certa ou errada.
    used_at     TIMESTAMPTZ
);

-- Acelera "quais aparelhos ativos desse e-mail" e "qual push pertence a esse login".
CREATE INDEX IF NOT EXISTS idx_mobile_devices_email ON mobile_devices (email) WHERE revoked_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_push_devices_mobile ON push_devices (mobile_device_id);

-- "Continuar em outro aparelho" (spec 093, história 12): uma tela enviada de um aparelho para outro.
CREATE TABLE IF NOT EXISTS device_handoffs (
    id          TEXT        PRIMARY KEY,
    email       TEXT        NOT NULL,
    -- Vazio quando saiu do navegador, que não tem identidade de aparelho.
    from_device TEXT        REFERENCES mobile_devices(id) ON DELETE CASCADE,
    from_name   TEXT        NOT NULL DEFAULT '',
    to_device   TEXT        NOT NULL REFERENCES mobile_devices(id) ON DELETE CASCADE,
    -- Caminho dentro da Makima (ex.: /kurisu/nota/abc) e o nome da tela, mostrado na pergunta.
    path        TEXT        NOT NULL,
    title       TEXT        NOT NULL DEFAULT '',
    status      TEXT        NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'accepted', 'refused', 'cancelled')),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    answered_at TIMESTAMPTZ,
    expires_at  TIMESTAMPTZ NOT NULL DEFAULT NOW() + INTERVAL '24 hours'
);
CREATE INDEX IF NOT EXISTS idx_device_handoffs_to ON device_handoffs (to_device) WHERE status = 'pending';

-- Chaves de idempotência: o app pode reenviar uma escrita feita offline (a resposta se perdeu no caminho);
-- com a mesma chave o servidor devolve a resposta guardada em vez de gravar de novo (sem duplicar).
CREATE TABLE IF NOT EXISTS idempotency_keys (
    -- Valor do cabeçalho Idempotency-Key (o app usa o id único do item da fila offline).
    key        TEXT        PRIMARY KEY,
    -- Rota que reservou a chave (só para depuração).
    route      TEXT        NOT NULL,
    -- NULL = requisição ainda em andamento; preenchido quando terminou com sucesso.
    status     INTEGER,
    -- Corpo JSON da resposta, devolvido idêntico nos reenvios.
    response   TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Limpeza das chaves com mais de 30 dias.
CREATE INDEX IF NOT EXISTS idx_idempotency_keys_created ON idempotency_keys (created_at);

-- Chat da home com o Hermes (conversa propria do app, separada de WhatsApp/Telegram).
-- `actions` guarda os cartoes do que os agentes fizeram naquela resposta: [{agent, tool, label}].
CREATE TABLE IF NOT EXISTS app_chat_messages (
    id         BIGSERIAL   PRIMARY KEY,
    email      TEXT        NOT NULL,
    role       TEXT        NOT NULL CHECK (role IN ('user', 'assistant')),
    content    TEXT        NOT NULL,
    actions    JSONB       NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_app_chat_messages_email ON app_chat_messages (email, id DESC);
-- Spec 082: conversa dedicada a um aviso (NULL = chat do dia; 'aviso-<id>' = "Conversar sobre isso").
ALTER TABLE app_chat_messages ADD COLUMN IF NOT EXISTS thread_id TEXT;
CREATE INDEX IF NOT EXISTS idx_app_chat_messages_thread ON app_chat_messages (email, thread_id, id DESC);

CREATE TABLE IF NOT EXISTS app_chat_sessions (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL,
    title TEXT NOT NULL,
    archived BOOLEAN NOT NULL DEFAULT FALSE,
    seed TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS app_chat_sessions_owner ON app_chat_sessions (email, created_at DESC);

-- Registro rápido (spec 097): o que foi salvo pelo painel Registrar, para editar, desfazer e refazer por 30 dias.
CREATE TABLE IF NOT EXISTS quick_captures (
    -- Igual ao Idempotency-Key do aparelho: um reenvio encontra a mesma linha.
    id         TEXT        PRIMARY KEY,
    email      TEXT        NOT NULL,
    kind       TEXT        NOT NULL CHECK (kind IN ('expense', 'income', 'task', 'note')),
    -- Id do item criado no agente. NULL = a gravação ainda não terminou (ou caiu no meio).
    ref_id     TEXT,
    -- Retrato do item como o painel o deixou: serve para editar e para notar mudança feita depois. Nota: só título e hash.
    fields     JSONB       NOT NULL DEFAULT '{}'::jsonb,
    status     TEXT        NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'saved', 'undone')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    undone_at  TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_quick_captures_email ON quick_captures (email, created_at DESC);

-- Itens fixados no Hoje e em Apps (spec 097, Entrega 4). Lógica em webapp/backend/hub_pins.py.
CREATE TABLE IF NOT EXISTS hub_pins (
    id         BIGSERIAL   PRIMARY KEY,
    email      TEXT        NOT NULL,
    -- Tipo do item (`hub_search.SOURCES`) e o id dele no agente dono. O nome não é copiado.
    kind       TEXT        NOT NULL,
    ref_id     TEXT        NOT NULL,
    position   INTEGER     NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    -- Preenchido ao retirar; o Desfazer limpa.
    deleted_at TIMESTAMPTZ,
    UNIQUE (email, kind, ref_id)
);
