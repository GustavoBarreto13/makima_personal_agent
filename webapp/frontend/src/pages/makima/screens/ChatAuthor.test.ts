// Cabeçalho das respostas do chat: quem respondeu (Makima) e com quais especialistas.
import { describe, expect, it } from 'vitest'
import { authorLabel, consultedAgents } from './Chat'
import type { ChatAction } from '../types'

const act = (agent: string | null, extra: Partial<ChatAction> = {}): ChatAction => ({ agent, tool: 't', label: '', ...extra })

describe('consultedAgents', () => {
  it('mantém a ordem da primeira chamada e não repete o agente', () => {
    const ids = consultedAgents([act('kaguya', { read: true }), act('nami'), act('kaguya', { read: true })]).map(a => a.id)
    expect(ids).toEqual(['kaguya', 'nami'])
  })
  it('ignora agente nulo, desconhecido e a própria Makima', () => {
    expect(consultedAgents([act(null), act('ninguem'), act('makima')])).toEqual([])
  })
  it('limita a três retratos', () => {
    expect(consultedAgents(['kaguya', 'nami', 'frieren', 'akane'].map(id => act(id)))).toHaveLength(3)
  })
})

describe('authorLabel', () => {
  it('só Makima quando ninguém foi consultado', () => expect(authorLabel([], false)).toBe('Makima'))
  it('lista os nomes com "e" no fim', () => {
    expect(authorLabel(['Kaguya'], false)).toBe('Makima · com Kaguya')
    expect(authorLabel(['Kaguya', 'Nami', 'Frieren'], false)).toBe('Makima · com Kaguya, Nami e Frieren')
  })
  it('diz "consultando" enquanto responde', () => expect(authorLabel(['Nami'], true)).toBe('Makima · consultando Nami'))
})
