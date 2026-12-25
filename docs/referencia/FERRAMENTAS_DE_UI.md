# Ferramentas de UI — o que temos e onde está a regra

Resumo curto das ferramentas de design instaladas no repo. **A regra de quando usar cada uma, o ponto forte e a
ordem vive na skill [`makima-design-system`](../../.claude/skills/makima-design-system/SKILL.md)** (seção
"Ferramentas: quando usar, ponto forte e ordem"). Este arquivo só lista o que existe e as pegadinhas.

## O que está instalado

| Ferramenta | Tipo | Onde | Para quê, em uma linha |
|---|---|---|---|
| Design System Makima | código + skill `makima-design-system` | `webapp/frontend/src/design/` | Maestro do design: usa as outras como referência; as Regras duras vencem conflitos. |
| Impeccable | skill `impeccable` | `.claude/skills/impeccable/` | Processo de pensar e refinar uma tela (shape, polish, critique, detect…). |
| Transitions.dev | skills `transitions-dev`, `transitions-polish` | `.claude/skills/` | Receitas de animação em CSS e regras de timing. Adaptar para `--ds-*`. |
| React Bits SplitText | componente + `gsap`, `@gsap/react` | `webapp/frontend/src/components/SplitText.jsx` | Texto que entra por letra/palavra. No app, usar o `TextReveal` do DS. |
| Taste Skill | skill `design-taste-frontend` | `.claude/skills/design-taste-frontend/` | Apresentação; nas telas do app, só como referência contra cara de IA. |
| Stageshow | skill `stageshow` (+ kit React) | `.claude/skills/stageshow/` | Ilustrações e demos animadas de telas da Makima para apresentação. |

Ordem resumida: contexto (`impeccable context`) → decidir (arte, 3 direções no Laboratório) → construir no DS →
mover (`transitions-dev` → `transitions-polish`) → verificar (`detect`, `audit:design`, `npm test`) → antes/depois → fechar.

## Pegadinhas conhecidas

- **Taste Skill:** ~39 MB; o instalador marcou "Critical Risk" (Gen) e "Med Risk" (Snyk). Uma olhada nos scripts achou
  só Chrome headless e busca de imagens públicas, sem auditoria completa. `gate.mjs` e `--start` registram um hook de
  Stop: não rodar neste projeto. Versão instalada: 2.5.1.
- **Stageshow:** v1.1.1, 3,2 MB, avaliado "Safe"/"Low Risk". Os scripts só sobem o Vite e o Chrome local para filmar
  (`film.mjs`, com `playwright-core` do próprio kit). O kit é React 18+ e usa `lucide-react`; ao usar, copiar `kit/`
  para `webapp/frontend/src/showcase/` (fora do `design/`).
- **SplitText:** arquivo `.jsx` num projeto TS estrito e baseado em GSAP; não respeita o toggle "Reduzir animações".
  O `components.json` do shadcn aponta aliases `@/…` que o projeto não tem.
- **Transitions.dev:** as receitas usam nomes próprios (`.t-*`, `--duration-*`) e não sabem se adaptar a outro DS; o
  mapeamento para `--ds-*` é nosso. Versões Pro não foram instaladas.
- **MCP de design:** testamos o Paper e decidimos não usar ferramenta de design via MCP; foi removido.

## Fontes

- Taste Skill — https://www.tasteskill.dev/docs
- Transitions.dev — https://transitions.dev/detail.html?doc=introduction
- React Bits — https://reactbits.dev/get-started/introduction
- Stageshow — https://github.com/benjitaylor/skills/tree/main/stageshow
