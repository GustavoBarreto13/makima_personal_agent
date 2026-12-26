---
description: "Tarefas do Mobile Rework, uso diário"
---

# Tasks: Mobile Rework, uso diário

**Input**: `specs/097-mobile-rework/` ([spec.md](spec.md), [plan.md](plan.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/](contracts/))

**Tests**: só os que protegem gravação, Desfazer, privacidade e acesso às telas (regra 5 do `AGENTS.md`). São 7 tarefas de teste no total, com até 40 testes por entrega.

**Formato**: `[P]` pode andar em paralelo com as outras `[P]` da mesma fase. `[USn]` é a história da spec.

**Marcos**: cada entrega termina com conferência e PR próprio. **Parar e mostrar** indica uma escolha do Gustavo.

---

## Phase 1: Setup

- [X] T001 Criar a tabela `quick_captures`, idempotente, em `webapp/backend/schema_pg.sql`, conforme `data-model.md`
- [X] T002 Montar no Laboratório três direções do painel Registrar, em claro e escuro, 390 px, em `webapp/frontend/src/pages/design/`. **Parar e mostrar** para escolher uma. Escolhida em 25/12/2026: **B, Barra**

---

## Phase 2: Foundational

**O painel e os rascunhos dependem destas peças.**

- [X] T003 Generalizar `ShellExtrasProvider` para também receber camadas globais, desenhadas dentro de `OverlayRootContext`, em `webapp/frontend/src/design/ui/shell.tsx`
- [X] T004 Publicar a ação principal do agente aberto num registro lido de fora, com `primary.capture` (padrão `true`), em `webapp/frontend/src/design/headless/shellPrimary.ts` e `webapp/frontend/src/design/ui/shell.tsx`
- [X] T005 [P] Criar `webapp/frontend/src/lib/drafts.ts` (salvar, ler, apagar e apagar por conta) e chamar a limpeza ao sair da conta em `webapp/frontend/src/App.tsx`
- [X] T006 [P] Permitir cancelar um item da fila pelo id em `webapp/frontend/src/lib/offlineWrites.ts`

---

## Phase 3: User Story 1 - Registrar de qualquer tela (P1) · Entrega 1

**Goal**: abrir o painel em qualquer agente e salvar tarefa, despesa, receita ou nota sem sair da tela.

**Independent Test**: roteiro "Entrega 1", passos 1 a 5, de `quickstart.md`.

- [X] T007 [US1] Ampliar `parse_line` em `webapp/backend/universal_capture.py`: valor no começo como despesa, dias da semana, tipo `note`, `choices` na dúvida, `open` para mídia, `chat` para pedido livre e regra de saúde (FR-006 a FR-008, FR-010, FR-011)
- [X] T008 [US1] Ampliar `tests/test_universal_capture.py` com as 20 frases de SC-002, incluindo "32 almoço Nubank", "3 maçãs", "comprar remédio amanhã" (tarefa) e "dor de barriga depois do almoço" (Maomao, nunca Chat)
- [X] T009 [US1] Resolver conta, cartão e categoria no `POST /capture/parse` com as contas da Nami e `suggest_entry`, em `webapp/backend/routers/hub.py`
- [X] T010 [US1] Criar `webapp/backend/capture_store.py` com a linha `pending`, a passagem para `saved`, a adoção de item igual no reenvio e a limpeza de 30 dias
- [X] T011 [US1] Ampliar `POST /capture/commit` em `webapp/backend/routers/hub.py`: `kind: "note"` por `create_note`, conta e cartão na despesa, `capture_id` e `href` na resposta, sem quebrar o cliente antigo
- [X] T012 [P] [US1] Criar o cliente `webapp/frontend/src/quick/quickApi.ts` e os tipos em `webapp/frontend/src/quick/types.ts`, conforme `contracts/api.md`
- [X] T013 [US1] Extrair o formulário de `webapp/frontend/src/pages/makima/components/UniversalCapture.tsx` para `webapp/frontend/src/quick/CaptureForm.tsx`, com prévia automática ao parar de digitar, nota, conta, pergunta de dúvida, campo faltante, rascunho e trava de toque duplo. O Hoje passa a usar o componente novo
- [X] T014 [US1] Criar `webapp/frontend/src/quick/QuickSheet.tsx` e `QuickProvider.tsx`: painel inferior com ação do agente em primeiro, até 6 atalhos editáveis, "Todas as ações" e ida ao Chat só com toque explícito (FR-001 a FR-005, FR-010)
- [X] T015 [US1] Entender `?registrar=1` uma única vez no `AppShell` em `webapp/frontend/src/design/ui/shell.tsx` e na Mai em `webapp/frontend/src/pages/mai/MaiShell.tsx`, e atualizar `QUICK_ACTIONS` em `webapp/frontend/src/pages/makima/lib.ts`
- [X] T016 [US1] Ligar `QuickProvider` e o botão Registrar ao lado do sino em `webapp/frontend/src/App.tsx`, conferindo o espaço do topo em 360 px

**Checkpoint**: registrar de qualquer agente do Design System funciona com a navegação atual.

---

## Phase 4: User Story 2 - Corrigir e desfazer depois (P1) · Entrega 1

**Goal**: ver, corrigir, desfazer e refazer registros dos últimos 30 dias.

**Independent Test**: roteiro "Entrega 1", passos 6 e 7, de `quickstart.md`.

- [X] T017 [P] [US2] Criar `restore_transaction` em `agents/nami/tools.py`, só para lançamento simples, recusando o ligado a empréstimo ou dívida
- [X] T018 [US2] Acrescentar em `webapp/backend/capture_store.py` histórico, edição com `previous`, desfazer, refazer e comparação de campos para o conflito (FR-012 a FR-016)
- [X] T019 [US2] Expor `GET /capture/history`, `GET /capture/{id}`, `PATCH /capture/{id}`, `/undo` e `/redo` em `webapp/backend/routers/hub.py`, mantendo `POST /capture/undo`
- [X] T020 [US2] Testar em `tests/test_quick_captures.py`: reenvio gera um registro só, linha `pending` adota o item já criado, desfazer e refazer repetidos, conflito `409` e `force`, e registro de outra conta invisível
- [X] T021 [US2] Criar `webapp/frontend/src/quick/Recents.tsx`: 3 recentes e "ver todos", Editar, Desfazer, Refazer, revisão do conflito, valores ocultos no modo discreto e itens da fila com Cancelar
- [X] T022 [US2] Fazer o toast de salvo desfazer pelo `capture_id` em `webapp/frontend/src/quick/CaptureForm.tsx`, e cancelar o item na fila e avisar o servidor quando ainda não foi enviado

**Checkpoint**: Entrega 1 pronta. Rodar T053 a T055 e abrir o PR.

T053 a T055 na Entrega 1 (25/12/2026): feitas, menos o leitor de tela num aparelho real e o manual no Obsidian, que só recebe o que já está na `master`.

---

## Phase 5: User Story 3 - Mesma barra em todo o app (P2) · Entrega 2

**Goal**: barra idêntica em todos os agentes, seções no topo e a biblioteca Apps.

**Independent Test**: roteiro "Entrega 2", passos 1, 2 e 5, de `quickstart.md`.

- [X] T023 [US3] Montar no Laboratório três direções da barra com a faixa de seções em `webapp/frontend/src/pages/design/`. **Parar e mostrar** para escolher uma
- [X] T024 [US3] Criar `webapp/frontend/src/design/ui/mobile-nav.tsx` (`MobileNav`), mantendo a classe `.ds-bottomnav`, conforme `contracts/ui.md`
- [X] T025 [US3] Criar `SectionTabs` em `webapp/frontend/src/design/ui/shell.tsx`, com todas as seções do agente e os `mobileTabs` primeiro
- [X] T026 [US3] Dar um botão de menu ao cabeçalho das notas do Caderno e retirar a dependência de `onMore` em `webapp/frontend/src/pages/kurisu/KurisuShell.tsx`
- [X] T027 [US3] Trocar a barra antiga e o botão flutuante pela barra nova em `webapp/frontend/src/design/ui/shell.tsx` e `components.css`, esconder no celular o Registrar do topo e a lupa, e ajustar a posição dos toasts em `webapp/frontend/src/design/ui/feedback.tsx`
- [X] T028 [US3] Remover as regras de `.ds-fab` e corrigir os espaços inferiores em `violet.css`, `kurisu.css`, `cards.css`, `futaba.css`, `nami.css`, `makima.css` e `avisos.css`, em `webapp/frontend/src/pages/`
- [X] T029 [P] [US3] Marcar `capture: false` em "Marcar tudo como lido" e levá-lo ao topo da tela em `webapp/frontend/src/pages/avisos/AvisosShell.tsx`
- [X] T030 [P] [US3] Mudar o texto da escolha de abas da Kaguya para "ordem das seções no topo", mantendo a preferência salva, em `webapp/frontend/src/pages/kaguya/screens/Settings.tsx`
- [X] T031 [US3] Criar `LegacyMobileFrame` em `webapp/frontend/src/LegacyMobileFrame.tsx` e envolver Mai e Yato em `webapp/frontend/src/App.tsx`
- [X] T032 [US3] Passar a navegação própria para a faixa do topo no celular, sem mudar o visual das telas, em `webapp/frontend/src/pages/mai/mai.css` e `webapp/frontend/src/pages/yato/yato.css`
- [X] T033 [US3] Criar `webapp/frontend/src/lib/navMemory.ts` e usá-lo na barra, em Apps e na linha visível do editor de notas (FR-022). Apagar essa memória ao sair da conta, em `endSession` de `webapp/frontend/src/App.tsx`
- [X] T034 [US3] Transformar `webapp/frontend/src/pages/makima/screens/Agents.tsx` em Apps: favoritos no topo, categorias, busca por nome ou ação, lista ou grade, ordem editável e menu visível por agente (FR-020, FR-021)
- [X] T035 [US3] Acrescentar a escolha da página inicial, aplicada só ao abrir o app no endereço `/`, em `webapp/frontend/src/pages/makima/MakimaShell.tsx` (FR-023)
- [X] T036 [US3] Testar em `webapp/frontend/src/design/ui/ui.test.tsx` que toda seção do menu está na faixa, que a barra tem os cinco itens que não há segundo botão de registro e que os endereços antigos do Hub (`#hoje`, `#conversar`, `#conversar/aviso-N`, `#agentes`) abrem o mesmo destino (FR-024)

---

## Phase 6: User Story 4 - Não perder o que estava fazendo (P2) · Entrega 2

**Goal**: rascunho, posição e botões preservados em interrupções.

**Independent Test**: roteiro "Entrega 2", passos 3, 4 e 6, de `quickstart.md`.

- [X] T037 [P] [US4] Guardar e oferecer o rascunho da tarefa em `webapp/frontend/src/pages/kaguya/components/NewTaskModal.tsx`
- [X] T038 [P] [US4] Guardar e oferecer o rascunho do lançamento em `webapp/frontend/src/pages/nami/components/EntryForm.tsx`
- [X] T039 [US4] Manter filtros e rolagem ao abrir um item e voltar nas listas de tarefas, lançamentos e notas, usando `webapp/frontend/src/lib/navMemory.ts`
- [X] T040 [US4] Fixar a barra de ações dos formulários curtos acima do teclado com `useKeyboardInset`, em `webapp/frontend/src/design/ui/overlay.tsx`, conferindo 360 px e fonte a 130%
- [X] T041 [US4] Conferir em `webapp/frontend/src/native/backButton.ts` que o Voltar fecha teclado, painel e detalhe nessa ordem com o painel novo, corrigindo se preciso
- [X] T042 [US4] Mostrar "Atualizado às HH:MM" quando a atualização falha e já há dados, a partir de `useLoad` em `webapp/frontend/src/pages/makima/lib.ts`, no Hoje e em Apps (FR-029)
- [X] T043 [US4] Testar em `webapp/frontend/src/lib/drafts.test.ts` que o rascunho volta após recarregar, é separado por conta e some ao sair

**Checkpoint**: Entrega 2 pronta. Rodar T053 a T055 e abrir o PR.

T053 a T055 na Entrega 2 (25/12/2026): feitas, menos o teste num celular real com leitor de tela e o manual no Obsidian, que só recebe o que já está na `master`.

---

## Phase 7: User Story 5 - Abrir o app e saber o próximo passo (P3) · Entrega 3

**Goal**: Hoje curto, com um primeiro passo leve e retomada em um toque.

**Independent Test**: roteiro "Entrega 3" de `quickstart.md`.

- [x] T044 [US5] Criar a regra pura `webapp/backend/hub_focus.py` (candidatos, três prioridades, "dia leve") e ligá-la ao `GET /today` em `webapp/backend/routers/hub.py`, com testes do limite, do dia vazio e do foco ativo em `tests/test_hub_today.py`
- [x] T045 [US5] Acrescentar ação, foco e viagem ao Continuar em `webapp/backend/hub_week.py`, com o caminho de desfazer de cada agente. Na Mai, usar marcar e desmarcar episódio, porque não há rota para apagar o registro do diário
- [x] T046 [US5] Reorganizar `webapp/frontend/src/pages/makima/screens/Today.tsx` em blocos, retirar os retratos e criar o destaque com começar 15 min, dividir, trocar e adiar, cada gravação com Desfazer e textos sem cobrança, contagem de atraso ou culpa (FR-030 a FR-032, FR-036, FR-038)
- [x] T047 [US5] Criar as ações diretas de Continuar com Desfazer em `webapp/frontend/src/pages/makima/components/Resume.tsx` (FR-033)
- [x] T048 [US5] Permitir ordenar, ocultar, recolher e restaurar blocos, com Desfazer, e ligar "dia leve" em `webapp/frontend/src/pages/makima/lib.ts` e `components/WidgetRows.tsx` (FR-034, FR-035, FR-037)

**Checkpoint**: Entrega 3 pronta. Rodar T053 a T055 e abrir o PR.

---

## Phase 8: User Story 6 - Achar sem lembrar onde está (P3) · Entrega 4

**Goal**: busca e fixados a partir de qualquer tela.

**Independent Test**: roteiro "Entrega 4" de `quickstart.md`.

- [x] T049 [US6] Mover a busca de `webapp/backend/routers/hub.py` para `webapp/backend/hub_search.py` e acrescentar notas, viagens, filtros e busca por significado só nas notas, com teste em `tests/test_chat_and_search.py` de que diário e saúde nunca aparecem (FR-039 a FR-042)
- [x] T050 [US6] Criar a tabela `hub_pins` em `webapp/backend/schema_pg.sql`, `webapp/backend/hub_pins.py` e as rotas `/pins` em `webapp/backend/routers/hub.py`, com teste de remover, restaurar e item apagado em `tests/test_hub_pins.py` (FR-043)
- [x] T051 [US6] Criar `webapp/frontend/src/search/SearchSheet.tsx` com grupos por agente, filtros, ações entre os resultados e recentes que podem ser apagados, desligados e somem ao sair da conta, e abri-la pelo Buscar da barra (FR-039, FR-040, FR-044)
- [x] T052 [US6] Registrar a busca global em `webapp/frontend/src/App.tsx`, movendo `useGlobalSearch.ts` para `webapp/frontend/src/search/`, e mostrar os fixados no Hoje e em Apps, com fixar, retirar e Desfazer

**Checkpoint**: Entrega 4 pronta. Rodar T053 a T055 e abrir o PR.

---

## Phase 9: Polish (repetir em cada entrega)

- [ ] T053 Conferir a entrega pelo roteiro de `specs/097-mobile-rework/quickstart.md` em 360 px, dois temas, fonte a 130%, leitor de tela e no computador, com prints de antes e depois
- [x] T054 Rodar `./scripts/makima-check affected`, `impeccable detect --json` nos arquivos alterados e `npm run audit:design`, e atualizar `webapp/frontend/src/design/conformance.json`
- [ ] T055 Atualizar `webapp/docs/API.md`, `webapp/docs/FRONTEND.md`, `webapp/docs/FEATURE_MAP.md`, `webapp/docs/DESIGN_SYSTEM.md`, `docs/referencia/POSTGRES.md`, `agents/nami/AGENTS.md`, `CHANGELOG.md`, o manual no Obsidian e as tarefas da Kaguya, no que a entrega mudou

---

## Dependencies

```text
Setup (T001, T002) ─▶ Foundational (T003 a T006) ─▶ US1 ─▶ US2 ─▶ Entrega 1
                                                     │
                                                     ├─▶ US3 ─▶ US4 ─▶ Entrega 2 ─▶ US6 ─▶ Entrega 4
                                                     └─▶ US5 ─▶ Entrega 3
```

- US2 usa `capture_store.py` (T010). US3 usa o painel (T014). US6 usa o Buscar da barra (T024).
- US5 pode vir antes da barra. Os retratos só saem do Hoje depois de Apps pronto (T034).
- T017 não toca em nada das outras tarefas e pode começar já.

## Parallel Example

- **Entrega 1**: T005 e T006 juntas; T012 enquanto T007 a T011 andam no servidor; T017 a qualquer momento.
- **Entrega 2**: T029 e T030 juntas; T037 e T038 juntas.
- **Entregas 3 e 4**: servidor (T044, T045, T049, T050) e tela podem andar em paralelo, pois o contrato está fechado.

## Implementation Strategy

1. **Mínimo útil**: fases 1 a 4. Já resolve registrar de qualquer lugar e desfazer depois.
2. Publicar, usar por alguns dias e só então trocar a barra, que é a mudança mais visível.
3. Seguir com o Hoje ou com a busca, na ordem que fizer mais falta.
