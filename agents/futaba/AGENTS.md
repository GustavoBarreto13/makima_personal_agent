# Futaba — Agente Tracker de Games

Agente especialista do ecossistema Makima para gerenciamento de catálogo de jogos, diário de sessões, múltiplas Runs (NG+), Cofre de builds/guias, cálculo de `R$/h`, Roleta de Backlog, sincronização automática com Steam e Xbox Network, estatísticas (`StatsPayload`) e pontes cross-agent.

## Estrutura do Pacote

- `schema_pg.sql` / `schema.py`: 11 tabelas PostgreSQL idempotentes com `ensure_schema()` sob advisory lock (`830_001`).
- `models_pure.py`: Motor puro (sem banco/rede) — normalização, `total_minutes` híbrido (`GREATEST(steam + xbox, manual)`), `R$/h`, validação de nota (`0.5–5.0` passo `0.5`), transições de status/`100%`, datas em `America/Sao_Paulo` e roleta do Backlog.
- `metadata.py`: Cliente IGDB v4 (Twitch OAuth `client_credentials` em memória) + tempo para zerar via `game_time_to_beats` do próprio IGDB (o HowLongToBeat passou a exigir desafio anti-robô; colunas seguem `hltb_*`: história=`hastily`, extras=`normally`, completo=`completely`) — (timeout 5s).
- `tools.py`: Resolução de identidade multi-loja (`_resolve_game_identity`), CRUD, status/`100%`, sessões, Runs/NG+, Cofre, listas, tags, favoritos (max 4), `get_home`, `pick_backlog_game`, `get_upcoming_releases`, `create_game_reminder`.
- `undo.py`: Desfazer do app (`with_undo`/`undo_changes`) para jogo, lista e vitrine.
- `tools_stats.py`: `build_stats_payload` (puro) + `get_stats_payload` (`StatsPayload`) + `get_game_stats` (MCP).
- `steam_sync.py`: Sync delta da Steam Web API + conquistas (`steam_sync_state`).
- `xbox_auth.py` / `xbox_sync.py`: OAuth2 Microsoft + XBL/XSTS (tokens exclusivamente em `xbox_sync_state`) + TitleHub/UserStats/Achievements.
- `notes_bridge.py`: Ponte Kurisu Caderno (`Jogos/<Título>.md`).
- `komi_provider.py`: Vínculos Komi (`game`, `game_play_log`).
- `calendar_provider.py`: Fonte `"futaba"` no Calendar Hub + espelho `"Futaba — Games"` no Google Calendar.
- `toolset.py` / `agent.py`: Exposição MCP (`/mcp/futaba`, sem `*args`/`**kwargs`) e agente ADK legado.

## Contratos relevantes (fechamento da 083)

- Edição da ficha: `set_game_image`/`clear_game_image`/`get_game_image` (tabela `game_images`, BYTEA, ≤2 MB, tipo pelo conteúdo) e `match_game_to_igdb` ("Trocar jogo"); `patch_game` aceita `date_started`/`date_finished` (vazio limpa).

- `patch_game` valida tudo em memória e aplica num único `UPDATE` + `sync_people` (uma transação); aceita `recommender_person_ids`/`recommender_person_names` (0 matches → erro com `resolution`, várias → desambiguar).
- `manual_minutes` é do usuário (editável) e **nunca é recalculado pela soma das sessões**: criar, editar, excluir ou restaurar sessão `manual`/`csv` soma só a diferença, na mesma transação (`_add_manual_minutes`, nunca abaixo de zero). Sessão de loja não mexe nele. `play_logs.minutes_taken` guarda quanto a exclusão tirou de verdade, para o Desfazer devolver o mesmo valor.
- Excluir link do Cofre só marca `game_vault_items.deleted`; `restore_vault_item` (`POST /api/games/vault/{id}/restore`) desfaz. Toda leitura do Cofre filtra `deleted = FALSE`.
- **Desfazer (`undo.py`)**: a rota embrulha a gravação em `with_undo`, que tira uma foto antes e outra depois e devolve `undo` (`path`, `changes` = `[antigo, novo]` só do que mudou, `mark`). O app manda `{steps: [undo, ...]}` para `POST /api/games/{id}/undo`, `/lists/{id}/undo` ou `/favorites/undo`; tudo volta em uma transação, ou 409 se o que mudou já mudou de novo. `mark` protege o conjunto status + datas + minutos + Runs + sessões, porque um depende do outro. Colunas escritas só pela sincronização ficam de fora. **Gravação nova em jogo, lista ou vitrine: embrulhe a rota e o botão aparece sozinho na tela** (`run` de `FutabaShell.tsx`). Desfazer a criação de um jogo apaga a linha de verdade, porque jogo só marcado como excluído nunca mais entra pelo sync.
- Foto trocada ou removida vai para `game_images_old` por um dia (cada troca apaga as vencidas); é de lá que o Desfazer a traz.
- `delete_game` é reversível por `restore_game`, também no MCP.
- `add_game`/`update_play_log` aceitam `*_person_names`; `list_games(limit, offset)` devolve `total`/`offset`; `reorder_list(list_id, game_ids)` é atômico.
- `build_stats_payload` segue o `StatsPayload` do DS (sem streaks nem "relíquias" por acessibilidade cognitiva); ano em andamento compara com o mesmo trecho do ano anterior.
- `calendar_provider` usa tetos por categoria (300 sessões, 100 lançamentos, 100 marcos).
- Jobs `futaba_steam_sync`/`futaba_xbox_sync`: a cada 6 h, independentes. O dia da sessão vem da loja (`models_pure.session_day`), nunca do dia em que o job rodou: a Xbox informa o começo da partida (`lastTimePlayed`) e a Steam o fim (`rtime_last_played`, só em `GetOwnedGames`), conferido com dados reais em 30/12/2026. Formato real da API Xbox **não verificado** (sem credenciais): conferido só por documentação e respostas simuladas.

## Pontes Cross-Agent

- **Kurisu**: `("futaba", "game")` em `agents/kurisu/notes/entities.py` e `anotar_no_item(agent="futaba")`.
- **Komi**: `entity_type="game"` (indicações) e `entity_type="game_play_log"` (co-op).
- **Kaguya**: `calendar_provider` no Calendar Hub/GCal e `create_game_reminder` via import tardio de `agents.kaguya.tools.create_task` (a nota vai em `description`; se a Kaguya recusar, o erro dela é devolvido).

## Checklist Operacional (Produção / VPS)

1. Variáveis de ambiente no Dokploy:
   - `TWITCH_CLIENT_ID`, `TWITCH_CLIENT_SECRET` (IGDB)
   - `STEAM_API_KEY`, `STEAM_ID64` (Steam)
   - `XBOX_CLIENT_ID`, `XBOX_CLIENT_SECRET` (Xbox OAuth2 — tokens ficam em `xbox_sync_state`, nunca em `.env`)
2. Bootstrap one-time do Xbox: rodar `python scripts/authorize_xbox.py` no ambiente com acesso ao Postgres.
3. Reiniciar `makima-hermes` após atualizar `hermes/config.yaml` e validar smoke test em `/mcp/futaba`.
