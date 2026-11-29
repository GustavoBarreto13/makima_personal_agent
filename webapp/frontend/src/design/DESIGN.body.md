# Design System: Makima

## Overview

**Creative North Star: "Vidro Líquido"**

Um painel pessoal no espírito da Apple: sóbrio, tipográfico e translúcido. Cada agente é uma "sala" com a sua
própria cor de identidade, mas todas dividem a mesma estrutura, o mesmo vocabulário e os mesmos componentes. Por
trás de tudo há um fundo com manchas suaves da cor do agente; por cima, superfícies de **Liquid Glass** (translúcidas,
com desfoque, realce de borda e sombra suave) que deixam a cor passar. A hierarquia vem do tamanho, do peso e da cor
do texto, não de caixa alta nem de bordas.

O que muda de uma página para outra é só o **tom** (cor do agente) e, se o usuário quiser, a **voz tipográfica** do
estilo de arte (`src/design/art/*.css`: fonte do título e do banner, só custom properties `--ds-*`). A estrutura nunca muda.

**Key Characteristics:**
- Uma ação primária por contexto (um botão em destaque por tela); ação destrutiva nunca é primária.
- Vidro em tudo, com intensidade máxima: barra lateral, topo, cartões, listas, banner, controles, menus e janelas.
  Itens repetidos em listas longas usam só a translucidez (sem desfoque) para a rolagem seguir leve.
- Cor da marca só no que é clicável ou selecionado; texto que não faz nada é cinza.
- Cor de agente é identidade; cor semântica (sucesso/alerta/perigo/info) é significado e não muda com o agente.
- Toda tela trata 4 estados: carregando (skeleton), vazio (convida à ação), erro (tentar de novo), com dados.
- Construído para virar app: lógica em `core/` e `headless/`, aparência em `ui/`.

## Colors

Paleta em OKLCH com neutros frios quase sem croma (matiz 260°) e o acento vindo do agente ativo
(`agents.json` → `[data-agent]`). O L do acento muda por tema (claro 0.52, escuro 0.72). O fundo da tela é o papel
mais manchas de cor do agente (`.ds-app`), que se estendem por baixo da barra lateral e do topo.

### Primary
- **Acento do agente** (`--ds-accent`): identidade da página; botão primário, item selecionado, foco. Rosa-Makima por padrão (matiz 25).

### Neutral
- **Papel / Cartão / Névoa** (`--ds-paper`, `--ds-card`, `--ds-mist`): fundos em camadas.
- **Tinta 1–4** (`--ds-ink-1…4`): texto, do mais forte ao mais discreto (todos passam contraste AA).
- **Linha** (`--ds-line`, `--ds-line-2`): divisórias finas.
- **Vidro** (`--ds-glass-bg`, `--ds-glass-border`, `--ds-glass-hi`, `--ds-glass-shadow`): o material translúcido.

### Semantic
- **Perigo / Alerta / Info / Sucesso** (`--ds-danger/warn/info/success` + `-tint`): significado, nunca decoração. Cor nunca é o único sinal.
- **Estrela** (`--ds-star`): dourado **fixo**, independente do agente.

### Named Rules
**The Agent Hue Rule.** O matiz do agente colore a identidade (acento, banner, ícones); nunca o significado de um estado.
**The Token Only Rule.** Nenhuma cor, raio ou fonte literal em tela: sempre `--ds-*`.
**The Clickable Color Rule.** A cor da marca indica o que se pode tocar; texto informativo usa a escala de tinta.

## Typography

**Font:** a fonte do sistema (San Francisco em aparelhos Apple), com Inter de reserva onde ela não existe. Uma família só.
**Voz do agente:** o estilo de arte pode trocar a fonte do título e do banner (serifada, cursiva); o resto continua igual.
**Extras de conteúdo:** Newsreader, DM Serif Display, Courier Prime e Caveat (Violet: Normal, Roteiro e Cursiva).

**Character:** títulos em negrito com tracking negativo, corpo neutro e legível, sem pesos finos.

### Hierarchy
- **Display** (700, `clamp(34px, 4.6vw, 54px)`): título do banner da tela Início.
- **Title** (700, 22–28px): títulos de página e seção.
- **Body** (`--ds-text-md` 14px, `-lg` 16px): conteúdo; texto corrido até ~680px (`--ds-w-prose`).
- **Label** (`--ds-text-sm` 12.5–13px, peso 500, cor `ink-3`): metadados e rótulos, sem caixa alta.

### Named Rules
**The Tabular Rule.** `font-variant-numeric: tabular-nums` em todo número de dado.

## Layout

`AppShell` com anatomia fixa: sidebar 248px (marca → um CTA primário → navegação → rodapé com
`BackToMakima`, `AgentSwitcher` e tema) + topbar de vidro (título, busca, `Ctrl+K`, "+").
Abaixo de 900px a sidebar vira rail de 64px; abaixo de 640px vira gaveta + barra inferior (3 seções +
"Mais") + botão flutuante. A navegação nunca desaparece. Layout por container query (`ds-frame`).
Espaço em escala 4/8/12/16/22/32/48 (`--ds-space-1…8`); larguras `prose 680 · content 1120 · wide 1440`.
Densidade `comfy`/`compact` por `--ds-row-pad`. Listas de linhas viram **listas agrupadas** (um bloco de vidro com
separadores finos que começam no texto).

## Elevation & Depth

Uma só linguagem: **Liquid Glass**. Superfície translúcida (`--ds-glass-bg`), desfoque (`--ds-blur`, 26px) com
saturação, realce fino na borda de cima (`--ds-glass-hi`) e sombra suave (`--ds-glass-shadow`). Menus, janelas e
painéis usam uma variação mais opaca (`--ds-glass-pop`) para o texto continuar legível. Camadas z fixas
(`sticky 10 · topbar 20 · drawer 40 · modal 50 · popover 70 · toast 90 · palette 100`).
Com "reduzir transparência" ligado no sistema, o vidro vira sólido.

### Named Rules
**The Colored Backdrop Rule.** Vidro só funciona com cor por trás: o fundo do app leva manchas da cor do agente.

## Shapes

Raios `xs 7 · sm 11 · md 18 · lg 24 · pill 999`. Botões, chips e abas em cápsula; cartões com cantos suaves.
Ícones Lucide com traço 1.75, um conceito = um ícone em todo o app (`ui/icons.ts`). Emoji só como conteúdo do usuário.
O personagem do agente aparece em pé, saindo da base do banner, com um disco liso da cor do agente atrás.

## Components

Vêm sempre de `src/design/` (guia completo: `webapp/docs/DESIGN_SYSTEM.md`): `AppShell`, `Hero`,
`Button`, `Chip`, `Field`/`Input`/`DatePicker`/`TimePicker`, `Modal` (bottom sheet no celular),
`confirm()` + `toast(..., { undo })`, `useCollection` + `CollectionToolbar`, `QuickCapture`,
`StatsPage`, `DetailPage`, `Stars`/`RateInput` (0–5 com meia estrela), `EmptyState`/`ErrorState`/`Skeleton`.
Nunca criar Toast, Modal, TweaksPanel, botão, picker ou ícone locais.
Hora = `TimePicker`: relógio 24 h (minutos de 5 em 5, valor `HH:MM`), pintado só com tokens `--ds-*`; números do mostrador 15px e bolinha 38px. Nunca `<select>` de horários nem outro relógio.

## Do's and Don'ts

### Do:
- **Do** usar tokens `--ds-*` e componentes de `design/` para qualquer UI.
- **Do** tratar os 4 estados (carregando, vazio, erro, dados) em toda tela.
- **Do** manter no máximo 1 ou 2 botões em destaque por tela e dar estado de pressionado a todo controle.
- **Do** oferecer botão/comando equivalente a todo atalho (padrão Windows, `Ctrl`).
- **Do** usar datas no fuso America/Sao_Paulo.
- **Do** perguntar o estilo de arte uma vez por página; o estilo muda a voz tipográfica, nunca a estrutura.

### Don't:
- **Don't** usar `<input type="date|time">`, `alert/confirm/prompt`, emoji de UI, `new Date('YYYY-MM-DD')` ou `toISOString().slice(0,10)`.
- **Don't** declarar cor, raio ou fonte literal fora de `tokens.json` (edite o JSON e rode `npm run tokens`).
- **Don't** colocar layout dentro de `art/*.css` (só custom properties).
- **Don't** usar `backdrop-filter` em cada item de uma lista longa (só translucidez); o desfoque fica nas superfícies grandes.
- **Don't** deixar o `design/` chamar a rede ou o `core/` importar React/DOM.
- **Don't** usar o Impeccable para introduzir visual fora deste sistema: em conflito, o Design System vence.
