---
description: "Tarefas da spec 083 — Futaba (Agente Tracker de Games)"
---

# Tasks: Futaba — Agente Tracker de Games

**Input**: `specs/083-futaba-games/` — [spec.md](spec.md), [plan.md](plan.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/api.md](contracts/api.md), [contracts/mcp-tools.md](contracts/mcp-tools.md), [contracts/note-and-capture.md](contracts/note-and-capture.md), [quickstart.md](quickstart.md).

**Organization**: Organizado por fases seguindo a ordem de entrega em **4 Fatias**. Toda tarefa segue estritamente `- [ ] TXXX [P?] [US?] Descrição com caminho exato`.

---

## Phase 1: Setup (estrutura inicial e assets)

- [x] T001 Confirmar os assets de identidade `webapp/frontend/public/futaba.png` e `webapp/frontend/public/favicon-futaba.png` e registrá-los na configuração de abas em `webapp/frontend/src/lib/agentTabs.ts`
- [x] T002 [P] Criar o pacote `agents/futaba/` com `__init__.py` e documentação local `agents/futaba/AGENTS.md` + symlinks relativos `CLAUDE.md -> AGENTS.md` e `GEMINI.md -> AGENTS.md`
- [x] T003 [P] Criar fixtures de teste em `tests/agents/fixtures/futaba_samples.json` cobrindo payloads IGDB, HLTB, Steam e Xbox (jogos, apps de mídia, Xbox 360 sem minutos)
- [x] T004 [P] Preparar helpers compartilhados de teste em `tests/agents/test_futaba_pure.py` e `tests/agents/test_futaba_tools.py` reutilizando o padrão `banco_temporario` de `tests/agents/db_testing.py`

---

## Phase 2: Foundational (schema, motor puro e metadados — bloqueia todas as US)

**⚠️ CRÍTICO**: Nenhuma história de usuário começa antes da conclusão desta fase.

- [x] T005 Escrever `agents/futaba/schema_pg.sql` com as 9 tabelas (`games`, `play_logs`, `game_runs`, `game_vault_items`, `game_lists`, `game_list_items`, `game_favorites`, `xbox_sync_state`, `steam_sync_state`), índices únicos parciais (`igdb_id`, `steam_appid`, `xbox_title_id`, `idx_play_logs_sync_day`) e constraints de `status`/`rating` conforme `data-model.md`
- [x] T006 Implementar `agents/futaba/schema.py` com `ensure_schema(force=False)` usando advisory lock consultivo próprio (padrão `agents/komi/schema.py`)
- [x] T007 [P] Implementar `agents/futaba/models_pure.py` (motor PURO, sem banco/rede): `_norm`, `_norm_tag`, `compute_total_minutes` (`GREATEST(steam + xbox, manual)`), `compute_cost_per_hour`, `validate_rating` (`0.5–5.0` passo `0.5`), regras de transição de `status`/`completed_100`/`date_abandoned` e filtro/sorteio de Backlog
- [x] T008 [P] Escrever testes unitários puros em `tests/agents/test_futaba_pure.py` cobrindo normalização, horas híbridas, `R$/h`, cálculo de datas UTC-3 e regras de status + `100%`
- [x] T009 Implementar `agents/futaba/metadata.py` com cliente IGDB v4 (token Twitch OAuth `client_credentials` cacheado em memória, busca por texto e por `steam_appid`, capas `t_cover_big` e backdrop `t_1080p`, retry exponencial e fallback gracioso)
- [x] T010 Adicionar enriquecimento complementar HowLongToBeat em `agents/futaba/metadata.py` (`fetch_hltb_hours` com timeout de 5s e captura total de exceções para nunca bloquear o catálogo) — *(atualizado: tempo para zerar via IGDB `game_time_to_beats`)*
- [x] T011 [P] Escrever testes de `metadata.py` com respostas mockadas (IGDB OK, IGDB offline, HLTB timeout) em `tests/agents/test_futaba_metadata.py`

**Checkpoint**: Schema idempotente pronto, motor puro validado e cliente IGDB/HLTB resiliente.

---

## Phase 3: Fatia 1 — Catálogo, Sessões/Runs, Cofre, `R$/h`, Backlog e `/games` Persona 5 (US1 & US2 — MVP)

**Goal**: Entrega utilizável de ponta a ponta no webapp `/games` (estética Persona 5 no DS v3) e no chat via MCP `/mcp/futaba`.  
**Independent Test**: Cenários da Fatia 1 do `quickstart.md` (captura rápida, runs NG+, Cofre, `R$/h`, roleta do Backlog, claro/escuro e mobile `< 640px`).

### Backend Core, Tools & MCP (US1 & US2)

- [x] T012 [US1] Implementar resolução de identidade `_resolve_game_identity` e CRUD principal em `agents/futaba/tools.py`: `search_game`, `add_game`, `get_game_detail`, `list_games`, `update_game_catalog`, `refresh_game_metadata`, `delete_game` (soft delete) e `restore_game`
- [x] T013 [US1] Implementar em `agents/futaba/tools.py` o ciclo de status, selo ortogonal e avaliação: `update_game_status` (gerencia `backlog_added_at`, `date_started`, `date_finished`, `date_abandoned`, `abandon_reason`), `set_game_100`, `rate_game`, `set_game_like`, `set_game_price`, `set_game_notes`, `set_game_review`
- [x] T014 [US1] Implementar em `agents/futaba/tools.py` as sessões e múltiplas Runs (NG+): `log_play` (atualiza `manual_minutes`, ciclo ativo, marcos e datas locais `America/Sao_Paulo`), `update_play_log`, `delete_play_log`, `restore_play_log`, `start_new_run`, `cancel_current_run`, `update_run`
- [x] T015 [US1] Implementar em `agents/futaba/tools.py` o Cofre (`get_vault`, `add_vault_item`, `delete_vault_item`), Listas personalizadas (`get_lists`, `get_list`, `create_list`, `update_list`, `delete_list`, `add_to_list`, `remove_from_list`), Etiquetas (`get_tags`, `add_tag`, `remove_tag`) e Vitrine de Favoritos (`get_favorites`, `set_favorites` atômico max 4)
- [x] T016 [US2] Implementar em `agents/futaba/tools.py` os agregadores de fluxo diário: `get_home()`, `pick_backlog_game(max_hours, platform, via_gamepass)` (roleta do Backlog) e `get_upcoming_releases(days)` (contagem regressiva da wishlist em `America/Sao_Paulo`)
- [x] T017 [P] [US1] [US2] Criar testes de integração em `tests/agents/test_futaba_tools.py` cobrindo dedup, `log_play` após 21h UTC-3, Runs NG+ preservando `date_finished`, Cofre, listas, favoritos (limite 4), Desfazer e roleta de Backlog
- [x] T018 [US1] Criar `agents/futaba/toolset.py` (`TOOLS: list[Callable]` conforme `contracts/mcp-tools.md`, sem nenhum `*args`/`**kwargs`) e `agents/futaba/agent.py` (`futaba_agent` com personalidade *navigator* pt-BR sem formatação de canal cozida)
- [x] T019 [US1] Registrar `DOMAINS["futaba"]` em `mcp_servers/makima/registry.py` e `futaba_agent` em `coordinator/agent.py` (+ keywords em `coordinator/main.py` se mantido para dev local)
- [x] T020 [US1] Adicionar bloco `mcp_servers.futaba` em `hermes/config.yaml`, atualizar `hermes/SOUL.md` e criar `hermes/skills/futaba-games/SKILL.md` orientando fluxos de backlog, sessões e runs
- [x] T021 [US1] Criar router FastAPI `webapp/backend/routers/games.py` com todas as rotas da Fatia 1 (`contracts/api.md`, `Depends(require_user)`), registrar em `webapp/backend/main.py`, adicionar `POST /api/games/logs` em `webapp/backend/idempotency.py` e testar em `tests/routers/test_games_router.py`

### Frontend — Design System, Arte Persona 5 & Shell `/games` (US1 & US2)

- [x] T022 [US1] Criar 3 direções de arte no Laboratório de `/design` (`webapp/frontend/src/pages/design/`) testando o retrato `/futaba.png` com as calibrações Verde-neon (`hue 142`), Laranja-Futaba (`hue 38`) e Vermelho-Phantom (`hue 18`) em claro/escuro para aprovação visual do usuário
- [x] T023 [US1] Atualizar `webapp/frontend/src/design/tokens.json` (`font.phantom` → `--ds-font-phantom`), `webapp/frontend/src/design/agents.json` (`futaba`, rota `/games`, retrato `/futaba.png`, favicon `/favicon-futaba.png`, `art: "phantom"`), `webapp/frontend/src/design/ui/icons.ts` (se faltar ícone de jogo/troféu), rodar `npm run tokens` e criar `webapp/frontend/src/design/art/phantom.css` usando apenas `--ds-*`
- [x] T024 [US1] Registrar `<Route path="/games/*">` em `webapp/frontend/src/App.tsx` (antes do catch-all `/*`), adicionar `futaba` em `src/design/conformance.json` (`migrating`) e criar `webapp/frontend/src/pages/futaba/{types.ts,futabaApi.ts,context.ts,futaba.css}` (normalização de arrays NULL na borda e classes `.ft-*` com tokens `--ds-*`)
- [x] T025 [US1] Implementar motor de captura rápida e rotas hash em `webapp/frontend/src/pages/futaba/lib/{routes.ts,log.ts,submit.ts}` (`createCaptureParser` com `dateDirection: 'past'`, duração `2h30`/`90min`, `@steam`/`@xbox`/`@gamepass`, `R$`, `zerado`/`100%`/`backlog`, `+Pessoa`, `#tag`) e testes unitários em `webapp/frontend/src/pages/futaba/lib/log.test.ts`
- [x] T026 [US1] Criar `webapp/frontend/src/pages/futaba/FutabaShell.tsx` sobre `AppShell` (navegação Jogoteca/Coleção, `Ctrl+K`, preferências de layout/meta anual/arte `phantom`, `LogForm`, `AddGameForm`, `ScreenBoundary`)
- [x] T027 [US1] [US2] Implementar `webapp/frontend/src/pages/futaba/screens/Home.tsx` (`Hero` com jogo em foco, Vitrine 4 Favoritos editável via `FavoritesPicker`, estante Jogando/Contínuo com `+ Sessão` em 1 clique, painel **"O que jogar hoje?"** com filtros HLTB e **"Sortear missão"**, últimas sessões e próximos lançamentos)
- [x] T028 [P] [US1] [US2] Implementar `webapp/frontend/src/pages/futaba/screens/Catalog.tsx` (Catálogo completo, aba/visão Backlog com filtros `< 10h` / `10–25h` / `25h+` / Game Pass / Steam e aba Biblioteca via `useCollection`)
- [x] T029 [P] [US1] Implementar `webapp/frontend/src/pages/futaba/screens/Diary.tsx` (histórico cronológico de sessões com edição, exclusão com Desfazer e filtro por plataforma/Run)
- [x] T030 [P] [US2] Implementar `webapp/frontend/src/pages/futaba/screens/Releases.tsx` (lançamentos futuros da wishlist ordenados por `release_date` com contagem regressiva em UTC-3)
- [x] T031 [US1] Implementar `webapp/frontend/src/pages/futaba/screens/GameDetail.tsx` (`DetailPage` com capa 2:3, backdrop, `Stars`/`RateInput`, selo `100% / 1000G`, comparativo **Horas vs. HLTB**, `R$/h` ou Game Pass, gestor de **Runs / NG+**, **Cofre** de builds/guias, edição manual, "Buscar Dados" IGDB/HLTB e listas/tags)
- [x] T032 [P] [US1] Implementar `webapp/frontend/src/pages/futaba/screens/{Lists.tsx,Tags.tsx}` + modais `components/{GameCard.tsx,LogForm.tsx,AddGameForm.tsx,VaultPanel.tsx,RunModal.tsx,FavoritesPicker.tsx,ListForm.tsx,AddToListModal.tsx}`
- [x] T033 [P] [US1] Criar testes de componente e null-safety em `webapp/frontend/src/pages/futaba/{FutabaShell.test.tsx,screens.test.tsx,nullSafety.test.tsx}`
- [x] T034 [US1] [US2] Rodar `npm run audit:design`, `npm test` e `pytest` da Fatia 1 garantindo zero violações no DS e contraste WCAG AA aprovado

**Checkpoint (Fatia 1)**: MVP completo operando em `/games` e `/mcp/futaba`.

---

## Phase 4: Fatia 2 — Sync Automático Steam + Xbox Network + Scheduler (US3)

**Goal**: Sincronização periódica e manual de horas, conquistas e Gamerscore da Steam e Xbox Live (console + PC Game Pass) com fusão multi-loja e idempotência estrita.  
**Independent Test**: Cenários da Fatia 2 do `quickstart.md` (Steam 0 min isolado em `biblioteca`, apps Xbox ignorados, fusão Steam+Xbox, 2ª execução com 0 duplicatas, soft-delete respeitado).

- [x] T035 [US3] Implementar `agents/futaba/steam_sync.py`: `sync_steam(full=False, include_unplayed=True)` lendo `GetRecentlyPlayedGames` / `GetOwnedGames` + `GetPlayerAchievements`, mantendo `steam_sync_state.playtime_snapshot`, isolando `0 min` em `biblioteca` e gravando deltas `>= 5 min` em `play_logs` (`source='steam_sync'`)
- [x] T036 [US3] Implementar `agents/futaba/xbox_auth.py` (fluxo OAuth2 Microsoft + troca XBL/XSTS + refresh automático persistido **exclusivamente** em `xbox_sync_state`) nos moldes de `agents/marin/mal_auth.py`
- [x] T037 [P] [US3] Criar script interativo one-time `scripts/authorize_xbox.py` para bootstrap inicial das credenciais da Xbox Network no Postgres
- [x] T038 [US3] Implementar `agents/futaba/xbox_sync.py`: `sync_xbox(full=False)` consultando `TitleHub` (filtrando estritamente `type == 'Game'`, mapeando console/PC Game Pass) + `UserStats` (`MinutesPlayed`, com fallback seguro para Xbox 360) + `Achievements` (conquistas e Gamerscore), ativando `completed_100` ao atingir 100% sem alterar `status='continuo'`
- [x] T039 [US3] Garantir em `steam_sync.py` e `xbox_sync.py` o uso de `_resolve_game_identity` (fusão multi-loja sem duplicar) e guarda explícita contra ressurreição de jogos com `deleted = TRUE`
- [x] T040 [US3] Expor `sync_steam` / `sync_xbox` em `agents/futaba/toolset.py`, adicionar rotas `GET /api/games/sync/status`, `POST /api/games/sync/steam` e `POST /api/games/sync/xbox` em `webapp/backend/routers/games.py` e conectar controles na aba Preferências de `FutabaShell.tsx` e na tela de detalhe (exibindo Gamerscore e progresso de conquistas)
- [x] T041 [US3] Registrar jobs agendados `futaba_steam_sync` e `futaba_xbox_sync` (a cada 6h, com isolamento de falhas) em `scheduler/jobs.py` e `scheduler/registry.py`
- [x] T042 [P] [US3] Criar suíte `tests/agents/test_futaba_sync.py` cobrindo Steam 0 min, filtro de apps Xbox, Xbox 360 sem `MinutesPlayed`, fusão Steam ↔ Xbox, idempotência 2×, `completed_100` automático e soft-delete não ressuscitado

**Checkpoint (Fatia 2)**: Steam e Xbox sincronizando de forma segura e idempotente.

---

## Phase 5: Fatia 3 — Estatísticas (`StatsPayload`) & Pontes Cross-Agent (US4 & US5)

**Goal**: Tela completa de Estatísticas/Rewind e integração nativa com Kurisu, Komi, Kaguya Calendar Hub/GCal, Hub Makima e Hermes `despejo-do-dia`.  
**Independent Test**: Cenários da Fatia 3 do `quickstart.md`.

- [x] T043 [US4] Implementar `agents/futaba/tools_stats.py` com função pura `build_stats_payload` e query `get_stats_payload(year=0, month=None)` no contrato `StatsPayload` (KPIs com delta vs. mesmo período do ano anterior, heatmap 12 meses, rankings por jogo distinto, `R$/h` médio, *Relíquia do Backlog*, *Melhor Custo-Benefício*) + `get_game_stats(year)` para MCP
- [x] T044 [US4] Expor `GET /api/games/stats` em `webapp/backend/routers/games.py` e implementar `webapp/frontend/src/pages/futaba/screens/Stats.tsx` sobre `StatsPage` do DS
- [x] T045 [P] [US4] Criar testes puros e de integração em `tests/agents/test_futaba_stats.py` validando fuso UTC-3, contagens distintas entre múltiplas sessões/Runs, delta anual e recordes financeiros/backlog
- [x] T046 [US5] Implementar `agents/futaba/notes_bridge.py` (`Jogos/<Título>.md`: `## Resenha`, `## Anotações`, `## Sessões` via `session_sync.py`), registrar `("futaba", "game")` em `agents/kurisu/notes/entities.py`, atualizar `_push_note` em `tools.py` (sync automático sem texto não cria nota) e adicionar `agent="futaba"` em `agents/kurisu/item_note_tools.py::anotar_no_item`
- [x] T047 [US5] Integrar `ItemNoteField` e `SessionTextField` em `GameDetail.tsx` e `LogForm.tsx` (carregamento `lazy`, preservando limite do PWA)
- [x] T048 [P] [US5] Criar `agents/futaba/komi_provider.py` (`LINK_TYPES`: `'game'` e `'game_play_log'`), ligar `link_people`/`sync_people` em `tools.py` (`add_game`, `log_play`, `update_play_log`) e adicionar `PersonPicker` no `LogForm.tsx` / detalhe do jogo para Co-op e indicações
- [x] T049 [P] [US5] Criar `agents/futaba/calendar_provider.py` (sessões, marcos zerado/`100%`, datas de lançamento da wishlist com guarda `_MAX_EVENTS_PER_SOURCE=500`), registrar fonte `"futaba"` em `agents/kaguya/calendar_hub.py`, `"Futaba — Games"` em `agents/kaguya/gcal.py::MIRRORED_SOURCES` e chamar `_touch_calendar()` (`gcal_mirror.mark_dirty("futaba")`) nas mutações de `tools.py`
- [x] T050 [US5] Implementar tool cross-agent `create_game_reminder(game_query, when, note)` em `agents/futaba/tools.py` (import tardio de `agents.kaguya.tools.create_task`) e expor em `toolset.py`
- [x] T051 [US5] Integrar Futaba no Hub Central e widgets: `_futaba()` e entrada na busca global `Ctrl+K` em `webapp/backend/routers/hub.py` (`/games#jogo/{id}`), tipo em `webapp/backend/routers/widgets.py`, card na Home da Makima e fluxo `#compartilhar/<busca>` em `FutabaShell.tsx`
- [x] T052 [P] [US5] Atualizar `hermes/skills/despejo-do-dia/SKILL.md` para reconhecer relatos de games e rotear para `/mcp/futaba` + criar `tests/agents/test_futaba_bridges.py` validando Kurisu, Komi, Calendar Hub e `create_game_reminder`

**Checkpoint (Fatia 3)**: Futaba totalmente integrada ao ecossistema Makima.

---

## Phase 6: Fatia 4 — Import CSV, Refino Visual & Fechamento (US6 & Polish)

**Goal**: Importação histórica segura, auditoria visual rigorosa, documentação definitiva e checklist de deploy.  
**Independent Test**: `import_games_csv.py` idempotente 2×, `audit:design --report` limpo e `impeccable critique/detect` sem pendências.

- [x] T053 [US6] Implementar `scripts/import_games_csv.py` suportando CSV do Backloggd, Playnite e formato tabular padrão com `--dry-run` por padrão, `--apply`, `--no-metadata`, fusão via `_resolve_game_identity` e resumo JSON (`criados`, `fundidos`, `pulados`, `erros`)
- [x] T054 [P] [US6] Adicionar testes de idempotência e parse multi-formato do importador em `tests/agents/test_futaba_csv_import.py`
- [ ] T055 Executar `impeccable detect --json` e revisão *critique/polish* sobre `webapp/frontend/src/pages/futaba/` e `src/design/art/phantom.css`, além de `transitions-polish` para revisar timing/easing de modais, roleta e cards
- [ ] T056 Verificar telas em navegador real nos temas claro/escuro e larguras `1440px` e `390px`, salvando comparativo visual se houver ajustes relevantes
- [ ] T057 Atualizar `webapp/frontend/src/design/conformance.json` (`futaba` → `conformant`) e rodar `cd webapp/frontend && npm run audit:design -- --report && npm test`
- [x] T058 [P] Atualizar documentação do repositório: `AGENTS.md` raiz (tabela de agentes + árvore + lista Komi/Kurisu), `docs/referencia/POSTGRES.md` (9 tabelas), `webapp/docs/API.md` (`/api/games`), `webapp/docs/FRONTEND.md` (`FutabaShell`), `hermes/AGENTS.md`, `ROADMAP.md` (status ✅) e `CHANGELOG.md`
- [x] T059 Propor e aplicar bump `PATCH` (`2.0.1 → 2.0.2`) em `.specify/memory/constitution.md` listando `futaba → games` (e alinhando agentes ativos) no Princípio I
- [ ] T060 Documentar em `agents/futaba/AGENTS.md` e validar o checklist operacional de produção no VPS (variáveis `TWITCH_CLIENT_ID`, `TWITCH_CLIENT_SECRET`, `STEAM_API_KEY`, `STEAM_ID64`, `XBOX_CLIENT_ID`, `XBOX_CLIENT_SECRET` no Dokploy, execução de `scripts/authorize_xbox.py`, restart do `makima-hermes` após alteração de `hermes/config.yaml` e smoke test MCP)

---

## Dependencies & Execution Order

1. **Phase 1 → Phase 2**: bloqueante; nenhuma história começa sem schema e motor puro.
2. **Phase 3 (Fatia 1 — MVP)**: depende da Phase 2; entrega `/games` e `/mcp/futaba` utilizáveis sozinhos.
3. **Phase 4 (Fatia 2 — Sync Steam/Xbox)**: depende da Phase 3 (`tools.py` e `_resolve_game_identity`); Steam (`T035`) e Xbox (`T036`–`T038`) podem avançar em paralelo até a convergência em `T039`.
4. **Phase 5 (Fatia 3 — Stats & Pontes)**: depende da Phase 3 (e aproveita `steam_minutes`/`xbox_minutes` da Phase 4 para Stats); pontes Kurisu (`T046`), Komi (`T048`) e Kaguya (`T049`) são paralelizáveis entre si.
5. **Phase 6 (Fatia 4 — CSV & Polish)**: roda ao final de todas as fatias funcionais.

### Parallel Execution Examples

- **Na Phase 2**: `T007`/`T008` (motor puro + testes) podem rodar em paralelo com `T009`/`T010`/`T011` (metadata IGDB/HLTB) enquanto `T005`/`T006` definem o schema.
- **Na Phase 3 (Frontend)**: `T028` (`Catalog`), `T029` (`Diary`), `T030` (`Releases`) e `T032` (`Lists`/`Tags`/modais) podem ser desenvolvidos em paralelo após `T024`–`T026` (`FutabaShell` + tipos + API).
- **Na Phase 5 (Pontes)**: `T045` (testes stats), `T048` (`komi_provider`), `T049` (`calendar_provider`) e `T052` (skill `despejo-do-dia`) podem rodar em paralelo.

---

## Implementation Strategy

- **MVP Primeiro (Fatia 1)**: priorizar `T001`–`T034` para colocar `/games` no ar com catálogo IGDB/HLTB, captura rápida, Runs, Cofre, `R$/h`, roleta de Backlog e arte Persona 5 validada pelo `audit:design`.
- **Automação Sem Poluição (Fatia 2)**: adicionar Steam e Xbox Network em seguida, garantindo isolamento de `0 min` e fusão multi-loja antes de ligar os jobs de 6h.
- **Conexão Total (Fatia 3)**: plugar Estatísticas e as 4 pontes do ecossistema (Kurisu, Komi, Kaguya, Hub) sem duplicar infraestrutura.
- **Fechamento Limpo (Fatia 4)**: importar histórico CSV legado, refinar movimento/visual com Impeccable e selar `conformant`.
