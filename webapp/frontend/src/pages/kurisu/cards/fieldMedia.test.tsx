// @vitest-environment jsdom
// Mídia no editor (spec 089, T031-B): colar, escolher, gravar, gerar voz, tocar, remover, prévia e Desfazer.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeAll, beforeEach, expect, it, vi } from 'vitest'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { ToastHost } from '../../../design'
import { __resetToasts } from '../../../design/headless/toast'
import { mockLayoutApis, mockMatchMedia } from '../../../design/test-utils'
import { ApiError } from '../../../lib/api'
import { cardsApi, type Note, type NoteType } from './api/cardsApi'
import NoteEditorScreen from './NoteEditorScreen'
import { UndoButton } from './UndoButton'
import { __resetUndo } from './undo'
import { __resetUploads } from './uploads'

const basic: NoteType = { id: 1, name: 'Básico', kind: 'standard', lang: 'ja', css: '', sort_field_idx: 0, fields: [{ name: 'Frente' }, { name: 'Verso' }],
  templates: [{ ord: 0, name: 'Card 1', qfmt: '{{Frente}}', afmt: '{{Frente}}<hr>{{Verso}}' }] }
const note: Note = { id: 11, notetype_id: 1, fields: { Frente: 'casa[sound:casa.mp3]', Verso: 'house' }, tags: [], kurisu_notes: '', version: 'v1', cards: [{ id: 7, deck_id: 1, template_ord: 0 }] }
const png = (name = 'image.png') => new File(['x'], name, { type: 'image/png' })
const stored = (filename: string, kind: string) => ({ media: { filename, kind } })
const imageTag = '<img src="foto.png">'

let api: Record<'upload' | 'tts' | 'create' | 'update' | 'undo' | 'media', ReturnType<typeof vi.fn>>
const play = vi.fn(async () => {})
beforeAll(() => {
  mockLayoutApis(); mockMatchMedia(false)
  vi.stubGlobal('Audio', class { src = ''; paused = true; onended = null; onerror = null; playbackRate = 1
    play = () => { this.paused = false; return play() }; pause() { this.paused = true } })
})
beforeEach(() => {
  play.mockClear()
  vi.spyOn(cardsApi, 'decks').mockResolvedValue({ decks: [{ id: 1, name: 'Japonês', card_count: 1, new_count: 1, learning_count: 0, review_due_count: 0 }] })
  vi.spyOn(cardsApi, 'notetypes').mockResolvedValue({ notetypes: [structuredClone(basic)] })
  vi.spyOn(cardsApi, 'note').mockResolvedValue({ note: structuredClone(note) })
  vi.spyOn(cardsApi, 'duplicates').mockResolvedValue({ duplicates: [] })
  api = {
    upload: vi.spyOn(cardsApi, 'upload').mockResolvedValue(stored('foto.png', 'image')),
    tts: vi.spyOn(cardsApi, 'tts').mockResolvedValue(stored('tts_ja_1.mp3', 'audio')),
    create: vi.spyOn(cardsApi, 'createNote').mockResolvedValue({ duplicate: false, note, revision_id: 50 }),
    update: vi.spyOn(cardsApi, 'updateNote').mockResolvedValue({ duplicate: false, note, revision_id: 60 }),
    undo: vi.spyOn(cardsApi, 'undoNote').mockResolvedValue({ note: null }),
    media: vi.spyOn(cardsApi, 'media').mockResolvedValue(new Blob(['x'])),
  } as unknown as typeof api
})
afterEach(() => { cleanup(); vi.restoreAllMocks(); sessionStorage.clear(); localStorage.clear(); __resetToasts(); __resetUndo(); __resetUploads() })

const NEW = '/kurisu/cards/novo'
const EDIT = '/kurisu/cards/nota/11'
function open(path = NEW) {
  return render(<MemoryRouter initialEntries={['/kurisu/cards', path]} initialIndex={1}><ToastHost /><Routes>
    <Route path="/kurisu/cards" element={<UndoButton />} />
    <Route path={NEW} element={<NoteEditorScreen />} />
    <Route path={EDIT} element={<NoteEditorScreen noteId={11} />} />
  </Routes></MemoryRouter>)
}
const reload = (path?: string) => { cleanup(); __resetToasts(); __resetUndo(); __resetUploads(); return open(path) }
const box = (name: string) => screen.findByLabelText<HTMLTextAreaElement>(name)
const type = async (name: string, value: string) => fireEvent.change(await box(name), { target: { value } })
const paste = async (name: string, files: File[], text = '') =>
  fireEvent.paste(await box(name), { clipboardData: { files, getData: () => text } })
const choose = async (field: string, item: string | RegExp) => {
  await box(field)
  fireEvent.click(screen.getByRole('button', { name: 'Mídia de ' + field }))
  fireEvent.click(screen.getByRole('menuitem', { name: item }))
}
const remover = (what: string) => screen.queryByRole('button', { name: 'Remover ' + what })
const undoButton = () => screen.getAllByRole<HTMLButtonElement>('button', { name: /^Desfazer/ }).find(b => !b.title)!
const undo = async () => { await waitFor(() => expect(undoButton().disabled).toBe(false)); fireEvent.click(undoButton()) }
const save = (name = 'Salvar card') => fireEvent.click(screen.getByRole('button', { name }))
const draft = (id: number | string = 'new') => JSON.parse(sessionStorage.getItem('makima:cards:draft:' + id) ?? 'null')

it('colar imagem anexa ao campo, sem etiqueta no texto, e salva no formato do Anki', async () => {
  open()
  await type('Frente', 'gato')
  await paste('Frente', [png()])
  await waitFor(() => expect(remover('imagem 1 de Frente')).toBeTruthy())
  expect((await box('Frente')).value).toBe('gato')
  expect(api.upload.mock.calls[0][0].name).toBe('image.png')
  save()
  await waitFor(() => expect(api.create).toHaveBeenCalledTimes(1))
  expect(api.create.mock.calls[0][0].fields.Frente).toBe('gato<br>' + imageTag)
})

it('colar texto que vem com uma figura junto continua sendo texto', async () => {
  open()
  await paste('Frente', [png()], 'célula da planilha')
  expect(api.upload).not.toHaveBeenCalled()
})

it('uma frente só com imagem já pode ser salva', async () => {
  open()
  await paste('Frente', [png()])
  await screen.findByText('Imagem adicionada.')
  save()
  await screen.findByText('Card criado.')
})

it('Desfazer tira só a mídia e mantém o que foi digitado depois', async () => {
  open()
  await paste('Frente', [png()])
  await screen.findByText('Imagem adicionada.')
  await type('Frente', 'gato')
  expect(undoButton().textContent).toBe('Desfazer mídia')
  await undo()
  await waitFor(() => expect(remover('imagem 1 de Frente')).toBeNull())
  expect((await box('Frente')).value).toBe('gato')
})

it('remover tem Desfazer, mesmo depois de recarregar a página', async () => {
  open(EDIT)
  await box('Frente')
  fireEvent.click(remover('áudio 1 de Frente')!)
  await screen.findByText('Áudio removido.')
  expect(remover('áudio 1 de Frente')).toBeNull()
  reload(EDIT)
  await box('Frente')
  expect(remover('áudio 1 de Frente')).toBeNull()
  await undo()
  await waitFor(() => expect(remover('áudio 1 de Frente')).toBeTruthy())
  expect(draft(11)).toBeNull() // voltou a ser igual à nota salva
})

it('Desfazer fora do editor vale no rascunho', async () => {
  open()
  await type('Frente', 'gato')
  await paste('Frente', [png()])
  await screen.findByText('Imagem adicionada.')
  fireEvent.click(screen.getByRole('button', { name: 'Voltar' }))
  await undo()
  await waitFor(() => expect(draft().form.fields.Frente).toBe('gato'))
})

it('desfazer o card criado devolve o texto junto com a mídia', async () => {
  open()
  await type('Frente', 'gato')
  await paste('Frente', [png()])
  await screen.findByText('Imagem adicionada.')
  save()
  await screen.findByText('Card criado.')
  await undo()
  await waitFor(() => expect(remover('imagem 1 de Frente')).toBeTruthy())
  expect((await box('Frente')).value).toBe('gato')
  expect(undoButton().textContent).toBe('Desfazer') // a mídia voltou com o card: não sobra passo morto
})

it('salvar a edição junta a mídia no Desfazer da nota', async () => {
  open(EDIT)
  await paste('Verso', [png()])
  await screen.findByText('Imagem adicionada.')
  save('Salvar')
  await screen.findByText('Nota atualizada.')
  expect(undoButton().textContent).toBe('Desfazer edição')
  await undo()
  await waitFor(() => expect(undoButton().textContent).toBe('Desfazer'))
})

it('escolher arquivo: envia com nome seguro; falha guarda o arquivo para tentar de novo', async () => {
  api.upload.mockRejectedValueOnce(new ApiError('O armazenamento de mídia não está disponível agora. Tente de novo mais tarde.', 400))
  open()
  await box('Frente')
  const input = document.querySelector<HTMLInputElement>('input[type=file]')!
  const click = vi.spyOn(input, 'click')
  await choose('Frente', 'Escolher arquivo')
  expect(click).toHaveBeenCalled()
  fireEvent.change(input, { target: { files: [png('minha [foto].png')] } })
  const alert = await screen.findByRole('alert')
  expect(alert.textContent).toContain('armazenamento de mídia')
  await type('Frente', 'gato') // digitar não descarta o arquivo
  fireEvent.click(screen.getByRole('button', { name: 'Tentar de novo' }))
  await screen.findByText('Imagem adicionada.')
  expect(api.upload.mock.calls.map(c => c[0].name)).toEqual(['minha_foto_.png', 'minha_foto_.png'])
  expect(screen.queryByRole('alert')).toBeNull()
})

it('dispensar um envio que falhou também tem Desfazer', async () => {
  api.upload.mockRejectedValueOnce(new TypeError('rede'))
  open()
  await paste('Frente', [png()])
  fireEvent.click(await screen.findByRole('button', { name: 'Dispensar' }))
  expect(screen.queryByRole('button', { name: 'Tentar de novo' })).toBeNull()
  fireEvent.click(document.querySelector<HTMLButtonElement>('.ds-toast button[title^=Desfazer]')!)
  expect(await screen.findByRole('button', { name: 'Tentar de novo' })).toBeTruthy()
})

it('arquivo grande demais ou de outro tipo nem é enviado', async () => {
  open()
  await box('Frente')
  const input = document.querySelector<HTMLInputElement>('input[type=file]')!
  const big = png()
  Object.defineProperty(big, 'size', { value: 21 * 1024 * 1024 })
  fireEvent.change(input, { target: { files: [big] } })
  expect((await screen.findByRole('alert')).textContent).toContain('20 MB')
  fireEvent.change(input, { target: { files: [new File(['x'], 'a.pdf', { type: 'application/pdf' })] } })
  await waitFor(() => expect(screen.getByRole('alert').textContent).toContain('imagem ou áudio'))
  expect(api.upload).not.toHaveBeenCalled()
})

it('durante o envio dá para digitar, não para salvar, e cancelar guarda o arquivo', async () => {
  api.upload.mockImplementation((_file: File, signal: AbortSignal) => new Promise((_, reject) => signal.addEventListener('abort', () => reject(new DOMException('', 'AbortError')))))
  open()
  await type('Frente', 'gato')
  await paste('Frente', [png()])
  expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Salvar card' }).disabled).toBe(true)
  expect((await box('Frente')).readOnly).toBe(false)
  fireEvent.click(screen.getByRole('button', { name: 'Cancelar' }))
  expect(await screen.findByRole('button', { name: 'Tentar de novo' })).toBeTruthy()
  expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Salvar card' }).disabled).toBe(false)
})

it('sair durante o envio não perde a mídia: ela entra no rascunho', async () => {
  let done = (_: unknown) => {}
  api.upload.mockReturnValue(new Promise(r => { done = r }))
  open()
  await type('Frente', 'gato')
  await paste('Frente', [png()])
  fireEvent.click(screen.getByRole('button', { name: 'Voltar' }))
  await act(async () => done(stored('foto.png', 'image')))
  expect(draft().form.fields.Frente).toBe('gato\n' + imageTag)
  await undo()
  await waitFor(() => expect(draft().form.fields.Frente).toBe('gato'))
})

it('gera o áudio no idioma do texto e o toca pelo campo', async () => {
  open()
  await type('Frente', '猫[ねこ]')
  await choose('Frente', 'Gerar áudio em japonês')
  await screen.findByText('Áudio adicionado.')
  expect(api.tts).toHaveBeenCalledWith('猫', 'ja', expect.any(AbortSignal))
  const listen = screen.getByRole('button', { name: 'Ouvir áudio 1 de Frente' })
  fireEvent.click(listen)
  await waitFor(() => expect(play).toHaveBeenCalled())
  expect(api.media).toHaveBeenCalledWith('tts_ja_1.mp3')
  fireEvent.click(await screen.findByRole('button', { name: 'Parar áudio 1 de Frente' }))
  expect(await screen.findByRole('button', { name: 'Ouvir áudio 1 de Frente' })).toBeTruthy()
})

it('campo vazio ou texto longo explica em vez de chamar a voz', async () => {
  open()
  await box('Frente')
  fireEvent.click(screen.getByRole('button', { name: 'Mídia de Frente' }))
  expect(screen.getByRole<HTMLButtonElement>('menuitem', { name: /Gerar áudio/ }).disabled).toBe(true)
  fireEvent.keyDown(document, { key: 'Escape' })
  await type('Verso', 'a'.repeat(601))
  await choose('Verso', 'Gerar áudio em inglês')
  expect((await screen.findByRole('alert')).textContent).toContain('600')
  expect(api.tts).not.toHaveBeenCalled()
})

it('a prévia toca o áudio do lado que está à vista', async () => {
  open(EDIT)
  await box('Frente')
  const look = within(document.querySelector<HTMLElement>('.kc-preview')!)
  fireEvent.click(await look.findByRole('button', { name: 'Ouvir todos os áudios' }))
  await waitFor(() => expect(play).toHaveBeenCalled())
})

function fakeMicrophone(getUserMedia: () => Promise<unknown>) {
  const track = { stop: vi.fn() }
  Object.defineProperty(navigator, 'mediaDevices', { configurable: true, value: { getUserMedia } })
  vi.stubGlobal('MediaRecorder', class {
    state = 'inactive'; mimeType = 'audio/webm'; ondataavailable?: (e: unknown) => void; onstop?: () => void; onerror?: () => void
    start() { this.state = 'recording' }
    stop() { this.state = 'inactive'; this.ondataavailable?.({ data: new Blob(['som']) }); this.onstop?.() }
  })
  vi.stubGlobal('OfflineAudioContext', class {
    decodeAudioData = async () => ({ numberOfChannels: 1, length: 3, sampleRate: 24000, getChannelData: () => new Float32Array([0, 1, -1]) })
  })
  return track
}

it('gravar: um toque para começar, outro para guardar, sempre em WAV', async () => {
  const track = fakeMicrophone(async () => ({ getTracks: () => [track] }))
  api.upload.mockResolvedValue(stored('gravacao.wav', 'audio'))
  open()
  await choose('Frente', 'Gravar áudio')
  fireEvent.click(await screen.findByRole('button', { name: 'Parar e guardar' }))
  await screen.findByText('Áudio adicionado.')
  expect(track.stop).toHaveBeenCalled()
  const file: File = api.upload.mock.calls[0][0]
  expect([file.name, file.type, file.size]).toEqual(['gravacao.wav', 'audio/wav', 44 + 6])
})

it('sair durante a gravação solta o microfone e guarda o áudio no rascunho', async () => {
  const track = fakeMicrophone(async () => ({ getTracks: () => [track] }))
  api.upload.mockResolvedValue(stored('gravacao.wav', 'audio'))
  open()
  await choose('Frente', 'Gravar áudio')
  await screen.findByRole('button', { name: 'Parar e guardar' })
  fireEvent.click(screen.getByRole('button', { name: 'Voltar' }))
  await waitFor(() => expect(draft()?.form.fields.Frente).toBe('[sound:gravacao.wav]'))
  expect(track.stop).toHaveBeenCalled()
})

it('microfone bloqueado explica como liberar e não trava o editor', async () => {
  fakeMicrophone(async () => { throw new DOMException('', 'NotAllowedError') })
  open()
  await type('Frente', 'gato')
  await choose('Frente', 'Gravar áudio')
  expect((await screen.findByRole('alert')).textContent).toMatch(/microfone.*permiss/i)
  expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Salvar card' }).disabled).toBe(false)
})

// ── Ajustes da revisão ──
const failOnce = () => api.upload.mockRejectedValueOnce(new TypeError('rede'))
const retry = () => screen.queryByRole('button', { name: 'Tentar de novo' })
const ctrlZ = () => fireEvent.keyDown(document.body, { key: 'z', ctrlKey: true })
const goBack = () => fireEvent.click(screen.getByRole('button', { name: 'Voltar' }))

it.each([[NEW, 'Salvar card'], [EDIT, 'Salvar']])('com um arquivo por enviar, salvar explica e não grava sem ele: %s', async (path, name) => {
  failOnce()
  open(path)
  await type('Verso', 'gato')
  await paste('Frente', [png()])
  await waitFor(() => expect(retry()).toBeTruthy())
  save(name)
  // A explicação fica na linha do arquivo: no rodapé a barra de Salvar a cobriria no celular.
  expect(screen.getAllByRole('alert').map(e => e.querySelector('p')!.textContent)).toEqual([expect.stringMatching(/ainda não foi enviado/)])
  expect(document.activeElement).toBe(retry())
  expect(api.create).not.toHaveBeenCalled()
  expect(api.update).not.toHaveBeenCalled()
  fireEvent.click(retry()!)
  await screen.findByText('Imagem adicionada.')
  save(name)
  const write = path === NEW ? api.create : api.update
  await waitFor(() => expect(write).toHaveBeenCalledTimes(1))
  expect(write.mock.calls[0].at(-1).fields.Frente).toContain(imageTag)
})

it('dispensar o arquivo libera o salvar', async () => {
  failOnce()
  open()
  await type('Frente', 'gato')
  await paste('Frente', [png()])
  await waitFor(() => expect(retry()).toBeTruthy())
  save()
  fireEvent.click(screen.getByRole('button', { name: 'Dispensar' }))
  expect(screen.queryByText(/ainda não foi enviado/)).toBeNull()
  save()
  await screen.findByText('Card criado.')
})

it('sair e voltar mantém o arquivo que não foi enviado, só na nota dele', async () => {
  failOnce()
  const { unmount } = open(EDIT)
  await paste('Frente', [png()])
  await waitFor(() => expect(retry()).toBeTruthy())
  goBack()
  unmount()
  const other = open(NEW)
  await box('Frente')
  expect(retry()).toBeNull()
  other.unmount()
  open(EDIT)
  await box('Frente')
  fireEvent.click(retry()!)
  await waitFor(() => expect(remover('imagem 1 de Frente')).toBeTruthy())
})

it('envio que falha depois de sair espera no card', async () => {
  let fail = (_: unknown) => {}
  api.upload.mockReturnValueOnce(new Promise((_, r) => { fail = r }))
  const { unmount } = open()
  await paste('Frente', [png()])
  goBack()
  await act(async () => fail(new TypeError('rede')))
  expect(screen.getByText(/arquivo está guardado no card/)).toBeTruthy()
  unmount()
  open()
  await box('Frente')
  expect(retry()).toBeTruthy()
})

it('voltar durante o envio mostra o andamento e não deixa salvar sem a mídia', async () => {
  let done = (_: unknown) => {}
  api.upload.mockReturnValueOnce(new Promise(r => { done = r }))
  const { unmount } = open()
  await type('Frente', 'gato')
  await paste('Frente', [png()])
  goBack()
  unmount()
  open()
  await box('Frente')
  expect(screen.getByText('Enviando…')).toBeTruthy()
  fireEvent.keyDown(document.body, { key: 'Enter', ctrlKey: true })
  await act(async () => { await new Promise(r => setTimeout(r)) })
  expect(api.create).not.toHaveBeenCalled()
  await act(async () => done(stored('foto.png', 'image')))
  expect(remover('imagem 1 de Frente')).toBeTruthy()
})

it('recarregar a página com um arquivo por enviar pede confirmação do navegador', async () => {
  const leaving = () => { const e = new Event('beforeunload', { cancelable: true }); window.dispatchEvent(e); return e.defaultPrevented }
  failOnce()
  open()
  await box('Frente')
  expect(leaving()).toBe(false)
  await paste('Frente', [png()])
  await waitFor(() => expect(retry()).toBeTruthy())
  expect(leaving()).toBe(true)
  fireEvent.click(screen.getByRole('button', { name: 'Dispensar' }))
  expect(leaving()).toBe(false)
})

it('Ctrl+Z depois de dispensar devolve o arquivo e não mexe na ação anterior', async () => {
  open()
  await paste('Frente', [png()])
  await screen.findByText('Imagem adicionada.')
  failOnce()
  await paste('Verso', [png('b.png')])
  await waitFor(() => expect(retry()).toBeTruthy())
  fireEvent.click(screen.getByRole('button', { name: 'Dispensar' }))
  ctrlZ()
  await waitFor(() => expect(retry()).toBeTruthy())
  expect(remover('imagem 1 de Frente')).toBeTruthy()
  await waitFor(() => expect(undoButton().textContent).toBe('Desfazer mídia'))
})

it('depois de recarregar, o Desfazer de um arquivo que já não existe não vira passo morto', async () => {
  failOnce()
  open()
  await paste('Frente', [png()])
  fireEvent.click(await screen.findByRole('button', { name: 'Dispensar' }))
  reload()
  await box('Frente')
  expect(undoButton().disabled).toBe(true)
})

it('áudio removido de um card não entra no card seguinte pelo Desfazer', async () => {
  open()
  await type('Frente', 'gato')
  await choose('Frente', /inglês/)
  await screen.findByText('Áudio adicionado.')
  fireEvent.click(remover('áudio 1 de Frente')!)
  save()
  await screen.findByText('Card criado.')
  await type('Frente', 'cachorro')
  await undo() // a criação
  await waitFor(() => expect(undoButton().textContent).toBe('Desfazer'))
  expect(undoButton().disabled).toBe(true)
  expect(remover('áudio 1 de Frente')).toBeNull()
  expect((await box('Frente')).value).toBe('cachorro')
})

it('salvar esquece a mídia do card salvo e mantém a do texto descartado antes', async () => {
  open()
  await paste('Frente', [png()])
  await screen.findByText('Imagem adicionada.')
  fireEvent.click(screen.getByRole('button', { name: 'Limpar' }))
  api.upload.mockResolvedValue(stored('b.png', 'image'))
  await paste('Frente', [png('b.png')])
  await screen.findByText('Imagem adicionada.')
  save()
  await screen.findByText('Card criado.')
  const history = JSON.parse(sessionStorage.getItem('makima:cards:undo')!).map((a: { kind: string }) => a.kind)
  expect(history).toEqual(['attach', 'discard', 'create'])
})

it('ao alternar entre dois textos, a mídia removida de um não entra no outro', async () => {
  open()
  await type('Frente', 'gato')
  await paste('Frente', [png()])
  await screen.findByText('Imagem adicionada.')
  fireEvent.click(remover('imagem 1 de Frente')!)
  fireEvent.click(screen.getByRole('button', { name: 'Limpar' }))
  await type('Frente', 'cachorro')
  await undo() // volta "gato"; "cachorro" fica guardado
  await waitFor(async () => expect((await box('Frente')).value).toBe('gato'))
  await undo() // volta "cachorro"
  await waitFor(async () => expect((await box('Frente')).value).toBe('cachorro'))
  await undo() // "gato" de novo, e não a imagem dele dentro de "cachorro"
  await waitFor(async () => expect((await box('Frente')).value).toBe('gato'))
  expect(remover('imagem 1 de Frente')).toBeNull()
})

it('só um áudio toca por vez, no campo ou na prévia', async () => {
  open(EDIT)
  await box('Frente')
  const look = within(document.querySelector<HTMLElement>('.kc-preview')!)
  fireEvent.click(await look.findByRole('button', { name: 'Ouvir todos os áudios' }))
  await look.findByRole('button', { name: 'Parar áudio' })
  fireEvent.click(screen.getByRole('button', { name: 'Ouvir áudio 1 de Frente' }))
  expect(await look.findByRole('button', { name: 'Ouvir todos os áudios' })).toBeTruthy()
  fireEvent.click(look.getByRole('button', { name: 'Ouvir todos os áudios' }))
  expect(await screen.findByRole('button', { name: 'Ouvir áudio 1 de Frente' })).toBeTruthy()
})

it('cancelar a gravação não envia nada, solta o microfone e tem Desfazer', async () => {
  const track = fakeMicrophone(async () => ({ getTracks: () => [track] }))
  api.upload.mockResolvedValue(stored('gravacao.wav', 'audio'))
  open()
  await choose('Frente', 'Gravar áudio')
  await screen.findByRole('button', { name: 'Parar e guardar' })
  fireEvent.click(screen.getByRole('button', { name: 'Cancelar' }))
  await screen.findByText('Gravação cancelada.')
  expect(track.stop).toHaveBeenCalled()
  expect(api.upload).not.toHaveBeenCalled()
  await undo()
  fireEvent.click(await screen.findByRole('button', { name: 'Enviar' }))
  await screen.findByText('Áudio adicionado.')
})

it('ao parar a gravação o foco fica no campo: no andamento e depois no botão Mídia', async () => {
  const track = fakeMicrophone(async () => ({ getTracks: () => [track] }))
  let done = (_: unknown) => {}
  api.upload.mockReturnValue(new Promise(r => { done = r }))
  open()
  await choose('Frente', 'Gravar áudio')
  const stop = await screen.findByRole('button', { name: 'Parar e guardar' })
  expect(document.activeElement).toBe(stop)
  fireEvent.click(stop)
  const sending = await screen.findByText('Enviando…')
  expect(document.activeElement).not.toBe(document.body)
  expect(document.activeElement!.contains(sending)).toBe(true)
  await act(async () => done(stored('gravacao.wav', 'audio')))
  expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Mídia de Frente' }))
})

it('avisos do servidor ao salvar aparecem junto da confirmação', async () => {
  const aviso = 'Um card desta nota foi apagado antes e continua apagado.'
  api.update.mockResolvedValue({ duplicate: false, note, revision_id: 60, avisos: [aviso] })
  open(EDIT)
  await type('Verso', 'home')
  save('Salvar')
  expect(await screen.findByText('Nota atualizada. ' + aviso)).toBeTruthy()
  expect(document.querySelectorAll('.ds-toast')).toHaveLength(1)
})

it('mídia colada assim que o editor aparece não se perde', async () => {
  const env = globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }
  open()
  env.IS_REACT_ACT_ENVIRONMENT = false // como no navegador: os efeitos rodam depois da primeira pintura
  try {
    await new Promise<void>(resolve => {
      const watch = new MutationObserver(() => {
        const area = document.querySelector('.kc-field textarea')
        if (!area) return
        watch.disconnect()
        area.dispatchEvent(Object.assign(new Event('paste', { bubbles: true, cancelable: true }), { clipboardData: { files: [png()], getData: () => '' } }))
        resolve()
      })
      watch.observe(document.body, { childList: true, subtree: true })
    })
    await waitFor(() => expect(remover('imagem 1 de Frente')).toBeTruthy())
  } finally { env.IS_REACT_ACT_ENVIRONMENT = true }
})

// ── Pequenos ajustes da mídia (T036) ──
it('salvar com um envio que falhou mantém o motivo e cita o botão que está ali', async () => {
  api.upload.mockRejectedValueOnce(new ApiError('O armazenamento de mídia não está disponível agora.', 400))
  open()
  await type('Verso', 'gato')
  await paste('Frente', [png()])
  await waitFor(() => expect(retry()).toBeTruthy())
  save()
  const text = screen.getByRole('alert').querySelector('p')!.textContent
  expect(text).toContain('O armazenamento de mídia não está disponível agora.')
  expect(text).toContain('“Tentar de novo” ou “Dispensar”')
  fireEvent.click(screen.getByRole('button', { name: 'Dispensar' }))
  await undo()
  await waitFor(() => expect(retry()).toBeTruthy())
  expect(screen.getByRole('alert').textContent).not.toContain('antes de salvar') // o lembrete era daquela tentativa
})

it('na gravação que voltou, o aviso ao salvar cita Enviar', async () => {
  const track = fakeMicrophone(async () => ({ getTracks: () => [track] }))
  open()
  await type('Frente', 'gato')
  await choose('Frente', 'Gravar áudio')
  await screen.findByRole('button', { name: 'Parar e guardar' })
  fireEvent.click(screen.getByRole('button', { name: 'Cancelar' }))
  await screen.findByText('Gravação cancelada.')
  expect(undoButton().textContent).toBe('Desfazer cancelamento')
  await undo()
  await screen.findByRole('button', { name: 'Enviar' })
  save()
  expect(screen.getByRole('alert').textContent).toContain('“Enviar” ou “Dispensar”')
})

it.each([[NEW, 'Limpar'], [EDIT, 'Descartar mudanças']])('limpar leva junto o arquivo que não foi enviado, e o Desfazer traz os dois: %s', async (path, name) => {
  failOnce()
  open(path)
  await type('Verso', 'gato')
  await paste('Frente', [png()])
  await waitFor(() => expect(retry()).toBeTruthy())
  fireEvent.click(screen.getByRole('button', { name }))
  expect(screen.queryByRole('alert')).toBeNull()
  await undo()
  await waitFor(() => expect(retry()).toBeTruthy())
  expect((await box('Verso')).value).toBe('gato')
})
