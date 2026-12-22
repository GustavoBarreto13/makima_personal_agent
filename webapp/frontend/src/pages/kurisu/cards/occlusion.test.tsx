// @vitest-environment jsdom
// Oclusão de imagem (spec 089, T032): desenhar, agrupar, salvar, 409 e Desfazer; e as máscaras no estudo.
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeAll, beforeEach, expect, it, vi } from 'vitest'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import { ToastHost } from '../../../design'
import { __resetToasts } from '../../../design/headless/toast'
import { mockLayoutApis, mockMatchMedia } from '../../../design/test-utils'
import { ApiError } from '../../../lib/api'
import { cardsApi, type Item, type Note, type NoteType } from './api/cardsApi'
import { template } from './media'
import NoteEditorScreen from './NoteEditorScreen'
import { __resetOcclusion } from './occlusionDrafts'
import { __resetUndo, undo } from './undo'
import { __resetUploads } from './uploads'

const basic: NoteType = { id: 1, name: 'Básico', kind: 'standard', lang: null, css: '', sort_field_idx: 0, fields: [{ name: 'Frente' }],
  templates: [{ ord: 0, name: 'Card 1', qfmt: '{{Frente}}', afmt: '{{Frente}}' }] }
const ioType: NoteType = { ...basic, id: 5, name: 'Image Occlusion (Kurisu)', kind: 'image_occlusion',
  fields: ['Occlusion', 'Image', 'Header', 'Back Extra', 'Comments'].map(name => ({ name })),
  templates: [{ ord: 0, name: 'IO', qfmt: '<div hidden>{{cloze:Occlusion}}</div>{{Image}}', afmt: '{{FrontSide}}{{Back Extra}}' }] }
const mask = (ord: number, left: number) => ({ shape: 'rect' as const, ord, left, top: 0.1, width: 0.1, height: 0.1, extra: {} })
const note: Note = { id: 11, notetype_id: 5, tags: [], kurisu_notes: null, version: 'v1', cards: [{ id: 7, deck_id: 1, template_ord: 0 }, { id: 8, deck_id: 1, template_ord: 1 }],
  fields: { Occlusion: '{{c1::image-occlusion:rect:left=.1}}<br>', Image: '<img src="mapa.png">', Header: 'Mapa', 'Back Extra': '', Comments: '' },
  occlusion: { mode: 'hide_all', image: 'mapa.png', field: 'Occlusion', image_field: 'Image', masks: [mask(1, 0.1), mask(2, 0.5)] } }

let server: Note
let api: Record<'create' | 'update' | 'undo' | 'upload', ReturnType<typeof vi.fn>>
/** O servidor numera as máscaras que chegam sem número. */
const number = (o: { mode: 'hide_all' | 'hide_one'; image?: string; masks: { ord?: number }[] }) => {
  let last = Math.max(4, ...o.masks.map(m => m.ord ?? 0)) // 3 e 4 são de cards apagados
  server = { ...server, version: server.version + '+', occlusion: { ...server.occlusion!, mode: o.mode, image: o.image ?? server.occlusion!.image, masks: o.masks.map(m => ({ extra: {}, ...m, ord: m.ord ?? ++last })) as never } }
  server.cards = [...new Set(server.occlusion!.masks.map(m => m.ord!))].map(ord => ({ id: 100 + ord, deck_id: 1, template_ord: ord - 1 }))
}
beforeAll(() => { mockLayoutApis(); mockMatchMedia(false) })
beforeEach(() => {
  server = structuredClone(note)
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue({ left: 0, top: 0, width: 400, height: 400, right: 400, bottom: 400, x: 0, y: 0, toJSON: () => '' })
  vi.spyOn(cardsApi, 'decks').mockResolvedValue({ decks: [{ id: 1, name: 'Geografia', card_count: 1, new_count: 1, learning_count: 0, review_due_count: 0 }] })
  vi.spyOn(cardsApi, 'notetypes').mockResolvedValue({ notetypes: [basic, ioType] })
  vi.spyOn(cardsApi, 'note').mockImplementation(async () => ({ note: structuredClone(server) }))
  vi.spyOn(cardsApi, 'media').mockImplementation(async () => new Blob(['x'], { type: 'image/png' }))
  let revision = 50
  api = {
    create: vi.spyOn(cardsApi, 'createNote').mockImplementation(async body => { server = { ...server, id: 12, fields: body.fields, tags: body.tags }; number((body as never as { occlusion: Parameters<typeof number>[0] }).occlusion); return { duplicate: false, note: structuredClone(server), revision_id: revision++ } }),
    update: vi.spyOn(cardsApi, 'updateNote').mockImplementation(async (_id, body) => {
      if (body.base_version !== server.version) throw new ApiError('A nota mudou em outro lugar.', 409)
      server = { ...server, fields: { ...server.fields, ...body.fields } }
      if (body.occlusion) number(body.occlusion)
      return { duplicate: false, note: structuredClone(server), revision_id: revision++ }
    }),
    undo: vi.spyOn(cardsApi, 'undoNote').mockResolvedValue({ note: null }),
    upload: vi.spyOn(cardsApi, 'upload').mockResolvedValue({ media: { filename: 'mapa.png', kind: 'image' } }),
  } as never
})
const forget = () => { cleanup(); __resetToasts(); __resetUndo(); __resetUploads(); __resetOcclusion() }
afterEach(() => { forget(); vi.restoreAllMocks(); sessionStorage.clear(); localStorage.clear() })

function Where() { const l = useLocation(); return <output data-testid="url">{l.pathname + l.search}</output> }
const url = () => screen.getByTestId('url').textContent
const open = (path: string) => render(<MemoryRouter initialEntries={[path]}><ToastHost /><Where /><Routes>
  <Route path="/kurisu/cards" element={<p>Baralhos</p>} />
  <Route path="/kurisu/cards/novo" element={<NoteEditorScreen />} />
  <Route path="/kurisu/cards/nota/11" element={<NoteEditorScreen noteId={11} />} />
</Routes></MemoryRouter>)
const canvas = () => screen.findByRole('group', { name: 'Imagem com máscaras' })
const masks = () => screen.queryAllByRole('button', { name: /^Máscara \d/ })
const press = (name: string | RegExp) => fireEvent.click(screen.getByRole('button', { name }))
async function drag(el: Element, from: [number, number], to: [number, number], end = 'pointerUp' as 'pointerUp' | 'pointerCancel') {
  const at = ([clientX, clientY]: [number, number]) => ({ clientX, clientY, pointerId: 1, isPrimary: true, button: 0 })
  fireEvent.pointerDown(el, at(from)); fireEvent.pointerMove(el, at(to)); fireEvent[end](el, at(to))
}
const undoTop = () => fireEvent.click(screen.getAllByRole('button', { name: /^Desfazer/ }).find(b => !b.title)!)
async function start() {
  open('/kurisu/cards/novo')
  fireEvent.change(await screen.findByLabelText('Tipo de nota'), { target: { value: 'occlusion' } })
  fireEvent.change(await screen.findByLabelText('Arquivo de imagem'), { target: { files: [new File(['x'], 'mapa.png', { type: 'image/png' })] } })
  return canvas()
}

it('cria: escolhe a imagem, desenha retângulo e elipse, e o Desfazer da criação devolve o desenho', async () => {
  const area = await start()
  expect(url()).toBe('/kurisu/cards/novo?tipo=oclusao')
  await drag(area, [40, 40], [80, 120])
  press('Elipse')
  await drag(area, [200, 200], [280, 240])
  expect(masks()).toHaveLength(2)
  press('Salvar 2 cards')
  await screen.findByText('2 cards criados.')
  expect(api.create.mock.calls[0][0]).toMatchObject({ deck_id: 1, occlusion: { mode: 'hide_all', image: 'mapa.png', masks: [
    { shape: 'rect', left: 0.1, top: 0.1, width: 0.1, height: 0.2 }, { shape: 'ellipse', left: 0.5, top: 0.5, rx: 0.1, ry: 0.05 }] } })
  expect(api.create.mock.calls[0][0]).not.toHaveProperty('notetype_id')
  expect(screen.queryByRole('group', { name: 'Imagem com máscaras' })).toBeNull()
  await act(() => undo())
  await canvas()
  expect(masks()).toHaveLength(2)
})

it('toque sem arrastar não cria máscara; gesto interrompido também não', async () => {
  const area = await start()
  await drag(area, [40, 40], [42, 41])
  await drag(area, [40, 40], [200, 200], 'pointerCancel')
  expect(masks()).toHaveLength(0)
})

it('sem arrastar: o botão cria no centro, setas movem, Shift+setas ajustam, Delete apaga, e tudo tem Desfazer', async () => {
  await start()
  press('Adicionar máscara no centro')
  const [one] = masks()
  expect(one.style.left).toBe('40%')
  fireEvent.keyDown(one, { key: 'ArrowRight' }); fireEvent.keyDown(one, { key: 'ArrowRight' }); fireEvent.keyUp(one, { key: 'ArrowRight' })
  expect(masks()[0].style.left).toBe('42%')
  fireEvent.keyDown(one, { key: 'ArrowDown', shiftKey: true }); fireEvent.keyUp(one, { key: 'ArrowDown' })
  expect(masks()[0].style.height).toBe('21%')
  fireEvent.keyDown(masks()[0], { key: 'Delete' })
  expect(masks()).toHaveLength(0)
  undoTop(); await waitFor(() => expect(masks()).toHaveLength(1))
  undoTop(); await waitFor(() => expect(masks()[0].style.height).toBe('20%'))
  undoTop(); await waitFor(() => expect(masks()[0].style.left).toBe('40%'))
  undoTop(); await waitFor(() => expect(masks()).toHaveLength(0))
})

it('agrupa duas em um card só e separa de novo; trocar o modo e agrupar têm Desfazer', async () => {
  open('/kurisu/cards/nota/11')
  await canvas()
  masks().forEach(m => fireEvent.click(m))
  press('Agrupar')
  expect(masks().map(m => m.textContent)).toEqual(['1', '1'])
  press('Só a perguntada')
  press('Salvar')
  await screen.findByText('Baralhos').catch(() => {})
  await waitFor(() => expect(api.update).toHaveBeenCalledTimes(1))
  expect(api.update.mock.calls[0][1]).toMatchObject({ base_version: 'v1', occlusion: { mode: 'hide_one', masks: [{ ord: 1 }, { ord: 1 }] } })
  expect(api.update.mock.calls[0][1].occlusion).not.toHaveProperty('image')
  expect(api.update.mock.calls[0][1]).not.toHaveProperty('fields')
})
it('Desfazer do agrupamento e do modo', async () => {
  open('/kurisu/cards/nota/11')
  await canvas()
  masks().forEach(m => fireEvent.click(m))
  press('Agrupar'); press('Só a perguntada')
  undoTop(); await waitFor(() => expect(screen.getByRole('button', { name: 'Todas' }).getAttribute('aria-pressed')).toBe('true'))
  undoTop(); await waitFor(() => expect(masks().map(m => m.textContent)).toEqual(['1', '2']))
  expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Salvar' }).disabled).toBe(true)
})

it('grupo só de máscaras novas em nota existente: grava em dois passos e desfaz os dois', async () => {
  open('/kurisu/cards/nota/11')
  const area = await canvas()
  await drag(area, [300, 300], [340, 340])
  await drag(area, [200, 300], [240, 340])
  fireEvent.click(masks()[2]) // a última desenhada já está selecionada
  press('Agrupar'); press('Salvar')
  await screen.findByText('Nota atualizada.')
  expect(api.update).toHaveBeenCalledTimes(2)
  expect(api.update.mock.calls[1][1].occlusion.masks.map((m: { ord: number }) => m.ord)).toEqual([1, 2, 5, 5])
  await act(() => undo())
  expect(api.undo.mock.calls.map(c => c[0])).toEqual([51, 50])
})

it('409: o aviso fica junto do Salvar, o desenho continua e recarregar junta as duas versões', async () => {
  open('/kurisu/cards/nota/11')
  const area = await canvas()
  await drag(area, [300, 300], [340, 340])
  number({ mode: 'hide_all', masks: [mask(1, 0.1), mask(2, 0.7)] })
  press('Salvar')
  const alert = await screen.findByRole('alert')
  expect(alert.closest('.kc-save')).toBeTruthy()
  expect(masks()).toHaveLength(3)
  expect(screen.getByRole('button', { name: /^Apagar nota/ }).closest('.kc-save')).toBeNull() // na barra fixa ele quebraria sozinho
  press('Recarregar nota')
  await waitFor(() => expect(masks()[1].style.left).toBe('70%'))
  expect(masks()).toHaveLength(3)
  press('Salvar')
  await screen.findByText('Nota atualizada.')
  expect(server.occlusion!.masks).toHaveLength(3)
})

it('rede caiu: repete o mesmo pedido, sem card em dobro, mesmo depois de recarregar a página', async () => {
  const area = await start()
  await drag(area, [40, 40], [80, 120])
  const real = api.create.getMockImplementation() as (body: never) => Promise<unknown>
  api.create.mockImplementationOnce(async (body: never) => { await real(body); throw new TypeError('rede') })
  press('Salvar card')
  expect((await screen.findByRole('alert')).textContent).toMatch(/continua aqui/)
  forget(); open('/kurisu/cards/novo?tipo=oclusao')
  await canvas()
  press('Salvar card')
  await screen.findByText('Card criado.')
  expect(api.create.mock.calls[1]).toEqual(api.create.mock.calls[0])
  expect(api.update).not.toHaveBeenCalled()
})

it('a imagem que não foi enviada fica guardada para tentar de novo', async () => {
  api.upload.mockRejectedValueOnce(new TypeError('rede'))
  open('/kurisu/cards/novo?tipo=oclusao')
  fireEvent.change(await screen.findByLabelText('Arquivo de imagem'), { target: { files: [new File(['x'], 'mapa.png', { type: 'image/png' })] } })
  expect((await screen.findByRole('alert')).textContent).toMatch(/continua aqui/)
  press('Tentar de novo')
  await canvas()
  expect(api.upload).toHaveBeenCalledTimes(2)
})

it('limpar e desfazer devolvem imagem, máscaras e textos', async () => {
  const area = await start()
  await drag(area, [40, 40], [80, 120])
  fireEvent.change(screen.getByLabelText('Cabeçalho'), { target: { value: 'Rios' } })
  press('Limpar')
  expect(masks()).toHaveLength(0)
  await act(() => undo())
  await canvas()
  expect(masks()).toHaveLength(1)
  expect(screen.getByLabelText<HTMLTextAreaElement>('Cabeçalho').value).toBe('Rios')
})

it('no estudo, a máscara é desenhada na frente e revelada no verso, sem o código dela', () => {
  const item = { template_ord: 1, fields: note.fields, notetype: { ...ioType, ...ioType.templates[0] }, occlusion: note.occlusion } as unknown as Item
  const card = template(item)
  expect(card.htmlFront).toContain('data-mask="asked"')
  expect(card.htmlBack).toContain('data-mask="answer"')
  expect(card.htmlFront + card.htmlBack).not.toContain('image-occlusion:')
  expect(card.images).toEqual(['mapa.png'])
})

it('rótulo longo cabe na imagem, e girado segue a imagem sem limite próprio', async () => {
  const label = (text: string, extra = {}) => ({ shape: 'text' as const, left: 0.6, top: 0.1, text, extra })
  server.occlusion!.masks.push(label('Um rótulo bem comprido') as never, label('Girado', { angle: 90 }) as never)
  open('/kurisu/cards/nota/11')
  await canvas()
  expect(screen.getByRole('button', { name: 'Rótulo: Um rótulo bem comprido' }).style.maxWidth).toBe('40%')
  expect(screen.getByRole('button', { name: 'Rótulo: Girado' }).style.maxWidth).toBe('')
})

it('409: leva a tela até o aviso, que não fica preso por cima das ações', async () => {
  const seen = vi.spyOn(Element.prototype, 'scrollIntoView')
  open('/kurisu/cards/nota/11')
  await drag(await canvas(), [300, 300], [340, 340])
  number({ mode: 'hide_all', masks: [mask(1, 0.1)] })
  seen.mockClear()
  press('Salvar')
  const alert = await screen.findByRole('alert')
  // A rolagem acontece logo depois de o aviso aparecer, em um efeito do React.
  await waitFor(() => expect(seen.mock.contexts).toContain(alert))
})
