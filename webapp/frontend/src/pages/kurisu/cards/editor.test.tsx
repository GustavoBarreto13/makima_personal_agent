// @vitest-environment jsdom
// Editor de notas (spec 089, T031): criar, editar, apagar, pino, duplicata, rascunho e Desfazer.
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeAll, beforeEach, expect, it, vi } from 'vitest'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import { ToastHost } from '../../../design'
import { __resetToasts } from '../../../design/headless/toast'
import { mockLayoutApis, mockMatchMedia } from '../../../design/test-utils'
import { ApiError } from '../../../lib/api'
import { cardsApi, type NewNote, type Note, type NoteChanges, type NoteType, type Queue } from './api/cardsApi'
import DecksScreen from './DecksScreen'
import NoteEditorScreen from './NoteEditorScreen'
import { __resetUndo } from './undo'
import ReviewScreen from './ReviewScreen'

const field = (name: string, sticky = false) => ({ name, sticky })
const basic: NoteType = { id: 1, name: 'Básico', kind: 'standard', lang: null, css: '', sort_field_idx: 0, fields: [field('Frente'), field('Verso')],
  templates: [{ ord: 0, name: 'Card 1', qfmt: '{{Frente}}', afmt: '{{Frente}}<hr>{{Verso}}' }] }
const cloze: NoteType = { ...basic, id: 2, name: 'Cloze', kind: 'cloze', fields: [field('Texto')],
  templates: [{ ord: 0, name: 'Cloze', qfmt: '{{cloze:Texto}}', afmt: '{{cloze:Texto}}' }] }
const deck = (id: number, name: string) => ({ id, name, card_count: 1, new_count: 1, learning_count: 0, review_due_count: 0 })
const note: Note = { id: 11, notetype_id: 1, fields: { Frente: 'casa', Verso: 'house' }, tags: ['N5'], kurisu_notes: '', version: 'v1', cards: [{ id: 7, deck_id: 1, template_ord: 0 }] }
const offline = () => new TypeError('rede')

/** Servidor de mentira com as regras do contrato: versão da nota, 409 e repetição por client_op_id. */
function fakeServer() {
  let current: Note | null = structuredClone(note)
  let version = 1
  let created = 10
  let creations = 49
  let updates = 59
  const done = new Map<string, { body: string; revision_id: number }>()
  const repeated = (op: string, body: string) => {
    const old = done.get(op)
    if (old && old.body !== body) throw new ApiError('Esse client_op_id já foi usado em outro pedido.', 409)
    return old && { duplicate: true, note: structuredClone(current), revision_id: old.revision_id }
  }
  const change = (body: Partial<NoteChanges>) => {
    current = { ...current!, version: 'v' + ++version, fields: { ...current!.fields, ...body.fields }, tags: body.tags ?? current!.tags,
      cards: current!.cards.map(c => ({ ...c, deck_id: body.deck_id ?? c.deck_id })) }
  }
  return {
    change, // edição feita em outro aparelho
    get note() { return current },
    create: async ({ client_op_id, ...body }: NewNote) => {
      const old = repeated(client_op_id, JSON.stringify(body))
      if (old) return old
      current = { ...structuredClone(note), id: ++created, version: 'v' + ++version, notetype_id: body.notetype_id, fields: body.fields, tags: body.tags,
        cards: [{ id: 7, deck_id: body.deck_id, template_ord: 0 }] }
      done.set(client_op_id, { body: JSON.stringify(body), revision_id: ++creations })
      return { duplicate: false, note: structuredClone(current), revision_id: creations }
    },
    update: async (_id: number, { client_op_id, base_version, ...body }: NoteChanges) => {
      const old = repeated(client_op_id, JSON.stringify(body))
      if (old) return old
      if (base_version !== current!.version) throw new ApiError('A nota mudou em outro lugar. Recarregue antes de salvar.', 409)
      change(body)
      done.set(client_op_id, { body: JSON.stringify(body), revision_id: ++updates })
      return { duplicate: false, note: structuredClone(current), revision_id: updates }
    },
  }
}
const uuid = expect.stringMatching(/^[0-9a-f-]{36}$/)
let server: ReturnType<typeof fakeServer>
/** O servidor grava, mas a resposta se perde no caminho. */
const loseAnswer = (call: ReturnType<typeof vi.fn>, real: (...args: never[]) => Promise<unknown>) =>
  call.mockImplementationOnce(async (...args: never[]) => { await real(...args); throw offline() })
/** Recarrega a página: some tudo que está na memória; o sessionStorage fica. */
function reloadPage(...paths: string[]) { cleanup(); __resetToasts(); __resetUndo(); return open(...paths) }

let api: Record<'create' | 'update' | 'remove' | 'undo' | 'sticky' | 'duplicates' | 'note', ReturnType<typeof vi.fn>>
beforeAll(() => { mockLayoutApis(); mockMatchMedia(false) })
beforeEach(() => {
  vi.spyOn(cardsApi, 'decks').mockResolvedValue({ decks: [deck(1, 'Japonês'), deck(2, 'Inglês')] })
  vi.spyOn(cardsApi, 'recovery').mockResolvedValue({ has_backlog: false, options: [] })
  vi.spyOn(cardsApi, 'notetypes').mockResolvedValue({ notetypes: [structuredClone(basic), structuredClone(cloze)] })
  server = fakeServer()
  api = {
    create: vi.spyOn(cardsApi, 'createNote').mockImplementation(body => server.create(body as NewNote)),
    update: vi.spyOn(cardsApi, 'updateNote').mockImplementation(server.update),
    remove: vi.spyOn(cardsApi, 'deleteNote').mockResolvedValue({ duplicate: false, note_id: 11, cards: 1, revision_id: 70 }),
    undo: vi.spyOn(cardsApi, 'undoNote').mockResolvedValue({ note: null }),
    sticky: vi.spyOn(cardsApi, 'stickyField').mockImplementation(async (_id, _field, sticky) => ({ duplicate: false, previous: !sticky })),
    duplicates: vi.spyOn(cardsApi, 'duplicates').mockResolvedValue({ duplicates: [] }),
    note: vi.spyOn(cardsApi, 'note').mockImplementation(async () => ({ note: structuredClone(server.note!) })),
  } as unknown as typeof api
})
afterEach(() => { cleanup(); vi.restoreAllMocks(); sessionStorage.clear(); localStorage.clear(); __resetToasts(); __resetUndo() })

function Where() { const l = useLocation(); return <output data-testid="url">{l.pathname + l.search}</output> }
const url = () => screen.getByTestId('url').textContent
function open(...paths: string[]) {
  return render(<MemoryRouter initialEntries={paths} initialIndex={paths.length - 1}><ToastHost /><Where /><Routes>
    <Route path="/kurisu/cards" element={<DecksScreen />} />
    <Route path="/kurisu/cards/novo" element={<NoteEditorScreen />} />
    <Route path="/kurisu/cards/nota/11" element={<NoteEditorScreen noteId={11} />} />
    <Route path="/kurisu/cards/revisar" element={<ReviewScreen mode="normal" />} />
  </Routes></MemoryRouter>)
}
const box = (name: string) => screen.findByLabelText<HTMLTextAreaElement>(name)
const type = async (name: string, value: string) => fireEvent.change(await box(name), { target: { value } })
const save = (name = 'Salvar card') => fireEvent.click(screen.getByRole('button', { name }))
const undoToast = () => waitFor(() => { const b = document.querySelector('.ds-toast button[title^=Desfazer]'); expect(b).toBeTruthy(); return b as HTMLButtonElement })
/** O botão do topo da tela; o do aviso tem title. */
const undoButton = () => screen.getAllByRole<HTMLButtonElement>('button', { name: /^Desfazer/ }).find(b => !b.title)!

it('cria com um toque: envia client_op_id, limpa o texto e oferece Desfazer que devolve o que foi digitado', async () => {
  open('/kurisu/cards/novo')
  await type('Frente', 'gato')
  await type('Verso', 'cat\ncats')
  save()
  await screen.findByText('Card criado.')
  expect(api.create).toHaveBeenCalledWith({ notetype_id: 1, deck_id: 1, fields: { Frente: 'gato', Verso: 'cat<br>cats' }, tags: [], client_op_id: uuid })
  expect((await box('Frente')).value).toBe('')
  fireEvent.click(await undoToast())
  await screen.findByText('Desfeito.')
  expect(api.undo).toHaveBeenCalledWith(50)
  expect((await box('Frente')).value).toBe('gato')
})

it('trava enquanto salva: dois toques gravam uma nota só', async () => {
  let done = (_: unknown) => {}
  api.create.mockReturnValue(new Promise(r => { done = r }))
  open('/kurisu/cards/novo')
  await type('Frente', 'gato')
  save()
  expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Salvando…' }).disabled).toBe(true)
  expect((await box('Frente')).readOnly).toBe(true)
  fireEvent.keyDown(document, { key: 'Enter', ctrlKey: true })
  await act(async () => done({ note, revision_id: 50 }))
  expect(api.create).toHaveBeenCalledTimes(1)
})

it('rede caiu: o texto fica e a nova tentativa repete o mesmo pedido', async () => {
  api.create.mockRejectedValueOnce(offline())
  open('/kurisu/cards/novo')
  await type('Frente', 'gato')
  save()
  expect((await screen.findByRole('alert')).textContent).toMatch(/Seu texto continua aqui/)
  expect((await box('Frente')).value).toBe('gato')
  save()
  await screen.findByText('Card criado.')
  expect(api.create.mock.calls[1]).toEqual(api.create.mock.calls[0])
})

it('rede caiu e o texto mudou: confirma o primeiro pedido e grava a diferença, sem nota em dobro', async () => {
  loseAnswer(api.create, server.create)
  open('/kurisu/cards/novo')
  await type('Frente', 'gato')
  save()
  await screen.findByRole('alert')
  await type('Frente', 'gata')
  save()
  await screen.findByText('Card criado.')
  expect(api.create.mock.calls[1]).toEqual(api.create.mock.calls[0])
  expect(api.update).toHaveBeenCalledWith(11, { fields: { Frente: 'gata' }, base_version: 'v2', client_op_id: uuid })
  fireEvent.click(await undoToast())
  await screen.findByText('Desfeito.')
  expect(api.undo.mock.calls).toEqual([[60], [50]])
})

it('erro ao salvar o segundo card não tira o Desfazer do primeiro', async () => {
  api.create.mockImplementationOnce(server.create).mockRejectedValue(new ApiError('Baralho não encontrado.', 404))
  open('/kurisu/cards/novo')
  await type('Frente', 'um')
  save()
  await screen.findByText('Card criado.')
  await type('Frente', 'dois')
  save()
  expect((await screen.findByRole('alert')).textContent).toContain('Baralho não encontrado.')
  fireEvent.click(undoButton())
  await waitFor(() => expect(api.undo).toHaveBeenCalledWith(50))
  await screen.findByText('Desfeito.')
  expect((await box('Frente')).value).toBe('dois')
})

it('409 ao desfazer avisa sem culpa e mantém o Desfazer da ação anterior; queda de rede deixa repetir', async () => {
  open('/kurisu/cards/novo')
  for (const text of ['um', 'dois']) {
    await type('Frente', text)
    save()
    await waitFor(async () => expect((await box('Frente')).value).toBe(''))
  }
  const undo = undoButton
  api.undo.mockRejectedValueOnce(new ApiError('A nota mudou depois dessa ação; não é seguro desfazer.', 409))
  fireEvent.click(undo())
  await screen.findByText(/não é seguro desfazer/)
  await waitFor(() => expect(undo().disabled).toBe(false))
  api.undo.mockRejectedValueOnce(offline())
  fireEvent.click(undo())
  await screen.findByText(/Não foi possível desfazer/)
  await waitFor(() => expect(undo().disabled).toBe(false))
  fireEvent.click(undo())
  await screen.findByText('Desfeito.')
  expect(api.undo.mock.calls).toEqual([[51], [50], [50]])
})

it('frente vazia explica o que falta sem chamar o servidor', async () => {
  open('/kurisu/cards/novo')
  await type('Verso', 'cat')
  save()
  expect((await screen.findByRole('alert')).textContent).toMatch(/Frente/)
  expect(api.create).not.toHaveBeenCalled()
})

it('o pino mantém o texto no próximo card e tem Desfazer', async () => {
  open('/kurisu/cards/novo')
  await type('Verso', 'fixo')
  const pin = () => screen.getByRole('button', { name: 'Fixar Verso' })
  fireEvent.click(pin())
  await waitFor(() => expect(pin().getAttribute('aria-pressed')).toBe('true'))
  expect(api.sticky).toHaveBeenCalledWith(1, 'Verso', true, uuid)
  await type('Frente', 'a')
  save()
  await screen.findByText('Card criado.')
  expect((await box('Verso')).value).toBe('fixo')
  expect((await box('Frente')).value).toBe('')
  // Do mais novo ao mais antigo: primeiro o card, depois o pino.
  fireEvent.click(undoButton())
  await screen.findByText('Desfeito.')
  fireEvent.click(undoButton())
  await waitFor(() => expect(api.sticky).toHaveBeenLastCalledWith(1, 'Verso', false, uuid))
  await waitFor(() => expect(pin().getAttribute('aria-pressed')).toBe('false'))
})

it('Ctrl+Shift+C e o botão criam a lacuna no texto selecionado', async () => {
  open('/kurisu/cards/novo')
  fireEvent.change(await screen.findByLabelText('Tipo de nota'), { target: { value: '2' } })
  await type('Texto', 'Tóquio é a capital')
  const area = await box('Texto')
  area.focus()
  area.setSelectionRange(0, 6)
  fireEvent.keyDown(area, { key: 'C', ctrlKey: true, shiftKey: true })
  expect(area.value).toBe('{{c1::Tóquio}} é a capital')
  area.setSelectionRange(19, 26)
  fireEvent.click(screen.getByRole('button', { name: /Criar lacuna/ }))
  expect(area.value).toBe('{{c1::Tóquio}} é a {{c2::capital}}')
})

it('avisa da nota parecida sem bloquear o salvar', async () => {
  api.duplicates.mockResolvedValue({ duplicates: [{ note_id: 11, sort_field: 'casa', deck_ids: [1], deck_names: ['Japonês'] }] })
  open('/kurisu/cards/novo')
  await type('Frente', 'casa')
  await screen.findByText(/Já existe uma nota assim em Japonês/, {}, { timeout: 2000 })
  save()
  await screen.findByText('Card criado.')
  await type('Frente', 'casa')
  fireEvent.click(await screen.findByRole('button', { name: 'Abrir a existente' }, { timeout: 2000 }))
  await waitFor(() => expect(url()).toBe('/kurisu/cards/nota/11'))
})

it('na edição só avisa de duplicata se o campo principal mudou', async () => {
  open('/kurisu/cards/nota/11')
  await box('Frente')
  await new Promise(r => setTimeout(r, 700))
  expect(api.duplicates).not.toHaveBeenCalled()
  await type('Frente', 'lar')
  await waitFor(() => expect(api.duplicates).toHaveBeenCalledWith({ notetype_id: 1, fields: { Frente: 'lar' }, exclude_note_id: 11 }), { timeout: 2000 })
})

it('sair com texto digitado não perde nada: o rascunho volta', async () => {
  open('/kurisu/cards/novo')
  await type('Frente', 'pela metade')
  cleanup()
  open('/kurisu/cards/novo')
  expect((await box('Frente')).value).toBe('pela metade')
  fireEvent.click(screen.getByRole('button', { name: 'Limpar' }))
  expect((await box('Frente')).value).toBe('')
  fireEvent.click(await undoToast())
  await waitFor(async () => expect((await box('Frente')).value).toBe('pela metade'))
})

it('editar envia só o que mudou, volta à tela anterior e pode ser desfeito', async () => {
  open('/kurisu/cards', '/kurisu/cards/nota/11')
  await type('Verso', 'home')
  fireEvent.change(screen.getByLabelText('Baralho'), { target: { value: '2' } })
  save('Salvar')
  await screen.findByText('Nota atualizada.')
  expect(api.update).toHaveBeenCalledWith(11, { fields: { Verso: 'home' }, deck_id: 2, base_version: 'v1', client_op_id: uuid })
  await waitFor(() => expect(url()).toBe('/kurisu/cards'))
  fireEvent.click(await undoToast())
  await waitFor(() => expect(api.undo).toHaveBeenCalledWith(60))
})

it('edição sem resposta: reenvia o corpo idêntico e o Desfazer usa a revisão original', async () => {
  loseAnswer(api.update, server.update)
  open('/kurisu/cards', '/kurisu/cards/nota/11')
  await type('Verso', 'home')
  save('Salvar')
  await screen.findByRole('alert')
  save('Salvar')
  await screen.findByText('Nota atualizada.')
  expect(api.update.mock.calls[1]).toEqual(api.update.mock.calls[0])
  expect(api.update).toHaveBeenCalledTimes(2)
  fireEvent.click(await undoToast())
  await waitFor(() => expect(api.undo.mock.calls).toEqual([[60]]))
})

it('edição sem resposta e texto novo: confirma a primeira, grava só a diferença e desfaz as duas', async () => {
  loseAnswer(api.update, server.update)
  open('/kurisu/cards', '/kurisu/cards/nota/11')
  await type('Verso', 'home')
  save('Salvar')
  await screen.findByRole('alert')
  await type('Verso', 'house') // voltou ao original, mas o servidor já tem "home"
  save('Salvar')
  await screen.findByText('Nota atualizada.')
  expect(server.note!.fields.Verso).toBe('house')
  expect(api.update.mock.calls[2][1]).toEqual({ fields: { Verso: 'house' }, base_version: 'v2', client_op_id: uuid })
  expect(api.update.mock.calls[2][1].client_op_id).not.toBe(api.update.mock.calls[0][1].client_op_id)
  fireEvent.click(await undoToast())
  await waitFor(() => expect(api.undo.mock.calls).toEqual([[61], [60]]))
})

it('edição sem resposta e mudança em outro aparelho: o texto novo não passa por cima', async () => {
  loseAnswer(api.update, server.update)
  open('/kurisu/cards', '/kurisu/cards/nota/11')
  await type('Verso', 'home')
  save('Salvar')
  await screen.findByRole('alert')
  server.change({ fields: { Verso: 'lar' } })
  await type('Verso', 'home sweet home')
  save('Salvar')
  await screen.findByRole('button', { name: 'Recarregar nota' })
  expect(server.note!.fields.Verso).toBe('lar')
  expect((await box('Verso')).value).toBe('home sweet home')
})

it('409 ao salvar avisa sem culpa, mantém o texto, e recarregar junta as duas versões', async () => {
  open('/kurisu/cards', '/kurisu/cards/nota/11')
  await type('Verso', 'home')
  server.change({ fields: { Frente: 'casa (lar)' } })
  save('Salvar')
  const alert = await screen.findByRole('alert')
  expect(alert.textContent).toMatch(/mudou em outro lugar.*Seu texto continua aqui/)
  expect((await box('Verso')).value).toBe('home')
  expect(server.note!.fields.Verso).toBe('house')
  fireEvent.click(screen.getByRole('button', { name: 'Recarregar nota' }))
  await waitFor(async () => expect((await box('Frente')).value).toBe('casa (lar)'))
  expect((await box('Verso')).value).toBe('home')
  expect(screen.queryByRole('alert')).toBeNull()
  save('Salvar')
  await screen.findByText('Nota atualizada.')
  expect(server.note!.fields).toEqual({ Frente: 'casa (lar)', Verso: 'home' })
})

it('409 no mesmo campo: depois de recarregar, diz qual campo mudou antes de a pessoa salvar', async () => {
  open('/kurisu/cards/nota/11')
  await type('Verso', 'home')
  server.change({ fields: { Verso: 'lar' } })
  save('Salvar')
  fireEvent.click(await screen.findByRole('button', { name: 'Recarregar nota' }))
  expect(await screen.findByText(/Também mudou em outro lugar: “Verso”/)).toBeTruthy()
  expect((await box('Verso')).value).toBe('home')
  fireEvent.click(screen.getByRole('button', { name: 'Descartar mudanças' }))
  expect((await box('Verso')).value).toBe('lar')
})

it('409 ao salvar não tira o Desfazer da ação anterior', async () => {
  open('/kurisu/cards/nota/11')
  await box('Verso')
  await type('Verso', 'home')
  save('Salvar')
  await screen.findByText('Nota atualizada.')
  reloadPage('/kurisu/cards/nota/11')
  await type('Verso', 'residence')
  server.change({ tags: ['N4'] })
  save('Salvar')
  await screen.findByRole('button', { name: 'Recarregar nota' })
  fireEvent.click(undoButton())
  await waitFor(() => expect(api.undo).toHaveBeenCalledWith(60))
})

it('o pino sem resposta repete o mesmo pedido e o Desfazer volta ao valor de antes', async () => {
  api.sticky.mockRejectedValueOnce(offline()).mockResolvedValueOnce({ duplicate: true, previous: false })
  open('/kurisu/cards/novo')
  await box('Verso')
  const pin = () => screen.getByRole<HTMLButtonElement>('button', { name: 'Fixar Verso' })
  fireEvent.click(pin())
  await screen.findByRole('alert')
  fireEvent.click(pin())
  await waitFor(() => expect(pin().getAttribute('aria-pressed')).toBe('true'))
  expect(api.sticky.mock.calls[1]).toEqual(api.sticky.mock.calls[0])
  api.sticky.mockRejectedValueOnce(offline())
  fireEvent.click(undoButton())
  await screen.findByText(/Não foi possível desfazer/)
  await waitFor(() => expect(undoButton().disabled).toBe(false))
  fireEvent.click(undoButton())
  await screen.findByText('Desfeito.')
  expect(api.sticky.mock.calls[3]).toEqual(api.sticky.mock.calls[2])
  expect(api.sticky.mock.calls[2]).toEqual([1, 'Verso', false, uuid])
  expect(api.sticky.mock.calls[2][3]).not.toBe(api.sticky.mock.calls[0][3])
})

it.each([
  ['frente esvaziada', new ApiError('Um card ficaria com a frente vazia. Preencha o campo ou apague a nota.', 400), /frente vazia.*Seu texto continua aqui/],
  ['lacuna alta', new ApiError('O número da lacuna vai até 500.', 400), /lacuna vai até 500.*Seu texto continua aqui/],
  ['caractere inválido', new ApiError('O texto contém um caractere inválido.', 422), /caractere que não pode ser guardado.*Seu texto continua aqui/],
  ['limite de tamanho', new ApiError('HTTP 422', 422), /passou do limite.*Seu texto continua aqui/],
])('recusa do servidor explica o que ajustar: %s', async (_name, reason, text) => {
  api.update.mockRejectedValueOnce(reason)
  open('/kurisu/cards/nota/11')
  await type('Frente', 'x')
  save('Salvar')
  expect((await screen.findByRole('alert')).textContent).toMatch(text)
  expect((await box('Frente')).value).toBe('x')
})

it('recarregar a página mantém o Desfazer de todas as ações, da mais nova para a mais antiga', async () => {
  open('/kurisu/cards/novo')
  await box('Verso')
  fireEvent.click(screen.getByRole('button', { name: 'Fixar Verso' }))
  await waitFor(() => expect(undoButton().disabled).toBe(false))
  await type('Frente', 'gato')
  save()
  await screen.findByText('Card criado.')
  reloadPage('/kurisu/cards/novo')
  await box('Frente')
  fireEvent.click(undoButton())
  await screen.findByText('Desfeito.')
  expect(api.undo).toHaveBeenCalledWith(50)
  expect((await box('Frente')).value).toBe('gato') // o texto do card desfeito volta
  reloadPage('/kurisu/cards/novo')
  await box('Frente')
  fireEvent.click(undoButton())
  await waitFor(() => expect(api.sticky).toHaveBeenLastCalledWith(1, 'Verso', false, uuid))
  await waitFor(() => expect(undoButton().disabled).toBe(true))
  reloadPage('/kurisu/cards/novo')
  await box('Frente')
  expect(undoButton().disabled).toBe(true)
})

it('recarregar em Baralhos depois de apagar ainda oferece Desfazer', async () => {
  open('/kurisu/cards', '/kurisu/cards/nota/11')
  fireEvent.click(await screen.findByRole('button', { name: /Apagar nota/ }))
  await screen.findByText('Nota apagada.')
  reloadPage('/kurisu/cards')
  fireEvent.click(await screen.findByRole('button', { name: 'Desfazer exclusão' }))
  await waitFor(() => expect(api.undo).toHaveBeenCalledWith(70))
  await waitFor(() => expect(screen.queryByRole('button', { name: 'Desfazer exclusão' })).toBeNull())
})

it('recarregar no meio do salvamento não cria a nota em dobro', async () => {
  api.create.mockImplementationOnce(async (body: NewNote) => { await server.create(body); return new Promise(() => {}) })
  open('/kurisu/cards/novo')
  await type('Frente', 'gato')
  save()
  await waitFor(() => expect(api.create).toHaveBeenCalledTimes(1))
  reloadPage('/kurisu/cards/novo')
  expect((await box('Frente')).value).toBe('gato')
  save()
  await screen.findByText('Card criado.')
  expect(api.create.mock.calls[1]).toEqual(api.create.mock.calls[0])
})

it('histórico ilegível no armazenamento não derruba a tela', async () => {
  sessionStorage.setItem('makima:cards:undo', '{quebrado')
  reloadPage('/kurisu/cards/novo')
  await box('Frente')
  expect(undoButton().disabled).toBe(true)
})

it('apagar volta à tela anterior com Desfazer; nota que já não existe explica', async () => {
  open('/kurisu/cards', '/kurisu/cards/nota/11')
  fireEvent.click(await screen.findByRole('button', { name: /Apagar nota/ }))
  await screen.findByText('Nota apagada.')
  await waitFor(() => expect(url()).toBe('/kurisu/cards'))
  fireEvent.click(await undoToast())
  await waitFor(() => expect(api.undo).toHaveBeenCalledWith(70))
  cleanup()
  api.note.mockRejectedValue(new ApiError('Nota não encontrada.', 404))
  open('/kurisu/cards/nota/11')
  expect(await screen.findByText('Esta nota não está mais aqui')).toBeTruthy()
})

it('a prévia usa o mesmo iframe isolado, troca de lado e de tema', async () => {
  open('/kurisu/cards/novo')
  await type('Frente', 'gato')
  await type('Verso', 'cat')
  const frame = await screen.findByTitle<HTMLIFrameElement>('Frente do card')
  expect(frame.getAttribute('sandbox')).toBe('allow-scripts')
  expect(frame.srcdoc).toContain("default-src 'none'")
  fireEvent.click(screen.getByRole('button', { name: 'Prévia no escuro' }))
  await waitFor(() => expect(screen.getByTitle<HTMLIFrameElement>('Frente do card').srcdoc).toContain('class="nightMode night_mode"'))
  fireEvent.click(screen.getByRole('button', { name: 'Verso' }))
  expect(await screen.findByTitle('Verso do card')).toBeTruthy()
})

it('chega ao editor pelos Baralhos', async () => {
  open('/kurisu/cards')
  fireEvent.click(await screen.findByRole('button', { name: 'Novo card' }))
  await waitFor(() => expect(url()).toBe('/kurisu/cards/novo'))
})

/** Abre a revisão com dois cards da mesma nota. */
async function openReview() {
  const labels = { '3': { label: '4 dias', interval_days: 4 } }
  const item = (card_id: number) => ({ card_id, note_id: 11, deck_id: 1, deck_name: 'Japonês', kind: 'new', template_ord: 0, notetype_id: 1, autoplay_audio: false,
    tags: [], fields: note.fields, kurisu_notes: null, notetype: { id: 1, kind: 'standard', name: 'Básico', css: '', lang: null, qfmt: '{{Frente}}', afmt: '{{Verso}}' },
    card: { stability: 2, difficulty: 3, reps: 1, lapses: 0, flag: 0, last_review_at: null, due_at: null, interval_days: 1, queue: 'review' }, buttons: labels, buttons_2: labels, buttons_4: labels })
  const items = [item(7), item(8)]
  const queue = vi.spyOn(cardsApi, 'queue').mockResolvedValue({ items, counts: {}, total_available: 2, show_intervals: true, mode: 'normal', sound_fx_enabled: false, two_button_mode: false, low_energy_batch_size: 5 } as Queue)
  const review = vi.spyOn(cardsApi, 'review').mockResolvedValue({ card: items[0].card, leech: false, idempotent_replay: false })
  const undoReview = vi.spyOn(cardsApi, 'undo').mockResolvedValue({})
  open('/kurisu/cards/revisar')
  await screen.findByTitle('Frente do card')
  return { queue, review, undoReview }
}
async function answer() {
  fireEvent.keyDown(window, { key: ' ' })
  fireEvent.keyDown(window, { key: '3' })
  await screen.findByText('2 / 2')
}
const openEditor = () => waitFor(() => { fireEvent.keyDown(window, { key: 'e' }); expect(url()).toBe('/kurisu/cards/revisar?editar=11') })
async function editInReview() {
  await openEditor()
  await type('Verso', 'home')
  save('Salvar')
  await screen.findByText('Nota atualizada.')
  await waitFor(() => expect(url()).toBe('/kurisu/cards/revisar'))
  await screen.findByTitle('Frente do card')
}
const ready = (name: string) => waitFor(() => { expect(undoButton().textContent).toBe(name); expect(undoButton().disabled).toBe(false) })
const ctrlZ = () => fireEvent.keyDown(window, { key: 'z', ctrlKey: true })

it('Editar na revisão abre a nota por cima e recarrega a fila uma vez ao voltar', async () => {
  const { queue } = await openReview()
  await answer()
  const before = queue.mock.calls.length
  await editInReview()
  await waitFor(() => expect(queue.mock.calls.length).toBe(before + 1))
})

it('Ctrl+Z na revisão desfaz da ação mais recente para a mais antiga: edição, depois resposta', async () => {
  const { review, undoReview } = await openReview()
  await answer()
  await editInReview()
  await ready('Desfazer edição')
  ctrlZ()
  await waitFor(() => expect(api.undo).toHaveBeenCalledWith(60))
  expect(undoReview).not.toHaveBeenCalled()
  await ready('Desfazer resposta')
  ctrlZ()
  await waitFor(() => expect(undoReview).toHaveBeenCalledWith(7, review.mock.calls[0][0].client_rev_id))
  expect(api.undo).toHaveBeenCalledTimes(1)
})

it('editar e depois responder: o Desfazer pega a resposta primeiro', async () => {
  const { undoReview } = await openReview()
  await editInReview()
  await ready('Desfazer edição')
  await answer()
  await ready('Desfazer resposta')
  fireEvent.click(undoButton())
  await waitFor(() => expect(undoReview).toHaveBeenCalledTimes(1))
  expect(api.undo).not.toHaveBeenCalled()
  await ready('Desfazer edição')
})

it('sem resposta anterior, editar pela revisão deixa o Desfazer valendo mesmo sem o aviso', async () => {
  await openReview()
  await editInReview()
  act(() => __resetToasts())
  await ready('Desfazer edição')
  fireEvent.click(undoButton())
  await waitFor(() => expect(api.undo).toHaveBeenCalledWith(60))
})

it('apagar pela revisão também pode ser desfeito pelo botão', async () => {
  await openReview()
  await openEditor()
  fireEvent.click(await screen.findByRole('button', { name: /Apagar nota/ }))
  await waitFor(() => expect(url()).toBe('/kurisu/cards/revisar'))
  act(() => __resetToasts())
  await ready('Desfazer exclusão')
  fireEvent.click(undoButton())
  await waitFor(() => expect(api.undo).toHaveBeenCalledWith(70))
})

it('recarregar a página mantém a ordem entre resposta e edição', async () => {
  const { undoReview, review } = await openReview()
  await editInReview()
  await ready('Desfazer edição')
  await answer()
  await ready('Desfazer resposta')
  reloadPage('/kurisu/cards/revisar')
  await screen.findByTitle('Frente do card')
  await ready('Desfazer resposta')
  ctrlZ()
  await waitFor(() => expect(undoReview).toHaveBeenCalledWith(7, review.mock.calls[0][0].client_rev_id))
  await ready('Desfazer edição')
})

it('Limpar entra no histórico: vem antes do card criado e sobrevive à recarga', async () => {
  open('/kurisu/cards/novo')
  await type('Frente', 'um')
  save()
  await screen.findByText('Card criado.')
  await type('Frente', 'pela metade')
  fireEvent.click(screen.getByRole('button', { name: 'Limpar' }))
  reloadPage('/kurisu/cards/novo')
  expect((await box('Frente')).value).toBe('')
  await ready('Desfazer descarte')
  fireEvent.click(undoButton())
  await waitFor(async () => expect((await box('Frente')).value).toBe('pela metade'))
  expect(api.undo).not.toHaveBeenCalled()
  await ready('Desfazer criação')
})

it('Descartar mudanças de uma nota sobrevive à recarga e volta por cima do que está salvo agora', async () => {
  open('/kurisu/cards/nota/11')
  await type('Verso', 'home')
  fireEvent.click(screen.getByRole('button', { name: 'Descartar mudanças' }))
  expect((await box('Verso')).value).toBe('house')
  server.change({ fields: { Frente: 'lar' } })
  reloadPage('/kurisu/cards/nota/11')
  expect((await box('Verso')).value).toBe('house')
  fireEvent.click(undoButton())
  await waitFor(async () => expect((await box('Verso')).value).toBe('home'))
  expect((await box('Frente')).value).toBe('lar')
})

it('desfazer o descarte em Baralhos devolve o texto ao editor', async () => {
  open('/kurisu/cards/novo')
  await type('Frente', 'pela metade')
  fireEvent.click(screen.getByRole('button', { name: 'Limpar' }))
  reloadPage('/kurisu/cards')
  fireEvent.click(await screen.findByRole('button', { name: 'Desfazer descarte' }))
  await screen.findByText(/texto está no editor/)
  fireEvent.click(screen.getByRole('button', { name: 'Novo card' }))
  expect((await box('Frente')).value).toBe('pela metade')
})

const front = async (value: string) => waitFor(async () => expect((await box('Frente')).value).toBe(value))
const pressUndo = async () => { await waitFor(() => expect(undoButton().disabled).toBe(false)); fireEvent.click(undoButton()) }

it('digitar A, limpar, digitar B e desfazer troca os textos: A volta e B fica guardado, mesmo após recarregar', async () => {
  open('/kurisu/cards/novo')
  await type('Frente', 'A')
  fireEvent.click(screen.getByRole('button', { name: 'Limpar' }))
  await type('Frente', 'B')
  await pressUndo()
  await front('A')
  await screen.findByText(/ficou guardado/)
  reloadPage('/kurisu/cards/novo')
  await front('A')
  await pressUndo()
  await front('B')
  await pressUndo()
  await front('A')
})

it('digitar A, limpar, digitar B, limpar: o Desfazer devolve B e depois A', async () => {
  open('/kurisu/cards/novo')
  for (const text of ['A', 'B']) {
    await type('Frente', text)
    fireEvent.click(screen.getByRole('button', { name: 'Limpar' }))
  }
  await pressUndo()
  await front('B')
  await pressUndo()
  await front('A')
})

it('depois de salvar B, o Desfazer ainda chega em A', async () => {
  open('/kurisu/cards/novo')
  await type('Frente', 'A')
  fireEvent.click(screen.getByRole('button', { name: 'Limpar' }))
  await type('Frente', 'B')
  save()
  await screen.findByText('Card criado.')
  await pressUndo()
  await waitFor(() => expect(api.undo).toHaveBeenCalledWith(50))
  await front('B')
  await pressUndo()
  await front('A')
})

it('a troca de textos não prende as ações mais antigas', async () => {
  open('/kurisu/cards/novo')
  await type('Frente', 'um')
  save()
  await screen.findByText('Card criado.')
  await type('Frente', 'A')
  fireEvent.click(screen.getByRole('button', { name: 'Limpar' }))
  await type('Frente', 'B')
  await pressUndo()
  await front('A')
  await pressUndo()
  await front('B')
  await ready('Desfazer criação')
  await pressUndo()
  await waitFor(() => expect(api.undo).toHaveBeenCalledWith(50))
  await ready('Desfazer descarte')
  await pressUndo()
  await front('A')
})

it('na edição de uma nota a troca também guarda os dois textos', async () => {
  open('/kurisu/cards/nota/11')
  await type('Verso', 'A')
  fireEvent.click(screen.getByRole('button', { name: 'Descartar mudanças' }))
  await type('Verso', 'B')
  await pressUndo()
  await waitFor(async () => expect((await box('Verso')).value).toBe('A'))
  await pressUndo()
  await waitFor(async () => expect((await box('Verso')).value).toBe('B'))
})

it('texto trazido de volta não repete um pedido que já terminou em outro salvamento', async () => {
  loseAnswer(api.create, server.create)
  open('/kurisu/cards/novo')
  await type('Frente', 'A')
  save()
  await screen.findByRole('alert')
  fireEvent.click(screen.getByRole('button', { name: 'Limpar' }))
  await type('Frente', 'B')
  save()
  await screen.findByText('Card criado.')
  await pressUndo() // criação de B
  await front('B')
  fireEvent.click(screen.getByRole('button', { name: 'Voltar' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Desfazer descarte' }))
  await screen.findByText(/ficou guardado/)
  fireEvent.click(screen.getByRole('button', { name: 'Novo card' }))
  await front('A')
  const sent = api.create.mock.calls.length
  save()
  await waitFor(() => expect(api.create).toHaveBeenCalledTimes(sent + 1))
  expect(api.create.mock.calls[sent][0].client_op_id).not.toBe(api.create.mock.calls[0][0].client_op_id)
})
