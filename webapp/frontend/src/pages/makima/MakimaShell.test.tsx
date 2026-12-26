// @vitest-environment jsdom
// Home "Hoje" de ponta a ponta no jsdom, com a API simulada: título único, blocos, vazio, erro, dados que se
// renovam sozinhos, foco que conta, editor de widgets e a tela Apps.

import { MemoryRouter, useLocation } from 'react-router-dom'
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ShellRouter } from '../../design/test-router'
import { mockLayoutApis, mockMatchMedia, setMockWidth } from '../../design/test-utils'
import { remember } from '../../lib/navMemory'
import { __resetToasts } from '../../design/headless/toast'
import type { HubSummary, TodayPayload } from './types'

const api = vi.hoisted(() => ({ today: vi.fn(), summary: vi.fn(), search: vi.fn() }))
vi.mock('./makimaApi', () => ({ makimaApi: api }))

import { MakimaShell } from './MakimaShell'

const TODAY: TodayPayload = {
  date: '2026-11-15',
  now: { focus: { id: 1, title: 'Relatório Q4', phase: 'foco', remaining_sec: 1080, href: '/kaguya/foco' }, next: { title: 'Jantar com Ana', time: '20:30', href: '/tasks' } },
  attention: [
    { id: 'overdue', agent: 'kaguya', tone: 'danger', icon: 'task', label: '2 tarefas vencidas', action: 'Ver', href: '/kaguya/hoje' },
    { id: 'pay-conta-1', agent: 'nami', tone: 'warn', icon: 'money', label: 'Luz · R$ 184 · 16/11', action: 'Ver', href: '/nami/recorrentes' },
  ],
  numbers: { nami_livre: { v: 'R$ 1.240', k: 'livre esta semana' }, kaguya_hoje: { v: '5', k: 'tarefas hoje' }, habitos: null },
}
const SUMMARY: HubSummary = { nami: { stat: { v: 'R$ 1.240', k: 'livre esta semana' }, stat2: { v: 'R$ 2.480', k: 'livre no mês' } }, kaguya: null }

beforeAll(() => { mockMatchMedia(false); mockLayoutApis() })
beforeEach(() => {
  api.today.mockReset().mockResolvedValue(TODAY)
  api.summary.mockReset().mockResolvedValue(SUMMARY)
})
afterEach(() => { cleanup(); __resetToasts(); localStorage.clear(); setMockWidth(1200); window.location.hash = ''; vi.useRealTimers() })

const Where = () => <output data-testid="where">{useLocation().pathname}</output>

const open = (hash = '') => {
  window.location.hash = hash
  const user = userEvent.setup()
  render(<ShellRouter base="/"><MakimaShell /></ShellRouter>)
  return user
}

describe('Makima · Hoje', () => {
  it('recolhe pendências e remove o atalho de citação quando o título está oculto', async () => {
    api.today.mockResolvedValue({ ...TODAY, attention: Array.from({ length: 4 }, (_, i) =>
      ({ ...TODAY.attention[0], id: String(i), label: 'Pendência ' + i })) })
    const user = open()
    await user.click(await screen.findByText('Ver mais (1)'))
    expect(screen.getByText('Pendência 3')).toBeTruthy()
    expect(document.querySelectorAll('.mk-entry > button + button')).toHaveLength(4)
    await user.click(screen.getByText('Modo discreto'))
    expect(screen.queryByText('Pendência 3')).toBeNull()
    expect(document.querySelectorAll('.mk-entry > button + button')).toHaveLength(0)
  })

  it('mostra agora, precisa de você e só os números que existem', async () => {
    open()
    expect(await screen.findByText(/Foco · 18 min restantes/)).toBeTruthy()
    expect(screen.getByText('Jantar com Ana')).toBeTruthy()
    expect(screen.getByText('2 tarefas vencidas')).toBeTruthy()
    expect(screen.getByText('R$ 1.240')).toBeTruthy()
    // widget com valor null não aparece
    expect(screen.queryByText('hábitos feitos hoje')).toBeNull()
  })

  it('um título só: a saudação e a data ficam na barra do topo, sem repetir na página', async () => {
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.setSystemTime(new Date('2026-11-15T21:30:00-03:00'))
    open()
    await screen.findByText('2 tarefas vencidas')
    expect(screen.getAllByText('Boa noite')).toHaveLength(1)
    expect(screen.getAllByText(/15 de novembro/i)).toHaveLength(1)
  })

  it('o aviso mostra a contagem como selo e "Ver" (não "Pagar", que só abre a Nami)', async () => {
    open()
    await screen.findByText('2 tarefas vencidas')
    expect(screen.getByLabelText('2 itens')).toBeTruthy()
    expect(screen.queryByText('Pagar')).toBeNull()
    expect(screen.getAllByText('Ver')).toHaveLength(2)
  })

  it('dia livre: estado vazio que aponta para o campo de registrar', async () => {
    api.today.mockResolvedValue({ date: '2026-11-15', now: { focus: null, next: null }, attention: [], numbers: {} })
    open()
    expect(await screen.findByText('Seu dia está livre')).toBeTruthy()
    expect(screen.getByText(/registre algo no campo abaixo/i)).toBeTruthy()
  })

  it('erro mostra tentar de novo e recarrega', async () => {
    api.today.mockRejectedValueOnce(new Error('rede'))
    const user = open()
    await user.click(await screen.findByRole('button', { name: 'Tentar de novo' }))
    expect(await screen.findByText('2 tarefas vencidas')).toBeTruthy()
    expect(api.today).toHaveBeenCalledTimes(2)
  })
})

describe('Começar leve', () => {
  it('leva aos 5 cards em um toque, mesmo com o painel fora do ar', async () => {
    api.today.mockRejectedValue(new Error('rede'))
    const user = userEvent.setup()
    render(<MemoryRouter><MakimaShell /><Where /></MemoryRouter>)
    await screen.findByRole('button', { name: 'Tentar de novo' })
    await user.click(screen.getByRole('button', { name: 'Começar leve (5 cards)' }))
    expect(screen.getByTestId('where').textContent).toBe('/kurisu/cards/leve')
  })
})

describe('dados vivos', () => {
  it('fecha a quantidade em edição se outro hábito assumir o destaque', async () => {
    const payload = (habit: number) => ({
      ...TODAY, now: { focus: null, next: null }, attention: [],
      events: [{ id: 'habit-' + habit, agent: 'kaguya', habit, title: 'Hábito ' + habit, day: TODAY.date, target: 5, href: '/tasks' }],
    })
    api.today.mockResolvedValueOnce(payload(1)).mockResolvedValueOnce(payload(2))
    const user = open()
    await screen.findByText('Hábito 1')
    await user.click(within(document.querySelector<HTMLElement>('article.mk-entry')!).getByText('Registrar'))
    await user.type(await screen.findByRole('spinbutton'), '3')
    await act(async () => { document.dispatchEvent(new Event('visibilitychange')) })
    expect(await screen.findByText('Hábito 2')).toBeTruthy()
    expect(screen.queryByRole('spinbutton')).toBeNull()
  })

  it('recarrega sozinho ao voltar para o app e não troca dado bom por erro se a recarga falhar', async () => {
    open()
    await screen.findByText('2 tarefas vencidas')
    expect(api.today).toHaveBeenCalledTimes(1)

    api.today.mockRejectedValueOnce(new Error('rede caiu'))
    await act(async () => { document.dispatchEvent(new Event('visibilitychange')) })
    expect(api.today).toHaveBeenCalledTimes(2)
    // a recarga falhou, mas o que já estava na tela continua lá
    expect(screen.getByText('2 tarefas vencidas')).toBeTruthy()
    // …com a hora em que aqueles dados chegaram
    expect(screen.getByText(/^Atualizado às \d{2}:\d{2}/)).toBeTruthy()

    api.today.mockResolvedValueOnce({ ...TODAY, attention: [{ ...TODAY.attention[0], label: '3 tarefas vencidas' }] })
    await act(async () => { document.dispatchEvent(new Event('visibilitychange')) })
    expect(await screen.findByText('3 tarefas vencidas')).toBeTruthy()
    expect(screen.queryByText(/^Atualizado às/)).toBeNull()
  })

  it('a contagem do foco anda sem recarregar', async () => {
    vi.useFakeTimers({ toFake: ['Date', 'setInterval', 'clearInterval'] })
    api.today.mockResolvedValue({ ...TODAY, now: { focus: { ...TODAY.now.focus!, remaining_sec: 90 }, next: null } })
    open()
    await act(async () => { await Promise.resolve() })
    expect(await screen.findByText(/Foco · 2 min restantes/)).toBeTruthy()
    await act(async () => { vi.advanceTimersByTime(31_000) })
    expect(screen.getByText(/Foco · 59 s restantes/)).toBeTruthy()
  })
})

describe('Seus números', () => {
  it('"Editar" abre o editor ali mesmo e ocultar um número o tira da tela', async () => {
    const user = open()
    await screen.findByText('R$ 1.240')
    await user.click(screen.getByRole('button', { name: /Editar/ }))
    const dialog = await screen.findByRole('dialog')
    await user.click(within(dialog).getByRole('switch', { name: 'Mostrar Tarefas de hoje' }))
    await user.click(within(dialog).getByRole('button', { name: 'Pronto' }))
    expect(screen.queryByText('tarefas hoje')).toBeNull()
    expect(screen.getByText('R$ 1.240')).toBeTruthy()
  })
})

describe('tela Apps', () => {
  it('lista os agentes, mostra o número só quando existe e tem ação rápida curta', async () => {
    const user = open('#agentes')
    // Card da Nami (spec 092, FR-027): o livre da semana, sem nota de 0 a 100.
    expect((await screen.findByText('R$ 1.240')).closest('small')?.textContent).toBe('R$ 1.240 · livre esta semana')
    expect(screen.queryByText(/saúde/)).toBeNull()
    expect(screen.getByRole('button', { name: 'Abrir Nami' })).toBeTruthy()
    expect(screen.queryByText('sem número agora')).toBeNull()
    expect(screen.getByLabelText('Buscar agente ou ação')).toBeTruthy()
    await user.click(screen.getByRole('button', { name: 'Opções de Nami' }))
    expect(await screen.findByRole('button', { name: 'Novo gasto' })).toBeTruthy()
  })

  it('acha pelo nome da ação ("despesa") e abre o agente onde a pessoa parou', async () => {
    remember('nami', '/nami/cartoes', 0)
    window.location.hash = '#agentes'
    const user = userEvent.setup()
    render(<ShellRouter base="/"><MakimaShell /><Where /></ShellRouter>)
    await user.type(screen.getByLabelText('Buscar agente ou ação'), 'despesa')
    expect(within(screen.getByRole('region', { name: 'Ações' })).getByRole('button', { name: 'Gasto' })).toBeTruthy()
    await user.clear(screen.getByLabelText('Buscar agente ou ação'))
    await user.click(screen.getByRole('button', { name: 'Abrir Nami' }))
    expect(screen.getByTestId('where').textContent).toBe('/nami/cartoes')
  })

  it('tirar um favorito pode ser desfeito', async () => {
    const user = open('#agentes')
    const first = () => document.querySelector('.mk-favorites')!.textContent
    const before = first()
    await user.click(screen.getByRole('button', { name: 'Opções de Kaguya' }))
    await user.click(await screen.findByRole('button', { name: 'Remover dos favoritos' }))
    expect(first()).not.toBe(before)
    await user.click(await screen.findByRole('button', { name: 'Desfazer' }))
    expect(first()).toBe(before)
  })

  it('resumo com erro não esconde os agentes', async () => {
    api.summary.mockRejectedValue(new Error('rede'))
    open('#agentes')
    expect(await screen.findByText('Não foi possível carregar os números')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Abrir Kaguya' })).toBeTruthy()
  })
})

it('abre todos os atalhos antes do retorno das estatísticas e busca por domínio', async () => {
  api.summary.mockImplementation(() => new Promise(() => {}))
  const user = open('#agentes')
  expect(screen.getByRole('button', {name: 'Abrir Nami'})).toBeTruthy()
  await user.type(screen.getByLabelText('Buscar agente ou ação'), 'agenda')
  expect(screen.getByRole('button', {name: 'Abrir Kaguya'})).toBeTruthy()
  expect(screen.queryByRole('button', {name: 'Abrir Nami'})).toBeNull()
})

it('oculta os valores da Nami e permite esconder os títulos na mesma tela', async () => {
  localStorage.setItem('ds:prefs:nami', JSON.stringify({hide: true}))
  const user = open()
  await screen.findByText('Jantar com Ana')
  expect(screen.queryByText(/R\$/)).toBeNull()
  await user.click(screen.getByRole('button', {name: 'Modo discreto'}))
  expect(screen.queryByText('Jantar com Ana')).toBeNull()
  expect(screen.queryByText('Relatório Q4')).toBeNull()
})
