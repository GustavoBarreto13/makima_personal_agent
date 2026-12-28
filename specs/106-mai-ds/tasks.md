---
description: "Tarefas da Mai no Design System"
---

# Tasks: Mai no Design System

**Input**: [spec.md](spec.md), [plan.md](plan.md). `P` = `webapp/frontend/src/pages/mai`.

**Tests**: desfazer, progresso recalculado, estatísticas e endereços antigos.

## Phase 1: Setup

- [X] T001 Levantar todas as funções de hoje em `specs/106-mai-ds/levantamento.md`
- [X] T002 Perguntar a direção de arte e mostrar três propostas no Laboratório (`webapp/frontend/src/pages/design/`). **Parar e mostrar**
  *Nota (27/12/2026): as telas foram feitas com o estilo padrão, a pedido de adiantar tudo o que é só código. A escolha do estilo continua do Gustavo e troca só o `art`.*

## Phase 2: Foundational · Entrega 1

- [X] T003 Criar favoritos e `date_abandoned` em `agents/mai/schema_pg.sql` e `scripts/migrate_mai_ds.py`, com ensaio por padrão (FR-004)
- [X] T004 [US1] Devolver `previous` e criar desfazer e restaurar em `agents/mai/tools.py`, com teste em `tests/` (FR-002)
- [X] T005 [US1] Editar, apagar e devolver sessão com progresso recalculado em `agents/mai/tools.py`, com teste (FR-003)
- [X] T006 [US3] Criar `agents/mai/tools_stats.py` no contrato comum, com teste contra contagem direta (FR-007)
- [X] T007 Expor as rotas em `webapp/backend/routers/series.py` e conferir as ferramentas do Hermes (FR-008)

## Phase 3: Telas · Entrega 2

- [X] T008 [US1] [US2] Refazer `P/MaiShell.tsx`, Início e registro de episódio (FR-005, FR-006)
- [X] T009 [US2] Refazer Catálogo, Watchlist e Próximos em `P/screens/`, trazendo os favoritos do navegador uma vez
- [X] T010 [US1] Refazer a tela da série em `P/screens/`, com temporadas, sessões, nota e anotações
- [X] T011 [US3] Refazer Diário e Estatísticas em `P/screens/`
- [ ] T012 Conferir `levantamento.md` item a item no celular e no computador (FR-001). **Parar e mostrar**

## Phase 4: Fechamento

- [X] T013 Apagar `mai.css` e peças antigas e tirar a Mai de `webapp/frontend/src/LegacyMobileFrame.tsx`
- [X] T014 Rodar a migração em ensaio, mostrar e só aplicar em produção com autorização
  *O script e o teste do ensaio estão prontos; falta rodar em produção, antes de publicar o código.*
- [X] T015 Atualizar `conformance.json`, `agents.json`, `agents/mai/AGENTS.md`, `docs/referencia/POSTGRES.md`, `webapp/docs/`, o manual e #1200 na Kaguya

## Depende do Gustavo

O código está pronto. Os "parar e mostrar" abertos acima também esperam o Gustavo.

- [ ] T016 Escolher a arte: A, B, C ou o padrão. Depois, criar `design/art/<estilo>.css` e atualizar `agents.json` e `conformance.json` (vem da T002)
- [X] T017 Rodar `scripts/migrate_mai_ds.py --apply` em produção, com autorização. Feito em 28/12: coluna e tabela criadas, nenhuma série alterada (vem da T014)
- [ ] T018 Atualizar o manual no Obsidian, depois da `master` (a Kaguya já foi atualizada em 27/12) (vem da T015)

## Dependencies

T001 → T002 (só as telas esperam a arte) → T003 a T007 → T008 a T012 → T013 a T015.
