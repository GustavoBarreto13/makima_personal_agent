import { beforeEach, describe, expect, it } from 'vitest'
import { adjacentTab, clearTabSessions, closeTab, discardTabs, emptyTabs, loadTabs, moveTab, openTab, reopenTab, saveTabs } from './tabs'

const three = () => ['a', 'b', 'c'].reduce(openTab, emptyTabs())
const storage = new Map<string, string>()
const session = {
  getItem: (key: string) => storage.get(key) ?? null,
  setItem: (key: string, value: string) => { storage.set(key, value) },
  removeItem: (key: string) => { storage.delete(key) },
}
beforeEach(() => storage.clear())

describe('estado de abas', () => {
  it('acrescenta novos IDs à direita e seleciona um existente sem duplicar', () => {
    const state = three()
    expect(state).toEqual({ ids: ['a', 'b', 'c'], active: 'c', closed: [] })
    expect(openTab(state, 'a')).toEqual({ ...state, active: 'a' })
    expect(openTab(state, 'c')).toBe(state)
    expect(openTab(state, '')).toBe(state)
  })

  it('fecha inativa sem trocar a seleção e usa direita, esquerda ou vazio ao fechar a ativa', () => {
    const state = openTab(three(), 'b')
    expect(closeTab(state, 'a').active).toBe('b')
    expect(closeTab(state, 'b').active).toBe('c')
    expect(closeTab(three(), 'c').active).toBe('b')
    expect(closeTab(openTab(emptyTabs(), 'a'), 'a').active).toBeNull()
    expect(closeTab(state, 'outra')).toBe(state)
    expect(adjacentTab(state.ids, 'outra')).toBeNull()
  })

  it('reabre a mais recente na posição anterior mesmo após reordenar', () => {
    const closed = closeTab(three(), 'b')
    const reopened = reopenTab(closed)
    expect(reopened).toEqual({ ids: ['a', 'b', 'c'], active: 'b', closed: [] })
    expect(reopenTab(reopened)).toBe(reopened)
    expect(openTab(closed, 'b').closed).toEqual([])
    expect(reopenTab(closeTab(closeTab(three(), 'b'), 'a')).ids).toEqual(['a', 'c'])
  })

  it('reordena sem trocar a aba ativa; destinos inválidos não alteram o estado', () => {
    const state = three()
    expect(moveTab(state, 'a', 2)).toEqual({ ids: ['b', 'c', 'a'], active: 'c', closed: [] })
    expect(moveTab(state, 'b', 0).ids).toEqual(['b', 'a', 'c'])
    expect(moveTab(state, 'b', 4)).toBe(state)
    expect(moveTab(state, 'b', 0.5)).toBe(state)
  })

  it('descarta apenas IDs inválidos conhecidos e preserva a vizinha mais próxima', () => {
    const state = openTab(three(), 'b')
    expect(discardTabs(state, new Set(['b'])).active).toBe('c')
    expect(discardTabs(state, new Set(['b', 'c'])).active).toBe('a')
    expect(discardTabs(state, new Set(['a', 'b', 'c']))).toEqual(emptyTabs())
    expect(reopenTab(discardTabs(closeTab(state, 'a'), new Set(['a']))).ids).toEqual(['b', 'c'])
  })
})

describe('sessão por conta e espaço', () => {
  it('grava apenas IDs e isola espaços e contas, inclusive no logout', () => {
    const saved = { ...closeTab(three(), 'b'), title: 'privado', draft: 'não persistir' }
    expect(saveTabs(session, 'a:personal', 'work', saved)).toBe(true)
    saveTabs(session, 'a', 'personal', three())
    saveTabs(session, 'a', 'work', openTab(emptyTabs(), 'd'))
    expect(loadTabs(session, 'a:personal', 'work')).toEqual(closeTab(three(), 'b'))
    expect(loadTabs(session, 'a:personal', 'personal')).toEqual(emptyTabs())
    expect(loadTabs(session, 'a', 'work').ids).toEqual(['d'])
    expect([...storage.values()].join()).not.toMatch(/title|draft|privado/)
    expect(clearTabSessions(session, 'a')).toBe(true)
    expect(loadTabs(session, 'a', 'personal')).toEqual(emptyTabs())
    expect(loadTabs(session, 'a', 'work')).toEqual(emptyTabs())
    expect(loadTabs(session, 'a:personal', 'work').ids).toEqual(['a', 'c'])
  })

  it('aceita sessão vazia, corrompida ou indisponível sem impedir uso em memória', () => {
    saveTabs(session, 'a', 'all', three())
    const key = [...storage.keys()][0]
    storage.set(key, '{"ids":["a","a","",7,"b"],"active":"removida","closed":[null,{"id":"a"},{"id":"c","left":"b"}]}')
    expect(loadTabs(session, 'a', 'all')).toEqual({ ids: ['a', 'b'], active: 'a', closed: [{ id: 'c', left: 'b', right: null }] })
    storage.set(key, 'JSON quebrado')
    expect(loadTabs(session, 'a', 'all')).toEqual(emptyTabs())
    const fail = () => { throw new Error('indisponível') }
    expect(loadTabs({ ...session, getItem: fail }, 'a', 'all')).toEqual(emptyTabs())
    expect(saveTabs({ ...session, setItem: fail }, 'a', 'all', three())).toBe(false)
    expect(saveTabs(session, '', 'all', three())).toBe(false)
  })
})
