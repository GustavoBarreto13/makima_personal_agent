// @vitest-environment jsdom
// Desenhos com o shell, o gravador e o DrawingEditor de verdade (spec 090): nenhum traço salvo aqui ou em outra tela some.
// O servidor falso segue a regra do de verdade: hash velho nunca sobrescreve, vira cópia de conflito.

import { useRef, useState } from 'react'
import { act, cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { ShellRouter } from '../../design/test-router'
import { mockLayoutApis, mockMatchMedia, setMockWidth } from '../../design/test-utils'
import { __resetToasts } from '../../design/headless/toast'
import { LAST_USER_KEY } from '../../pwa/session'
import { buildDrawing, embeddedFiles, emptyDrawing, parseDrawing, type DrawingElement } from './lib/excalidrawMd'
import type { Note } from './types'

const api = vi.hoisted(() => new Proxy({} as Record<string, ReturnType<typeof vi.fn>>, { get: (t, k: string) => (t[k] ??= vi.fn()) }))
vi.mock('./kurisuApi', async () => ({ ...(await vi.importActual<object>('./kurisuApi')), kurisuApi: api }))

type Files = Record<string, { id: string; mimeType: string; dataURL: string; created: number }>
interface CanvasProps { initialData: { elements: DrawingElement[] }; onChange: (e: DrawingElement[], s: Record<string, unknown>, f: Files) => void }
vi.mock('./components/ExcalidrawCanvas', () => ({
  default: function Fake({ initialData, onChange }: CanvasProps) {
    const elements = useRef([...initialData.elements])
    const files = useRef<Files>({})
    const [, redraw] = useState(0)
    const add = (e: DrawingElement) => { elements.current = [...elements.current, e]; onChange(elements.current, {}, files.current); redraw((n) => n + 1) }
    return (
      <div data-testid="canvas" data-ids={elements.current.map((e) => e.id).join(' ')}>
        {['A', 'B', 'C'].map((id) => <button key={id} onClick={() => add({ id, type: 'rectangle' })}>{`traço ${id}`}</button>)}
        <button onClick={() => { files.current = { foto: { id: 'foto', mimeType: 'image/png', dataURL: 'data:image/png;base64,AAAA', created: 1 } }; add({ id: 'img', type: 'image', fileId: 'foto' }) }}>colar imagem</button>
      </div>
    )
  },
}))
import { KurisuShell } from './KurisuShell'

const server = new Map<string, Note>()
const copies: string[] = []
const make = (id: string, title: string, body: string): Note => ({
  id, title, path: `${title}.md`, folder: '', preview: '', tags: [], pinned: false, words: 1, created_at: null, updated_at: '2026-12-22T10:00:00Z',
  body_md: body, content_hash: `h:${body}`, frontmatter: {}, outline: [], follow_title: false, people: [], refs: [],
})
const drawing = (...ids: string[]) => buildDrawing({ ...emptyDrawing(), elements: ids.map((id) => ({ id, type: 'rectangle' })) })
const ids = (md: string) => (parseDrawing(md)?.elements ?? []).map((e) => e.id).join(' ')
const save = async (id: string, body: string, base: string) => {
  const cur = server.get(id)!
  if (base !== cur.content_hash && body !== cur.body_md) {
    copies.push(body)
    const copy = make(`copia${copies.length}`, `Cópia ${copies.length}`, body)
    server.set(copy.id, copy)
    return { queued: false, data: { status: 'conflict', copy, note: cur, message: '' } }
  }
  const note = { ...cur, body_md: body, content_hash: `h:${body}` }
  server.set(id, note)
  return { queued: false, data: { status: 'ok', note } }
}

beforeAll(() => {
  mockMatchMedia(false); mockLayoutApis(); window.scrollTo = vi.fn()
  URL.createObjectURL = () => 'blob:x'
  Range.prototype.getClientRects = () => [] as unknown as DOMRectList
  Range.prototype.getBoundingClientRect = () => new DOMRect()
})
beforeEach(() => {
  setMockWidth(1200)
  localStorage.setItem(LAST_USER_KEY, JSON.stringify({ email: 'teste@example.com', name: 'T' }))
  server.clear(); copies.length = 0
  server.set('d', make('d', 'Desenho', drawing()))
  server.set('b', make('b', 'Beta', 'texto b'))
  for (const k of ['home', 'today', 'templates', 'undoList', 'syncStatus', 'connections', 'refProviders', 'people', 'search']) api[k].mockReset().mockResolvedValue({ items: [], words: 0, enabled: false })
  api.list.mockReset().mockImplementation(async () => ({ items: [...server.values()], has_more: false }))
  api.explorerTree.mockReset().mockImplementation(async () => ({ folders: [], tags: [], counts: { all: 2, root: 2, untagged: 2, trash: 0 }, files: [...server.values()] }))
  api.get.mockReset().mockImplementation(async (id: string) => { const n = server.get(id); if (!n) throw new Error('Nota não encontrada'); return n })
  api.saveText.mockReset().mockImplementation((id: string, body: string, base: string) => save(id, body, base))
  api.syncName.mockReset().mockResolvedValue({ renamed: false })
  api.uploadAttachment.mockReset().mockResolvedValue({ path: 'anexos/foto.png', mime: 'image/png' })
})
afterEach(() => { cleanup(); __resetToasts(); localStorage.clear(); sessionStorage.clear() })

const open = () => { window.location.hash = '#nota/d'; const user = userEvent.setup(); render(<ShellRouter base="/kurisu"><KurisuShell /></ShellRouter>); return user }
type User = ReturnType<typeof open>
const canvas = () => screen.findByTestId('canvas', undefined, { timeout: 3000 })
const click = async (user: User, name: string) => user.click(await screen.findByRole('button', { name }))
const pause = (ms: number) => act(() => new Promise<void>((r) => { setTimeout(r, ms) }))
const saved = (want: string) => waitFor(() => expect(ids(server.get('d')!.body_md)).toBe(want), { timeout: 2500 })
const closed = () => waitFor(() => expect(screen.queryByTestId('canvas')).toBeNull())
const hidePage = () => act(async () => {
  Object.defineProperty(document, 'visibilityState', { value: 'hidden', configurable: true })
  document.dispatchEvent(new Event('visibilitychange'))
  Object.defineProperty(document, 'visibilityState', { value: 'visible', configurable: true })
})

describe('Desenhos do Caderno', () => {
  it('fechar e reabrir mostra o que foi salvo, e o traço seguinte se soma a ele', async () => {
    const user = open()
    await canvas()
    await click(user, 'traço A')
    await saved('A')
    await click(user, 'Fechar Desenho')
    await closed()
    await click(user, 'Reabrir aba fechada')
    expect((await canvas()).dataset.ids).toBe('A')
    await click(user, 'traço B')
    await saved('A B')
    expect(copies).toEqual([])
  }, 15000)

  it('sem internet: fechar e reabrir mostra o traço que ainda está na fila do aparelho', async () => {
    api.saveText.mockResolvedValue({ queued: true })
    const user = open()
    await canvas()
    await click(user, 'traço A')
    await waitFor(() => expect(api.saveText).toHaveBeenCalled(), { timeout: 2500 })
    await click(user, 'Fechar Desenho')
    await closed()
    await click(user, 'Reabrir aba fechada')
    expect((await canvas()).dataset.ids).toBe('A')
  }, 15000)

  it('conflito ao esconder a página: a versão da outra tela fica e o traço vai para uma cópia só', async () => {
    const user = open()
    await canvas()
    server.set('d', make('d', 'Desenho', drawing('R')))
    await click(user, 'traço A')
    await hidePage()
    await waitFor(() => expect(copies.map(ids)).toEqual(['A']))
    await waitFor(async () => expect((await canvas()).dataset.ids).toBe('R'))
    await pause(1000)
    await hidePage()
    expect(ids(server.get('d')!.body_md)).toBe('R')
    expect(copies.map(ids)).toEqual(['A'])
  }, 15000)

  it('imagem que termina de subir depois de fechar e reabrir não apaga o traço novo', async () => {
    let release!: () => void
    api.uploadAttachment.mockImplementation(() => new Promise((r) => { release = () => r({ path: 'anexos/foto.png', mime: 'image/png' }) }))
    const user = open()
    await canvas()
    await click(user, 'colar imagem')
    await user.click(await screen.findByRole('treeitem', { name: /Beta/ }))
    await closed()
    expect(screen.queryByRole('textbox', { name: 'Nome do desenho' })).toBeNull()
    await user.click(await screen.findByRole('tab', { name: /^Desenho/ }))
    await canvas()
    await click(user, 'traço B')
    await saved('B')
    await act(async () => { release() })
    await saved('img B')
    expect(embeddedFiles(server.get('d')!.body_md)).toEqual({ foto: 'anexos/foto.png' })
  }, 15000)

  it('fechar a aba espera a imagem subir: ela já está na nota quando a aba some', async () => {
    let release!: () => void
    api.uploadAttachment.mockImplementation(() => new Promise((r) => { release = () => r({ path: 'anexos/foto.png', mime: 'image/png' }) }))
    const user = open()
    await canvas()
    await click(user, 'colar imagem')
    await click(user, 'Fechar Desenho')
    await pause(50)
    await act(async () => { release() })
    await closed()
    expect(ids(server.get('d')!.body_md)).toBe('img')
    await click(user, 'Reabrir aba fechada')
    expect((await canvas()).dataset.ids).toBe('img')
  }, 15000)

  it('conflito com uma imagem subindo: nada sobrescreve a outra tela e a imagem fica guardada numa cópia', async () => {
    let release!: () => void
    api.uploadAttachment.mockImplementation(() => new Promise((r) => { release = () => r({ path: 'anexos/foto.png', mime: 'image/png' }) }))
    const user = open()
    await canvas()
    server.set('d', make('d', 'Desenho', drawing('R')))
    await click(user, 'colar imagem')
    await click(user, 'traço A')
    await hidePage()
    await waitFor(async () => expect((await canvas()).dataset.ids).toBe('R'))
    await act(async () => { release() })
    await pause(1000)
    expect(ids(server.get('d')!.body_md)).toBe('R')
    expect(copies.map(ids)).toEqual(['A', 'img A'])
    expect((await canvas()).dataset.ids).toBe('R')
  }, 15000)

  it('nome, propriedades, Aa e contagem à vista; editar a propriedade não remonta o canvas nem perde o traço', async () => {
    const user = open()
    const board = await canvas()
    expect(screen.getByRole('button', { name: 'Aparência do texto' })).toBeTruthy()
    expect(document.querySelector('.kr-document-footer')!.textContent).toMatch(/0 palavras/)
    await click(user, 'traço A')
    await click(user, 'Adicionar propriedade')
    await user.type(await screen.findByRole('textbox', { name: 'Nome da nova propriedade' }), 'tema')
    await user.type(screen.getByRole('textbox', { name: 'Valor da nova propriedade' }), 'mapa')
    await click(user, 'Salvar propriedade')
    await waitFor(() => expect(server.get('d')!.body_md).toContain('tema: mapa'))
    expect(ids(server.get('d')!.body_md)).toBe('A')
    await click(user, 'traço B')
    await saved('A B')
    expect(server.get('d')!.body_md).toContain('tema: mapa')
    expect(await canvas()).toBe(board)
    await click(user, 'Desfazer')
    await waitFor(() => expect(server.get('d')!.body_md).not.toContain('tema: mapa'))
    expect(ids(server.get('d')!.body_md)).toBe('A B')
    expect(copies).toEqual([])
  }, 15000)

  it('renomear pelo título: Enter grava, erro mantém o que foi digitado', async () => {
    api.rename.mockReset().mockRejectedValueOnce(new Error('Já existe uma nota com esse nome.')).mockImplementation(async (id: string, title: string) => {
      server.set(id, { ...server.get(id)!, title, path: `${title}.md` })
      return { status: 'ok', note: server.get(id), undo_id: 5 }
    })
    const user = open()
    await canvas()
    const name = screen.getByRole('textbox', { name: 'Nome do desenho' }) as HTMLInputElement
    expect(name.value).toBe('Desenho')
    await user.clear(name)
    await user.type(name, 'Mapa{Enter}')
    expect(await screen.findByText('Já existe uma nota com esse nome.')).toBeTruthy()
    expect(name.value).toBe('Mapa')
    await user.type(name, '{Enter}')
    await waitFor(() => expect(screen.queryByText('Já existe uma nota com esse nome.')).toBeNull())
    expect(name.value).toBe('Mapa')
    expect(await screen.findByRole('button', { name: 'Desfazer' })).toBeTruthy()
  }, 15000)
})
