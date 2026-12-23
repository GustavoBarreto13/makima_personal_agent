import { describe, expect, it } from 'vitest'
import { clickIntent, divide, group, mark, removeTabs, select, transfer, undoBatch, visit } from './tabLayout'
import { emptyTabs, loadTabs, saveTabs } from './tabs'

const a = visit(emptyTabs(), 'a', 'new', false)
const ab = visit(a, 'b', 'new', false)

describe('Navegação do Caderno', () => {
  it('reutiliza só a posição ativa e evita duplicatas', () => {
    const next = visit(select(ab, 'a'), 'c', 'replace', false)
    expect(next.ids).toEqual(['c', 'b'])
    expect(visit(next, 'b', 'new', false).ids).toEqual(next.ids)
    expect(visit(a, 'b', 'replace', true).ids).toEqual(['a', 'b'])
    for (const key of ['edited', 'locked'] as const) {
      expect(visit(mark(a, 'a', key), 'b', 'replace', false).ids).toEqual(['a', 'b'])
    }
  })

  it('distingue clique, duplo clique, modificadores e botão do meio', () => {
    const normal = { ctrlKey: false, metaKey: false, altKey: false, detail: 1, button: 0 }
    expect(clickIntent(normal)).toBe('replace')
    expect(clickIntent({ ...normal, detail: 2 })).toBe('lock')
    expect(clickIntent({ ...normal, button: 1 })).toBe('new')
    expect(clickIntent({ ...normal, metaKey: true })).toBe('new')
    expect(clickIntent({ ...normal, ctrlKey: true, altKey: true })).toBe('beside')
  })

  it('substitui apenas no painel escolhido e une ao esvaziar o outro', () => {
    const state = visit(select(divide(ab, 'a'), 'a'), 'c', 'replace', false)
    expect(group(state, 'left')).toEqual(['b'])
    expect(group(state, 'right')).toEqual(['c'])
    const moved = transfer(visit(state, 'd', 'new', false), 'c', 'left')
    expect(moved.layout?.split).toMatchObject({ leftId: 'c', rightId: 'd' })
    expect(removeTabs(moved, new Set(['d'])).layout?.split).toBeUndefined()
  })

  it('desfaz o lote após recarregar, mantém a aba nova e respeita a conta e o espaço', () => {
    const state = mark(divide(ab, 'a'), 'b', 'locked')
    const closed = removeTabs(state, new Set(['a']), true)
    const map = new Map<string, string>()
    const store = { getItem: (k: string) => map.get(k) ?? null, setItem: (k: string, v: string) => { map.set(k, v) }, removeItem: (k: string) => { map.delete(k) } }
    saveTabs(store, 'user', 'all', closed)
    expect(loadTabs(store, 'user', 'work')).toEqual(emptyTabs())
    expect(loadTabs(store, 'other', 'all')).toEqual(emptyTabs())
    const next = undoBatch(visit(loadTabs(store, 'user', 'all'), 'c', 'new', false))
    expect(next.ids).toEqual(['a', 'b', 'c'])
    expect(next.layout?.split).toEqual(state.layout?.split)
    expect(next.layout?.locked).toEqual(['b'])
  })
})
