// @vitest-environment jsdom
import { afterEach, beforeAll, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, renderHook, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { mockLayoutApis, mockMatchMedia } from '../../../design/test-utils'
import { __resetToasts } from '../../../design/headless/toast'
import { cardsApi, type Item, type Queue } from './api/cardsApi'
import { CardStage } from './CardStage'
import { ImportDialog } from './ImportDialog'
import DecksScreen from './DecksScreen'
import ReviewScreen from './ReviewScreen'
import { useAudioQueue } from './useAudioQueue'
import { AudioBar } from './AudioBar'
import { useCardHotkeys } from './useCardHotkeys'

const buttons = { '1': { label: '1 min', interval_days: 0 }, '3': { label: '4 dias', interval_days: 4 } }
const item: Item = {
  card_id: 7, note_id: 11, deck_id: 1, deck_name: 'Japonês', kind: 'new', template_ord: 0, notetype_id: 1,
  autoplay_audio: false, tags: ['N5'], fields: { A: '食[た]べる', B: 'comer' }, kurisu_notes: 'Nota externa',
  notetype: { id: 1, kind: 'standard', name: 'Vocabulário', css: '', lang: 'ja', qfmt: '{{furigana:A}}', afmt: '{{B}}' },
  card: { stability: 2, difficulty: 3, reps: 1, lapses: 0, flag: 0, last_review_at: null, due_at: null, interval_days: 1, queue: 'review' },
  buttons, buttons_2: buttons, buttons_4: buttons,
}
const queue: Queue = { items: [item], counts: {}, total_available: 1, show_intervals: true, mode: 'normal',
  sound_fx_enabled: false, two_button_mode: false, low_energy_batch_size: 5 }
const deck = { id: 1, name: 'Pai::Filho', card_count: 3, learning_count: 1, new_count: 1, review_due_count: 1 }
beforeAll(() => { mockLayoutApis(); mockMatchMedia(true) })
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); __resetToasts() })

function copy() {
  expect(document.body.textContent).not.toMatch(/streak|sequência|você adiou|culpa|dias perdidos|falhou de novo/i)
}

it('isola o script importado, bloqueia conexões e valida origem, janela e tipo na ponte', async () => {
  const onAnswer = vi.fn()
  const html = '<script>document.cookie;localStorage.length;fetch("https://example.invalid")</script>'
  render(<CardStage item={item} html={html} lang="ja" assets={new Map()} back={false}
    onReplay={vi.fn()} onAnswer={onAnswer} onReveal={vi.fn()} />)
  const frame = screen.getByTitle('Frente do card') as HTMLIFrameElement
  expect(frame.getAttribute('sandbox')).toBe('allow-scripts')
  expect(frame.srcdoc).toContain('lang="ja"')
  expect(frame.srcdoc).toContain(html)
  const csp = new DOMParser().parseFromString(frame.srcdoc, 'text/html').querySelector('meta[http-equiv]')?.getAttribute('content')
  expect(csp).toContain("default-src 'none'; style-src 'unsafe-inline' blob:; font-src blob: data:; img-src blob: data:; script-src 'unsafe-inline'; connect-src 'none'")
  const send = (source: Window | null, origin: string, value: unknown) =>
    window.dispatchEvent(new MessageEvent('message', { source, origin, data: { type: 'answer', value } }))
  send(window, 'null', 'fora')
  send(frame.contentWindow, 'https://example.invalid', 'fora')
  send(frame.contentWindow, 'null', 1)
  expect(onAnswer).not.toHaveBeenCalled()
  send(frame.contentWindow, 'null', 'dentro')
  expect(onAnswer).toHaveBeenCalledWith('dentro')
  expect(screen.queryByText('Nota externa')).toBeNull()
})

it('substitui imagem e fonte por mídia local e mantém notas fora do documento', () => {
  const assets = new Map([['x.png', 'data:image/png;base64,AA'], ['_jp.ttf', 'data:font/ttf;base64,AA']])
  render(<CardStage item={item} html='<img src="x.png">' assets={assets} back lang={null}
    onReplay={vi.fn()} onAnswer={vi.fn()} onReveal={vi.fn()} />)
  const doc = (screen.getByTitle('Verso do card') as HTMLIFrameElement).srcdoc
  expect(doc).toContain('data:image/png')
  expect(doc).toContain('data:font/ttf')
  expect(doc).not.toContain('Nota externa')
  expect(screen.getByText('Nota externa').closest('details')?.open).toBe(false)
})

it('mostra árvore, contagens e caminhos de retomada sem reagendar', async () => {
  vi.spyOn(cardsApi, 'decks').mockResolvedValue({ decks: [deck] })
  vi.spyOn(cardsApi, 'recovery').mockResolvedValue({ options: [], has_backlog: true })
  const smooth = vi.spyOn(cardsApi, 'smooth')
  render(<MemoryRouter><DecksScreen /></MemoryRouter>)
  fireEvent.click(await screen.findByText(/Pai · 3 cards/))
  expect(screen.getByText('Filho')).toBeTruthy()
  expect(screen.getByText('Espalhar acumulado')).toBeTruthy()
  expect(smooth).not.toHaveBeenCalled()
  copy()
})

it('oferece nova tentativa se a lista falhar', async () => {
  vi.spyOn(cardsApi, 'decks').mockRejectedValueOnce(new Error()).mockResolvedValue({ decks: [] })
  vi.spyOn(cardsApi, 'recovery').mockResolvedValue({ options: [], has_backlog: false })
  render(<MemoryRouter><DecksScreen /></MemoryRouter>)
  fireEvent.click(await screen.findByText('Tentar de novo'))
  expect(await screen.findByText('Seu primeiro baralho')).toBeTruthy()
})

it('prévia de pacote só grava com confirmação e opções escolhidas', async () => {
  vi.spyOn(cardsApi, 'preview').mockResolvedValue({ import_token: 'token', kind: 'apkg', expires_in_seconds: 60 })
  const commit = vi.spyOn(cardsApi, 'commit').mockResolvedValue({})
  render(<ImportDialog decks={[]} onClose={vi.fn()} onImported={vi.fn()} />)
  fireEvent.change(screen.getByLabelText(/Arquivo do Anki/), { target: { files: [new File(['a'], 'a.apkg')] } })
  fireEvent.click(await screen.findByLabelText('Atualizar duplicatas'))
  expect(commit).not.toHaveBeenCalled()
  fireEvent.click(screen.getByText('Confirmar importação'))
  await waitFor(() => expect(commit).toHaveBeenCalledWith({ import_token: 'token', reset_scheduling: true, duplicate_policy: 'update' }))
})

it('vira, avalia uma vez e desfaz mesmo no fim do bloco', async () => {
  vi.spyOn(cardsApi, 'queue').mockResolvedValue(queue)
  const review = vi.spyOn(cardsApi, 'review').mockResolvedValue({ card: item.card, leech: false, idempotent_replay: false })
  const undo = vi.spyOn(cardsApi, 'undo').mockResolvedValue({})
  render(<MemoryRouter><ReviewScreen mode="normal" /></MemoryRouter>)
  await screen.findByTitle('Frente do card')
  fireEvent.keyDown(window, { key: ' ' })
  expect(await screen.findByText('4 dias')).toBeTruthy()
  copy()
  fireEvent.keyDown(window, { key: '3' })
  fireEvent.keyDown(window, { key: '3' })
  await screen.findByLabelText('Bloco concluído')
  expect(review).toHaveBeenCalledTimes(1)
  expect(review.mock.calls[0][0]).toMatchObject({ card_id: 7, rating: 3, client_rev_id: expect.any(String) })
  fireEvent.keyDown(window, { key: 'z', ctrlKey: true })
  expect(undo).toHaveBeenCalledWith(7)
  await screen.findByTitle('Frente do card')
})

it('reutiliza UUID e resposta binária após erro de rede', async () => {
  vi.spyOn(cardsApi, 'queue').mockResolvedValue({ ...queue, two_button_mode: true, show_intervals: false })
  const review = vi.spyOn(cardsApi, 'review').mockRejectedValueOnce(new Error()).mockResolvedValue({ card: item.card, leech: false, idempotent_replay: true })
  render(<MemoryRouter><ReviewScreen mode="low_energy" /></MemoryRouter>)
  await screen.findByTitle('Frente do card')
  fireEvent.click(screen.getByText('Mostrar resposta'))
  expect(screen.queryByText('4 dias')).toBeNull()
  fireEvent.click(screen.getByText('Lembrei'))
  fireEvent.click(await screen.findByText('Tentar registrar de novo'))
  await screen.findByLabelText('Bloco concluído')
  expect(review.mock.calls[0][0]).toMatchObject({ answer: 'lembrei' })
  expect(review.mock.calls[1][0]).toEqual(review.mock.calls[0][0])
})

it('atalhos respeitam edição de texto e modificadores', () => {
  const run = vi.fn()
  renderHook(() => useCardHotkeys(true, run))
  const input = document.body.appendChild(document.createElement('input'))
  fireEvent.keyDown(input, { key: 'r' })
  input.remove()
  for (const key of ['Enter', '1', '2', '3', '4', 'R', 'E', 'I', '-', '=', '!', '@']) fireEvent.keyDown(window, { key })
  fireEvent.keyDown(window, { key: '7', ctrlKey: true })
  expect(run.mock.calls.flat()).toEqual(['enter', '1', '2', '3', '4', 'r', 'e', 'i', '-', '=', '!', '@', 'ctrl+7'])
})

it('reproduz os áudios na ordem e aplica velocidade sem Canvas ou Web Audio', () => {
  const player = { play: vi.fn().mockResolvedValue(undefined), pause: vi.fn(), src: '', playbackRate: 1, onended: () => {} }
  vi.stubGlobal('Audio', class { constructor() { return player } })
  const names = ['a', 'b']
  const assets = new Map([['a', 'file-a'], ['b', 'file-b']])
  function Bar() { return <AudioBar queue={useAudioQueue(names, assets, true)} /> }
  render(<Bar />)
  expect(player.src).toBe('file-a')
  fireEvent.change(screen.getByLabelText('Velocidade'), { target: { value: '1.5' } })
  act(() => player.onended())
  expect(player.src).toBe('file-b')
  expect(player.playbackRate).toBe(1.5)
  act(() => player.onended())
  expect(screen.getByLabelText('Ouvir todos os áudios')).toBeTruthy()
})

it('mapeia colunas CSV antes de importar', async () => {
  vi.spyOn(cardsApi, 'preview').mockResolvedValue({ import_token: 'csv', kind: 'csv', expires_in_seconds: 60, columns: ['A', 'B'], rows: 2 })
  vi.spyOn(cardsApi, 'notetypes').mockResolvedValue({ notetypes: [{ id: 5, name: 'Básico', fields: ['Frente', 'Verso'] }] })
  const commit = vi.spyOn(cardsApi, 'commit').mockResolvedValue({})
  render(<ImportDialog decks={[deck]} onClose={vi.fn()} onImported={vi.fn()} />)
  fireEvent.change(screen.getByLabelText(/Arquivo do Anki/), { target: { files: [new File(['A,B'], 'a.csv')] } })
  fireEvent.click(await screen.findByText('Confirmar importação'))
  await waitFor(() => expect(commit).toHaveBeenCalledWith(expect.objectContaining({
    import_token: 'csv', deck_id: 1, notetype_id: 5, field_map: { Frente: 0, Verso: 1 }, has_header: true,
  })))
})

it('alterna botões, guarda a nota e envia a bandeira ao card atual', async () => {
  vi.spyOn(cardsApi, 'queue').mockResolvedValue(queue)
  const configure = vi.spyOn(cardsApi, 'configure').mockResolvedValue({})
  const flag = vi.spyOn(cardsApi, 'flag').mockResolvedValue({})
  const bury = vi.spyOn(cardsApi, 'bury').mockResolvedValue({})
  render(<MemoryRouter><ReviewScreen mode="normal" /></MemoryRouter>)
  await screen.findByTitle('Frente do card')
  fireEvent.click(screen.getByText('2 botões'))
  await waitFor(() => expect(configure).toHaveBeenCalledWith({ two_button_mode: true }))
  fireEvent.keyDown(window, { key: '5', ctrlKey: true })
  await screen.findByText(/Bandeira 5/)
  expect(flag).toHaveBeenCalledWith(7, 5)
  fireEvent.keyDown(window, { key: '=' })
  expect(bury).toHaveBeenCalledWith('notes', 11)
  await screen.findByTitle('Frente do card')
})

it('antecipa mídias das duas faces e dos próximos cards sem repetir arquivo', async () => {
  const media = vi.spyOn(cardsApi, 'media').mockResolvedValue(new Blob(['x']))
  const fields = { ...item.fields, B: '[sound:a.mp3]' }
  const next = { ...item, card_id: 8, fields: { A: '<img src="foto.png">', B: '[sound:a.mp3]' } }
  vi.spyOn(cardsApi, 'queue').mockResolvedValue({ ...queue, items: [{ ...item, fields }, next] })
  render(<MemoryRouter><ReviewScreen mode="normal" /></MemoryRouter>)
  await screen.findByTitle('Frente do card')
  await waitFor(() => expect(media.mock.calls.flat()).toEqual(['a.mp3', 'foto.png']))
})
