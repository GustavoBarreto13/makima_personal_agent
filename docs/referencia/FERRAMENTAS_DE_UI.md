# Ferramentas de UI — como se encaixam para fazer sites decentes

Resumo em linguagem simples das ferramentas instaladas em nov/2026 e de como elas trabalham juntas.
**Status:** instaladas e conectadas; só o Paper foi testado em uso. As outras ainda não foram usadas em tela real.

## A ideia em uma frase

**Desenhar no Paper → decidir com o Design System → animar com Transitions.dev → revisar com Impeccable.**
O Taste Skill e o SplitText entram só quando fazem sentido (veja abaixo).

## Quem faz o quê

| Ferramenta | Papel | Onde vive | Quando usar |
|---|---|---|---|
| **Design System Makima** (`webapp/frontend/src/design/`, skill `makima-design-system`) | **Autoridade visual.** Tokens `--ds-*`, componentes, regras do lint. | já existia | Sempre, em toda tela do app. **Vence qualquer conflito.** |
| **Impeccable** (skill `impeccable`) | Como *pensar e refinar* uma tela: shape, polish, critique, audit, detect. | já existia | Toda mudança de front-end, aplicada *sobre* o Design System. |
| **Paper** (MCP `paper-local`) | **Rascunho visual.** Desenhar/explorar a tela num canvas que o Claude lê e escreve (HTML/CSS). | app Paper Desktop + `~/.claude.json` (só nesta máquina) | Antes de codar uma tela nova ou para experimentar layout. |
| **Transitions.dev** (skills `transitions-dev`, `transitions-polish`) | **Movimento.** 35+ transições em CSS puro (dropdown, modal, toast, accordion, tabs…) com tokens de duração/easing. | `.claude/skills/` | Depois que a tela existe: animar e padronizar o movimento. |
| **React Bits SplitText** (`src/components/SplitText.jsx`, deps `gsap` + `@gsap/react`) | **Um efeito:** texto que entra letra por letra / palavra por palavra. | `webapp/frontend/src/components/` | Só em títulos de destaque (hero, tela de boas-vindas). Não em texto comum. |
| **Taste Skill** (skill `design-taste-frontend`) | Criar/redesenhar **landing pages e sites de marketing** com cara menos genérica (sorteia direção, busca fotos livres, inspeciona em 3 larguras). | `.claude/skills/` | **Só páginas de marketing/apresentação.** Não nas telas do app (já têm DS). |

## Fluxo recomendado

### Tela nova do app (ex.: nova página de um agente)
1. **Paper (opcional):** explorar layout e hierarquia num artboard.
2. **Impeccable `shape`/`craft`** + skill **`makima-design-system`:** construir com tokens e componentes do DS (nunca cor/fonte/raio fora dele).
3. **`transitions review`** → **`transitions polish`:** achar animações soltas e alinhar a duração/easing/distância à escala de tokens. Para um componente novo: **`transitions apply <nome>`**.
4. **Verificação:** `impeccable detect`, `npm run audit:design`, `npm test` (em `webapp/frontend`), claro/escuro e celular (< 640px).
5. Fechar: `conformance.json` + docs (checklist do `CLAUDE.md`).

### Ajuste em tela existente
`impeccable` (`polish`, `layout`, `clarify`…) → `transitions refine` se for só tempo/easing.

### Página de marketing / apresentação (fora do app)
`design-taste-frontend` conduz (inventário → sorteio de direção → build → gate com `lint` + `inspect`), com o Paper como apoio visual se quiser. Aqui o Design System **não** se aplica automaticamente — decidir caso a caso se a marca Makima deve ser mantida (`--keep palette,type` no `draw` preserva paleta/tipografia).

## Regras para não bagunçar

1. **Design System vence.** Nada do Transitions.dev, SplitText ou Taste Skill introduz cor, fonte, raio ou ícone fora dele. Se faltar algo, evoluir o `design/`.
2. **Movimento tem um dono só.** Preferir os tokens de movimento do Design System (`design/motion.css`). Se usar as transições do Transitions.dev, **mapear os tokens** deles para os do DS antes de espalhar pelo app.
3. **Sempre `prefers-reduced-motion`.** Transitions.dev e SplitText já respeitam; qualquer coisa nova também.
4. **SplitText com parcimônia.** Efeito de destaque, não padrão. Nunca em listas, tabelas ou texto longo.
5. **Código vindo do Paper é rascunho.** O HTML/CSS que ele gera tem de ser reescrito sobre componentes e tokens do DS, não colado.
6. **Taste Skill não mexe nas telas do app** (`/tasks`, `/nami`, `/books`…).

## Pendências / pegadinhas conhecidas

- **Nada commitado ainda** (skills em `.claude/skills/`, `SplitText.jsx`, `components.json`, `gsap`/`@gsap/react` no `package.json`).
- **Peso:** a pasta do Taste Skill tem ~39 MB. Decidir se versiona tudo, ignora partes ou mantém só local.
- **Segurança do Taste Skill:** o instalador marcou "Critical Risk" (Gen) e "Med Risk" (Snyk). Uma olhada nos scripts achou só Chrome headless e busca de imagens públicas, mas não foi auditoria completa. Os scripts rodam com permissão total do agente.
- **SplitText é `.jsx`** num projeto TS estrito: para usar numa tela precisa de declaração de tipo ou da variante `SplitText-TS-CSS`. O `components.json` criado aponta aliases `@/…` que o projeto ainda não tem (a CLI do shadcn criou uma pasta `@/` literal; já removida).
- **Paper:** o plugin `paper-desktop@paper` falha com "Connection closed" no app do Windows (provável `${HOME}` indefinido). Funciona pelo servidor `paper-local`, registrado com o caminho absoluto de `~/.paper/bin/paper.exe` em escopo local. Se reinstalar o Paper, refazer: `claude mcp add paper-local --scope local -- "<caminho>\.paper\bin\paper.exe" mcp`. O plano grátis do Paper tem **100 chamadas de ferramenta por semana**.
- **Taste Skill instalado é a v2.5.1**; a documentação lida descrevia a 2.1.5.
- **Versões Pro** do Transitions.dev (Motion Agent, Builder, receitas Pro) **não** foram instaladas.

## Fontes

- Taste Skill — https://www.tasteskill.dev/docs
- Transitions.dev — https://transitions.dev/detail.html?doc=introduction
- React Bits — https://reactbits.dev/get-started/introduction
- Paper MCP — https://paper.design/docs/mcp
