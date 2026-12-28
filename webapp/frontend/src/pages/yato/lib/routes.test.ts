// Rotas reais do Yato, incluindo os endereços antigos sem id (/yato/roteiro, /yato/orcamento e /yato/checklist).

import { describe, expect, it } from 'vitest'
import { navFromSub, subFromNav } from './routes'

describe('navFromSub', () => {
  it.each([
    ['', { view: 'home', param: null }],
    ['viagens', { view: 'trips', param: null }],
    ['viagem/t-9', { view: 'trip', param: 't-9' }],
    ['roteiro', { view: 'trip', param: null }],
    ['mobilidade', { view: 'mobility', param: null }],
    ['orcamento', { view: 'budget', param: null }],
    ['viagem/t-9/orcamento', { view: 'budget', param: 't-9' }],
    ['viagem/t-9/viagens', { view: 'trip', param: 't-9' }],
    ['mobilidade/MG/Ouro%20Preto', { view: 'mobility', param: 'MG/Ouro Preto' }],
    ['estatisticas', { view: 'stats', param: null }],
    ['checklist', { view: 'checklist', param: null }],
    ['qualquer', { view: 'home', param: null }],
  ])('%j → %j', (sub, nav) => {
    expect(navFromSub(sub)).toEqual(nav)
  })
})

describe('navFromSub — ids codificados', () => {
  it('decodifica %3F e %23', () => {
    expect(navFromSub('viagem/a%3Fb')).toEqual({ view: 'trip', param: 'a?b' })
    expect(navFromSub('viagem/a%23b').param).toBe('a#b')
  })
  it('"100%" malformado não lança e volta como veio', () => {
    expect(navFromSub('viagem/100%')).toEqual({ view: 'trip', param: '100%' })
    expect(navFromSub('viagem/100%25').param).toBe('100%')
  })
})

describe('subFromNav', () => {
  it.each([
    ['home', undefined, ''],
    ['trips', undefined, 'viagens'],
    ['trip', 't-9', 'viagem/t-9'],
    ['trip', undefined, 'roteiro'],
    ['mobility', undefined, 'mobilidade'],
    ['mobility', 'MG/Ouro Preto', 'mobilidade/MG/Ouro%20Preto'],
    ['checklist', 't-9', 'viagem/t-9/checklist'],
    ['budget', undefined, 'orcamento'],
    ['checklist', undefined, 'checklist'],
  ] as const)('%s/%s → %j', (view, param, sub) => {
    expect(subFromNav(view, param)).toBe(sub)
  })
})
