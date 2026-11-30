// Testes dos 7 passos do protocolo de mobilidade (metadados de apresentação). A ordem e as chaves
// precisam bater com o backend (agents/yato/tools_mobility.py → CHECK_KEYS).

import { describe, expect, it } from 'vitest'
import { SOURCES, STEPS, STEP_BY_KEY, STRATEGY_LABEL } from './steps'

describe('STEPS', () => {
  it('são exatamente 7, numerados de 1 a 7 na ordem do protocolo', () => {
    expect(STEPS).toHaveLength(7)
    expect(STEPS.map(s => s.n)).toEqual([1, 2, 3, 4, 5, 6, 7])
  })

  it('as chaves são as mesmas do backend, na mesma ordem', () => {
    expect(STEPS.map(s => s.key)).toEqual([
      'porte_cidade', 'uber', '99', 'indrive', 'transporte_publico', 'hospedagem_transfer', 'deslocamentos',
    ])
  })

  it('todo passo tem nome e instrução', () => {
    for (const passo of STEPS) {
      expect(passo.name.length).toBeGreaterThan(0)
      expect(passo.instr.length).toBeGreaterThan(20)
    }
  })

  it('STEP_BY_KEY acha cada passo pela chave', () => {
    for (const passo of STEPS) expect(STEP_BY_KEY[passo.key]).toBe(passo)
    expect(STEP_BY_KEY['inexistente']).toBeUndefined()
  })
})

describe('fontes e estratégias', () => {
  it('SOURCES não repete chave e todas têm rótulo', () => {
    const chaves = SOURCES.map(([k]) => k)
    expect(new Set(chaves).size).toBe(chaves.length)
    expect(SOURCES.every(([, rotulo]) => rotulo.length > 0)).toBe(true)
  })

  it('STRATEGY_LABEL traz texto e emoji para cada estratégia', () => {
    for (const estrategia of Object.values(STRATEGY_LABEL)) {
      expect(estrategia.txt.length).toBeGreaterThan(0)
      expect(estrategia.emoji.length).toBeGreaterThan(0)
    }
  })
})
