// @vitest-environment jsdom
// "Carta para mim no futuro" na tela: escolher a data, lacrar e desfazer, carta escondida, abrir antes,
// rasgar e desfazer, e o link do aviso. A API é simulada; o shell e os componentes são os de verdade.

import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ShellRouter } from '../../design/test-router'
import { mockLayoutApis, mockMatchMedia } from '../../design/test-utils'
import { __resetToasts } from '../../design/headless/toast'
import { ConfirmHost, ToastHost } from '../../design'
import { ApiError } from '../../lib/api'
import { parseDeepLink } from '../../lib/deepLink'
import type { Letter } from './types'

const api = vi.hoisted(() => ({
  page: vi.fn(), ensurePage: vi.fn(), entries: vi.fn(), emotionLogs: vi.fn(), letters: vi.fn(), allLetters: vi.fn(), letter: vi.fn(),
  getCounsel: vi.fn(), refProviders: vi.fn(), refSearch: vi.fn(), suggestPeople: vi.fn(), listEmotions: vi.fn(), unsaidOfDay: vi.fn(),
  createLetter: vi.fn(), updateLetter: vi.fn(), sealLetter: vi.fn(), unsealLetter: vi.fn(), openLetter: vi.fn(),
  deleteLetter: vi.fn(), restoreLetter: vi.fn(),
}))
vi.mock('./violetApi', () => ({ violetApi: api, qs: () => '' }))
vi.mock('../kaguya/api', () => ({ kaguyaApi: { createTask: vi.fn() } }))
vi.mock('../komi/komiApi', () => ({ komiApi: { create: vi.fn() } }))

import { LetterComposer } from './components/LetterComposer'
import { LetterCard } from './components/LetterCard'
import { addMonthsISO } from './lib/letters'
import { routeFromHash } from './lib/routes'
import { VioletShell } from './VioletShell'

const letter = (extra: Partial<Letter> = {}): Letter => ({
  id: 7, page_id: 9, date: '2026-08-31', recipient: 'Eu do futuro', title: 'Para depois', body: 'segredo guardado', font: 'normal',
  status: 'draft', sealed_at: null, created_at: '2026-08-31T12:00:00-03:00', updated_at: null, people: [],
  deliver_on: null, opened_at: null, hidden: false, ...extra,
})
// Carta lacrada e escondida: o servidor manda o corpo vazio.
const hidden = () => letter({ status: 'sealed', sealed_at: '2026-08-31T12:00:00-03:00', deliver_on: '2026-09-30', hidden: true, body: '' })

beforeAll(() => { mockMatchMedia(false); mockLayoutApis() })
beforeEach(() => {
  // Só o relógio de data é falso (os temporizadores continuam reais): "hoje" é 31/08/2026.
  vi.useFakeTimers({ toFake: ['Date'] })
  vi.setSystemTime(new Date(2026, 7, 31, 22, 30))
  Object.values(api).forEach((m) => m.mockReset())
  api.ensurePage.mockResolvedValue({ page: { id: 9 }, bullets: [] })
  api.createLetter.mockImplementation(async (b: object) => ({ status: 'ok', letter: letter(b as Partial<Letter>) }))
  api.updateLetter.mockImplementation(async (_id: number, b: object) => ({ status: 'ok', letter: letter(b as Partial<Letter>) }))
  api.sealLetter.mockResolvedValue({ status: 'ok', letter: hidden() })
  api.unsealLetter.mockResolvedValue({ status: 'ok', letter: letter() })
  api.openLetter.mockResolvedValue({ status: 'ok', letter: letter({ status: 'sealed' }) })
  api.deleteLetter.mockResolvedValue({ status: 'ok' })
  api.restoreLetter.mockResolvedValue({ status: 'ok', letter: letter() })
  api.letter.mockResolvedValue({ status: 'ok', letter: hidden() })
  api.allLetters.mockResolvedValue([])
  api.suggestPeople.mockResolvedValue({ status: 'ok', people: [] })
  api.refProviders.mockResolvedValue([])
  window.location.hash = ''
})
afterEach(() => { cleanup(); __resetToasts(); localStorage.clear(); vi.useRealTimers() })

// Compositor sozinho, com os hospedeiros de aviso e de confirmação que o shell teria.
const compose = (existing: Letter | null = null) => {
  const user = userEvent.setup()
  const onSaved = vi.fn()
  render(<><LetterComposer date="2026-08-31" letter={existing} defaultFont="normal" onClose={() => undefined} onSaved={onSaved} /><ToastHost /><ConfirmHost /></>)
  return { user, onSaved }
}
const write = async (user: ReturnType<typeof userEvent.setup>) => user.type(screen.getByLabelText('Corpo da carta'), 'oi')
const save = (user: ReturnType<typeof userEvent.setup>) => user.click(screen.getByRole('button', { name: /salvar rascunho/i }))
const open = (hash: string) => {
  window.location.hash = hash
  const user = userEvent.setup()
  render(<ShellRouter base="/violet"><VioletShell /></ShellRouter>)
  return user
}

describe('datas e link', () => {
  it('soma meses sem estourar o fim do mês', () => {
    expect(addMonthsISO('2026-08-31', 1)).toBe('2026-09-30')
    expect(addMonthsISO('2026-08-31', 6)).toBe('2027-02-28')
    expect(addMonthsISO('2027-08-31', 6)).toBe('2028-02-29')
    expect(addMonthsISO('2026-08-31', 12)).toBe('2027-08-31')
  })
  it('o link do aviso abre a carta', () => {
    expect(parseDeepLink('makima://violet/carta/7')).toBe('/violet/carta/7')
    expect(routeFromHash('carta/7')).toEqual({ view: 'letters', letterId: 7 })
  })
})

describe('compositor', () => {
  it('com o controle desligado salva deliver_on null', async () => {
    const { user } = compose()
    expect(screen.getByRole('switch', { name: 'Pra mim no futuro' }).getAttribute('aria-checked')).toBe('false')
    await user.type(screen.getByPlaceholderText('Para quem é?'), 'Bia')
    await write(user)
    await save(user)
    await waitFor(() => expect(api.createLetter).toHaveBeenCalledWith(expect.objectContaining({ deliver_on: null, recipient: 'Bia' })))
  })

  it('ligado preenche o Para e 1 mês a partir de 31/08 cai em 30/09', async () => {
    const { user } = compose()
    await user.click(screen.getByRole('switch', { name: 'Pra mim no futuro' }))
    expect((screen.getByPlaceholderText('Para quem é?') as HTMLInputElement).value).toBe('Eu do futuro')
    for (const name of ['1 mês', '6 meses', '1 ano', 'Outra data']) expect(screen.getByRole('button', { name })).toBeTruthy()
    expect(screen.getByText('Chega em 30/09/2026.')).toBeTruthy()
    await write(user)
    await save(user)
    await waitFor(() => expect(api.createLetter).toHaveBeenCalledWith(expect.objectContaining({ deliver_on: '2026-09-30', recipient: 'Eu do futuro' })))
  })

  it('não troca um Para já escrito, e desligar tira o que ele mesmo preencheu', async () => {
    const { user } = compose()
    const para = screen.getByPlaceholderText('Para quem é?') as HTMLInputElement
    const toggle = screen.getByRole('switch', { name: 'Pra mim no futuro' })
    await user.click(toggle)
    await user.click(toggle)
    expect(para.value).toBe('')
    await user.type(para, 'Bia')
    await user.click(toggle)
    expect(para.value).toBe('Bia')
  })

  it('outra data sem escolher o dia não envia', async () => {
    const { user } = compose()
    await user.click(screen.getByRole('switch', { name: 'Pra mim no futuro' }))
    await user.click(screen.getByRole('button', { name: 'Outra data' }))
    await write(user)
    await save(user)
    expect((await screen.findByRole('alert')).textContent).toBe('Escolha uma data depois de hoje.')
    expect(api.createLetter).not.toHaveBeenCalled()
  })

  it('rascunho que já tinha data: desligar limpa (deliver_on null)', async () => {
    const { user } = compose(letter({ deliver_on: '2026-12-01' }))
    expect(screen.getByRole('switch', { name: 'Pra mim no futuro' }).getAttribute('aria-checked')).toBe('true')
    expect(screen.getByText('Chega em 01/12/2026.')).toBeTruthy()
    await user.click(screen.getByRole('switch', { name: 'Pra mim no futuro' }))
    await save(user)
    await waitFor(() => expect(api.updateLetter).toHaveBeenCalledWith(7, expect.objectContaining({ deliver_on: null })))
  })

  const sealFuture = async () => {
    const { user } = compose()
    await user.click(screen.getByRole('switch', { name: 'Pra mim no futuro' }))
    await write(user)
    await user.click(screen.getByRole('button', { name: /^lacrar$/i }))
    const dialog = await screen.findByRole('alertdialog')
    expect(dialog.textContent).toContain('30/09/2026')
    await user.click(within(dialog).getByRole('button', { name: 'Lacrar' }))
    await screen.findByText('Carta lacrada.')
    return user
  }

  it('lacrar oferece Desfazer, que chama unseal e avisa as listas', async () => {
    const user = await sealFuture()
    const changed = vi.fn()
    window.addEventListener('violet:letters-changed', changed)
    await user.click(screen.getByRole('button', { name: /desfazer/i }))
    await waitFor(() => expect(api.unsealLetter).toHaveBeenCalledWith(7))
    await waitFor(() => expect(changed).toHaveBeenCalled())
    window.removeEventListener('violet:letters-changed', changed)
  })

  it('falha de rede no Desfazer oferece Desfazer de novo', async () => {
    api.unsealLetter.mockRejectedValueOnce(new TypeError('offline'))
    const user = await sealFuture()
    await user.click(screen.getByRole('button', { name: /desfazer/i }))
    await screen.findByText(/não consegui desfazer/i)
    await user.click(screen.getByRole('button', { name: /desfazer/i }))
    await waitFor(() => expect(api.unsealLetter).toHaveBeenCalledTimes(2))
  })

  it('janela vencida explica o motivo e não insiste', async () => {
    api.unsealLetter.mockRejectedValueOnce(new ApiError('só dá para desfazer até 10 minutos depois', 400))
    const user = await sealFuture()
    await user.click(screen.getByRole('button', { name: /desfazer/i }))
    await screen.findByText('só dá para desfazer até 10 minutos depois')
    expect(screen.queryByRole('button', { name: /desfazer/i })).toBeNull()
  })

  it('se o lacre falhar, tentar de novo não duplica o rascunho', async () => {
    api.sealLetter.mockRejectedValueOnce(new Error('caiu'))
    const { user, onSaved } = compose()
    await user.type(screen.getByPlaceholderText('Para quem é?'), 'Bia')
    await write(user)
    await user.click(screen.getByRole('button', { name: /^lacrar$/i }))
    await user.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Lacrar' }))
    await screen.findByText('caiu')
    // O rascunho já foi gravado: a lista precisa saber dele.
    expect(onSaved).toHaveBeenCalled()
    await save(user)
    await waitFor(() => expect(api.updateLetter).toHaveBeenCalledWith(7, expect.anything()))
    expect(api.createLetter).toHaveBeenCalledTimes(1)
  })
})

describe('carta escondida', () => {
  it('o cartão mostra título e datas, sem corpo', () => {
    render(<LetterCard letter={hidden()} today="2026-08-31" onOpen={() => undefined} />)
    expect(screen.getByText('Para depois')).toBeTruthy()
    expect(screen.getByText('chega em 30/09/2026')).toBeTruthy()
    expect(screen.getByText('escrita em 31/08/2026')).toBeTruthy()
    expect(document.querySelector('.vl-lettercard-body')).toBeNull()
  })

  it('a leitura não tem corpo nem contagem de palavras; abrir antes pede confirmação', async () => {
    const user = open('carta/7')
    const button = await screen.findByRole('button', { name: 'Abrir antes' })
    expect(screen.getByText(/chega em 30\/09\/2026/i)).toBeTruthy()
    expect(document.body.textContent).not.toMatch(/palavra|fonte Normal/i)
    await user.click(button)
    const dialog = await screen.findByRole('alertdialog')
    expect(dialog.textContent).toContain('Abrir agora?')
    expect(dialog.textContent).toContain('Não dá para "desler".')
    await user.click(within(dialog).getByRole('button', { name: 'Esperar' }))
    expect(api.openLetter).not.toHaveBeenCalled()
    api.letter.mockResolvedValue({ status: 'ok', letter: letter({ status: 'sealed' }) })
    await user.click(button)
    await user.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Abrir agora' }))
    await waitFor(() => expect(api.openLetter).toHaveBeenCalledWith(7))
    expect(await screen.findByText('segredo guardado')).toBeTruthy()
  })

  it('rasgar não diz "para sempre" e o Desfazer restaura', async () => {
    const user = open('carta/7')
    await user.click(await screen.findByRole('button', { name: /rasgar/i }))
    const dialog = await screen.findByRole('alertdialog')
    expect(dialog.textContent).not.toContain('para sempre')
    await user.click(within(dialog).getByRole('button', { name: 'Rasgar' }))
    await screen.findByText('Carta rasgada.')
    await waitFor(() => expect(api.allLetters).toHaveBeenCalled())
    const before = api.allLetters.mock.calls.length
    await user.click(screen.getByRole('button', { name: /desfazer/i }))
    await waitFor(() => expect(api.restoreLetter).toHaveBeenCalledWith(7))
    // A lista de cartas é buscada de novo depois de restaurar.
    await waitFor(() => expect(api.allLetters.mock.calls.length).toBeGreaterThan(before))
  })
})

describe('Escrever', () => {
  it('atualiza as cartas do dia quando um Desfazer muda uma delas', async () => {
    api.page.mockResolvedValue({ page: { id: 9, date: '2026-08-31', type_id: 1, dream: null, font: null, num: 1, created_at: null, updated_at: null }, bullets: [] })
    api.emotionLogs.mockResolvedValue([])
    api.unsaidOfDay.mockResolvedValue([])
    api.getCounsel.mockResolvedValue({ counsel: null })
    api.letters.mockResolvedValue([hidden()])
    open('')
    await screen.findByText('chega em 30/09/2026')
    api.letters.mockResolvedValue([letter()])
    window.dispatchEvent(new Event('violet:letters-changed'))
    await screen.findByText('segredo guardado')
  })
})

describe('data do lacre', () => {
  it('usa o dia local, não o dia em UTC', async () => {
    // 01:30 UTC do dia 23 ainda é 22:30 do dia 22 em São Paulo (o fuso dos testes).
    api.letter.mockResolvedValue({ status: 'ok', letter: letter({ status: 'sealed', sealed_at: '2026-12-23T01:30:00+00:00' }) })
    open('carta/7')
    expect((await screen.findByText(/lacrada em/)).textContent).toContain('22 de dezembro')
  })
})

describe('desfazer o lacre na leitura', () => {
  // "Agora" é 31/08/2026 22:30; `minutes` diz há quanto tempo a carta foi lacrada.
  const sealedAgo = (minutes: number, extra: Partial<Letter> = {}) =>
    ({ ...hidden(), sealed_at: new Date(Date.now() - minutes * 60_000).toISOString(), ...extra })
  const read = async (l: Letter) => {
    api.letter.mockResolvedValue({ status: 'ok', letter: l })
    const user = open('carta/7')
    await screen.findByRole('button', { name: /rasgar/i })
    return user
  }

  it('aparece na carta escondida recém-lacrada, chama unseal e busca de novo', async () => {
    const user = await read(sealedAgo(9))
    api.letter.mockResolvedValue({ status: 'ok', letter: letter() })
    await user.click(screen.getByRole('button', { name: 'Desfazer lacre' }))
    await waitFor(() => expect(api.unsealLetter).toHaveBeenCalledWith(7))
    await screen.findByRole('button', { name: /continuar/i })
    expect(screen.queryByRole('button', { name: 'Desfazer lacre' })).toBeNull()
  })

  it('mostra o motivo do servidor quando o prazo passou', async () => {
    api.unsealLetter.mockRejectedValueOnce(new ApiError('passaram os 10 minutos', 400))
    const user = await read(sealedAgo(9))
    const calls = api.letter.mock.calls.length
    await user.click(screen.getByRole('button', { name: 'Desfazer lacre' }))
    await screen.findByText('passaram os 10 minutos')
    await waitFor(() => expect(api.letter.mock.calls.length).toBeGreaterThan(calls))
  })

  it('não aparece depois de 10 minutos nem em carta sem data', async () => {
    await read(sealedAgo(11))
    expect(screen.queryByRole('button', { name: 'Desfazer lacre' })).toBeNull()
    cleanup()
    await read(sealedAgo(1, { deliver_on: null, hidden: false, body: 'aberta' }))
    expect(screen.queryByRole('button', { name: 'Desfazer lacre' })).toBeNull()
  })
})

describe('lacre que falha num dia ainda sem página', () => {
  it('o compositor continua com o texto e o erro, e não duplica o rascunho', async () => {
    api.page.mockResolvedValue({ page: { id: null, date: '2026-08-31', type_id: 1, dream: null, font: null, num: 1, created_at: null, updated_at: null }, bullets: [] })
    api.emotionLogs.mockResolvedValue([])
    api.letters.mockResolvedValue([])
    api.unsaidOfDay.mockResolvedValue([])
    api.getCounsel.mockResolvedValue({ counsel: null })
    api.sealLetter.mockRejectedValueOnce(new Error('caiu'))
    const user = open('')
    await user.click(await screen.findByRole('button', { name: 'Escrever uma carta' }))
    await user.type(screen.getByPlaceholderText('Para quem é?'), 'Bia')
    await write(user)
    await user.click(screen.getByRole('button', { name: /^lacrar$/i }))
    await user.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Lacrar' }))
    await screen.findByText('caiu')
    // Espera um eventual recarregamento acontecer antes de conferir que o formulário sobreviveu.
    await new Promise((r) => setTimeout(r, 50))
    expect((screen.getByLabelText('Corpo da carta') as HTMLTextAreaElement).value).toBe('oi')
    expect(screen.getByText('caiu')).toBeTruthy()
    await save(user)
    await waitFor(() => expect(api.updateLetter).toHaveBeenCalledWith(7, expect.anything()))
    expect(api.createLetter).toHaveBeenCalledTimes(1)
  })
})
