---
description: "Tarefas de avisos, acesso e proteção no Android"
---

# Tasks: Avisos, acesso rápido e proteção no Android

**Input**: [spec.md](spec.md), [plan.md](plan.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/api.md](contracts/api.md)

**Tests**: só gravação única, retirada de aviso, links, código próprio e vazamento de área protegida.

**Formato**: `[P]` pode andar em paralelo. `K` = `webapp/frontend/android/app/src/main/java/br/com/gustavo/makima`.

## Phase 1: Setup

- [ ] T001 Protótipo no celular do Gustavo: aviso com cronômetro regressivo, destaque do Android e alarme com o app fechado. Registrar em `specs/100-android-avisos-acesso/research.md`
- [X] T002 Criar a tabela e as colunas de `data-model.md` em `notifications/schema_pg.sql`, `webapp/backend/schema_pg.sql` e `agents/kaguya/schema_tasks_pg.sql`, todas opcionais

## Phase 2: Foundational

- [X] T003 Levar os push silenciosos `focus_changed` e `notice_done` de `scheduler/notify_channels.py` até `K/MakimaMessagingService.java`
- [X] T004 Criar o ponto único "este agente está liberado?" em `webapp/frontend/src/native/protection.ts` e `K/ProtectionPlugin.kt`

## Phase 3: User Story 6 - Um código só da Makima (P1) · Entrega 1

**Independent Test**: roteiro "Entrega 1", passo 1.

- [X] T005 [US6] Desenhar no Laboratório (`webapp/frontend/src/pages/design/`) a tela de entrada com PIN, padrão e senha, e a criação do código. **Parar e mostrar**
- [X] T006 [US6] Criar, conferir, esperar após erros, trocar e recuperar em `K/ProtectionPlugin.kt`, com teste de que o código não é gravado legível e a espera sobrevive a reinício (FR-024, FR-027, FR-028, FR-030)
- [X] T007 [US6] Criar `webapp/frontend/src/native/CodePad.tsx` e `PatternPad.tsx` e usá-los em `webapp/frontend/src/native/AppLock.tsx`, sem aceitar o PIN do celular, com teste (FR-025, FR-026)
- [X] T008 [US6] Pedir o código após reinício, a cada 3 dias e com digital nova em `K/ProtectionPlugin.kt` e `webapp/frontend/src/native/appLockRules.ts`, com teste da regra (FR-029, FR-032)
- [X] T009 [US6] Liberar por outro aparelho em `webapp/backend/routers/devices.py` e `webapp/frontend/src/pages/makima/components/Devices.tsx`, com teste de uso único, prazo e conta (FR-031)

## Phase 4: User Story 3 - Trancar o que é meu (P1) · Entrega 1

**Independent Test**: roteiro "Entrega 1", passo 2.

- [X] T010 [US3] Trancar rotas de agente protegido em `webapp/frontend/src/native/AppLock.tsx`, com o código próprio, cancelamento e nova trava após 2 minutos, e testar a regra (FR-019, FR-021)
- [X] T011 [US3] Aceitar `hide` em busca, fixados, Hoje e histórico em `webapp/backend/routers/hub.py`, `hub_search.py` e `hub_pins.py`, com teste de que nem a contagem sai (FR-020)
- [X] T012 [US3] Deixar avisos, widgets e compartilhamento neutros para área protegida em `K/MakimaMessagingService.java`, `K/widgets/WidgetCommon.kt` e `webapp/frontend/src/native/share.ts` (FR-020)
- [X] T013 [P] [US3] Incluir Maomao e Lucy em `webapp/frontend/src/native/privacy.ts` e ampliar o teste (FR-023)
- [X] T014 [US3] Criar a tela de Segurança em `webapp/frontend/src/native/Security.tsx`, aberta por Preferências, com o código próprio, a sugestão de agentes e a trava para desligar (FR-022)
- [ ] T015 Conferir a Entrega 1 e **parar e mostrar**

## Phase 5: User Story 1 - Resolver pelo aviso (P1) · Entrega 2

**Independent Test**: roteiro "Entrega 2", passos 1 e 2.

- [X] T016 [US1] Acrescentar as ações novas em `webapp/backend/push_actions.py` e `webapp/backend/routers/push_actions.py`, conferindo o estado antes, e testar item já resolvido e toque duplo (FR-001, FR-002, FR-005)
- [X] T017 [US1] Gravar `subject`, `resolved_at` e `remind_at` em `notifications/store.py`, retirar o aviso nos outros aparelhos e lembrar uma vez, com teste (FR-003, FR-004, FR-006)
- [X] T018 [US1] Desenhar os botões por agente em `K/MakimaMessagingService.java`, `K/PushActionReceiver.java` e `K/PushReplyWorker.kt`

## Phase 6: User Story 2 - Acompanhar o foco (P1) · Entrega 2

**Independent Test**: roteiro "Entrega 2", passos 3 a 5.

- [X] T019 [US2] Criar o aviso fixo e o alarme em `K/focus/FocusNotice.kt` e `K/focus/FocusAlarmReceiver.kt`, com a ponte `webapp/frontend/src/native/focusNotice.ts` (FR-010 a FR-012)
- [X] T020 [US2] Avisar mudanças de foco em `agents/kaguya/tools_focus.py` e atualizar o aviso (FR-011)
- [X] T021 [US2] Aceitar a atividade no foco e oferecer o registro no fim em `agents/kaguya/tools_focus.py` e na tela de foco da Kaguya, com teste (FR-013)
- [ ] T022 Conferir a Entrega 2 e **parar e mostrar**

## Phase 7: User Story 4 - Chegar em um toque (P2) · Entrega 3

**Independent Test**: roteiro "Entrega 3".

- [X] T023 [US4] Ampliar `webapp/frontend/src/lib/deepLink.ts` com os links novos e a explicação do desconhecido, com teste dos links antigos (FR-017, FR-018)
- [X] T024 [P] [US4] Criar os seis blocos em `K/tiles/` e no `AndroidManifest.xml` (FR-014)
- [X] T025 [P] [US4] Criar `K/ShortcutsPlugin.kt`, a ação "Fixar na tela inicial" e a escolha dos atalhos do ícone (FR-015, FR-016)

## Phase 8: User Story 5 - Central mais fácil (P3) · Entrega 4

**Independent Test**: roteiro "Entrega 4".

- [X] T026 [US5] Criar preferências e silêncio por aparelho em `notifications/prefs.py`, `webapp/backend/routers/notifications.py` e `scheduler/notify_channels.py`, com teste de que nenhum outro canal compensa (FR-008, FR-009)
- [X] T027 [US5] Agrupar por assunto, destacar decisões e filtrar em `webapp/frontend/src/pages/avisos/screens/Inbox.tsx` (FR-007)

## Phase 9: Fechamento (a cada entrega)

- [X] T028 Atualizar `docs/referencia/POSTGRES.md`, `notifications/AGENTS.md`, `webapp/docs/{API,FRONTEND,FEATURE_MAP}.md` e o manual no Obsidian
- [X] T029 Rodar as verificações de tela, conferir o `quickstart.md` e atualizar #1192 e #1193 na Kaguya

## Depende do Gustavo

O código está pronto. Os "parar e mostrar" abertos acima também esperam o Gustavo.

- [ ] T030 Escolher no Laboratório a tela de entrada: A, B ou C. A A está no app (vem da T005)
- [ ] T031 Atualizar o manual no Obsidian, depois da `master` (a Kaguya já foi atualizada em 27/12) (vem da T028 e da T029)

## Dependencies

T001 a T004 → US6 → US3 → US1 e US2 → US4 → US5. O bloco Falar (T024) só aparece se a spec 099, entrega 4, estiver pronta.

**MVP**: Entrega 1 e, em seguida, Entrega 2.
