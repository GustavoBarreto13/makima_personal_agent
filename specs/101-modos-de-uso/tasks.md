---
description: "Tarefas dos modos de uso"
---

# Tasks: Modos de uso e baixa energia

**Input**: [spec.md](spec.md), [plan.md](plan.md), [research.md](research.md), [data-model.md](data-model.md)

**Tests**: só conversão das preferências, troca sem efeito nos dados, virada do dia e sugestão de lazer.

**Formato**: `[P]` pode andar em paralelo. `M` = `webapp/frontend/src/pages/makima`.

## Phase 1: Setup

- [ ] T001 Conferir em `webapp/backend/hub_pins.py` como mostrar um fixado que não vem da busca e registrar em `specs/101-modos-de-uso/research.md`
- [ ] T002 Desenhar no Laboratório (`webapp/frontend/src/pages/design/`) três formas de trocar de modo e a tela de Baixa energia. **Parar e mostrar**

## Phase 2: Foundational

- [ ] T003 Criar `M/modes.ts` com os padrões, a troca, o voltar e a conversão das preferências atuais (FR-001, FR-004, FR-005)
- [ ] T004 Testar em `M/modes.test.ts` a conversão, o Desfazer e a virada do dia em São Paulo

## Phase 3: User Story 1 - Trocar de modo (P1) · Entrega 1

**Independent Test**: roteiro "Entrega 1", passos 1 a 3.

- [ ] T005 [US1] Criar `M/components/ModePicker.tsx` com prévia e Desfazer, e usar o modo em `M/screens/Today.tsx` (FR-002, FR-003)
- [ ] T006 [US1] Fazer os atalhos do Registrar seguirem o modo em `webapp/frontend/src/quick/QuickSheet.tsx`, sem perder o rascunho

## Phase 4: User Story 2 - Pouca energia (P1) · Entrega 1

**Independent Test**: roteiro "Entrega 1", passos 4 e 5.

- [ ] T007 [US2] Trocar o Dia leve pelo modo Baixa energia em `M/screens/Today.tsx`, usando `hub_focus`, sem atrasos (FR-006)
- [ ] T008 [US2] Oferecer a redução de avisos com aceite e volta automática em `M/components/ModePicker.tsx`, só se a spec 100 estiver no ar (FR-007)
- [ ] T009 Conferir a Entrega 1 e **parar e mostrar**

## Phase 5: User Story 3 - Conteúdo próprio (P2) · Entrega 2

**Independent Test**: roteiro "Entrega 2", primeira parte.

- [ ] T010 [P] [US3] Criar `M/components/ProjectBlock.tsx` e `M/components/StudyBlock.tsx` com a escolha de projeto e caderno (FR-008)
- [ ] T011 [P] [US3] Criar `webapp/backend/leisure_pick.py` e `GET /api/hub/leisure`, com teste em `tests/test_leisure_pick.py`, e `M/components/LeisureBlock.tsx` (FR-009)
- [ ] T012 [P] [US3] Criar `M/components/TripBlock.tsx` com os dados do Yato (FR-010)
- [ ] T013 [US3] Conferir em `M/modes.test.ts` que nenhum modo inclui saúde ou diário (FR-014)

## Phase 6: User Story 4 - Montar o meu (P3) · Entrega 2

**Independent Test**: roteiro "Entrega 2", segunda parte.

- [ ] T014 [US4] Criar `M/components/ModeEditor.tsx` com criar, editar, restaurar, apagar e tamanho dos blocos (FR-011, FR-012)
- [ ] T015 [US4] Fixar formulário em `webapp/backend/hub_pins.py` e no painel Registrar (FR-013)
- [ ] T016 [US4] Vincular widgets a um modo, com aceite, em `M/components/ModeEditor.tsx`, só se a spec 098 estiver no ar (FR-007)

## Phase 7: Fechamento (a cada entrega)

- [ ] T017 Atualizar `webapp/docs/{API,FRONTEND,FEATURE_MAP}.md` e o manual no Obsidian
- [ ] T018 Rodar as verificações de tela, conferir o `quickstart.md` e atualizar #1194 na Kaguya

## Dependencies

T001 a T004 → US1 → US2 → US3 → US4. T008 depende da spec 100 e T016, da 098. Sem elas, o resto entrega igual.

**MVP**: Entrega 1.
