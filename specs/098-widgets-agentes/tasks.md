---
description: "Tarefas dos widgets e da galeria"
---

# Tasks: Widgets dos agentes e galeria

**Input**: [spec.md](spec.md), [plan.md](plan.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/api.md](contracts/api.md)

**Tests**: só os que protegem gravação, Desfazer, privacidade e widgets já instalados.

**Formato**: `[P]` pode andar em paralelo na mesma fase. **Parar e mostrar** pede uma escolha do Gustavo. `K` = `webapp/frontend/android/app/src/main/java/br/com/gustavo/makima`.

## Phase 1: Setup

- [ ] T001 Atualizar o Glance em `webapp/frontend/android/app/build.gradle`, conferir a versão mínima do Android e o cronômetro dentro do Glance, e registrar o resultado em `specs/098-widgets-agentes/research.md`
- [ ] T002 Atualizar no Laboratório (`webapp/frontend/src/pages/design/widgets/`) os três estilos de widget e a tela da galeria, em claro e escuro. **Parar e mostrar**

## Phase 2: Foundational

- [ ] T003 Ampliar a configuração com valores padrão para a antiga, em `K/widgets/WidgetStore.kt`, com teste JUnit que lê uma configuração de hoje
- [ ] T004 [P] Criar `K/widgets/WidgetCatalog.kt` e `webapp/frontend/src/widgets/catalog.ts`, com teste em `webapp/frontend/src/native/widgets.test.ts` que compara os ids
- [ ] T005 Registrar cada ação com estado e volta em `K/widgets/WidgetActions.kt` e `WidgetStore.kt`, no lugar do Desfazer único (FR-009, FR-012, FR-014)

## Phase 3: User Story 1 - Escolher e adicionar (P1) · Entrega 1

**Independent Test**: roteiro "Entrega 1", passos 1 e 2.

- [ ] T006 [US1] Acrescentar `installed`, `add`, `configure`, `refresh`, `actions` e `undo` em `K/WidgetBridgePlugin.java` e `webapp/frontend/src/native/widgets.ts`
- [ ] T007 [US1] Criar `webapp/frontend/src/widgets/Gallery.tsx` com Seus widgets, Explorar, filtros, fichas e instruções, e abri-la em Preferências (FR-001 a FR-004)
- [ ] T008 [US1] Publicar a prévia real no menu do Android 15 ou mais novo, com imagem nos outros, em `K/widgets/WidgetUpdater.kt` e `res/xml/widget_*_info.xml`

## Phase 4: User Story 2 - Do meu jeito (P1) · Entrega 1

**Independent Test**: roteiro "Entrega 1", passo 3.

- [ ] T009 [US2] Aplicar estilo, tema, identidade, transparência, título e retrato em `K/widgets/WidgetTheme.kt` e `WidgetCommon.kt` (FR-006)
- [ ] T010 [US2] Adaptar os cinco widgets ao espaço real em `K/widgets/{TaskWidgets,AgendaWidget,HabitWidgets,NamiWidget}.kt` (FR-007)
- [ ] T011 [US2] Criar `webapp/frontend/src/widgets/Editor.tsx` com prévia ao vivo, aviso sobre a cor do calendário e Desfazer, e abrir o mesmo editor pelo Android em `K/widgets/WidgetConfigActivity.kt` (FR-006, FR-008)

## Phase 5: User Story 3 - Confiar (P1) · Entrega 1

**Independent Test**: roteiro "Entrega 1", passos 4 a 6.

- [ ] T012 [US3] Mostrar enviando, falha, horário e botão de atualizar em `K/widgets/WidgetCommon.kt` (FR-009, FR-010)
- [ ] T013 [US3] Criar `POST /undo` com conflito em `webapp/backend/routers/widgets.py` e testar em `tests/test_widgets_router.py` (FR-013)
- [ ] T014 [US3] Criar `webapp/backend/widget_signal.py`, ligá-lo às gravações de tarefas, hábitos, foco e finanças, e tratar `widgets_changed` em `K/MakimaMessagingService.java`. Testar o limite de um por minuto (FR-011)
- [ ] T015 [US3] Criar `webapp/frontend/src/widgets/Actions.tsx` ("Feito pelos widgets") e limpar tudo ao sair da conta (FR-012, FR-014)
- [ ] T016 Conferir a Entrega 1 pelo `quickstart.md`, medir a bateria e **parar e mostrar**

## Phase 6: User Story 4 - Ver o dia (P2) · Entrega 2

**Independent Test**: roteiro "Entrega 2".

- [ ] T017 [US4] Criar `GET /day` e `GET /now` em `webapp/backend/widget_content.py`, reusando `hub_focus` e `hub_week`, com teste de que saúde sai sem título (FR-018, FR-019)
- [ ] T018 [P] [US4] Criar Meu dia e Agora em `K/widgets/DayWidgets.kt`
- [ ] T019 [P] [US4] Criar Captura rápida em `K/widgets/CaptureWidget.kt`, abrindo o Registrar na ação escolhida, com o botão de falar só se a voz da spec 099 já existir (FR-015)
- [ ] T020 [US4] Acrescentar criar no contexto, ordem e modo compacto aos widgets de Tarefas, Agenda e Hábitos que já existem em `K/widgets/` (FR-015)

## Phase 7: User Story 5 - Continuar (P2) · Entrega 3

**Independent Test**: roteiro "Entrega 3".

- [ ] T021 [US5] Criar as rotas de foco, continuar, estudo e nota em `webapp/backend/routers/widgets.py`, com testes de `409` e da pasta Privado
- [ ] T022 [P] [US5] Criar o widget Foco com cronômetro do sistema em `K/widgets/FocusWidget.kt` (FR-020)
- [ ] T023 [P] [US5] Criar Continuar e Estudar em `K/widgets/ContinueWidgets.kt`
- [ ] T024 [P] [US5] Criar Nota adesiva em `K/widgets/StickyNoteWidget.kt`
- [ ] T025 [US5] Fazer o widget da Nami nascer com valores ocultos em `K/widgets/NamiWidget.kt`, sem mudar os já instalados (FR-016, FR-005)

## Phase 8: User Story 6 - Outros agentes (P3) · Entrega 4

**Independent Test**: roteiro "Entrega 4".

- [ ] T026 [US6] Criar `GET /agent/{agent}` em `webapp/backend/widget_content.py`, com teste de que Violet e Maomao não respondem conteúdo
- [ ] T027 [P] [US6] Criar o widget Agente em `K/widgets/AgentWidget.kt` (FR-017)
- [ ] T028 [P] [US6] Criar Favoritos, com os fixados da conta e os atalhos privados, em `K/widgets/FavoritesWidget.kt` (FR-017)

## Phase 9: Fechamento (a cada entrega)

- [ ] T029 Atualizar `docs/planos/app_android/etapa-5-widgets.md`, `webapp/docs/{API,FRONTEND,FEATURE_MAP}.md` e o manual no Obsidian
- [ ] T030 Conferir acessibilidade, claro e escuro e o app antigo, e atualizar as tarefas #1165 e #1166 na Kaguya

## Dependencies

T001 → T003 a T005 → US1 → US2 → US3 → US4 e US5 (independentes) → US6.

**MVP**: Entrega 1.
