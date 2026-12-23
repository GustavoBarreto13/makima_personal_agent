// @vitest-environment jsdom
// Propriedades na nota, com o shell e o editor de verdade (spec 090, H4 e ESC-01).

import { EditorView } from '@codemirror/view'
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { ShellRouter } from '../../design/test-router'
import { mockLayoutApis, mockMatchMedia, setMockWidth } from '../../design/test-utils'
import { __resetToasts } from '../../design/headless/toast'
import { LAST_USER_KEY } from '../../pwa/session'
import type { Note } from './types'

const api = vi.hoisted(() => new Proxy({} as Record<string, ReturnType<typeof vi.fn>>, { get: (t, k: string) => (t[k] ??= vi.fn()) }))
vi.mock('./kurisuApi', async () => ({ ...(await vi.importActual<object>('./kurisuApi')), kurisuApi: api }))
import { KurisuShell } from './KurisuShell'
import './shell.testkit'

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
const view = () => EditorView.findFromDOM(document.querySelector('.cm-editor') as HTMLElement)!
const text = () => view()?.state.doc.toString()
const shows = (t: string) => waitFor(() => { expect(document.querySelector('.cm-editor')).toBeTruthy(); expect(text()).toBe(t) })
const tab = (name: RegExp) => screen.findByRole('tab', { name })
const visit = async (user: ReturnType<typeof userEvent.setup>, name: RegExp) => user.click(await screen.findByRole('treeitem', { name }))

const yaml = (v: string, eol = '\n') => ['---', 'tipo: guia', `ordem: ${v}`, '---', '# Alfa', '', 'corpo'].join(eol)
const field = (name: string) => screen.findByRole('textbox', { name }) as Promise<HTMLInputElement>
const change = async (name: string, value: string) => { const f = await field(name); fireEvent.change(f, { target: { value } }); fireEvent.keyDown(f, { key: 'Enter' }) }
const pause = (ms: number) => act(() => new Promise<void>((r) => { setTimeout(r, ms) }))

describe('Propriedades na nota', () => {
  it.each(['\n', '\r\n'])('abrir, alternar a fonte, recolher e trocar de aba não grava nada (quebra %j)', async (eol) => {
    server.set('a', make('a', 'Alfa', yaml('4', eol)))
    const user = open('#nota/a')
    expect((await field('Valor de ordem')).value).toBe('4')
    // Ordem fixa da nota: nome do arquivo, propriedades, corpo.
    const page = document.querySelector('.kr-page')!
    expect([...page.children].map((e) => e.className.split(' ')[0]).filter((c) => /name|properties|note-doc/.test(c))).toEqual(['kr-document-name', 'kr-properties', 'ds-note-doc'])
    await waitFor(() => expect(document.querySelector('.cm-content')!.textContent).not.toContain('ordem'))
    const source = screen.getByRole('button', { name: 'Alternar fonte YAML' })
    await user.click(source)
    expect(document.querySelector('.cm-content')!.textContent).toContain('ordem: 4')
    await user.click(source)
    await user.click(screen.getByRole('button', { name: 'Propriedades' }))
    await user.keyboard('{Control>}')
    await visit(user, /Beta/)
    await user.keyboard('{/Control}')
    await shows('texto b')
    expect(screen.queryByRole('region', { name: 'Propriedades da nota' })).toBeNull()
    await user.click(await tab(/^Alfa/))
    expect((await screen.findByRole('button', { name: 'Propriedades' })).getAttribute('aria-expanded')).toBe('false')
    await pause(1000)
    expect(api.saveText).not.toHaveBeenCalled()
    expect(api.syncName).not.toHaveBeenCalled()
  }, 15000)

  it.each(['\n', '\r\n'])('uma edição grava só o campo e um Desfazer a devolve, mesmo depois de digitar no corpo (quebra %j)', async (eol) => {
    server.set('a', make('a', 'Alfa', yaml('4', eol)))
    const user = open('#nota/a')
    await change('Valor de ordem', '5')
    expect(view().state.sliceDoc()).toBe(yaml('5', eol))
    await waitFor(() => expect(api.saveText).toHaveBeenCalledWith('a', yaml('5', eol), expect.anything(), true), { timeout: 2000 })
    act(() => { const v = view(); v.dispatch({ changes: { from: v.state.doc.length, insert: '\nmais' }, userEvent: 'input.type' }) })
    await user.click(screen.getByRole('button', { name: 'Desfazer' }))
    expect(view().state.sliceDoc()).toBe(yaml('4', eol) + eol + 'mais')
    expect((await field('Valor de ordem')).value).toBe('4')
  })

  it('a edição gravada volta pelo registro do servidor, com o Desfazer do aviso e o da lista', async () => {
    server.set('a', make('a', 'Alfa', yaml('4')))
    api.saveText.mockImplementation(async (id: string, body: string, _base: string, properties: boolean) => {
      const r = save(id, body)
      return { ...r, data: { ...r.data, undo_id: properties ? 7 : null } }
    })
    api.undo.mockReset().mockImplementation(async () => { save('a', yaml('4')); return { status: 'ok', message: 'Desfeito.', duplicate: false, redo_ids: [8], notes: [], adjusted: [], skipped: 0 } })
    api.undoList.mockResolvedValue({ items: [{ id: 7, kind: 'note_properties', label: 'Editar “ordem” em “Alfa”', redo: false, created_at: '2026-12-23T10:00:00Z' }] })
    const user = open('#nota/a')
    await change('Valor de ordem', '5')
    await user.click(screen.getByRole('button', { name: 'Desfazer' }))
    await shows(yaml('4'))
    expect(api.undo).toHaveBeenLastCalledWith([7])
    expect((await field('Valor de ordem')).value).toBe('4')
    act(() => __resetToasts())
    await change('Valor de ordem', '6')
    await user.click(screen.getByRole('button', { name: 'Desfazer ações recentes' }))
    const dialog = await screen.findByRole('dialog', { name: 'Desfazer ações recentes' })
    expect(await within(dialog).findByText(/Editar “ordem” em “Alfa”/)).toBeTruthy()
    await user.click(within(dialog).getByRole('button', { name: 'Desfazer' }))
    await shows(yaml('4'))
  })

  it('duas propriedades editadas com a rede lenta: o Desfazer da segunda não leva a primeira', async () => {
    const two = (ordem: string, tipo: string) => ['---', `tipo: ${tipo}`, `ordem: ${ordem}`, '---', '# Alfa', '', 'corpo'].join('\n')
    server.set('a', make('a', 'Alfa', two('4', 'guia')))
    const log: Array<{ before: string }> = []
    let release!: () => void
    const gate = new Promise<void>((r) => { release = r })
    api.saveText.mockImplementation(async (id: string, body: string, _base: string, properties: boolean) => {
      await gate
      const before = server.get(id)!.body_md
      const undo_id = properties ? log.push({ before }) : null
      const res = save(id, body)
      return { ...res, data: { ...res.data, undo_id } }
    })
    api.undo.mockReset().mockImplementation(async ([id]: number[]) => { save('a', log[id - 1].before); return { status: 'ok', message: 'Desfeito.', duplicate: false, redo_ids: [], notes: [], adjusted: [], skipped: 0 } })
    const user = open('#nota/a')
    await field('Valor de ordem')
    act(() => { const v = view(); v.dispatch({ changes: { from: v.state.doc.length, insert: '!' }, userEvent: 'input.type' }) })
    await waitFor(() => expect(api.saveText).toHaveBeenCalled(), { timeout: 2000 })
    await change('Valor de ordem', '5')
    await change('Valor de tipo', 'mapa')
    await act(async () => { release() })
    await waitFor(() => expect(server.get('a')!.body_md).toBe(`${two('5', 'mapa')}!`))
    await user.click(screen.getAllByRole('button', { name: 'Desfazer' }).at(-1)!)
    await shows(`${two('5', 'guia')}!`)
    expect(api.undo).toHaveBeenLastCalledWith([2])
  })

  it('Desfazer vale com outra nota na tela, e só mexe na nota de origem', async () => {
    server.set('a', make('a', 'Alfa', yaml('4')))
    const user = open('#nota/a')
    await change('Valor de ordem', '5')
    await visit(user, /Beta/)
    await shows('texto b')
    await user.click(screen.getByRole('button', { name: 'Desfazer' }))
    await waitFor(() => expect(server.get('a')!.body_md).toBe(yaml('4')))
    expect(server.get('b')!.body_md).toBe('texto b')
    await user.click(await tab(/^Alfa/))
    await shows(yaml('4'))
  })

  it('YAML quebrado na fonte não vai para o servidor; corrigir volta a gravar', async () => {
    server.set('a', make('a', 'Alfa', yaml('4')))
    const user = open('#nota/a')
    await field('Valor de ordem')
    await user.click(screen.getByRole('button', { name: 'Alternar fonte YAML' }))
    const put = (from: string, to: string) => act(() => { const at = text().indexOf(from); view().dispatch({ changes: { from: at, to: at + from.length, insert: to } }) })
    put('ordem: 4', 'ordem: [4')
    expect(await screen.findByText('Propriedades a revisar', undefined, { timeout: 2000 })).toBeTruthy()
    expect(api.saveText).not.toHaveBeenCalled()
    await user.click(screen.getByRole('button', { name: 'Fechar Alfa' }))
    expect(text()).toContain('ordem: [4')
    put('ordem: [4', 'ordem: 6')
    await waitFor(() => expect(server.get('a')!.body_md).toBe(yaml('6')), { timeout: 2000 })
  })

  it('valor recusado e propriedade nova por salvar voltam depois do F5; Esc e salvar apagam a cópia', async () => {
    server.set('a', make('a', 'Alfa', yaml('4')))
    const user = open('#nota/a')
    await change('Nome de ordem', 'tipo')
    expect((await field('Nome de ordem')).getAttribute('aria-invalid')).toBe('true')
    await user.click(screen.getByRole('button', { name: 'Adicionar propriedade' }))
    fireEvent.change(await field('Nome da nova propriedade'), { target: { value: 'fonte' } })
    cleanup()
    const again = open('#nota/a')
    expect((await field('Nome de ordem')).value).toBe('tipo')
    expect(screen.getByRole('alert').textContent).toContain('ainda não foi salvo')
    expect((await field('Nome da nova propriedade')).value).toBe('fonte')
    expect(server.get('a')!.body_md).toBe(yaml('4'))
    fireEvent.keyDown(await field('Nome de ordem'), { key: 'Escape' })
    await again.click(screen.getByRole('button', { name: 'Cancelar nova propriedade' }))
    expect(Object.keys(sessionStorage).filter((k) => k.includes('properties'))).toEqual([])
    cleanup()
    open('#nota/a')
    expect((await field('Nome de ordem')).value).toBe('ordem')
    expect(screen.queryByRole('textbox', { name: 'Nome da nova propriedade' })).toBeNull()
  }, 15000)

  it('nota sem propriedades não reserva espaço; o menu cria a primeira', async () => {
    const user = open('#nota/a')
    await shows('texto a')
    expect(screen.queryByRole('region', { name: 'Propriedades da nota' })).toBeNull()
    await user.click(screen.getByRole('button', { name: 'Mais ações da nota' }))
    await user.click(await screen.findByRole('menuitem', { name: 'Adicionar propriedade' }))
    await user.type(await field('Nome da nova propriedade'), 'tipo')
    expect(text()).toBe('texto a')
    await user.type(await field('Valor da nova propriedade'), 'guia')
    await user.click(screen.getByRole('button', { name: 'Salvar propriedade' }))
    expect(text()).toBe('---\ntipo: guia\n---\ntexto a')
  })
})

describe('Casca do Caderno', () => {
  it('na nota não há barra do topo, e o menu Kurisu tem o que morava nela', async () => {
    const user = open('#nota/a')
    await shows('texto a')
    expect(document.querySelector('.ds-topbar')).toBeNull()
    await user.click(screen.getByRole('button', { name: /^Kurisu/ }))
    expect(await screen.findByRole('button', { name: 'Buscar e comandos…' })).toBeTruthy()
    expect(screen.getByRole('group', { name: 'Espaço do Caderno' })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Preferências' })).toBeTruthy()
  })

  it.each([[680, true], [681, false]])('com %i px a lateral é gaveta: %s', async (width, drawer) => {
    setMockWidth(width)
    open('#nota/a')
    await shows('texto a')
    expect(document.getElementById('ds-side')!.getAttribute('aria-hidden')).toBe(drawer ? 'true' : null)
  })
})
