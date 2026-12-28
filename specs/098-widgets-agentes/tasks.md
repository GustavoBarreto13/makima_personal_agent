---
description: "Tarefas dos widgets e da galeria"
---

# Tasks: Widgets dos agentes e galeria

**Input**: [spec.md](spec.md), [plan.md](plan.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/api.md](contracts/api.md), [contracts/ui.md](contracts/ui.md)

**Suavidade primeiro**: nenhum widget é publicado sem passar no "Roteiro de suavidade" do [quickstart.md](quickstart.md) (FR-010). Se faltar tempo, sai recurso, não suavidade.

**Tests**: só os que protegem gravação, Desfazer, privacidade e widgets já instalados.

**Formato**: `[P]` pode andar em paralelo na mesma fase. **Parar e mostrar** pede uma escolha do Gustavo. `K` = `webapp/frontend/android/app/src/main/java/br/com/gustavo/makima`.

## Phase 1: Setup

- [X] T001 Medir no celular do Gustavo, com um APK de teste, o tempo do toque ao redesenho, o tempo do toque ao teclado com o app fechado e a posição da lista. Atualizar o Glance em `webapp/frontend/android/app/build.gradle`, conferir a versão mínima do Android e o cronômetro, e registrar números e escolhas (D13) em `specs/098-widgets-agentes/research.md`
- [X] T002 Montar no Laboratório (`webapp/frontend/src/pages/design/widgets/`) os quatro principais no visual aprovado, em claro, escuro, pequeno e grande, seguindo `contracts/ui.md` (FR-040). **Parar e mostrar**

## Phase 2: Foundational - a base suave

- [X] T003 Ampliar a configuração com valores padrão para a antiga em `K/widgets/WidgetStore.kt`, com teste JUnit que lê uma configuração de hoje (FR-024, FR-025)
- [X] T004 Guardar cada ação com estado e volta em `K/widgets/WidgetStore.kt`, no lugar do Desfazer único de 8 segundos (FR-016, FR-020)
- [X] T005 Criar a fila de envio em `K/widgets/WidgetQueue.kt`, na ordem, com `Idempotency-Key`, dia e hora do toque e nova tentativa quando a internet volta. Ampliar `webapp/backend/idempotency.py` para `/api/widgets/*`, que hoje ficam de fora, e testar em `tests/test_widgets_router.py` (FR-002, FR-006, FR-037)
- [X] T006 Mudar `K/widgets/WidgetActions.kt` para tela primeiro: alterar o cache, redesenhar, enviar, deixar a linha concluída no lugar até o Desfazer acabar e devolver o item se o servidor recusar (FR-001, FR-038)
- [X] T007 Redesenhar só os widgets que mostram o item, sem buscar tudo de novo a cada toque, em `K/widgets/WidgetUpdater.kt`, que passa a atender os de `RemoteViews` e os de Glance (D23, FR-003, FR-005)
- [X] T008 Dar identificador fixo às linhas e aplicar o visual único (cartão, transparência, tema, 48 dp, linha de baixo sempre reservada, textos de `contracts/ui.md`) em `K/widgets/WidgetCommon.kt` e `WidgetTheme.kt`, com as peças de `RemoteViews` em `res/layout/widget_*.xml` (D23) (FR-004, FR-008, FR-009, FR-018, FR-039)

## Phase 3: User Story 1 - Captura rápida (P1) · Entrega 1

**Independent Test**: roteiro de suavidade e "Entrega 1", passo 2.

- [X] T009 [US1] Criar o widget com até quatro botões em `K/widgets/CaptureWidget.kt`, incluindo a Violet como botão opcional sem conteúdo (FR-011, FR-021)
- [X] T010 [US1] Abrir o campo com o teclado e guardar o rascunho em `K/widgets/CaptureActivity.kt` (D13), com as rotas `/capture` em `webapp/backend/routers/widgets.py` (FR-007, FR-012)

## Phase 4: User Story 2 - Tarefas (P1) · Entrega 1

**Independent Test**: roteiro de suavidade e "Entrega 1", passo 3.

- [X] T011 [US2] Criar `GET /day` em `webapp/backend/widget_content.py` e os filtros, detalhes e a marca de pagamento em `GET /tasks`, reusando `hub_focus`, `hub_week` e `hub_widgets`, com teste de que saúde sai sem título (FR-013, FR-021)
- [X] T012 [US2] Refazer `K/widgets/TaskWidgets.kt` em `RemoteViews`, mantendo o nome da classe (D1, D23), com Meu dia, grupos que recolhem, detalhes, linha do filtro e adicionar no contexto, **sem vermelho nem contagem de atraso** (FR-013, FR-014, FR-023, FR-026). Medir no celular o primeiro toque com o app fechado antes de seguir para a Agenda e a Maomao
- [X] T013 [US2] Pôr os filtros na tela de ajuste que já existe, `K/widgets/WidgetConfigActivity.kt` (FR-013)

## Phase 5: User Story 3 - Agenda (P1) · Entrega 1

**Independent Test**: roteiro de suavidade e "Entrega 1", passo 4.

- [X] T014 [US3] Acrescentar `month` a `GET /agenda` e retirar títulos privados em `webapp/backend/routers/widgets.py`, com teste (FR-015, FR-021)
- [X] T015 [US3] Refazer a lista em `K/widgets/AgendaWidget.kt`, em `RemoteViews` (D23): número e dia da semana em uma linha, blocos na largura toda, linha do agora, concluir tarefa e tamanho pequeno. O bloco "Atrasadas" já saiu na base suave (T003) (FR-014, FR-015, FR-023)
- [X] T016 [US3] Criar a visão de mês em `K/widgets/AgendaMonth.kt`, com toque abrindo o dia (FR-015)

## Phase 6: User Story 4 - Maomao (P1) · Entrega 1

**Independent Test**: roteiro de suavidade e "Entrega 1", passo 5.

- [X] T017 [US4] Criar `GET /care`, `POST /care/meal` e `POST /care/water` em `webapp/backend/widget_content.py` e `routers/widgets.py`, reusando `agents/maomao/tools.py`, que passa a aceitar a hora do registro, com teste de que a resposta só traz os campos permitidos e de que um envio atrasado cai no dia certo (FR-033, FR-034, FR-037)
- [X] T018 [US4] Criar `K/widgets/CareWidget.kt`, em `RemoteViews` (D23), com as refeições, a pergunta dentro do cartão, água, Pequena dose, Como estou e o modo neutro (FR-033, FR-035, FR-036)

## Phase 7: User Story 5 - Confiar (P1) · Entrega 1

**Independent Test**: "Entrega 1", passos 1 e 6 a 8.

- [X] T019 [US5] Criar `POST /undo` com conflito em `webapp/backend/routers/widgets.py` e testar em `tests/test_widgets_router.py` (FR-017)
- [X] T020 [US5] Criar `webapp/backend/widget_signal.py`, ligá-lo às gravações de tarefas, hábitos, foco, finanças e Maomao, e tratar `widgets_changed` em `K/MakimaMessagingService.java`. Testar o limite de um por minuto (FR-019)
- [ ] T021 [US5] Passar os quatro principais pelo roteiro de suavidade, medir a bateria, conferir a saída da conta e **parar e mostrar**. A entrega 2 só começa com o aceite do Gustavo (SC-005)

## Phase 8: User Story 6 - Galeria e ajustes (P2) · Entrega 2

**Independent Test**: roteiro "Entrega 2".

- [X] T022 [P] [US6] Criar `K/widgets/WidgetCatalog.kt` e `webapp/frontend/src/widgets/catalog.ts`, com teste em `webapp/frontend/src/native/widgets.test.ts` que compara os ids
- [X] T023 [US6] Acrescentar `installed`, `add`, `configure`, `refresh`, `actions` e `undo` em `K/WidgetBridgePlugin.java` e `webapp/frontend/src/native/widgets.ts` (FR-028)
- [X] T024 [US6] Criar `webapp/frontend/src/widgets/{Gallery,Editor,Actions}.tsx` e abri-los em Preferências, com aviso sobre a cor do calendário (FR-016, FR-022, FR-024, FR-027)
- [X] T025 [US6] Publicar a prévia no menu do Android em `K/widgets/WidgetUpdater.kt` e `webapp/frontend/android/app/src/main/res/xml/widget_*_info.xml` (FR-027)
- [X] T026 [US6] Levar Hábitos, um hábito e Nami ao visual novo em `K/widgets/{HabitWidgets,NamiWidget}.kt`, sem anel nem porcentagem nos hábitos e com a Nami nova nascendo oculta (FR-024, FR-031)

## Phase 9: User Story 7 - Começar e continuar (P2) · Entrega 3

**Independent Test**: roteiro de suavidade e "Entrega 3".

- [X] T027 [US7] Criar as rotas `/now`, `/focus` e `/continue` em `webapp/backend/widget_content.py` e `routers/widgets.py`, com teste de `409` e de saúde sem título
- [X] T028 [P] [US7] Criar o widget Agora, que vira cronômetro ao começar, em `K/widgets/NowWidget.kt` (FR-029)
- [X] T029 [P] [US7] Criar o widget Continuar em `K/widgets/ContinueWidget.kt` (FR-030)

## Phase 10: User Story 8 - Em espera (P3) · Entrega 4

- [ ] T030 [US8] Perguntar ao Gustavo se sente falta de Nota adesiva, Estudar, Agente ou Favoritos e, se sim, detalhar aqui só o que ele pedir (FR-032)

## Phase 11: Fechamento (a cada entrega)

- [X] T031 Atualizar `docs/planos/app_android/etapa-5-widgets.md`, `webapp/docs/{API,FRONTEND,FEATURE_MAP}.md` e o manual no Obsidian
- [ ] T032 Passar o roteiro de suavidade, conferir acessibilidade, claro e escuro e o app antigo, e atualizar as tarefas #1165 e #1166 na Kaguya (FR-010)

## Depende do Gustavo

O código está pronto. Os "parar e mostrar" abertos acima também esperam o Gustavo.

- [ ] T033 Medir no celular o primeiro toque do widget de Tarefas com o app fechado (vem da T012)
- [ ] T034 Atualizar o manual no Obsidian, depois da `master` (vem da T031)

## Dependencies

T001 → T002 → T003 a T008 → US1 e US2 (independentes) → US3 e US4 (independentes, depois da medida da T012) → US5 → aceite do Gustavo → US6 → US7 → US8.

**MVP**: a base suave com a Captura rápida.
