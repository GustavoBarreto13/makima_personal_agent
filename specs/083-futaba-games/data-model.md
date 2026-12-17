# Data Model: Futaba — Agente Tracker de Games

Convenções do repositório:
- PKs `TEXT` (UUID `str(uuid.uuid4())` em Python);
- Timestamps `TIMESTAMPTZ` (conversão local sempre via `AT TIME ZONE 'America/Sao_Paulo'`);
- Schema idempotente em `agents/futaba/schema_pg.sql` + `agents/futaba/schema.py::ensure_schema()` sob advisory lock (padrão `agents/komi/schema.py` / `agents/kurisu/notes/schema.py`, chave de lock numérica própria).

---

## Diagrama de Entidades

```mermaid
erDiagram
    games ||--o{ play_logs : "registra sessoes"
    games ||--o{ game_runs : "descreve ciclos NG+"
    games ||--o{ game_vault_items : "guarda builds e guias"
    games ||--o{ game_list_items : "pertence a"
    game_lists ||--o{ game_list_items : "agrupa"
    games ||--o| game_favorites : "vitrine top 4"
```

---

## 1. Tabela `games` (Catálogo Unificado)

| Coluna | Tipo | Restrições / Default | Descrição |
|---|---|---|---|
| `id` | `TEXT` | `PRIMARY KEY` | UUID do jogo |
| `igdb_id` | `INTEGER` | `NULL` (UNIQUE parcial) | ID canônico na IGDB |
| `steam_appid` | `INTEGER` | `NULL` (UNIQUE parcial) | AppID na Steam |
| `xbox_title_id` | `TEXT` | `NULL` (UNIQUE parcial) | TitleID na Xbox Live |
| `xbox_scid` | `TEXT` | `NULL` | Service Config ID (para `UserStats` `MinutesPlayed`) |
| `hltb_id` | `INTEGER` | `NULL` | ID no HowLongToBeat |
| `title` | `TEXT` | `NOT NULL` | Título de exibição |
| `normalizado` | `TEXT` | `NOT NULL` | Lowercase sem acentos/pontuação (fuzzy match) |
| `release_date` | `DATE` | `NULL` | Data prevista ou oficial de lançamento |
| `release_year` | `INTEGER` | `NULL` | Ano de lançamento |
| `developers` | `TEXT[]` | `NOT NULL DEFAULT '{}'` | Estúdios desenvolvedores |
| `publishers` | `TEXT[]` | `NOT NULL DEFAULT '{}'` | Publicadoras |
| `franchise` | `TEXT` | `NULL` | Franquia / série |
| `genres` | `TEXT[]` | `NOT NULL DEFAULT '{}'` | Gêneros |
| `platforms_available` | `TEXT[]` | `NOT NULL DEFAULT '{}'` | Plataformas suportadas pelo título |
| `game_modes` | `TEXT[]` | `NOT NULL DEFAULT '{}'` | Single-player, Co-op, Multiplayer etc. |
| `cover_url` | `TEXT` | `NULL` | Capa vertical 2:3 (`t_cover_big`) |
| `backdrop_url` | `TEXT` | `NULL` | Artwork/screenshot 1080p |
| `overview` | `TEXT` | `NULL` | Sinopse |
| `hltb_main_hours` | `NUMERIC(6,1)` | `NULL` | Estimativa História Principal (h) |
| `hltb_extra_hours` | `NUMERIC(6,1)` | `NULL` | Estimativa Principal + Extras (h) |
| `hltb_completionist_hours` | `NUMERIC(6,1)` | `NULL` | Estimativa 100% (h) |
| `status` | `TEXT` | `NOT NULL CHECK (...)` | `'jogando'`, `'backlog'`, `'zerado'`, `'continuo'`, `'pausado'`, `'abandonado'`, `'wishlist'`, `'biblioteca'` |
| `completed_100` | `BOOLEAN` | `NOT NULL DEFAULT FALSE` | Selo independente `100% / 1000G` |
| `date_completed_100` | `DATE` | `NULL` | Data local em que atingiu 100% |
| `platform_played` | `TEXT` | `NOT NULL DEFAULT 'pc'` | `'steam'`, `'xbox'`, `'pc_gamepass'`, `'pc'`, `'ambos'`, `'outro'` |
| `via_gamepass` | `BOOLEAN` | `NOT NULL DEFAULT FALSE` | Jogado via assinatura Game Pass |
| `price_paid` | `NUMERIC(10,2)` | `NULL CHECK (price_paid IS NULL OR price_paid >= 0)` | Valor pago opcional para cálculo de `R$/h` |
| `steam_minutes` | `INTEGER` | `NOT NULL DEFAULT 0` | Minutos acumulados vindos da Steam |
| `xbox_minutes` | `INTEGER` | `NOT NULL DEFAULT 0` | Minutos acumulados vindos da Xbox Live |
| `manual_minutes` | `INTEGER` | `NOT NULL DEFAULT 0` | Minutos acumulados de sessões manuais/CSV |
| `achievements_unlocked` | `INTEGER` | `NOT NULL DEFAULT 0` | Conquistas desbloqueadas |
| `achievements_total` | `INTEGER` | `NOT NULL DEFAULT 0` | Total de conquistas disponíveis |
| `gamerscore_unlocked` | `INTEGER` | `NOT NULL DEFAULT 0` | Gamerscore desbloqueado (Xbox) |
| `gamerscore_total` | `INTEGER` | `NOT NULL DEFAULT 0` | Gamerscore máximo do título (Xbox) |
| `rating` | `NUMERIC(2,1)` | `NULL CHECK (rating IS NULL OR (rating >= 0.5 AND rating <= 5.0))` | Nota 0.5–5.0 (passo 0.5) |
| `liked` | `BOOLEAN` | `NOT NULL DEFAULT FALSE` | Favorito (coração) |
| `tags` | `TEXT[]` | `NOT NULL DEFAULT '{}'` | Etiquetas normalizadas |
| `review` | `TEXT` | `NULL` | Resenha do jogo (espelho `## Resenha` na Kurisu) |
| `notes` | `TEXT` | `NULL` | Anotações de builds/dicas (espelho `## Anotações` na Kurisu) |
| `abandon_reason` | `TEXT` | `NULL` | Motivo opcional ao abandonar |
| `backlog_added_at` | `TIMESTAMPTZ` | `NULL` | Quando entrou no Backlog (para *Relíquia do Backlog*) |
| `date_started` | `DATE` | `NULL` | Data local da primeira sessão |
| `date_finished` | `DATE` | `NULL` | Data local da 1ª conclusão (`zerado`) |
| `date_abandoned` | `DATE` | `NULL` | Data local ao entrar em `abandonado` (limpa ao sair) |
| `last_played_date` | `DATE` | `NULL` | Data local da sessão mais recente |
| `is_replaying` | `BOOLEAN` | `NOT NULL DEFAULT FALSE` | Se está em rodada NG+ / replay ativa |
| `replay_count` | `INTEGER` | `NOT NULL DEFAULT 0` | Total de replays concluídos |
| `current_cycle` | `INTEGER` | `NOT NULL DEFAULT 1` | Ciclo/Run ativo (`>= 1`) |
| `replay_dates` | `DATE[]` | `NOT NULL DEFAULT '{}'` | Datas de conclusão dos replays |
| `source` | `TEXT` | `NOT NULL DEFAULT 'manual'` | `'manual'`, `'igdb'`, `'steam_sync'`, `'xbox_sync'`, `'csv'` |
| `deleted` | `BOOLEAN` | `NOT NULL DEFAULT FALSE` | Soft delete (syncs nunca ressuscitam) |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT NOW()` | Criação |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT NOW()` | Última alteração |

**Índices de `games`**:
- `CREATE UNIQUE INDEX idx_games_igdb ON games(igdb_id) WHERE igdb_id IS NOT NULL;`
- `CREATE UNIQUE INDEX idx_games_steam ON games(steam_appid) WHERE steam_appid IS NOT NULL;`
- `CREATE UNIQUE INDEX idx_games_xbox ON games(xbox_title_id) WHERE xbox_title_id IS NOT NULL;`
- `CREATE INDEX idx_games_status ON games(status) WHERE deleted = FALSE;`
- `CREATE INDEX idx_games_normalizado ON games(normalizado) WHERE deleted = FALSE;`

**Campo derivado em leitura (`total_minutes`)**:
`GREATEST(steam_minutes + xbox_minutes, manual_minutes)` — nunca armazenado como fonte primária, calculado via helper puro e SQL.

---

## 2. Tabela `play_logs` (Diário de Sessões)

| Coluna | Tipo | Restrições / Default | Descrição |
|---|---|---|---|
| `id` | `TEXT` | `PRIMARY KEY` | UUID da sessão |
| `game_id` | `TEXT` | `NOT NULL REFERENCES games(id)` | FK para `games` |
| `game_title` | `TEXT` | `NOT NULL` | Título desnormalizado |
| `played_date` | `DATE` | `NOT NULL` | Data local (`America/Sao_Paulo`) |
| `duration_minutes` | `INTEGER` | `NOT NULL DEFAULT 0 CHECK (duration_minutes >= 0)` | Duração da sessão em minutos |
| `platform` | `TEXT` | `NOT NULL DEFAULT 'pc'` | Plataforma da sessão (`steam`, `xbox`, `pc_gamepass`, `pc`, `outro`) |
| `cycle` | `INTEGER` | `NOT NULL DEFAULT 1` | Número da Run à qual pertence |
| `is_replay` | `BOOLEAN` | `NOT NULL DEFAULT FALSE` | `TRUE` quando `cycle > 1` |
| `milestone` | `TEXT` | `NULL CHECK (milestone IS NULL OR milestone IN ('started','beaten','100_percent','abandoned'))` | Marco alcançado nesta sessão |
| `rating` | `NUMERIC(2,1)` | `NULL CHECK (rating IS NULL OR (rating >= 0.5 AND rating <= 5.0))` | Nota da sessão (opcional) |
| `notes` | `TEXT` | `NULL` | Observações da sessão (espelho `### data` na Kurisu) |
| `source` | `TEXT` | `NOT NULL DEFAULT 'manual'` | `'manual'`, `'steam_sync'`, `'xbox_sync'`, `'csv'` |
| `deleted` | `BOOLEAN` | `NOT NULL DEFAULT FALSE` | Soft delete para suportar Desfazer |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT NOW()` | Instante de registro |

**Índices de `play_logs`**:
- `CREATE INDEX idx_play_logs_game_cycle ON play_logs(game_id, cycle) WHERE deleted = FALSE;`
- `CREATE INDEX idx_play_logs_date ON play_logs(played_date DESC, created_at DESC) WHERE deleted = FALSE;`
- `CREATE UNIQUE INDEX idx_play_logs_sync_day ON play_logs(game_id, played_date, source) WHERE source IN ('steam_sync', 'xbox_sync') AND deleted = FALSE;` *(permite acumular deltas do mesmo dia dentro de uma única entrada diária por plataforma sem duplicar linhas a cada 6h).*

---

## 3. Tabela `game_runs` (Descritor de Runs / New Game+)

| Coluna | Tipo | Restrições / Default |
|---|---|---|
| `game_id` | `TEXT` | `NOT NULL REFERENCES games(id) ON DELETE CASCADE` |
| `cycle` | `INTEGER` | `NOT NULL CHECK (cycle >= 1)` |
| `label` | `TEXT` | `NOT NULL` (ex.: `"Run 1"`, `"Run 2 — NG+ Difícil"`) |
| `build_notes` | `TEXT` | `NULL` |
| `started_at` | `DATE` | `NULL` |
| `finished_at` | `DATE` | `NULL` |
| **PK** | | `PRIMARY KEY (game_id, cycle)` |

---

## 4. Tabela `game_vault_items` (Cofre de Builds, Guias e Wikis)

| Coluna | Tipo | Restrições / Default |
|---|---|---|
| `id` | `TEXT` | `PRIMARY KEY` |
| `game_id` | `TEXT` | `NOT NULL REFERENCES games(id) ON DELETE CASCADE` |
| `kind` | `TEXT` | `NOT NULL CHECK (kind IN ('build','guia','wiki','video','mod','outro'))` |
| `title` | `TEXT` | `NOT NULL` |
| `url` | `TEXT` | `NOT NULL` |
| `notes` | `TEXT` | `NULL` |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT NOW()` |

---

## 5. Tabelas `game_lists`, `game_list_items` e `game_favorites`

Idênticas ao contrato de Akane/Marin:
- `game_lists(id UUID PRIMARY KEY DEFAULT gen_random_uuid(), name TEXT NOT NULL, description TEXT, accent TEXT, ranked BOOLEAN NOT NULL DEFAULT FALSE, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW())`
- `game_list_items(game_id TEXT NOT NULL REFERENCES games(id) ON DELETE CASCADE, list_id UUID NOT NULL REFERENCES game_lists(id) ON DELETE CASCADE, position INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (game_id, list_id))`
- `game_favorites(game_id TEXT PRIMARY KEY REFERENCES games(id) ON DELETE CASCADE, position INTEGER NOT NULL CHECK (position BETWEEN 1 AND 4))`

---

## 6. Tabelas Singleton de Sincronização (`xbox_sync_state` e `steam_sync_state`)

### `xbox_sync_state`
| Coluna | Tipo | Restrições / Default |
|---|---|---|
| `id` | `INTEGER` | `PRIMARY KEY DEFAULT 1 CHECK (id = 1)` |
| `xuid` | `TEXT` | `NULL` |
| `gamertag` | `TEXT` | `NULL` |
| `access_token` | `TEXT` | `NULL` |
| `refresh_token` | `TEXT` | `NULL` |
| `uhs` | `TEXT` | `NULL` |
| `xsts_token` | `TEXT` | `NULL` |
| `expires_at` | `TIMESTAMPTZ` | `NULL` |
| `last_sync_at` | `TIMESTAMPTZ` | `NULL` |
| `last_error` | `TEXT` | `NULL` |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT NOW()` |

*(Tokens NUNCA vão para `.env` — vivem exclusivamente nesta tabela.)*

### `steam_sync_state`
| Coluna | Tipo | Restrições / Default |
|---|---|---|
| `id` | `INTEGER` | `PRIMARY KEY DEFAULT 1 CHECK (id = 1)` |
| `steam_id64` | `TEXT` | `NULL` |
| `playtime_snapshot` | `JSONB` | `NOT NULL DEFAULT '{}'::jsonb` (`{"<appid>": <minutes>}`) |
| `last_sync_at` | `TIMESTAMPTZ` | `NULL` |
| `last_error` | `TEXT` | `NULL` |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT NOW()` |

---

## 7. Vínculos Cross-Agent (sem criar tabelas extras)

- **Komi (`person_links`)**:
  - `entity_type = 'game_play_log'`, `entity_id = play_logs.id` → acompanhantes / parceiros de co-op na sessão;
  - `entity_type = 'game'`, `entity_id = games.id` → quem recomendou / emprestou o jogo.
- **Kurisu (`kurisu_note_entities`)**:
  - `agent = 'futaba'`, `entity_type = 'game'`, `entity_id = games.id` → nota canônica em `Jogos/<Título>.md`.
