// Dados FICTÍCIOS do protótipo do Caderno (nada vem do backend). As notas usam o Markdown real que o caderno
// vai guardar: #tags/aninhadas, [[wikilinks]], ![[embeds]], @[Nome](komi:id) e [Rótulo](agente:tipo:id).

import type { IconName } from '../../../../design'
import { addDaysISO } from '../../../../design/core/format'

/** Item de um agente a que a nota pertence (resenha de livro/filme/anime/série ou anotação de pessoa). Na versão real vem do frontmatter. */
export interface DemoEntity {
  agent: 'frieren' | 'akane' | 'marin' | 'mai' | 'komi'
  /** "Livro", "Filme"… */
  kind: string
  icon: IconName
  agentName: string
  /** Fatos curtos que o agente já sabe (status, ano, progresso). */
  facts: string[]
  rating?: number
}

export interface DemoNote {
  id: string
  /** Caminho no espelho Git/Obsidian (na UI do protótipo só aparece na seção "Pastas"). */
  path: string
  body: string
  /** Data local (YYYY-MM-DD) da última edição. */
  updated: string
  pinned?: boolean
  entity?: DemoEntity
}

/** Pessoa fictícia para o autocomplete de `@`. */
export interface DemoPerson { id: string; name: string }
/** Item fictício de outro agente para o autocomplete de `/`. */
export interface DemoRef { agent: 'kaguya' | 'akane' | 'frieren' | 'marin' | 'mai' | 'yato'; type: string; id: string; label: string }

/** Pessoas de exemplo (na versão real vêm da Komi). */
export const DEMO_PEOPLE: DemoPerson[] = [
  { id: '1', name: 'Ana Souza' },
  { id: '2', name: 'Bia Almeida' },
  { id: '3', name: 'Caio Lemos' },
  { id: '4', name: 'Duda Prado' },
]

/** Agentes citáveis com `/` (`aliases`: atalhos digitados, ex.: `/k` = Kaguya). */
export const DEMO_AGENTS = [
  { key: 'kaguya', aliases: ['k'], label: 'Kaguya', hint: 'tarefas, hábitos e metas' },
  { key: 'akane', aliases: [], label: 'Akane', hint: 'filmes' },
  { key: 'frieren', aliases: [], label: 'Frieren', hint: 'livros' },
  { key: 'marin', aliases: [], label: 'Marin', hint: 'animes' },
  { key: 'yato', aliases: [], label: 'Yato', hint: 'viagens' },
]

/** Itens de exemplo citáveis (na versão real vêm dos provedores de referências). */
export const DEMO_REFS: DemoRef[] = [
  { agent: 'kaguya', type: 'task', id: '12', label: 'Revisar os tokens do Design System' },
  { agent: 'kaguya', type: 'task', id: '31', label: 'Reservar o hotel em Lisboa' },
  { agent: 'frieren', type: 'book', id: '5', label: 'Hábitos Atômicos' },
  { agent: 'akane', type: 'movie', id: '9', label: 'Past Lives' },
  { agent: 'marin', type: 'anime', id: '14', label: 'Frieren: Beyond Journey’s End' },
  { agent: 'yato', type: 'trip', id: '3', label: 'Lisboa em março' },
]

/** Gera as notas de exemplo com datas relativas a `today` (sempre parecem recentes). */
export function createDemoNotes(today: string): DemoNote[] {
  const d = (n: number) => addDaysISO(today, -n)
  return [
    {
      id: 'n1', path: 'Caderno/Bem-vindo.md', updated: d(0), pinned: true,
      body: `# Bem-vindo ao caderno

Escreva em **Markdown de verdade**: o texto que você digita é exatamente o que fica salvo, e a sintaxe só aparece quando o cursor chega perto dela. Tente _clicar_ nesta palavra em ==destaque== e veja os marcadores voltarem.

#caderno #projetos/editor

## O que dá para fazer

- [x] Títulos com o marcador na margem esquerda
- [x] **Negrito**, _itálico_, ==marca-texto== e \`código\` no meio da frase
- [ ] Organizar tudo por #tags/aninhadas, sem pastas
- [ ] Ligar notas com [[Limites (Cálculo I)]] e [[Ideias soltas|ideias]]
- [ ] Mencionar gente, como @[Bia Almeida](komi:2), e tarefas, como [Revisar os tokens do Design System](kaguya:task:12)

> [!NOTE] Dica
> Digite \`[[\` para ligar uma nota, \`@\` para uma pessoa, \`#\` para uma tag e \`/\` para o menu de comandos.

### Uma tabela

| Fatia | O que entrega | Estado |
|---|---|---|
| Base | Editor, lista e busca | Em protótipo |
| Conexões | Links e backlinks | Planejada |
| Arquivos | Anexos e espelho Git | Planejada |

### Código e imagem

\`\`\`ts
const nota = { titulo: 'Olá', tags: ['caderno'] }
\`\`\`

![[diagrama-arquitetura.png]]

Para focar, use \`Ctrl+\\\`: as colunas se recolhem e sobra só o texto.
`,
    },
    {
      id: 'n2', path: 'Faculdade/Cálculo/Limites.md', updated: d(1),
      body: `# Limites (Cálculo I)

#faculdade/cálculo #estudo

A ideia central: o valor de que uma função **se aproxima**, não o valor que ela assume.

## Propriedades

- O limite da soma é a soma dos limites
- O limite do produto é o produto dos limites
- ==Cuidado== com divisões em que o denominador tende a zero

## Exemplos

| Função | Limite em x → 0 | Observação |
|---|---|---|
| sen(x) / x | 1 | Limite fundamental |
| (1 + x)^(1/x) | e | Definição de e |
| 1 / x | não existe | Laterais diferentes |

- [ ] Resolver a lista 3
- [ ] Revisar a prova antiga com @[Caio Lemos](komi:3)

Veja também [[Derivadas]] e o [[Bem-vindo ao caderno]].
`,
    },
    {
      id: 'n3', path: 'Trabalho/Reuniões/Design com a Bia.md', updated: d(2),
      body: `# Reunião de design com a Bia

#trabalho/design #reunião

Conversa com @[Bia Almeida](komi:2) sobre o editor do caderno.

## Decisões

- O editor usa **CodeMirror 6**: o Markdown fica 1 para 1 com o arquivo
- A cor de destaque é a do agente, não um vermelho fixo
- Tags substituem pastas na navegação

## Próximos passos

- [ ] [Revisar os tokens do Design System](kaguya:task:12)
- [x] Mandar o resumo para a @[Ana Souza](komi:1)
- [ ] Marcar a revisão final

> [!WARNING] Atenção
> Não criar cor nem fonte nova fora do Design System.
`,
    },
    {
      id: 'n4', path: 'Viagens/Lisboa.md', updated: d(4),
      body: `# Lisboa em março

#viagens/lisboa #planejamento

Viagem: [Lisboa em março](yato:trip:3)

## Antes de ir

- [x] Passagens
- [ ] [Reservar o hotel em Lisboa](kaguya:task:31)
- [ ] Seguro viagem
- [ ] Chip de dados

## Roteiro rápido

1. **Dia 1:** Alfama e pôr do sol no Miradouro
2. **Dia 2:** Belém e pastéis
3. **Dia 3:** Sintra de trem

> [!TIP] Mobilidade
> O cartão recarregável do metrô compensa a partir da segunda viagem do dia.
`,
    },
    {
      id: 'n5', path: 'Livros/Hábitos Atômicos.md', updated: d(6),
      entity: { agent: 'frieren', kind: 'Livro', icon: 'book', agentName: 'Frieren', facts: ['Lido', 'James Clear', '320 páginas'], rating: 4.5 },
      body: `# Hábitos Atômicos

#livros/ensaio #hábitos

## Resenha

A tese é simples: **pequenas mudanças somadas** vencem grandes promessas.

- Facilitar o começo (_regra dos dois minutos_)
- Acompanhar o hábito sem quebrar a sequência
- Ajustar o ambiente antes de contar com a força de vontade

Ligar com [[Limites (Cálculo I)]]? Talvez: ambos falam de acumular pouco, muitas vezes.

## Marcações

> [!QUOTE] Pág. 27
> Você não sobe ao nível das suas metas, você cai ao nível dos seus sistemas.

## Sessões

### 12 de nov.
Capítulos 9 a 11. O trecho sobre _empilhar hábitos_ casa com a [Kaguya](kaguya:task:12).
`,
    },
    {
      id: 'n7', path: 'Filmes/Past Lives.md', updated: d(3),
      entity: { agent: 'akane', kind: 'Filme', icon: 'movie', agentName: 'Akane', facts: ['Visto', 'Celine Song', '2023'], rating: 5 },
      body: `# Past Lives

#filmes/drama #2023

## Resenha

Um filme sobre o que **não** aconteceu, e que dói mais por isso. A cena da despedida na rua vale o ingresso.

## Sessões

### 20 de nov. · cinema
Fui com a @[Ana Souza](komi:1). Chorei no último plano.

### 02 de dez. · em casa
Revi sozinha. Reparei no uso do silêncio nas cenas de ônibus.
`,
    },
    {
      id: 'n8', path: 'Animes/Frieren.md', updated: d(1),
      entity: { agent: 'marin', kind: 'Anime', icon: 'anime', agentName: 'Marin', facts: ['Assistindo', 'Ep. 21 de 28', 'Madhouse'], rating: 4.5 },
      body: `# Frieren: Beyond Journey's End

#animes/fantasia

## Resenha

Uma história sobre **tempo** e sobre entender as pessoas tarde demais. A trilha segura o ritmo lento sem cansar.

## Sessões

### 02 de dez. · ep. 19 a 21
O arco do exame de mago é o melhor até aqui. Ver [[Hábitos Atômicos]]? Não, mas o ritmo da Frieren lembra o dos hábitos.
`,
    },
    {
      id: 'n9', path: 'Pessoas/Bia Almeida.md', updated: d(2),
      entity: { agent: 'komi', kind: 'Pessoa', icon: 'person', agentName: 'Komi', facts: ['Trabalho', 'Aniversário em 14 de mar.'] },
      body: `# Bia Almeida

#pessoas/trabalho

## Anotações

- Prefere reunião curta e com pauta enviada antes.
- Está estudando para a prova de design de interação.

## Antes de falar com ela

Perguntar da apresentação de [[Reunião de design com a Bia]].
`,
    },
    {
      id: 'n6', path: 'Inbox/Ideias soltas.md', updated: d(9),
      body: `# Ideias soltas

#ideias #projetos/editor

- Colar uma imagem e ela virar \`![[anexo]]\` sozinha
- Nota do dia com um modelo de três perguntas
- Pedir à Kurisu: "o que escrevi sobre ==foco== este mês?"
- Capturar nota pelo WhatsApp: "anota aí…"

Não esquecer de falar disso com a @[Duda Prado](komi:4).
`,
    },
  ]
}
