---
description: "Tarefas da visão Cartões no Calendário da Kaguya"
---

# Tasks: Visão Cartões no Calendário da Kaguya

**Input**: [spec.md](spec.md), [plan.md](plan.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/mover-dia.md](contracts/mover-dia.md), [quickstart.md](quickstart.md)

**Kaguya**: #718

**Tests**: 8, um por regra, já dentro da tarefa que cria a regra.

**Regra que vale para todas**: Dia, Semana e Mês não mudam. Não alterar `MonthGrid.tsx`, `TimeGrid.tsx`, `legacy.css` nem os testes que já existem. Nenhum dado novo vai para serviços externos (FR-021). Ação que grava sempre tem Desfazer (FR-015).

`K` = `webapp/frontend/src/pages/kaguya`. `[P]` = pode ser feita ao mesmo tempo que as vizinhas. As fases seguem as entregas do plano, por isso a US5 (celular) vem antes da US3 e da US4.

## Phase 1: Setup

- [X] T001 Tirar fotos de Dia, Semana e Mês em 1.280 px e 360 px, claro e escuro, antes de mudar qualquer código. Guardar fora do repositório, que é público, e anotar o resultado no fim de `specs/109-kaguya-calendario-cartoes/quickstart.md`, sem dados pessoais

## Phase 2: Foundational

- [X] T002 [P] Criar `K/lib/cards.ts` com as regras puras do `data-model.md`: semanas necessárias (4 a 6), cartão com evento e tarefa, ordem do dia, cor, limite por dia, itens escondidos no fim de semana e leitura segura dos ajustes. Horário por `timeToMin` e `minToLabel`. Testes em `K/lib/cards.test.ts`: semanas, ordem, fim de semana e ajuste inválido (FR-005, FR-012)
- [X] T003 [P] Criar `K/components/cards/cards.css` com classes `kc-*` e tokens `--ds-*`: título de 15 px ou mais em até 3 linhas, demais textos de 14 px ou mais, claro e escuro. Não usar `kn-*`: `K/legacy.test.ts` exige que essas classes estejam em outros arquivos (FR-009, FR-010)
- [X] T004 Aceitar `cards` em `K/lib/calendar.ts` (`CalView`, com a mesma janela de 42 dias do Mês) e em `K/screens/Calendar.tsx` (opção Cartões depois de Mês e visão lembrada). Quem nunca escolheu continua na visão de sempre (FR-001, FR-003)

**Checkpoint**: a opção aparece, e os testes atuais do calendário passam sem alteração.

## Phase 3: User Story 1 - Ler o mês sem clicar (P1) · Entrega 1

**Goal**: entender o mês só de olhar.

**Independent Test**: os mesmos itens do Mês, nos mesmos dias, com título, horário e lista à vista.

- [X] T005 [P] [US1] Criar `K/components/cards/EventCard.tsx`: ícone do tipo, título, horário, lista e cor da origem. Concluída com ícone e sem cor, nunca riscada; prevista mais clara; vencida igual às outras (FR-008, FR-011)
- [X] T006 [US1] Criar `K/components/cards/CardsMonth.tsx`: semanas necessárias a partir do domingo, hoje em destaque, dias do mês vizinho mais claros e "+N mais" que abre o dia ali mesmo, com "Mostrar menos" (FR-005, FR-006)
- [X] T007 [US1] Criar `K/components/cards/CardsView.tsx` e ligar em `K/screens/Calendar.tsx` com os mesmos eventos, Filtros, espaço e detalhe do Mês. Esconder o botão do sono nesta visão. Tratar carregando, erro com "Tentar de novo", vazio e filtro sem resultado com "Limpar" (FR-004, FR-020)
- [X] T008 [US1] Em `K/screens/Calendar.tsx`, começar com a lateral fechada só em Cartões e acrescentar o botão **Calendários**, que a abre e fecha (D4)
- [X] T009 [US1] Conferir os passos 1 a 3 de `specs/109-kaguya-calendario-cartoes/quickstart.md` e medir os títulos cortados em 1.280 px. **Parar e mostrar ao Gustavo** com fotos antes e depois (SC-001, SC-002, SC-005, SC-006)

**Checkpoint**: dá para ler o mês. Ainda não publicar.

## Phase 4: User Story 2 - Mexer direto no cartão (P1) · Entrega 2

**Goal**: mover, criar e concluir sem sair do mês.

**Independent Test**: mover uma tarefa das 14h às 15h30, criar outra, concluir uma terceira e desfazer as três.

- [X] T010 [P] [US2] Criar a ação `move_to_day` em `agents/kaguya/tools_bulk.py` conforme o contrato: data e bloco na mesma transação, hora de São Paulo e duração mantidas, recusas, histórico, saída de "algum dia" e Desfazer com os campos novos. Testes em `tests/agents/test_kaguya_bulk.py`: mover com bloco e desfazer; recusa por mudança em outro lugar e por prazo. Conferir que rodaram com banco, sem serem pulados (FR-014, FR-015)
- [X] T011 [US2] Acrescentar `move_to_day` em `K/types.ts` e `moveToDay` em `K/lib/actions.ts`, com o aviso e o Desfazer do `runBulk`. Em recusa, recarregar a tela
- [X] T012 [US2] Arrastar em `K/components/cards/CardsMonth.tsx`: só tarefas que não sejam previstas; o cartão muda na hora e volta se falhar; soltar no mesmo dia não grava. Teste em `K/screens/Calendar.test.tsx`: outro dia grava com Desfazer, mesmo dia não grava (FR-013)
- [X] T013 [US2] Acrescentar itens extras **opcionais** ao `EventMenu` em `K/components/EventPopover.tsx` e usar em `K/components/cards/EventCard.tsx`: botão de ações com "Mudar dia" (Hoje, Amanhã, Escolher dia), por toque e teclado. Sem os extras, o menu das outras visões fica idêntico (FR-016)
- [X] T014 [US2] Pôr a bolinha de concluir em `K/components/cards/EventCard.tsx`, buscando a tarefa completa e usando `toggleComplete`, para manter a confirmação de subtarefas. Sem bolinha em Google, outros agentes e previstas
- [X] T015 [US2] Criar pelo **+** do dia em `K/components/cards/CardsMonth.tsx` com `createFromCapture`: escrever e Enter. O aviso é da própria visão, tem Desfazer (manda para a lixeira) e diz onde a tarefa ficou se não aparecer ali. Teste em `K/screens/Calendar.test.tsx`: criar no dia oferece Desfazer (FR-017, D9)
- [X] T016 [US2] Conferir os passos 4 a 8 de `specs/109-kaguya-calendario-cartoes/quickstart.md`, só com tarefas de teste (SC-003, SC-004)

**Checkpoint**: dá para reorganizar o mês no computador.

## Phase 5: User Story 5 - Usar no celular (P2) · Entrega 3

**Goal**: usar com o polegar, com letra boa de ler.

**Independent Test**: em 360 px, achar um dia, concluir uma tarefa e criar outra.

- [X] T017 [US5] Criar `K/components/cards/CardsPhone.tsx`: mês com número e até 3 pontinhos na cor do cartão, hoje já escolhido, lista do dia embaixo com `EventCard`, botão **Tarefa** e "Mudar dia" (FR-016, SC-007)
- [X] T018 [US5] Usar `CardsPhone` abaixo de 640 px em `K/components/cards/CardsView.tsx` e ajustar `K/components/cards/cards.css`: as quatro opções do seletor cabem em 360 px, e o botão flutuante não cobre a lista. Ajuste do seletor só quando Cartões estiver aberta
- [X] T019 [US5] Conferir o passo 11 de `specs/109-kaguya-calendario-cartoes/quickstart.md`, claro e escuro. **Parar e mostrar ao Gustavo**, que decide se já publica

**Checkpoint**: primeira versão que pode ir ao ar, com servidor e tela juntos.

## Phase 6: User Story 3 - Dar um dia ao que está solto (P2) · Entrega 4

**Goal**: escolher um dia com um toque.

**Independent Test**: dar "Hoje" a uma tarefa, "Escolher dia" a outra e desfazer.

- [X] T020 [US3] Criar `K/components/cards/CardsLists.tsx` com a aba **Sem data**: 8 por vez com "Mostrar mais", botões Hoje, Amanhã e Escolher dia por `moveToDay`, e frase curta quando estiver vazia
- [X] T021 [US3] Acrescentar a aba **Todas** em `K/components/cards/CardsLists.tsx` (só o mês exibido, por dia, sem dias vazios) e as três abas em `K/components/cards/CardsView.tsx`, com a quantidade em Sem data. A lista completa vem de `K/screens/Calendar.tsx`; a bandeja das outras visões continua com 8 (FR-007)

## Phase 7: User Story 4 - Ajustar o que aparece (P2) · Entrega 4

**Goal**: escolher o que ver nos cartões, num menu só.

**Independent Test**: mudar os cinco ajustes, recarregar, voltar ao padrão e desfazer.

- [X] T022 [P] [US4] Anexar os responsáveis em `list_tasks_in_range`, em `agents/kaguya/tools_calendar.py`; as previstas herdam os da série (R4)
- [X] T023 [US4] Criar `K/components/cards/CardsProps.tsx` com os cinco ajustes e "Voltar ao padrão" com Desfazer, guardados em `kaguya-cartoes` (FR-018, FR-019)
- [X] T024 [US4] Aplicar os ajustes em `CardsView.tsx`, `CardsMonth.tsx`, `CardsPhone.tsx`, `CardsLists.tsx` e `EventCard.tsx`, em `K/components/cards/`, incluindo a linha que conta e mostra o que o fim de semana escondeu
- [X] T025 [US4] Conferir os passos 9 e 10 de `specs/109-kaguya-calendario-cartoes/quickstart.md`

## Phase 8: Fechamento

- [X] T026 Rodar `./scripts/makima-check affected --since origin/master`, `impeccable detect --json` nos arquivos alterados e `npm run audit:design` em `webapp/frontend/`; corrigir o que aparecer. (O `affected` para no `immutable-specs`, que barra esta pasta; os testes que ele seleciona foram rodados à parte.)
- [X] T027 Repetir as fotos da T001 e comparar: só o seletor pode ter mudado (FR-002, SC-006)
- [ ] T028 [P] Atualizar `webapp/docs/{API,FRONTEND,FEATURE_MAP}.md`, `agents/kaguya/AGENTS.md`, `webapp/frontend/src/design/conformance.json`, `CHANGELOG.md` e o manual no Obsidian. (Repositório feito; o `conformance.json` não precisou mudar. O manual só descreve o que está na `master`: fica para depois da publicação.)
- [ ] T029 **Parar e mostrar ao Gustavo** a visão completa e pedir a aprovação da leitura por escrito (SC-002). Registrar em `specs/109-kaguya-calendario-cartoes/quickstart.md` e atualizar a tarefa #718 na Kaguya

## Dependencies & Execution Order

- T001 vem antes de qualquer código. Phase 2 vem antes de todas as histórias.
- **US1** vem primeiro. **US2** usa os cartões da US1. **US5** usa as ações da US2. **US3** usa `moveToDay` (T011). **US4** ajusta as telas anteriores, por isso fecha.
- T010 vem antes de T011, que vem antes de T012, T013 e T020.
- As telas em `K/components/cards/` são feitas em sequência: várias tarefas mexem nos mesmos arquivos.

## Parallel Opportunities

- T002 e T003.
- T005 com T010: cartão na tela e ação no servidor não dividem arquivo.
- T022 com T020 e T021.

## Implementation Strategy

O mínimo para avaliar é a **US1** (T001 a T009): se a leitura não agradar, ajusta-se antes de construir o resto. O mínimo para publicar é até a **T019**. US3 e US4 completam a spec e entram depois, sem prender as anteriores.

## Correção pedida depois (29/12/2026)

- [X] No Mês, arrastar uma tarefa com horário reservado mudava só a data, e o cartão nem saía do lugar. O Gustavo pediu a correção: `onDropDay`, em `K/screens/Calendar.tsx`, passou a usar `moveToDay` (T011). O teste antigo desse gesto foi atualizado, porque fixava o defeito. A aparência do Mês não mudou.
- [X] Depois, o Gustavo pediu a mesma correção em tudo. A regra ficou em `block_to_day_sql` (`agents/kaguya/tools_tasks.py`), usada por `update_task`, `set_due_date`, `postpone`, `move_to_day` e pelos experimentos. Os botões "Amanhã" e "Adiar 1h" do lembrete passaram a mudar a data junto, e o Desfazer do Eisenhower devolve o horário exato. Três testes novos no banco.
