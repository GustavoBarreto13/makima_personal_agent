// @vitest-environment jsdom
import { afterEach, beforeAll, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, renderHook, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { mockLayoutApis, mockMatchMedia } from '../../../design/test-utils'
import { ConfirmHost, ToastHost } from '../../../design'
import { __resetToasts, undoLast, useToastItems } from '../../../design/headless/toast'
import { api, ApiError } from '../../../lib/api'
import { cardsApi, type Item, type Queue, type Review } from './api/cardsApi'
import { CardStage } from './CardStage'
import { ImportDialog } from './ImportDialog'
import DecksScreen from './DecksScreen'
import ReviewScreen from './ReviewScreen'
import { useAudioQueue } from './useAudioQueue'
import { AudioBar } from './AudioBar'
import { useCardHotkeys } from './useCardHotkeys'
import * as overdrive from './overdrive'
import { __resetUndo } from './undo'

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
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); sessionStorage.clear(); __resetToasts(); __resetUndo() })

/** Faz o papel da ponte: avisa que o documento atual está pronto e devolve o canal que o app vai usar. */
function connect(frame: HTMLIFrameElement, id = frame.srcdoc.match(/type:'ready',value:'([^']+)'/)?.[1]) {
  const port = { postMessage: vi.fn(), close: vi.fn(), onmessage: (_: unknown) => {} }
  const event = new MessageEvent('message', { source: frame.contentWindow, origin: 'null', data: { type: 'ready', value: id } })
  Object.defineProperty(event, 'ports', { value: [port] })
  act(() => { window.dispatchEvent(event) })
  return port
}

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

it('segue o tema do trecho em que está, mesmo diferente do app', () => {
  document.documentElement.dataset.dsTheme = 'dark'
  try {
    render(<div data-ds-theme="light"><CardStage item={item} html="a" lang={null} assets={new Map()} back={false}
      onReplay={vi.fn()} onAnswer={vi.fn()} onReveal={vi.fn()} /></div>)
    expect((screen.getByTitle('Frente do card') as HTMLIFrameElement).srcdoc).toContain('color-scheme:light')
  } finally { delete document.documentElement.dataset.dsTheme }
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
  expect(await screen.findByText(/A importação não tem volta/)).toBeTruthy()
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
  expect(review.mock.calls[0][0]).toMatchObject({ card_id: 7, rating: 3, client_rev_id: expect.any(String), expected_reps: 1 })
  fireEvent.keyDown(window, { key: 'z', ctrlKey: true })
  expect(undo).toHaveBeenCalledWith(7, review.mock.calls[0][0].client_rev_id)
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
  expect(review.mock.calls[0][0]).toMatchObject({ answer: 'lembrei', expected_reps: 1 })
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
  vi.spyOn(cardsApi, 'notetypes').mockResolvedValue({ notetypes: [{ id: 5, name: 'Básico', kind: 'standard', lang: null, css: '', sort_field_idx: 0, templates: [], fields: [{ name: 'Frente' }, { name: 'Verso' }] }] })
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

it('vira o card pela ponte, sem recarregar o iframe nem embutir a fonte no documento', async () => {
  const font = new Blob(['fonte'])
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, blob: async () => font }))
  const props = { item, lang: 'ja', assets: new Map([['x.png', 'data:image/png;base64,AA']]), onReplay: vi.fn(), onAnswer: vi.fn(), onReveal: vi.fn() }
  const view = render(<CardStage {...props} html="frente" back={false} />)
  const frame = screen.getByTitle('Frente do card') as HTMLIFrameElement
  const doc = frame.srcdoc
  expect(doc.length).toBeLessThan(10_000)
  // Virou antes de a ponte responder: a troca espera o aviso de pronto.
  view.rerender(<CardStage {...props} html='<img src="x.png">' back />)
  const post = connect(frame).postMessage
  expect(post).toHaveBeenCalledWith(expect.objectContaining({ type: 'render', html: '<img src="data:image/png;base64,AA">', compact: true }))
  await waitFor(() => expect(post).toHaveBeenCalledWith({ type: 'font', blob: font }))
  expect(screen.getByTitle('Verso do card')).toBe(frame)
  expect(frame.srcdoc).toBe(doc)
})

it('anima no clique, espera a gravação para avançar e restaura o card se ela falhar', async () => {
  vi.spyOn(cardsApi, 'queue').mockResolvedValue(queue)
  let fail = (_: Error) => {}
  vi.spyOn(cardsApi, 'review').mockReturnValue(new Promise((_, reject) => { fail = reject }))
  const reward = vi.spyOn(overdrive, 'reward').mockResolvedValue()
  const restore = vi.spyOn(overdrive, 'resetCard')
  render(<MemoryRouter><ReviewScreen mode="normal" /></MemoryRouter>)
  await screen.findByTitle('Frente do card')
  fireEvent.keyDown(window, { key: ' ' })
  fireEvent.keyDown(window, { key: '3' })
  expect(reward).toHaveBeenCalledTimes(1)
  await act(async () => {})
  expect(screen.getByTitle('Verso do card')).toBeTruthy()
  expect(restore).not.toHaveBeenCalled()
  await act(async () => fail(new Error()))
  expect(restore).toHaveBeenCalledTimes(1)
  expect(screen.getByText('Tentar registrar de novo')).toBeTruthy()
})

it('recarrega o documento quando uma das faces tem script, para const e let não colidirem', () => {
  const props = { item, lang: null, assets: new Map(), onReplay: vi.fn(), onAnswer: vi.fn(), onReveal: vi.fn() }
  const front = '<b>frente</b><script>const alvo = 1</script>'
  // Com {{FrontSide}}, o verso repete o script da frente; o segundo caso cobre um verso sem script.
  for (const html of [front + '<i>verso</i>', '<i>verso</i>']) {
    const view = render(<CardStage {...props} html={front} back={false} />)
    const frame = screen.getByTitle('Frente do card') as HTMLIFrameElement
    const before = connect(frame)
    view.rerender(<CardStage {...props} html={html} back />)
    expect(frame.srcdoc).toContain('data-compact>' + html + '</body>')
    const after = connect(frame)
    expect(before.close).toHaveBeenCalled()
    expect(before.postMessage).not.toHaveBeenCalled()
    expect(after.postMessage).not.toHaveBeenCalled()
    expect(frame.getAttribute('sandbox')).toBe('allow-scripts')
    view.unmount()
  }
})

it('avisa que está salvando quando a gravação demora e deixa voltar aos baralhos', async () => {
  vi.spyOn(cardsApi, 'queue').mockResolvedValue(queue)
  let fail = (_: Error) => {}
  vi.spyOn(cardsApi, 'review').mockReturnValue(new Promise((_, reject) => { fail = reject }))
  vi.spyOn(overdrive, 'reward').mockResolvedValue()
  function Toasts() { return <>{useToastItems().map(t => <p key={t.id}>{t.message}</p>)}</> }
  render(<MemoryRouter initialEntries={['/revisar']}><Toasts /><Routes>
    <Route path="/revisar" element={<ReviewScreen mode="normal" />} />
    <Route path="/kurisu/cards" element={<p>Lista de baralhos</p>} />
  </Routes></MemoryRouter>)
  await screen.findByTitle('Frente do card')
  fireEvent.keyDown(window, { key: ' ' })
  fireEvent.keyDown(window, { key: '3' })
  await act(async () => {})
  // Gravação rápida não pisca aviso: ele só aparece depois da espera.
  expect(screen.queryByText('Salvando…')).toBeNull()
  expect((await screen.findByText('Salvando…')).closest('[role=status]')).toBeTruthy()
  fireEvent.click(screen.getByText('Baralhos'))
  expect(screen.getByText('Lista de baralhos')).toBeTruthy()
  // Quem saiu antes do fim ainda precisa saber que a revisão não foi confirmada.
  await act(async () => fail(new Error()))
  expect(screen.getByText(/Não foi possível confirmar a última revisão/)).toBeTruthy()
})

it('retira o aviso de salvando e avança quando a gravação lenta termina', async () => {
  vi.spyOn(cardsApi, 'queue').mockResolvedValue(queue)
  let finish = () => {}
  vi.spyOn(cardsApi, 'review').mockReturnValue(new Promise(resolve => {
    finish = () => resolve({ card: item.card, leech: false, idempotent_replay: false })
  }))
  vi.spyOn(overdrive, 'reward').mockResolvedValue()
  render(<MemoryRouter><ReviewScreen mode="normal" /></MemoryRouter>)
  await screen.findByTitle('Frente do card')
  fireEvent.keyDown(window, { key: ' ' })
  fireEvent.keyDown(window, { key: '3' })
  await screen.findByText('Salvando…')
  await act(async () => finish())
  expect(screen.queryByText('Salvando…')).toBeNull()
  expect(screen.getByLabelText('Bloco concluído')).toBeTruthy()
})

it('mede o card de novo só depois de a página rolar', () => {
  const el = document.body.appendChild(document.createElement('article'))
  const measure = vi.spyOn(el, 'getBoundingClientRect').mockReturnValue(new DOMRect(0, 0, 100, 100))
  overdrive.tilt(el, 50, 50)
  measure.mockClear() // o próprio GSAP mede uma vez ao preparar a animação
  overdrive.tilt(el, 60, 50)
  expect(measure).not.toHaveBeenCalled()
  measure.mockReturnValue(new DOMRect(0, -40, 100, 100))
  fireEvent.scroll(window)
  overdrive.tilt(el, 25, 50)
  expect(measure).toHaveBeenCalledTimes(1)
  expect(el.style.getPropertyValue('--kc-light')).toBe('25%')
  // Sem o mouse, nada mais fica escutando a página.
  overdrive.resetTilt(el)
  el.remove()
})

it.each([['salva', true], ['falha', false]])('ao sair e voltar com a gravação pendente, espera ela terminar antes de buscar a fila (%s)', async (_, ok) => {
  // Servidor simulado: o card só deixa a fila depois que a revisão é gravada.
  let saved = false
  const load = vi.spyOn(cardsApi, 'queue').mockImplementation(async () => ({ ...queue, items: saved ? [] : [item] }))
  let finish = () => {}
  const review = vi.spyOn(cardsApi, 'review').mockReturnValue(new Promise((resolve, reject) => {
    finish = () => {
      saved = ok
      if (ok) resolve({ card: item.card, leech: false, idempotent_replay: false })
      else reject(new Error())
    }
  }))
  vi.spyOn(overdrive, 'reward').mockResolvedValue()
  const first = render(<MemoryRouter><ReviewScreen mode="normal" /></MemoryRouter>)
  await screen.findByTitle('Frente do card')
  fireEvent.keyDown(window, { key: ' ' })
  fireEvent.keyDown(window, { key: '3' })
  first.unmount()
  render(<MemoryRouter><ReviewScreen mode="normal" /></MemoryRouter>)
  await act(async () => {})
  expect(load).toHaveBeenCalledTimes(1)
  expect(screen.queryByTitle('Frente do card')).toBeNull()
  await act(async () => finish())
  expect(load).toHaveBeenCalledTimes(2)
  // Salvou: o card não volta. Falhou: ele volta para uma nova tentativa.
  if (ok) expect(await screen.findByText('Tudo em dia por aqui')).toBeTruthy()
  else expect(await screen.findByTitle('Frente do card')).toBeTruthy()
  expect(review).toHaveBeenCalledTimes(1)
})

it('não entrega o verso a uma página para onde o iframe navegou sozinho', () => {
  const props = { item, lang: null, assets: new Map(), onReplay: vi.fn(), onAnswer: vi.fn(), onReveal: vi.fn() }
  const view = render(<CardStage {...props} html="frente" back={false} />)
  const frame = screen.getByTitle('Frente do card') as HTMLIFrameElement
  const open = vi.spyOn(frame.contentWindow!, 'postMessage').mockImplementation(() => {})
  const stranger = connect(frame, 'id-inventado')
  const own = connect(frame)
  // O documento avisa que foi trocado; a página nova tenta se passar por ele.
  own.onmessage('gone')
  const copycat = connect(frame)
  const doc = frame.srcdoc
  view.rerender(<CardStage {...props} html="segredo" back />)
  for (const port of [stranger, own, copycat]) expect(port.postMessage).not.toHaveBeenCalled()
  expect(open).not.toHaveBeenCalled()
  // O card volta em um documento novo, já no verso.
  expect(frame.srcdoc).not.toBe(doc)
  expect(frame.srcdoc).toContain('segredo')
})

/** Mostra na tela os avisos que o app exibiria, com o botão de desfazer de cada um. */
function Toasts() {
  return <>{useToastItems().map(t => <div key={t.id}><p>{t.message}</p>
    {t.undo && <button onClick={t.undo}>Desfazer pelo aviso</button>}</div>)}</>
}

/** Espera o botão ficar liberado: um aviso pode aparecer antes de a gravação terminar de destravar a tela. */
async function free(text: string) {
  return waitFor(() => {
    const button = screen.getByText(text).closest('button')!
    expect(button.disabled).toBe(false)
    return button
  })
}

/** Revela a resposta e avalia o card atual como "Bom". */
async function answer() {
  await screen.findByTitle('Frente do card')
  await free('Mostrar resposta')
  fireEvent.keyDown(window, { key: ' ' })
  await free('Bom')
  fireEvent.keyDown(window, { key: '3' })
  await act(async () => {})
}

it('usa o reps devolvido pela revisão quando o mesmo card volta na sessão', async () => {
  vi.spyOn(cardsApi, 'queue').mockResolvedValue({ ...queue, items: [item, { ...item }] })
  const review = vi.spyOn(cardsApi, 'review').mockResolvedValue({ card: { ...item.card, reps: 2 }, leech: false, idempotent_replay: false })
  vi.spyOn(overdrive, 'reward').mockResolvedValue()
  render(<MemoryRouter><ReviewScreen mode="normal" /></MemoryRouter>)
  await answer()
  // O card volta pela frente, sem a resposta à mostra.
  await answer()
  expect(review.mock.calls.map(([body]) => body.expected_reps)).toEqual([1, 2])
})

it.each([['na primeira tentativa', false], ['no reenvio após falha de rede', true]])('no 409 %s, descarta o pedido, avisa e recarrega a fila', async (_, offline) => {
  const fresh = { ...item, card: { ...item.card, reps: 2 } }
  const load = vi.spyOn(cardsApi, 'queue').mockResolvedValueOnce(queue).mockResolvedValue({ ...queue, items: [fresh] })
  const review = vi.spyOn(cardsApi, 'review')
  if (offline) review.mockRejectedValueOnce(new Error())
  review.mockRejectedValueOnce(new ApiError('conflito', 409))
    .mockResolvedValue({ card: { ...item.card, reps: 3 }, leech: false, idempotent_replay: false })
  vi.spyOn(overdrive, 'reward').mockResolvedValue()
  render(<MemoryRouter><Toasts /><ReviewScreen mode="normal" /></MemoryRouter>)
  await answer()
  if (offline) {
    fireEvent.click(await free('Tentar registrar de novo'))
  }
  await waitFor(() => expect(load).toHaveBeenCalledTimes(2))
  expect(await screen.findByText(/já foi respondido em outro lugar/)).toBeTruthy()
  if (offline) expect(review.mock.calls[1][0]).toEqual(review.mock.calls[0][0])
  expect(screen.queryByText('Tentar registrar de novo')).toBeNull()
  // O aviso da falha anterior sai de cena: só o conflito explica o que houve.
  expect(screen.queryByText(/Não foi possível salvar/)).toBeNull()
  copy()
  // A próxima resposta é um pedido novo, com o reps atualizado.
  await answer()
  const refused = review.mock.calls[offline ? 1 : 0][0]
  const next = review.mock.lastCall![0]
  expect(next.expected_reps).toBe(2)
  expect(next.client_rev_id).not.toBe(refused.client_rev_id)
  expect(await screen.findByLabelText('Bloco concluído')).toBeTruthy()
})

it('explica o 409 mesmo para quem já saiu da revisão', async () => {
  vi.spyOn(cardsApi, 'queue').mockResolvedValue(queue)
  let fail = (_: Error) => {}
  vi.spyOn(cardsApi, 'review').mockReturnValue(new Promise((_, reject) => { fail = reject }))
  vi.spyOn(overdrive, 'reward').mockResolvedValue()
  render(<Toasts />)
  const view = render(<MemoryRouter><ReviewScreen mode="normal" /></MemoryRouter>)
  await answer()
  view.unmount()
  await act(async () => fail(new ApiError('conflito', 409)))
  expect(screen.getByText(/já foi respondido em outro lugar/)).toBeTruthy()
  expect(screen.queryByText(/Não foi possível confirmar/)).toBeNull()
})

const second: Item = { ...item, card_id: 8, note_id: 12 }
const saved = { card: { ...item.card, reps: 2 }, leech: false, idempotent_replay: false }
const undoButton = () => screen.getByText(/^Desfazer(?! pelo aviso)/).closest('button')!
/** Identificador enviado na revisão de número `n`: é ele que o Desfazer precisa repetir. */
const revId = (review: { mock: { calls: [Review][] } }, n: number) => review.mock.calls[n][0].client_rev_id
const undoEnabled = (on: boolean) => waitFor(() => expect(undoButton().disabled).toBe(!on))

it.each([['um 409', new ApiError('conflito', 409)], ['uma falha de rede', new Error()]])('%s não tira o Desfazer da revisão anterior', async (_, failure) => {
  vi.spyOn(cardsApi, 'queue').mockResolvedValue({ ...queue, items: [item, second] })
  const review = vi.spyOn(cardsApi, 'review').mockResolvedValueOnce(saved).mockRejectedValue(failure)
  const undo = vi.spyOn(cardsApi, 'undo').mockResolvedValue({})
  vi.spyOn(overdrive, 'reward').mockResolvedValue()
  render(<MemoryRouter><Toasts /><ReviewScreen mode="normal" /></MemoryRouter>)
  await answer()
  await answer()
  await undoEnabled(true)
  expect(screen.getByText('Desfazer pelo aviso')).toBeTruthy()
  fireEvent.keyDown(window, { key: 'z', ctrlKey: true })
  await waitFor(() => expect(undo.mock.calls).toEqual([[7, revId(review, 0)]]))
  await screen.findByTitle('Frente do card')
  // O pedido que falhou não fica preso na tela depois de voltar.
  expect(screen.queryByText('Tentar registrar de novo')).toBeNull()
  expect(await screen.findByTitle('Frente do card')).toBeTruthy()
})

it.each([
  ['-', 'bury', [['cards', 7], ['cards', 7, false]]],
  ['@', 'suspend', [['cards', 7], ['cards', 7, false]]],
  // Na nota, só voltam os cards que esta ação mudou; irmãos já enterrados antes ficam como estavam.
  ['=', 'bury', [['notes', 11], ['cards', 7, false], ['cards', 9, false]]],
  ['!', 'suspend', [['notes', 11], ['cards', 7, false], ['cards', 9, false]]],
] as const)('a ação "%s" oferece Desfazer no aviso', async (key, method, calls) => {
  const load = vi.spyOn(cardsApi, 'queue').mockResolvedValue(queue)
  const change = vi.spyOn(cardsApi, method).mockResolvedValue({ affected_card_ids: [7, 9] })
  render(<MemoryRouter><Toasts /><ReviewScreen mode="normal" /></MemoryRouter>)
  await screen.findByTitle('Frente do card')
  fireEvent.keyDown(window, { key })
  fireEvent.click(await screen.findByText('Desfazer pelo aviso'))
  await waitFor(() => expect(load).toHaveBeenCalledTimes(3))
  expect(change.mock.calls).toEqual(calls)
  expect(await screen.findByTitle('Frente do card')).toBeTruthy()
  expect(screen.getByText('Desfeito.')).toBeTruthy()
  await undoEnabled(false)
})

it('desfaz a bandeira voltando à anterior, sem recarregar nem virar o card', async () => {
  const load = vi.spyOn(cardsApi, 'queue').mockResolvedValue({ ...queue, items: [{ ...item, card: { ...item.card, flag: 2 } }] })
  const flag = vi.spyOn(cardsApi, 'flag').mockResolvedValue({})
  render(<MemoryRouter><Toasts /><ReviewScreen mode="normal" /></MemoryRouter>)
  await screen.findByTitle('Frente do card')
  fireEvent.keyDown(window, { key: ' ' })
  fireEvent.keyDown(window, { key: '5', ctrlKey: true })
  await screen.findByText(/Bandeira 5/)
  fireEvent.click(screen.getByText('Desfazer pelo aviso'))
  await screen.findByText(/Bandeira 2/)
  expect(flag.mock.calls).toEqual([[7, 5], [7, 2]])
  expect(screen.getByText('Desfeito.')).toBeTruthy()
  expect(screen.getByTitle('Verso do card')).toBeTruthy()
  expect(load).toHaveBeenCalledTimes(1)
})

it('Ctrl+Z desfaz da ação mais recente para a mais antiga', async () => {
  vi.spyOn(cardsApi, 'queue').mockResolvedValue({ ...queue, items: [item, second] })
  const review = vi.spyOn(cardsApi, 'review').mockResolvedValue(saved)
  const undo = vi.spyOn(cardsApi, 'undo').mockResolvedValue({})
  const bury = vi.spyOn(cardsApi, 'bury').mockResolvedValue({})
  vi.spyOn(overdrive, 'reward').mockResolvedValue()
  render(<MemoryRouter><ReviewScreen mode="normal" /></MemoryRouter>)
  await answer()
  await screen.findByTitle('Frente do card')
  await undoEnabled(true)
  fireEvent.keyDown(window, { key: '-' })
  await waitFor(() => expect(bury).toHaveBeenCalledTimes(1))
  await screen.findByTitle('Frente do card')
  await undoEnabled(true)
  fireEvent.keyDown(window, { key: 'z', ctrlKey: true })
  await waitFor(() => expect(bury.mock.calls).toEqual([['cards', 8], ['cards', 8, false]]))
  expect(undo).not.toHaveBeenCalled()
  await screen.findByTitle('Frente do card')
  await undoEnabled(true)
  fireEvent.keyDown(window, { key: 'z', ctrlKey: true })
  await waitFor(() => expect(undo).toHaveBeenCalledWith(7, revId(review, 0)))
})

it('envia o card e o identificador da revisão ao servidor', async () => {
  const post = vi.spyOn(api, 'post').mockResolvedValue({})
  await cardsApi.undo(7, 'id-da-revisao')
  expect(post).toHaveBeenCalledWith('/api/kurisu/cards/review/undo', { card_id: 7, client_rev_id: 'id-da-revisao' })
})

/** As três formas de pedir o Desfazer. */
const undoWays: [string, () => void][] = [
  ['botão', () => { fireEvent.click(undoButton()) }],
  ['aviso', () => { fireEvent.click(screen.getByText('Desfazer pelo aviso')) }],
  ['Ctrl+Z', () => { fireEvent.keyDown(window, { key: 'z', ctrlKey: true }) }],
]

it.each(undoWays)('repete o Desfazer pelo %s com o mesmo identificador após falha de rede', async (_, press) => {
  vi.spyOn(cardsApi, 'queue').mockResolvedValue({ ...queue, items: [item, second] })
  const review = vi.spyOn(cardsApi, 'review').mockResolvedValue(saved)
  // O primeiro pedido chegou ao servidor, mas a resposta se perdeu; o segundo volta como repetição.
  const undo = vi.spyOn(cardsApi, 'undo').mockRejectedValueOnce(new Error()).mockResolvedValue({ duplicate: true })
  vi.spyOn(overdrive, 'reward').mockResolvedValue()
  render(<MemoryRouter><Toasts /><ReviewScreen mode="normal" /></MemoryRouter>)
  await answer()
  await undoEnabled(true)
  press()
  await screen.findByText(/Não foi possível desfazer/)
  await undoEnabled(true)
  press()
  await screen.findByText('Desfeito.')
  const call = [7, revId(review, 0)]
  expect(undo.mock.calls).toEqual([call, call])
  await undoEnabled(false)
})

it.each(undoWays)('no 409 do Desfazer pelo %s, solta só as revisões daquele card e atualiza a fila', async (_, press) => {
  // Fila: o card 8, o 7 e o 7 de novo. Depois da recarga, o servidor manda um card novo.
  const load = vi.spyOn(cardsApi, 'queue').mockResolvedValueOnce({ ...queue, items: [second, item, { ...item }, second] })
    .mockResolvedValue({ ...queue, items: [{ ...item, card_id: 9 }] })
  const review = vi.spyOn(cardsApi, 'review').mockResolvedValue(saved)
  const undo = vi.spyOn(cardsApi, 'undo').mockRejectedValueOnce(new ApiError('mudou', 409)).mockResolvedValue({})
  vi.spyOn(overdrive, 'reward').mockResolvedValue()
  render(<MemoryRouter><Toasts /><ReviewScreen mode="normal" /></MemoryRouter>)
  await answer()
  await answer()
  await answer()
  await undoEnabled(true)
  press()
  await screen.findByText(/Este card mudou em outro lugar, está tudo certo/)
  await waitFor(() => expect(load).toHaveBeenCalledTimes(2))
  await screen.findByTitle('Frente do card')
  expect(screen.queryByText('Desfeito.')).toBeNull()
  expect(screen.queryByText('Desfazer pelo aviso')).toBeNull()
  // Nada foi desfeito, então o progresso do bloco continua em três respostas.
  expect(screen.getByText('4 / 4')).toBeTruthy()
  copy()
  // As duas revisões do 7 saíram do histórico; a do 8 ainda pode ser desfeita.
  await undoEnabled(true)
  fireEvent.click(undoButton())
  await screen.findByText('Desfeito.')
  expect(undo.mock.calls).toEqual([[7, revId(review, 2)], [8, revId(review, 0)]])
  await undoEnabled(false)
})

it('no 409 do Desfazer com o bloco completo, continua na tela de conclusão', async () => {
  vi.spyOn(cardsApi, 'queue').mockResolvedValue({ ...queue, mode: 'low_energy', low_energy_batch_size: 1, items: [item, second] })
  vi.spyOn(cardsApi, 'review').mockResolvedValue(saved)
  vi.spyOn(cardsApi, 'undo').mockRejectedValue(new ApiError('mudou', 409))
  vi.spyOn(overdrive, 'reward').mockResolvedValue()
  render(<MemoryRouter><Toasts /><ReviewScreen mode="low_energy" /></MemoryRouter>)
  await answer()
  await screen.findByLabelText('Bloco concluído')
  await undoEnabled(true)
  fireEvent.click(undoButton())
  await screen.findByText(/Este card mudou em outro lugar/)
  await undoEnabled(false)
  expect(await screen.findByLabelText('Bloco concluído')).toBeTruthy()
  expect(screen.queryByTitle('Frente do card')).toBeNull()
})

it('no 409 do Desfazer, descarta a resposta pendente de outro card antes de mostrar a fila nova', async () => {
  vi.spyOn(cardsApi, 'queue').mockResolvedValue({ ...queue, items: [item, second] })
  vi.spyOn(cardsApi, 'review').mockResolvedValueOnce(saved).mockRejectedValue(new Error())
  vi.spyOn(cardsApi, 'undo').mockRejectedValue(new ApiError('mudou', 409))
  vi.spyOn(overdrive, 'reward').mockResolvedValue()
  render(<MemoryRouter><Toasts /><ReviewScreen mode="normal" /></MemoryRouter>)
  await answer()
  await answer()
  await free('Tentar registrar de novo')
  fireEvent.click(undoButton())
  await free('Mostrar resposta')
  expect(screen.queryByText('Tentar registrar de novo')).toBeNull()
})

it('no 404 do Desfazer, solta só aquela revisão e atualiza a fila', async () => {
  const load = vi.spyOn(cardsApi, 'queue').mockResolvedValue({ ...queue, items: [item, { ...item }, second] })
  const review = vi.spyOn(cardsApi, 'review').mockResolvedValue(saved)
  const undo = vi.spyOn(cardsApi, 'undo').mockRejectedValueOnce(new ApiError('não existe', 404)).mockResolvedValue({})
  vi.spyOn(overdrive, 'reward').mockResolvedValue()
  render(<MemoryRouter><Toasts /><ReviewScreen mode="normal" /></MemoryRouter>)
  await answer()
  await answer()
  await undoEnabled(true)
  fireEvent.click(undoButton())
  await screen.findByText(/Não dá mais para desfazer esta resposta, está tudo certo/)
  await waitFor(() => expect(load).toHaveBeenCalledTimes(2))
  await undoEnabled(true)
  fireEvent.click(undoButton())
  await screen.findByText('Desfeito.')
  expect(undo.mock.calls).toEqual([[7, revId(review, 1)], [7, revId(review, 0)]])
})

it('ainda oferece Desfazer a quem saiu da revisão antes de a gravação terminar', async () => {
  const load = vi.spyOn(cardsApi, 'queue').mockResolvedValue(queue)
  let finish = () => {}
  const review = vi.spyOn(cardsApi, 'review').mockReturnValue(new Promise(resolve => { finish = () => resolve(saved) }))
  const undo = vi.spyOn(cardsApi, 'undo').mockResolvedValue({})
  vi.spyOn(overdrive, 'reward').mockResolvedValue()
  render(<Toasts />)
  const view = render(<MemoryRouter><ReviewScreen mode="normal" /></MemoryRouter>)
  await answer()
  view.unmount()
  await act(async () => finish())
  fireEvent.click(screen.getByText('Desfazer pelo aviso'))
  await screen.findByText('Desfeito.')
  expect(undo).toHaveBeenCalledWith(7, revId(review, 0))
  expect(load).toHaveBeenCalledTimes(1)
})

it('o tipo Review exige expected_reps', () => {
  // @ts-expect-error o build falha aqui se o campo voltar a ser opcional
  const incomplete: Review = { card_id: 7, client_rev_id: 'id', duration_ms: 0, rating: 3 }
  expect(incomplete).not.toHaveProperty('expected_reps')
})

it.each([['na tela', false], ['depois de sair', true]])('no 409 %s, tira do histórico só as revisões do card respondido em outro lugar', async (_, leave) => {
  // Fila: o card 8, o 7 e o 7 de novo. A segunda resposta ao 7 encontra o conflito.
  vi.spyOn(cardsApi, 'queue').mockResolvedValue({ ...queue, items: [second, item, { ...item }] })
  let conflict = (_: Error) => {}
  const review = vi.spyOn(cardsApi, 'review').mockResolvedValueOnce(saved).mockResolvedValueOnce(saved)
    .mockReturnValue(new Promise((_, reject) => { conflict = reject }))
  const undo = vi.spyOn(cardsApi, 'undo').mockResolvedValue({})
  vi.spyOn(overdrive, 'reward').mockResolvedValue()
  render(<Toasts />)
  const view = render(<MemoryRouter><ReviewScreen mode="normal" /></MemoryRouter>)
  await answer()
  await answer()
  await answer()
  if (leave) view.unmount()
  await act(async () => conflict(new ApiError('conflito', 409)))
  // A resposta daqui ao 7 deixou de ser a última: o servidor recusaria, então a oferta some e a pessoa fica sabendo.
  expect(await screen.findByText(/resposta anterior a ele não pode mais ser desfeita/)).toBeTruthy()
  expect(screen.queryByText('Desfazer pelo aviso')).toBeNull()
  if (leave) return
  await undoEnabled(true)
  fireEvent.click(undoButton())
  await waitFor(() => expect(undo.mock.calls).toEqual([[8, revId(review, 0)]]))
  await undoEnabled(false)
})

it('Ctrl+Z ou Desfazer durante a gravação não consome o aviso', async () => {
  vi.spyOn(cardsApi, 'queue').mockResolvedValue({ ...queue, items: [item, second] })
  let fail = (_: Error) => {}
  const review = vi.spyOn(cardsApi, 'review').mockResolvedValueOnce(saved).mockReturnValue(new Promise((_, reject) => { fail = reject }))
  const undo = vi.spyOn(cardsApi, 'undo').mockResolvedValue({})
  vi.spyOn(overdrive, 'reward').mockResolvedValue()
  // Avisos e atalho reais: o botão do aviso e o Ctrl+Z do app fecham o aviso depois de chamar o desfazer.
  render(<MemoryRouter><ToastHost /><ReviewScreen mode="normal" /></MemoryRouter>)
  await answer()
  await answer()
  const offered = () => document.querySelector('.ds-toast button[title^=Desfazer]')
  act(() => { undoLast() })
  expect(offered()).toBeTruthy()
  fireEvent.click(offered()!)
  expect(offered()).toBeTruthy()
  expect(document.querySelectorAll('.ds-toast')).toHaveLength(1)
  expect(undo).not.toHaveBeenCalled()
  // Quando a gravação termina, o mesmo aviso desfaz de verdade.
  await act(async () => fail(new Error()))
  await free('Tentar registrar de novo')
  fireEvent.click(offered()!)
  await waitFor(() => expect(undo.mock.calls).toEqual([[7, revId(review, 0)]]))
  await screen.findByText('Desfeito.')
})

it('avisa que espalhar o acumulado não tem volta antes de gravar', async () => {
  vi.spyOn(cardsApi, 'decks').mockResolvedValue({ decks: [deck] })
  vi.spyOn(cardsApi, 'recovery').mockResolvedValue({ options: [], has_backlog: true })
  const smooth = vi.spyOn(cardsApi, 'smooth').mockResolvedValue({ applied: true, total: 1 })
  render(<MemoryRouter><DecksScreen /><ConfirmHost /></MemoryRouter>)
  fireEvent.click(await screen.findByText('Espalhar acumulado'))
  expect(await screen.findByText(/Isso não tem volta/)).toBeTruthy()
  expect(smooth).not.toHaveBeenCalled()
  fireEvent.click(screen.getByText('Distribuir revisões'))
  await waitFor(() => expect(smooth).toHaveBeenCalledWith(true))
})

it('Praticar abre o quadro sobre o card, silencia os atalhos e fecha com Esc', async () => {
  vi.spyOn(cardsApi, 'queue').mockResolvedValue(queue)
  const review = vi.spyOn(cardsApi, 'review')
  render(<MemoryRouter><ReviewScreen mode="normal" /></MemoryRouter>)
  await screen.findByTitle('Frente do card')
  const open = screen.getByRole('button', { name: 'Praticar' })
  fireEvent.click(open)
  const board = await screen.findByRole('dialog', { name: 'Quadro para praticar' })
  expect(board.parentElement!.matches('.kc-stage.kc-board-host')).toBe(true)
  expect(open.getAttribute('aria-pressed')).toBe('true')
  fireEvent.keyDown(board, { key: ' ' })
  expect(screen.queryByTitle('Verso do card')).toBeNull()
  // Dá para virar o card com o quadro aberto e comparar o traço.
  fireEvent.click(screen.getByRole('button', { name: 'Mostrar resposta' }))
  await screen.findByTitle('Verso do card')
  expect(screen.getByRole('dialog', { name: 'Quadro para praticar' })).toBeTruthy()
  fireEvent.keyDown(board, { key: '3' })
  expect(review).not.toHaveBeenCalled()
  fireEvent.keyDown(board, { key: 'Escape' })
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
})
