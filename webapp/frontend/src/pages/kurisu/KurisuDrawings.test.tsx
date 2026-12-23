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
import { fakeIndexedDB } from './cards/offline/fakeIdb'
import type { Note } from './types'

const api = vi.hoisted(() => new Proxy({} as Record<string, ReturnType<typeof vi.fn>>, { get: (t, k: string) => (t[k] ??= vi.fn()) }))
vi.mock('./kurisuApi', async () => ({ ...(await vi.importActual<object>('./kurisuApi')), kurisuApi: api }))

type Files = Record<string, { id: string; mimeType: string; dataURL: string; created: number }>
interface CanvasProps { initialData: { elements: DrawingElement[]; files: Files }; onChange: (e: DrawingElement[], s: Record<string, unknown>, f: Files) => void }
vi.mock('./components/ExcalidrawCanvas', () => ({
  default: function Fake({ initialData, onChange }: CanvasProps) {
    const elements = useRef([...initialData.elements])
    const files = useRef<Files>({ ...initialData.files })
    const [, redraw] = useState(0)
    const add = (e: DrawingElement) => { elements.current = [...elements.current, e]; onChange(elements.current, {}, files.current); redraw((n) => n + 1) }
    return (
      <div data-testid="canvas" data-ids={elements.current.map((e) => e.id).join(' ')}>
        {['A', 'B', 'C'].map((id) => <button key={id} onClick={() => add({ id, type: 'rectangle' })}>{`traço ${id}`}</button>)}
        <button onClick={() => { files.current = { foto: { id: 'foto', mimeType: 'image/png', dataURL: 'data:image/png;base64,AAAA', created: 1 } }; add({ id: 'img', type: 'image', fileId: 'foto' }) }}>colar imagem</button>
        <button onClick={() => { elements.current = elements.current.map((e) => (e.type === 'image' ? { ...e, isDeleted: true } : e)); onChange(elements.current, {}, files.current) }}>apagar imagem</button>
      </div>
    )
  },
}))
import { KurisuShell } from './KurisuShell'
import './shell.testkit'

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
  vi.stubGlobal('indexedDB', fakeIndexedDB())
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
afterEach(() => { cleanup(); __resetToasts(); localStorage.clear(); sessionStorage.clear(); vi.unstubAllGlobals() })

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

  it('arquivo do plugin sem `tipo: desenho` abre no canvas e, só de olhar, não é gravado', async () => {
    const body = drawing('P').replace('tipo: desenho\n', '')
    server.set('d', make('d', 'Desenho', body))
    const user = open()
    expect((await canvas()).dataset.ids).toBe('P')
    expect(document.querySelector('.kr-workspace .cm-editor')).toBeNull()
    await hidePage()
    await click(user, 'Fechar Desenho')
    await closed()
    expect(api.saveText).not.toHaveBeenCalled()
    expect(server.get('d')!.body_md).toBe(body)
    await click(user, 'Reabrir aba fechada')
    await click(user, 'traço A')
    await saved('P A')
    expect(server.get('d')!.body_md).not.toContain('tipo: desenho')
  }, 15000)

  it('o texto acima dos dados aparece, não é editável e continua no arquivo depois de desenhar', async () => {
    const body = buildDrawing(emptyDrawing(), '', '---\ntipo: desenho\n---\n# Desenho\n\n- [ ] medir a parede')
    server.set('d', make('d', 'Desenho', body))
    const user = open()
    await canvas()
    const text = await screen.findByRole('textbox', { name: 'Texto do desenho' })
    expect(text.textContent).toContain('medir a parede')
    expect(text.getAttribute('aria-readonly')).toBe('true')
    const task = text.querySelector('[role="checkbox"], input[type="checkbox"]')
    expect(task).toBeTruthy()
    // A caixa se apresenta como só de leitura, para a pessoa e para o leitor de tela.
    expect(task!.getAttribute('aria-disabled')).toBe('true')
    expect(task!.getAttribute('title')).toBe('Só leitura')
    await user.click(task!)
    expect(api.saveText).not.toHaveBeenCalled()
    await click(user, 'traço A')
    await saved('A')
    expect(server.get('d')!.body_md).toContain('# Desenho\n\n- [ ] medir a parede\n\n# Excalidraw Data')
  }, 15000)

  it('o Sumário lista os títulos do texto acima do desenho e leva até eles', async () => {
    server.set('d', make('d', 'Desenho', buildDrawing(emptyDrawing(), '', '---\ntipo: desenho\n---\n# Planta\n\ntexto\n\n## Parede\n\nmedidas')))
    const user = open()
    await canvas()
    await user.click(await screen.findByRole('tab', { name: 'Sumário' }))
    expect(await screen.findByRole('button', { name: 'Planta' })).toBeTruthy()
    await user.click(screen.getByRole('button', { name: 'Parede' }))
    expect(screen.getByRole('button', { name: 'Parede' }).getAttribute('aria-current')).toBe('location')
    expect(document.querySelector('.kr-drawing-text .nb-landing')?.textContent).toContain('Parede')
    expect(api.saveText).not.toHaveBeenCalled()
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

  describe('imagem que não subiu', () => {
    const png = { path: 'anexos/foto.png', mime: 'image/png' }
    const notice = () => screen.findByText(/imagem ainda não foi salva/)
    const paste = async () => {
      api.uploadAttachment.mockRejectedValue(new Error('500'))
      const user = open()
      await canvas()
      await click(user, 'colar imagem')
      await notice()
      return user
    }

    it('fechar depois da falha mantém a aba; quando o envio funciona, fechar grava a imagem', async () => {
      const user = await paste()
      await click(user, 'Fechar Desenho')
      await pause(100)
      expect((await canvas()).dataset.ids).toBe('img')
      expect(api.uploadAttachment).toHaveBeenCalledTimes(2)
      api.uploadAttachment.mockResolvedValue(png)
      await click(user, 'Fechar Desenho')
      await closed()
      expect(ids(server.get('d')!.body_md)).toBe('img')
      expect(embeddedFiles(server.get('d')!.body_md)).toEqual({ foto: 'anexos/foto.png' })
    }, 15000)

    it('Tentar de novo envia a mesma imagem e o aviso some', async () => {
      const user = await paste()
      api.uploadAttachment.mockResolvedValue(png)
      await click(user, 'Tentar de novo')
      await saved('img')
      expect(screen.queryByText(/imagem ainda não foi salva/)).toBeNull()
    }, 15000)

    it('a volta da internet reenvia sozinha', async () => {
      await paste()
      api.uploadAttachment.mockResolvedValue(png)
      act(() => { window.dispatchEvent(new Event('online')) })
      await saved('img')
    }, 15000)

    it('apagar a imagem do desenho libera a aba', async () => {
      const user = await paste()
      await click(user, 'apagar imagem')
      await waitFor(() => expect(screen.queryByText(/imagem ainda não foi salva/)).toBeNull())
      await click(user, 'Fechar Desenho')
      await closed()
      await click(user, 'Reabrir aba fechada')
      await pause(50)
      expect((await canvas()).dataset.ids).toBe('')
    }, 15000)

    it('trocar de aba e voltar mantém a imagem, e sair da página pede confirmação', async () => {
      const user = await paste()
      await user.click(await screen.findByRole('treeitem', { name: /Beta/ }))
      await closed()
      const leave = new Event('beforeunload', { cancelable: true })
      act(() => { window.dispatchEvent(leave) })
      expect(leave.defaultPrevented).toBe(true)
      await user.click(await screen.findByRole('tab', { name: /^Desenho/ }))
      expect((await canvas()).dataset.ids).toBe('img')
      await notice()
    }, 15000)

    it('recarregar a página traz a imagem de volta e a envia; depois de salva, ela não volta mais', async () => {
      await paste()
      await pause(500)
      cleanup()
      api.uploadAttachment.mockResolvedValue(png)
      const user = open()
      expect((await canvas()).dataset.ids).toBe('img')
      await saved('img')
      await click(user, 'traço A')
      await saved('img A')
      await click(user, 'apagar imagem')
      await saved('A')
      cleanup()
      open()
      expect((await canvas()).dataset.ids).toBe('A')
    }, 15000)

    it('conflito com a imagem subindo e o envio falha: ela volta no desenho ao recarregar', async () => {
      let fail!: () => void
      api.uploadAttachment.mockImplementation(() => new Promise((_r, reject) => { fail = () => reject(new Error('500')) }))
      const user = open()
      await canvas()
      server.set('d', make('d', 'Desenho', drawing('R')))
      await click(user, 'colar imagem')
      await click(user, 'traço A')
      await hidePage()
      await waitFor(async () => expect((await canvas()).dataset.ids).toBe('R'))
      await act(async () => { fail() })
      await pause(100)
      cleanup()
      api.uploadAttachment.mockResolvedValue(png)
      open()
      expect((await canvas()).dataset.ids).toBe('R img')
      await saved('R img')
      expect(copies.map(ids)).toEqual(['A'])
    }, 15000)
  })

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
