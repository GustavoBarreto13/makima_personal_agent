---
name: makima-design-system
description: Use SEMPRE que for criar, migrar, alterar, animar ou revisar uma tela, componente ou estilo em webapp/frontend (pages/<agente>/, src/design/), e antes de usar qualquer ferramenta de design do repo (impeccable, transitions-dev, transitions-polish, apple-design, design-taste-frontend, stageshow, TextReveal/SplitText). Diz quando usar cada ferramenta, o ponto forte de cada uma e a ordem. Aplica o Design System Makima (tokens --ds-*, AppShell, Hero, useCollection, QuickCapture, StatsPage, DetailPage, Stars 0-5 com meia estrela), pergunta a direção de arte da página, roda a auditoria e mantém o manifesto de conformidade. Não usar para backend.
user-invocable: true
disable-model-invocation: false
---

# Design System Makima — roteiro de tela

Toda mudança de UI em `webapp/frontend` passa por este roteiro **dentro do fluxo da skill `impeccable`**:
antes de começar, invocar `/impeccable` (roda `impeccable context --target <alvo>`, escolhe o comando:
`shape`/`craft`/`polish`/`critique`/…); este roteiro é o **maestro**: usa as outras ferramentas de design como
referência, cada uma no que tem de melhor. Só as **Regras duras** (abaixo) são fixas; em conflito com elas,
**o Design System vence**. O padrão vive em
`webapp/frontend/src/design/`; a referência viva é a rota `/design`; o guia é
`webapp/docs/DESIGN_SYSTEM.md` (leia antes de começar). Status de adoção: `webapp/docs/DESIGN_CONFORMANCE.md`.

## Ferramentas: quando usar, ponto forte e ordem

### Mapa rápido — o que você está fazendo?

| Tarefa | Ferramentas, nesta ordem |
|---|---|
| Tela nova de agente / migração de shell | esta skill → `impeccable` (`shape`/`craft`) → Laboratório (3 direções) → código no DS → `transitions-polish` → verificação → `apple-design` (revisão) → antes/depois |
| Ajuste visual em tela existente | esta skill → `impeccable` (`polish`/`layout`/`clarify`…) → código → `transitions refine` se for tempo/easing → verificação (+ `apple-design` e antes/depois se a mudança for relevante) |
| Animar algo, ou "o movimento está estranho" | `transitions-dev` (`transitions review`, depois `transitions apply <receita>`) → aplicar na tela → `transitions-polish` |
| Componente ou padrão novo no `design/` | Laboratório (3 direções) → `design/` (`tokens.json`, `ui/`) → rota `/design` → `audit:design` + `npm test` → antes/depois |
| Título de destaque animado | `TextReveal` do DS (nunca o `SplitText` direto) |
| Página de apresentação / marketing (fora do app) | `design-taste-frontend` (a página) + `stageshow` (as ilustrações das telas) + look do DS |
| Ilustração ou demo animada de uma tela da Makima | `stageshow` (kit em `webapp/frontend/src/showcase/`, look do DS, `film.mjs --gate`) |
| Revisar uma tela pronta | `impeccable` (`critique`/`audit` + `detect`) → `apple-design` (segunda opinião) |

### Cada ferramenta: quando usar · ponto forte · quando NÃO usar

- **`makima-design-system` (esta skill)** — sempre, em toda UI do app. **Ponto forte:** junta o melhor das outras
  e guarda as Regras duras (tokens `--ds-*`, componentes de `design/`, arte por página, lint e conformance).
- **Como usar as outras** — são referências, não donas da tela. Boa ideia que cabe nas Regras duras: aplicar.
  Boa ideia que esbarra numa delas: mostrar ao usuário (de preferência no Laboratório) e perguntar se a regra muda;
  aprovada, evolui o `design/` ou a própria regra antes da tela.
- **`impeccable`** — toda mudança de front-end, como *processo de pensar e refinar*. **Ponto forte:** escolhe o comando
  certo (`shape`, `craft`, `polish`, `layout`, `typeset`, `colorize`, `adapt`, `clarify`, `distill`, `harden`, `animate`,
  `critique`, `audit`, `detect`) e acha problemas de UX, hierarquia e acessibilidade. **Não** decide cor, fonte ou
  componente: isso é do DS.
- **`apple-design`** — em qualquer etapa de tela nova, redesenho ou mudança relevante: consultar antes de desenhar e
  revisar depois. **Ponto forte:** regras do guia da Apple (HIG) sobre comportamento (folhas, formulários, alertas,
  desfazer, carregamento), acessibilidade e texto em português do Brasil. A Makima é app web: valem os princípios,
  não as convenções de iPhone/Mac. Não usar `assets/apple-style.css` nem os scripts `pull-hig.mjs`,
  `sync-plugin.mjs` e `evals/`.
- **`transitions-dev`** — quando algo precisa animar: dropdown, modal, toast, accordion, abas, check, shake de erro, troca
  de número ou ícone, skeleton, texto. **Ponto forte:** 38 receitas CSS prontas, todas com `prefers-reduced-motion`.
  As receitas podem entrar como vieram; os tokens `--ds-dur-*`/`--ds-ease-*` e o `motion.css` são o ponto de partida.
- **`transitions-polish`** — antes de fechar qualquer tela que tenha movimento. **Ponto forte:** regras de *timing*:
  fechar mais rápido que abrir, nunca bounce ao fechar, stagger de 40 ms com total abaixo de 300 ms, hover-in rápido,
  atraso de intenção só em tooltip. `transitions review` e `transitions refine` são só leitura; `transitions polish`
  edita depois de confirmar.
- **`TextReveal` (DS) / `SplitText` (React Bits)** — só em título de destaque (`Hero`, boas-vindas). **Ponto forte:**
  entrada por palavra ou linha. Use o `TextReveal`; o `SplitText` (`src/components/SplitText.jsx`, GSAP) ignora o
  "Reduzir animações" e não entra nas telas. Nunca em listas, tabelas ou texto longo.
- **`design-taste-frontend` (Taste Skill)** — referência principal em páginas de apresentação; nas telas do app,
  consultar para fugir da cara de "site feito por IA" (hierarquia, espaçamento, texto). **Ponto forte:** direção
  própria, fotos licenciadas com crédito, inspeção em 1440/768/390. **Nunca** rodar `gate.mjs` ou `--start` neste
  projeto (registra um hook de Stop que bloquearia o app). Úteis no app: `scripts/shoot.mjs` e `scripts/perf.mjs`.
- **`stageshow`** — ilustrações e demos animadas de telas da Makima para apresentação (README, página de apresentação,
  docs, divulgação do app). **Ponto forte:** produto "falso" que parece real: enquadramento, poucos textos reais,
  cursor com causa e `film.mjs --gate` reprovando falhas visuais. **Nunca** dentro das telas do app. O look vem do DS
  (mapear `--ds-*` para os tokens do kit, `references/looks.md`); começar de um exemplo "gold"; definir o `poster`;
  entregar só com `--gate` passando na largura normal e em 390 px.
- **Laboratório (aba do `/design`)** — 3 direções lado a lado antes de construir algo novo ou redesenhar. **Ponto
  forte:** decidir vendo, com os tokens reais, em claro/escuro, desktop/celular e estilo de arte. As variantes
  descartadas são apagadas antes do merge.
- **Referências de fora do repo** (usar se estiverem instaladas na sessão):
  - `frontend-design`: direção estética e tipografia com personalidade, na fase de decidir;
  - `superdesign`: rascunhar variações num canvas externo (envia o conteúdo para fora: sem dados pessoais);
  - `design:ux-copy`: textos de botão, erro e tela vazia;
  - `design:accessibility-review`: conferência de acessibilidade (WCAG) na tela pronta;
  - `design:design-critique` e `design:design-system`: crítica de hierarquia e coerência dos componentes.

### A ordem (regra geral)

1. **Contexto:** `impeccable context` (uma vez por sessão) + ler `DESIGN_SYSTEM.md` e a entrada em `conformance.json`.
2. **Decidir:** direção de arte (pergunta única) → 3 direções no Laboratório (se for novo ou redesenho) → stats e facetas.
3. **Construir:** partir dos componentes e tokens do DS; a página pode ter cor, fonte, raio e ícone próprios.
4. **Mover:** `transitions-dev` para o que precisa animar → `transitions-polish` para o timing.
5. **Verificar:** `impeccable detect` + `npm run audit:design` + `npm test`; claro/escuro; celular < 640 px. Por último, a revisão da `apple-design`.
6. **Comparar:** antes/depois em prints (claro e escuro, 1440 e 390 px, modais afetados). Ajuste pequeno (espaço,
   texto, token) dispensa.
7. **Fechar:** `conformance.json`, `npm run audit:design -- --report` e docs.

## Roteiro

1. **Ler** `webapp/docs/DESIGN_SYSTEM.md` e a entrada da página em `src/design/conformance.json`
   (status, `art`, o que já foi adotado). Abrir `src/pages/design/` como exemplo de uso.
2. **Perguntar antes de desenhar**, com `AskUserQuestion`, em toda tela nova ou redesenho:
   - **Primeiro:** *"Quer seguir o padrão de algum outro agente?"* Opções: **Não, um próprio** e até 3 agentes
     que já têm estilo (ler `art` em `agents.json`). Se sim, usar aquele agente como base de estrutura e visual.
   - **Depois, só se a resposta for não** e `art` for `null`: *"Quer seguir algum estilo de arte específico para
     esta página?"* Opções: **Padrão Makima (vidro + ambiente)** (recomendada), até **2 estilos sugeridos** pelo
     domínio (ex.: Yato "caderno de bordo", Akane "cinema noir", Frieren "grimório", Marin "neon kawaii",
     Violet "papel de carta") e **Outro** (texto ou referência).
   Registrar a resposta em `agents.json` (`art`) e em `conformance.json`. **O estilo pode mudar o visual e a
   estrutura da página inteira** (disposição dos blocos, topo, listas, cartões e formulários). O que muda só na
   página vai nos componentes dela ou em `src/design/art/<estilo>.css`, sempre preso a `[data-ds-art="<estilo>"]`
   para não vazar para os outros agentes; conferir claro/escuro e celular (< 640px).
3. **Confirmar com o usuário** (só se não estiver claro) as **estatísticas** do domínio (métricas
   mínimas em `statsRequired`) e as **facetas** das coleções (busca + status/tipo + data + 2 ordenações).
   **3 direções:** se a tela é nova, um redesenho ou pede um componente que o `design/` não tem, montar três
   variantes no Laboratório do `/design` e deixar o usuário escolher antes de seguir.
4. **Implementar** seguindo o checklist de tela nova do `DESIGN_SYSTEM.md`:
   - esqueleto `AppShell` (agente de `agents.json`), um CTA primário, `Hero` na tela Início;
   - listas em `useCollection` (esquema com `defineCollection`) dentro de `CollectionLayout`; **filtro é sempre o painel ao lado**
     (barra própria: `FilterBar` + `FilterSplit`), nunca modal, menu ou chips da tela; criação rápida em `QuickCapture`
     (regras de `core/capture`); stats no `StatsPage` (contrato `StatsPayload`); detalhe no `DetailPage`;
   - formulários com `Field` + validação inline; exclusão com `confirm()` + `toast(..., { undo })`;
   - 4 estados em toda tela (`LoadingState`, `EmptyState`, `ErrorState`, dados);
   - estrelas só `Stars`/`RateInput` (0–5, meia estrela);
   - atalhos no padrão **Windows** (`Ctrl`), sempre com botão/comando equivalente.
5. **Regras duras** (só mudam com o ok do usuário, registrado aqui): nada de `new Date('YYYY-MM-DD')` nem
   `toISOString().slice(0,10)`; datas no fuso America/Sao_Paulo; o `design/` nunca chama a rede (a tela liga a
   API); `core/` sem React/DOM; o seletor de tema claro/escuro/sistema, os painéis de vidro e os atalhos com `Ctrl`.
   Em 25/12/2026 o usuário **retirou** as regras que prendiam cor, fonte, raio e ícone ao DS, que fechavam o catálogo
   de animações e que proibiam campo de data nativo, `alert/confirm/prompt` e emoji.
6. **Rodar** (em `webapp/frontend`): `npm run audit:design` e `npm test`; corrigir até passar.
   Para ver o resultado: `npm run dev` e abrir a página (e `/design` para comparar), verificando
   tema claro/escuro e celular (< 640px: gaveta, faixa de seções, barra de baixo, bottom sheet).
7. **Revisão visual (obrigatória):** `impeccable detect --json <arquivos alterados>` e a skill
   `impeccable` em *critique/audit* (ou `polish`) sobre a tela pronta; aplicar os achados respeitando
   as regras do passo 5. Se a tela tem movimento, rodar antes `transitions polish` (timing pelos tokens do DS).
   **Antes e depois:** em mudança visual relevante, prints do antes e do depois (claro/escuro, 1440 e 390 px, modais
   afetados) pelo navegador do app ou `scripts/shoot.mjs` do Taste Skill, mostrados ao usuário.
8. **Atualizar** `conformance.json` (status → `migrating`/`conformant`, itens adotados, métricas de
   stats), regenerar o relatório com `npm run audit:design -- --report`, e a documentação:
   `agents/<nome>/CLAUDE.md` se mudou tool/rota, `webapp/docs/FRONTEND.md`, `ROADMAP.md`.

## Política de conformidade

`legacy` só aparece no relatório · `migrating` falha o lint estático dos arquivos da página ·
`conformant` falha em **qualquer** item (a página não pode "voltar" a sair do padrão).

## Dicas

- Token novo? Edite `src/design/tokens.json` e rode `npm run tokens` (nunca edite `tokens.css`).
- Agente novo? Acrescente em `agents.json` (cor, rota, retrato) e em `conformance.json`.
- Ícone novo? Registre em `src/design/ui/icons.ts` (um conceito = um ícone em todo o app).
- Contraste falhou? `npm run audit:design -- --contrast` mostra o par e a razão.
- Não crie `TweaksPanel`, `Toast`, `Icons`, modais ou botões locais: use os do `design/`.
