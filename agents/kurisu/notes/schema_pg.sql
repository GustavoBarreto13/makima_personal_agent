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

-- ── fatia 2: links, backlinks, referências e o título que conduz o arquivo ────────────────────────────────────
-- link_key: nome do arquivo sem .md, NFC e minúsculo (acento mantido) — a chave que [[Nota]] procura.
ALTER TABLE kurisu_notes ADD COLUMN IF NOT EXISTS link_key     TEXT    NOT NULL DEFAULT '';
-- follow_title: o nome do arquivo acompanha o "# Título" (liga ao criar pela web; desliga se o nome foi escolhido à mão).
ALTER TABLE kurisu_notes ADD COLUMN IF NOT EXISTS follow_title BOOLEAN NOT NULL DEFAULT FALSE;
-- has_people: o texto tem @[Nome](komi:id); evita chamar a Komi a cada salvamento de quem nunca citou ninguém.
ALTER TABLE kurisu_notes ADD COLUMN IF NOT EXISTS has_people   BOOLEAN NOT NULL DEFAULT FALSE;
CREATE INDEX IF NOT EXISTS idx_kurisu_notes_link_key ON kurisu_notes (link_key) WHERE deleted_at IS NULL;

-- [[links]] e ![[embeds]] extraídos do texto a cada salvamento (nunca editados à mão).
-- target_id NULL = a nota ainda não existe (link pendente, resolvido quando ela for criada).
CREATE TABLE IF NOT EXISTS kurisu_note_links (
    source_id    TEXT NOT NULL REFERENCES kurisu_notes(id) ON DELETE CASCADE,
    target_id    TEXT REFERENCES kurisu_notes(id) ON DELETE SET NULL,
    target_text  TEXT NOT NULL,                                 -- como foi escrito (sem #título nem |apelido)
    link_key     TEXT NOT NULL,                                 -- link_key do alvo
    kind         TEXT NOT NULL DEFAULT 'wikilink' CHECK (kind IN ('wikilink', 'embed')),
    heading      TEXT NOT NULL DEFAULT '',                      -- '' = sem #título (fora do NULL para caber na chave)
    context      TEXT NOT NULL DEFAULT '',                      -- a linha em volta, para o painel de backlinks
    PRIMARY KEY (source_id, target_text, kind, heading)
);
CREATE INDEX IF NOT EXISTS idx_kurisu_note_links_target ON kurisu_note_links (target_id) WHERE target_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_kurisu_note_links_key    ON kurisu_note_links (link_key) WHERE target_id IS NULL;

-- [Rótulo](agente:tipo:id) extraídos do texto (mesmo padrão de journal_refs).
CREATE TABLE IF NOT EXISTS kurisu_note_refs (
    note_id      TEXT NOT NULL REFERENCES kurisu_notes(id) ON DELETE CASCADE,
    agent        TEXT NOT NULL,
    entity_type  TEXT NOT NULL,
    entity_id    TEXT NOT NULL,
    label        TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (note_id, agent, entity_type, entity_id)
);
CREATE INDEX IF NOT EXISTS idx_kurisu_note_refs_entity ON kurisu_note_refs (agent, entity_type, entity_id);

-- Versão do schema do Caderno: a subida 1 → 2 reindexa as notas existentes (links, refs, pessoas), uma vez.
CREATE TABLE IF NOT EXISTS kurisu_meta (
    key    TEXT PRIMARY KEY,
    value  TEXT NOT NULL
);

-- ── fatia 3: notas ligadas a itens dos agentes (livro, filme, anime, série, pessoa) ───────────────────────────
-- Uma nota por item (UNIQUE agent+tipo+id) e uma nota pertence a no máximo um item (UNIQUE note_id). O texto da
-- resenha/sessões/marcações vive na nota; o campo do agente é espelho sincronizado (agents/kurisu/notes/entities.py).
-- Item apagado no agente: a ligação sai, a nota fica.
CREATE TABLE IF NOT EXISTS kurisu_note_entities (
    note_id      TEXT        NOT NULL UNIQUE REFERENCES kurisu_notes(id) ON DELETE CASCADE,
    agent        TEXT        NOT NULL CHECK (agent IN ('frieren', 'akane', 'marin', 'mai', 'komi', 'futaba')),
    entity_type  TEXT        NOT NULL CHECK (entity_type IN ('book', 'movie', 'anime', 'series', 'person', 'game')),
    entity_id    TEXT        NOT NULL,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (agent, entity_type, entity_id)
);

-- Resultado das últimas sincronizações por nota (a faixa do item mostra "não foi possível atualizar a Frieren").
-- Guarda só as 10 mais recentes de cada nota.
CREATE TABLE IF NOT EXISTS kurisu_entity_sync_log (
    id          BIGSERIAL   PRIMARY KEY,
    note_id     TEXT        NOT NULL REFERENCES kurisu_notes(id) ON DELETE CASCADE,
    agent       TEXT        NOT NULL,
    entity_id   TEXT        NOT NULL,
    direction   TEXT        NOT NULL CHECK (direction IN ('note_to_agent', 'agent_to_note')),
    ok          BOOLEAN     NOT NULL,
    message     TEXT        NOT NULL DEFAULT '',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_kurisu_entity_sync_log_note ON kurisu_entity_sync_log (note_id, id DESC);

-- ── fatia 4: anexos (imagem e PDF no GCS, citados no texto por ![[anexos/…]]) ──────────────────────────────────
CREATE TABLE IF NOT EXISTS kurisu_attachments (
    id          TEXT        PRIMARY KEY,
    path        TEXT        NOT NULL,                           -- 'anexos/<nome>' — como o texto e o vault enxergam o arquivo
    gcs_key     TEXT        NOT NULL,                           -- objeto no bucket: caderno/anexos/<sha[:2]>/<sha>.<ext>
    mime        TEXT        NOT NULL,                           -- detectado pelos bytes, não pelo cliente
    size        INTEGER     NOT NULL,
    sha256      TEXT        NOT NULL,                           -- dedup: o mesmo conteúdo reaproveita a linha e o objeto
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
-- Enviado como assunto de saúde: fica só na Makima, fora do espelho Git.
ALTER TABLE kurisu_attachments ADD COLUMN IF NOT EXISTS private BOOLEAN NOT NULL DEFAULT FALSE;
CREATE UNIQUE INDEX IF NOT EXISTS uq_kurisu_attachments_sha  ON kurisu_attachments (sha256);
CREATE UNIQUE INDEX IF NOT EXISTS uq_kurisu_attachments_path ON kurisu_attachments (lower(path));

-- ── fatia 5: espelho Git (arquivos .md num repositório GitHub, nos dois sentidos) ───────────────────────────────
-- git_blob_sha = sha do arquivo no repositório no último sync (também é como se busca o texto-base do merge em 3 vias);
-- git_synced_hash = content_hash da nota naquele momento; git_path = caminho que a nota tinha (detecta renomear/mover).
ALTER TABLE kurisu_notes ADD COLUMN IF NOT EXISTS git_blob_sha    TEXT;
ALTER TABLE kurisu_notes ADD COLUMN IF NOT EXISTS git_synced_hash TEXT;
ALTER TABLE kurisu_notes ADD COLUMN IF NOT EXISTS git_path        TEXT;

-- Linha única. `enabled` só vira TRUE quando o dono conecta (nada é enviado nem importado antes disso).
CREATE TABLE IF NOT EXISTS kurisu_git_state (
    id              SMALLINT    PRIMARY KEY CHECK (id = 1),
    enabled         BOOLEAN     NOT NULL DEFAULT FALSE,
    last_commit_sha TEXT,
    synced_at       TIMESTAMPTZ,
    last_error      TEXT,
    last_error_at   TIMESTAMPTZ,
    running_since   TIMESTAMPTZ,                                -- trava mole: um ciclo por vez (vence em 10 min)
    last_stats      JSONB       NOT NULL DEFAULT '{}'::jsonb    -- do último ciclo: importadas, atualizadas, enviadas, conflitos…
);
-- Últimos ciclos (mais novo primeiro): `[{at, status: ok|error, summary{contagens}|message}]` — a aba "Atividade" da tela de sincronização.
ALTER TABLE kurisu_git_state ADD COLUMN IF NOT EXISTS history JSONB NOT NULL DEFAULT '[]'::jsonb;
-- Envio em andamento, anotado antes de a branch avançar: `{commit, notes: [[id, sha, hash, caminho]]}`. Se o ciclo cair no meio, o
-- próximo confere se o commit entrou e grava o estado das notas; NULL = nenhum envio pela metade.
ALTER TABLE kurisu_git_state ADD COLUMN IF NOT EXISTS pending JSONB;
INSERT INTO kurisu_git_state (id) VALUES (1) ON CONFLICT (id) DO NOTHING;

-- Mesclas feitas pela IA quando Caderno e Obsidian mudaram o mesmo trecho (fatia 5c). Guarda as DUAS versões originais
-- para o dono restaurar uma delas; some sozinha com a nota e é podada depois de 60 dias. `restored` = lado escolhido.
CREATE TABLE IF NOT EXISTS kurisu_merges (
    id          BIGSERIAL   PRIMARY KEY,
    note_id     TEXT        NOT NULL REFERENCES kurisu_notes(id) ON DELETE CASCADE,
    path        TEXT        NOT NULL,                            -- caminho da nota no momento da mescla
    ours        TEXT        NOT NULL,                            -- versão do Caderno
    theirs      TEXT        NOT NULL,                            -- versão do Obsidian (repositório)
    merged      TEXT        NOT NULL,                            -- o que a IA devolveu e foi aplicado
    restored    TEXT        CHECK (restored IN ('ours', 'theirs')),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_kurisu_merges_created ON kurisu_merges (created_at DESC);

-- ── fatia 7a: ordem manual de pastas e tags + espaço Trabalho/Pessoal por pasta ─────────────────────────────────
-- Preferência presa ao CAMINHO: não cria a pasta (pasta que sumiu, por exemplo no Obsidian, não reaparece) e a linha
-- órfã é ignorada. `position` vale entre irmãs (menor primeiro; sem posição vem depois, em ordem alfabética).
-- `space` NULL = herda da pasta-mãe; a raiz sem nada é "personal". A nota herda o espaço da pasta (sem coluna em kurisu_notes).
CREATE TABLE IF NOT EXISTS kurisu_folder_prefs (
    path      TEXT PRIMARY KEY,
    position  INTEGER,
    space     TEXT CHECK (space IN ('personal', 'work'))
);

CREATE TABLE IF NOT EXISTS kurisu_tag_prefs (
    tag       TEXT PRIMARY KEY,
    position  INTEGER NOT NULL
);

-- Palavras escritas por dia (contador e meta do dia do Caderno, schema v11). Uma linha por nota × dia local
-- (America/Sao_Paulo): `start_words` é a contagem antes da PRIMEIRA gravação do dia e `end_words` a da última.
-- "Hoje" = soma de max(0, end_words - start_words). Só gravações da pessoa (web, Hermes, IA aceita); o espelho Git
-- e as pontes dos agentes não contam, como nas estatísticas.
CREATE TABLE IF NOT EXISTS kurisu_word_log (
    note_id      TEXT        NOT NULL REFERENCES kurisu_notes(id) ON DELETE CASCADE,
    day          DATE        NOT NULL,
    start_words  INTEGER     NOT NULL,
    end_words    INTEGER     NOT NULL,
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (note_id, day)
);
CREATE INDEX IF NOT EXISTS idx_kurisu_word_log_day ON kurisu_word_log (day);

-- ── Desfazer da organização (spec 090, schema v13) ─────────────────────────────────────────────────────────────
-- Uma linha por ação feita na tela (mover, renomear, lixeira, pasta, ordem, espaço, fixar, linkar, sugestão da IA…).
-- `changes` guarda só o que mudou, com o valor de ANTES e o de DEPOIS: o de depois serve para perceber que alguém mexeu
-- no meio (nada é sobrescrito) e o de antes é a volta. Desfazer cria outra linha com `redo = TRUE`, que é o Refazer.
-- Vale 30 dias. Texto de nota nunca fica aqui (a lista de ações não pode carregar conteúdo).
CREATE TABLE IF NOT EXISTS kurisu_undo (
    id          BIGSERIAL   PRIMARY KEY,
    kind        TEXT        NOT NULL,                            -- 'note_move', 'folder_trash', 'tree_order'…
    label       TEXT        NOT NULL,                            -- frase para a tela: 'Mover “Limites” para Livros'
    keys        TEXT[]      NOT NULL DEFAULT '{}',               -- o que a ação tocou: 'note:<id>', 'folder:<caminho>', 'tag:<tag>'
    changes     JSONB       NOT NULL,
    redo        BOOLEAN     NOT NULL DEFAULT FALSE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    undone_at   TIMESTAMPTZ,                                     -- já desfeita (repetir o pedido não faz nada)
    redo_id     BIGINT                                           -- a linha que refaz esta
);
CREATE INDEX IF NOT EXISTS idx_kurisu_undo_abertas ON kurisu_undo (id DESC) WHERE undone_at IS NULL;

-- Texto que a ação deixou na nota, só nas ações que escrevem texto (linkar, sugestão da IA, restaurar versão): é a base
-- para tirar da nota apenas o que a ação pôs, preservando o que foi escrito depois. Some com a nota (excluir de vez).
CREATE TABLE IF NOT EXISTS kurisu_undo_texts (
    undo_id     BIGINT      NOT NULL REFERENCES kurisu_undo(id) ON DELETE CASCADE,
    note_id     TEXT        NOT NULL REFERENCES kurisu_notes(id) ON DELETE CASCADE,
    version_id  TEXT        NOT NULL,                            -- kurisu_note_versions: o texto de antes
    after_text  TEXT        NOT NULL,
    PRIMARY KEY (undo_id, note_id)
);
