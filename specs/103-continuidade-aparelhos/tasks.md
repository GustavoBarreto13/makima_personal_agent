---
description: "Tarefas da continuidade entre aparelhos"
---

# Tasks: Continuar entre o celular e o Windows

**Input**: [spec.md](spec.md), [plan.md](plan.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/api.md](contracts/api.md)

**Tests**: só respostas de envio, permissões, privacidade e aviso segurado.

## Phase 1: Setup

- [ ] T001 Conferir o leitor de PDF, o chat e o foco nos dois aparelhos e registrar em `specs/103-continuidade-aparelhos/research.md`

## Phase 2: Foundational

- [ ] T002 Criar a tabela e as colunas de `data-model.md` em `webapp/backend/schema_pg.sql`

## Phase 3: User Story 1 - Retomar (P1) · Entrega 1

**Independent Test**: roteiro "Entrega 1".

- [ ] T003 [US1] Criar `webapp/backend/resume.py` e as rotas em `webapp/backend/routers/devices.py`, com teste de item privado recusado em `tests/test_resume.py` (FR-001, FR-002)
- [ ] T004 [US1] Informar o ponto da nota, do PDF e da conversa em `webapp/frontend/src/pages/kurisu/` e `webapp/frontend/src/pages/makima/screens/Chat.tsx`
- [ ] T005 [US1] Criar `webapp/frontend/src/handoff/ResumeOffer.tsx`, que nunca move a tela sozinho, com teste (FR-001)
- [ ] T006 [US1] Corrigir o que T001 achar em foco, cartões, leituras, jogos e viagem, com teste de sessão única em `tests/` (FR-003)
- [ ] T007 Conferir a Entrega 1 e **parar e mostrar**

## Phase 4: User Story 2 - Enviar conteúdo (P1) · Entrega 2

**Independent Test**: roteiro "Entrega 2", primeira parte.

- [ ] T008 [US2] Ampliar `webapp/backend/handoff.py` com item da caixa, guardar e vencimento, e testar em `tests/test_handoff.py` (FR-004 a FR-007)
- [ ] T009 [US2] Criar `webapp/frontend/src/handoff/SendContent.tsx` e as respostas em `Handoff.tsx`, com título neutro para item privado
- [ ] T010 [US2] Avisar o celular por push silencioso em `scheduler/notify_channels.py` e no serviço de mensagens do app

## Phase 5: User Story 3 - Aparelhos (P2) · Entrega 2

**Independent Test**: roteiro "Entrega 2", segunda parte.

- [ ] T011 [US3] Criar `PATCH /api/devices/{id}`, cancelar pendências ao desconectar e mostrar tudo em `webapp/frontend/src/pages/makima/components/Devices.tsx`, com Desfazer (FR-008, FR-009)
- [ ] T012 Conferir a Entrega 2 e **parar e mostrar**

## Phase 6: User Story 4 - Um aviso só (P3) · Entrega 3

**Independent Test**: roteiro "Entrega 3".

- [ ] T013 [US4] Registrar o último uso só com a opção ligada e escolher o aparelho em `scheduler/notify_channels.py`, com teste do reenvio e da dúvida (FR-010)
- [ ] T014 [US4] Testar em `tests/test_notify_push.py` que, sem o Windows, tudo chega ao celular (FR-011)

## Phase 7: Fechamento (a cada entrega)

- [ ] T015 Atualizar `docs/referencia/POSTGRES.md`, `notifications/AGENTS.md`, `webapp/docs/{API,FRONTEND,FEATURE_MAP}.md` e o manual no Obsidian
- [ ] T016 Rodar as verificações de tela, conferir o `quickstart.md` e atualizar #1196 na Kaguya

## Dependencies

T001 e T002 → US1. US2 exige a spec 099 (entrega 1). US4 exige a spec 100 (entrega 4).

**MVP**: Entrega 1.
