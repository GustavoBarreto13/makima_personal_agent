# Tasks: Maomao — Agente de Nutrição & Cuidado Alimentar

**Input**: Design documents from `specs/084-agente-nutricao/`  
**Prerequisites**: [`plan.md`](plan.md), [`spec.md`](spec.md), [`research.md`](research.md), [`data-model.md`](data-model.md), [`contracts/api-maomao.md`](contracts/api-maomao.md), [`quickstart.md`](quickstart.md)

**Organization**: Tasks agrupadas por User Story (Fatia 1 = US1–US4 MVP; Fatia 2 = US5–US6; Fatia 3 = US7–US8), permitindo implementação e validação independentes.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Pode rodar em paralelo (arquivos diferentes, sem dependência de tarefa incompleta)
- **[Story]**: User Story correspondente (`US1`..`US8`)
- Toda tarefa inclui o caminho exato do arquivo no repositório

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Estrutura base do pacote `agents/maomao/`, documentação obrigatória da Constitution e registro de identidade visual.

- [X] T001 Create package scaffold `agents/maomao/__init__.py` and `agents/maomao/toolset.py`
- [X] T002 [P] Create agent documentation in `agents/maomao/AGENTS.md` with symlinks `agents/maomao/CLAUDE.md` and `agents/maomao/GEMINI.md` documenting domain rules and cross-domain bridges
- [X] T003 [P] Register Maomao theme palette (`hue: 145, chroma: 0.13`, Verde Sálvia / Matcha) in `webapp/frontend/src/design/agents.json`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Schema PostgreSQL, migração idempotente, motor puro base, roteamento FastAPI/MCP e shell da página Webapp.

**⚠️ CRITICAL**: Nenhuma User Story começa antes desta fase estar pronta.

- [X] T004 Create PostgreSQL schema (`maomao_daily_state`, `maomao_photos`, `maomao_meals`, `maomao_symptoms`, `maomao_supplements`, `maomao_supplement_logs`, `maomao_hydration_logs`, `maomao_weight_logs`, `maomao_recipes`, `maomao_freezer_stock`) in `agents/maomao/schema_pg.sql`
- [X] T005 Create idempotent migration script (with optional nutritionist modular meal seed) in `scripts/migrate_maomao.py`
- [X] T006 [P] Implement pure normalization, phase-aware suggestion filters, and no-guilt copy guardrails in `agents/maomao/models_pure.py`
- [X] T007 [P] Create FastAPI router skeleton (`/api/maomao/*`) in `webapp/backend/routers/nutrition.py` and mount it in `webapp/backend/main.py`
- [X] T008 [P] Register `maomao` domain toolset in `mcp_servers/makima/registry.py`
- [X] T008b Rodar `impeccable context` e definir a direção de arte da Maomao com a skill `makima-design-system` (retrato, hero) antes de qualquer tela
- [X] T009 [P] Create typed frontend API client in `webapp/frontend/src/pages/maomao/api.ts` and `AppShell` route entry in `webapp/frontend/src/pages/maomao/index.tsx` and `webapp/frontend/src/App.tsx`

**Checkpoint**: Fundação pronta — User Stories da Fatia 1 podem começar.

---

## Phase 3: User Story 1 — Planejar e registrar os 4 blocos conforme a fase do corpo (Priority: P1) 🎯 MVP

**Goal**: Seletor de Estado do Dia (`Estável` / `Sensível` / `Crise`) + 4 blocos do dia (`Café da manhã`, `Almoço`, `Café da tarde`, `Janta` + `Pequena Dose`) com registro em 1–2 toques e proporção sem culpa.

**Independent Test**: Alternar Estado do Dia entre `Estável`, `Sensível` e `Crise`, registrar refeições nos 4 blocos com `Só umas garfadas` e confirmar contagem positiva no dia sem alertas vermelhos.

- [X] T010 [US1] Implement daily state (`get_day_overview`, `set_daily_state`) and meal block CRUD (`log_meal`, `update_meal`, `delete_meal`, `get_week_plan`) in `agents/maomao/tools.py`
- [X] T011 [US1] Export `maomao_get_today_summary`, `maomao_set_daily_state`, `maomao_log_meal`, and `maomao_set_meal_digestive_feedback` in `agents/maomao/toolset.py`
- [X] T012 [US1] Expose `GET /api/maomao/day`, `PUT /api/maomao/day/state`, `GET /api/maomao/week`, `POST /api/maomao/meals`, `PATCH /api/maomao/meals/{id}`, and `DELETE /api/maomao/meals/{id}` in `webapp/backend/routers/nutrition.py`
- [X] T013 [P] [US1] Build `TodayView` (Estado do Dia selector, 4 blocks + Pequena Dose, 1-tap `Comi o planejado`, portion selector without `--ds-danger`, weekly grid) in `webapp/frontend/src/pages/maomao/TodayView.tsx`
- [X] T014 [P] [US1] Add unit tests for phase filtering, portion counting, and no-guilt text validation in `tests/test_maomao_pure.py`

**Checkpoint**: US1 funcional e testável isoladamente.

---

## Phase 4: User Story 2 — Registrar refeição por foto no Hermes ou Webapp com Gemini Vision (Priority: P1)

**Goal**: Upload/envio de foto em 2 segundos (Webapp e Hermes), armazenamento privado no GCS, leitura estruturada via `gemini-2.5-flash` Vision (alimentos, textura/preparo, grupos nutritivos) e exibição no Diário Visual.

**Independent Test**: Enviar foto via Webapp e via tool MCP do Hermes; validar dedup SHA-256 no GCS privado, `401` sem sessão no `GET /api/maomao/photos/{id}`, saída estruturada do Vision e linha do tempo no Diário Visual.

- [X] T015 [P] [US2] Implement private GCS photo storage (magic-byte `sniff`, SHA-256 dedup, prefix `maomao/fotos/`, authenticated stream download) in `agents/maomao/attachments.py`
- [X] T016 [P] [US2] Implement `gemini-2.5-flash` Vision analyzer with structured `response_schema` (`foods`, `texture_prep`, `nutrient_groups`, `confidence`, `summary`) in `agents/maomao/vision.py`
- [X] T017 [US2] Implement `log_meal_from_photo` combining `attachments.py`, `vision.py`, and meal persistence in `agents/maomao/tools.py` and export `maomao_log_meal_from_photo` in `agents/maomao/toolset.py`
- [X] T018 [US2] Expose `POST /api/maomao/meals/analyze-photo` (multipart) and authenticated `GET /api/maomao/photos/{photo_id}` in `webapp/backend/routers/nutrition.py`
- [X] T019 [P] [US2] Add camera/upload quick capture with editable AI preview and optional emotion/appetite chips to `webapp/frontend/src/pages/maomao/TodayView.tsx`
- [X] T020 [P] [US2] Build `DiaryView` timeline displaying meal photos, portion eaten, emotion chips, and optional post-meal digestive feedback in `webapp/frontend/src/pages/maomao/DiaryView.tsx`

**Checkpoint**: Fluxo híbrido de foto (Webapp + Hermes) funcionando ponta a ponta.

---

## Phase 5: User Story 3 — Registrar sintomas intestinais independentes + contexto Violet (Priority: P1)

**Goal**: Registro sob demanda de sintomas (`gases`, `distensão`, `dor`, `frequência`, `consistência`) em até 2 passos, desvinculado de refeições, enriquecido por leitura read-only da Violet (`sono`, `estresse`, `cansaço`) com fallback leve na Maomao.

**Independent Test**: Registrar sintoma avulso pelo Webapp e pelo Hermes; confirmar armazenamento independente em `maomao_symptoms` e presença automática do `violet_context` no payload do dia.

- [X] T021 [P] [US3] Implement read-only Violet context bridge (`get_violet_day_context` reading daily emotions/energy/sleep) in `agents/maomao/bridges.py`
- [X] T022 [US3] Implement independent symptom CRUD (`log_symptom`, `list_symptoms`, `delete_symptom`) and merge `violet_context` into `get_day_overview` in `agents/maomao/tools.py`
- [X] T023 [US3] Export `maomao_log_symptom` in `agents/maomao/toolset.py` and expose `POST /api/maomao/symptoms` and `DELETE /api/maomao/symptoms/{id}` in `webapp/backend/routers/nutrition.py`
- [X] T024 [P] [US3] Add 2-step `Registrar sintoma` modal/drawer and optional local fallback chips (`sono`, `estresse`, `cansaço`) in `webapp/frontend/src/pages/maomao/TodayView.tsx` and show independent symptom cards in `webapp/frontend/src/pages/maomao/DiaryView.tsx`

**Checkpoint**: Sintomas independentes e ponte com a Violet operacionais.

---

## Phase 6: User Story 4 — Lembrete leve e registro de suplementação (Priority: P1)

**Goal**: Lista configurável de suplementos com check de 1 toque no dia e lembrete gentil pelo Hermes via `makima-scheduler`, sem streaks nem cobrança.

**Independent Test**: Cadastrar 2 suplementos, rodar o job `maomao_supplement_reminders`, confirmar 1 via chat/Webapp e validar ausência de streaks ou alertas vermelhos.

- [X] T025 [US4] Implement supplement config and idempotent daily toggle (`list_supplements`, `create_supplement`, `update_supplement`, `toggle_supplement`, `log_supplement_by_name`, `unlog_supplement_by_name`) in `agents/maomao/tools.py`
- [X] T026 [US4] Export `maomao_list_supplements`, `maomao_log_supplement` and `maomao_unlog_supplement` in `agents/maomao/toolset.py` and expose `/api/maomao/supplements*` endpoints in `webapp/backend/routers/nutrition.py`
- [X] T027 [P] [US4] Add `maomao_supplement_reminders` gentle reminder job in `scheduler/jobs.py` and register it in `scheduler/registry.py`
- [X] T028 [P] [US4] Add discreet daily supplements block (1-tap check + quick config drawer) in `webapp/frontend/src/pages/maomao/TodayView.tsx`
- [X] T029 [US4] Add Fatia 1 contract and integration tests (daily state, photo mocks, independent symptoms, supplements) in `tests/test_maomao_tools.py`

- [X] T029b [US9] Implement bottles CRUD and hydration/weight logging (`list_bottles`, `create_bottle`, `update_bottle`, `log_hydration` resolving bottle × quantity into `volume_ml`, `delete_hydration`, `log_weight`, `delete_weight`, `hydration_total_ml` in `get_day_overview`) in `agents/maomao/tools.py`; export `maomao_log_hydration`, `maomao_set_bottle` and `maomao_log_weight` in `agents/maomao/toolset.py`
- [X] T029c [US9] Expose `/api/maomao/bottles*`, `/api/maomao/hydration*` and `/api/maomao/weight*` in `webapp/backend/routers/nutrition.py`
- [X] T029d [P] [US9] Add discreet bottle buttons (`+` per registered bottle, `½`, free volume, quick bottle setup drawer, neutral daily total, no goal/bar) and optional weight entry (no reminder, neutral line only in Stats/report) to `webapp/frontend/src/pages/maomao/TodayView.tsx`
- [X] T029e [US9] Add tests (no goal/percentage/alert in hydration and weight copy, soft-delete undo, daily total, bottle × quantity math, volume snapshot unchanged after editing a bottle) in `tests/test_maomao_pure.py` and `tests/test_maomao_tools.py`

**Checkpoint 🎯 FATIA 1 (MVP) COMPLETA**: Núcleo Diário pronto para uso real em produção (Webapp + Hermes + Scheduler).

---

## Phase 7: User Story 5 — Marmitas modulares e estoque leve do freezer (Priority: P2)

**Goal**: Montador modular de marmitas (carboidrato + proteína + legume nas formas de silicone, com base da nutricionista) + estoque leve do freezer com baixa automática ao consumir o bloco.

**Independent Test**: Cadastrar porções da base da nutri no freezer, montar um almoço em 2 cliques, marcar como consumido e validar baixa automática + aviso suave quando Comida Segura ficar baixa.

- [X] T030 [US5] Implement freezer stock CRUD, low-safe-food alert computation, and automatic decrement on meal consumption in `agents/maomao/tools.py`
- [X] T031 [US5] Export `maomao_suggest_safe_meal` and `maomao_update_freezer_stock` in `agents/maomao/toolset.py` and expose `/api/maomao/freezer*` endpoints in `webapp/backend/routers/nutrition.py`
- [X] T032b [US5] Add Fatia 2 tests (freezer decrement with floor 0, low-safe-food alert, shopping consolidation without duplicates, recipe import mock) in `tests/test_maomao_tools.py`
- [X] T032 [P] [US5] Build modular meal builder (2-click freezer picker) in `webapp/frontend/src/pages/maomao/TodayView.tsx` and freezer inventory section in `webapp/frontend/src/pages/maomao/RecipesFreezerView.tsx`

**Checkpoint**: US5 (marmitas modulares + freezer) operacional.

---

## Phase 8: User Story 6 — Receitas sensoriais/digestivas, Modo Cozinha e compras na Nami (Priority: P2)

**Goal**: Catálogo de receitas com digestibilidade, energia, sabor, textura, aceitação pós-descongelamento, Modo Sensível, importação por IA, *Resgate de Apetite Zero*, Modo Cozinha e envio consolidado para a lista `"Mercado"` da Nami.

**Independent Test**: Importar receita por texto, preencher sabor/textura/pós-descongelamento, gerar prévia da lista semanal + Kit Salva-Vidas, desmarcar itens que já tem em casa e confirmar chegada na Nami.

- [X] T033 [P] [US6] Implement Nami shopping bridge (`send_shopping_to_nami` calling `agents/nami/tools_shopping.py:add_shopping_items`) in `agents/maomao/bridges.py`
- [X] T034 [US6] Implement recipes CRUD, AI recipe import (`gemini-2.5-flash`), and weekly shopping list consolidator (+ Kit Salva-Vidas) in `agents/maomao/tools.py`
- [X] T035 [US6] Export `maomao_send_shopping_to_nami` in `agents/maomao/toolset.py` and expose `/api/maomao/recipes*` and `/api/maomao/shopping/*` endpoints in `webapp/backend/routers/nutrition.py`
- [X] T035b [US6] Add tests for Nami bridge (mock `add_shopping_items`) and "Já tenho em casa" filtering in `tests/test_maomao_tools.py`
- [X] T036 [P] [US6] Build recipe catalog (digestibility, flavor, texture, thaw acceptance, Modo Sensível), Resgate shelf, Modo Cozinha (0.5x–4x checkboxes), and Nami shopping preview drawer in `webapp/frontend/src/pages/maomao/RecipesFreezerView.tsx`

**Checkpoint 🎯 FATIA 2 COMPLETA**: Marmitas modulares, receitas sensoriais e compras integradas à Nami prontos.

---

## Phase 9: User Story 7 — Experimentos semanais integrados à Kaguya (Priority: P3)

**Goal**: Criar, acompanhar e revisar 1 experimento alimentar semanal ativo diretamente sobre o motor de *Tiny Experiments* da Kaguya (projeto Kaguya "Nutrição").

**Independent Test**: Criar experimento semanal pela Maomao, confirmar presença em `list_experiments` da Kaguya vinculado ao projeto Kaguya "Nutrição", registrar log e concluir revisão.

- [X] T037 [US7] Implement Kaguya *Tiny Experiments* bridge (`list_nutrition_experiments`, `create_nutrition_experiment`, `log_nutrition_experiment`, `review_nutrition_experiment` delegating to `agents/kaguya/tools_experiments.py`; criar/obter o projeto "Nutrição" e filtrar por `project_id`, já que `create_experiment` não tem tag) in `agents/maomao/bridges.py`
- [X] T038 [US7] Expose `/api/maomao/experiments*` endpoints in `webapp/backend/routers/nutrition.py`
- [X] T039 [P] [US7] Add discreet active weekly experiment card (1-tap log + weekly review) in `webapp/frontend/src/pages/maomao/TodayView.tsx` and history in `webapp/frontend/src/pages/maomao/StatsView.tsx`

**Checkpoint**: US7 sincronizada com a Kaguya sem duplicação de motor.

---

## Phase 10: User Story 8 — Apoio psicogastro, padrões multifatoriais e relatório 30 dias (Priority: P3)

**Goal**: Fluxo `Tá difícil comer agora` (respiração 60s, Regra das 3 colheradas, substituição segura, recuperação 24h) + `StatsPage` multifatorial sem fobia alimentar + Relatório exportável de 30 dias para gastro/nutricionista.

**Independent Test**: Acionar `Tá difícil comer agora`, abrir `StatsView` com dados contendo dias de alto estresse/crise (confirmando que nenhum alimento é rotulado como proibido) e exportar o relatório Markdown de 30 dias.

- [X] T040 [P] [US8] Implement multifactorial analytics (Top Safe Foods, Gentle Thermometer, Appetite Windows, anti-phobia correlation, 30-day Markdown/JSON consultation report) in `agents/maomao/tools_stats.py` and `agents/maomao/models_pure.py`
- [X] T041 [US8] Implement `difficult_meal_support` flow and export `maomao_difficult_meal_support` and `maomao_get_consultation_report` in `agents/maomao/toolset.py`
- [X] T042 [US8] Expose `GET /api/maomao/support/difficult-meal`, `GET /api/maomao/stats`, and `GET /api/maomao/report` in `webapp/backend/routers/nutrition.py`
- [X] T043 [P] [US8] Build `Tá difícil comer agora` guided modal (60s breathing timer, 3-bites rule, 2 rescue options, 24h gentle recovery) in `webapp/frontend/src/pages/maomao/TodayView.tsx`
- [X] T043b [US8] Implement 24h gentle recovery plan (`situacao`: `comi_algo_que_fez_mal` / `nao_consegui_comer`) in `agents/maomao/tools.py` and add Fatia 3 tests (anti-phobia on crise/stress days, report sections, Kaguya bridge mock, no-guilt copy in report) in `tests/test_maomao_pure.py` and `tests/test_maomao_tools.py`
- [X] T044 [P] [US8] Build `StatsView` (`StatsPage` pattern) with Top Safe Foods, Gentle Thermometer, Appetite Windows, multifactorial timeline, and 1-click 30-day consultation report export in `webapp/frontend/src/pages/maomao/StatsView.tsx`

**Checkpoint 🎯 FATIA 3 COMPLETA**: Ciclo clínico e psicogastro fechado.

---

## Phase 11: Polish & Cross-Cutting Concerns

**Purpose**: Hub integration, documentação factual do projeto, auditoria de acessibilidade cognitiva e validação final do quickstart.

- [X] T045 [P] Add discreet Maomao summary card to Hub router in `webapp/backend/routers/hub.py`
- [X] T046 [P] Update factual agent registry in `.specify/memory/constitution.md` (PATCH bump), `ROADMAP.md`, `docs/referencia/POSTGRES.md`, `webapp/docs/API.md`, `webapp/docs/FRONTEND.md`, `README.md` (visível ao usuário) e o mapa de agentes do `AGENTS.md` raiz
- [X] T046b [P] Expor o domínio `maomao` para `claude.ai` (skill em `claude_ai/`, via `/mcp/makima`) e documentar em `claude_ai/AGENTS.md` (+ skill `hermes/skills/maomao-nutricao/` e `hermes/SOUL.md`)
- [ ] T046c Rodar `impeccable detect --json`, `npm run audit:design` e `npm test`, e atualizar `src/design/conformance.json` (claro/escuro e mobile < 640px)
- [ ] T047 Run full verification checklist (`pytest tests/test_maomao_pure.py tests/test_maomao_tools.py`, `npm run build`, Design System audit, and `specs/084-agente-nutricao/quickstart.md` scenarios)

---

## Dependencies & Execution Order

- **Setup (Phase 1)** → **Foundational (Phase 2)** → libera **Fatia 1 (Phases 3–6)**.
- Dentro da Fatia 1: **US1 (Phase 3)** vem primeiro (define `daily_state` e `meals`); **US2 (Phase 4)**, **US3 (Phase 5)** e **US4 (Phase 6)** podem avançar em paralelo após T010.
- **Fatia 2 (Phases 7–8)**: depende da fundação + US1 (`meals.recipe_ids`). US5 e US6 podem ser desenvolvidas em sequência rápida.
- **Fatia 3 (Phases 9–10)**: US7 (Kaguya) é independente da Fatia 2; US8 (`StatsView` + relatório) consolida dados das Fatias 1–3.

### Parallel Execution Example (Fatia 1)

```text
Após T004–T009:
- Backend A: T015 (attachments.py GCS) + T016 (vision.py Gemini Flash)
- Backend B: T021 (bridges.py Violet) + T027 (scheduler supplement reminders)
- Frontend:  T013 (TodayView) + T020 (DiaryView)
```

### Implementation Strategy (MVP First)

1. Concluir **Phases 1–6 (Fatia 1 — 33 tarefas)** para colocar a Maomao em uso real no dia a dia (Estado do Dia, 4 blocos, foto no Hermes/Webapp, sintomas independentes e suplementos).
2. Entregar **Phases 7–8 (Fatia 2 — 7 tarefas)** quando começar a rodar as marmitas modulares nas formas de silicone.
3. Entregar **Phases 9–10 + 11 (Fatia 3 + Polish — 11 tarefas)** para experimentos na Kaguya, apoio psicogastro e relatório da próxima consulta.
