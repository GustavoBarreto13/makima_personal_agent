---
description: "Tarefas das telas dos agentes no celular"
---

# Tasks: Telas dos agentes no celular

**Input**: [spec.md](spec.md), [plan.md](plan.md)

**Tests**: só rascunho, descarte e saída da conta.

**Cada agente**: levantar o que falta, mostrar antes e depois, aplicar FR-001 a FR-008 e conferir FR-010. `P` = `webapp/frontend/src/pages`.

## Phase 1: Foundational

- [X] T001 Levantar formulários, primeira tela, filtros e capas dos 10 agentes e registrar a lista em `specs/105-telas-no-celular/levantamento.md`. **Parar e mostrar** a divisão dos campos
- [X] T002 Ampliar `webapp/frontend/src/lib/useFormDraft.ts` para item em edição, com teste em `drafts.test.ts` de item mudado, conta, descarte e saída (FR-001, FR-009)
- [X] T003 Criar `MoreFields` em `webapp/frontend/src/design/ui/form.tsx` e mostrar em `/design` (FR-002, FR-003)
- [X] T004 Criar `Cover` em `webapp/frontend/src/design/ui/item.tsx`, com espaço reservado, tamanho e alternativa (FR-006)

## Phase 2: Entrega 1

- [X] T005 [US1] [US2] Kaguya em `P/kaguya/`: hábito, meta, projeto e compromisso
- [X] T006 [US1] [US2] Nami em `P/nami/`: transferência, recorrente, compra e pagamento, com o resumo protegido
- [X] T007 [US1] [US2] Kurisu em `P/kurisu/`: flashcard, link e propriedades
- [ ] T008 Conferir pelo `quickstart.md` e **parar e mostrar**

## Phase 3: Entrega 2

- [X] T009 [US1] [US2] [US3] Frieren em `P/frieren/`: leitura, livro e resenha
- [X] T010 [US1] [US2] [US3] Marin em `P/marin/`: episódio, anime e lista
- [X] T011 [US1] [US2] [US3] Akane em `P/akane/`: sessão, filme e lista
- [X] T012 [US1] [US2] [US3] Futaba em `P/futaba/`: sessão, jogo e progresso
- [X] T013 [US3] Atualizar só o item salvo nas listas de `P/{frieren,marin,akane,futaba}/` (FR-007) e medir os dados baixados antes e depois (SC-004)
- [ ] T014 Conferir e **parar e mostrar**

## Phase 4: Entrega 3

- [X] T015 [US1] [US2] Komi em `P/komi/`: interação, contato e data
- [X] T016 [US1] [US2] Violet em `P/violet/`: não dito e registro emocional. Escrever e cartas já salvam sozinhas: só conferir
- [X] T017 [US1] [US2] Maomao em `P/maomao/`: refeição, sintoma, receita e freezer, com rascunho protegido (FR-009)
- [ ] T018 Conferir e **parar e mostrar**

## Phase 5: Fechamento (a cada entrega)

- [X] T019 Atualizar `webapp/docs/{DESIGN_SYSTEM,FRONTEND,FEATURE_MAP}.md`, `conformance.json` e o manual no Obsidian
- [X] T020 Rodar `impeccable detect` e `npm run audit:design` e atualizar #1160 na Kaguya

## Depende do Gustavo

O código está pronto. Os "parar e mostrar" abertos acima também esperam o Gustavo.

- [ ] T021 Atualizar o manual no Obsidian, depois da `master` (a Kaguya já foi atualizada em 27/12) (vem da T019 e da T020)

## Dependencies

T001 a T004 → Entregas 1, 2 e 3, nesta ordem. Dentro de cada uma, um agente por vez.

**MVP**: Entrega 1.
