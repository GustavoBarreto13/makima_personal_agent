---
description: "Tarefas da Mai no Design System"
---

# Tasks: Mai no Design System

**Input**: [spec.md](spec.md), [plan.md](plan.md). `P` = `webapp/frontend/src/pages/mai`.

**Tests**: desfazer, progresso recalculado, estatísticas e endereços antigos.

## Phase 1: Setup

- [ ] T001 Levantar todas as funções de hoje em `specs/106-mai-ds/levantamento.md`
- [ ] T002 Perguntar a direção de arte e mostrar três propostas no Laboratório (`webapp/frontend/src/pages/design/`). **Parar e mostrar**

## Phase 2: Foundational · Entrega 1

- [ ] T003 Criar favoritos e `date_abandoned` em `agents/mai/schema_pg.sql` e `scripts/migrate_mai_ds.py`, com ensaio por padrão (FR-004)
- [ ] T004 [US1] Devolver `previous` e criar desfazer e restaurar em `agents/mai/tools.py`, com teste em `tests/` (FR-002)
- [ ] T005 [US1] Editar, apagar e devolver sessão com progresso recalculado em `agents/mai/tools.py`, com teste (FR-003)
- [ ] T006 [US3] Criar `agents/mai/tools_stats.py` no contrato comum, com teste contra contagem direta (FR-007)
- [ ] T007 Expor as rotas em `webapp/backend/routers/series.py` e conferir as ferramentas do Hermes (FR-008)

## Phase 3: Telas · Entrega 2

- [ ] T008 [US1] [US2] Refazer `P/MaiShell.tsx`, Início e registro de episódio (FR-005, FR-006)
- [ ] T009 [US2] Refazer Catálogo, Watchlist e Próximos em `P/screens/`, trazendo os favoritos do navegador uma vez
- [ ] T010 [US1] Refazer a tela da série em `P/screens/`, com temporadas, sessões, nota e anotações
- [ ] T011 [US3] Refazer Diário e Estatísticas em `P/screens/`
- [ ] T012 Conferir `levantamento.md` item a item no celular e no computador (FR-001). **Parar e mostrar**

## Phase 4: Fechamento

- [ ] T013 Apagar `mai.css` e peças antigas e tirar a Mai de `webapp/frontend/src/LegacyMobileFrame.tsx`
- [ ] T014 Rodar a migração em ensaio, mostrar e só aplicar em produção com autorização
- [ ] T015 Atualizar `conformance.json`, `agents.json`, `agents/mai/AGENTS.md`, `docs/referencia/POSTGRES.md`, `webapp/docs/`, o manual e #1200 na Kaguya

## Dependencies

T001 → T002 (só as telas esperam a arte) → T003 a T007 → T008 a T012 → T013 a T015.
