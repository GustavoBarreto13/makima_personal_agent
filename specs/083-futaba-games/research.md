# Research: Futaba — Agente Tracker de Games

Cada decisão técnica documentada com escolha, justificativa e alternativas descartadas. Nenhum `NEEDS CLARIFICATION` em aberto.

---

## R1. Direção de arte Persona 5 (`phantom`) e cor de acento no Design System v3

- **Decisão**: Criar o estilo de arte `src/design/art/phantom.css` (`data-ds-art="phantom"`) utilizando **exclusivamente custom properties `--ds-*`** (sem regras de layout nem cores `#hex`/`oklch(número)` literais, cumprindo 100% do `webapp/frontend/scripts/lib/design-audit.mjs`):
  - Adicionar `font.phantom` em `src/design/tokens.json` (stack display geométrica/condensada pesada, ex.: `'Archivo Black', 'Syne', 'Impact', system-ui, sans-serif`) compilada para `--ds-font-phantom` via `npm run tokens`.
  - Em `art/phantom.css`: sobrescrever `--ds-hero-font: var(--ds-font-phantom)`, `--ds-font-title: var(--ds-font-phantom)`, `--ds-hero-weight: 900`, `--ds-hero-min: 320px`, reduzir os raios (`--ds-r-xs: 2px`, `--ds-r-sm: 4px`, `--ds-r-md: 6px`, `--ds-r-lg: 10px`, `--ds-r-pill: 4px`) para dar o corte angular de HUD sem quebrar `AppShell`, e compor `--ds-texture` diagonal (`repeating-linear-gradient(-14deg, color-mix(in oklab, var(--ds-accent) 6%, transparent) 0 2px, transparent 2px 14px)`) e `--ds-hero-bg` de alto contraste sobre `var(--ds-accent)` e `var(--ds-paper)`.
  - Montar **3 direções no Laboratório (`/design`)** ao lado do retrato `/futaba.png` (cabelo laranja, fones vermelho/preto, parka verde-oliva) antes de travar a cor definitiva em `agents.json`:
    1. **Variante A (Recomendada — Verde-neon *Necronomicon/Oracle*)**: `hue: 142, chroma: 0.19` (matiz livre entre os 12 agentes existentes em `agents.json`);
    2. **Variante B (Laranja-Futaba)**: `hue: 38, chroma: 0.18`;
    3. **Variante C (Vermelho-Phantom)**: `hue: 18, chroma: 0.21`.
  - Validar todas no tema claro e escuro com `npm run audit:design -- --contrast`.
- **Por quê**: O linter do Design System rejeita CSS com cores literais ou propriedades de layout em `src/design/art/*.css`, mas permite trocar fontes, raios e gradientes via `color-mix()`/`--ds-*`. Isso entrega a identidade forte de *Persona 5* preservando estrutura, acessibilidade WCAG AA e Liquid Glass.
- **Alternativas descartadas**: CSS customizado por fora do DS (viola `conformance.json` e o `audit:design`); skew/rotação em containers globais dentro de `art/*.css` (bloqueado pela regra `art-no-layout`).

## R2. Fonte primária de catálogo: IGDB API v4 (via Twitch OAuth `client_credentials`)

- **Decisão**: Usar a API oficial da **IGDB v4** (`https://api.igdb.com/v4/*`) autenticada via `POST https://id.twitch.tv/oauth2/token` (`grant_type=client_credentials`, `TWITCH_CLIENT_ID` + `TWITCH_CLIENT_SECRET`), com token cacheado em memória e renovação automática antes de expirar.
  - Endpoints: `/games` (nome, slug, `first_release_date`, `summary`, `cover.image_id`, `artworks.image_id`, `screenshots.image_id`, `genres.name`, `platforms.name`, `game_modes.name`, `franchises.name`, `involved_companies.{company.name,developer,publisher}`, `external_games.{category,uid}` para `steam_appid`), `/search` e resolução direta por `external_games.uid` (`category = 1` = Steam).
  - Imagens: capa vertical 2:3 (`https://images.igdb.com/igdb/image/upload/t_cover_big/{image_id}.jpg`) e backdrop 16:9 (`t_1080p`).
- **Por quê**: As capas do IGDB já vêm em proporção vertical **2:3**, idêntica aos pôsteres da Akane e da Marin no `MediaCard` do DS. Além disso, o mapeamento nativo `external_games` conecta automaticamente um `steam_appid` ao registro IGDB.
- **Alternativas descartadas**: RAWG como primária (capas majoritariamente horizontais 16:9 quebram o grid de pôsteres 2:3 e têm cobertura mais fraca para franquias/empresas); Steam Storefront sozinha (não cobre exclusivos ou metadados de console Xbox).

## R3. Estimativas de duração: HowLongToBeat (HLTB) best-effort

- **Decisão**: Módulo auxiliar em `agents/futaba/metadata.py` consulta HowLongToBeat (busca por título normalizado, timeout de 5 s, retry único) para popular `hltb_id`, `hltb_main_hours`, `hltb_extra_hours` e `hltb_completionist_hours`. Se o HLTB mudar markup/endpoint ou falhar, captura a exceção, registra log de aviso e devolve `None` sem abortar `add_game`, `refresh_game_metadata` nem syncs.
- **Por quê**: HLTB não oferece API pública oficial com contrato estável, portanto precisa de isolamento rigoroso (nunca derrubar o cadastro nem os jobs). Quando disponível, viabiliza o filtro/roleta do Backlog por faixa de tempo (`< 10h`, `10–25h`, `25h+`).
- **Alternativas descartadas**: Tornar HLTB obrigatório na criação do jogo (risco alto de indisponibilidade); pedir ao usuário estimar manualmente cada jogo (atrito desnecessário).

## R4. Sync Steam Web API (`steam_sync.py`)

- **Decisão**: Usar `STEAM_API_KEY` + `STEAM_ID64` contra os endpoints oficiais:
  - `IPlayerService/GetRecentlyPlayedGames/v1` no ciclo agendado rápido (a cada 6h);
  - `IPlayerService/GetOwnedGames/v1` (`include_appinfo=1`, `include_played_free_games=1`) na carga inicial ou sync completo manual;
  - `ISteamUserStats/GetPlayerAchievements/v1` apenas para os jogos com atividade nova ou sem dados recentes de conquista.
  - **Regra anti-poluição**: jogos com `playtime_forever == 0` entram apenas com `status = 'biblioteca'` (nunca `'backlog'`), salvo se o usuário já os moveu manualmente para `'backlog'` ou `'jogando'`.
  - **Regra de delta diário**: a tabela singleton `steam_sync_state` guarda `playtime_snapshot JSONB` (`{appid: minutes}`). Ao detectar `delta = new_min - prev_min >= 5`, grava/incrementa um `play_log` do dia local (`America/Sao_Paulo`, `source = 'steam_sync'`), atualiza `games.steam_minutes = new_min` e promove `biblioteca|backlog -> jogando`.
- **Por quê**: Reaproveita a mesma disciplina aprendida na spec 050 da Akane e 053 da Marin — contadores e histórico consistentes, sem fabricar sessões retroativas para 200 jogos parados na conta.
- **Alternativas descartadas**: Importar biblioteca inteira para o Backlog (destrói a curadoria); scraper HTML de perfil (frágil e desnecessário existindo Web API oficial).

## R5. Sync Xbox Network (Console + PC Game Pass) via OAuth2 Microsoft (`xbox_auth.py` + `xbox_sync.py`)

- **Decisão**: Seguir 1:1 o modelo de OAuth2 da Marin (`agents/marin/mal_auth.py` + `mal_sync_state`):
  - Credenciais de app pessoal Microsoft (`XBOX_CLIENT_ID`, `XBOX_CLIENT_SECRET`, redirect URI local para bootstrap).
  - Bootstrap interativo one-time via `python -m scripts.authorize_xbox`, gravando `access_token`, `refresh_token`, `user_hash` (`uhs`), `xuid`, `expires_at` e `last_sync_at` **exclusivamente** na tabela singleton `xbox_sync_state` (`CHECK (id = 1)`, nunca em `.env`).
  - Renovação automática do OAuth2 + troca por XBL User Token e XSTS Token (`https://xsts.auth.xboxlive.com/xsts/authorize`) em `xbox_auth.py`.
  - Coleta de dados:
    1. `TitleHub` (`https://titlehub.xboxlive.com/users/xuid({xuid})/titles/titlehistory/decoration/achievement,image,scid`): filtra estritamente `item["type"] == "Game"` (descartando Netflix, YouTube, Edge, Spotify etc.), obtendo `titleId`, `serviceConfigId` (`scid`), `name`, `lastTimePlayed`, `devices` (`XboxSeries`, `XboxOne`, `PC` → mapeado para `xbox` ou `pc_gamepass`) e resumo de conquistas + **Gamerscore** (`currentAchievements`, `totalAchievements`, `currentGamerscore`, `maxGamerscore`).
    2. `UserStats` (`https://userstats.xboxlive.com/batch`): consulta `MinutesPlayed` por `scid` para os jogos recentes/ativos. Quando ausente (jogos legados de Xbox 360), mantém `xbox_minutes` intacto e ainda atualiza conquistas, Gamerscore e `last_played_date`.
- **Por quê**: Cobre **console Xbox e PC Game Pass** em uma única integração, sem custo, sem limite artificial de terceiros e seguindo o padrão de segurança já auditado do repositório (tokens no Postgres). Além disso, usa `requests` já presente em `requirements.txt`, evitando dependências pesadas/async incompatíveis com o stack síncrono (`psycopg2`).
- **Alternativas descartadas**: OpenXBL (`xbl.io`) como caminho principal (depende de serviço terceiro e limite de 150 req/h no tier grátis); `xbox-webapi` async com `httpx` acoplado (exigiria ponte asyncio dentro de tools síncronas e dependência extra desnecessária).

## R6. Resolução de identidade multi-plataforma e Horas Híbridas

- **Decisão**: Função única `_resolve_game_identity(cur, igdb_id=None, steam_appid=None, xbox_title_id=None, title=None, release_year=None)` executada antes de qualquer `INSERT` em `games` (manual, IGDB, Steam, Xbox ou CSV):
  1. `igdb_id` exato;
  2. `steam_appid` exato;
  3. `xbox_title_id` exato;
  4. `normalizado` + `release_year` (quando ambos informados);
  5. `normalizado` exato (fallback único se houver exatamente 1 candidato vivo).
  - Ao encontrar, anexa os IDs externos que estavam `NULL` no registro existente (**fusão**), evitando duplicatas entre Steam e Xbox.
  - Tempo de jogo é armazenado por origem: `steam_minutes`, `xbox_minutes` e `manual_minutes`. Total derivado = `GREATEST(steam_minutes + xbox_minutes, manual_minutes)`. Se o usuário já tinha logado 40h manualmente antes de conectar a Steam (que também marca 40h), o maior valor (`40h`) prevalece sem dobrar para 80h; se jogou 30h na Steam + 20h no Xbox, a soma dá 50h.
- **Por quê**: Resolve naturalmente quem alterna entre Game Pass e Steam ou registra sessões manuais em paralelo ao sync.
- **Alternativas descartadas**: Um registro separado por plataforma (fragmentaria notas, estatísticas e listas); uma coluna única `total_minutes` sobrescrita pelo sync (apagaria horas manuais ou de outra loja).

## R7. Status enxutos + selo `100% / 1000G` ortogonal

- **Decisão**: `games.status` aceita apenas 8 valores fechados: `jogando`, `backlog`, `zerado`, `continuo`, `pausado`, `abandonado`, `wishlist`, `biblioteca`. Completar todas as conquistas/troféus vive em `completed_100 BOOLEAN DEFAULT FALSE` + `date_completed_100 DATE`.
  - Syncs automáticos ativam `completed_100 = TRUE` quando `achievements_unlocked == achievements_total > 0` (preenchendo `date_completed_100` se vazio), sem mudar um jogo `continuo` para `zerado`.
- **Por quê**: Mantém a organização enxuta sem duplicar status ("Zerado" vs "Platinado" vs "Contínuo 100%").

## R8. Múltiplas Runs / New Game+ (modelo `rewatch` da Marin)

- **Decisão**: Replicar exatamente a semântica validada da Marin (`agents/marin/AGENTS.md` § Rewatching):
  - `games`: `is_replaying BOOLEAN`, `replay_count INT`, `current_cycle INT DEFAULT 1`, `replay_dates DATE[]`.
  - `play_logs`: `cycle INT DEFAULT 1`, `is_replay BOOLEAN DEFAULT FALSE`.
  - `game_runs`: tabela leve `(game_id, cycle)` para guardar rótulo opcional da run (ex.: `"Run 2 — NG+ Fé/Arcano"`), dificuldade/build e `started_at`/`finished_at`.
  - Iniciar nova Run em jogo `zerado` mantém `status = 'zerado'`, preserva `date_finished` original e incrementa `current_cycle`.
- **Por quê**: Permite acompanhar rejogo de RPGs/Soulslikes sem perder o registro histórico de quando o jogo foi zerado pela primeira vez.

## R9. Escala de notas `0.5–5.0` (meia estrela)

- **Decisão**: `rating NUMERIC(2,1) CHECK (rating IS NULL OR (rating >= 0.5 AND rating <= 5.0))`, passo `0.5` (igual à Akane e ao Backloggd). Não há sincronização de nota com loja externa (nem Steam nem Xbox possuem nota pessoal 0–10), logo não é necessária conversão como na Marin.
- **Por quê**: Compatibilidade direta com `Stars` e `RateInput` do Design System.

## R10. Custo por Hora (`R$/h`) e Game Pass

- **Decisão**: Armazenar `price_paid NUMERIC(10,2)` opcional e `via_gamepass BOOLEAN DEFAULT FALSE` na própria tabela `games` (sem acoplar transação na Nami nesta entrega, mantendo o Princípio V — Minimal Footprint). Cálculo puro em `models_pure.py`: se `price_paid > 0` e `total_minutes >= 60`, retorna `round(price_paid / (total_minutes / 60), 2)`.
- **Por quê**: Entrega a métrica desejada no detalhe e no Rewind sem criar dependência síncrona nem risco transacional com o domínio financeiro.

## R11. Ponte bidirecional com o Caderno da Kurisu (`notes_bridge.py`)

- **Decisão**: Registrar `("futaba", "game")` em `agents/kurisu/notes/entities.py`, criando notas em `Jogos/<Título>.md`:
  - `## Resenha` ↔ `games.review`
  - `## Anotações` ↔ `games.notes` (builds, códigos, rotas, dicas)
  - `## Sessões` ↔ `play_logs.notes` (usando `agents/kurisu/notes/session_sync.py`, com rótulo `### <AAAA-MM-DD> · <plataforma> · <XhYY>[ · Run N][ · com @[Nome](komi:id)]`).
  - Syncs automáticos (`source IN ('steam_sync', 'xbox_sync')`) sem texto **não** disparam criação de nota vazia no Caderno.
- **Por quê**: Mesmo contrato já provado em Frieren, Akane, Marin e Mai (spec 080).

## R12. Pontes com Komi, Kaguya Calendar Hub + Google Calendar e Fuso Horário UTC-3

- **Decisão**:
  - **Komi**: usar `agents/komi/integration.py` (`link_people` / `sync_people`) com `entity_type` `'game_play_log'` (sessões co-op) e `'game'` (quem recomendou/emprestou) + `agents/futaba/komi_provider.py` descoberto automaticamente.
  - **Calendar Hub + GCal**: `agents/futaba/calendar_provider.py` registrado em `agents/kaguya/calendar_hub.py` como fonte `"futaba"` e em `agents/kaguya/gcal.py::MIRRORED_SOURCES` como `"Futaba — Games"`, emitindo eventos all-day até `_MAX_EVENTS_PER_SOURCE = 500` para sessões, conclusões/`100%` e datas de lançamento futuras de `wishlist` (`_touch_calendar()` chamando `gcal_mirror.mark_dirty("futaba")`).
  - **Fuso horário**: 100% das datas derivadas no backend usam `(NOW() AT TIME ZONE 'America/Sao_Paulo')::date` e `col AT TIME ZONE 'America/Sao_Paulo'`; no frontend, sempre `todayISO()` do DS (nunca `toISOString().slice(0,10)` nem `new Date('YYYY-MM-DD')`).
