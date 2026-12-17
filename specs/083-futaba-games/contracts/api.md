# API Contract: Futaba (`/api/games/*`)

Router: `webapp/backend/routers/games.py` (fachada fina sobre `agents/futaba/tools.py` e `tools_stats.py`).  
Autenticação: todas as rotas exigem `Depends(require_user)` (401 sem sessão válida).  
Erros de regra de negócio retornam `400`/`404`/`409` conforme padronização dos routers Akane/Marin; falhas externas (IGDB/Steam/Xbox) retornam mensagem clara em pt-BR.

---

## Catálogo & Busca

| Método | Rota | Propósito | Observações |
|---|---|---|---|
| `GET` | `/api/games/home` | Bloco da tela Início | Retorna jogo em foco no Hero, lista `jogando`, `continuo`, últimos logs, próximos lançamentos da wishlist, vitrine de 4 favoritos e contadores por status |
| `GET` | `/api/games` | Lista jogos filtráveis | Query params: `status`, `platform`, `genre`, `tag`, `q`, `via_gamepass`, `completed_100`, `max_hltb_hours`, `sort` |
| `POST` | `/api/games` | Adiciona jogo ao catálogo | Body: `title?`, `igdb_id?`, `steam_appid?`, `xbox_title_id?`, `status?`, `platform_played?`, `via_gamepass?`, `price_paid?`, `rating?`, `completed_100?`, `release_date?`, `recommender_person_ids?`, `enrich_metadata?` (default `true`). Idempotente via `_resolve_game_identity` |
| `GET` | `/api/games/search` | Busca no IGDB | Query: `q`, `limit=8`. Marca cada item com `in_catalog` e `local_id` |
| `GET` | `/api/games/backlog/roulette` | Sorteador do Backlog | Query: `max_hours?` (`10`, `25`), `min_hours?`, `platform?`, `via_gamepass?`, `exclude_id?`. Devolve candidato aleatório dentre elegíveis em `status='backlog'` |
| `GET` | `/api/games/releases` | Calendário de Lançamentos | Jogos em `wishlist` (e `backlog` ainda não lançados) ordenados por `release_date ASC` com `days_until` em `America/Sao_Paulo` |
| `GET` | `/api/games/{id}` | Detalhe completo do jogo | Ficha + `total_minutes` + `cost_per_hour` + `game_runs` + `play_logs` + `vault_items` + `lists` + `recommenders` (Komi) |
| `PATCH` | `/api/games/{id}` | Edita dados pessoais ou catálogo | Campos parciais explícitos: `status`, `completed_100`, `rating`, `liked`, `platform_played`, `via_gamepass`, `price_paid`, `manual_minutes`, `abandon_reason`, `tags`, `review`, `notes`, `recommender_person_ids`, ou campos manuais de catálogo |
| `DELETE` | `/api/games/{id}` | Soft delete do jogo | Marca `deleted=TRUE`; retorna `{status, id}` para suportar Desfazer |
| `POST` | `/api/games/{id}/restore` | Restaura jogo excluído | Desfazer do soft delete |
| `POST` | `/api/games/{id}/refresh-metadata` | Rebusca dados no IGDB + HLTB | Sobrescreve só metadados de catálogo; aceita `igdb_id` opcional para trocar match errado |

## Runs / Replays (NG+)

| Método | Rota | Propósito |
|---|---|---|
| `POST` | `/api/games/{id}/runs/start` | Inicia nova Run (`current_cycle += 1`, `is_replaying = TRUE`, cria registro em `game_runs` com `label?`, `build_notes?`) |
| `DELETE` | `/api/games/{id}/runs/current` | Cancela Run ativa |
| `PATCH` | `/api/games/{id}/runs/{cycle}` | Atualiza `label` e `build_notes` de uma Run |

## Diário de Sessões (`play_logs`)

| Método | Rota | Propósito |
|---|---|---|
| `GET` | `/api/games/logs` | Lista sessões cronológicas (`game_id?`, `limit?`, `offset?`, `cycle?`) |
| `POST` | `/api/games/logs` | Registra sessão (`game_id`, `played_date?`, `duration_minutes`, `platform?`, `milestone?`, `rating?`, `notes?`, `person_ids?`, `cycle?`). Idempotente com `Idempotency-Key` |
| `PATCH` | `/api/games/logs/{log_id}` | Edita sessão e recalcula `manual_minutes`, `date_started`, `last_played_date` |
| `DELETE` | `/api/games/logs/{log_id}` | Soft delete da sessão e recálculo dos derivados |
| `POST` | `/api/games/logs/{log_id}/restore` | Desfazer da exclusão de sessão |

## Favoritos, Listas, Etiquetas e Cofre

| Método | Rota | Propósito |
|---|---|---|
| `GET` / `PUT` | `/api/games/favorites` | Lê / substitui atomicamente os até 4 favoritos (`{ids: string[]}`) |
| `GET` / `POST` | `/api/games/lists` | Lista coleções / cria coleção (`name`, `description?`, `accent?`, `ranked?`) |
| `GET` / `PATCH` / `DELETE` | `/api/games/lists/{list_id}` | Detalhe com jogos / edita / remove coleção |
| `POST` / `DELETE` | `/api/games/lists/{list_id}/items` | Adiciona (`{game_id, position?}`) ou remove (`/{game_id}`) |
| `GET` | `/api/games/tags` | Nuvem de tags normalizadas com contagem |
| `GET` / `POST` | `/api/games/{id}/vault` | Lista / adiciona item no Cofre (`kind`, `title`, `url`, `notes?`) |
| `DELETE` | `/api/games/vault/{vault_id}` | Remove item do Cofre |

## Estatísticas & Syncs

| Método | Rota | Propósito |
|---|---|---|
| `GET` | `/api/games/stats` | Query: `year=0`, `month=None` → devolve `StatsPayload` completo no contrato do Design System (`core/stats.ts`) |
| `GET` | `/api/games/sync/status` | Retorna `steam` (`configured`, `last_sync_at`, `last_error`) e `xbox` (`authorized`, `gamertag`, `last_sync_at`, `last_error`) |
| `POST` | `/api/games/sync/steam` | Dispara sync manual da Steam (query `full=false`, `include_unplayed=true`) |
| `POST` | `/api/games/sync/xbox` | Dispara sync manual da Xbox Network |
