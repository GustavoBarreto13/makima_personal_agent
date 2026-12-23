// @vitest-environment jsdom
// Texto que ainda não chegou ao servidor nunca é trocado pelo de lá (spec 090): mover, restaurar, lixeira e troca de espaço,
// com o shell e o editor de verdade.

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
const make = (id: string, title: string, body: string, folder = ''): Note => ({
  id, title, path: `${folder ? `${folder}/` : ''}${title}.md`, folder, preview: '', tags: [], pinned: false, words: 1, created_at: null, updated_at: '2026-12-22T10:00:00Z',
  body_md: body, content_hash: `h:${body}`, frontmatter: {}, outline: [], follow_title: false, people: [], refs: [],
})
const save = (id: string, body: string) => { const n = { ...server.get(id)!, body_md: body, content_hash: `h:${body}` }; server.set(id, n); return { queued: false, data: { status: 'ok', note: n } } }

beforeAll(() => {
  mockMatchMedia(false); mockLayoutApis(); window.scrollTo = vi.fn()
  Range.prototype.getClientRects = () => [] as unknown as DOMRectList
  Range.prototype.getBoundingClientRect = () => new DOMRect()
})
beforeEach(() => {
  setMockWidth(1200)
  localStorage.setItem(LAST_USER_KEY, JSON.stringify({ email: 'teste@example.com', name: 'T' }))
  server.clear()
  server.set('a', make('a', 'Alfa', 'texto a'))
  server.set('w', make('w', 'Turno', 'texto w', 'Trabalho'))
  for (const k of ['home', 'today', 'templates', 'undoList', 'syncStatus', 'connections', 'refProviders', 'people', 'search']) api[k].mockReset().mockResolvedValue({ items: [], words: 0, enabled: false })
  api.list.mockReset().mockImplementation(async () => ({ items: [...server.values()], has_more: false }))
  api.explorerTree.mockReset().mockImplementation(async (space: string) => ({
    folders: space === 'personal' ? [] : [{ name: 'Trabalho', path: 'Trabalho', count: 1, children: [], space: 'work' }], tags: [], counts: { all: 2, root: 1, untagged: 2, trash: 0 },
    files: [...server.values()].filter((n) => space === 'all' || (n.folder === 'Trabalho') === (space === 'work')),
  }))
  api.get.mockReset().mockImplementation(async (id: string) => { const n = server.get(id); if (!n) throw new Error('Nota não encontrada'); return n })
  api.saveText.mockReset().mockImplementation(async (id: string, body: string) => save(id, body))
  api.syncName.mockReset().mockResolvedValue({ renamed: false })
  // Mover reescreve links: o servidor devolve um texto diferente do que está na tela.
  api.move.mockReset().mockImplementation(async (id: string, { title }: { title: string }) => {
    const n = { ...server.get(id)!, title, path: `${title}.md`, body_md: `${server.get(id)!.body_md} [link]`, content_hash: 'h:movida' }
    server.set(id, n)
    return { status: 'ok', note: n, rewritten_links: 1, undo_id: 1 }
  })
})
afterEach(() => { cleanup(); __resetToasts(); localStorage.clear(); sessionStorage.clear() })

const open = (hash: string) => { window.location.hash = hash; const user = userEvent.setup(); render(<ShellRouter base="/kurisu"><KurisuShell /></ShellRouter>); return user }
type User = ReturnType<typeof open>
const view = () => EditorView.findFromDOM(document.querySelector('.cm-editor') as HTMLElement)!
const text = () => view()?.state.doc.toString()
const shows = (t: string) => waitFor(() => { expect(document.querySelector('.cm-editor')).toBeTruthy(); expect(text()).toBe(t) })
const type = (t: string) => act(() => { const v = view(); v.dispatch({ changes: { from: v.state.doc.length, insert: t }, userEvent: 'input.type' }) })
const menu = async (user: User, item: RegExp) => { await user.click(screen.getByRole('button', { name: 'Mais ações da nota' })); await user.click(await screen.findByRole('menuitem', { name: item })) }
const rename = async (user: User) => {
  await menu(user, /^Mover ou renomear/)
  fireEvent.change(await screen.findByLabelText('Nome do arquivo'), { target: { value: 'Outro' } })
  await user.click(screen.getByRole('button', { name: 'Salvar' }))
  await waitFor(() => expect(screen.queryByLabelText('Nome do arquivo')).toBeNull())
}

describe('Rascunho que não salvou', () => {
  it('renomear a nota não troca o rascunho pelo texto do servidor', async () => {
    api.saveText.mockRejectedValue(new Error('500'))
    const user = open('#nota/a')
    await shows('texto a')
    type(' rascunho')
    await rename(user)
    expect(text()).toBe('texto a rascunho')
    // O rascunho segue com o hash do texto em que nasceu: o servidor o guarda numa cópia, sem apagar o link reescrito.
    api.saveText.mockClear()
    await user.click(screen.getByRole('button', { name: 'Tentar de novo' }))
    expect(api.saveText).toHaveBeenLastCalledWith('a', 'texto a rascunho', 'h:texto a', false)
  })

  it('texto na fila do aparelho também não é trocado ao renomear', async () => {
    api.saveText.mockResolvedValue({ queued: true })
    const user = open('#nota/a')
    await shows('texto a')
    type(' offline')
    await rename(user)
    expect(text()).toBe('texto a offline')
  })

  it('sem nada pendente, renomear mostra o texto que o servidor reescreveu', async () => {
    const user = open('#nota/a')
    await shows('texto a')
    await rename(user)
    await shows('texto a [link]')
  })

  it('restaurar uma versão espera o rascunho ser salvo', async () => {
    api.saveText.mockRejectedValue(new Error('500'))
    api.versions.mockReset().mockResolvedValue({ items: [{ id: 'v1', created_at: '2026-12-22T10:00:00Z', source: 'web', words: 1 }] })
    api.version.mockReset().mockResolvedValue({ version: { id: 'v1', body_md: 'antigo' } })
    api.restoreVersion.mockReset().mockResolvedValue({ note: make('a', 'Alfa', 'antigo'), undo_id: 1 })
    const user = open('#nota/a')
    await shows('texto a')
    type(' rascunho')
    await menu(user, /^Versões/)
    await user.click(await screen.findByRole('button', { name: /palavras/ }))
    await user.click(await screen.findByRole('button', { name: 'Restaurar esta versão' }))
    expect(await screen.findByText(/ainda não foi salva/)).toBeTruthy()
    expect(api.restoreVersion).not.toHaveBeenCalled()
    expect(text()).toBe('texto a rascunho')
  })

  it('mandar para a lixeira grava antes o que acabou de ser digitado', async () => {
    let release!: () => void
    api.saveText.mockImplementation(async (id: string, body: string) => { await new Promise<void>((r) => { release = r }); return save(id, body) })
    api.remove.mockReset().mockResolvedValue({ status: 'ok', undo_id: 1 })
    const user = open('#nota/a')
    await shows('texto a')
    type(' fim')
    await menu(user, /^Mandar para a lixeira/)
    await user.click(await screen.findByRole('button', { name: 'Mandar para a lixeira' }))
    await waitFor(() => expect(api.saveText).toHaveBeenCalled())
    expect(api.remove).not.toHaveBeenCalled()
    await act(async () => { release() })
    await waitFor(() => expect(api.remove).toHaveBeenCalled())
    expect(server.get('a')!.body_md).toBe('texto a fim')
  })

  it.each([['falhou', () => api.saveText.mockRejectedValue(new Error('500'))], ['está na fila', () => api.saveText.mockResolvedValue({ queued: true })]])('trocar de espaço e voltar mostra o texto que %s', async (_n, fail) => {
    fail()
    const user = open('#nota/a')
    await shows('texto a')
    type(' rascunho')
    const space = async (name: string) => { if (!screen.queryByRole('group', { name: 'Espaço do Caderno' })) await user.click(screen.getByRole('button', { name: /^Kurisu/ })); await user.click(within(await screen.findByRole('group', { name: 'Espaço do Caderno' })).getByText(name)) }
    await space('Pessoal')
    await space('Trabalho')
    await waitFor(() => expect(document.querySelector('.cm-editor')).toBeNull())
    await space('Pessoal')
    await user.click(await screen.findByRole('tab', { name: /^Alfa/ }))
    await shows('texto a rascunho')
  })
})
