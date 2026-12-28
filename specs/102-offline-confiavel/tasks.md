---
description: "Tarefas do uso sem internet"
---

# Tasks: Tudo sem internet

**Input**: [spec.md](spec.md), [plan.md](plan.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/api.md](contracts/api.md)

**Tests**: envio único, conflito, privacidade e troca de conta.

**Formato**: `[P]` pode andar em paralelo. `W` = `webapp/frontend/src`.

## Phase 1: Setup

- [X] T001 Medir tamanho e tempo da cópia por agente, listar rotas, filtros e gravações de cada um e testar pouco espaço e reinício no celular. Registrar em `specs/102-offline-confiavel/research.md`. **Parar e mostrar** o tamanho
- [X] T002 Desenhar no Laboratório (`W/pages/design/`) as marcas de estado, "dados de tal hora", a primeira cópia e a tela que precisa de internet. **Parar e mostrar**

## Phase 2: Foundational

- [X] T003 Criar `W/offline/vault.ts`: banco por conta, cifra, chave só depois da trava e apagar tudo, com teste (FR-007, FR-008, FR-010)
- [X] T004 Mover a fila para o cofre em `W/design/core/offlineQueue.ts`, com os estados novos e conversão da fila antiga, e testar com fila cheia (FR-012)
- [X] T005 Guardar o dono da chave, criar `GET /api/idempotency/{key}` em `webapp/backend/idempotency.py` e testar em `tests/test_idempotency.py` (FR-014)
- [X] T006 Criar `webapp/backend/offline_catalog.py` e `webapp/backend/routers/offline.py`, com teste de resposta igual à da tela, agente com erro e endereço recusado (FR-001, FR-005)

## Phase 3: User Story 1 - Consultar (P1) · Entrega 1

**Independent Test**: roteiro "Entrega 1", passo 1.

- [X] T007 [US1] Criar `W/offline/sync.ts` e `W/offline/reads.ts` e ligá-los a `W/lib/api.ts`, com cópia inicial que continua de onde parou (FR-001, FR-005)
- [X] T008 [US1] Incluir Hoje, Kaguya, Violet, Maomao e Nami em `webapp/backend/offline_catalog.py`, com teste de que diário e saúde não surgem em lugar novo (FR-001, FR-009)
- [X] T009 [US1] Mostrar a data dos dados e a tela "precisa de internet" em `W/design/ui/feedback.tsx` (FR-002, FR-003)

## Phase 4: User Story 2 - Registrar (P1) · Entrega 1

**Independent Test**: roteiro "Entrega 1", passos 2 e 3.

- [X] T010 [US2] Editar, cancelar e conferir envios em `W/lib/offlineWrites.ts`, com teste de queda, reinício e cancelamento tardio (FR-013, FR-014)
- [X] T011 [US2] Incluir os registros novos dos cinco agentes, com diário e nutrição, em `W/lib/offlineWrites.ts` e `webapp/backend/idempotency.py`, com teste de envio único (FR-011)
- [X] T012 [US2] Mostrar estados, causa, corrigir e tentar de novo em `W/offline/PendingWrites.tsx`, e a marca nos itens das listas (FR-012)

## Phase 5: User Stories 3 e 6 - Proteger e sair (P1, P2) · Entrega 1

**Independent Test**: roteiro "Entrega 1", passos 4 a 6.

- [X] T013 [US3] Apagar tudo na desconexão remota e na perda de acesso em `W/offline/vault.ts` e `W/native/tokenSession.ts`, com teste (FR-010)
- [X] T014 [US6] Criar `W/offline/LeaveGuard.tsx` com sincronizar, voltar ou descartar, com teste de troca de conta (FR-010, FR-017)
- [ ] T015 Conferir a Entrega 1 pelo `quickstart.md`, com inspeção dos arquivos do app, e **parar e mostrar**

## Phase 6: User Story 1 - Os outros agentes (P1) · Entrega 2

**Independent Test**: roteiro "Entrega 2", passos 1 e 2.

- [X] T016 [US1] Incluir Kurisu, Frieren, Akane, Marin, Mai, Futaba, Komi, Yato e Avisos em `webapp/backend/offline_catalog.py`
- [X] T017 [US2] Incluir os registros novos desses agentes em `W/lib/offlineWrites.ts` e `webapp/backend/idempotency.py` (FR-011)
- [X] T018 [US1] Levar os cartões ao cofre em `W/pages/kurisu/cards/offline/cardsDb.ts`, sem perder respostas pendentes, com teste (FR-007)
- [X] T019 [US1] Buscar por palavra em `W/offline/search.ts`, com as exclusões de hoje e teste (FR-004)

## Phase 7: User Story 5 - Espaço (P2) · Entrega 2

**Independent Test**: roteiro "Entrega 2", passo 3.

- [X] T020 [US5] Guardar fotos, capas e anexos com limite e Wi-Fi em `W/offline/files.ts`, com teste de quem sai primeiro (FR-006)
- [X] T021 [US5] Criar `W/offline/Storage.tsx` em Preferências, com espaço por agente, data, limite e limpar (FR-006)
- [ ] T022 Conferir a Entrega 2 pelo `quickstart.md` e **parar e mostrar**

## Phase 8: User Story 4 - Editar (P2) · Entrega 3

**Independent Test**: roteiro "Entrega 3".

- [X] T023 [P] [US4] Aceitar `base` nas edições de `agents/kaguya/` e `agents/nami/`, com teste de junção, `409` e nenhum lançamento a mais (FR-015, FR-016)
- [X] T024 [P] [US4] Aceitar `base` nas edições de `agents/journal/` e `agents/maomao/`, com teste de que nenhum texto se perde (FR-015, FR-016)
- [X] T025 [US4] Aceitar `base` nas edições comuns dos outros agentes, nos routers de `webapp/backend/routers/` (FR-011, FR-015)
- [X] T026 [US4] Incluir as edições na fila e criar `W/offline/CompareFields.tsx`, junto do `CompareNotes.tsx` atual (FR-015, FR-016)

## Phase 9: Fechamento (a cada entrega)

- [X] T027 Atualizar `docs/referencia/POSTGRES.md`, `webapp/docs/{API,FRONTEND,FEATURE_MAP}.md` e o manual no Obsidian
- [X] T028 Rodar as verificações de tela, conferir o `quickstart.md` e atualizar #1195 na Kaguya

## Depende do Gustavo

O código está pronto. Os "parar e mostrar" abertos acima também esperam o Gustavo.

- [ ] T029 Testar no celular o tempo da primeira cópia, pouco espaço e reinício (vem da T001)
- [ ] T030 Escolher no Laboratório as marcas de estado: A, B ou C. A A está no app (vem da T002)
- [ ] T031 Atualizar o manual no Obsidian, depois da `master` (a Kaguya já foi atualizada em 27/12) (vem da T027 e da T028)

## Dependencies

T001 a T006 → Entrega 1 → Entrega 2 → Entrega 3.

**MVP**: Entrega 1.
