import { describe, expect, it } from 'vitest'
import {
  applyChanges, cardInner, cardSummary, dropLines, findCards, nearestDropLine, planMove, renderCard, stepDropLine,
} from './noteBlocks'

const NOTA = `---
agente: frieren
tipo: book
id: b1
---
# Dune

Antes de tudo.

> [!sessoes] Sessões
> ### 2 de dez. · casa
>
> Li no sofá.
>
> ### 5/11/2026
> Começo.

## Resenha

Primeiro trecho.

> [!marcacoes] Marcações
> > [!QUOTE|rosa] Pág. 27
> > Linha 1
> > Linha 2
>
> > [!QUOTE|azul]
> > Sem página

Segundo trecho.
`

describe('findCards', () => {
  it('acha os cartões, na ordem, com a posição das linhas', () => {
    const cards = findCards(NOTA)
    expect(cards.map((c) => c.key)).toEqual(['sessoes', 'marcacoes'])
    expect(NOTA.slice(cards[0].from, cards[0].to).startsWith('> [!sessoes] Sessões')).toBe(true)
    expect(NOTA.slice(cards[1].from, cards[1].to).endsWith('> > Sem página')).toBe(true)
  })

  it('ignora cartão em código e em frontmatter; só o primeiro de cada tipo vale', () => {
    expect(findCards('# x\n\n```\n> [!marcacoes] Marcações\n> > [!QUOTE]\n> > fantasma\n```\n')).toEqual([])
    const dois = '# x\n\n> [!marcacoes] A\n> > [!QUOTE]\n> > um\n\n> [!marcacoes] B\n> > [!QUOTE]\n> > dois\n'
    expect(findCards(dois)).toHaveLength(1)
  })

  it('aceita o tipo com acento ou caixa diferente e ignora callouts de outros tipos', () => {
    expect(findCards('# x\n\n> [!Marcações] A\n> > [!QUOTE]\n> > um\n')).toHaveLength(1)
    expect(findCards('# x\n\n> [!note] Nota\n> texto\n')).toEqual([])
  })
})

describe('cardInner / renderCard', () => {
  it('o conteúdo de dentro é o corpo da seção antiga e dá ida e volta', () => {
    const [sessoes] = findCards(NOTA)
    const inner = cardInner(NOTA, sessoes)
    expect(inner).toBe('### 2 de dez. · casa\n\nLi no sofá.\n\n### 5/11/2026\nComeço.')
    expect(renderCard('sessoes', inner)).toBe(NOTA.slice(sessoes.from, sessoes.to))
  })

  it('cartão vazio é só o cabeçalho', () => {
    expect(renderCard('anotacoes', '')).toBe('> [!anotacoes] Anotações')
  })
})

describe('cardSummary', () => {
  it('conta marcações, sessões e itens de lista', () => {
    const [sessoes, marcacoes] = findCards(NOTA)
    expect(cardSummary('marcacoes', cardInner(NOTA, marcacoes))).toMatchObject({ count: 2, items: ['p. 27 · Linha 1 Linha 2', 'Sem página'] })
    expect(cardSummary('sessoes', cardInner(NOTA, sessoes)).count).toBe(2)
    expect(cardSummary('anotacoes', '### Gosta\n- café <!--n:1-->\n- chá').items).toEqual(['café', 'chá'])
  })

  it('ignora <!--q:ID--> ao ler página nas marcações e reconhece Cofre/Estantes', () => {
    const semPag = '> [!QUOTE|azul] <!--q:987654-uuid-->\n> Sem página'
    expect(cardSummary('marcacoes', semPag).items).toEqual(['Sem página'])
    const comPag = '> [!QUOTE|rosa] Pág. 12 <!--q:987654-uuid-->\n> Com página'
    expect(cardSummary('marcacoes', comPag).items).toEqual(['p. 12 · Com página'])
    const md = '# Filme\n\n> [!cofre] Cofre\n> - [Vídeo](https://youtu.be/x) · vídeo\n\n> [!estantes] Estantes\n> - Favoritos\n'
    expect(findCards(md).map((c) => c.key)).toEqual(['cofre', 'estantes'])
    expect(cardSummary('cofre', '- [Vídeo](https://youtu.be/x) · vídeo').items).toEqual(['Vídeo · vídeo'])
    expect(cardSummary('estantes', '- Favoritos').items).toEqual(['Favoritos'])
  })
})

describe('mover', () => {
  const move = (md: string, key: string, line: number) => {
    const card = findCards(md).find((c) => c.key === key)!
    const changes = planMove(md, card, line)
    return changes ? applyChanges(md, changes) : null
  }

  it('o título e o frontmatter continuam no topo: não há destino antes do # Título', () => {
    const slots = dropLines(NOTA)
    expect(Math.min(...slots)).toBe(NOTA.split('\n').findIndex((l) => l.startsWith('# Dune')) + 1)
  })

  it('o interior de outro cartão não é destino; arrastar para lá cai na borda mais perto', () => {
    const [sessoes] = findCards(NOTA)
    const dentro = sessoes.startLine + 2
    expect(dropLines(NOTA)).not.toContain(dentro)
    expect(nearestDropLine(NOTA, dentro)).not.toBe(dentro)
  })

  it('mover o cartão de sessões para depois do texto: mesmo conteúdo, em outro lugar, com linha em branco ao redor', () => {
    const fim = NOTA.split('\n').length - 1            // fim da nota
    const novo = move(NOTA, 'sessoes', fim)!
    expect(novo.indexOf('> [!sessoes]')).toBeGreaterThan(novo.indexOf('Segundo trecho.'))
    expect(findCards(novo).map((c) => c.key)).toEqual(['marcacoes', 'sessoes'])
    const [, s] = findCards(novo)
    expect(cardInner(novo, s)).toBe(cardInner(NOTA, findCards(NOTA)[0]))
    expect(novo).not.toMatch(/\n\n\n/)                  // nunca duas linhas em branco seguidas
    expect(novo.endsWith('\n')).toBe(true)
  })

  it('mover para o meio de um parágrafo separa o parágrafo com linhas em branco', () => {
    const md = '# T\n\nlinha 1\nlinha 2\n\n> [!marcacoes] Marcações\n> > [!QUOTE]\n> > q\n'
    const novo = move(md, 'marcacoes', 3)!
    expect(novo).toBe('# T\n\nlinha 1\n\n> [!marcacoes] Marcações\n> > [!QUOTE]\n> > q\n\nlinha 2\n')
  })

  it('soltar onde já está não muda nada', () => {
    const [sessoes] = findCards(NOTA)
    expect(planMove(NOTA, sessoes, sessoes.startLine)).toBeNull()
    expect(planMove(NOTA, sessoes, sessoes.endLine)).toBeNull()
  })

  it('↑ e ↓ andam de bloco em bloco e param nas pontas', () => {
    const md = '# T\n\nA\n\n> [!marcacoes] Marcações\n> > [!QUOTE]\n> > q\n\nB\n\nC\n'
    const card = findCards(md)[0]
    const up = stepDropLine(md, card, -1)!
    expect(applyChanges(md, planMove(md, card, up)!)).toBe('# T\n\n> [!marcacoes] Marcações\n> > [!QUOTE]\n> > q\n\nA\n\nB\n\nC\n')
    const down = stepDropLine(md, card, 1)!
    expect(applyChanges(md, planMove(md, card, down)!)).toBe('# T\n\nA\n\nB\n\n> [!marcacoes] Marcações\n> > [!QUOTE]\n> > q\n\nC\n')
    const ultimo = '# T\n\nA\n\n> [!marcacoes] Marcações\n> > [!QUOTE]\n> > q\n'
    expect(stepDropLine(ultimo, findCards(ultimo)[0], 1)).toBeNull()
    const primeiro = '# T\n\n> [!marcacoes] Marcações\n> > [!QUOTE]\n> > q\n\nA\n'
    expect(stepDropLine(primeiro, findCards(primeiro)[0], -1)).toBeNull()
  })

  it('o último passo para baixo leva ao fim da nota', () => {
    const md = '# T\n\n> [!marcacoes] Marcações\n> > [!QUOTE]\n> > q\n\nA\n'
    const card = findCards(md)[0]
    const fim = stepDropLine(md, card, 1)!
    expect(applyChanges(md, planMove(md, card, fim)!)).toBe('# T\n\nA\n\n> [!marcacoes] Marcações\n> > [!QUOTE]\n> > q\n')
  })
})
