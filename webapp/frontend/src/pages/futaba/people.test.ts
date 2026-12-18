import { describe, it, expect } from 'vitest'
import { classify, resolveNames } from './people'

const ana = { id: '1', name: 'Ana' }
const anaLima = { id: '2', name: 'Ana Lima' }
describe('Futaba · pessoas da Komi', () => {
  it('0 correspondências → none', () => {
    expect(classify('Zé', []).match).toBe('none')
  })
  it('1 correspondência → one', () => {
    expect(classify('Bia', [{ id: '3', name: 'Beatriz' }]).match).toBe('one')
  })
  it('nome exato vence prefixo', () => {
    const r = classify('ana', [ana, anaLima])
    expect(r.match).toBe('one')
    expect(r.people[0].id).toBe('1')
  })
  it('várias parecidas → many (nunca escolhe sozinho)', () => {
    const r = classify('Ana', [{ id: '4', name: 'Ana Souza' }, anaLima])
    expect(r.match).toBe('many')
    expect(r.people).toHaveLength(2)
  })
  it('resolve vários nomes em paralelo', async () => {
    const out = await resolveNames(['Ana', 'Zé'], async (n) => (n === 'Ana' ? [ana] : []))
    expect(out.map((o) => o.match)).toEqual(['one', 'none'])
  })
})
