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
import type { HubSummary, Step, TodayPayload } from './types'

const api = vi.hoisted(() => ({ today: vi.fn(), summary: vi.fn(), search: vi.fn() }))
vi.mock('./makimaApi', () => ({ makimaApi: api }))
// Só as chamadas que o Hoje usa para gravar e desfazer; o resto da API da Kaguya continua o de verdade.
const kaguya = vi.hoisted(() => ({ bulk: vi.fn(), bulkUndo: vi.fn(), checkin: vi.fn(), start: vi.fn(), discard: vi.fn() }))
vi.mock('../kaguya/api', async (load) => {
  const real = (await load<typeof import('../kaguya/api')>()).kaguyaApi
  return { kaguyaApi: { ...real, bulk: kaguya.bulk, bulkUndo: kaguya.bulkUndo, checkin: kaguya.checkin, focus: { ...real.focus, start: kaguya.start, discard: kaguya.discard } } }
})

import { MakimaShell } from './MakimaShell'

const TODAY: TodayPayload = {
  date: '2026-11-15',
  now: { focus: { id: 1, title: 'Relatório Q4', phase: 'foco', remaining_sec: 1080, href: '/kaguya/foco' }, next: { title: 'Jantar com Ana', time: '20:30', href: '/tasks' } },
  attention: [
    { id: 'overdue', agent: 'kaguya', tone: 'danger', icon: 'task', label: 'Tarefas de outros dias para rever', action: 'Ver', href: '/kaguya/hoje' },
    { id: 'pay-conta-1', agent: 'nami', tone: 'warn', icon: 'money', label: 'Luz · R$ 184 · 16/11', action: 'Ver', href: '/nami/recorrentes' },
  ],
  events: [{ id: 'jantar', agent: 'kaguya', title: 'Jantar com Ana', day: '2026-11-16', time: '20:30', href: '/tasks' }],
  numbers: { nami_livre: { v: 'R$ 1.240', k: 'livre esta semana' }, kaguya_hoje: { v: '5', k: 'tarefas hoje' }, habitos: null },
}
/** Tarefa sugerida pelo servidor. */
const step = (task_id: number, title: string): Step => ({ task_id, title, first_step: null, minutes: 15, reason: 'É rápida', href: `/kaguya/tarefa/${task_id}` })
/** Dia com três prioridades e mais duas recolhidas, sem foco. */
const STEPS = [step(1, 'Responder o contador'), step(2, 'Revisar a apresentação'), step(3, 'Arrumar a mesa')]
const BUSY: TodayPayload = { ...TODAY, now: { focus: null, next: null }, first_steps: STEPS, priorities: STEPS, more: [step(4, 'Trocar a lâmpada'), step(5, 'Organizar fotos')], more_count: 2 }
const SUMMARY: HubSummary = { nami: { stat: { v: 'R$ 1.240', k: 'livre esta semana' }, stat2: { v: 'R$ 2.480', k: 'livre no mês' } }, kaguya: null }

beforeAll(() => { mockMatchMedia(false); mockLayoutApis() })
beforeEach(() => {
  api.today.mockReset().mockResolvedValue(TODAY)
  api.summary.mockReset().mockResolvedValue(SUMMARY)
  for (const fn of Object.values(kaguya)) fn.mockReset().mockResolvedValue({ status: 'ok' })
  // Os números nascem recolhidos; aqui ficam abertos para os testes que olham para eles.
  localStorage.setItem('ds:prefs:makima', JSON.stringify({ order: [], hidden: [], blocks: { order: [], hidden: [], collapsed: [] } }))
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
  it('recolhe pendências e não deixa conversar sobre um título oculto', async () => {
    api.today.mockResolvedValue({ ...TODAY, attention: Array.from({ length: 4 }, (_, i) =>
      ({ ...TODAY.attention[0], id: String(i), label: 'Pendência ' + i })) })
    const user = open()
    await user.click(await screen.findByText('Ver mais (1)'))
    expect(screen.getByText('Pendência 3')).toBeTruthy()
    expect(screen.getAllByRole('button', { name: /^Conversar sobre/ })).toHaveLength(4)
    await user.click(screen.getByRole('button', { name: 'Modo discreto' }))
    expect(screen.queryByText('Pendência 3')).toBeNull()
    expect(screen.queryByRole('button', { name: /^Conversar sobre/ })).toBeNull()
  })

  it('mostra agora, precisa de você e só os números que existem', async () => {
    open()
    expect(await screen.findByText(/Foco · 18 min restantes/)).toBeTruthy()
    expect(screen.getByText('Jantar com Ana')).toBeTruthy()
    expect(screen.getByText('Tarefas de outros dias para rever')).toBeTruthy()
    expect(screen.getByText('R$ 1.240')).toBeTruthy()
    // widget com valor null não aparece
    expect(screen.queryByText('hábitos feitos hoje')).toBeNull()
  })

  it('um título só: a saudação e a data ficam na barra do topo, sem repetir na página', async () => {
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.setSystemTime(new Date('2026-11-15T21:30:00-03:00'))
    open()
    await screen.findByText('Tarefas de outros dias para rever')
    expect(screen.getAllByText('Boa noite')).toHaveLength(1)
    expect(screen.getAllByText(/15 de novembro/i)).toHaveLength(1)
  })

  it('mostra no máximo três tarefas, e trocar o destaque não faz nenhuma sumir', async () => {
    api.today.mockResolvedValue(BUSY)
    const user = open()
    const checks = () => screen.getAllByRole('button', { name: /^Concluir / }).map((b) => b.getAttribute('aria-label'))
    await screen.findByText('Responder o contador')
    expect(checks()).toHaveLength(3)
    await user.click(screen.getByRole('button', { name: 'Trocar' }))
    expect(screen.getByRole('heading', { name: 'Revisar a apresentação' })).toBeTruthy()
    expect(checks()).toHaveLength(3)
    await user.click(screen.getByRole('button', { name: 'Mais 2 para outro momento' }))
    expect(new Set(checks()).size).toBe(5)
  })

  it('concluir pergunta pelas subtarefas, e o Desfazer que falha continua na tela', async () => {
    api.today.mockResolvedValue(BUSY)
    const undo = { kind: 'reopen', ids: [1] }
    kaguya.bulk.mockResolvedValueOnce({ status: 'ok', needs_cascade: true }).mockResolvedValueOnce({ status: 'ok', undo })
    kaguya.bulkUndo.mockRejectedValueOnce(new Error('rede'))
    const user = open()
    await user.click(await screen.findByRole('button', { name: 'Concluir Responder o contador' }))
    await user.click(await screen.findByRole('button', { name: 'Concluir todas' }))
    await user.click(await screen.findByRole('button', { name: 'Desfazer' }))
    // A primeira tentativa falhou: o aviso de erro traz o botão de novo, e a segunda funciona.
    await user.click(within((await screen.findByText(/Sem internet agora/)).closest<HTMLElement>('.ds-toast')!).getByRole('button', { name: 'Desfazer' }))
    expect(await screen.findByText('Desfeito')).toBeTruthy()
    expect(kaguya.bulkUndo).toHaveBeenLastCalledWith(undo)
  })

  it('a falha de um bloco avisa só nele', async () => {
    api.today.mockResolvedValue({ ...BUSY, errors: ['marin'] })
    open()
    const stop = (await screen.findByText(/Não carregou agora: animes/)).closest<HTMLElement>('.mk-stop')!
    expect(within(stop).getByRole('heading', { name: 'Quando quiser' })).toBeTruthy()
    expect(screen.getByText('Responder o contador')).toBeTruthy()
  })

  it('dia livre: estado vazio que aponta para o campo de registrar', async () => {
    api.today.mockResolvedValue({ date: '2026-11-15', now: { focus: null, next: null }, attention: [], numbers: {} })
    open()
    expect(await screen.findByText('Seu dia está livre')).toBeTruthy()
    expect(screen.getByText(/registre algo no campo acima/i)).toBeTruthy()
  })

  it('erro mostra tentar de novo e recarrega', async () => {
    api.today.mockRejectedValueOnce(new Error('rede'))
    const user = open()
    await user.click(await screen.findByRole('button', { name: 'Tentar de novo' }))
    expect(await screen.findByText('Tarefas de outros dias para rever')).toBeTruthy()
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
  it('fecha a quantidade em edição se o hábito sair da tela', async () => {
    const payload = (habit: number) => ({
      ...TODAY, now: { focus: null, next: null }, attention: [],
      events: [{ id: 'habit-' + habit, agent: 'kaguya', habit, title: 'Hábito ' + habit, day: TODAY.date, target: 5, href: '/tasks' }],
    })
    api.today.mockResolvedValueOnce(payload(1)).mockResolvedValueOnce(payload(2))
    const user = open()
    await screen.findByText('Hábito 1')
    await user.click(screen.getByRole('button', { name: 'Marcar Hábito 1' }))
    await user.type(await screen.findByRole('spinbutton'), '3')
    await act(async () => { document.dispatchEvent(new Event('visibilitychange')) })
    expect(await screen.findByText('Hábito 2')).toBeTruthy()
    expect(screen.queryByRole('spinbutton')).toBeNull()
  })

  it('recarrega sozinho ao voltar para o app e não troca dado bom por erro se a recarga falhar', async () => {
    open()
    await screen.findByText('Tarefas de outros dias para rever')
    expect(api.today).toHaveBeenCalledTimes(1)

    api.today.mockRejectedValueOnce(new Error('rede caiu'))
    await act(async () => { document.dispatchEvent(new Event('visibilitychange')) })
    expect(api.today).toHaveBeenCalledTimes(2)
    // a recarga falhou, mas o que já estava na tela continua lá
    expect(screen.getByText('Tarefas de outros dias para rever')).toBeTruthy()
    // …com a hora em que aqueles dados chegaram
    expect(screen.getByText(/^Atualizado às \d{2}:\d{2}/)).toBeTruthy()

    api.today.mockResolvedValueOnce({ ...TODAY, attention: [{ ...TODAY.attention[0], label: 'Aniversário da Bia' }] })
    await act(async () => { document.dispatchEvent(new Event('visibilitychange')) })
    expect(await screen.findByText('Aniversário da Bia')).toBeTruthy()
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
  it('"Organizar o Hoje" oculta um número e um bloco, e o bloco volta com Desfazer', async () => {
    const user = open()
    await screen.findByText('R$ 1.240')
    await user.click(screen.getByRole('button', { name: 'Organizar o Hoje' }))
    const dialog = await screen.findByRole('dialog')
    await user.click(within(dialog).getByRole('switch', { name: 'Mostrar Tarefas de hoje' }))
    await user.selectOptions(within(dialog).getByRole('combobox', { name: 'Como mostrar Seus números' }), 'hidden')
    expect(screen.queryByText('R$ 1.240')).toBeNull()
    await user.click(await screen.findByRole('button', { name: 'Desfazer' }))
    await user.click(within(dialog).getByRole('button', { name: 'Pronto' }))
    expect(screen.queryByText('tarefas hoje')).toBeNull()
    expect(screen.getByText('R$ 1.240')).toBeTruthy()
  })
})

describe('modos', () => {
  const useMode = async (user: ReturnType<typeof open>, name: string) => {
    await user.click(await screen.findByRole('button', { name: /^Modo: / }))
    await user.click(within(await screen.findByRole('dialog')).getByRole('button', { name: new RegExp(`^${name}`) }))
    await user.click(screen.getByRole('button', { name: `Usar ${name}` }))
  }

  it('trocar mostra a prévia, mantém o texto do Registrar, não grava nada e tem Desfazer', async () => {
    api.today.mockResolvedValue(BUSY)
    const user = open()
    await screen.findByText('Responder o contador')
    const field = screen.getAllByRole('textbox')[0] as HTMLTextAreaElement
    await user.type(field, '32 almoço')
    await user.click(screen.getByRole('button', { name: 'Modo: Meu dia. Trocar' }))
    const dialog = await screen.findByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: /^Viagem/ }))
    expect(within(dialog).getByText('Viagem, Compromissos, Precisa de você')).toBeTruthy()
    await user.click(within(dialog).getByRole('button', { name: 'Usar Viagem' }))
    expect(screen.getByRole('button', { name: 'Modo: Viagem. Trocar' })).toBeTruthy()
    expect(field.value).toBe('32 almoço')
    await user.click(await screen.findByRole('button', { name: 'Desfazer' }))
    expect(screen.getByRole('button', { name: 'Modo: Meu dia. Trocar' })).toBeTruthy()
    for (const fn of Object.values(kaguya)) expect(fn).not.toHaveBeenCalled()
  })

  it('Baixa energia mostra uma coisa só, com outra sugestão, sem pendências nem contagem', async () => {
    api.today.mockResolvedValue({ ...BUSY, first_steps: STEPS.slice(0, 2) })
    const user = open()
    await screen.findByText('Responder o contador')
    await useMode(user, 'Baixa energia')
    expect(await screen.findByText('Vamos com calma hoje.')).toBeTruthy()
    expect(api.today).toHaveBeenLastCalledWith(true)
    expect(screen.queryByText('Tarefas de outros dias para rever')).toBeNull()
    expect(screen.queryByText(/para outro momento/)).toBeNull()
    await user.click(screen.getByRole('button', { name: 'Outra sugestão' }))
    expect(screen.getByRole('heading', { name: 'Revisar a apresentação' })).toBeTruthy()
    // O interruptor do pé desliga e devolve o modo de antes.
    await user.click(screen.getByRole('switch', { name: 'Baixa energia' }))
    expect(await screen.findByRole('heading', { name: /Depois/ })).toBeTruthy()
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
    expect(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Novo gasto' })).toBeTruthy()
  })

  it('o atalho do cartão vai direto à tela pedida, e não aonde a pessoa parou no agente', async () => {
    remember('kurisu', '/kurisu/caderno', 0)
    window.location.hash = '#agentes'
    const user = userEvent.setup()
    render(<ShellRouter base="/"><MakimaShell /><Where /></ShellRouter>)
    await user.click(screen.getByRole('button', { name: 'Abrir flashcards' }))
    expect(screen.getByTestId('where').textContent).toBe('/kurisu/cards')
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
