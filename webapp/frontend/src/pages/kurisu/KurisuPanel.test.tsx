// @vitest-environment jsdom
// Painel direito com o shell e o editor de verdade (spec 090, H5).

import { EditorView } from '@codemirror/view'
import { act, cleanup, render, screen, waitFor, within } from '@testing-library/react'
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
  for (const k of ['home', 'today', 'templates', 'undoList', 'syncStatus', 'connections', 'refProviders', 'people', 'search', 'backlinks', 'unlinked']) api[k].mockReset().mockResolvedValue({ items: [], words: 0, enabled: false })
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

const tool = (name: string) => screen.findByRole('tab', { name })
const toggle = (name: RegExp) => screen.findByRole('button', { name })

describe('Painel direito', () => {
  it('sumário real; abrir a Kurisu não envia nada; a escolha sobrevive à recarga', async () => {
    server.set('a', make('a', 'Alfa', '# Um\n\n## Dois\n\n```\n# código\n```'))
    const user = open('#nota/a')
    expect(await screen.findByRole('button', { name: 'Dois' })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Um' }).getAttribute('aria-current')).toBe('location')
    expect(screen.queryByRole('button', { name: 'código' })).toBeNull()
    await user.click(await tool('Kurisu'))
    expect(await screen.findByRole('button', { name: 'Resumir esta nota' })).toBeTruthy()
    expect(api.aiPropose).not.toHaveBeenCalled()
    cleanup()
    open('#nota/a')
    expect((await tool('Kurisu')).getAttribute('aria-selected')).toBe('true')
  })

  it('painel fechado continua fechado depois da recarga', async () => {
    const user = open('#nota/a')
    await user.click(await toggle(/^Fechar o painel/))
    await waitFor(() => expect(screen.queryByRole('tab', { name: 'Kurisu' })).toBeNull())
    cleanup()
    open('#nota/a')
    expect((await toggle(/^Mostrar as ferramentas/)).getAttribute('aria-expanded')).toBe('false')
  })

  it('proposta pedida em A e aceita com B na tela muda só A', async () => {
    let answer!: (v: unknown) => void
    api.aiPropose.mockReset().mockImplementation(() => new Promise((r) => { answer = r }))
    api.aiAccept.mockReset().mockResolvedValue({ status: 'ok', note: make('a', 'Alfa', 'texto a com resumo'), undo_id: 3 })
    const user = open('#nota/a')
    await shows('texto a')
    await user.click(await tool('Kurisu'))
    await user.click(await screen.findByRole('button', { name: 'Resumir esta nota' }))
    await waitFor(() => expect(api.aiPropose).toHaveBeenCalledWith('a', 'summary'))
    act(() => screen.getByRole('treeitem', { name: /Beta/, hidden: true }).click())
    await shows('texto b')
    await act(async () => { answer({ status: 'ok', action: 'summary', note_id: 'a', base_hash: 'h:texto a', empty: false, summary: 'Resumo' }) })
    expect(await screen.findByText(/Para a nota “Alfa”/)).toBeTruthy()
    await user.click(screen.getByRole('button', { name: 'Acrescentar o resumo' }))
    await waitFor(() => expect(api.aiAccept).toHaveBeenCalledWith('a', 'summary', { base_hash: 'h:texto a', text: 'Resumo' }))
    expect(api.aiPropose).toHaveBeenCalledTimes(1)
    expect(text()).toBe('texto b')
    expect(await screen.findByRole('button', { name: /Desfazer$/ })).toBeTruthy()
  })

  it('a resposta aparece no painel, sem janela, e sobrevive a olhar o Sumário; erro oferece tentar de novo', async () => {
    api.aiPropose.mockReset().mockRejectedValueOnce(new Error('A IA está indisponível no momento.'))
      .mockResolvedValue({ status: 'ok', action: 'summary', note_id: 'a', base_hash: 'h:texto a', empty: false, summary: 'Resumo' })
    const user = open('#nota/a')
    await shows('texto a')
    await user.click(await tool('Kurisu'))
    await user.click(await screen.findByRole('button', { name: 'Resumir esta nota' }))
    const panel = document.querySelector<HTMLElement>('.kr-panel')!
    expect(await within(panel).findByText('A IA está indisponível no momento.')).toBeTruthy()
    expect(screen.queryByRole('dialog')).toBeNull()
    await user.click(within(panel).getByRole('button', { name: /tentar de novo/i }))
    const box = await within(panel).findByRole('textbox') as HTMLTextAreaElement
    await user.type(box, ' editado')
    await user.click(await tool('Sumário'))
    expect(within(panel).queryByRole('textbox')).toBeNull()
    await user.click(await tool('Kurisu'))
    expect((await within(panel).findByRole('textbox') as HTMLTextAreaElement).value).toBe('Resumo editado')
    expect(api.aiPropose).toHaveBeenCalledTimes(2)
  })

  it('celular: começa fechado, vira gaveta, fecha com Esc e devolve o foco', async () => {
    setMockWidth(390)
    const user = open('#nota/a')
    await shows('texto a')
    expect(screen.queryByRole('dialog', { name: 'Ferramentas da nota' })).toBeNull()
    await user.click(await toggle(/^Mostrar as ferramentas/))
    expect(await screen.findByRole('dialog', { name: 'Ferramentas da nota' })).toBeTruthy()
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Ferramentas da nota' })).toBeNull())
    expect(document.activeElement?.id).toBe('kr-panel-toggle')
  })

  it('foco esconde o painel e ele volta igual', async () => {
    const user = open('#nota/a')
    await tool('Sumário')
    await user.click(screen.getByRole('button', { name: /^Modo zen/ }))
    await waitFor(() => expect(screen.queryByRole('tab', { name: 'Sumário' })).toBeNull())
    await user.click(screen.getByRole('button', { name: /^Sair do modo zen/ }))
    expect(await tool('Sumário')).toBeTruthy()
  })
})
