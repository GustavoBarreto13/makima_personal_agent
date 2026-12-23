// @vitest-environment jsdom
// Abas do Caderno com o shell e o editor de verdade (spec 090, H2): nada do que foi digitado some ou troca de nota.

import { EditorView } from '@codemirror/view'
import { undo } from '@codemirror/commands'
import { act, cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { ShellRouter } from '../../design/test-router'
import { mockLayoutApis, mockMatchMedia, setMockWidth } from '../../design/test-utils'
import { __resetToasts } from '../../design/headless/toast'
import { LAST_USER_KEY } from '../../pwa/session'
import { saveTabs } from './lib/tabs'
import type { Note } from './types'

const api = vi.hoisted(() => new Proxy({} as Record<string, ReturnType<typeof vi.fn>>, { get: (t, k: string) => (t[k] ??= vi.fn()) }))
vi.mock('./kurisuApi', async () => ({ ...(await vi.importActual<object>('./kurisuApi')), kurisuApi: api }))
import { KurisuShell } from './KurisuShell'
import { warmShell } from './shell.testkit'

const server = new Map<string, Note>()
const make = (id: string, title: string, body: string): Note => ({
  id, title, path: `${title}.md`, folder: '', preview: '', tags: [], pinned: false, words: 1, created_at: null, updated_at: '2026-12-22T10:00:00Z',
  body_md: body, content_hash: `h:${body}`, frontmatter: {}, outline: [], follow_title: false, people: [], refs: [],
})
const save = (id: string, body: string) => { const n = { ...server.get(id)!, body_md: body, content_hash: `h:${body}` }; server.set(id, n); return { queued: false, data: { status: 'ok', note: n } } }

beforeAll(() => {
  mockMatchMedia(false); mockLayoutApis(); window.scrollTo = vi.fn()
  // O jsdom não mede texto; sem isto o CodeMirror enche o log de erros ao se redesenhar.
  Range.prototype.getClientRects = () => [] as unknown as DOMRectList
  Range.prototype.getBoundingClientRect = () => new DOMRect()
})
beforeEach(() => {
  setMockWidth(1200)
  localStorage.setItem(LAST_USER_KEY, JSON.stringify({ email: 'teste@example.com', name: 'T' }))
  server.clear()
  for (const [id, title] of [['a', 'Alfa'], ['b', 'Beta'], ['c', 'Gama']]) server.set(id, make(id, title, `texto ${id}`))
  for (const k of ['home', 'today', 'templates', 'undoList', 'syncStatus', 'connections', 'refProviders', 'people', 'search']) api[k].mockReset().mockResolvedValue({ items: [], words: 0, enabled: false })
  api.list.mockReset().mockImplementation(async () => ({ items: [...server.values()], has_more: false }))
  api.explorerTree.mockReset().mockImplementation(async () => ({ folders: [], tags: [], counts: { all: 3, root: 3, untagged: 3, trash: 0 }, files: [...server.values()] }))
  api.get.mockReset().mockImplementation(async (id: string) => { const n = server.get(id); if (!n) throw new Error('Nota não encontrada'); return n })
  api.saveText.mockReset().mockImplementation(async (id: string, body: string) => save(id, body))
  api.syncName.mockReset().mockResolvedValue({ renamed: false })
})
afterEach(() => { cleanup(); __resetToasts(); localStorage.clear(); sessionStorage.clear() })

const open = (hash: string) => { window.location.hash = hash; const user = userEvent.setup(); render(<ShellRouter base="/kurisu"><KurisuShell /></ShellRouter>); return user }
warmShell(() => open('#nota/a'))
const view = () => EditorView.findFromDOM(document.querySelector('.cm-editor') as HTMLElement)!
const text = () => view()?.state.doc.toString()
const shows = (t: string) => waitFor(() => { expect(document.querySelector('.cm-editor')).toBeTruthy(); expect(text()).toBe(t) })
const tab = (name: RegExp) => screen.findByRole('tab', { name })
// Procurar só na faixa: por papel e nome, a busca calcula o nome de cada elemento por onde passa.
const strip = () => document.querySelector('.kr-tabs') as HTMLElement
const names = () => screen.getByRole('tablist', { name: 'Abas do Caderno' }).getAttribute('aria-owns')!.split(' ').map((id) => document.getElementById(id)!.textContent).join('')
const type = (t: string) => act(() => { const v = view(); v.dispatch({ changes: { from: v.state.doc.length, insert: t }, selection: { anchor: 3 }, userEvent: 'input.type' }) })
const visit = async (user: ReturnType<typeof userEvent.setup>, name: RegExp) => user.click(await screen.findByRole('treeitem', { name }))

describe('Abas do Caderno', () => {
  it('A→B→A antes dos 900 ms: grava A com o hash de A e devolve texto, cursor e desfazer', async () => {
    const user = open('#nota/a')
    await shows('texto a')
    type(' novo')
    await visit(user, /Beta/)
    await shows('texto b')
    expect(api.saveText).toHaveBeenCalledTimes(1)
    expect(api.saveText).toHaveBeenCalledWith('a', 'texto a novo', 'h:texto a', false)
    await user.click(await tab(/^Alfa/))
    await shows('texto a novo')
    expect(view().state.selection.main.head).toBe(3)
    act(() => { undo(view()) })
    expect(text()).toBe('texto a')
  })

  it('resposta fora de ordem: a gravação lenta de A não mexe em B nem traz de volta o texto velho', async () => {
    let release!: () => void
    api.saveText.mockImplementationOnce(async (id: string, body: string) => { await new Promise<void>((r) => { release = r }); return save(id, body) })
    const user = open('#nota/a')
    await shows('texto a')
    type(' novo')
    await visit(user, /Beta/)
    await shows('texto b')
    await user.click(await tab(/^Alfa/))
    await shows('texto a novo')
    await user.click(await tab(/^Beta/))
    await shows('texto b')
    await act(async () => { release() })
    expect(text()).toBe('texto b')
    await user.click(await tab(/^Alfa/))
    await shows('texto a novo')
  })

  it('A não salvou: a aba avisa, não fecha e guarda o texto; depois de salvar, fecha e reabre', async () => {
    api.saveText.mockRejectedValue(new Error('500'))
    const user = open('#nota/a')
    await shows('texto a')
    type('!')
    await visit(user, /Beta/)
    expect(await tab(/Alfa.*Erro ao salvar/)).toBeTruthy()
    await user.click(screen.getByRole('button', { name: 'Fechar Alfa' }))
    await shows('texto a!')
    expect(names()).toContain('Alfa')
    api.saveText.mockImplementation(async (id: string, body: string) => save(id, body))
    await user.click(within(document.querySelector('.kr-document-footer') as HTMLElement).getByRole('button', { name: 'Tentar de novo' }))
    await waitFor(() => expect(server.get('a')!.body_md).toBe('texto a!'))
    await user.click(screen.getByRole('button', { name: 'Fechar Alfa' }))
    await waitFor(() => expect(window.location.hash).toBe('#nota/b'))
    expect(names()).not.toContain('Alfa')
    await user.click(screen.getByRole('button', { name: 'Reabrir aba fechada' }))
    await shows('texto a!')
  })

  it('conflito numa aba escondida: aviso na aba certa e a versão do servidor ao voltar', async () => {
    api.saveText.mockImplementationOnce(async () => ({ queued: false, data: { status: 'conflict', copy: { ...make('k', 'Cópia', ''), id: 'k' }, note: make('a', 'Alfa', 'do servidor') } }))
    const user = open('#nota/a')
    await shows('texto a')
    server.set('a', make('a', 'Alfa', 'do servidor'))
    type(' meu')
    await visit(user, /Beta/)
    await user.click(await tab(/Alfa.*Conflito/))
    await shows('do servidor')
    expect(screen.getByRole('button', { name: 'Abrir a cópia' })).toBeTruthy()
  })

  it('fechar a última mostra a folha vazia; a sessão devolve ordem e abas, e a URL vence', async () => {
    // O que uma visita anterior deixou guardado: montar o app outra vez só para criar isto dobrava o tempo do teste.
    saveTabs(sessionStorage, 'teste@example.com', 'all', { ids: ['a', 'b'], active: 'b', closed: [] })
    const again = open('#nota/c')
    await shows('texto c')
    await waitFor(() => expect(names()).toBe('AlfaBetaGama'))
    expect((await tab(/^Gama/)).getAttribute('aria-selected')).toBe('true')
    for (const n of ['Gama', 'Beta', 'Alfa']) await again.click(await within(strip()).findByRole('button', { name: `Fechar ${n}` }))
    expect(await screen.findByRole('button', { name: 'Abrir nota' })).toBeTruthy()
    expect(window.location.hash).toBe('#notas')
  })

  it('fechar todas de uma vez, sem esperar, termina na folha vazia', async () => {
    const user = open('#nota/a')
    await shows('texto a')
    await user.keyboard('{Control>}')
    await visit(user, /Beta/)
    await user.keyboard('{/Control}')
    await user.keyboard('{Control>}')
    await visit(user, /Gama/)
    await user.keyboard('{/Control}')
    await shows('texto c')
    act(() => { for (const n of ['Gama', 'Beta', 'Alfa']) screen.getByRole('button', { name: `Fechar ${n}` }).click() })
    await waitFor(() => expect(window.location.hash).toBe('#notas'))
    expect(screen.queryByRole('tab', { name: /, texto/ })).toBeNull()
  })

  it('nota apagada em outro lugar perde a aba; falha de rede não tira nenhuma', async () => {
    const user = open('#nota/a')
    await shows('texto a')
    await user.keyboard('{Control>}')
    await visit(user, /Beta/)
    await user.keyboard('{/Control}')
    await shows('texto b')
    cleanup()
    api.explorerTree.mockRejectedValueOnce(new Error('rede'))
    open('#nota/b')
    await shows('texto b')
    expect(screen.getAllByRole('tab', { name: /, texto/ })).toHaveLength(2)
    cleanup()
    server.delete('a')
    open('#nota/b')
    await waitFor(() => expect(names()).toBe('Beta'))
  })

  it('Delete fecha a aba em foco; no foco as abas somem e voltam iguais', async () => {
    const user = open('#nota/a')
    await shows('texto a')
    await user.keyboard('{Control>}')
    await visit(user, /Beta/)
    await user.keyboard('{/Control}')
    await shows('texto b')
    await user.click(screen.getByRole('button', { name: /^Modo zen/ }))
    expect(screen.queryByRole('tablist', { name: 'Abas do Caderno' })).toBeNull()
    await user.click(screen.getByRole('button', { name: /^Sair do modo zen/ }))
    expect(names()).toBe('AlfaBeta')
    ;(await tab(/^Beta/)).focus()
    await user.keyboard('{Delete}')
    await waitFor(() => expect(window.location.hash).toBe('#nota/a'))
    expect(names()).toBe('Alfa')
  })

  it('substitui a aba comum, preserva a travada e desfaz o fechamento em lote', async () => {
    const user = open('#nota/a')
    await shows('texto a')
    await visit(user, /Beta/)
    await shows('texto b')
    expect(names()).toBe('Beta')
    await user.dblClick(await tab(/^Beta/))
    await visit(user, /Gama/)
    await shows('texto c')
    expect(names()).toBe('BetaGama')
    await user.click(screen.getByRole('button', { name: 'Gerenciar abas' }))
    await user.click(screen.getByRole('menuitem', { name: 'Fechar todas' }))
    await shows('texto b')
    expect(names()).toBe('Beta')
    await user.click(screen.getByRole('button', { name: 'Desfazer' }))
    await shows('texto c')
    expect(names()).toBe('BetaGama')
  })

  it('dois editores salvam separadamente e continuam protegidos depois de salvar', async () => {
    const user = open('#nota/a')
    await shows('texto a')
    await visit(user, /Beta/)
    await shows('texto b')
    await user.click(await screen.findByRole('button', { name: 'Dividir tela' }))
    await waitFor(() => expect(document.querySelectorAll('.cm-editor')).toHaveLength(2))
    const [left, right] = Array.from(document.querySelectorAll<HTMLElement>('.cm-editor'), el => EditorView.findFromDOM(el)!)
    act(() => {
      left.dispatch({ changes: { from: 0, insert: 'L' }, userEvent: 'input.type' })
      right.dispatch({ changes: { from: 0, insert: 'R' }, userEvent: 'input.type' })
    })
    await waitFor(() => {
      expect(server.get('a')?.body_md).toBe('Rtexto a')
      expect(server.get('b')?.body_md).toBe('Ltexto b')
    }, { timeout: 3000 })
    await user.keyboard('{F6}')
    await waitFor(() => expect(window.location.hash).toBe('#nota/a'))
    await user.click(screen.getAllByRole('button', { name: 'Unir painéis' })[0])
    await shows('Rtexto a')
    await visit(user, /Gama/)
    await shows('texto c')
    await user.click(screen.getByRole('button', { name: 'Gerenciar abas' }))
    await user.click(screen.getByRole('menuitem', { name: 'Fechar todas' }))
    await waitFor(() => expect(names()).toBe('BetaAlfa'))
    expect(document.querySelectorAll('.kr-edited')).toHaveLength(2)
  })
})
