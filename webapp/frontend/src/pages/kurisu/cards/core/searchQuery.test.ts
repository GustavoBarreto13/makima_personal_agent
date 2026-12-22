import { describe, expect, it } from 'vitest'
import { deckTerm, problem, setTerm, suggest, term, valueOf, words } from './searchQuery'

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

describe('setTerm e valueOf', () => {
  it('troca, tira e lê o filtro sem mexer no resto', () => {
    expect(setTerm('gato', 'is', 'due')).toBe('gato is:due')
    expect(setTerm('gato is:due tag:x', 'is', 'new')).toBe('gato tag:x is:new')
    expect(setTerm('is:due gato', 'is')).toBe('gato')
    expect(valueOf('gato deck:"Meu \\"A\\""', 'deck')).toBe('Meu "A"')
    expect(valueOf(setTerm('', 'deck', 'a_b (c)'), 'deck')).toBe('a_b (c)')
  })
  it('negado ou dentro de parênteses não é o filtro da tela', () => {
    expect(valueOf('-is:due (is:new or a)', 'is')).toBeUndefined()
    expect(setTerm('-is:suspended', 'is', 'due')).toBe('-is:suspended is:due')
  })
  it('com OR, junta o que já havia antes de filtrar', () => {
    expect(setTerm('a or b', 'is', 'due')).toBe('(a or b) is:due')
    expect(setTerm('(a or b) is:due', 'is')).toBe('(a or b)')
    expect(setTerm('a or is:new', 'is')).toBe('a or is:new')
  })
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

it('o nome do baralho e o texto digitado valem como texto, nunca como filtro', () => {
  expect(deckTerm('Inglês::Verbos (2)')).toBe('deck:"Inglês::Verbos (2)"')
  expect(deckTerm('Filtered')).toBe('deck:\\Filtered')
  expect(words(' is:new  -a or "b* ')).toBe('"is\\:new" "-a" "or" "\\"b\\*"')
  expect(problem(`${deckTerm('A "B"')} ${words('x: (y')}`)).toBeUndefined()
})
