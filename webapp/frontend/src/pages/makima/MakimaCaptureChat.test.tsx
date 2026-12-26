// @vitest-environment jsdom
// Chat com a Makima (o campo de registrar é testado em src/quick)
// (texto formatado, cartões em português, Enter no celular, Parar, histórico que não some, erro e desligado).

import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ShellRouter } from '../../design/test-router'
import { mockLayoutApis, mockMatchMedia, setMockWidth } from '../../design/test-utils'
import { __resetToasts } from '../../design/headless/toast'
import type { ChatMessage, TodayPayload } from './types'

const api = vi.hoisted(() => ({
  today: vi.fn(), summary: vi.fn(), search: vi.fn(),
  sessions: vi.fn(), chatStatus: vi.fn(), chatHistory: vi.fn(), chatClear: vi.fn(), chatStream: vi.fn(), chatThreadOpen: vi.fn(),
}))
vi.mock('./makimaApi', () => ({ makimaApi: api }))

import { MakimaShell } from './MakimaShell'
import { __resetChatCache } from './screens/Chat'

const EMPTY_DAY: TodayPayload = { date: '2026-11-15', now: { focus: null, next: null }, attention: [], numbers: {} }
const setCoarse = (on: boolean) => Object.defineProperty(window, 'matchMedia', {
  writable: true, configurable: true,
  value: (q: string) => ({ matches: on && q.includes('pointer: coarse'), media: q, onchange: null, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {}, dispatchEvent: () => false }),
})

beforeAll(() => { mockMatchMedia(false); mockLayoutApis() })
beforeEach(() => {
  Object.values(api).forEach((m) => m.mockReset())
  __resetChatCache()
  api.today.mockResolvedValue(EMPTY_DAY)
  api.summary.mockResolvedValue({})
  api.sessions.mockResolvedValue({ sessions: [] })
  api.chatStatus.mockResolvedValue({ enabled: true })
  api.chatHistory.mockResolvedValue({ messages: [] })
})
afterEach(() => { cleanup(); __resetToasts(); localStorage.clear(); setMockWidth(1200); window.location.hash = ''; mockMatchMedia(false) })

const open = (hash = '') => {
  window.location.hash = hash
  const user = userEvent.setup()
  render(<ShellRouter base="/"><MakimaShell /></ShellRouter>)
  return user
}

it('o campo de registrar continua disponível quando o painel do dia falha', async () => {
  api.today.mockRejectedValue(new Error('rede'))
  open()
  expect(await screen.findByLabelText('O que você quer registrar?')).toBeTruthy()
  expect(await screen.findByRole('button', { name: 'Tentar de novo' })).toBeTruthy()
})

describe('chat com a Makima', () => {
  const typeIn = async (user: ReturnType<typeof userEvent.setup>, text: string) => user.type(await screen.findByLabelText('Mensagem para a Makima'), text)

  it('desligado mostra estado vazio explicando', async () => {
    api.chatStatus.mockResolvedValue({ enabled: false })
    open('#conversar')
    expect(await screen.findByText('O chat ainda não está ligado')).toBeTruthy()
  })

  it('a resposta chega formatada (negrito e lista), sem asteriscos crus', async () => {
    const hist: ChatMessage[] = [
      { id: 1, role: 'user', content: 'quanto sobra?', actions: [], created_at: '2026-11-15T17:05:00.000Z' },
      { id: 2, role: 'assistant', content: 'Você tem **R$ 1.240** livres.\n- um\n- dois', actions: [], created_at: '2026-11-15T17:05:09.000Z' },
    ]
    api.chatHistory.mockResolvedValue({ messages: hist })
    open('#conversar')
    const log = await screen.findByRole('log')
    await waitFor(() => expect(within(log).getByText('R$ 1.240')).toBeTruthy())
    expect(within(log).getByText('R$ 1.240').tagName).toBe('STRONG')
    expect(within(log).getAllByRole('listitem')).toHaveLength(2)
    expect(log.textContent).not.toContain('**')
    expect(log.querySelectorAll('time').length).toBeGreaterThan(0)
  })

  it('responde em tempo real, com o cartão em português, e a conversa NÃO volta ao histórico antigo ao terminar', async () => {
    api.chatHistory.mockResolvedValue({ messages: [{ id: 1, role: 'assistant', content: 'Oi! Como posso ajudar?', actions: [] }] })
    api.chatStream.mockImplementation(async (_msg: string, h: any) => {
      h.onDelta('Lancei ')
      h.onAction({ state: 'confirmed', agent: 'nami', tool: 'create_transaction', label: 'Create transaction' })
      h.onDelta('R$ 32.')
      h.onDone()
    })
    const user = open('#conversar')
    expect(await screen.findByText('Oi! Como posso ajudar?')).toBeTruthy()
    await typeIn(user, 'lança 32 no ifood')
    await user.click(screen.getByRole('button', { name: 'Enviar' }))
    expect(await screen.findByText('Lancei R$ 32.')).toBeTruthy()
    expect(screen.getByText('Lançou uma transação')).toBeTruthy()
    expect(screen.getByText('Abrir Nami')).toBeTruthy()
    expect(screen.queryByText(/Create transaction/)).toBeNull()
    // o bug que existiu: ao terminar, o histórico antigo sobrescrevia as mensagens novas
    await new Promise((r) => setTimeout(r, 30))
    expect(screen.getByText('lança 32 no ifood')).toBeTruthy()
    expect(screen.getByText('Lancei R$ 32.')).toBeTruthy()
  })

  it('no computador Enter envia; no celular Enter quebra a linha e só o botão envia', async () => {
    api.chatStream.mockImplementation(async (_m: string, h: any) => { h.onDelta('ok'); h.onDone() })
    const user = open('#conversar')
    await typeIn(user, 'oi{Enter}')
    await waitFor(() => expect(api.chatStream).toHaveBeenCalledTimes(1))

    cleanup(); api.chatStream.mockClear(); __resetChatCache(); setCoarse(true)
    const user2 = open('#conversar')
    const area = (await screen.findByLabelText('Mensagem para a Makima')) as HTMLTextAreaElement
    await user2.type(area, 'oi{Enter}tudo bem')
    expect(area.value).toBe('oi\ntudo bem')
    expect(api.chatStream).not.toHaveBeenCalled()
    await user2.click(screen.getByRole('button', { name: 'Enviar' }))
    expect(document.activeElement).toBe(area)
    expect(area.value).toBe('')
    await waitFor(() => expect(api.chatStream).toHaveBeenCalledWith('oi\ntudo bem', expect.anything(), expect.anything(), { threadId: undefined }))
  })

  it('preserva o rascunho ao sair do campo e envia sem reabrir o teclado', async () => {
    setCoarse(true)
    api.chatStream.mockImplementation(async (_m: string, h: any) => { h.onDelta('ok'); h.onDone() })
    const user = open('#conversar')
    const area = await screen.findByLabelText('Mensagem para a Makima') as HTMLTextAreaElement
    await user.type(area, 'depois')
    await user.tab()
    expect(area.value).toBe('depois')
    await user.click(screen.getByRole('button', { name: 'Enviar' }))
    expect(api.chatStream).toHaveBeenCalledTimes(1)
    expect(document.activeElement).not.toBe(area)
    expect(area.value).toBe('')
  })

  it('Enviar fica desligado sem texto; durante a resposta o botão vira Parar e a resposta fica marcada como interrompida', async () => {
    api.chatStream.mockImplementation((_m: string, h: any, signal: AbortSignal) => new Promise((_res, rej) => {
      h.onDelta('Parcial')
      signal.addEventListener('abort', () => rej(Object.assign(new Error('abortado'), { name: 'AbortError' })))
    }))
    const user = open('#conversar')
    const enviar = await screen.findByRole('button', { name: 'Enviar' })
    expect((enviar as HTMLButtonElement).disabled).toBe(true)
    await typeIn(user, 'conta uma história')
    await user.click(screen.getByRole('button', { name: 'Enviar' }))
    await user.click(await screen.findByRole('button', { name: 'Parar' }))
    expect(await screen.findByText('Resposta interrompida.')).toBeTruthy()
    expect(screen.getByText('Parcial')).toBeTruthy()
    expect(await screen.findByRole('button', { name: 'Enviar' })).toBeTruthy()
  })

  it('falha do Hermes mostra erro com tentar de novo e reenvia a mesma mensagem', async () => {
    api.chatStream.mockImplementationOnce(async (_m: string, h: any) => { h.onError('Não consegui falar com a Makima agora. Tente de novo em instantes.') })
    api.chatStream.mockImplementationOnce(async (_m: string, h: any) => { h.onDelta('Pronto.'); h.onDone() })
    const user = open('#conversar')
    await typeIn(user, 'oi')
    await user.click(screen.getByRole('button', { name: 'Enviar' }))
    expect(await screen.findByText(/Não consegui falar com a Makima/)).toBeTruthy()
    await user.click(screen.getByRole('button', { name: 'Revisar e reenviar' }))
    expect(api.chatStream).toHaveBeenCalledTimes(1)
    await user.click(screen.getByRole('button', { name: 'Enviar' }))
    expect(await screen.findByText('Pronto.')).toBeTruthy()
    expect(api.chatStream.mock.calls.map((c) => c[0])).toEqual(['oi', 'oi'])
  })

  it('"Limpar conversa" fica longe do botão de enviar e pede confirmação', async () => {
    api.chatHistory.mockResolvedValue({ messages: [{ id: 1, role: 'assistant', content: 'Oi!', actions: [] }] })
    api.chatClear.mockResolvedValue({ status: 'ok', removed: 1 })
    const user = open('#conversar')
    await screen.findByText('Oi!')
    const limpar = screen.getByRole('button', { name: /Limpar conversa/ })
    expect(limpar.closest('form')).toBeNull() // não está dentro do compositor
    await user.click(limpar)
    await user.click(await screen.findByRole('button', { name: 'Limpar' }))
    await waitFor(() => expect(api.chatClear).toHaveBeenCalled())
  })

  it('reabrir a aba mostra a conversa na hora, sem esqueleto', async () => {
    api.chatHistory.mockResolvedValue({ messages: [{ id: 1, role: 'assistant', content: 'Primeira vez', actions: [] }] })
    open('#conversar')
    await screen.findByText('Primeira vez')
    cleanup()
    api.chatHistory.mockImplementation(() => new Promise(() => {})) // servidor lento
    api.chatStatus.mockImplementation(() => new Promise(() => {}))
    open('#conversar')
    expect(screen.getByText('Primeira vez')).toBeTruthy()
    expect(screen.queryByRole('status', { name: 'Abrindo a conversa…' })).toBeNull()
  })

  // Spec 082: conversa dedicada a um aviso (#conversar/aviso-<id>).
  describe('conversa sobre um aviso', () => {
    beforeEach(() => {
      api.chatThreadOpen.mockResolvedValue({ thread_id: 'aviso-41', title: 'Plano do fim de semana', kind: 'makima_semana', mode: 'fork' })
    })

    it('abre a conversa do aviso: título, histórico da conversa e sem "Limpar conversa"', async () => {
      api.chatHistory.mockResolvedValue({ messages: [{ id: 1, role: 'assistant', content: 'Sexta livre', actions: [] }] })
      open('#conversar/aviso-41')
      expect(await screen.findByText('Sobre: Plano do fim de semana')).toBeTruthy()
      expect(api.chatThreadOpen).toHaveBeenCalledWith(41)
      expect(api.chatHistory).toHaveBeenCalledWith('aviso-41')
      expect(await screen.findByText('Sexta livre')).toBeTruthy()
      expect(screen.queryByRole('button', { name: 'Limpar conversa' })).toBeNull()
      expect(screen.getByRole('button', { name: 'Chat do dia' })).toBeTruthy()
    })

    it('envia a mensagem com o thread_id do aviso', async () => {
      api.chatStream.mockImplementation(async (_m: string, h: any) => { h.onDelta('porque sim'); h.onDone() })
      const user = open('#conversar/aviso-41')
      await screen.findByText('Sobre: Plano do fim de semana')
      await typeIn(user, 'por que?{Enter}')
      await waitFor(() => expect(api.chatStream).toHaveBeenCalledWith('por que?', expect.anything(), expect.anything(), { threadId: 'aviso-41' }))
    })

    it('o chat do dia não abre sessão de aviso nem pede histórico de conversa', async () => {
      open('#conversar')
      await screen.findByLabelText('Mensagem para a Makima')
      expect(api.chatThreadOpen).not.toHaveBeenCalled()
      expect(api.chatHistory).toHaveBeenCalledWith(undefined)
    })
  })
})

it('só exibe o cartão conjunto com confirmação e ignora ações antigas sem resultado', async () => {
  const action = {agent: 'kaguya', tool: 'complete_payment_task', label: ''}
  api.chatHistory.mockResolvedValue({messages: [
    {id: 1, role: 'assistant', content: 'Histórico', actions: [action]},
    {id: 2, role: 'assistant', content: 'Feito', actions: [{...action, state: 'confirmed'}]},
  ]})
  open('#conversar')
  await screen.findByText('Histórico')
  expect(screen.getAllByText('Despesa registrada')).toHaveLength(1)
  expect(screen.getAllByText('Tarefa concluída')).toHaveLength(1)
})
