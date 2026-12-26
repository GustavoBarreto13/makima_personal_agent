---
description: "Tarefas do Yato no Design System"
---

# Tasks: Yato no Design System

**Input**: [spec.md](spec.md), [plan.md](plan.md). `P` = `webapp/frontend/src/pages/yato`.

**Tests**: desfazer, gasto com a Nami, estatísticas e endereços antigos.

## Phase 1: Setup

- [ ] T001 Levantar todas as funções de hoje em `specs/107-yato-ds/levantamento.md`
- [ ] T002 Perguntar a direção de arte e mostrar três propostas no Laboratório (`webapp/frontend/src/pages/design/`). **Parar e mostrar**

## Phase 2: Foundational · Entrega 1

- [ ] T003 [US2] Criar `deleted_at` em `agents/yato/schema_pg.sql` e filtrar em toda leitura de `agents/yato/tools.py`, com teste (FR-002)
- [ ] T004 [US2] Restaurar viagem, atividade e item, e desfazer checklist refeita e sobras em `agents/yato/tools.py`, com teste (FR-002)
- [ ] T005 [US1] Devolver gasto e lançamento juntos em `agents/yato/tools.py`, com teste de falha no meio (FR-003)
- [ ] T006 [US4] Criar `agents/yato/tools_stats.py`, com teste (FR-007)
- [ ] T007 Expor as rotas em `webapp/backend/routers/travel.py` e conferir as ferramentas do Hermes (FR-008)

## Phase 3: Telas · Entrega 2

- [ ] T008 [US1] Refazer `P/YatoShell.tsx` e o Início, com e sem viagem em andamento, mapa e gasto (FR-004, FR-005)
- [ ] T009 [US2] Refazer Viagens, Roteiro, Orçamento e Checklist em `P/screens/`, com o Desfazer (FR-006)
- [ ] T010 [US3] Refazer Mobilidade em `P/screens/`, com o dossiê e o protocolo que retoma no passo certo
- [ ] T011 [US4] Criar a página de Estatísticas em `P/screens/`
- [ ] T012 Conferir `levantamento.md` item a item no celular e no computador (FR-001). **Parar e mostrar**

## Phase 4: Fechamento

- [ ] T013 Apagar `yato.css` e peças antigas e remover `webapp/frontend/src/LegacyMobileFrame.tsx`, se a Mai já saiu dele
- [ ] T014 Atualizar `conformance.json`, `agents.json`, `agents/yato/AGENTS.md`, `docs/referencia/POSTGRES.md`, `webapp/docs/`, o manual e #1200 na Kaguya

## Dependencies

T001 → T002 (só as telas esperam a arte) → T003 a T007 → T008 a T012 → T013 e T014.
