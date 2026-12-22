# Flashcards: tela inicial clara e lista de cards por baralho

## Contexto
Gustavo não entende como `/kurisu/cards` funciona. Nas fotos da tela: baralhos fechados em `<details>`, nenhum número de "para revisar hoje", cerca de 10 ações espalhadas e "Mídia no aparelho · 0 B" solto. Escolhas dele: ao abrir, **só revisar**; na configuração, **um menu com a lista de cards, quais estão ativos, simples de editar, desativando por baralho**.

## Mudanças

### 1. Tela inicial (`webapp/frontend/src/pages/kurisu/cards/DecksScreen.tsx`)
- Topo com uma resposta: quantos cards há para hoje e um botão **Revisar**. "Começar leve" fica como secundário.
- Baralhos visíveis e abertos, cada linha com nome, total para hoje e dois botões: **Revisar** e **Cards**.
- Todo o resto (novo card, importar, buscar, estudo personalizado, propostas, estatísticas, modelos, exportar, verificar coleção) vai para um menu **Mais**.
- Opções do baralho e download offline vão para o menu de cada baralho. A linha de mídia só aparece se houver mídia.
- O painel de retomada (acumulado) e o modo sem internet continuam funcionando como hoje.

### 2. Nova tela "Cards do baralho" (`/kurisu/cards/baralho/:deckId`, `DeckCardsScreen.tsx`)
- Lista: frente do card e um interruptor **Ativo** (desligar = suspender, ligar = reativar), com **Desfazer** no toast.
- Filtro único: Todos / Ativos / Desativados. Busca por texto.
- Tocar no card abre o editor que já existe (`/kurisu/cards/nota/<id>`).
- **Em lote, sempre à vista** (não escondido em menu):
  - Caixa de seleção em cada card, com seleção como no computador: **Shift + clique** marca todo o intervalo entre o último clicado e o atual, **Ctrl/Cmd + clique** marca ou desmarca um, **Ctrl/Cmd + A** seleciona todos e **Esc** limpa. Shift + setas estende pelo teclado. No celular, segurar um card entra no modo de seleção e tocar em "até aqui" marca o intervalo.
  - Mais **Selecionar todos** (todos os que o filtro e a busca encontram, não só os visíveis na tela).
  - Barra fixa com a contagem e os botões **Desativar**, **Reativar** e **Esquecer progresso**.
  - No menu de cada baralho na tela inicial: **Desativar todos** e **Reativar todos**, mostrando quantos cards serão afetados.
  - Um único **Desfazer** reverte o lote inteiro. "Desativar todos" confirma antes, por ser uma mudança em massa.
- Baralho com subbaralhos inclui os cards deles.

### 3. Animação do card trava com o mouse sobre o texto
- **Causa:** o conteúdo fica num `iframe` isolado (`CardStage.tsx`); o movimento do mouse sobre ele não chega ao `onPointerMove` do `.kc-sheet` (`ReviewScreen.tsx:167`), que chama `tilt` de `overdrive.ts`.
- **Conserto:** a ponte do `iframe` (`bridge` em `CardStage.tsx`) passa a enviar a posição do mouse pelo mesmo canal privado do arrasto (só eventos reais, `isTrusted` e `pointerType` mouse). O app soma a posição do `iframe` e chama o mesmo `tilt`. O `iframe` continua isolado.
- **Teste:** mensagem de mouse do card move a animação; não move durante `busy`. Conferir no navegador passando o mouse sobre o texto, sem pulo na borda entre texto e moldura.

### 4. Mini descrição nas ações do card
- Nas ações de revisão (lista em `useCardHotkeys.ts`), e nos botões em lote da lista nova, mostrar uma frase curta **ao passar o mouse ou focar pelo teclado**. No celular, sem mouse, a frase aparece em texto pequeno abaixo do nome.
  - **Enterrar card:** "Esconde só este card até amanhã."
  - **Enterrar nota:** "Esconde todos os cards desta nota até amanhã."
  - **Suspender card:** "Tira este card da revisão até você reativar."
  - **Suspender nota:** "Tira todos os cards desta nota até você reativar."
  - As demais ações seguem o mesmo padrão. Uma nota é o conteúdo; ela pode gerar mais de um card (ex.: frente→verso e verso→frente).

### O que reaproveitar
- `cardsApi.bulk` / `cardsApi.undoBulk` (`api/cardsApi.ts`): `suspend` com `suspended`, e `forget`, já existem no servidor.
- A busca do navegador (`BrowserScreen.tsx`, `deck:"Nome*"`, `is:suspended`) e o `offerUndo` de `undo.ts`.
- Componentes de `webapp/frontend/src/design/` (skill `makima-design-system`). Sem mudança de banco; backend só se a busca não devolver algum campo necessário.

### Fora deste passo
As opções avançadas do preset (`DeckPresetModal.tsx`) continuam como estão; só saem da frente.

## Execução
Branch `feat/kurisu-cards-inicio`. Um agente faz a tela inicial e a lista, um revisor confere. Publicar só com autorização.

## Verificação
- Vitest (TDD): contagem de hoje, ativar/desativar, Desfazer, filtro, seleção em massa (Shift + clique em intervalo, nos dois sentidos, e com filtro aplicado), modo offline.
- `npm run audit:design`, build e `./scripts/makima-check guardrails`.
- Fotos antes e depois, desktop e celular, claro e escuro, só leitura, antes de dizer que terminou.
