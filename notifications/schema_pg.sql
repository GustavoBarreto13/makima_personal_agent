-- notifications/schema_pg.sql
-- Central de Avisos (spec 078): tudo que os agentes enviam fica gravado aqui, com estado lido/arquivado.
-- 3 tabelas: notifications, notification_prefs, newsletter_senders.
-- Aplicado por scripts/setup_schemas.py e também sob demanda (notifications/schema.py::ensure_schema).

CREATE TABLE IF NOT EXISTS notifications (
    id           BIGSERIAL   PRIMARY KEY,
    kind         TEXT        NOT NULL,                       -- catálogo em notifications/kinds.py
    agent        TEXT        NOT NULL DEFAULT 'makima',      -- id do agente de origem (kaguya, lucy, nami…)
    title        TEXT        NOT NULL,
    summary      TEXT        NOT NULL DEFAULT '',            -- texto puro curto (~280 chars) p/ a lista
    body         TEXT        NOT NULL DEFAULT '',            -- texto inteiro, JÁ sanitizado
    body_format  TEXT        NOT NULL DEFAULT 'telegram_html'
                 CHECK (body_format IN ('telegram_html', 'html')),
    link         TEXT,                                       -- deep link makima://agente/…
    source_ref   TEXT,                                       -- referência livre à origem (gmail uid, semana…)
    sender_id    BIGINT,                                     -- newsletter_senders.id (só kind='newsletter')
    dedup_key    TEXT        UNIQUE,                         -- evita gravar duas vezes o mesmo aviso
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    read_at      TIMESTAMPTZ,
    archived_at  TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_notifications_feed
    ON notifications (archived_at, id DESC);
CREATE INDEX IF NOT EXISTS idx_notifications_unread
    ON notifications (id DESC) WHERE read_at IS NULL AND archived_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_notifications_kind
    ON notifications (kind, id DESC);

-- Para quais canais extras cada tipo de aviso também é enviado (a central está sempre ligada).
CREATE TABLE IF NOT EXISTS notification_prefs (
    kind        TEXT        PRIMARY KEY,
    channels    TEXT[]      NOT NULL DEFAULT '{}',
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Remetentes de newsletter (cabeçalhos List-* do último e-mail visto).
CREATE TABLE IF NOT EXISTS newsletter_senders (
    id                    BIGSERIAL   PRIMARY KEY,
    from_addr             TEXT        NOT NULL UNIQUE,
    from_name             TEXT,
    list_id               TEXT,
    list_unsubscribe      TEXT,
    list_unsubscribe_post BOOLEAN     NOT NULL DEFAULT FALSE,
    hidden_at             TIMESTAMPTZ,                       -- parou de aparecer na central
    unsubscribed_at       TIMESTAMPTZ,                       -- descadastro feito (ou aberto) pelo usuário
    last_seen_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- O que os botões do aviso podem fazer (spec 093): {"kind": "task", "id": 42, "actions": ["complete"]}. NULL = sem botões.
-- O token assinado NÃO é gravado: ele é refeito na hora da entrega.
ALTER TABLE notifications ADD COLUMN IF NOT EXISTS action JSONB;

-- Quais avisos já foram entregues a cada computador com o Makima Desktop (spec 093).
CREATE TABLE IF NOT EXISTS notification_deliveries (
    notification_id BIGINT      NOT NULL REFERENCES notifications(id) ON DELETE CASCADE,
    device_id       TEXT        NOT NULL,                    -- mobile_devices.id
    delivered_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (notification_id, device_id)                 -- um aviso, uma entrega por aparelho
);

-- Assunto do aviso (ex.: `task:42`): junta avisos do mesmo item e retira todos quando ele é resolvido (spec 100). NULL = só dele.
ALTER TABLE notifications ADD COLUMN IF NOT EXISTS subject TEXT;
-- Resolvido por um botão ou pelo app, em qualquer aparelho.
ALTER TABLE notifications ADD COLUMN IF NOT EXISTS resolved_at TIMESTAMPTZ;
-- "Lembrar depois": quando repetir. `reminded_at` marca que já repetiu, porque só vale uma vez.
ALTER TABLE notifications ADD COLUMN IF NOT EXISTS remind_at TIMESTAMPTZ;
ALTER TABLE notifications ADD COLUMN IF NOT EXISTS reminded_at TIMESTAMPTZ;
CREATE INDEX IF NOT EXISTS idx_notifications_subject ON notifications (subject) WHERE subject IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_notifications_remind ON notifications (remind_at) WHERE remind_at IS NOT NULL;

-- Tipos de aviso ligados ou desligados em UM aparelho (spec 100). Sem linha = segue a regra geral da tela de Canais.
-- Sem chave estrangeira aqui: `mobile_devices` é criada por outro arquivo, que pode rodar depois. Quem apaga é a limpeza diária.
CREATE TABLE IF NOT EXISTS notification_device_prefs (
    device_id TEXT    NOT NULL,                              -- mobile_devices.id
    kind      TEXT    NOT NULL,                              -- catálogo em notifications/kinds.py
    enabled   BOOLEAN NOT NULL,
    PRIMARY KEY (device_id, kind)
);
-- "Só no aparelho em uso" (spec 103): o push do celular espera aqui. Sem resposta até `held_until`, ele sai.
-- `held_push` tem o que o push levaria, sem o token dos botões, que é assinado de novo na hora.
ALTER TABLE notifications ADD COLUMN IF NOT EXISTS held_until TIMESTAMPTZ;
ALTER TABLE notifications ADD COLUMN IF NOT EXISTS held_push JSONB;
