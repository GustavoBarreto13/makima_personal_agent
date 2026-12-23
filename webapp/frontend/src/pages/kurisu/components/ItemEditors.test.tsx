// @vitest-environment jsdom
// Editores da nota na página do item (seção e nota completa): conflito e recarga não apagam o que está sendo digitado.

import { EditorView } from '@codemirror/view'
import { MemoryRouter } from 'react-router-dom'
import { act, cleanup, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { mockLayoutApis, mockMatchMedia } from '../../../design/test-utils'
import { announceItemNote } from '../lib/itemNoteSync'

const api = vi.hoisted(() => new Proxy({} as Record<string, ReturnType<typeof vi.fn>>, { get: (t, k: string) => (t[k] ??= vi.fn()) }))
vi.mock('../kurisuApi', () => ({ kurisuApi: api }))
import { FullNoteEditor } from './FullNoteEditor'
import { SectionEditor } from './SectionEditor'

beforeAll(() => {
  mockMatchMedia(false); mockLayoutApis()
  Range.prototype.getClientRects = () => [] as unknown as DOMRectList
  Range.prototype.getBoundingClientRect = () => new DOMRect()
})
afterEach(() => { cleanup(); Object.keys(api).forEach((k) => api[k].mockReset()) })

const item = { agent: 'frieren', type: 'book', id: 'b1' }
const view = () => EditorView.findFromDOM(document.querySelector('.cm-editor') as HTMLElement)!
const text = () => view().state.doc.toString()
const type = (t: string) => act(() => { const v = view(); v.dispatch({ changes: { from: v.state.doc.length, insert: t }, userEvent: 'input.type' }) })
const later = <T,>() => { let go!: (v: T) => void; const p = new Promise<T>((r) => { go = r }); return { p, go } }
const note = (body: string, hash: string) => ({ id: 'n1', body_md: body, content_hash: hash })

describe('SectionEditor', () => {
  const start = async () => {
    api.itemText.mockResolvedValue({ note_id: 'n1', text: 'a', hash: 'h0' })
    render(<MemoryRouter><SectionEditor {...item} section="resenha" label="Resenha" /></MemoryRouter>)
    await waitFor(() => expect(text()).toBe('a'))
  }
  it('conflito: o que foi digitado durante o envio também vai para uma cópia', async () => {
    const first = later<object>()
    const lost = { status: 'conflict', text: 'servidor', hash: 'h5', note_id: 'n1', warnings: [] }
    api.putSection.mockReturnValueOnce(first.p).mockResolvedValue(lost)
    await start()
    type('b')
    await waitFor(() => expect(api.putSection).toHaveBeenCalledTimes(1), { timeout: 2000 })
    type('c')
    await act(async () => { first.go(lost) })
    await waitFor(() => expect(text()).toBe('servidor'))
    expect(api.putSection.mock.calls.map((c) => [c[3].text, c[3].base_hash])).toEqual([['ab', 'h0'], ['abc', 'h0']])
  })
  it('a outra tela gravou: a recarga não troca o que acabou de ser digitado', async () => {
    await start()
    type(' digitando')
    api.itemText.mockResolvedValue({ note_id: 'n1', text: 'outro', hash: 'h2' })
    await act(async () => { announceItemNote('frieren', 'book', 'b1', 'full') })
    expect(text()).toBe('a digitando')
  })
})

describe('FullNoteEditor', () => {
  const start = async () => {
    api.openItemNote.mockResolvedValue({ note: note('a', 'h0') })
    render(<MemoryRouter><FullNoteEditor {...item} /></MemoryRouter>)
    await waitFor(() => expect(text()).toBe('a'))
  }
  it('conflito: o que foi digitado durante o envio também vai para a cópia', async () => {
    const first = later<object>()
    api.saveText.mockReturnValueOnce(first.p).mockResolvedValue({ queued: false, data: { status: 'ok', note: note('abc', 'hc') } })
    await start()
    type('b')
    await waitFor(() => expect(api.saveText).toHaveBeenCalledTimes(1), { timeout: 2000 })
    type('c')
    await act(async () => { first.go({ queued: false, data: { status: 'conflict', copy: { id: 'copia' }, note: note('servidor', 'h5') } }) })
    await waitFor(() => expect(text()).toBe('servidor'))
    expect(api.saveText.mock.calls.map((c) => c.slice(0, 2))).toEqual([['n1', 'ab'], ['copia', 'abc']])
  })
  it('a seção gravou: o que for digitado enquanto a nota é relida continua na tela', async () => {
    await start()
    const read = later<object>()
    api.get.mockReturnValue(read.p)
    act(() => announceItemNote('frieren', 'book', 'b1', 'section'))
    type(' digitando')
    await act(async () => { read.go(note('outro', 'h2')) })
    expect(text()).toBe('a digitando')
  })
  it('propriedades quebradas não vão para o servidor', async () => {
    await start()
    act(() => { const v = view(); v.dispatch({ changes: { from: 0, to: 1, insert: '---\ntags: [\n---\na' } }) })
    expect(await screen.findByText('Não salvou', undefined, { timeout: 2000 })).toBeTruthy()
    // O editor do teste anterior ainda pode gravar o que o atraso segurava; o que não pode sair é o YAML quebrado.
    expect(api.saveText.mock.calls.filter((c) => c[1].includes('tags: ['))).toEqual([])
  })
})
