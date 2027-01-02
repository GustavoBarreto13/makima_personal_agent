# Frontend

## Stack

| Tecnologia | Versão | Papel |
|---|---|---|
| React | 19 | Framework de UI |
| TypeScript | ~5.8 (strict) | Tipagem estática |
| Vite | 6 | Bundler / dev server |
| react-router-dom | 7 | Roteamento client-side |
| Tailwind CSS | 3 | Utilitários CSS (nas páginas legadas e no `Layout` global) |
| PostCSS + autoprefixer | — | Processamento do Tailwind |
| @dnd-kit (core/sortable/utilities) | 6/10/3 | Drag-and-drop (shell Kaguya: listas, Kanban, Eisenhower) |
| react-markdown + remark-gfm | 10/4 | Renderização das notas Markdown de tarefas (shell Kaguya) |
| Vitest | 4 | Testes unitários (`npm run test` — ex.: parser de quick-add da Kaguya) |

**Sem bibliotecas de chart ou de data.** Todos os gráficos (donut, sparkline, barras, área, heatmap,
estrelas) são SVG/CSS escritos à mão. Todas as datas usam `Intl` / `toLocaleDateString('pt-BR', …)`
nativos do browser (ou os helpers próprios de cada shell, como `kaguya/lib/dateUtils.ts`).

**Sem Redux, Zustand ou React Query.** Estado local por `useState` + `useEffect`. Cada shell carrega
seus dados no mount e passa para os filhos via props; mutações refazem a carga local.

## Estrutura de arquivos relevante

```
webapp/frontend/
├── package.json              # npm scripts e dependências
├── vite.config.ts            # proxy de dev e plugins
├── tsconfig*.json            # configuração TypeScript (strict + noUnusedLocals)
├── tailwind.config.js        # tokens de cor por personagem, fontes
├── index.html                # carrega Google Fonts e o entry point React
└── src/
    ├── main.tsx              # createRoot + StrictMode
    ├── App.tsx               # verificação de auth (/auth/me) + BrowserRouter + rotas
    ├── lib/
    │   └── api.ts            # fetch tipado (api, ApiError, apiUrl, authFetch)
    ├── design/               # Design System Makima (core/ -> headless/ -> ui/ + art/ + tokens)
    ├── pwa/                  # service worker, checkSession offline, aviso de atualização
    ├── native/               # ponte Capacitor (login nativo, trava com código próprio, deep links, push, arquivos, leitor)
    ├── incoming/             # receber de fora, caixa de entrada e a sugestão de destino (spec 099)
    ├── media/                # fotos, exportar e permissões (spec 099)
    ├── offline/              # cofre com a cópia, fila, conflito e "Uso sem internet" (spec 102)
    ├── handoff/              # continuar em outro aparelho e ponto de leitura (specs 093 e 103)
    ├── experiments/          # experimentos de 14 dias; vazio até um ser aprovado (spec 104)
    ├── pages/
    │   ├── Login.tsx         # tela de login (botão Google)
    │   ├── nami/             # shell de finanças (Nami)
    │   ├── violet/           # shell de diário (Violet)
    │   ├── frieren/          # shell de livros (Frieren)
    │   ├── kaguya/           # shell de tarefas/agenda (Kaguya)
    │   ├── akane/            # shell de filmes (Akane)
    │   ├── marin/            # shell de animes (Marin)
    │   ├── mai/              # shell de séries de TV (Mai)
    │   ├── komi/             # shell de pessoas (Komi)
    │   ├── kurisu/           # shell do Caderno da Kurisu (spec 080)
    │   ├── yato/             # shell de viagens (Yato)
    │   ├── avisos/           # shell da Central de Avisos (spec 078)
    │   ├── design/           # referência viva do Design System (/design)
    │   └── makima/           # home (Makima) — rota /, AppShell do DS, telas Hoje, Chat e Apps (#hoje/#conversar/#agentes)
    └── public/               # imagens copiadas para dist/ pelo Vite
        ├── nami.jpg / nami.png / nami-hero.png
        ├── violet.png
        ├── frieren.png
        ├── kaguya.jpg
        ├── akane.png
        ├── marin.png
        ├── mai.png
        ├── komi.png
        ├── kurisu.png
        ├── yato.png
        └── makima.png
```

## Inicialização e autenticação

`App.tsx` faz `GET /auth/me` na montagem. Se receber `401` (não logado), renderiza `<Login />`
(tela de login). Caso contrário monta o `<BrowserRouter>` com todas as rotas.

```tsx
// App.tsx (simplificado)
const [user, setUser] = useState(null);

useEffect(() => {
  fetch("/auth/me", { credentials: "include" })
    .then(r => r.ok ? r.json() : null)
    .then(data => setUser(data));
}, []);

if (!user) return <Login />;
return <BrowserRouter>...</BrowserRouter>;
```

## Rotas

Na ordem de registro do `App.tsx` (os shells vêm **antes** do catch-all `/*`):

```
/frieren/*       → FrierenShell   (livros; /books, /books-next → /frieren)
/violet/*       → VioletShell    (diário pessoal)
/nami/*          → NamiShell      (finanças — canônico)
/kaguya/*         → KaguyaShell    (tarefas + agenda; /tasks, /tasks-next → /kaguya, mantendo subcaminho, ?query e #hash)
/akane/*         → AkaneShell     (filmes; /movies, /movies-next → /akane)
/marin/*         → MarinShell     (animes)
/mai/*           → MaiShell       (séries de TV)
/komi/*          → KomiShell      (pessoas e contatos)
/kurisu/*        → KurisuShell    (Caderno de notas — lazy)
/yato/*          → YatoShell      (viagens — roteiro + dossiê de mobilidade)
/design          → DesignShell    (referência viva do Design System — lazy)
/avisos/*        → AvisosShell    (Central de Avisos — digests, lembretes, newsletters)
/futaba/*         → FutabaShell  (Jogos)
/maomao/*        → MaomaoShell  (Nutrição — Hoje, Diário, Receitas e Padrões)
/                → MakimaShell    (Hub — AppShell do Design System, telas #hoje/#conversar/#agentes)
/transactions … /subscriptions → redirecionam para /nami#… (endereços antigos das finanças)
*                → redireciona para /  (Hub)
```

> **Rotas limpas por nome do agente:** `/nami`, `/kaguya`, `/frieren`, `/akane`, `/marin`, `/mai`, `/komi`, `/violet`, `/yato`, `/kurisu`, `/futaba`, `/maomao` e `/avisos`. A tela aberta vive no caminho (`/frieren/livro/12`), nunca no `#hash`; os shells usam `useShellRoute('/<agente>')` (`design/headless/useShellRoute.ts`), que devolve `{ sub, goto }` e deixa o Voltar/Avançar com o React Router. Mai (`/mai/catalogo/<status>`, `/mai/serie/<id>`, `/mai/proximos`) e Yato (`/yato/viagens`, `/yato/viagem/<id>`, `/yato/mobilidade`, `/yato/orcamento`, `/yato/checklist`) saíram do estado interno e agora têm URL real.
> **Redirects automáticos** (`lib/legacyRoutes.tsx`): `/books`, `/tasks`, `/movies`, `/animes`, `/series`, `/people`, `/journal`, `/travel`, `/games` (e `-next`) levam ao nome novo mantendo subcaminho e `?query`; links antigos com `#hash` (`/frieren#livro/12`) viram caminho limpo sem criar entrada no histórico. Deep links `makima://<agente>/<subcaminho>` viram `/<agente>/<subcaminho>` (`lib/deepLink.ts`). Quando o login é exigido, o destino volta via `GET /auth/login?next=`.
> Obs.: as seções por shell abaixo ainda citam "hash" para designar o subcaminho (`#livro/12` = `/frieren/livro/12`).

> **Páginas legadas removidas (spec 071):** o `Layout` global e as páginas soltas `Transactions`, `Accounts`, `Cards`, `Loans`,
> `Budgets`, `Subscriptions` e `Dashboard` foram apagados; as rotas antigas redirecionam. A rota `/` é o Hub (`MakimaShell`).

## Os shells

> **Como ler as seções abaixo:** cada seção descreve telas, rotas por hash, comportamento e decisões do shell, e cita só os
> arquivos que carregam uma regra importante. Não há lista de todos os arquivos (ficaria defasada a cada commit). O papel de
> **cada arquivo** de `src/pages/` está no comentário de cabeçalho dele (conferido: nenhum `.ts`/`.tsx` fora de teste está sem).
> Para achar um arquivo, procure pelo nome da tela na seção do shell e abra o arquivo.

Cada domínio implementado tem um "shell": um componente raiz que cuida da navegação interna,
carregamento de dados, theming e modais. Eles **não usam React Router internamente** — o roteamento
dentro de cada shell é por estado interno ou hash de URL. Os detalhes dos shells já migrados ou nativos do
Design System também seguem o [`DESIGN_CONFORMANCE.md`](DESIGN_CONFORMANCE.md).

---

### NamiShell — Finanças (`src/pages/nami/`)

Reconstruída na spec 071 sobre o Design System (`AppShell`, `Hero`, `useCollection`, `QuickCapture`, `StatsPage`, `DetailPage`),
direção de arte **"Carta náutica"**; página `conformant` no manifesto. Detalhes de produto em `specs/071-nami-simples/spec.md`.

**Roteamento:** deep-link por hash (`/nami#cartoes`). Os nomes antigos continuam valendo (`#dashboard`, `#transacoes`, `#assinaturas`,
`#contas-fixas`, `#financiamentos`…) via `lib/routes.ts`. Os endereços soltos `/transactions`, `/accounts`, `/cards`, `/loans`, `/budgets`
e `/subscriptions` redirecionam para a tela equivalente.

**Menu (`lib/menu.ts`, spec 092 FR-026):** Início, Lançamentos, Cartões e **Mais** (`components/NavMenu.tsx`, no `navSlot` do `AppShell`). `MAIN` lista o que fica à vista (e o que vem primeiro na faixa de seções do celular);
o resto das telas cai sozinho em "Mais", que começa recolhido no computador e vem aberto na gaveta do celular. Para pôr "Metas" no menu: id em `ViewId`, linha em `SCREENS` e id em `MAIN`.

**Telas (`screens/`):**

| Hash | Tela | O que mostra |
|---|---|---|
| `#inicio` | Home | Destaque **"Livre esta semana"** (alterna para o mês), **Pra conferir**, **Próximo vencimento**, **Lançar** e **Ver detalhes do mês** (ver "Início" abaixo) |
| `#lancamentos` | Transactions | Todos os movimentos: busca no servidor (todos os meses), filtros do padrão (tipo, conta/cartão, categoria, período), agrupar por dia/mês/categoria/conta, CSV; transferência é tratada como par |
| `#cartoes` | Cards | Cartões com limite usado; detalhe (`DetailPage`) com **uma aba por fatura** e "Pagar fatura" |
| `#recorrentes` | Recurring | Conta fixa + assinatura + entrada (salário) numa lista, com a situação do mês e Paguei/Recebi/Pular |
| `#resumo` | Summary | Retrospectiva no `StatsPage` (patrimônio real, taxa de poupança, delta vs. ano anterior) |
| `#contas` | Accounts | Saldo real por conta, dívida dos cartões, patrimônio líquido |
| `#parcelamentos` | Installments | Compromissos dos próximos meses e linha do tempo de cada compra parcelada |
| `#emprestimos` | Loans | Aba bancários (saldo devedor, simuladores, qual atacar primeiro) e aba entre pessoas |
| `#orcamentos` | Budgets | Limite por categoria/mês com aviso aos 90% e quando estoura |
| `#lista-compras` | Shopping | Itens numa frase, carrinho (otimista), frequentes, finalizar vira 1 gasto |

**Início (spec 092),** nesta ordem:

- **Começo em 3 passos** (`SetupWizard`): quanto entra, contas fixas e cartão, com "Continuar", "Pular por agora" e "Voltar"; no último passo, "Ver quanto está livre". Grava tudo de uma vez no fim; o rascunho fica na aba.
- **Destaque** (`Hero` + `lib/free.ts`): um número só. Abre em **"Livre esta semana"** (`livre_semana`) com o valor por dia; **Semana | Mês** alterna para `livre`. "Inclui R$ X pra conferir" quando há pendências; no mês do começo ou recomeço, avisa que é estimativa.
  - **Mês estourado:** mostra quanto passou **no mês** (`−livre`, nunca a parte da semana) e um passo pequeno: "Até <fim do mês>, só o que já está previsto. Em <mês seguinte> a conta começa de novo". Não promete recuperação: gastar menos não aumenta o `livre`. O ícone vira `info` (cofrinho só com dinheiro livre) e o rótulo fica mais forte. O card e a tela Hoje da Makima mostram o mesmo valor, sem sinal, com "passou do que entra". Sem renda cadastrada, diz só o que sai e oferece "Dizer quanto entra por mês".
  - **Celular (`< 640px`):** sem retrato, cartões mais baixos e linha rápida só com o campo até receber o toque. Em 390 × 844 e 360 × 800, com uma pendência, tudo até "Lançar" cabe sem rolar; em 390 × 844, com três, cabem o número, as três e "Tudo certo". O "+" flutuante some no Início, porque a linha "Lançar" já está ali.
  - **Leitor de tela:** ao alternar Semana | Mês, uma região `aria-live` fala o rótulo e o valor novos.
- **Pra conferir** (`Inbox`, `InboxForm`): 3 por vez; "Tá certo", "Ignorar", troca de categoria, "Completar", "Tudo certo nestas N"; pergunta antes de lançar o que parece repetido ("É o mesmo") ou conta cadastrada ("É essa").
- **Próximo vencimento** (`NextDue`): uma conta por vez, "Paguei" ou "Outro valor" (fatura: "Pagar").
- **Lançar:** a linha rápida.
- **Ver detalhes do mês** (`MonthDetails`, recolhido): divisão do mês, pra onde foi, A pagar, últimos lançamentos, **Recomeçar de hoje** e o aviso de que o livre ainda não desconta parcelas de empréstimo.

**Desfazer** (`lib/undo.ts`): pilha de até 10 ações na sessão da aba, por **10 minutos** (vale após recarregar). Aviso na tela por 15 s; depois, a linha "Desfazer · …" do Início e o **Ctrl+Z** (desligado com formulário ou janela aberta, ou se a última ação não tem Desfazer).

**Lançar (um jeito só):** `lib/entry.ts` (lógica pura) transforma texto em `EntryDraft` → pedido à API. A linha rápida
(`components/EntryCapture.tsx`, `QuickCapture` do DS) entende `45 ifood @nubank`, `1200 tv 10x @nubank`, `+3500 salário`, `ontem 30 uber`,
`#lazer`; salva direto quando entende tudo e abre o `EntryForm` preenchido quando não (`@` ambíguo, `+pessoa`, falta valor). O mesmo
formulário faz gasto, entrada e transferência (para um cartão = pagar a fatura). `lib/submit.ts` salva, edita e **desfaz**.

**Arquivos notáveis:**

| Arquivo | O que faz |
|---|---|
| `NamiShell.tsx` | `AppShell`, nav, estado compartilhado (contas, cartões, categorias), ações comuns pelo contexto, atalhos, preferências |
| `context.ts` | `NamiContext`: `openEntry`, `openPay`, `quickCapture`, `save`, `remove`, `money` (modo privacidade), `reload` |
| `namiApi.ts` | Cliente tipado de `/api/finances/*` |
| `screens/Debts.tsx` · `components/Debt*.tsx` · `lib/debts.ts` | Minhas dívidas (US 10): passo de agora, ritmos, ajuda recolhida, comemoração (`cheer` no contexto) e as regras puras com testes. Pagamentos passam por `payDebt` do contexto (Desfazer `debt`). O passo de agora vem dos campos por dívida (`parte_mes_restante`, `proximo_vencimento`), não de `proximo_passo_mes`, que inclui parcela do mês seguinte |
| `screens/Goals.tsx` · `components/Goal*.tsx` · `goalsApi.ts` | Metas (US 5): lista, detalhe, criação e "Separei" no Início |
| `screens/Rules.tsx` · `components/TipSuggestionCard.tsx` · `rulesApi.ts` | Minhas regras, dicas e a sugestão da semana (US 12 e 13) |
| `screens/Import.tsx` · `components/Boleto.tsx` · `entradasApi.ts` | Importar fatura ou extrato (Excel, PDF, CSV, OFX ou foto) e boletos na caixa (US 2, 9 e 11) |
| `lib/guide.ts` · `components/Guide.tsx` | Todo o texto do passeio, do "Como funciona" e das palavras explicadas (`HelpTerm`). Mudou uma tela, mude o guia junto (FR-047) |
| `screens/Notices.tsx` · `ritualApi.ts` | Aviso da semana e leitor de notificações do app (US 7) |
| `lib/entry.ts`, `lib/submit.ts` | Rascunho, validação por campo, pedido à API, desfazer |
| `lib/free.ts`, `lib/menu.ts` | O que o destaque do Início diz (semana, mês, estourado) e o menu num lugar só |
| `lib/undo.ts`, `lib/setup.ts`, `lib/pay.ts` | Pilha de Desfazer, regras do começo e do pagamento |
| `lib/txSchema.ts`, `lib/recurring.ts` | Esquemas de coleção (lançamentos, recorrentes) e regras puras (próximo vencimento, resumo) |
| `lib/useLoad.ts` | Estados carregando/erro/dados de cada tela |
| `components/` | `NavMenu`, `SetupWizard`, `Inbox`, `InboxForm`, `NextDue`, `MonthDetails`, `EntryCapture`, `EntryForm`, `PayModal`, `CardForm`, `RecurringForm`, `BusinessDay` (dia fixo ou dia útil), `AccountForm`, `LoanForms`, `TxRow` |
| `nami.css` | Só o que o DS não tem (barra do mês, valores, linhas de ação), com tokens `--ds-*` |
| `testApi.ts` | API simulada para os testes de tela |

**Preferências:** `ds:prefs:nami` (ocultar valores, origem padrão, estilo de arte). Tema é o global do DS.

**Testes:** `lib/*.test.ts` (lógica pura) e `NamiShell.test.tsx` / `screens.test.tsx` (shell de verdade no jsdom, API simulada).

---

### VioletShell — Diário (`src/pages/violet/`) — no Design System (spec 076)

`conformant` no manifesto, direção de arte **"Papel de carta"** (`design/art/papel.css`: papel marfim pautado, tinta
azul-ardósia, serifa, safira + fio de ouro; contraste em `specs/076-violet-ds/contrast-papel.mjs`). Acento da Violet em
`agents.json`: safira (h 252). Um `AppShell`; a tela e o item aberto vivem no **hash** (`lib/routes.ts`): `#hoje`,
`#dia/<data>`, `#arquivo`, `#refletir`, `#refletir/semana/<data>`, `#refletir/semanas`, `#insights`, `#cartas`,
`#carta/<id>`, `#carta/nova`, `#naodito`, `#naodito/<id>`, `#naodito/novo[/<pessoa>]`, `#emocoes`, `#emocao/<id>`, `#valores`, `#valores/editar`, `#valores/historico`,
`#pessoas`, `#pessoa/<id|nome:X>`, `#tags`, `#tag/<x>`, `#colecao/<tipo>`, `#sonhos`, `#ref/<agente>/<tipo>/<id>`,
`#tutor` (aliases do shell antigo e o `?date=` antigo do Calendário também abrem). API em `violetApi.ts` (saiu de `lib/api.ts`).
**Não ditos** (`screens/Unsaid.tsx`, `components/UnsaidCard|UnsaidComposer.tsx`, `lib/unsaid.ts`): seção no dia (entre Registro emocional e Cartas), tela própria em Práticas (atalho `n`), bloco na página da pessoa. Texto **borrado até tocar**; criar funciona offline (fila `writeOrQueue`); atalho Android `makima://violet/naodito/novo`.
Celular: a faixa de seções começa por **Escrever · Arquivo · Refletir**; um momento novo começa pelo Registrar da barra.

- **Escrever** (`screens/Write.tsx`): hero compacto com o dia (setas, `DatePicker`, Hoje, fonte), sonho, Conselho do Dia,
  emoções e cartas do dia, momentos. Ler não cria página (`POST /page` no primeiro registro). Toque edita, autosave
  (800 ms), Enter cria o próximo, Backspace no vazio remove (Desfazer), deslizar troca de dia. **Barra de escrita**
  (`.vl-writebar`) presa acima do teclado (`useKeyboardInset`) com tipo, `@`, `/`, fonte e Pronto. Menu ⋯ por momento:
  favoritar, tipo, Tutor, apagar. Modo foco nas preferências.
- **Conversa no Conselho do Dia** (`components/CounselThread.tsx`, dentro do `CounselCard`): abaixo do conselho aberto,
  você responde e a Violet responde de volta (`POST /counsel/messages`); o fio vem em `GET /counsel` (`messages`) e
  reaparece ao reabrir o dia. Sua fala num bloco tingido, a da Violet no `Essay` (citações `[N]` tocáveis); regerar o
  conselho insere a divisória "Conselho regerado · HH:MM". Envio otimista, "A Violet está escrevendo…" (`role=status`),
  erro devolve o texto ao campo; Ctrl+Enter envia (no celular, só o botão Enviar). Ícone `send` novo no registro do DS.
- **Marcação** (`lib/markup.ts`, espelho de `agents/journal/markup.py`): `@[Nome](komi:id)`, `[Rótulo](agente:tipo:id)`,
  `@legado`, `#tag-com-hifen`. `components/SmartTextarea.tsx` sugere pessoas da Komi (com cadastro) ao digitar `@` e
  agentes/itens ao digitar `/` (`/k` Kaguya, `/akane`, `/frieren`, `/marin`, `/mai`, `/yato`); `RichText` desenha os chips.
- **Fontes**: Normal / Roteiro (`--ds-font-script`, Courier Prime) / Cursiva (`--ds-font-hand`, Caveat) — por dia
  (padrão nas preferências) e por carta, escolhidas já na edição (`components/FontPicker.tsx`, classes `.vl-font-*`).
- **Arquivo**: `useCollection` (`violet:arquivo`), só dias com conteúdo, busca no texto inteiro (servidor), excerpt na fonte do dia.
- **Cartas**: `violet:cartas`, leitura em `DetailPage`, compositor (`LetterComposer`) com fonte, destinatário e pessoas. O controle "Pra mim no
  futuro" dá uma data de entrega (`deliver_on`): lacrada, a carta fica com o texto escondido e pode ser aberta antes
  (com confirmação). "Desfazer lacre" vale por 10 minutos, só em carta com data (no toast ao lacrar e na leitura).
  `lib/letters.ts` junta as contas de data, o `offerUndo` (oferece de novo se a falha não foi recusa do servidor) e o
  evento `LETTERS_CHANGED`, que o `VioletShell` e o Escrever escutam para buscar as cartas de novo.
- **Registro emocional**: "como você tem estado", achados (camada 1) com evidência, leitura da Violet (camada 2),
  lista `violet:emocoes`, detalhe TCC; formulário guiado passo a passo (`EmotionForm`).
- **Refletir**: stream (revisão da semana, pergunta do dia respondível, gema/ideia, foco da Kaguya, ontem, semana,
  fixados de 30 dias, um ano atrás, memory lane com dado), seções configuráveis; revisões semanais.
- **Insights**: força da escrita (anel, tendência, série de 90 dias, meta semanal), horários, emoções × intensidade e o
  `StatsPage`. **Valores**: resumo, wizard guiado (intro → 12 áreas → notas → diagnóstico → narrativa → ações),
  check-in semanal e histórico. A ajuda de cada etapa vem do roteiro do servidor (`AreaHelp` e `Tips` em `screens/Values.tsx`); a posição fica
  no navegador e, sem ela, `lib/valuesSteps.ts` acha a primeira tela incompleta. **Pessoas/Tags/Coleções** filtram de verdade; a página de uma referência abre o item no agente dono.

**Testes:** `lib/*.test.ts` (markup, rotas, prefs antigas) e `VioletShell.test.tsx` (shell no jsdom com a API simulada:
ler sem criar, escrever, `@`, `/`, fonte, Arquivo, Cartas, erro).

---

### FrierenShell — Livros (`src/pages/frieren/`) — no Design System (spec 073)

`conformant` no manifesto, direção de arte **"Biblioteca élfica"** (`design/art/elfica.css`). Um `AppShell`; a tela e o
item aberto vivem no **hash** (`lib/routes.ts`): `#inicio`, `#biblioteca`, `#quero-ler`, `#wishlist`, `#diario`,
`#estantes`, `#resenhas`, `#estatisticas`, `#livro/<id>`, `#estante/<id>` (aliases do shell antigo: `#catalogo`,
`#atividade`, `#listas`; `/books-next` redireciona para `/books`). O shell carrega catálogo e estantes uma vez
(contexto `useFrieren()`); `frierenApi.ts` normaliza na borda (`lib/normalize.ts`: os 7 status reais, nada de `null`).

- **Início** (modelo da Akane): hero (Cinemático/Editorial/Galeria nas Preferências), cartões de meta anual, páginas
  em 7 dias, ritmo de 30 dias e sequência, linha rápida (`components/LogCapture.tsx`, parser em `lib/log.ts`:
  `Duna p. 240 ontem`, `Hobbit terminei ★4.5`), vitrine de favoritos, lidos recentemente, painel Diário/Notas, lendo
  agora e mapa de calor do ano. Dados: `GET /api/books/home`.
- **Registrar leitura**: linha rápida salva direto só com livro e progresso claros; senão `LogForm` (carrossel de
  capas, +10/+25/+50/terminei, data, nota do dia, nota com meia estrela). `lib/submit.ts` devolve o "Desfazer".
- **Formato e unidade** (mangá, audiobook): cada livro tem `format` (Físico/E-book/Audiobook/Mangá-HQ) e `unit`
  (páginas, capítulos ou volumes). `lib/units.ts` (espelho de `agents/frieren/units.py`) dá o vocabulário; `AddBookForm`
  e `BookForm` escolhem o formato (que sugere a unidade) e a unidade (editável sempre; com sessões o campo avisa que os números antigos passam a ser lidos na nova unidade).
  Fora de páginas, `components/UnitRangeFields` mostra **Capítulo/Volume inicial + Último + Quantidade** ligados (mangá de
  numeração contínua: Vol. 2 = cap. 24 ao 36; `first_unit` + `total_pages`; funções puras `rangeCountText`/`rangeWithCount`/
  `validateRange` em `lib/units.ts`). **MyAnimeList (mangás):** a engrenagem do shell tem "Sincronizar agora"/"Sync completo"
  (`frierenApi.syncMal`, também no `Ctrl+K`); o detalhe mostra "MyAnimeList · mangá N" e o link da série quando o livro está vinculado
  (`Book.malId`). `LogForm`, `SessionEditor`, Diário, detalhe e Início falam a unidade do livro (+1/+3/+5 em capítulos); o
  progresso e a validação descontam o capítulo inicial. A linha rápida
  entende `cap 12`/`vol 3` pela regra opt-in `bookUnits` da captura (`design/core/capture.ts`) — só vale se a
  unidade digitada é a do livro. A Biblioteca filtra e agrupa por Formato. Estatísticas separam Páginas, Capítulos e
  Volumes (KPIs só aparecem com leitura na unidade) e ganham o ranking "Formatos".
- **Coleções** (`lib/schemas.ts`, `useCollection`): Biblioteca (7 status, agrupados na ordem natural por
  `withStatusOrder`), Quero ler, Wishlist (link da loja inline), Diário (editar/excluir sessão com Desfazer), Resenhas.
- **Detalhe** (`screens/BookDetail.tsx`, `DetailPage`): situação, curtir, vitrine, estantes, resenha inline, ficha,
  sessões e marcações (`BookMarks`); editar em `BookForm` (`clear` apaga campos opcionais).
- **Estantes**, **Estatísticas** (`StatsPage` com `GET /api/books/stats` + meta anual das Preferências).
- CSS: só complementos `.fr-*` com tokens `--ds-*` em `frieren.css`. Testes: `FrierenShell.test.tsx`,
  `screens.test.tsx`, `nullSafety.test.tsx` e `lib/*.test.ts`.

### KaguyaShell — Tarefas e agenda (`src/pages/kaguya/`) — no Design System (spec 075)

Reconstrução da Kaguya sobre o padrão (`AppShell`, `useCollection`, `StatsPage`, `DetailPage`, `Modal`, `confirm()` + `toast`
com Desfazer), arte **"Shuchiin aristocrático"** (`art/shuchiin.css`: vinho e dourado, papel timbrado). É o shell oficial de
`/tasks` desde a fase 11; `/tasks-next` (a prévia) redireciona para `/tasks` mantendo o `#hash`. O shell antigo (~22 mil linhas,
`kaguya.css`, TweaksPanel, Command Palette) foi removido. `conformance.json` marca a Kaguya como `conformant` (coleções com
escopo dinâmico `kaguya:*` — o lint aceita o prefixo).

- **Rotas por hash** (`lib/routes.ts`): `#hoje`, `#lista/12`, `#kanban/12`, `#grupo/3` (quadro) / `#grupo-lista/3`, `#matriz/12` (Matriz de Eisenhower de uma lista) / `#matriz-grupo/3` (de um grupo), `#visao/inbox|all|tomorrow|next7`,
  `#gtd/waiting`, `#filtro/5`, `#calendario`, `#eisenhower`, `#habitos`, `#metas[/id]`, `#metas/nova`, `#metas/<id>/editar`, `#experimentos[/id]`, `#foco`, `#concluidas`,
  `#estatisticas`, `#organizar`, `#etiquetas`, `#templates`, `#arquivadas`, `#lixeira`; o sufixo `/t/88` abre a tarefa no painel.
- **Espaço global** (Tudo · Trabalho · Pessoal) na barra superior: filtra todas as telas pelo `?space=`; a barra lateral, o digest e
  o Meu Dia respeitam.
- **Barra lateral** (`components/SideNav.tsx`, via `navSlot` do `AppShell`): grupos de listas que recolhem (lembrados em `prefs.collapsedGroups`),
  o **nome do grupo abre o quadro dele**, lista com o ícone próprio, tudo **arrastável** (listas dentro do grupo e entre grupos, grupos entre si,
  visões em qualquer ordem — `prefs.viewOrder`; regras puras em `lib/sideDnd.ts`). Ocultar e fixar itens ficam em **Ajustes**.
- **Ajustes** (`#ajustes`): exibição (espaço, abrir a tarefa ao lado/no centro, Meu Dia, estilo e lateral do calendário), agenda de trabalho,
  menu lateral (mostrar/fixar) e abas do celular. A gaveta de Preferências (`?`) fica só com o rápido e um botão para cá; a **largura do
  conteúdo** (centralizada/tela inteira) é do DS e vale para todos os agentes.
- **Ver como: Lista · Quadro · Matriz** (`components/ViewSwitch.tsx`): o mesmo controle, no topo à esquerda, em toda lista e todo grupo. A **Matriz**
  (`screens/Eisenhower.tsx`) usa a mesma barra da Lista (busca, Filtros, Ordenar e inverter, resumo "N de M" com Limpar filtros; sem "Agrupar",
  os quadrantes já agrupam; ordenação padrão por prioridade) com os controles guardados por escopo (`kaguya:matrix:list:12`). A Matriz geral
  (`#eisenhower`, menu "Planejar") segue existindo, com o grupo Lista nos Filtros. As três abrem a tarefa centralizada.
- **Filtros** (`lib/useTaskFilter.tsx` + `components/TaskFilters.tsx`, spec 110): o painel ao lado do Design System, igual na Lista, no Quadro (lista e
  grupo), na Matriz e no Calendário. Grupos: Lista, Grupo, Prioridade, Vencimento, Etiquetas, Status, Onde, Tipo e Mais; no fim, **Regras avançadas**
  (o construtor dos filtros salvos; valem assim que ficam completas, via `POST /api/tasks/filter-ids`; sem conexão, ficam guardadas e a linha oferece tentar de
  novo). Contam só as tarefas principais; "Mostrar N subtarefas" traz as outras. **Salvar filtro** cria um filtro salvo que abre pela barra lateral
  (`lib/savedFilter.ts` traduz os filtros rápidos em regras e avisa o que não dá para salvar). Lista, etiqueta ou local apagado sai do filtro com aviso. Regras e
  subtarefas ficam em `kaguya:filter-extra:<tela>`. No **Calendário** valem só para o que é da Kaguya; em tela média, a lateral de calendários dá lugar ao painel.
- **Lista no estilo TickTick**: 3 painéis (menu | lista | detalhe), adicionar no topo com chips ao vivo, subtarefas recolhíveis,
  seleção (Ctrl/Shift + clique) com barra de ação em massa e Desfazer, teclado (↑↓ Espaço Enter 0–3 T A Delete, **Alt+setas** para
  reordenar/aninhar), arrastar pela alça (antes/depois/dentro), concluídas recolhidas no fim, ordenar/agrupar/filtrar por tela.
- **Formulário compartilhado** (`TaskForm`). Criar e editar usam o mesmo destino com busca de lista e escolha da coluna. A descrição fica logo abaixo do título, expande por inteiro em “Ver mais” e permite edição sem limite de altura por duplo clique ou pelo botão Editar. Datas e horas são removíveis. A repetição aceita quantidade ou data final. Lembretes aceitam minutos, horas e dias. É possível cadastrar um local e abrir, reordenar ou promover subtarefas. Na criação, a fila em memória permite retomar etapas que falharam enquanto o modal continuar aberto.
- **Nova tarefa** (`NewTaskModal`, `Ctrl+N`/`n`): formulário completo (lista com busca/grupos/ícone, coluna, tipo, prioridade, data, horário, duração,
  repetição, etiquetas, pessoas, **Esforço** (Rápida · Média · Alta energia) e **Quem faz** (Eu · IA e eu · IA), GTD, Onde @, Meu Dia, subtarefas e notas), com o título lido ao vivo (`@lista #tag !alta amanhã 17h`).
- **Painel de detalhe** (salva por campo; **ao lado** ou **centralizado** — `prefs.detailMode`, e sempre no centro a partir do Kanban/Calendário): data/hora, prioridade, título, lista, repetição (+ modo), estimativa, adiar, **notas em
  Markdown** (`MarkdownEditor` do DS: duplo clique ou Editar, barra e atalhos, checklists clicáveis, callouts, `@pessoa` e `[[tarefa`),
  subtarefas, etiquetas, Esforço e Quem faz (spec 088), GTD/aguardando (pessoa da Komi + cobrar em), tipo, horário (bloco), coluna, local (Onde @), pessoas,
  dependências e aba **Histórico**.
- **Meu Dia**: dois tempos livres (trabalho e geral), plano (dividido ou único), pendências, sugestões, follow-ups, experimentos,
  hábitos, resumo do foco, modo férias e a **linha do dia** (arrastar a tarefa até uma hora reserva o horário).
- **Kanban e quadro de grupo**: estrutura e pele do shell antigo (título, Ordenar e View no topo, linha de Filtros, colunas "Vidro" com
  blur, cards de vidro, dnd, rodapé), em **tela inteira** (`Page full`).
- **Colunas do quadro de uma lista**: alça no cabeçalho para arrastar e reordenar (`colsort:<id>` no mesmo `DndContext` dos cards; colisão filtrada por tipo de arraste) e o botão **Colunas** → `ColumnsManagerModal` (nome, tipo da coluna, concluídas, excluir, criar, subir/descer; salva em ordem segura e manda a ordem final em `PUT …/columns/order`). Tipos em `lib/columnKinds.ts`, compartilhados com o `ColumnModal`.
- **Calendário** (Dia/Semana/Mês/Cartões) com a estrutura do antigo (barra fixa, grade com rolagem própria, lateral de calendários com borda;
  `Page full fill`): tarefas + Google + outros agentes, faixa de expediente/almoço, mover/redimensionar/criar por arraste (com
  Desfazer), bandejas "Sem horário" e "Sem data", popover e menu de contexto, três estilos de evento.
  Nota: `Page fill` dentro de `.kn-main-col` precisa de `width:100%; margin:0` (regra em `kaguya.css`): o `margin: 0 auto` do `.ds-page` encolhe a página num pai flex em coluna e o calendário vira uma coluna estreita no meio.
  - **Cartões** (spec 109, `components/cards/`): o mês em cartões com letra maior, sobre os mesmos dados, Filtros e calendários ligados das
    outras visões. Abas **Calendário**, **Sem data** (8 por vez; Hoje, Amanhã ou Escolher dia) e **Todas** (o mês em lista). Regras puras em
    `lib/cards.ts`; tudo que grava (mover, concluir, criar), com Desfazer, em `useCardActions.ts`. Mover usa a ação `move_to_day`, a mesma de arrastar no Mês.
  - **Propriedades** (`CardsProps`): campos do cartão, concluídas, fins de semana, cartões por dia e cor, em `ds:prefs:kaguya-cartoes`
    (`readCardPrefs` corrige valor estranho). O que um ajuste esconde é avisado na tela.
  - Abaixo de 640px, `CardsPhone`: o mês com pontinhos e a lista do dia tocado. De 1.800px para cima, Propriedades abre ao lado do mês, sem cobrir.
- **Organizar** (`#organizar`): listas, grupos, smart-lists (construtor de regras com todos os campos), locais (Onde @), revisão
  semanal e processamento do Inbox (wizard com teclas 1–6).
- **Estatísticas**: `StatsPage` + aba **Planejamento** (onde o plano falha). **Foco**, **Hábitos** (com arquivados), **Metas**,
  **Experimentos** em `DetailPage`.
- **Metas e valores (spec 113)**: `screens/GoalEditor.tsx` é a página de escrever. `lib/goalCheck.ts` confere na hora, sem IA, e só pergunta;
  `components/GoalValue.tsx` mostra a frase da Violet ao lado; `ExperimentIdeas.tsx` é o "Testar antes". No detalhe, `GoalWeek.tsx` (Fiz hoje,
  Fiz o mínimo, Semana difícil) e `GoalReview.tsx`, uma pergunta por vez. `ExperimentResult.tsx` é o fim do experimento. Nenhum texto fala em
  atraso, falha, sequência ou aderência. A classe `kn-big` usa a largura toda e letra maior a partir de 1.900px.
- **Timer do foco (spec 111)**: `components/TimeDial.tsx` desenha o disco de 60 minutos (contas em `lib/focusDial.ts`, repetidas no `NowWidget.kt`).
  Aparece no timer flutuante, em `/janela/foco`, no widget do computador e no Hoje. `src/focusBell/` toca o sinal: `FocusBell` fica na raiz do
  `App`, marca um cronômetro por fim e só uma janela toca. Toda mudança em `kaguyaApi.focus` avisa as outras janelas. No app Android o site não
  toca: quem toca é o `FocusNotice.kt`, nos canais `foco_sinal` e `pausa_sinal`. Cores e sons (`TimerSettings.tsx`) ficam só no aparelho.
- **Relógio em tela inteira**: `src/foco/FocusScreen.tsx`, na rota `/foco`, fora dos shells. Sessão e ações vêm de `useFocusRun.ts`, também
  usado por `/janela/foco`. Começar um foco em qualquer tela navega para lá. O `FocusButton`, nos extras do topo (`MobileBar.tsx`), leva a ela e mostra o
  tempo; o `FocusCard` é o botão grande no alto do Hoje, que
  some quando o bloco "Agora" já mostra o foco. Os dois leem `focusBell/live.ts`, publicado pelo `FocusBell`, para não haver uma busca por tela. `foco/screen.ts` cuida da tela cheia e de não deixar
  a tela apagar (Wake Lock no site, `screenOn` do plugin `FocusNotice` no Android). `TimeDial` com `giant` tem números menores, para a cor ocupar mais.
  O relógio abre no último tempo usado neste aparelho (`minutes` em `focusBell/prefs.ts`), guardado quando o foco começa.
  A chave Timer / Cronômetro abre sempre em Timer. No cronômetro (`count_up`), `useFocusClock` devolve `up`, o disco enche uma volta por hora e
  não gira; concluir deixa o tempo parado na tela ("Levou"), e o X descarta sem perguntar motivo.
  `foco/TurnDial.tsx` é esse disco girando (dedo, mouse e setas): soma o quanto o dedo andou, então passar do alto entra na segunda volta. Ele só
  informa o tempo; `useFocusRun.setDuration` grava ao soltar e junta ajustes seguidos num aviso só.
- **Trava do foco (spec 112, só no app Android)**: a opção fica no `FocusStartModal` (`TimerPrefs.lock`) e há um cadeado no timer flutuante.
  Quem decide é o `focus/FocusLock.kt`: fixa a tela (`startLockTask`), mantém acesa, escurece após 1 minuto sem toque, conta os 15 segundos
  de quem saiu e encerra pelo passo `leave`. `src/focusLock/FocusLock.tsx`, na raiz do `App`, só desenha o que o Android conta (`lockState`
  e o evento `lock` do plugin `FocusNotice`), porque a página congela quando o app sai da frente. As regras puras estão em `LockRule`.
- API: `kaguya/api.ts` (`kaguyaApi`), usada também pela Nami (lembrete de pagamento) e pela Violet (ação do Conselho do Dia).
- CSS: `kaguya.css` (complementos `.kn-*` com tokens `--ds-*`) e `legacy.css` (Kanban e Calendário no escopo `.kn-legacy`, com o vidro
  e os raios do desenho original, independentes da arte). Testes: `KaguyaShell.test.tsx`, `screens/*.test.tsx`, `lib/*.test.ts`.
- Preferências em `ds:prefs:kaguya` (as chaves de localStorage `kaguya-next:*` foram mantidas para não perder o que já estava salvo).

### AkaneShell — Filmes (`src/pages/akane/`) — no Design System (spec 072)

`conformant` no manifesto, direção de arte **"Cinema noir"** (`design/art/noir.css`). Um `AppShell`; a tela e o
item aberto vivem no **hash** (`lib/routes.ts`): `#inicio`, `#diario`, `#filmes`, `#quero-ver`, `#listas`,
`#etiquetas`, `#estatisticas`, `#filme/<id>`, `#lista/<id>` (`#rewind` cai em Estatísticas). Estado comum no
`context.ts` (`useAkane()`: rota, locais, `openLog`, `openAdd`, `quickLog`, `save`). Complementos de CSS só com tokens
`--ds-*` em `akane.css` (prefixo `.ax-`). Capas sempre em **pôster 2:3** (`MediaCard cover="poster"` + `ds-grid-poster`; `Poster` nas prateleiras).
**Os dados do banco chegam com `null`** (`tags` é NULL em todos os filmes): `lib/normalize.ts` os troca por listas vazias uma vez, em `akaneApi`, e o `ScreenBoundary` mostra erro em vez de tela branca se uma tela estourar.

| Tela (`screens/`) | Padrão do DS | O que mostra |
|---|---|---|
| `Home` | `Hero` (tokens `--ds-hero-*` da arte) + `StatCard` + `Poster` | hero (saudação serifada, última sessão, citação, *Logar filme*/*Abrir diário*, retrato), 2 cartões (filmes no ano com a **meta** — preferência `yearlyGoal`, padrão 60 — e sessões da semana com mini-gráfico), **linha rápida de logar**, **Favoritos** e **Atividade recente** (4) em pôsteres 2:3, painel **Diário** (por mês) + **Notas** (histograma) e **Quero ver** em destaque (faixa horizontal) |
| `Films` (Filmes e Quero ver) | `useCollection` (`akane:filmes`, `akane:watchlist`) | grade de pôsteres ou lista; busca, situação/gênero/década/etiquetas/nota/curti/visto em; no Quero ver, botão **Adicionar filme** (também na lista vazia) |
| `Diary` | `useCollection` (`akane:diario`) + `renderGroupHeader` | lista por mês (nome em serifa, ano, contagem); linha com **dia grande + dia da semana**, pôster 44px, título em serifa, resenha em itálico, estrelas, chips de local/companhia; editar (`SessionEditor`), excluir com Desfazer, subir/descer na ordem do dia |
| `MovieDetail` | `DetailPage` | **primeira página** com sinopse, **Sessões e Notas lado a lado** (empilham no celular) e ficha/elenco; só o **Cofre** fica em aba; logar, curtir, situação, adicionar à lista, editar dados, atualizar/trocar match do TMDB, excluir |
| `Lists` / `ListDetail` | `useCollection` (`akane:listas`) + `DetailPage` | listas e seus filmes; criar/editar/excluir com Desfazer |
| `Tags` | `Chip` | nuvem de etiquetas; escolher mostra os filmes |
| `Stats` | `StatsPage` | o ano em filmes (`GET /api/movies/stats`); une o antigo Stats e o Rewind |

**Logar filme:** `LogCapture` (`QuickCapture`, `lib/log.ts`) entende `Título ★4.5 ontem @local +pessoa #etiqueta`.
Enter salva direto **só** se exatamente um resultado do TMDB tem o título digitado e a linha não deixou nada para
confirmar; `+pessoa` (smart-match da Komi), `@local` desconhecido ou dúvida abrem o `LogForm` preenchido
(Shift+Enter sempre abre). `lib/submit.ts` cria o filme se preciso, loga a sessão e devolve o Desfazer (apaga a sessão
e, se o filme nasceu agora, o filme). Excluir **filme** não tem Desfazer (a API não restaura).
**Adicionar ao Quero ver:** `AddFilmForm` (botão da tela e comando do Ctrl+K) busca no TMDB (`lib/useFilmSearch.ts`, a mesma
busca do "Trocar filme") e um toque guarda com `POST /api/movies` (`status: 'watchlist'`), com Desfazer. Filme que já está no
catálogo (`local_id` na busca, ou resposta `merged`) não muda nem ganha Desfazer, que apagaria o registro antigo: abre a ficha.
**Onde assisti:** `PlacePicker` (campo de busca com lista, como o "Com quem"): digitar um nome novo oferece **Cadastrar como Cinema | Streaming**, que cria na hora e já seleciona; usado no `LogForm` e no `SessionEditor` (editar sessão no detalhe e no Diário). O `@local` que a linha rápida não reconhece abre o formulário com o nome já digitado.

### MarinShell — Animes (`src/pages/marin/`)

No **Design System** desde a spec 074 (`conformant`, arte **"Neon kawaii"**): `AppShell`, `useCollection`,
`QuickCapture`, `DetailPage`, `StatsPage`. Rota `/animes/*`.

**Roteamento:** por hash (`/animes#diario`, `#anime/<id>`, `#lista/<id>`) em `lib/routes.ts`; o shell guarda a rota,
o catálogo (contagens do menu, linha rápida, busca do topo e Ctrl+K) e as ações comuns no `MarinContext`.
Nomes do shell antigo (`#watchlist`, `#rewind`) seguem aceitos como apelidos.

| Hash | Tela | O que mostra |
|---|---|---|
| `#inicio` | `screens/Home.tsx` | Hero "continue assistindo", 3 cartões (acompanhados, episódios em 7 dias, nota média do ano), linha rápida, favoritos (vitrine de 4), assistindo agora, atividade recente, próximos episódios, acervo por estado e a fila |
| `#catalogo` | `screens/Catalog.tsx` | Catálogo (5 estados) em pôsteres ou lista; busca, filtros (situação, gênero, formato, temporada, estúdio, etiqueta, nota, coração, data), agrupar e ordenar |
| `#quero-ver` | `Queue` (mesmo arquivo) | Fila "Quero assistir" com o atalho "Começar" |
| `#diario` | `screens/Diary.tsx` | Sessões agrupadas por mês; excluir com confirmação e Desfazer |
| `#lancamentos` | `screens/Schedule.tsx` | Próximos 14 dias por dia, selo "Novo ep", horário JST/BRT quando houver hora, "Já vi" |
| `#estatisticas` | `screens/Stats.tsx` | `StatsPage` sobre o `StatsPayload` (une o antigo Stats e o Rewind) |
| `#listas`, `#lista/<id>` | `screens/Lists.tsx` | Coleções (com ranking), criar/editar/excluir com Desfazer |
| `#etiquetas` | `screens/Tags.tsx` | Nuvem de etiquetas → animes da etiqueta |
| `#anime/<id>` | `screens/AnimeDetail.tsx` | `DetailPage`: estado, nota, coração, "Adicionar à lista", menu (atualizar dados, remover); abas Visão geral (sinopse, progresso, sessões, caderno, ficha, etiquetas) e Episódios (12 por vez) |

**Linha rápida:** `Frieren ep 12 ★4.5 ontem` (`lib/log.ts`: `ep 12`, `ep 5-8`, nota, data no passado). Sem episódio na linha, assume o
próximo. Enter salva direto quando o anime e o episódio ficaram claros; Shift+Enter ou dúvida abre o `LogForm`. Logar episódio
de anime da fila ou pausado o move para "assistindo" (o Desfazer devolve o estado).

**Nota:** o banco e o MyAnimeList usam 0–10; as telas mostram 0–5 estrelas com meia estrela. **Meia estrela = 1 ponto do MAL**
(`lib/score.ts`, que reaproveita `toFiveScale`/`fromFiveScale` do DS); a normalização acontece na borda (`lib/normalize.ts` e
`marinApi.ts`) e as telas só veem estrelas.

**Favoritos e Preferências:** a vitrine vive no servidor (`anime_favorites`); os favoritos que o shell antigo guardava em
`localStorage` (`marin.favorites`) são enviados uma vez e a chave é apagada (`lib/legacy.ts`), sem sobrescrever uma vitrine
que já exista. Preferências (`usePrefs('marin')`): layout, tamanho dos pôsteres, ordem inicial do Catálogo (lê o `mr-tweaks`
antigo uma vez) e os botões do MyAnimeList (sync delta e **completo**). Atalho `A` abre "Adicionar anime".

**API:** `marinApi.ts` — todos os `/api/animes/*` (estatísticas via `statsPayload`). Testes: `MarinShell.test.tsx`,
`screens.test.tsx`, `nullSafety.test.tsx` (payloads cheios de `null`) e `lib/*.test.ts`.

---

### MaiShell — Séries de TV (`src/pages/mai/`) — no Design System (spec 106)

Rotas em `lib/routes.ts` (`/mai`, `/mai/catalogo[/<situação>]`, `/mai/diario`, `/mai/watchlist`, `/mai/proximos`,
`/mai/estatisticas`, `/mai/serie/<id>`; `/mai/compartilhar/<busca>` abre o adicionar). Arte: padrão.

| Tela | O que mostra |
|---|---|
| `Home` | Continue de onde parou, assistindo agora ("Vi T2 E4" com um toque), linha rápida, favoritas, próximos, acervo, fila |
| `Catalog` | Catálogo e Quero assistir: a mesma coleção, com esquemas próprios (`lib/schemas.ts`) |
| `Diary` | Sessões por mês, com corrigir e apagar |
| `Upcoming` | Episódios com data marcada, dia a dia |
| `SeriesPage` | Página da série: temporadas (`components/Seasons.tsx`), sessões, Caderno e ficha |
| `Stats` | `StatsPage` com o payload do servidor |

- **Gravar:** toda ação da série passa por `change()` ou `saveLog()` do `MaiShell`, que avisam e oferecem Desfazer com o
  `previous` devolvido pelo servidor. O "marcar episódio" do Hoje (`makima/components/Resume.tsx`) usa o mesmo caminho.
- **Linha rápida** (`lib/log.ts`): `Ruptura t2e5 ★4.5 ontem`. Sem episódio, usa o próximo ainda não visto
  (`next_season`/`next_episode`, que a lista já traz). Em dúvida sobre a série, abre o formulário preenchido.
- **Do navegador antigo** (`lib/legacy.ts`): favoritas sobem uma vez para o servidor, sem passar por cima do que já existe
  lá; o tamanho dos pôsteres é lembrado.
- API: `maiApi.ts`. Testes: `MaiShell.test.tsx`, `lib/log.test.ts`, `lib/routes.test.ts`.

---

### KomiShell — Pessoas (`src/pages/komi/`) — no Design System (spec 077)

Arte **"Caderno de bilhetes"** (`design/art/bilhetes.css`: papel quadriculado, títulos em letra de mão, "fita" nos
cartões). Sobre o `AppShell`; CTA único **Nova pessoa** (`N`); seletor **Tudo · Pessoal · Trabalho** no topo
(lembrado em `ds:prefs:komi`), que recorta todas as telas — quem é "ambos" aparece nos dois.

**Rotas por hash** (`lib/routes.ts`): `#inicio`, `#pessoas` (e `#pessoas/<relacionamento>` vindo do menu), `#datas`,
`#estatisticas`, `#pessoa/<id>` (+ `/memoria|anotacoes|interacoes|datas`). O `#pessoa/<id>` é o link que a Violet e a
Kaguya usam para abrir uma pessoa — **não mude o nome**.

| Tela | O que mostra |
|---|---|
| **Início** (`screens/Home.tsx`) | `Hero` (aniversário de hoje ou o próximo, e quem pede um oi), 4 cartões, **linha rápida** `+Bia café ontem` (`QuickCapture`, `lib/capture.ts`), próximas datas, "Reconectar" (sem contato há N dias — Preferências), "A acertar" (saldo da Nami), "Parecem a mesma pessoa" (mesclar) |
| **Pessoas** | `useCollection` (`komi:pessoas`): busca por Nome, Apelido, Nome completo, outras formas, cidade e grupo; facetas relacionamento, espaço, grupo, aniversário, último contato; agrupar; 3 ordenações; cartões ou lista |
| **Datas** | `useCollection` (`komi:datas`): aniversários e outras datas, a mais próxima primeiro, com o lembrete de cada uma |
| **Estatísticas** | `StatsPage` (`GET /api/people/stats`): contatos por mês e dia, pessoas contatadas, aniversários, sem contato, menções cruzadas |
| **Pessoa** (`screens/PersonDetail.tsx`, `DetailPage`) | Cabeçalho com os três nomes, relacionamento, espaço e contatos; ações Registrar contato · Editar · Mesclar com… · Apagar (com Desfazer). Abas: **Memória** (briefing, resumo com IA, linha do tempo dos agentes com filtro e "Desvincular", faixas Pessoal/Trabalho para "ambos", pessoas ligadas e grupos), **Anotações** (presentes/gosta/não gosta/notas + bloco de sugestões da IA com aceitar/editar/descartar), **Interações**, **Datas** (aniversário fixo + outras datas) |

**Particularidades:** a Memória é desenhada só com o que o servidor manda (`label`, `icon`, `deep_link` de cada agente) —
agente novo aparece sem mudar a tela; agente que não respondeu vira aviso "pode estar incompleta". Formulário de pessoa e de
contato em `Modal` + `Field` (conflito de Nome/Apelido volta no próprio campo). O editor da lista de **relacionamentos**
(criar, renomear, ícone, reordenar, arquivar com destino das pessoas) fica em Preferências (`components/CategoryEditor.tsx`).
Mesclar mostra a prévia (`MergeDialog`) e avisa que **não desfaz**. A foto é o único `fetch` direto (`multipart`).
`komiApi.create`/`search` mantêm a assinatura antiga (a Violet cadastra pessoas por elas).
Ícones novos no registro do DS: `cake`, `video`, `merge`.

API: `komiApi.ts` — todos os `/api/people/*` (normaliza `null` em listas). CSS: `komi.css` (só complementos `.km-*`). Testes:
`KomiShell.test.tsx`, `nullSafety.test.tsx`, `lib/*.test.ts`.

---

### YatoShell — Viagens (`src/pages/yato/`) — no Design System (spec 107)

| Rota | Tela | O que mostra |
|---|---|---|
| `/yato` | `Home` | Em viagem: a próxima atividade, "Abrir mapa", linha de gasto ("Almoço 45") e o dia de hoje. Fora dela: a próxima viagem e até 3 pendências |
| `/yato/viagens` | `Trips` | Coleção `yato:viagens`: situação, estado, perfil e ida |
| `/yato/viagem/<id>` | `TripPage` + `Plan` | Roteiro por dia (manhã, tarde, noite) e "Sem dia" |
| `/yato/viagem/<id>/orcamento` | `Budget` | Estimado, gasto, meta na Nami e gastos |
| `/yato/viagem/<id>/checklist` | `Checklist` | Grupos, com o que veio do dossiê primeiro |
| `/yato/viagem/<id>/chegar` | `Dossier` + `Comfort` | Mobilidade da cidade e poltrona do trecho |
| `/yato/mobilidade[/<UF>/<cidade>]` | `Mobility` | Dossiê de qualquer cidade |
| `/yato/estatisticas` | `Stats` | `StatsPage`, sem comparar com o ano anterior |

- `/yato/roteiro`, `/orcamento` e `/checklist` (endereços antigos) abrem a aba na viagem da vez: em andamento, senão a próxima.
- **Desfazer:** `act(run, texto, undo)` para exclusões e gastos; `change(tripId, run, texto)` para o que volta com `previous`.
- **Encolher datas:** o `TripForm` pergunta o que fazer com os lugares de fora (último dia, sem dia, tirar). Um Desfazer repõe tudo.
- **Ação principal:** "Adicionar lugar" com uma viagem aberta ou em andamento; "Nova viagem" nos outros casos (vale para `?registrar=1`).
- **Protocolo de mobilidade:** um passo por vez, começando no primeiro que falta.
- O recibo da meta da Nami vive na aba do navegador (`yato:desfazer-meta`) e só vale para a viagem dele.

API: `yatoApi.ts` (`/api/travel/*`). CSS: `yato.css` (só complementos `.yt-*`). Testes: `YatoShell.test.tsx`, `screens/Budget.test.tsx`, `lib/*.test.ts`.

---

### Futaba · Jogos (`src/pages/futaba/`)

A rota `/games` usa AppShell e oferece os estilos Phantom e Padrão. O hash abre `#catalogo`, `#backlog`,
`#diario`, `#listas`, `#listas/<id>`, `#jogo/<id>`, `#lancamentos` e `#estatisticas`.
`#sessao` abre o formulário e `#compartilhar/<busca>` prepara uma busca por título.

O Início (`Home.tsx`) segue o padrão editorial de Marin/Akane/Mai: Hero "Continue <jogo>", 3 StatCards com
sparkline de 21 dias (Weekly neutro, sem cobrança), Jogos favoritos, Jogando agora, painéis Liquid Glass
(Atividade recente, Próximos lançamentos, Seu acervo em barra empilhada com `--ds-chart-*`) e a faixa
"Esperando no backlog", com Sortear sob demanda e Desfazer.

No Início, digite `Hades 2h30 ontem @steam` para registrar uma sessão com correspondência local única.
Shift+Enter abre a revisão. Nomes de parceiros ficam no texto da sessão até a integração com a Komi.
O catálogo e a paleta local carregam até 500 títulos. O diário filtra a página atual de 100 sessões.
O Hoje e a busca global consultam também a API de jogos. Steam e Xbox exibem o último estado em Preferências.
As estatísticas usam os indicadores e rankings disponíveis em `/api/games/stats`.

### Maomao · Nutrição (`src/pages/maomao/`)

A rota `/maomao` usa AppShell, a cor sálvia (`hue 145`) e os estilos de arte Herbário e Padrão (`design/art/herbario.css`).
O hash abre `#hoje`, `#diario` e `#receitas`. **Hoje:** seletor da fase do intestino no Hero (Dia bom, Intestino sensível, Em crise),
os 4 blocos mais Pequena dose (cada um abre um formulário curto: bloco, quanto desceu, e foto/prato/humor como opcionais),
suplementos em chips de 1 toque, água por garrafa (uma vez cadastra o tamanho; depois é `+` ou `½` por garrafa, com total
neutro) e "Mais" com sintoma e peso. **Diário:** linha do tempo de 14 dias com foto do prato (servida só com sessão), leitura
da IA, proporção, humor, como a refeição caiu e sintomas avulsos. Regras de tom: nenhum texto de meta, sequência, falha ou
porcentagem, e nenhum `--ds-danger`; o teste `MaomaoShell.test.tsx` confere isso. As telas recarregam sozinhas depois de
gravar (`useEffect` sobre `rev` em Hoje, Diário e Receitas). **Fatia 2 — Receitas** (`RecipesFreezerView.tsx` +
`RecipesModals.tsx`): sub-abas **Freezer** (lotes por categoria, `−1`/`+1` em 1 toque, "Congelar porções", estado vazio com
"Carregar base da nutri") e **Receitas** (busca; Categoria e "Só seguras" no painel de Filtros; prateleira **Resgate de Apetite Zero**),
com ações Modo Cozinha (escala 0,5x/1x/2x/4x e caixinhas), + Freezer, Editar, Nova receita (detalhes de sabor, textura,
pós-descongelamento, Modo Sensível, ingredientes e passos ficam recolhidos), Importar texto (rascunho para revisar) e
"Lista na Nami" (prévia consolidada, "Já tenho em casa" — o item marcado fica riscado e não vai para a Nami —, "Tentar de novo" em caso de erro e envio à lista Mercado). Em **Hoje**: aviso suave de Comida Segura
acabando com "Repor na Nami" e o botão **Comi o planejado** (1 toque) nos blocos planejados; no formulário de refeição, o
montador do freezer (1–2 porções preenchem o prato e `recipe_ids`; botões diretos "Comi agora" e "Planejar bloco" no rodapé; erro mostra "Tentar de novo" sem esconder o registro manual). **Fatia 3** (`SupportModals.tsx`, `StatsView.tsx`): o botão
**Tá difícil comer agora** (em destaque suave nos dias sensível/crise, nunca `--ds-danger`) abre o apoio guiado com três situações,
timer de respiração de 60s (iniciar/pausar/reiniciar), Regra das 3 colheradas, até 2 resgates registráveis em 1 toque e o plano suave
de 24h. Em Hoje, o card **Experimento da semana** (carrega isolado: se falhar, só ele mostra "Tentar de novo") traz "Fiz hoje" em 1 toque,
"Revisar" (Manter/Adaptar/Pausar + o que percebeu) e o convite "Novo experimento". A aba **Padrões** (`#padroes`, tecla `p`) tem seletor
de 14/30/60 dias, Termômetro Gentil, Top Safe Foods, Janela de Melhor Apetite, linha do tempo multifatorial (sempre com fase, sono,
estresse, cansaço e Violet, e o aviso de que nenhum alimento é apontado como causa), hidratação e peso neutros, suplementação só
descritiva e histórico de experimentos. O botão **Relatório de consulta** mostra o Markdown de 30 dias com Copiar e Baixar .md.

**Rework UX/UI (tarefa #1021):** **Hoje/Semana** ganhou `WeekStrip` de 7 dias (`GET /api/maomao/week`; dia futuro foca em Planejar), 4 blocos em grade 2×2, pulso do dia, contexto Violet/sono/estresse/cansaço, suplementos editáveis, água com "Outro volume" e desfazer (`hydration.logs`) e `MealForm` leve com foto em 2 passos (`photo_id` + `vision_json`). **Diário Visual** (14 dias incluindo hoje) tem filtros e editar/apagar (`PATCH /meals/{id}`: campo omitido não muda; `''` limpa título/notas). **Freezer & Receitas** com 3 KPIs em linha, steppers mobile livres do FAB e compras em pt-BR/g. **Padrões** com KPIs gentis, barra de fases sem "Sem registro" e gráficos com rótulos de dia/valor. **Desfazer e remover (#1032):** ações diretas de **Tirar/Remover** em planos futuros, em Hoje, em entradas múltiplas do mesmo bloco, em lanches extras, em sintomas e no editor da refeição/peso; toda remoção mostra toast com **Desfazer** (também por Ctrl+Z). Status no `conformance.json`: **`migrating`** — o audit ainda exige `useCollection`/`StatsPage`/`DetailPage` nesta tela.

### MakimaShell — Home "Hoje" (`src/pages/makima/`, Design System)

**Roteamento:** rota exata `/` sobre o `AppShell` do DS, com 3 telas por hash: `#hoje`, `#conversar`, `#agentes`
(barra de baixo no celular). A tela vem sempre do endereço (`viewFromHash` em `lib.ts`). O **título da barra do topo** é a saudação (Bom dia/Boa tarde/Boa noite, hora local) e o
subtítulo a data de hoje; nada disso se repete na página. `Ctrl+K` abre qualquer agente e busca em todos os dados
(ver **Busca e fixados**, abaixo).

**Hoje** (`screens/Today.tsx`, spec 097, desenho "Linha do dia"): registro rápido no topo (fica sempre no mesmo lugar da árvore,
então o texto digitado não se perde quando o painel termina de carregar) e uma linha vertical com os blocos, na ordem de
`BLOCKS` (`lib.ts`):
- **Agora:** foco ativo ou o primeiro passo, com concluir, **Começar 15 min** (não muda a duração de costume), **Dividir**, **Trocar**
  e **Adiar** (`components/Tasks.tsx`).
- **Depois:** o resto das prioridades (3 no total); as demais ficam atrás de "Mais N para outro momento".
- **Compromissos:** um ponto por horário que ainda vem, "Ao longo do dia" para hábitos e o que não tem hora, e os próximos dias
  (`components/Agenda.tsx`). Hábito com meta pede a quantidade.
- **Precisa de você:** contas, aniversários e revisão, sem contagem de atraso. Pagamento só abre a Nami.
- **Quando quiser:** o que está em andamento (`components/Resume.tsx`), com "Vi o ep. 12" ou "Avancei", e **Começar leve (5 cards)**.
  Cada item guarda o lugar em que apareceu enquanto a tela está aberta.
- **Fixados:** até 4 blocos, com **Organizar fixados**. O bloco só aparece quando há algo fixado.
- **Seus números:** nascem recolhidos.

Toda gravação passa por `undo.ts` (`saved`/`failed`): aviso com Desfazer, que volta a ser oferecido se ele próprio falhar.
**Modos** (spec 101, `modes.ts` = regras puras, `useModes.ts` = ligação com `ds:prefs:makima`): Meu dia, Trabalho, Estudos, Lazer,
Viagem, Baixa energia e até 3 próprios. Um modo é uma combinação de blocos, tamanhos, atalhos do Registrar e um projeto ou caderno.
Trocar só muda o que aparece. O nome no topo abre `components/ModePicker.tsx` (prévia, **Usar**, Desfazer); `ModeEditor.tsx`
(rodapé ou Preferências) ordena, dá tamanho, recolhe, oculta, renomeia, restaura e apaga. A organização antiga (`blocks`) vira
Meu dia na primeira abertura, e `lightDay`, a Baixa energia. Blocos próprios: `ProjectBlock`, `StudyBlock`, `LeisureBlock` e
`TripBlock`, cada um com a sua carga e o seu erro. **Baixa energia** (`CalmDay.tsx`): uma coisa pequena, "Outra sugestão" e o
próximo horário marcado; acaba sozinha na virada do dia. Só Meu dia mostra o que vem do diário (`showsJournal`).
`/?registrar=1&tipo=<id do catálogo>` abre o Registrar já no formulário, que é como um formulário fixado funciona. A falha de uma fonte
aparece só no bloco dela (`failuresByBlock`). Os dados se renovam **sozinhos** (`useAutoRefresh`, do DS, reexportado por
`makima/hooks.ts`: ao voltar ao app/aba e a cada 60 s só com a tela visível); uma recarga que falha **não troca** o que está na tela por erro.

**Captura:** o campo do Hoje é o mesmo formulário do painel Registrar (abaixo), em linha (`<CaptureForm inline>`). O botão
**Registrar** abre o painel.

**Conversar** (`screens/Chat.tsx`, página `fill` do DS): resposta em tempo real (SSE), texto formatado com
`<RichText>` (negrito, itálico, código, listas, links http(s); nunca HTML), cartões **em português** do que os agentes
fizeram (`lib.ts::actionText`), horário por mensagem, indicador de 3 pontos, botão **Parar** durante a resposta,
**Enter quebra a linha no celular** (`pointer: coarse`) e envia no computador, caixa que cresce, rolagem que só segue o
fim se o usuário já estava lá ("Ir para o fim" com aviso). "Limpar conversa" fica no topo (com confirmação), longe do
Enviar. A conversa reaberta aparece na hora (cache) e atualiza em silêncio.

**Makima Desktop (spec 093).** Só `src/native/desktop.ts` fala com o programa do Windows; fora dele nada aparece.
- `src/janela/`: páginas pequenas sem menu (`/janela/registrar`, `/foco`, `/nota/:id?`, `/conversa/:id?`, `/enviar`, `/widget/:tipo/:id`). Reaproveitam
  `CaptureForm`, o foco da Kaguya, o `FullNoteEditor` (`only`) e o `Messenger`. Link para outra tela abre na janela principal. Os filtros dos widgets (`filters.tsx`) ficam no `localStorage`, um por widget; a transparência (`glass.tsx`) também, uma para todos.
- `src/quick/direct.ts` executa ações diretas de outros agentes com Desfazer; `Answer.tsx` mostra busca, agentes e o dia.
- `native/DesktopGo.tsx` recebe pedidos de tela; `DesktopUpdate.tsx` avisa de versão nova; `useDesktopPrefs.ts` guarda
  preferências, usadas em `DesktopProgram` e `DesktopLock`.
- `native/HoldToTalk.tsx`: microfone do Chat, ligado só com o botão pressionado. O texto cai no campo e nunca é enviado sozinho.
- `src/handoff/` (também no site e no Android): "Continuar em outro aparelho" e, em Preferências, `Devices` com os aparelhos conectados.
- `src/widgets/` (só no Android, spec 098): galeria em Preferências, com adicionar, ajustar e "Feito pelos widgets" com Desfazer. O ajuste é uma
  tela nativa. `catalog.ts` precisa ter os mesmos ids de `WidgetUpdater.kt` (há teste). "Mais opções" da janela de escrever abre o Registrar com o
  texto (`takeWidgetDraft`). As prévias em `previas/` são fotos do próprio widget com dados inventados.
- `src/routines/`: lista, editor, prévia e painel. `run.ts` guarda a execução fora do React, porque trocar de agente remonta a moldura.

**Sem internet (spec 093, história 14).** `lib/offlineWrites.ts` tem uma fila por conta e só envia depois que o servidor confirma quem está conectado. `src/offline/PendingWrites.tsx` ("Envios guardados") lista, cancela e tenta de novo; `CompareNotes.tsx` mostra as duas versões de uma nota. Sair da conta tenta enviar antes e só apaga com confirmação.

**Spec 087 (Hub pessoal).** Telas **Hoje · Chat · Apps** (barra de baixo no celular; no desktop a lateral também lista
todos os especialistas com o retrato do dia).
- **Hoje:** descrito acima. O **Modo discreto** (ícone de olho, guardado no aparelho) esconde títulos, nomes e valores e mantém
  horários; o "ocultar valores" da Nami também vale aqui. **Conversar** existe no destaque e em "Precisa de você": abre o chat
  principal com o item citado, para revisar antes de enviar; item oculto fica sem esse atalho.
- **Chat** (`screens/Messenger.tsx` + `screens/Chat.tsx`): chat principal, **sessões pessoais** (criar, renomear,
  arquivar/restaurar, excluir com confirmação; lateral no desktop, botão "Conversas" no celular; hash
  `#conversar/s-<hex>`) e conversas de aviso. Cada conversa aberta continua montada: histórico, rascunho e resposta em
  andamento sobrevivem à troca de conversa/aba. Makima assina as respostas. Consultas aparecem temporariamente e
  só resultados confirmados mantêm especialistas na assinatura. Abra as opções pela seta ou por pressão prolongada.
  Cartões de resultado só com comprovante (`state: confirmed`); pagamento
  conjunto = um cartão com Kaguya e Nami. Conexão caída mostra "Consultar histórico" e "Revisar e reenviar" (nunca
  reenvia sozinho). Mensagens anteriores paginadas, separador de dia, responder (gesto ou menu), copiar e "Continuar em
  nova sessão".
- **Apps** (`screens/Apps.tsx`, spec 097): favoritos, itens fixados e todos os agentes por grupo (`APP_GROUPS`), em grade ou lista, com busca
  por nome, assunto ("agenda" acha Kaguya) ou ação ("despesa" acha Gasto; `keywords` em `quick/catalog.ts`). Tocar num agente
  abre a **última tela** dele, na altura em que ficou. Números opcionais (a tela funciona sem o resumo) e **Opções** (botão,
  pressão prolongada ou clique direito): os atalhos do agente, adicionar/remover/reordenar favoritos, com Desfazer. Cada cartão
  mostra os **dois primeiros atalhos** de `SHORTCUTS` (`makima/lib.ts`): `href` abre a tela e `kind` abre o painel Registrar.
  `/<agente>/adicionar` (Frieren, Akane, Marin, Mai, Futaba) abre o formulário de item novo e sai do endereço. Na
  lista vira só ícone, e no celular em lista só o primeiro.
- **Página inicial** (Preferências): qual tela abre com o app. Só vale no endereço `/`; link e aviso mantêm o próprio destino. A ordem também vale no seletor de agentes
  das páginas internas (`storedFavorites`).
- **Arte do dia** (`design/ui/AgentPortrait.tsx`): artes extras em `src/design/portraits/<agentId>/` (ver o
  `AGENTS.md` da pasta), sorteio por personagem + catálogo + data de São Paulo, troca à meia-noite e ao voltar do
  segundo plano, enquadramento opcional por `framing.json`, reserva no retrato original e depois na silhueta. Usado no
  Hub e no `AppShell`/`Hero` do DS.

API: `makimaApi.ts` (`today`, `summary`, `capture*`, `search`, `chat*`). Detalhes de rotas: `webapp/docs/API.md`.

### AvisosShell — Central de Avisos (`src/pages/avisos/`) — no Design System (spec 078)

Rota `/avisos/*` · API `avisosApi` (`notificationsApi.ts` → `/api/notifications/*`) · arte "Papel de carta" (`usePrefs('avisos')`: arte + fonte/tamanho/largura/pautado da leitura).
Navegação: **Notificações** (digests, lembretes, alertas) e **Newsletters** são espaços separados, cada um com o par **Não lidas · Lidas**
(`SegmentedControl` no topo da lista, padrão Não lidas) e o próprio contador; **Arquivadas** reúne os dois. O sino conta só notificações.
Rotas por hash: `#notificacoes[/lidas]` (padrão), `#newsletters[/lidas]`, `#arquivadas`, `#canais`, `#remetentes`; a leitura é `#<aba>[/lidas]/ler/<id>`
(e `#ler/<id>`, vindo de push ou de `makima://avisos/<id>`: abre em Notificações e, se for newsletter, a tela troca para `#newsletters/ler/<id>`).
`#nao-lidas` e `#todas` (links antigos) abrem Notificações.

- `screens/Inbox.tsx` — lista agrupada por dia (fuso local) + leitura. Desktop ≥1180px: duas colunas; abaixo, lista **ou** leitura em tela cheia
  (CSS puro com `@container ds-frame`). Ações otimistas com Desfazer; atalhos `j`/`k` (navega), `e` (arquiva), `u` (lida/não lida), `m` (marcar tudo como lido).
- `components/Reader.tsx` — papel + `ReaderSettings` ("Aa"), imagens de newsletter bloqueadas até "Carregar imagens", Ocultar/Descadastrar (com `confirm()`), "Abrir no <agente>".
- `screens/Channels.tsx` — matriz tipo × canal (a central é fixa); `screens/Senders.tsx` — remetentes de newsletter.
- `components/NotificationBell.tsx` — sino com contador (`useUnreadCount`: recarrega ao voltar ao app, a cada minuto e no evento `avisos:changed`);
  montado **uma vez** em `src/MobileBar.tsx` via `ShellExtrasProvider` e aparece na topbar de todo `AppShell`.
- Deep link `makima://avisos/<id>` → `/avisos#ler/<id>` (`lib/deepLink.ts`). `/api/notifications` **não** entra no cache do service worker (conteúdo privado).

### Kurisu — Flashcards (`src/pages/kurisu/cards/`)

- Offline: a sessão autenticada liga o sync. A revisão usa a fila do aparelho e guarda respostas com o mesmo identificador em tentativas repetidas. Desfazer cancela a resposta local ou sincroniza antes de desfazer no servidor. Oclusão de imagem fica para quando a conexão voltar.
- Em Baralhos, o menu ⋯ de cada baralho baixa a mídia dele para estudar offline ou apaga a cópia, com Desfazer baixando de novo (`offlineItem`); o progresso aparece na linha. A tela mostra o espaço usado, só quando há mídia, e recolhe as respostas recusadas. Sair da conta encerra o estudo e limpa o armazenamento offline, com confirmação antes de perder respostas que só existem no aparelho.

- O shell carrega `DecksScreen` em `/kurisu/cards`, `NoteEditorScreen` em `novo` e `nota/<id>` e `ReviewScreen` em `leve`, `revisar` e `revisar/<deckId>` sob esse caminho. A revisão usa o modo imersivo.
- A importação mostra uma prévia antes de gravar. Distribuir revisões por sete dias só envia `approved: true` após confirmação. As duas telas avisam que a ação não tem volta.
- `CardStage` isola os modelos em iframe sem acesso à origem do app. A página obtém as mídias com autenticação. O iframe recebe dados locais e a ponte valida a janela e a origem opaca. Kurisu Notes fica fora do modelo.
- O mouse sobre o texto fica dentro do iframe. A ponte manda a posição pelo canal privado (`{type:'mouse'}`, só eventos reais), e `ReviewScreen` a repassa ao `tilt`, que soma o lugar do iframe no card. Mensagens pela janela não valem.
- `Hinted` é o botão com uma frase curta: aparece ao apontar ou focar e, sem mouse, fica escrita embaixo.
- Sem `<script>`, a virada troca a face pela ponte, no mesmo documento. Se uma das faces tem script, o `srcDoc` recarrega, porque repetir `const`/`let` de topo no mesmo documento dá erro.
- Se a gravação passa de 400 ms, "Salvando…" (`role="status"`) ocupa o lugar dos botões de nota, sem cobrir o card, e o botão Baralhos continua livre. Se ela falhar depois da saída, um toast avisa.
- `useReviewSession` guarda no módulo as gravações pendentes, e `load()` espera por elas antes de buscar a fila. Assim, sair e voltar não traz de novo um card que ainda está sendo gravado.
- O verso e a fonte chegam ao iframe por um `MessageChannel` ligado ao documento atual. Se o iframe navegar para outra página, ela não recebe nada, e virar o card recarrega o documento.
- Espaço ou Enter revela a resposta. As teclas de 1 a 4 avaliam, R repete o áudio e Ctrl+Z desfaz. O menu Ações reúne atalhos, bandeiras, intervalos e som. Uma tentativa de reenvio mantém o UUID e a avaliação originais.
- Cada avaliação envia `expected_reps` (o `card.reps` que estava na tela). Um **409** indica que o card já foi respondido em outro lugar: o pedido é descartado, um toast avisa e a fila recarrega.
- Avaliar, enterrar, suspender e marcar bandeira oferecem Desfazer no toast, no botão do topo e em Ctrl+Z, da ação mais recente para a mais antiga. Erro, 409, recarga da fila ou "Outro bloco" não apagam esse histórico; sair da tela ou recarregar a página também não (ver `undo.ts`, abaixo). A exceção é o 409, ao responder ou ao desfazer: só as revisões daquele card saem do histórico (a daqui deixou de ser a última), a pessoa é avisada e a fila recarrega. Todo Desfazer de revisão envia `card_id` e o `client_rev_id` dela em `POST /review/undo`; se a rede cair, a nova tentativa repete o mesmo identificador (`duplicate: true` conta como sucesso). Desfazer durante uma gravação não faz nada e mantém o aviso.

**Editor de notas (`NoteEditorScreen`, spec 089 T031, entrega A: sem mídia nem áudio)**

- Rotas `/kurisu/cards/novo` e `/kurisu/cards/nota/<id>`. Na revisão ele abre por cima, em `?editar=<id>`, sem desmontar `ReviewScreen`: o progresso e o histórico do Desfazer continuam. Ao fechar, a fila recarrega.
- `core/editor.ts` tem as regras puras: lacuna (`wrapCloze`), quebra de linha ↔ `<br>` (campo intocado mantém o HTML original), cards que a nota gera (`cardOrds`, espelho de `_card_ords`) e troca de tipo.
- `noteWrites.ts` (`saveNote`) grava sem duplicar. Criar e editar levam `client_op_id`; editar leva também `base_version` e só o que mudou. Os pedidos em aberto são guardados antes do envio: sem resposta (ou com a página recarregada no meio), a nova tentativa os repete idênticos, e o que foi digitado depois entra em outro `PATCH`. O Desfazer reverte todas as revisões desse salvamento.
- 409 ao salvar não grava nada: o texto fica, e **Recarregar nota** junta as duas versões (vale o que a pessoa mudou; o resto vem do servidor). Se o mesmo campo mudou nos dois lados, um aviso diz qual, antes de salvar. 400 e 422 mostram o que ajustar.
- `undo.ts` é o histórico único do Desfazer dos flashcards: respostas, bandeira, enterrar e suspender da revisão, e criar, editar, apagar, pino e descarte do editor, na ordem em que aconteceram. Botão (`UndoButton`, que diz o que desfaz), Ctrl+Z e aviso pegam sempre a ação mais recente. São só dados em `sessionStorage` (`makima:cards:undo`): recarregar não perde nem a lista nem a ordem. Falha de rede mantém a ação para tentar de novo; recusa definitiva tira só aquela ação (409 em uma resposta tira as respostas daquele card) e explica. Se há texto novo no editor, desfazer um descarte troca os dois: o antigo volta e o novo fica guardado como ação desfazível (ao desfazer a própria troca, o que sai vai para o fim da fila, para não prender as ações mais antigas). Em Baralhos o botão aparece enquanto houver algo a desfazer.
- Rascunho (`drafts.ts`) em `sessionStorage` (`makima:cards:draft:<new|id>`), com o pedido sem resposta junto. Ao reabrir, só o que a pessoa mudou se sobrepõe ao que está salvo.
- `NotePreview` usa o `CardStage` (mesmo sandbox e CSP), com frente/verso e tema próprio por `data-ds-theme` no trecho. Fica aberta a partir de 900 px e recolhida abaixo disso.
- Atalhos: Ctrl+Enter salva e Ctrl+Shift+C cria a lacuna, ambos com botão. Em **Tipo de nota**, “Oclusão de imagem” abre o editor próprio (abaixo).
- Limpar (ou Descartar mudanças) leva junto os arquivos por enviar, e o Desfazer traz os dois. Salvar com um arquivo por enviar mantém o motivo da falha e cita o botão que está na linha.

**Oclusão de imagem (`OcclusionEditor`, spec 089 T032)**

- Abre em `/kurisu/cards/novo?tipo=oclusao` e em qualquer nota com `occlusion` (também por cima da revisão). Tipo importado sem campo de imagem fica no editor de texto.
- `OcclusionCanvas`: arrastar no vazio desenha (retângulo ou elipse), arrastar uma máscara move, tocar seleciona, o ponto do canto redimensiona. Pelo teclado: botão de adicionar no centro, setas movem, Shift+setas redimensionam, Delete remove. Polígono, rótulo e máscara girada do Anki se movem, mas não mudam de tamanho.
- `core/occlusion.ts` tem as regras puras: geometria, grupos, junção de versões, envio e desenho no estudo. Um grupo só de máscaras novas em nota existente vai em dois `PATCH` (a primeira ganha o número; as outras o reusam), e um Desfazer reverte os dois.
- `occlusionDrafts.ts` é a única fonte do que está na tela (memória e `sessionStorage`), então Desfazer e envio de imagem valem com o editor fechado. Ao recarregar depois de um 409, vale o que a pessoa mudou em cada máscara; o resto vem do servidor.
- O Salvar é uma barra fixa em qualquer largura. Com um aviso dentro (como o 409), ela volta ao fluxo e a tela rola até o aviso, sem cobrir Agrupar e Remover. Um rótulo maior que a imagem termina na borda dela.
- Cada ação no desenho entra no `undo.ts`. Desenhar e ajustar não mostram aviso (botão do topo e Ctrl+Z); as outras mostram.
- No estudo, `template()` tira o código das máscaras do campo e `drawOcclusion` põe as máscaras sobre a imagem no HTML do iframe, sem script. Para modelos importados, o script e o canvas do Anki saem. Máscara que não dá para desenhar vira um aviso no card.
- `fileName` decodifica `%XX` em nomes de imagem, como o servidor; nomes de áudio usam `soundName`, sem decodificar.

**Tela inicial (`DecksScreen`)**

- O título diz quantos cards há para hoje: `today_count` de `GET /decks`, calculado no servidor com os limites do dia. É uma conta, não a fila: irmãos que a fila esconderia ainda contam. Com revisões acumuladas, o painel de retomada traz os botões e o topo fica sem eles.
- Baralhos sempre abertos. O menu ⋯ conta, ao abrir, quantos cards **Desativar todos** e **Reativar todos** mudariam. O resto mora no menu **Mais**.
- **Apagar baralho** (menu ⋯, só com internet) usa `DELETE /decks/{id}`: confirma com a soma de cards e baralhos de dentro e oferece Desfazer (`deck_delete` no `undo.ts`). Filtrado não confirma, porque os cards só voltam para a origem. Resposta perdida vira `lostDeck`.

**Tela de cards (`BrowserScreen`)**

- Uma tela só: `/kurisu/cards/baralho/<deckId>` (um baralho e os filhos, com `deckTerm` = `did:<id>`) e `/kurisu/cards/navegar` (coleção toda; Baralhos ou Ctrl+K). Busca, filtros e card aberto ficam no endereço (`?q=`, uma chave por seção de filtro, `?editar=<nota>&card=<id>`).
- `CardFilters` monta a árvore com `GET /browser/facets` (Hoje, Bandeiras, Estado, Tipos de card, Baralhos, Etiquetas): um filtro por seção, seções combinadas. `BrowserSearch` completa e valida a busca escrita; `core/searchQuery.ts` tem as regras puras.
- `CardTable` mostra a tabela (telas `lg`/`xl`, modo Cards) com as colunas de `core/cardColumns.ts`; a escolha, o modo, e a ordem ficam em `usePrefs('kurisu.cards.table')`. Frente, Verso e Etiquetas não ordenam. Nas demais larguras e no modo Notas é lista.
- Card aberto: em `xl`, `NoteEditorScreen` em modo `panel` ao lado (↑/↓ trocam de card; `CardInfo` em **Informações**); abaixo disso ele ocupa a tela e a volta recupera a rolagem. Os filtros usam o painel comum (`FilterSplit`): coluna quando cabe, folha quando não.
- Interruptor **Ativo** por card e barra da seleção (Desativar, Reativar, Mover, Etiquetas; em Mais: Bandeira, Esquecer progresso, Apagar). `useSelection.ts` guarda a seleção (intervalo com Shift, **Selecionar todos** por `ids_only`; no celular, segurar e **Até aqui**). Ctrl+A, Esc e Shift+setas.
- `useBrowser.ts` busca páginas de 100 conforme a rolagem e desenha só as linhas visíveis (`ROW` ou `TABLE_ROW`). Com `stale` (linhas que não são da busca atual) nada pode ser marcado.
- Cada item escolhido guarda os cards que bateram com a busca, e a ação vai sempre por `card_ids`. Em Notas, os outros cards da nota não são movidos nem suspensos; Etiquetas e Apagar valem para a nota inteira.
- `BulkModal` mostra o alcance antes de gravar; em Mover há **Novo subbaralho…** (nome e "Dentro de"). `useBulk.ts` grava num pedido só (até 50 mil) e a nova tentativa repete o `client_op_id`.
- No `undo.ts`, `bulk` guarda a revisão da ação inteira (o Desfazer de um subbaralho novo devolve os cards e apaga o baralho se vazio). `lostBulk` é o pedido sem resposta: entra no histórico na hora e desfazer o repete para obter a revisão.

**Estudo personalizado (`FilteredDeckModal`, spec 089 T044)**

- Abre em Baralhos por **Estudo personalizado** (criar) ou pelas opções de um baralho filtrado (reconstruir, esvaziar, apagar). Quatro origens: esquecidos, etiqueta, novos extras e busca; nome e limite ficam em Mais opções.
- Reconstruir envia só o que mudou. Com mudanças na tela, Esvaziar e Apagar esperam.
- As quatro ações passam por `cardsApi.filtered(FilteredCall)` e entram no `undo.ts` como passo de baralho (`/decks/undo`). Sem resposta, `lostDeck` guarda o pedido: repetir devolve a mesma revisão. Na criação, o nome sugerido congela entre as tentativas.
- Na revisão, `item.reschedule === false` esconde os intervalos dos botões e mostra "Só treino".

**Exportar, Verificar coleção e Estatísticas (spec 089 T045, T046 e T055)**

- `ExportDialog` abre em Baralhos, em **Cuidar da coleção**. Sem baralho escolhido baixa a coleção (`.colpkg`); com um, Anki, CSV ou JSON. `cardsApi.exportFile` lê o nome em `Content-Disposition` e as mídias que faltaram em `X-Export-Warnings`. Fechar a janela cancela o download.
- `MaintenanceScreen` (`/kurisu/cards/manutencao`): abrir só lê. Corrigir e Limpar pedem confirmação, e a limpeza envia os nomes que estavam na tela. As duas entram no `undo.ts` como `care` (`/maintenance/undo`); itens que mudaram depois ficam como estão, e o aviso diz quantos. Resposta perdida vira `lostCare` no histórico: Desfazer ou aprovar de novo repete o mesmo `client_op_id`.
- `CardsStatsScreen` (`/kurisu/cards/estatisticas`): `core/stats.ts` converte `GET /stats` para o `StatsPage` do DS com `compare={false}`. Sem sequências, recordes ou comparação com o ano anterior. Só o ano atual: o calendário cobre 365 dias, e o anterior viria pela metade. Próximas revisões e detalhes ficam recolhidos.
- No DS, `StatsPage` ganhou `compare` e `Distribution` ganhou `label`, `text` e `max`.

**Pontes, ajuste ao histórico e quadro (spec 089 T051, T053, T057, T058 e T060)**

- **Caderno → cards:** no menu ⋯ da nota, **IA: sugerir flashcards…** abre `SuggestCardsDialog`. A nota é salva antes, a IA só propõe, e vão para o baralho só os cards marcados.
- **Tutor → card:** em `/violet`, a análise de inglês tem **Criar card** (`TutorCard`). Depois de criar, o botão vira **Desfazer card**.
- As duas usam `sendBridge` (`cards/bridges.ts`) e entram no `undo.ts` como `bridge` (`/bridges/undo`). Resposta perdida vira `lostBridge`: tentar de novo ou desfazer repete o mesmo pedido.
- **Opções de baralho (`PresetTuning.tsx`):** **Ver a carga prevista** simula 90 dias por nível de lembrança; escolher um nível só mexe no controle, e gravar continua no Salvar. Em Avançado, **Procurar ajuste** calibra os pesos; Aplicar só aparece com `improved: true`, pede confirmação e tem Desfazer (`lostWeights` se a resposta se perder). Nenhum dos dois aparece em opções ainda não salvas.
- **Praticar**, na revisão, abre o `WhiteboardOverlay` sobre `.kc-stage.kc-board-host`. Com ele aberto os atalhos da revisão param; os botões de resposta continuam valendo.
- Na home da Makima, **Começar leve (5 cards)** abre `/kurisu/cards/leve`. Fica fora do painel do dia: funciona mesmo se ele não carregar.

**Propostas da Kurisu (`ProposalsScreen` e `ProposalDiffModal`, spec 089 T036)**

- Rota `/kurisu/cards/propostas`. As propostas nascem no chat (tools MCP); a tela só lê e decide.
- `core/diff.ts` compara os dois lados por palavra (japonês, por letra), só com texto: o conteúdo pode trazer HTML de baralho importado, que aparece escrito e nunca vira elemento. Só o miolo de um trecho igual e longo é encurtado ("trecho igual"); o que mudou aparece sempre inteiro. Formatação comum sai da leitura e fica em **Ver o HTML** (também como texto); script, evento `on*`, moldura ou link estranho aparecem escritos. Texto japonês leva `lang="ja"`. Partes recolhidas só são comparadas ao abrir.
- Aprovar, Rejeitar, Desfazer lote e Reabrir entram no `undo.ts`. O Desfazer parte do estado atual da proposta no servidor: se a resposta se perder no meio, tentar de novo continua de onde parou; se ela mudou em outro lugar, nada é alterado. Desfazer uma aprovação devolve a proposta para decidir. Desfazer um Reabrir a deixa como rejeitada, mesmo que antes estivesse desfeita (os cards ficam iguais nos dois casos).
- Avisos ao aplicar mantêm a janela aberta, recebem o foco e são contados no toast. O erro aparece no rodapé, junto dos botões; um 409 mostra o motivo e relê a proposta sem perder o lugar da leitura.

**Modelos de card (`ModelsScreen` e `ModelEditor`, spec 089 T033)**

- Rotas `/kurisu/cards/modelos` e `/kurisu/cards/modelos/<id>`. A lista mostra os 3 mais usados e recolhe o resto. Um modelo novo começa de frente e verso, de lacunas ou da cópia de outro.
- O editor tem Frente, Verso e Estilo no `CodeEditor` do DS, com a prévia (`NotePreview`, mesmo iframe isolado) acompanhando o card e o lado abertos. Cada campo aparece com o próprio nome. Campos, Cards por nota e Avançado ficam recolhidos.
- `core/models.ts` tem as regras puras. `nextChange` diz o próximo `PATCH` só com o que mudou; renomear e mudar de lugar o mesmo campo vira dois pedidos, porque o servidor descobre o renome pela posição. `merge` junta a versão daqui com a do servidor e lista o que mudou nos dois lados.
- `modelDrafts.ts` guarda o rascunho e o pedido sem resposta em `sessionStorage` (`makima:cards:model:<id>`). A nova tentativa repete o mesmo `client_op_id`. Um 409 mantém o texto e oferece **Recarregar modelo**.
- Criar, salvar, apagar, descartar e tirar um card ou campo do rascunho entram no `undo.ts`. Um salvamento com dois pedidos é um só Desfazer.

**Opções de baralho (`DeckPresetModal`, spec 089 T034)**

- Abre pelo botão de cada linha em Baralhos. À vista: opções usadas, novos e revisões por dia e a retenção desejada (`Slider` com `magnetic`). O resto fica em Avançado, que abre sozinho se houver algo a ajustar lá.
- A janela diz para quais outros baralhos as opções também valem. **Novas, só para este baralho** cria uma cópia com as mudanças e já a usa; o Desfazer volta o baralho e apaga a cópia.
- Desfazer com a janela ou o editor de modelos abertos atualiza só o que a pessoa não mexeu: o digitado, o lado, o card e as seções abertas ficam (`useKept` também segura a tela se a recarga falhar).
- `core/presets.ts` lê e escreve os passos como no Anki (`1m 10m 1d`) e devolve só o que mudou.
- `PATCH /presets/{id}` não recebe `base_version`: a tela relê as opções antes de gravar e avisa se o mesmo valor mudou em outro lugar. Resta uma janela curta entre a leitura e a gravação.

### KurisuShell — Caderno (`src/pages/kurisu/`) — no Design System (spec 080)

Rota `/kurisu/*` · API `kurisuApi` (`kurisuApi.ts` → `/api/kurisu/*`) · arte "Padrão Makima" (`usePrefs('kurisu')`: arte + fonte do texto).
Rotas por hash: `#inicio`, `#notas[/pasta/<caminho>|/tag/<tag>|/sem-tag|/fixadas]`, `#nota/<id>`, `#lixeira`, `#estatisticas`, `#grafo[/<id da nota>]` (`lib/routes.ts`).

- `components/explorer/Explorer.tsx` (spec 090) — a lateral **inteira** do Caderno, pela prop `side` do `AppShell`: cabeçalho Kurisu (`KurisuMenu`, com telas, espaços, sincronização, tema, preferências e agentes), modos **Arquivos · Busca · Tags**, rodapé com o total e separador de largura (`prefs.sideWidth`, 240–480 px). `VirtualTree` desenha só as linhas à vista e cuida do teclado ARIA e do arrastar; `lib/explorer.ts` monta as linhas; `lib/useExplorerTree.ts` carrega `GET /tree?include_files=true` (só recarrega em mudança de estrutura). Mudança de organização passa por `k.restructure` e avisa com `toastUndo` (`lib/undo.ts`); as antigas ficam em "Desfazer ações recentes…" (`UndoDialog`).
- **Servidor sem `files`** (`k.legacyNav`): volta a navegação anterior, descrita no item abaixo, com a coluna de lista em `Notes`.
- **Casca (spec 090):** `components/explorer/` é a lateral inteira (`side` do `AppShell`): Arquivos, Busca e Tags, com o menu Kurisu no cabeçalho. Vira gaveta até 680 px. Na tela Notas `side.topbar = false` tira a barra do topo; o menu Kurisu recebe o que morava nela (`useShellSide().openPalette` e `.extras`). As outras telas do Caderno mantêm o topo.
- **Abas, barra e rodapé (spec 090):** `components/TabStrip.tsx` + `lib/useTabs.ts` (IDs na sessão, por conta e espaço; a rota diz qual é a ativa), `components/NoteBar.tsx` e o rodapé em `NoteWorkspace`. `lib/noteSessions.ts` guarda por ID o editor, a rolagem, os desenhos e o painel de propriedades.
- **Propriedades (spec 090):** `components/Properties.tsx` lê e edita o YAML inicial por trechos (`lib/frontmatter.ts`); `lib/frontmatterEditor.ts` oculta o bloco no CodeMirror sem tirá-lo do texto, e `lib/noteProperties.ts` liga os dois (uma edição = um passo do histórico e um Desfazer, que vale mesmo com outra aba aberta). Abrir, recolher e alternar a fonte não gravam. O `NoteSaver` confere o texto com `validate`: YAML quebrado ou campo técnico alterado fica no rascunho ("Propriedades a revisar") e não vai ao servidor. O editor preserva CRLF.
- **Painel direito (spec 090):** `components/panel/` — `useNotePanel` (ao lado ≥ 920 px, por cima, gaveta ≤ 680 px), `SidePanel` (moldura), `Outline`, `KurisuTools`;
  `components/Connections.tsx` e `lib/connections.ts` (links de saída, relacionadas). O `NoteWorkspace` desenha o conteúdo por portal no espaço reservado em `Notes`.
- `components/SideNav.tsx` — a barra lateral anterior: entra no `AppShell` por `navSlot` (como a Kaguya) e traz as seções (Início, Hoje, Notas, Fixadas, Lixeira), as **Pastas** (aninhadas, com "+" para nova pasta) e as **Tags** (recolhíveis). Em barra de ícones (640–899 px) a árvore some e o topo da lista ganha o menu "Pastas e tags"; no celular a árvore fica na gaveta do shell, que fecha ao escolher um item (`.ds-nav-item`).
- **Ordem e espaço (fatia 7a):** pastas e tags se reordenam por arrastar (`@dnd-kit`: alça à esquerda, 5 px no mouse, 250 ms de segurar no toque, teclado) — antes/depois = reordena entre irmãs; no meio de uma pasta = muda de mãe (renomeia o caminho, com `confirm()` que diz quantas notas mudam e avisa se vai mesclar). Tag só reordena entre irmãs. Alternativa sem arrastar: menu "…" da linha (Subir/Descer na barra, **Mover para…**, Espaço herdar/Pessoal/Trabalho). Regras puras em `lib/treeDnd.ts` (`resolveDrop`, `moveDrop`, `shiftDrop`, `moveTargets`, `applyOrder`), execução em `lib/treeOps.ts`, menu e diálogos em `components/FolderActions.tsx`. O seletor **Tudo · Pessoal · Trabalho** fica no topo (`prefs.space`, lembrado) e filtra Início, lista, árvore, busca, ⌘K, Estatísticas, Grafo e Perguntar; "Nova nota" no espaço Trabalho pede a pasta quando a atual é a raiz. A seção recolhida de cada pasta/seção também é lembrada (`prefs.collapsed`).
- `screens/Notes.tsx` — duas colunas (lista | editor); abaixo de 900 px de largura do próprio caderno (`@container`) é um painel por vez
  (lista → nota). `Ctrl+\` recolhe a lista (modo foco). `screens/Home.tsx` (hero + recentes/fixadas) e `screens/Trash.tsx`.
- `screens/Stats.tsx` — Estatísticas no `StatsPage` do DS (`GET /stats`): notas e palavras escritas, dias escrevendo, órfãs, mais linkadas. `screens/Graph.tsx` — constelação com modos Tudo (padrão), Notas e Tags. Em `#grafo`, `#grafo/<id>` ou `#grafo/tag/<nome codificado>`, o SVG usa posições calculadas em Web Worker e mostra citações contínuas e associações tracejadas. A pasta vem da árvore do espaço e restringe a consulta antes do limite de notas. Busca e filtro de tag atuam no recorte carregado. Clique ou Enter/Espaço abre as conexões. Arraste para navegar ou mover um ponto e use pinça, roda ou botões para ampliar. O painel lista relações visíveis e permite navegar por nota ou tag. Com uma nota selecionada, passe o mouse ou o foco sobre um vizinho para isolar a ligação. Tela cheia amplia o mapa até Esc. Pasta, tag e tags de uma nota só ficam no painel **Filtros** (spec 110), junto com **Aparência do mapa** (tamanho, intensidade das linhas, distância, repulsão, brilho e densidade de títulos). Os ajustes e filtros de pasta, tag e tags únicas ficam no navegador por espaço (`kurisu.graph.v2.<espaço>`) e podem ser restaurados.
- `components/NoteWorkspace.tsx` — liga o `NoteEditor` do DS à API: carrega a nota, status Salvo/Salvando/Offline, sumário e informações, cápsula de formatação,
  versões, mover/renomear, lixeira com Desfazer. Nota recém-criada já abre com o título selecionado (é só digitar); "Continuar de onde parou" abre com o cursor no fim.
- **Escrita:** a superfície contínua do Caderno usa `notebookDocument.css` e os tokens semânticos de `[data-kurisu-caderno]`. O nome do arquivo aparece acima do Markdown. A barra de ações recolhe ao digitar.
  **Aa** no rodapé abre fonte, entrelinha, tamanho, largura e tipografia esperta. Os mesmos controles ficam nas Preferências. O padrão é letra lisa, 17 px, entrelinha 1,5 e 100 letras. A reversão do último ajuste fica disponível após recarregar.
  **Modo zen** (`Ctrl+\`, Esc sai) usa o `immersive` do `AppShell`; o **sumário** fica no painel direito (`components/panel/Outline.tsx`); **contador e meta do dia** (`components/WordCount.tsx`, `GET /today`). A versão 4 das preferências preserva valores gravados e usa os padrões nas chaves ausentes ou nas medidas nulas.
- `lib/saver.ts` (`NoteSaver`) — gravação automática com debounce, um por app (grava mesmo ao trocar de tela), `base_hash` previsto após escritas na fila offline. O que espera envio fica numa fila de etapas: o texto digitado ocupa uma só, e cada edição de propriedade tem a sua (um registro de Desfazer por edição, mesmo com rede lenta). A versão da nota é uma sequência, não o hash: texto feito sobre uma versão que já saiu vai com `STALE_BASE` e só pode virar cópia;
  **depois de um conflito o texto do servidor volta ao editor e o do usuário fica na cópia de conflito** (nunca sobrescreve em silêncio).
  Todo texto sai com o hash da **versão em que foi escrito** (`version`): canvas saindo da tela ou imagem que subiu tarde, feitos sobre
  uma versão que já saiu, viram cópia (`copied`). Nota reescrita pelo servidor entra por `adopt`/`reconcile`, que mantêm o que está
  pendente aqui; quem abre uma nota parte de `textOf` (o texto mais novo do aparelho), nunca de uma leitura guardada;
- Escritas passam por `writeOrQueue` (fila offline + `Idempotency-Key`); leituras não são guardadas offline (privacidade, como o diário).
- `lib/dates.ts` — instante ISO → dia local (nunca `slice(0, 10)`: UTC adianta o dia depois das 21h).
- O editor vive em `src/design/ui/note-editor/` (CodeMirror 6, live preview, `FormatBar`); o motor puro em `src/design/core/notes.ts` (espelho de `agents/kurisu/notes/mdparse.py`).

**Fatia 2 — links, `@`, `/` e modelos**
- `lib/tabLayout.ts` e `lib/useTabActions.ts` — clique comum reutiliza a aba ativa. Ctrl/Cmd+clique ou botão do meio abre outra, Ctrl+Alt+clique abre ao lado. Uma nota tem no máximo uma aba. A trava é independente dos favoritos. Edições da sessão continuam protegidas após o salvamento. Pendências, erros, conflitos e rascunhos de propriedades impedem a substituição e o fechamento em lote. O último lote pode ser desfeito pelo menu mesmo após recarregar.
- `screens/Notes.tsx` — dois painéis com no mínimo 360 px cada e divisor de 8 px ajustável pelo ponteiro ou setas. Duplo clique ou Enter centraliza. F6 alterna o foco. Em telas estreitas a faixa se reúne temporariamente. A sessão guarda IDs, proporção e organização por conta e espaço. Cada nota tem editor, histórico e painel de propriedades próprios em `NoteSessions`.
- `components/Connections.tsx` — painel "Conexões" no fim do texto (como no Obsidian): "Citada em N notas" (backlinks com a linha de contexto), "Citada sem link"
  (botão **Linkar** por trecho e **Linkar todas**), "Pessoas citadas" (abre `/people#pessoa/<id>`) e "Itens citados" (deep link do agente). Quatro estados do DS;
  recarrega a cada gravação e quando a janela volta ao foco.
- `lib/useTitleFollow.ts` + `lib/titleFollow.ts` (`TitleFollower`) — o `# Título` conduz o nome do arquivo: só chama `syncName` quando o título "assenta"
  (cursor sai da linha, blur, troca de nota, 2,5 s parado); mostra o toast "Renomeado para “X” · N links atualizados" só quando N > 0.
- `lib/links.ts` (`findLinked`) — acha o link sob o cursor/clique. `NoteWorkspace` resolve o clique pelo índice local, depois por `/resolve`; se a nota não existe, **cria**
  com aquele título (link tracejado = ainda não existe). `[[nota#Título]]` rola até o título.
- Autocomplete do editor (`CompletionData` assíncrono): `[[` notas (e `#` títulos da nota escolhida), `@` pessoas da Komi (rotas da Violet), `/` em dois níveis
  (`/akane` → `/akane Matrix`) e `/modelo` (lista os modelos e insere o texto renderizado no servidor). `![[nota]]` vira um card com título e prévia (transclusão completa fica para a fatia 3).
- **Modelos:** "Nova nota → De um modelo…" (`TemplatePicker`), "Salvar como modelo" no menu da nota e comando na paleta.

**Fatia 3 / 3b / 3c — texto dos agentes na nota (Frieren, Akane, Marin, Mai e Komi)**
- `lib/attachments.ts` — anexos (fatia 4): `sendAttachment(file)` valida (20 MB, imagem/PDF), envia e devolve o caminho com aviso em tela se falhar; `openAttachment(path)` baixa com `authFetch` e devolve um blob URL em cache (o `<img>` não manda o bearer do app). Ligados ao `NoteEditor` por `onAttach` e `preview.attachment` (`NoteWorkspace`, `useNoteCompletion`).
- `lib/SyncProvider.tsx` + `lib/sync.ts` + `components/SyncChip.tsx` (fatia 5b) — o estado do espelho (`GET /sync`, a cada 30 s; 3 s enquanto sincroniza) mora num provider acima do shell; o **indicador do topo** (`topbarExtra`) mostra sincronizado/pendentes/sincronizando/erro e abre o diálogo; a lista marca com um ponto as notas `sync === 'pending'`; terminar um ciclo recarrega notas e pastas.
- `components/SyncDialog.tsx` — "Sincronizar com o Obsidian" (fatias 5/5b): estado do espelho Git, **Conectar/Desligar**, **Sincronizar agora** e as abas **Pendentes**, **Prévia** (`GET /sync/preview`, automática antes de conectar) e **Atividade** (histórico); conflitos abrem a nota (`onOpenNote`). Fatia 5c: bloco "A IA juntou N notas" (`status.merges`) com **Versão do Caderno** / **Versão do Obsidian** (`syncRestoreMerge`). Aberto por Preferências → Obsidian (Git) e pelo comando `Ctrl+K` → *Sincronizar com o Obsidian…*.
- `components/AskDialog.tsx` + `lib/ask.ts` (fatia 6) — **Perguntar às notas** (botão no Início): pergunta → resposta com citações `[n]` que viram botões e abrem a nota de origem, mais a lista de notas usadas; sem resposta nas notas, mostra "Não encontrei…". `splitAnswer` (puro) só vira citação o número que tem fonte.
- `components/AiDialog.tsx` (fatia 6) — **IA: resumir, sugerir links/tags, extrair tarefas** (itens do menu "Mais ações" da nota). Antes de pedir, grava o que está pendente (`saver.submit`); mostra a **proposta** com marcação por item (o resumo é editável) e só grava no **aceite**: devolve a nota atualizada (`onApplied` → `saver.rebase` + `replaceText`) ou, em tarefas, avisa quantas foram criadas na Kaguya. Nota que mudou desde a proposta mostra o aviso e não aplica.
- `components/SectionEditor.tsx` — editor compacto de UMA seção da nota de um item (o `NoteEditor` do DS com `@` e `/`). Carrega por `kurisuApi.itemText`, grava sozinho
  (debounce 600 ms, um pedido por vez) por `putSection` e mostra "Salvo no Caderno / Salvando… / Não salvou". Conflito: toast, o texto atual volta ao campo e o digitado fica numa cópia no Caderno.
  Falha de carga tem "Tentar de novo". Não faz flush ao desmontar (o último trecho pode se perder se a página fechar nos 600 ms finais).
- `components/EntityBar.tsx` — faixa no topo de uma nota ligada a um item ("Livro · Duna", "Abrir o livro", aviso do último erro de sincronização); `entityHref` monta o link do agente.
- `components/ItemNoteField.tsx` — o campo de texto de um item (`agent`, `type`, `id`, `section`, `label`): o `SectionEditor` atrás de `React.lazy` + `Suspense` (mantém o bloco do editor fora do bundle principal; o limite de precache do PWA é 2 MiB) e o botão "Abrir no Caderno" (`kurisuApi.openItemNote` → `/kurisu#nota/<id>`). Usado em `frieren/screens/BookDetail.tsx` (Resenha), `akane/screens/MovieDetail.tsx` (Anotações), `marin/screens/AnimeDetail.tsx` e `mai/screens/DetailScreen.tsx` (Resenha). Os formulários de sessão usam o
  `SessionTextField` (abaixo): o texto vai com o registro e chega à nota pelo espelho do servidor.
- `components/SessionTextField.tsx` + `SessionTextEditor.tsx` — o texto de UMA sessão dentro de um formulário (`value`, `onChange`, `label`, `placeholder`, `size`, `onSubmit`): o mesmo `NoteEditor` com `@`/`/`, atrás de `React.lazy` (chunk à parte, o bundle principal não cresce). NÃO grava sozinho: devolve o texto ao formulário, que salva com o registro. `onSubmit` repassa o Ctrl/Cmd+Enter (o CodeMirror o engoliria como "linha em branco") depois de empurrar o texto ainda no debounce. Usado em `frieren/components/LogForm.tsx` e `SessionEditor.tsx`, `akane/components/LogForm.tsx` e `SessionEditor.tsx`, `marin/components/LogForm.tsx` e `mai/modals/LogWatchModal.tsx` (dentro de `data-agent="mai"`). `useNoteCompletion.ts` guarda o autocomplete e as ações do preview, compartilhados com o `SectionEditor`.
- `components/OpenInNotebookButton.tsx` — só o botão "Abrir no Caderno" (sem o editor), usado pelo `ItemNoteField` e pela aba **Anotações** da Komi (`komi/components/person/NotesTab.tsx`, aparece quando há anotação ativa). A aba da Komi segue com a lista estruturada (tipo, espaço, sugestões da IA), que é a tela de edição desse dado; o texto livre da nota da pessoa vive na **Nota completa** (abaixo).

**Fatia 7 — cartões dos agentes e Nota completa**
- **Cartões** (`design/ui/note-editor/blockCards.ts`): os callouts `> [!marcacoes]`/`[!sessoes]`/`[!anotacoes]`/`[!interacoes]` aparecem no `NoteEditor` como cartão (ícone do agente, título, contagem e prévia) em vez do Markdown cru. `StateField` com `Decoration.replace({ block: true })` + `atomicRanges`; o `eq()` do widget evita recriar o DOM a cada tecla. **Alça** arrasta o cartão para qualquer linha (eventos de ponteiro, funciona em toque; indicador de destino; um só `dispatch` = um desfazer); **↑/↓** movem para antes/depois do parágrafo vizinho (teclado e celular); **Editar** abre o `CardDialog`. Cursor dentro do cartão (teclado) volta ao Markdown cru (`.nb-card-rawline`). O cartão usa `contain: inline-size` porque `.cm-content` é flex — sem isso estoura a largura em 375 px.
- Motor puro `design/core/noteBlocks.ts` (espelho de `agents/kurisu/notes/sections.py`: achar cartões, `planMove`, `stepDropLine`), testado em `noteBlocks.test.ts`. Prop `cards?: { onEdit(key, inner) }` do `NoteEditor` liga o recurso (**ligado** em `NoteWorkspace` e no `FullNoteEditor`; **desligado** no `SectionEditor`); o handle ganha `replaceCard(key, content)`.
- `components/CardDialog.tsx` — modal do DS com um `NoteEditor` do conteúdo interno do cartão (`@` e `/` funcionam) e uma dica por tipo; no cartão **gerado** (`interacoes`) avisa que o que se muda ali não volta para o perfil da Komi. Salvar regrava só o trecho do cartão.
- **Nota completa** — `components/FullNoteField.tsx` (colapsável, `React.lazy`) + `FullNoteEditor.tsx`: a nota inteira do item, com os cartões ligados, na página do livro (`frieren/screens/BookDetail.tsx`), filme, anime, série e pessoa (aba Anotações da Komi). Carrega por `kurisuApi.openItemNote` + `kurisuApi.get` e grava por `kurisuApi.saveText` (o mesmo `NoteSaver` do Caderno, com `base_hash` e cópia de conflito). `ItemNoteField` ganhou o campo no fim. `lib/itemNoteSync.ts` avisa (`CustomEvent kurisu:item-note-changed`) para o `SectionEditor` e o `FullNoteEditor` da mesma página se manterem em dia — quem grava não se ouve.
- `scripts/migrate_kurisu_blocks.py` converte as notas existentes para cartões (ver `agents/kurisu/notes/AGENTS.md`).


## Painel Registrar (`src/quick/`, spec 097)

Abre pelo **Registrar** da barra de baixo, no celular, e pelo botão ao lado do sino, no computador.
Na nota aberta do
Caderno, que esconde a barra do topo, fica no menu "⋯". No celular é uma barra
que sobe do pé da tela; no computador, uma janela pequena. `App.tsx` monta o `QuickProvider` uma vez, e `src/MobileBar.tsx`
entrega botão e painel ao `ShellExtrasProvider`.

- **Escrever:** a prévia aparece sozinha ao parar de digitar; cada campo é uma etiqueta que se toca para corrigir, e o que a
  pessoa corrigiu não é trocado pela prévia seguinte (`model.ts::keepHand`). Se falta um dado, pergunta só ele. Enter salva.
- **Atalhos:** a primeira opção é a ação principal do agente aberto (`useShellPrimary`); depois, até 6 fixados (`catalog.ts`).
  Atalho para outro agente navega com `?registrar=1`, lido uma vez pelo `QuickProvider`.
- **Recentes** (`Recents.tsx`): 30 dias, com Editar, Desfazer e Refazer. Item que mudou depois (409) mostra a revisão antes.
- **Sem internet:** vai para a fila do aparelho (`lib/offlineWrites.ts`) e dá para cancelar antes do envio.
- **Rascunho** (`lib/drafts.ts`): por conta, sobrevive a fechar e recarregar, some ao salvar e ao sair da conta.
- **Chat:** só com toque, e o texto cai na caixa de mensagem sem ser enviado. Assunto de saúde não oferece o Chat.
- **Atualizar a tela depois de salvar:** `onCaptured(fn)` em `quick/actions.ts` (usado por Hoje, Nami, Kaguya e Kurisu).

## Busca e fixados (`src/search/`, spec 097)

No celular, **Buscar** na barra abre a busca em tela cheia por cima da tela atual, com o campo embaixo, perto do teclado. No
computador, `Ctrl+K` abre a paleta com os mesmos resultados, e "Ver tudo, filtrar e fixar" abre a busca completa. `App.tsx` monta o `SearchProvider` uma vez.

- **`SearchSheet.tsx`**: resultados por agente; filtros de tipo, período e agente (tocar no nome dele) sem perder o texto. Fonte que
  não respondeu aparece com "Tentar de novo", e as outras continuam na tela.
- **`actions.ts`**: ações junto dos resultados ("despesa" mostra Registrar gasto e Abrir Orçamentos). "Buscar em <agente>" leva o texto
  para a busca própria da tela, inclusive a do diário. Os comandos da tela não entram, porque trazem nomes de listas da pessoa.
- **`recents.ts`**: até 6 buscas, por conta, só no aparelho. Dá para limpar (com Desfazer) e desligar; somem ao sair da conta, e busca
  com cara de saúde nunca é guardada.
- **`Pins.tsx`**: blocos do Hoje, de Apps e da busca. Fixar, retirar e mudar a ordem têm Desfazer. Item apagado no agente explica o que
  houve e oferece retirar só aquele atalho.

## Navegação no celular (spec 097)

- **`src/MobileBar.tsx`** — os cinco itens da barra (Hoje, Buscar, Chat, Apps, Registrar), quando cada um fica marcado, e a
  `StartPage` (página inicial). Tocar no lugar em que já se está sobe até o começo.
- **`src/lib/navMemory.ts` + `NavMemoryObserver.tsx`** — última tela e rolagem de cada agente, só na memória da sessão; some ao sair da
  conta. `useOpenAgent()` abre um agente onde a pessoa parou; `navigate(url, { state: RESUME })` repõe a rolagem.

## App Android: receber, avisar, travar e usar sem internet (specs 099 a 104)

- **Receber (`src/incoming/`)** — o que vem do "Compartilhar" do Android ou do computador abre a tela de receber, com um destino sugerido no próprio aparelho. "Guardar" deixa em Guardados. Assunto de saúde perde o título e nunca passa pelo leitor do Google.
- **Fotos e exportar (`src/media/`)** — `PhotoPicker` diminui a foto e tira o local antes de enviar. Toda tela que exporta usa `ExportMenu`, e a permissão só é pedida no uso (`Permissions`).
- **Trava (`src/native/`)** — PIN, padrão ou senha da Makima, com digital opcional, para o app todo ou por agente (`AreaLock`). O código é conferido no código nativo e nunca vem ao servidor.
- **Sem internet (`src/offline/`)** — `layer.ts` responde às leituras pelo cofre quando a rede falha; `rules.ts` diz o que cada gravação muda na tela; o conflito mostra as duas versões. Tela nova offline: endereço em `offline_catalog.py`, regra em `rules.ts` e rota em `idempotency.py`.
- **Continuar (`src/handoff/`)** — `ResumeOffer` oferece o ponto em que a pessoa parou e nunca move a tela sozinho. `SendContent` manda link, texto ou arquivo, e o outro aparelho pergunta.
- **Modos do Hoje** — ordem e blocos por modo, com até 3 próprios; ver MakimaShell.
- **Experimentos (`src/experiments/`)** — um por vez, 14 dias. A lista `EXPERIMENTS` está vazia: cada um entra só depois do "sim" do dono.

## Cliente de API

Todos os domínios compartilham o mesmo mecanismo base em `src/lib/api.ts`:

```ts
// lib/api.ts (simplificado)
const api = {
  get: (url: string) => fetch(url, { credentials: "include" }).then(parse),
  post: (url: string, body: unknown) =>
    fetch(url, { method: "POST", headers: { "Content-Type": "application/json" },
                 body: JSON.stringify(body), credentials: "include" }).then(parse),
  // patch, put, del — mesmo padrão
};
```

`credentials: "include"` garante que o cookie `makima_session` seja enviado em toda requisição.
Em erros HTTP (`!response.ok`), o wrapper lança `Error("HTTP <status>")`.

**Clientes por domínio:**

| Objeto | Onde | Endpoints cobertos |
|---|---|---|
| `api` | `lib/api.ts` | base; reexportado para usos avulsos |
| `violetApi` | `pages/violet/violetApi.ts` | todos os `/api/journal/*` |
| `frierenApi` | `pages/frieren/frierenApi.ts` | todos os `/api/books/*` |
| `namiApi` | `pages/nami/namiApi.ts` | todos os `/api/finances/*` |
| `kaguyaApi` | `pages/kaguya/api.ts` | todos os `/api/tasks/*` |
| `akaneApi` | `pages/akane/akaneApi.ts` | todos os `/api/movies/*` |
| `marinApi` | `pages/marin/marinApi.ts` | todos os `/api/animes/*` |
| `maiApi` | `pages/mai/maiApi.ts` | todos os `/api/series/*` |
| `komiApi` | `pages/komi/komiApi.ts` | todos os `/api/people/*` |
| `kurisuApi` | `pages/kurisu/kurisuApi.ts` | todos os `/api/kurisu/*` |
| `yatoApi` | `pages/yato/yatoApi.ts` | todos os `/api/travel/*` |
| `avisosApi` | `pages/avisos/notificationsApi.ts` | todos os `/api/notifications/*` |
| `makimaApi` | `pages/makima/makimaApi.ts` | `/api/hub/*`, `/api/chat/*` |

**`uploadIcon`** em `namiApi.ts` usa `fetch` cru com `FormData` (o wrapper não suporta multipart).

## Theming e personagens

> **Design System Makima.** Existe um padrão compartilhado em `webapp/frontend/src/design/` (tokens
> `--ds-*`, tema global, `AppShell`, componentes, coleções, captura rápida, estatísticas), com
> página de referência em `/design` (abas Início, Treinos, Estatísticas, Componentes — com o bloco "Movimento (v2)" —
> e **Laboratório**, onde três direções ficam lado a lado antes de construir; `views/Lab.tsx`). Em desenvolvimento,
> `/design-preview.html` (`pages/design/preview.tsx`) monta o `/design` sem login nem backend; não entra no build de
> produção. Os shells abaixo ainda usam a identidade própria de cada
> um (`legacy`) e migram um por vez — ver [`DESIGN_SYSTEM.md`](DESIGN_SYSTEM.md) (guia) e
> [`DESIGN_CONFORMANCE.md`](DESIGN_CONFORMANCE.md) (status por página). No padrão, cada agente
> mantém só a **cor de identidade** (`agents.json`) e o retrato; a estrutura é igual para todos.

Cada shell tem identidade visual própria baseada num personagem de anime:

| Shell | Personagem | Imagem | Arquivo CSS | Classe raiz |
|---|---|---|---|---|
| NamiShell | Nami (One Piece) | `nami.jpg`, `nami-hero.png` | `nami.css` (complementos do DS) | `.ds-app` (Design System) |
| VioletShell | Violet Evergarden | `violet.png` | `violet.css` (complementos `.vl-*` do DS) | `.ds-app` (Design System) |
| FrierenShell | Frieren Beyond Journey's End | `frieren.png` | `frieren.css` (complementos `.fr-*` do DS) | `.ds-app` (Design System) |
| KaguyaShell | Kaguya (Kaguya-sama: Love is War) | `kaguya.jpg` | `kaguya.css` + `legacy.css` (complementos `.kn-*` do DS) | `.ds-app` (Design System) |
| AkaneShell | Akane Kurokawa (Oshi no Ko) | `akane.png` | `akane.css` (complementos `.ax-*` do DS) | `.ds-app` (Design System) |
| MarinShell | Marin Kitagawa (Sono Bisque Doll) | `marin.png` | `marin.css` (complementos `.mr-*` do DS) | `.ds-app` (Design System) |
| MaiShell | Mai Sakurajima (Seishun Buta Yarou) | `mai.png` | `mai.css` (complementos `.ma-*` do DS) | `.ds-app` (Design System) |
| KomiShell | Komi Shouko (Komi-san) | `komi.png` | `komi.css` (complementos `.km-*` do DS) | `.ds-app` (Design System) |
| KurisuShell | Kurisu Makise (Steins;Gate) | `kurisu.png` | `kurisu.css` (sobre DS) | `.ds-app` (Design System) |
| YatoShell | Yato (Noragami) | `yato.png` | `yato.css` | Design System (`.yt-*`) |
| AvisosShell | — | retratos por agente | `avisos.css` (sobre DS) | `.ds-app` (Design System) |
| MakimaShell | Makima (Chainsaw Man) | `makima.png` | `makima.css` (sobre DS) | `.ds-app` (Design System) |

**Como o theming funciona:**
1. Nos shells no Design System, a cor de identidade vem de `design/agents.json`, o tema claro/escuro/sistema é global e a voz tipográfica vem de `design/art/*.css` (preferências em `localStorage` via `usePrefs`).
2. Não há mais shell legado: o CSS de cada agente só complementa o Design System.

**Tokens Tailwind:** `tailwind.config.js` mantém tokens legados de apoio; todos os shells usam `--ds-*` (Design System).

## Build e desenvolvimento

Scripts disponíveis em `webapp/frontend/`:

```bash
# Modo de desenvolvimento — HMR no localhost:5173
npm run dev

# Build de produção — compila TS + gera dist/
npm run build      # executa: tsc -b && vite build

# Pré-visualização do build (sem dev server)
npm run preview
```

A saída do build vai para `webapp/frontend/dist/` e é servida pelo FastAPI em produção.
O `dist/` não é commitado no git (veja `.gitignore`).

## Caderno técnico — bloco de código, diagramas, fórmulas e desenho (`/kurisu`)

Camada `design/ui/note-editor/` (reaproveitada por qualquer tela com `NoteEditor`) e `pages/kurisu/`:

| Arquivo | O que faz |
|---|---|
| `codeFence.ts` | motor puro: lê/escreve a info-string do bloco (`sql title="x.sql" {2,4-6} fold`), apelidos de linguagem, detecta código colado |
| `codeBlock.ts` | moldura do bloco no live preview: cabeçalho (linguagem com busca, título, Copiar, Recolher, Abrir como editor), número/destaque de linha, recolhido, Tab/Enter/Shift-Tab/Ctrl+/ só dentro do bloco, colar código vira bloco |
| `codeTheme.ts` / `codeHighlight.ts` | gramáticas por linguagem (carregadas sob demanda) e classes `nb-tok-*`; cores nos tokens `--ds-code-*` |
| `CodeEditor.tsx` | editor de código (números, dobrar, busca, fechar colchetes): diálogo "Abrir como editor" e `CodeEditorDialog` |
| `richRender.ts`, `mathDeco.ts` | Mermaid e KaTeX sob demanda; `$…$`/`$$…$$` no editor ("R$5" não é fórmula) |
| `markdown.tsx` | modo leitura com o mesmo bloco, Mermaid e KaTeX |
| `pages/kurisu/lib/excalidrawMd.ts` | formato da nota de desenho (puro, testado) |
| `pages/kurisu/components/DrawingEditor.tsx` | canvas Excalidraw (carregado sob demanda), salva com atraso de 800 ms pelo mesmo `saver`. Imagem que não subiu segura a aba, mostra "Tentar de novo" e é reenviada ao fechar ou quando a internet volta |
| `pages/kurisu/lib/drawingKeep.ts` | imagens de desenho que ainda não entraram na nota, guardadas no aparelho (IndexedDB `kurisu_drawing_images_v1`): voltam ao reabrir ou recarregar; saem quando a nota é gravada, quando a imagem é apagada ou no logout, que pergunta antes |
| `pages/kurisu/lib/newNotes.ts` | corpos de "Novo desenho" e "Nova nota de código" (Home e `Ctrl+K`) |
| `pages/kurisu/components/ExcalidrawCanvas.tsx` | o canvas do Excalidraw com o menu enxuto da Makima; arquivo à parte porque o pacote é grande (~1 MB): o `DrawingEditor` só o baixa (import dinâmico) quando abre o primeiro desenho |
| `pages/kurisu/components/NoteList.tsx` | coluna de notas: busca por título e texto (ignora acento; com texto vira resultado da busca no servidor, com trecho) e a lista da pasta/tag escolhida |
| `pages/kurisu/components/Dialogs.tsx` | diálogos do Caderno: nome (pasta nova/renomear), mover/renomear nota, versões e o seletor rápido (`Ctrl+O`) |
| `pages/kurisu/components/LinkEntityDialog.tsx` | liga uma nota criada à mão a um item de agente (livro, filme, anime, série ou pessoa) sem duplicar a nota (FR-043) |
| `pages/kurisu/components/ItemMentions.tsx` | painel "Citado em" na página de um item de agente: as notas que o mencionam (via `/ref` ou `[[link]]`), fora a nota do próprio item; oculto sem citações (fatia 7c) |
| `pages/kurisu/lib/useLoad.ts` | carrega dados de uma tela nos estados do padrão (carregando, erro com "tentar de novo", dados); refaz a consulta quando `deps` muda |

Comandos de barra: `/codigo`, `/sql`, `/python`, `/ts`, `/bash`, `/json`, `/yaml`, `/diagrama`, `/formula`. O `NoteWorkspace` abre o canvas
quando o frontmatter tem `tipo: desenho` ou `excalidraw-plugin` com valor verdadeiro (a detecção do plugin), e mostra "Abrir o código no editor" quando tem `tipo: codigo`.
PWA: `vite.config.ts` sobe o teto do precache para 4 MiB e deixa Mermaid/Excalidraw/KaTeX fora do precache.
