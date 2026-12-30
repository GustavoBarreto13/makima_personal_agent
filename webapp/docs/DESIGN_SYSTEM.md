# Design System Makima

> **Referência viva.** Mantida junto com o código em `webapp/frontend/src/design/`.
> Veja o padrão funcionando em **`/design`** (agente fictício "Hayate", treinos) — todos os
> componentes, estados, temas, estilo de arte e celular.
> Status de adoção por página: [`DESIGN_CONFORMANCE.md`](DESIGN_CONFORMANCE.md) (gerado).

> **v3, "Vidro Líquido" (nov/2026).** A pele do padrão foi refeita no espírito da Apple com Liquid Glass em intensidade máxima:
> fundo com manchas da cor do agente, superfícies de vidro, controles em cápsula, listas agrupadas e banner com o personagem
> em pé. Os nomes de classe, as props e os hooks não mudaram. Os estilos de arte (`art/*.css`) agora só trocam a voz
> tipográfica. A camada fica no fim de `ui/components.css` (seção "v3"). Regra de desempenho: desfoque (`backdrop-filter`)
> só em superfícies grandes; itens repetidos de lista usam só translucidez. Detalhes: `src/design/DESIGN.body.md`.

## Por quê

Cada um dos 10 shells nasceu com CSS próprio: 7 fontes de título, 8 escalas de raio, 3 esquemas de
tokens, Toast/Tweaks/Modal/Ícones copiados, menu lateral e botão "Voltar à Makima" diferentes,
stats com números errados. O padrão acaba com isso: **uma estrutura, um vocabulário, um conjunto
de componentes**. Cada agente mantém só a **cor de identidade** e o **retrato** (e, se o usuário
quiser, um estilo de arte — que pode mudar o visual e a estrutura da página).

Origem do visual: Kanban "Vidro" e Calendar Hub da Kaguya, hero da Marin, mapa de calor da
Frieren, estrelas da Akane, captura rápida da Kaguya.

## Princípios

1. **Uma ação primária por contexto.** Ação destrutiva nunca é primária.
2. **Vidro só sobre o fundo ambiente.** Níveis: ambiente → vidro (painéis) → sólido (formulários,
   listas densas, tudo que fica sobre o vidro). Nunca vidro sobre vidro.
3. **Cor de agente é identidade; cor semântica é significado.** Sucesso/alerta/perigo/info não
   mudam com o agente. Cor nunca é o único sinal (status e prioridade têm texto/ícone).
4. **Toda tela trata 4 estados:** carregando (skeleton), vazio (convida à ação), erro (tentar de
   novo) e com dados.
5. **Toda ação com atalho também existe como botão ou comando.** Teclado acelera, nunca é o único
   caminho (no celular não há teclado).
6. **O estilo de arte pode mudar a página inteira**, visual e estrutura. Antes de desenhar, perguntar se é para
   seguir o padrão de outro agente.
7. **Construído para virar app:** lógica separada da aparência (ver "Portabilidade").

## Estrutura de pastas

```
webapp/frontend/src/design/
├── tokens.json         # FONTE ÚNICA dos tokens (cor por tema, raio, espaço, texto, movimento, z, ...)
├── agents.json         # FONTE ÚNICA dos agentes (cor, rota, retrato, status, estilo de arte)
├── conformance.json    # manifesto de adoção por página (lido pelo audit:design)
├── tokens.css          # GERADO de tokens.json (npm run tokens) — não editar
├── accents.css         # GERADO de agents.json — [data-agent="nami"] { --ds-accent-h … }
├── base.css            # reset ESCOPADO ao .ds-frame, foco visível, .ds-kbd, .ds-sr-only
├── motion.css          # catálogo base de animações + prefers-reduced-motion
├── art/                # estilos de arte (presos a [data-ds-art]): caderno.css
├── core/               # TypeScript PURO (sem React/DOM) — reaproveitável num app nativo
├── headless/           # hooks React sem estilo (web e React Native)
├── ui/                 # componentes web (.ds-*), components.css, extras.css
└── index.ts            # ponto de entrada: import { Button, useCollection, … } from '…/design'
```

**Regra de dependência: `ui → headless → core`**, nunca o contrário. O `core/` não importa
`react`, `window`, `document`, `localStorage` nem `navigator` — armazenamento, relógio e rede entram
por interfaces injetadas (`core/ports.ts`: `Storage`, `Clock`, `Http`, `OfflineQueue`). O `ui/` e o
`headless/` nunca chamam a rede nem importam `*Api` de domínio: a **tela** liga o design à API.

## Tokens (`tokens.json` → `tokens.css`)

Todo token é `--ds-*`; toda classe é `.ds-*` (não colide com os shells legados). Edite o JSON e
rode **`npm run tokens`**. Valores principais:

| Grupo | Tokens |
|---|---|
| Superfícies | `--ds-paper`, `-paper-2`, `-card`, `-card-2`, `-mist` |
| Tinta e linha | `--ds-ink-1` … `-ink-4`, `--ds-line`, `--ds-line-2` |
| Acento (do agente) | `--ds-accent`, `-accent-deep`, `-accent-bright`, `-accent-tint`, `-accent-tint-2`, `--ds-on-accent` |
| Semânticas | `--ds-danger/warn/info/success` (+ `-tint`), `--ds-on-danger`, `--ds-white` |
| Estrelas | `--ds-star`, `--ds-star-deep`, `--ds-star-empty` (dourado **fixo**, independente do agente) |
| Raios | `--ds-r-xs` 7 · `-sm` 10 · `-md` 14 · `-lg` 20 · `-pill` 999 |
| Vidro | `--ds-glass-bg/border/hi/shadow`, `--ds-blur` 18px, `--ds-blur-soft` 10px |
| Fundo | `--ds-ambient` (dois blobs + degradê), `--ds-texture` |
| Espaço | `--ds-space-1…8` (4/8/12/16/22/32/48) |
| Texto | `--ds-text-xs…2xl`, `--ds-text-display` (clamp 30–44) |
| Movimento | `--ds-dur-1…4` (120/180/260/400 ms), `--ds-ease`, `--ds-ease-in`, `--ds-ease-spring` |
| Camadas | `--ds-z-sticky 10 · topbar 20 · drawer 40 · modal 50 · popover 70 · toast 90 · palette 100` |
| Larguras | `--ds-w-prose 680 · content 1120 · wide 1440` |
| Gráficos | `--ds-chart-1…8` (categórica), `--ds-chart-positive/negative` |

Fontes: **Hanken Grotesk 800** (títulos e números, tracking negativo), **DM Sans** (corpo),
**DM Mono** (rótulos, caixa alta). `font-variant-numeric: tabular-nums` em todo número de dado.

**Acento.** O matiz/croma vêm de `agents.json`; o L muda por tema (claro 0.52, escuro 0.72). Os
tokens derivados são declarados em `:root, [data-agent]` para recalcular com o agente.
Uso: `<AgentScope agent="nami">` ou `data-agent="nami"` (o `AppShell` já faz).

**Tema global.** `claro / escuro / sistema` em `localStorage['makima-theme']`, aplicado como
`data-ds-theme` no `<html>` (script inline no `index.html` evita o flash). Hook: `useTheme()`.
O mesmo atributo em um elemento interno (`<div data-ds-theme="dark">`) muda só aquele trecho: serve a prévias,
nunca a um tema próprio da página.
**Nenhum shell legado muda** até ser migrado: cada um segue com o próprio `data-theme`.

## Esqueleto de página — `AppShell`

Anatomia **fixa** em todos os agentes:

- **Sidebar (248px):** marca (retrato + nome + subtítulo mono) → **um** CTA primário (com `<kbd>`)
  → navegação em grupos (item ativo = acento suave) → rodapé:
  - **`BackToMakima`** (cartão com retrato da Makima, vai a `/` sem recarregar) +
    **`AgentSwitcher`** (botão ao lado; lista todos os agentes de `agents.json`, marca o atual
    "Aqui", "Em breve" desabilitados; ↑/↓, Esc devolve o foco ao botão);
  - tema (claro/escuro) e preferências.
- **Topbar (vidro leve):** título + subtítulo mono · busca · `Ctrl+K` · "+" contextual.
- **< 900px:** sidebar vira rail de 64px. **< 640px:** gaveta (☰) + **faixa de seções** no topo + **barra de baixo**.
  A nav nunca desaparece.
  - **Barra de baixo** (`MobileNav`, `ui/mobile-nav.tsx`): igual em todo agente. Hoje, Buscar, Chat e Apps numa pílula, e
    **Registrar** redondo no canto do polegar. Os itens chegam por `ShellExtrasProvider mobileNav`; quem os liga às rotas é
    `src/MobileBar.tsx`. Buscar abre a busca global (`src/search/`), em tela cheia.
  - **Faixa de seções**: todos os itens de `nav`, com os `mobileTabs` primeiro. Quando o título da tela é o nome da seção, a
    faixa é o título. `sections={false}` desliga (o Hub usa).
  - Não existe botão "+" flutuante. Ação que não é registro vai em `topbarExtra` com a classe `ds-narrow-only` (só no
    celular); `ds-wide-only` faz o contrário.
- Layout por **container query** (`ds-frame`): funciona dentro da moldura de celular de `/design`.
- Atalhos (padrão **Windows**; `Ctrl` vira `⌘` só em macOS, via `formatShortcut`): `Ctrl+K`
  paleta · `Ctrl+Enter` salva o formulário · `Ctrl+Z` desfaz · `N` ação primária · `/` busca ·
  `g h/t/e` navegar · `?` preferências · `Esc` fecha. Catálogo em `core/hotkeys.ts`.

Também no esqueleto: **`Hero`** (padrão da Marin: gradiente do tom + véu + pontinhos + retrato com
halo; toda tela "Início" abre com ele, mostrando o contexto mais relevante do agente),
**`PreferencesPanel`** (Aparência · seção do agente · Atalhos — substitui os 9 TweaksPanel),
**`CommandPalette`** (provedores por agente: `useCommandProvider({ commands, search })`; a busca global é mais um provedor,
registrado uma vez em `App.tsx`).

## Componentes

| Camada | O quê |
|---|---|
| Primitivos | `Button`, `IconButton`, `Chip`, `SegmentedControl`, `StatusChip`, `Tag`, `ProgressBar`, `ProgressRing`, `Avatar`, `Toggle`, `SettingRow`, `Kbd` |
| Avaliação | `Stars` (exibição) e `RateInput` (edição) — **0 a 5, com meia estrela**; `snapHalf` é a única fonte do arredondamento; escalas de origem (MAL 1–10) convertem nas bordas com `toFiveScale/fromFiveScale` |
| Formulário | `Field`, `Input`, `Textarea`, `Select`, `NumberInput`, `MoneyInput`, `TagInput`, `DatePicker` + `MiniCalendar`, `TimePicker` (relógio 24 h da `timepicker-ui`, pintado com os tokens `--ds-*` em `extras.css`), `PersonPicker` (smart-match da Komi: 0 → cadastrar, 1 → confirmar, 2+ → escolher), `ListPicker` (escolhe uma lista/pasta: busca, grupos, ícone, cor e teclado), `Slider` (barra deslizante com rótulo, valor formatado e pontas: `<input type=range>` pintado com tokens, teclado e toque ≥ 44 px) |
| Texto de IA | `RichText` (`ui/prose.tsx`) + `parseRichText` (`core/richtext.ts`, puro e testado): negrito, itálico, código, listas e links http(s) em **elementos React**, nunca `dangerouslySetInnerHTML`; o que não for marcação conhecida (`<script>`, `javascript:`) fica como texto escapado. Use para resposta de chat/IA; texto do usuário continua texto puro |
| Camadas | `Modal` (vira bottom sheet no celular; `dirty` pede confirmação; `size` sm/md/lg/**xl**; `headerExtra` para abas e ações no cabeçalho), `Sheet` (`modal={false}` = painel que não trava a página, sem véu nem prender o foco; as Preferências usam em tela larga), `Menu` (`icon` por item; `beside={ref}` abre à direita de um botão, por cima da tela, para a barra estreita: ver `useShellSide().isRail`), `ConfirmHost` + `confirm()` (substitui `window.confirm`; perigo foca "Cancelar") |
| Ajuda | `HelpTerm`: palavra tocável (sublinhado pontilhado) que abre uma ou duas frases num balão; `icon` mostra o "?" quando ela está solta. No máximo uma por bloco, onde a palavra aparece pela primeira vez, e nunca dentro de outro botão |
| Feedback | `ToastHost` + `toast()` (com **Desfazer**), `Skeleton`, `LoadingState`, `EmptyState`, `ErrorState` |
| Itens | `Img`, `MediaCard`, `ListRow`, `InfoRow`, `Timeline`, `Tabs`, `DetailPage`, `DataTable` (vira cartões no celular) |
| Coleção | `CollectionLayout` (barra + filtros + lista) e `CollectionBody`. Tela com barra própria: `useFilterPanel`, `FilterBar`, `FilterSplit`, `CollectionFilters`, `FilterGroup`, `FilterLink` (ver "Filtros ao lado da lista") |
| Stats | `StatsPage`, `KpiGrid`, `DeltaBadge`, `CountUp`, `Heatmap`, `BarSeries`, `Distribution`, `RankList`, `RecordList`, `YearNav` |
| Captura | `QuickCapture` |

Nunca usar `new Date('YYYY-MM-DD')` (UTC) nem `toISOString().slice(0,10)`. O `lint:design` barra os dois.

#### Relógio (`TimePicker`) — padrão de hora

Toda escolha de hora usa o `TimePicker` de `src/design/ui/form.tsx` (biblioteca `timepicker-ui`); não criar `<select>` de horários nem outro relógio.

- **24 h**, sem AM/PM; minutos de 5 em 5; valor sempre `"HH:MM"`; textos em português (OK, Cancelar, "Escolha o horário").
- Visual: botão-campo igual ao `DatePicker` (hora em `ds-num` + ícone `clock`); o relógio abre em modal. Cores, raios e fonte vêm só dos tokens `--ds-*`, mapeados para as variáveis `--tp-*` da lib no fim de `ui/extras.css` (claro/escuro e acento do agente valem sozinhos).
- Medidas ajustadas em `extras.css`: números do mostrador **15px** (lib: 17,6px) e bolinha de seleção **38px** / **30px** na versão pequena (lib: 46/36px). Mudar o tamanho é mudar lá, nunca num shell.
- Hora e duração andam juntas quando há as duas: início + duração = fim, e mexer no fim recalcula a duração (exemplo: Kaguya, `pages/kaguya/lib/durations.ts`).

### Ícones — um vocabulário só

`ui/icons.ts` é o registro semântico `nome → componente Lucide` (`lucide-react`, tree-shaken):
o mesmo conceito tem o **mesmo ícone** em qualquer página (`goal`, `habit`, `book`, `trip`…).
`<Icon name size label>` aplica traço (`--ds-icon-stroke` 1.75), cantos e cor (`currentColor`).
Ícone novo? adicione no registro.

### Coleções: filtros, agrupar e ordenar (modelo da lista da Kaguya)

Toda tela com lista/grade de itens usa o motor `core/collection` via `useCollection`. O domínio só
descreve o **esquema** (`defineCollection`): `search`, `facets` (enum — com `excludable: true` vira "só estas / todas menos estas" —, tags com "tem/não tem",
range de nota, janela de datas, flag, pessoas), `groups` e `sorts`. Mínimo obrigatório: busca +
uma faceta de status/tipo + uma data + ordenação por 2 campos. Estado persistido em
`ds:collection:<scope>` (a busca não é persistida); filtros/ordenação podem ir para a URL
(`syncUrl`) — compartilhável e, no app, deep link. Exemplo completo: `pages/design/demoData.ts`.

### Filtros ao lado da lista (padrão de toda tela que filtra, spec 110)

**Um jeito só em todos os agentes**, escolhido pelo Gustavo em 2026-12-30. O botão **Filtros · N** abre uma coluna de 290 px à direita da
lista; em área estreita (menos de 720 px de lista) abre uma folha com "Ver N itens". Nunca criar modal, menu ou fileira de chips
de filtro na tela: a auditoria reprova (`filter-panel` e `code-filters`). Exemplos vivos: `/design`, em **Treinos** (pronto) e **Componentes** (peças soltas).

**Tela comum** (lista ou grade com busca):

```tsx
const c = useCollection(schema, items)
<CollectionLayout schema={schema} c={c} items={items} noun={['livro', 'livros']}>
  <CollectionBody c={c} … />
</CollectionLayout>
```

`items` é a mesma lista dada ao `useCollection`: é dela que saem as contagens. `extra` põe um botão na barra; `chips`, `links` e `footer` somam filtros que não são do esquema.

**Tela com barra própria** (quadro, calendário, mapa):

```tsx
const panel = useFilterPanel(schema.scope)
<FilterBar panel={panel} chips={collectionChips(c)} count={countLabel(…)} onClear={c.clearAll} />
<FilterSplit panel={panel} action="Ver 12 tarefas" filters={<CollectionFilters schema={schema} c={c} items={items} />}>…</FilterSplit>
```

Filtro que não vem de uma coleção (ex.: no endereço) usa `FilterGroup` no lugar de `CollectionFilters`; `single` = uma opção por vez.
Tela que já tem duas colunas passa a largura em que a terceira cabe: `useFilterPanel('avisos', 1080)`.

Regras que o componente já cumpre, e que filtro próprio também precisa cumprir:

- começa fechado e lembra a escolha por agente (`ds:prefs:filters.<agente>`); a folha nunca abre sozinha;
- os dois primeiros grupos abertos (um só na folha); grupo fechado mostra o que está marcado;
- cada opção diz quantos itens traria, já contando os outros filtros; opção que traria zero fica escondida; mais de 5 viram "Mais N" e mais de 8 ganham busca;
- marcar vale na hora, sem "Aplicar"; "Todas, menos as marcadas" só aparece depois de marcar algo;
- **Limpar** e o x de cada chip têm **Desfazer**;
- filtros que escondem tudo mostram "Os filtros esconderam tudo" com **Limpar filtros**, nunca o vazio de "nada cadastrado";
- uma faceta `enum` pode devolver uma lista quando o item cabe em duas opções.

**Não são filtro** e ficam como estão: abas de assunto (Lidas/Não lidas), escolher a semana ou o mês, a busca global e os widgets do Makima Desktop.

### Captura rápida (modelo do quick-add da Kaguya)

`core/capture` é um parser pt-BR plugável; **datas e recorrência reaproveitam o `parseDate`/
`parseRecur` da Kaguya** (paridade coberta por teste). Sintaxe compartilhada:

| Token | Significado |
|---|---|
| `@nome` | contêiner (lista, estante, viagem, conta, local) |
| `+nome` | pessoa (vínculo Komi) |
| `#tag` | etiquetas |
| `!alta/!média/!baixa` | prioridade |
| `hoje`, `amanhã`, `sexta`, `12/09`, `17h` | data e hora |
| `todo dia 5`, `toda sexta`, `a cada 2 dias` | recorrência |
| `★4.5`, `*4.5`, `4.5/5` | nota (com a regra de nota ligada, `N/5` é nota, não data) |
| `R$ 42,90`, `42,90` | valor |
| `45`, `1.299,90` (regra `bareAmount`) | valor como número solto — vale o **último** que sobrar depois de data e parcelas; `R$` explícito tem prioridade |
| `+3500` (regra `income`) | entrada com valor (`income: true`); `+` seguido de número deixa de ser pessoa. Sem a regra, `+Ana`/`+3500` seguem sendo pessoa |
| `10x`, `em 10x` (regra `installments`) | nº de parcelas (2–60). O valor digitado é o **total**; o chip mostra "10x · R$ 120,00 cada". `4x8` continua sendo série (`sets`) |
| `ep 3-5`, `p. 240` | progresso |
| `4x8`, `80kg`, `6km`, `45min` | séries×repetições, carga, distância, duração |

Cada domínio liga as regras que valem (`createCaptureParser({ rules, dateDirection })`); registros
(treino, leitura) usam `dateDirection: 'past'` ("sexta" = a mais recente; habilita "ontem").
`QuickCapture`: destaque ao vivo, chips removíveis, Enter salva (toast com Desfazer),
Shift+Enter abre o formulário completo já preenchido.

### Estatísticas / Rewind (modelo da Frieren, ampliado)

**Uma tela só** (`StatsPage`) cobre "Stats" e "Rewind", com seletor de período que **muda a query
no backend**. Ordem fixa: período → hero de retrospectiva → KPIs com **delta** vs. o mesmo período
do ano anterior → **mapa de calor por mês** (um bloco por mês, 7 linhas dom–sáb, dia 1 alinhado,
12 meses sempre, legenda "menos … mais") → ritmo mensal + distribuição de notas (0.5–5, sem perder
valores) → rankings → recordes e sequências → momentos.

Contrato: `GET /api/<domínio>/stats?year=&month=` → `StatsPayload` (`core/stats.ts`). Regras de
correção (causa dos bugs antigos): datas sempre em `America/Sao_Paulo` (nunca `CURRENT_DATE`,
`date.today()` nem `AT TIME ZONE 'UTC'`); itens apagados fora da conta; métrica "do ano" filtra
pelo ano; sequências em **dias corridos** (a atual vale até ontem); percentuais formatados num
lugar só (`fmtPercent` recebe a **fração**); contagens de itens **distintos**, não sessões.

Em telas sem comparação, `compare={false}` tira os selos de variação e a menção ao ano anterior. `Distribution` aceita `label` e
`text` por faixa (no lugar das estrelas e da contagem) e `max` para fixar a escala.

**Métricas mínimas por domínio** (toda feature nova declara o que acrescenta à `StatsPage`):

| Agente | Métricas |
|---|---|
| Frieren | livros iniciados/terminados/abandonados, páginas, páginas/dia, dias lendo, dias por livro, mais longo, meta anual; capítulos e volumes (só com leitura nessa unidade) e ranking de formatos |
| Akane | filmes distintos, sessões, revistos, horas, décadas, país/idioma, cinema vs casa, watchlist adicionados vs vistos |
| Marin | episódios reais, completos no ano, dropados, temporada de lançamento, estúdios, notas |
| Mai | séries terminadas e dropadas, episódios, maior maratona, redes por episódios |
| Violet | dias, palavras, **força da escrita** (motor dos hábitos — sem sequência/ofensiva), horários (fuso local), emoções/intensidade, pessoas/tags top, taxa real de destaque |
| Kaguya | concluídas por semana, no prazo vs atrasadas, por lista/tag, % de hábitos, metas/experimentos, foco |
| Nami | retrospectiva anual: receita/despesa por mês, taxa de poupança, top categorias, patrimônio real |
| Komi | interações por mês, pessoas sem contato há N dias, aniversários, menções cruzadas |
| Yato | viagens, dias viajando, países/cidades, gasto por dia vs orçamento, categorias |

Fonte: `STATS_REQUIRED` em `conformance.json`; uma página "conformant" precisa declarar todas.

#### Débitos conhecidos nas telas de stats atuais (não corrigidos; resolver ao migrar cada tela)

Encontrados na auditoria que originou o padrão:

- ~~**Violet**~~ (**corrigido**, spec 076): taxa de destaque é a fração de dias com destaque (sem o ×100 duplo);
  horários e "hoje" em America/Sao_Paulo; a sequência deu lugar à força da escrita (não zera por um dia);
  `GET /api/journal/stats` agora é o `StatsPayload`.
- ~~**Frieren**~~ (**corrigido**, spec 073): sequência e janelas de 7/30 dias agora contam dias corridos;
  abandonado tem status e data próprios; distribuição de notas 0.5–5 completa; páginas de livros apagados
  fora da conta; `GET /books/stats` virou o `StatsPayload`.
- ~~**Marin**~~ (**corrigido**, spec 074): episódios são reais (soma de `episodes_count`, não sessões); completos e
  dropados são do período (`date_finished`/`date_abandoned`); o heatmap e as datas dos episódios não usam mais UTC;
  Stats e Rewind viraram uma tela só (`GET /api/animes/stats` no `StatsPayload`).
- **Mai**: séries apagadas entram na conta (`get_stats`, consultas sobre `series_watch_logs`); sem Rewind.
  (O `date.today()` da `tools.py` já foi trocado por `_today_sp()` e o de `metadata.py` por `today_sp()`.)
- ~~**Akane**: gêneros, diretores e décadas contam sessões; Stats é subconjunto do Rewind~~ — **corrigido na spec 072**
  (rankings por filme distinto; Stats e Rewind viraram uma tela só, `GET /api/movies/stats` no `StatsPayload`).
- ~~**Nami**: "Patrimônio" soma `balance_inicial`; sem visão anual~~ — **corrigido na spec 071** (patrimônio real, retrospectiva
  anual no `StatsPage`).
- **Hub**: livros "este ano" são contados por `updated_at` (não por data de conclusão); "episódios" são
  sessões. O uso de `CURRENT_DATE`/`date.today()` já foi trocado por `today_sp()` / `AT TIME ZONE 'America/Sao_Paulo'`.
- **Sem tela de stats:** tarefas da Kaguya (só foco). *(A Komi ganhou a sua na spec 077.)*

### Editor de notas — `NoteEditor` (spec 080)

`design/ui/note-editor/` (CodeMirror 6, sem rede, texto cru). `NoteEditor` guarda o texto na própria engine (nunca `useState` por tecla): recebe `noteId` +
`initialText` e avisa `onChange(id, texto)` com debounce; cada nota guarda o próprio `EditorState` (desfazer e cursor sobrevivem à troca). Live preview: a sintaxe
(`**`, `_`, `==`, `#`, `[[ ]]`) some fora do cursor; títulos com marcador na margem, `#tags` em pílula, checkbox tátil, callouts, tabelas, código. `FormatBar` é a cápsula
de formatação (B/I/marca-texto/código/título/lista/tarefa/citação/link). Cores e raios saem de tokens `--ds-editor-*` / `--ds-*`; o acento é o do agente. Motor puro de
tags/sumário/título em `core/notes.ts`. Autocomplete (`[[`, `@`, `#`, `/`) é alimentado por `data` (a tela liga a rede). Referência viva: aba **Caderno (editor)** do `/design`.

**Contrato de dados (fatia 2).** `CompletionData` é assíncrono (`Maybe<T>` = valor ou Promise; o `settle()` respeita `ctx.aborted`): `notes(q)`, `headings?(alvo)`, `tags()`, `people(q)`,
`agents()`, `refs(agent, q)`, `templates?()` e `applyTemplate?(id)`. `/` tem dois níveis (`splitSlashQuery` de `core/markdown`: `/akane` e depois `/akane Matrix`) e `/modelo` insere o texto de um modelo.
`LivePreviewOptions` ganhou `resolveNote(t)` / `onOpenNote(t)` com `NoteTarget {target, heading}`, `embedInfo` (card de `![[nota]]`), `onOpenPerson` e `onOpenRef` (Ctrl+clique nos chips `@` e `/`).
`onActivity({kind: 'edit'|'move'|'blur', line})` avisa a tela por onde o cursor passa (base do renome automático). O `design/` continua sem chamar a rede — a tela injeta as funções.

**Escrita gostosa (pente fino do Caderno).**
- `font="serif"` = letra de livro (Newsreader, tamanho óptico); tamanho/entrelinha por `--ds-note-size`/`--ds-note-leading` (padrão atual como reserva). Cursor e seleção
  desenhados pelo editor (`drawSelection`): o cursor desliza entre posições e "respira" ao piscar; "Reduzir animações" desliga.
- `autoFocus: boolean | 'title'` — `'title'` seleciona o texto do `# Título` (nota nova: é só digitar).
- **Cores (estilo Notion):** paleta fixa de 9 cores em `core/noteColors.ts`; o arquivo guarda `<span style="color:#hex">` / `<mark style="background:#hex">` (o Obsidian pinta),
  a tela usa os tokens `--ds-editor-ink-<cor>` / `--ds-editor-bg-<cor>` (claro/escuro, contraste AA no `audit:design`). Hex fora da paleta fica cru. Handle `setColor(kind, cor|null)`;
  `ColorMenu` (Cor do texto / Cor do fundo / Padrão, teclado) na cápsula e no menu de seleção; `Ctrl+Shift+L` repete a última cor.
- **Menu ao selecionar texto** (`selectionMenu`, padrão ligado; só ponteiro fino): negrito, itálico, marca-texto, código, link e cores sobre a seleção.
- **Tipografia esperta** (`smartTypography`, padrão ligada; `note-editor/smartTypography.ts`): aspas curvas, `--`→—, `...`→…, `->`→→, `<-`→←; nunca em código, frontmatter,
  URL, `[[link]]` ou HTML; cada troca é um passo de desfazer separado.
- **`/` com Blocos:** grupos Blocos (títulos, listas, tarefa, citação, destaque, tabela, divisor, código) · Inserir · Itens dos agentes, com ícones do registro; título/lista
  transformam a linha, bloco de várias linhas entra na linha de baixo (`applyCommand`).
- Handle ganhou `lineTop(pos)` (topo da linha na tela, para um sumário de margem saber o título visível).

### Leitura confortável e Badge (spec 078)

- **`ui/reader.tsx`** (+ `reader.css`): `ReaderSettings` (botão "Aa": fonte Limpa/Serifada/Máquina/À mão, tamanho, largura, papel pautado),
  `ReaderFontChoice`, `readerStyle(prefs)` (define `--ds-read-font|size|lh|w`) e `readerClass(prefs)` (`.ds-reader`, `.ds-ruled`).
  Use em qualquer texto longo; as preferências ficam com quem usa (`usePrefs`). *(O `FontPicker` da Violet segue próprio — movê-lo para cá é um follow-up.)*
- **`Badge`** (`primitives.tsx`): contador (`99+`) ou ponto; some quando `count` é 0. Os itens de nav com `count` numérico ganham a contagem também na faixa de seções do celular.
- **`ShellExtrasProvider`** (`shell.tsx`): itens globais declarados uma vez na raiz do app. `extra` vai para a topbar (Registrar e sino) e `layers`, para as camadas por cima da tela (painel Registrar), e `mobileNav`, para a barra de baixo do celular. O `design/` só os desenha, nunca chama a rede.
- **`primary` do `AppShell`**: a ação principal também fica disponível fora do shell (`useShellPrimary`, em `headless/`) e abre com `?registrar=1`. Use `capture: false` quando ela não for um registro (ex.: "Marcar tudo como lido").
- **`SegmentedMenu`** (`overlay.tsx`): segmentos no computador e, no celular, um botão com menu. Use em `topbarExtra` para não espremer o título.
- **`Modal bare`**: janela sem cabeçalho nem moldura interna, para painéis que desenham o próprio topo.
- **`MoreFields`** (`form.tsx`): esconde os campos raros atrás de "Mais detalhes". Passe `filled` com "há algo preenchido aqui dentro": ele abre sozinho. A primeira tela do formulário fica com o que quase sempre se usa.
- **`Cover` e `Img`** (`item.tsx`): capa no tamanho pedido (`mini`, `card`, `full`), com espaço reservado, o original como segunda tentativa e `fallback` se nada carregar. `Cover` ocupa todo o pai; para uma miniatura com tamanho próprio, use `Img`.
- **Rascunho de formulário:** `lib/useFormDraft.ts` guarda no aparelho o que não foi salvo, por conta e por item, e avisa se o item mudou em outro lugar. Violet e Maomao usam nome genérico.
- **`useAutoRefresh`** (`headless/`): recarga silenciosa ao voltar ao app e a cada N ms (antes vivia em `pages/makima/hooks.ts`, que reexporta).

## Movimento

**v2 (escala adaptada do transitions.dev).** Toda duração, curva, distância, escala e desfoque vem de um token
(`tokens.json` → `--ds-*`), escolhido pelo **uso**, não pelo número mais próximo:

| Grupo | Tokens | Uso |
|---|---|---|
| Duração | `dur-stagger` 40 · `dur-micro` 80 · `dur-quick` 150 · `dur-fast` 250 · `dur-medium` 350 · `dur-slow` 400 · `dur-xslow` 500 ms | passo do escalonamento · hover mínimo · fechar menu/modal, troca de texto · abrir menu/modal, abas, troca de ícone · fechar painel, bottom sheet · abrir painel · raro |
| Loop | `loop-shimmer` 1300 · `loop-dot` 1100 ms | skeleton · "respondendo" do chat |
| Curva | `ease-out` (padrão) · `ease-in` (saídas) · `ease-in-out` · `ease-linear` · `ease-spring` (só entradas) | — |
| Distância | `dist-micro` 4 · `dist-sm` 6 · `dist-base` 8 · `dist-md` 12 · `dist-lg` 30 px | shake, pontos · menu · lista, palavra · toast · painel |
| Escala inicial | `scale-modal` .96 · `scale-menu` .97 · `scale-tip` .98 · `scale-close` .99 | sempre termina em 1 |
| Desfoque inicial | `blur-in-sm` 2 · `blur-in-md` 3 · `blur-in-lg` 8 px | troca, revelação, palavra |

`dur-1..4` e `ease` são **apelidos da v1** (continuam valendo; `dur-1` = quick, `dur-2`/`dur-3` = fast, `dur-4` = slow).

**Catálogo base** (`motion.css`). Entradas: `fade` · `fadescale` (menu/popover) ·
`zoomin` (modal) · `slideup` (toast, bottom sheet) · `slideside` (painel) · `rise` (lista, com `--ds-i`) · `swap` (troca
no lugar) · `reveal` (skeleton → conteúdo, vazio/erro) · `word` (`TextReveal`) · `draw` (barras) · `shimmer` ·
`checkpop` · `shake` (erro de campo) · `dot`. Saídas: `fade-out` · `fadescale-out` · `zoomout` · `slidedown-out` ·
`slideside-out`.

**Regras de timing (polish):** fechar é mais rápido que abrir (modal 250/150, painel 400/350, bottom sheet 350/150);
nunca bounce ao fechar; stagger de 40 ms com total abaixo de 300 ms (`MediaCard` e `TextReveal` param em 7 passos);
atraso de intenção só em tooltip; deslocamento acima de 40 px ou escala abaixo de .9 são proibidos. Só `transform`,
`opacity` e `filter` (desfoque) animam; o detect do Impeccable acusa transição de `width`/`height`.

**Camadas no celular (`headless/overlay.ts`):** `Modal` e `Sheet` se deixam mexer. `useSwipeDismiss` arrasta a folha para fechar
(pelo tracinho `.ds-grab` ou pelo cabeçalho; no `Sheet`, para a direita): fecha ao passar de 25% do tamanho ou num puxão rápido,
senão volta; com alterações pendentes passa pelo "Descartar alterações?"; só com toque, e sem seguir o dedo em "Reduzir animações".
`useFocusTrap` no toque foca o próprio diálogo (um `data-autofocus` explícito ainda manda), para o teclado não abrir sozinho;
`useKeyboardInset` vira `--ds-kb` no `.ds-ov` e a folha sobe acima do teclado; `.ds-m-b` rola sozinho (`overscroll-behavior: contain`).
`NoteEditor` no toque nasce só para ler ("toque para escrever"): rolar nunca abre o teclado, um toque liga a edição e sair do
campo volta a ler. `Menu`, `DatePicker` e o menu de cores têm altura máxima com rolagem e abrem para cima quando falta espaço.

**Como os componentes usam:** `Modal` e `Sheet` animam a saída pelo `useExit` (`headless/motion.ts`), que liga
`.ds-closing` e só desmonta depois do token; sem movimento, fecham na hora. `Tabs` e `SegmentedControl` têm indicador
deslizante (`useIndicator`). `Collapse` (accordion por `grid-template-rows`), `Swap` (troca no lugar) e `TextReveal`
(título de destaque por palavra, acessível) estão em `ui/motion.tsx`. Campo com erro treme uma vez; estados vazio e
erro aparecem com `reveal`. Receitas do transitions.dev entram **adaptadas** a `.ds-*`/`--ds-*`, nunca com `.t-*`.

`prefers-reduced-motion` e o toggle "Reduzir animações" (`data-ds-motion="off"`) zeram tudo. Interações **otimistas**
(`runOptimistic`): atualiza na hora, reverte com toast de erro se o servidor falhar. O `SplitText` do React Bits
(`src/components/`) não entra nas telas: ignora o toggle; use o `TextReveal`.

## Decidir antes de construir

- **3 direções** — tela nova, redesenho ou componente que o `design/` não tem: três variantes lado a lado na aba
  **Laboratório** do `/design` (tokens reais, claro/escuro, celular, arte). O usuário escolhe; as outras saem antes do
  merge. Sem login em desenvolvimento: `npm run dev` → `/design-preview.html`.
- **Antes e depois** — mudança visual relevante: prints do antes e do depois (claro e escuro, 1440 e 390 px, modais
  afetados); para movimento, também os tempos medidos no navegador. Ajuste pequeno (espaço, texto, token) dispensa.
- **DS antes das telas** — se a tela pede algo que o `design/` não tem, evoluir o `design/` primeiro.
- Quando usar cada ferramenta (Impeccable, apple-design, transitions.dev, Taste Skill, Stageshow…): skill `makima-design-system`.

## Responsividade e acessibilidade

- Breakpoints em token: `sm` < 640 · `md` 640–899 · `lg` 900–1279 · `xl` ≥ 1280
  (`useBreakpoint` na janela; `useContainerBreakpoint` no container).
- Celular: gaveta, faixa de seções, barra de baixo, modal → bottom sheet, tabela → cartões, alvos de 44px em
  `pointer: coarse`, hover nunca é o único caminho, `100dvh`.
- **Áreas seguras:** use sempre os tokens `--ds-safe-top/bottom` (`max(env(safe-area-inset-*), var(--safe-area-inset-*))`, definidos em `base.css`; valem 0 no `.ds-embedded`). No app Android o WebView desenha por baixo da barra de status (edge-to-edge) e só o CSS reserva o espaço — topbar, gaveta, painéis, rodapé de modal e avisos precisam somar o token.
- **Busca no celular:** a lupa do topo abre a paleta, que oferece "Buscar … em <agente>"; nenhum comando pode existir só no Ctrl+K.
- **Contraste WCAG AA** (4.5:1 texto, 3:1 gráficos) validado por script para **cada acento ×
  tema** (`npm run audit:design -- --contrast`). Foco visível único (`:focus-visible`, anel do
  acento). Teclado em tudo (roving tabindex em `Tabs`/`SegmentedControl`/menus). Landmarks, `aria-live`
  para toasts e contagem de filtros, `aria-current` na nav, link "Pular para o conteúdo".
  `prefers-contrast: more` tira a transparência do vidro.
- Imagens com proporção reservada (`ds-ratio-poster|still|square`), `loading="lazy"`, fade-in.
- Desempenho: poucos elementos com `backdrop-filter` ao mesmo tempo; itens arrastados e listas
  longas em superfície sólida.

## Direção de arte por página

O padrão define a **estrutura**. Cada página pode ter um **estilo de arte** (arquivo
`art/<estilo>.css`, ativado por `data-ds-art`), que só sobrescreve **custom properties visuais**:
cores de superfície, material (vidro/papel), texturas, fonte de título, raios/bordas/sombras,
ilustrações e ornamentos, curva das animações. **Nunca** layout, ordem dos componentes, navegação,
espaçamento, tamanho de controles, comportamento, ícones ou contraste.

Isso é garantido por teste: o `lint:design` rejeita qualquer propriedade que não seja `--ds-*`
dentro de `art/*.css`, e `ui.test.tsx` compara o DOM do shell com e sem o estilo (idêntico).

**Passo obrigatório ao criar/migrar uma página:** perguntar ao usuário — *"Quer seguir algum estilo
de arte específico para esta página?"* — com as opções: **Padrão Makima (vidro + ambiente)**, até 2
estilos sugeridos pelo domínio (ex.: Yato "caderno de bordo", Akane "cinema noir", Frieren
"grimório", Marin "neon kawaii", Violet "papel de carta") e **Outro**. A resposta vai para o campo
`art` em `agents.json` e em `conformance.json` (e nunca é perguntada de novo).

Estilos existentes: `caderno` (exemplo), `nautica` (**Nami** — "Carta náutica": papel creme + graticula
no claro, marinho profundo no escuro) e `noir` (**Akane** — "Cinema noir": prata com tinta quase preta
no claro, "sala apagada" com vinheta carmim no escuro, cantos secos e linhas finas de película), `elfica`
(**Frieren** — "Biblioteca élfica") e `neon` (**Marin** — "Neon kawaii": papel claro com véu ciano-rosa e losangos
finíssimos no claro; "fliperama de luz apagada" com bordas e halos neon no escuro; o rosa não é cor nova, nasce do acento
girando o matiz em 145° com relative color; contraste calculado em `specs/074-marin-ds/contrast-neon.mjs`). e `shuchiin` (**Kaguya** — "Shuchiin aristocrático": vinho derivado do acento (+100° de matiz) e dourado do `--ds-star`, papel timbrado
claro com o herói claro também no escuro; pior contraste 6,0:1, calculado em `specs/075-kaguya-ds/contrast-shuchiin.mjs`). Direção
de arte por agente: Nami = `nautica`; Akane = `noir`; Frieren = `elfica`; Marin = `neon`; Kaguya = `shuchiin`; os demais _ainda não escolhida_
(`null`; `makima` e `design` usam `default`). `papel` (**Violet** — "Papel de carta": papel marfim pautado com margem de carta,
tinta azul-ardósia, serifa nos títulos, brilho safira e fio de ouro; pior contraste 4,9:1, calculado em
`specs/076-violet-ds/contrast-papel.mjs`). Direção de arte da Violet = `papel`. `bilhetes` (**Komi** — "Caderno de bilhetes": papel
quadriculado de 24 px, títulos em letra de mão (`--ds-font-title` = Caveat, já carregada), cantos pequenos de bilhete e uma "fita" nos
cartões; sem desfoque; pior contraste 4,9:1, calculado em `specs/077-komi-ds/contrast-bilhetes.mjs`). Direção de arte da Komi = `bilhetes`.

**Ganchos que a arte e as páginas podem usar (retrocompatíveis; sem eles nada muda):**

- **Tokens do hero** (`--ds-hero-bg`, `-veil`, `-fg`, `-eyebrow`, `-border`, `-halo`, `-btn-bg`, `-btn-fg`, `-ghost-bg`,
  `-ghost-fg`, `-ghost-border`, `-font`, `-weight`, `-min`, `-portrait`): a arte troca o visual do `Hero` (ex.: `noir` usa a
  "tela" clara/escura da superfície com luz carmim e título em serifa, em vez do bloco saturado) sem tocar na estrutura.
  Quem sobrescrever o fundo precisa **recalcular o contraste** do título, da citação, do eyebrow e dos botões.
- **Serifa:** `--ds-font-serif` (Newsreader) e `--ds-font-serif-display` (DM Serif Display) nos tokens; a arte decide onde
  usar (`noir` define `--ds-font-title` para o mês do Diário, o nome em cartaz e os números dos cartões).
- **`MediaCard cover="poster"`:** capa retangular 2:3 (filmes, livros) em vez da faixa baixa; com `.ds-grid-poster`
  (colunas ~150px, 3 por linha no celular). Sem imagem, a capa vira gradiente com ícone.
- **`CollectionBody`:** `gridClass` (ex.: `ds-grid-poster`) e `renderGroupHeader(key, count)` para um cabeçalho de grupo próprio
  (o mês em serifa do Diário). **`StatsPage`:** `momentsClass` para a grade dos momentos; `hero.compact: false`
  (hero grande, com retrato) e `hero.title`; `afterHero` para os blocos do domínio entre o hero e os KPIs (Violet: força
  da escrita, horários, emoções); `heatMarkLabel` destaca em vermelho (`--ds-danger`) os dias com `DailyPoint.mark`
  (Violet: dia com momento favorito), com legenda. O `Heatmap` avulso aceita o mesmo `markLabel`.

**Armadilhas ao escrever um estilo de arte** (aprendidas no `nautica`):

- Uma custom property **não pode citar a si mesma** no mesmo elemento (ciclo → inválida). Para tingir `paper`,
  capture o valor original sob outro nome no `:root` (`--ds-art-base-paper: var(--ds-paper)`) e parta dele.
- **O contraste de estilos de arte não é auditado**: derive cores por
  `color-mix` de tokens (ou cor relativa `oklch(from var(--ds-info) …)`) e **confira WCAG à mão**, claro e
  escuro, contra `ambient`, `paper`, `card`, `card-2` e `mist` — o primeiro palpite do `nautica` falhava (3.3:1).
- No escuro, `card` precisa continuar **mais claro** que o fundo.

## Portabilidade (virar app)

- `core/` (regras puras) e `headless/` (hooks) servem a web e a um app React Native; só `ui/` seria
  reescrito, com a **mesma API de props**.
- Tokens vivem em JSON (formato de design tokens) → hoje geram CSS; amanhã podem gerar TS/Dart.
- O layout de celular (barra de baixo, faixa de seções, bottom sheet, gaveta, cartões) **é** o modelo de
  navegação do app: mesma intuição, mesmas funcionalidades.
- URLs estáveis (`/books/123`, filtros em query string) → deep links; `useHaptics/useGesture` e a
  fila offline (`OfflineQueue`) têm portas reservadas; notificações previstas no manifesto de cada
  agente (fonte já existe no `scheduler/`).
- Caminho: **PWA** (manifest + `theme-color` já prontos) → **Capacitor** (reuso ~95%) → React
  Native só se for preciso (reuso de `core/` + `headless/`). Decisão adiada.

## Governança — como o padrão continua padrão

| Peça | O que faz |
|---|---|
| `npm run tokens` / `tokens:check` | regenera / confere `tokens.css`, `accents.css`, `tokens.generated.ts` |
| `npm run lint:design` | lint estático (datas em UTC, z-index, pureza do `core/`, camadas, rede) em `src/design/` e nas páginas `migrating`/`conformant` |
| `npm run audit:design` | tokens em dia + lint + contraste WCAG (agente × tema) + manifesto × código; `-- --report` grava `DESIGN_CONFORMANCE.md`; `-- --contrast` lista todos os pares |
| `npm test` | inclui `audit.test.ts` (repositório em dia **e** casos negativos) e os testes de componente/hooks (jsdom + axe) |
| `src/design/conformance.json` | manifesto por página: `legacy` só no relatório · `migrating` falha o lint · `conformant` falha em **qualquer** item | Em `collections`, `"prefixo:*"` cobre escopos dinâmicos (`prefixo:${id}`): basta o prefixo literal estar no `scope:` do esquema (a Kaguya usa `kaguya:*`).
| Skill `makima-design-system` | roteiro para criar/migrar telas (pergunta arte → stats/facetas → checklist → auditoria → revisão `impeccable`) |

**Hook opcional do Claude Code** (não ativado): `PostToolUse` em `Edit|Write` sob
`webapp/frontend/src/**` rodando `npm run lint:design` e devolvendo as violações como feedback
imediato. Para ativar, use a skill `update-config`.

## Checklist de tela nova (ou migração)

- [ ] Direção de arte **perguntada ao usuário** e registrada (`art`).
- [ ] `AppShell` (agente em `agents.json`), CTA primário único, nav, `Voltar à Makima` + seletor.
- [ ] Tela Início abre com `Hero`.
- [ ] Tema global (`useTheme`); sem toggle próprio; preferências no `PreferencesPanel`.
- [ ] Ícones: os do `design/` são o ponto de partida.
- [ ] Toda lista/grade em `useCollection` (esquema com facetas; busca + status/tipo + data + 2 ordenações).
- [ ] Filtros só pelo painel ao lado (`CollectionLayout`, ou `FilterBar` + `FilterSplit`); nada de modal, menu ou chips próprios.
- [ ] Captura rápida do domínio (se há criação frequente), formulário completo como "Mais detalhes".
- [ ] 4 estados em toda tela; exclusão com `confirm()` + toast "Desfazer".
- [ ] Estatísticas no `StatsPage` com as métricas mínimas do domínio.
- [ ] Detalhe no `DetailPage`; formulários com `Field` e validação inline.
- [ ] Atalhos e paleta (provedor do domínio); nada só por teclado.
- [ ] Celular verificado (gaveta, faixa de seções, barra de baixo, bottom sheet); alvos ≥ 44px.
- [ ] `conformance.json` atualizado; `npm run audit:design` e `npm test` passando.

## Guia de migração de um shell

1. Registrar/ajustar o agente em `agents.json` e rodar `npm run tokens`.
2. Perguntar a direção de arte; criar `art/<estilo>.css` se houver.
3. Trocar o esqueleto por `AppShell` (nav, CTA, `onGoAgent` com o `navigate` do router).
4. Navegação por rota limpa: usar `useShellRoute('/<agente>')` (`design/headless`) em vez de `hashchange`/`location.hash`; telas e itens abertos vivem em `/<agente>/<subcaminho>`, e o `onGoAgent` navega para `/<agente>`. Nunca escrever `#`.
   Remover o toggle de tema e o `TweaksPanel`; mover as preferências do domínio para a prop
   `preferences`.
5. Trocar tokens, botões, modais, toasts, estrelas, heatmaps, pickers pelos do `design/`.
6. Listas → `useCollection` + `CollectionLayout` (filtros no painel ao lado); criação → `QuickCapture`; stats → `StatsPage`; detalhe → `DetailPage`.
7. Apagar o CSS e os componentes mortos; marcar `migrating` e, ao concluir, `conformant`.

Ordem sugerida (do menor para o maior): ~~Komi~~ (feito, spec 077) → ~~Yato~~ (feito, spec 107) → ~~Mai~~ (feito, spec 106)
→ ~~Frieren~~ (feito, spec 073) → ~~Akane~~ (feito, spec 072) → ~~Violet~~ (feito, spec 076) → ~~Marin~~ (feito, spec 074) → Nami → Kaguya. O Hub da Makima só adota tokens, tema e
ícones (não tem sidebar).

## Guia de voz

Rótulos em *sentence case*; verbos nos botões ("Salvar livro", não "OK"); erros dizem o que
aconteceu **e** o que fazer; vazios convidam à ação; a personalidade do agente aparece no hero e
nos vazios, nunca em rótulos funcionais.


### Largura do conteúdo e páginas de tela cheia

- **Preferência global** (Preferências → Aparência → *Largura do conteúdo*): `Appearance.width = 'centered' | 'full'`. Em `full` o frame ganha
  `data-ds-width="full"` e toda `.ds-page` perde o `max-width`. Vale para todos os agentes.
- `Page` aceita `full` (sempre a largura toda, ex.: um quadro Kanban) e `fill` (ocupa a altura do conteúdo, sem padding, para telas com
  rolagem interna, ex.: o calendário).
- `AppShell` aceita `navSlot`: substitui a lista de navegação da barra lateral (ex.: grupos que recolhem e itens arrastáveis). O `nav`
  continua obrigatório — alimenta a paleta, os atalhos `g`+letra e as abas do celular.
- `AppShell` aceita `side` (`ShellSide`): substitui a barra lateral **inteira** por conteúdo da tela, com largura ajustável e opção de ocultar. O shell mantém a gaveta do
  celular, o foco preso, os atalhos e a paleta. A tela passa a dever o acesso a seções, tema, preferências e agentes; `useShellSide()` abre, fecha e chama as preferências. Uso: explorador do Caderno.
  Com `side`, a gaveta vale até 680 px (sem ela, 639). `side.topbar = false` tira a barra do topo quando a tela tem a
  própria; a lateral passa a oferecer `openPalette` e `extras` (sino de avisos).
- Tokens `--ds-note-{coral,peach,aqua,cyan,lavender}`: tons das pastas e títulos do Caderno, com contraste AA sobre `card` e `paper-2`. Não usar em outras páginas.
- `AppShell` aceita `immersive` (modo imersivo, o "zen" do Caderno): a `.ds-app` ganha `data-ds-immersive`, a barra lateral encolhe até
  sumir, o topo recolhe e, no celular, a barra de baixo desce para fora da tela (todos ficam `inert`). Entra em
  `--ds-dur-medium` e sai em `--ds-dur-fast`. A tela liga e desliga (ex.: Ctrl+\\ no Caderno, Esc para sair) e **precisa** oferecer um
  botão visível de saída, porque o menu some junto. Exemplo: interruptor "Modo imersivo" no topo do `/design`.

## Tokens de código (`--ds-code-*`)

Família usada pelo bloco de código do Caderno (editor, leitura e editor em tela cheia): `code-bg`, `code-head-bg`, `code-gutter`,
`code-line-hl`, `code-ink` e as cores de sintaxe `code-keyword|string|number|comment|function|type|operator`. Claro e escuro,
todas com contraste ≥ 4,5:1 sobre `code-bg` (número de linha sobre `code-head-bg` também). O CodeMirror só marca o tipo de cada
trecho (`nb-tok-*`); a cor vem do CSS, nunca do TypeScript.
