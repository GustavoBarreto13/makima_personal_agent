---
description: "Tarefas dos experimentos no Android"
---

# Tasks: Experimentos no Android

**Input**: [spec.md](spec.md), [plan.md](plan.md), [research.md](research.md)

**Tests**: só o motor das rotinas, os códigos de etiqueta e a lista de ações do Tasker.

**Portão** = parar, explicar e esperar o "sim" do Gustavo. `K` = `webapp/frontend/android/app/src/main/java/br/com/gustavo/makima`.

## Phase 1: Foundational

- [X] T001 Criar `webapp/frontend/src/experiments/registry.ts` e `Experiments.tsx` em Preferências, com explicação, ligar, desligar e apagar (FR-001 a FR-003)

## Phase 2: User Story 1 - Rotinas (P1)

**Independent Test**: linha "Rotinas" do roteiro.

- [ ] T002 [US1] **Portão**: mostrar as três rotinas no Laboratório (`webapp/frontend/src/pages/design/`). Desenho pronto em 27/12, à espera do "sim"
- [ ] T003 [US1] Levar `webapp/frontend/src/routines/` ao Android, sem programa nem mini janela, e testar em `run.test.ts` parar, desfazer e foco ativo (FR-004, FR-005)
- [ ] T004 [US1] Criar Sair de casa em `webapp/frontend/src/routines/presets.ts` e ajustar Estudo e Encerrar o dia, com redução de avisos só se a spec 100 estiver no ar
- [ ] T005 [US1] Medir, conversar após 14 dias e registrar na Kaguya (FR-012, FR-013)

## Phase 3: User Story 2 - NFC (P2)

**Independent Test**: linha "NFC".

- [ ] T006 [US2] **Portão**
- [ ] T007 [US2] Gravar e ler etiquetas em `K/experiments/NfcTags.kt`, com códigos em `webapp/frontend/src/experiments/tags.ts` e teste de código desconhecido (FR-006)
- [ ] T008 [US2] Medir, conversar e registrar

## Phase 4: User Story 3 - Bolha e assistente (P3)

**Independent Test**: linha "Bolha e assistente".

- [ ] T009 [US3] **Portão**, com o aviso de que o assistente atual é trocado
- [ ] T010 [P] [US3] Abrir a conversa em bolha em `K/experiments/ChatBubble.kt` (FR-007)
- [ ] T011 [P] [US3] Atender o gesto de assistente em `K/experiments/AssistActivity.kt`, descartando o conteúdo da tela (FR-008)
- [ ] T012 [US3] Medir, conversar e registrar

## Phase 5: User Story 4 - Relógio (P3)

**Independent Test**: linha "Relógio".

- [ ] T013 [US4] **Portão**. Depois, ajustar texto e botões dos avisos para o relógio em `K/MakimaMessagingService.java` (FR-009)
- [ ] T014 [US4] **Portão** para um app no relógio, com desenho e esforço apresentados. Se sim, abrir uma spec própria
- [ ] T015 [US4] Medir, conversar e registrar

## Phase 6: User Story 5 - Lugares (P4)

**Independent Test**: linha "Lugares".

- [ ] T016 [US5] **Portão**, com a permissão explicada
- [ ] T017 [US5] Cadastrar lugares e receber a chegada em `K/experiments/Places.kt`, sem enviar posição (FR-010)
- [ ] T018 [US5] Medir, conversar e registrar

## Phase 7: User Story 6 - Tasker (P4)

**Independent Test**: linha "Tasker".

- [ ] T019 [US6] **Portão**
- [ ] T020 [US6] Criar `K/experiments/TaskerReceiver.kt` com chave, ações liberadas e registro, com teste de recusa (FR-011)
- [ ] T021 [US6] Medir, conversar e registrar

## Phase 8: Fechamento (a cada experimento mantido)

- [ ] T022 Atualizar `webapp/docs/{FRONTEND,FEATURE_MAP}.md`, o manual no Obsidian e #1197 na Kaguya. Remover o código do que foi encerrado

## Dependencies

T001 → US1. Os demais são independentes, um por vez. US2, US3 e US6 usam a checagem de links da spec 100. US4 usa os botões de aviso da 100.

**MVP**: US1.
