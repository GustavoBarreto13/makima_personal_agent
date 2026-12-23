import { describe, expect, it } from 'vitest'
import { combine, deckTerm, problem, suggest, term } from './searchQuery'

describe('problem', () => {
  it('aceita o que o servidor aceita', () => {
    for (const q of ['', 'gato', 'deck:"Japonês N5" -is:suspended', '(a or b) c', 'a\\"b', '"a or"', 'Frente:gato', '-(is:new)', 'or\\:x'])
      expect(problem(q), q).toBeUndefined()
  })
  it('explica o que falta', () => {
    expect(problem('deck:"Jap')).toMatch(/aspas/)
    expect(problem('(a or b')).toMatch(/fechar um parêntese/)
    expect(problem('a)')).toMatch(/sem ter aberto/)
    for (const q of ['a or', 'or a', '-', 'a -', '()', 'a and', 'is:', 'deck:', 'prop:ivl>', 'a or or b']) expect(problem(q), q).toMatch(/incompleta/)
    expect(problem('a'.repeat(1001))).toMatch(/longa/)
  })
})

describe('term', () => {
  it('protege espaço, aspas e coringas do nome', () => {
    expect(term('deck', 'Japonês')).toBe('deck:Japonês')
    expect(term('deck', 'Meu "A" (1)')).toBe('deck:"Meu \\"A\\" (1)"')
    expect(term('tag', 'a_b*c\\d')).toBe('tag:a\\_b\\*c\\\\d')
  })
})

it('combine junta baralho, filtros e texto; um OR escrito não escapa dos filtros', () => {
  expect(combine(['did:7', 'is:new'], ' gato ')).toBe('did:7 is:new gato')
  expect(combine(['did:7'], 'a or b')).toBe('did:7 (a or b)')
  expect(combine(['did:7'], '(a or b) c')).toBe('did:7 (a or b) c')
  expect(combine(['', ''], 'a or b')).toBe('a or b')
  expect(combine(['did:7'], '')).toBe('did:7')
})

describe('suggest', () => {
  const known = { decks: ['Japonês', 'Japonês::N5 novo', 'Inglês'], tags: ['verbo', 'verbo::irregular'] }
  const texts = (q: string, caret = q.length) => suggest(q, caret, known).options.map(o => o.insert)
  it('completa filtros e valores', () => {
    expect(texts('de')).toEqual(['deck:'])
    expect(texts('deck:n5')).toEqual(['deck:"Japonês::N5 novo" '])
    expect(texts('deck:"japonês::n')).toEqual(['deck:"Japonês::N5 novo" '])
    expect(texts('gato -tag:irr')).toEqual(['tag:verbo::irregular '])
    expect(texts('is:s')).toEqual(['is:suspended '])
    expect(texts('gato')).toEqual([])
  })
  it('diz o trecho a trocar, mesmo no meio da busca', () => {
    expect(suggest('a -is:su b', 8, known)).toMatchObject({ from: 3, to: 8 })
    expect(suggest('a deck:"Jap', 11, known)).toMatchObject({ from: 2, to: 11 })
  })
  it('sem nada digitado, mostra os filtros', () => {
    expect(texts('')).toContain('deck:')
    expect(texts('a ')).toContain('is:')
  })
})

it('o baralho vai pelo id, e o texto digitado vale como texto, nunca como filtro', () => {
  expect(deckTerm(7)).toBe('did:7')
})
