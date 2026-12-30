// @vitest-environment jsdom
// Calendário: eventos de tarefa/Google/hub na grade e no mês, navegação e visões, popover (abrir, concluir, duplicar,
// excluir com confirmação), menu de contexto, fontes (visibilidade/contexto/cor), bandejas e soltar tarefa na grade/dia,
// faixa de expediente e o filtro por espaço.

import { ShellRouter } from '../../../design/test-router'
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { mockLayoutApis, mockMatchMedia, setMockWidth } from '../../../design/test-utils'
import { __resetToasts } from '../../../design/headless/toast'
import { MONTHS_SHORT, addDaysISO, todayISO } from '../../../design/core/format'
import { title } from './Calendar'

const api = vi.hoisted(() => ({
  sidebar: vi.fn(), viewCounts: vi.fn(), viewTasks: vi.fn(), calendar: vi.fn(), calendarAggregate: vi.fn(), calendarEvents: vi.fn(), calendarSources: vi.fn(),
  gcalStatus: vi.fn(), taskFilterIds: vi.fn(), setCalendarPref: vi.fn(), updateTask: vi.fn(), setTimeBlock: vi.fn(), clearTimeBlock: vi.fn(), getTask: vi.fn(), bulk: vi.fn(), bulkUndo: vi.fn(), createTask: vi.fn(), remove: vi.fn(),
  createCalendarEvent: vi.fn(), deleteCalendarEvent: vi.fn(), updateCalendarEvent: vi.fn(), duplicateTask: vi.fn(), activity: vi.fn(), dependencies: vi.fn(), experiments: { forTask: vi.fn(() => Promise.resolve({ experiment: null, available: [] })) },
  focus: { active: vi.fn() },
  schedule: { get: vi.fn(), overrides: vi.fn() },
}))
vi.mock('../api', async (orig) => ({ ...(await orig<typeof import('../api')>()), kaguyaApi: api }))
// Concluir passa pela fila offline (writeOrQueue → authFetch), que não usa o kaguyaApi simulado.
// Aqui "há internet": a escrita cai no `api.bulk` simulado, e o teste continua olhando para ele.
vi.mock('../../../lib/offlineWrites', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../../../lib/offlineWrites')>()),
  writeOrQueue: async (_method: string, path: string, body: Record<string, unknown>) => {
    if (path === '/api/tasks/bulk') return { queued: false, data: await api.bulk(body.task_ids, body.action, body.value) }
    if (path === '/api/tasks') return { queued: false, data: await api.createTask(body) }
    throw new Error(`escrita não simulada: ${path}`)
  },
}))

import { KaguyaShell } from '../KaguyaShell'
import type { Calendar as Cal, Task } from '../types'

const TODAY = todayISO()
// Mantenha as ocorrências na semana visível mesmo quando a suíte roda no sábado.
const WEDNESDAY = addDaysISO(TODAY, 3 - new Date(`${TODAY}T12:00:00`).getDay())
const task = (over: Partial<Task> = {}): Task => ({
  id: 1, project_id: 1, column_id: null, parent_id: null, title: 'Tarefa', description: null, type: 'task', priority: 0, due_date: null, due_time: null, position: 1000,
  completed_at: null, created_at: '2026-06-01T10:00:00-03:00', my_day_date: null, start_at: null, end_at: null, duration_min: null, tags: [], subtasks: [], ...over,
})
const cal = (over: Partial<Cal> = {}): Cal => ({ id: 'kaguya', account: 'makima', kind: 'base', name: 'Kaguya · Tarefas', color: 'var(--ds-chart-1)', visible: true, primary: true, ...over })

beforeAll(() => { mockMatchMedia(false); mockLayoutApis() })
beforeEach(() => {
  for (const group of [api, api.focus, api.schedule] as Record<string, unknown>[]) {
    Object.values(group).forEach((m) => { if (typeof m === 'function' && 'mockReset' in m) (m as ReturnType<typeof vi.fn>).mockReset() })
  }
  api.sidebar.mockResolvedValue({ groups: [], projects: [{ id: 1, name: 'Casa', group_id: null, color: null, icon: null, is_inbox: false, position: 1, has_board: false, open_count: 0, context: 'personal' }], filters: [] })
  api.viewCounts.mockResolvedValue({ all: 0, today: 0, tomorrow: 0, next7: 0, inbox: 0 })
  api.viewTasks.mockResolvedValue([task({ id: 40, title: 'Sem data ainda' })])
  api.focus.active.mockResolvedValue(null)
  api.calendar.mockResolvedValue([
    task({ id: 10, title: 'Reunião', due_date: TODAY, due_time: '10:00', start_at: `${TODAY}T10:00:00-03:00`, end_at: `${TODAY}T11:00:00-03:00` }),
    task({ id: 11, title: 'Pagar luz', due_date: TODAY }),
    task({ id: 12, title: 'Ligar', due_date: addDaysISO(TODAY, 1), series_id: 's1' }),
  ])
  api.calendarAggregate.mockResolvedValue({ items: [{ cal: 'nami', date: TODAY, all_day: true, title: 'Fatura do cartão', kind: 'x', ref_id: '7', deep_link: '/nami' }] })
  api.calendarEvents.mockResolvedValue([{ id: 'g1', summary: 'Dentista', start: `${TODAY}T15:00:00-03:00`, end: `${TODAY}T16:00:00-03:00`, calendar_id: 'c1', calendar_name: 'Pessoal' }])
  api.calendarSources.mockResolvedValue([cal(), cal({ id: 'gcal:c1', account: 'eu@gmail.com', kind: 'integration', name: 'Pessoal', writable: true, context: 'personal' }), cal({ id: 'nami', name: 'Nami', visible: true })])
  api.gcalStatus.mockResolvedValue({ connected: true, reason: null })
  api.setCalendarPref.mockResolvedValue({ status: 'ok' })
  for (const f of ['updateTask', 'setTimeBlock', 'clearTimeBlock', 'remove', 'createCalendarEvent', 'deleteCalendarEvent', 'updateCalendarEvent']) api[f as 'remove'].mockResolvedValue({ status: 'ok', id: 99 })
  api.duplicateTask.mockResolvedValue({ status: 'ok', id: 99 })
  api.bulkUndo.mockResolvedValue({ status: 'ok' })
  api.bulk.mockResolvedValue({ status: 'ok', undo_token: null, changed: 1 })
  api.getTask.mockImplementation(async (id: number) => task({ id, title: id === 10 ? 'Reunião' : 'Tarefa' }))
  api.activity.mockResolvedValue([])
  api.dependencies.mockResolvedValue({ blocked_by: [], blocking: [], is_blocked: false })
  api.schedule.get.mockResolvedValue({ work_days: [1, 2, 3, 4, 5, 6, 7], work_start: '09:00', work_end: '18:00', lunch_start: '12:00', lunch_end: '13:00', lunch_is_free: false, wake_time: '07:00', sleep_time: '23:00' })
  api.schedule.overrides.mockResolvedValue([])
})
afterEach(() => { cleanup(); __resetToasts(); localStorage.clear(); setMockWidth(1200); window.location.hash = '' })

const open = async () => {
  window.location.hash = '#calendario'
  const user = userEvent.setup()
  render(<ShellRouter base="/kaguya"><KaguyaShell /></ShellRouter>)
  return user
}

describe('título', () => {
  it('mês/ano ou dia da semana', () => {
    expect(title('month', '2026-06-10')).toBe('junho de 2026')
    expect(title('day', '2026-06-10')).toBe('qua, 10 de junho')
  })
})

describe('Calendário — semana', () => {
  it('mostra tarefa com bloco, dia inteiro, evento do Google e item de outro agente', async () => {
    await open()
    expect(await screen.findByRole('button', { name: /Reunião, 10:00 às 11:00/ })).toBeTruthy()
    expect(screen.getAllByRole('button', { name: 'Pagar luz' }).length).toBeGreaterThan(0) // pílula do dia inteiro (e a bandeja)
    expect(screen.getByRole('button', { name: /Dentista, 15:00 às 16:00/ })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Fatura do cartão' })).toBeTruthy()
    expect(api.calendar).toHaveBeenCalledWith(expect.any(String), expect.any(String), undefined, undefined)
  })

  it('desenha a faixa de expediente e o almoço na coluna de hoje', async () => {
    await open()
    await screen.findByRole('button', { name: /Reunião/ })
    const col = document.querySelector(`.cg-col[data-day="${TODAY}"]`)!
    expect(col.querySelector('.cg-work')).toBeTruthy()
    expect(col.querySelector('.cg-lunch')).toBeTruthy()
  })

  it('navegar muda a janela e “Hoje” volta', async () => {
    const user = await open()
    await screen.findByRole('button', { name: /Reunião/ })
    const calls = api.calendar.mock.calls.length
    await user.click(screen.getByRole('button', { name: 'Próximo período' }))
    await waitFor(() => expect(api.calendar.mock.calls.length).toBeGreaterThan(calls))
    const last = () => api.calendar.mock.calls[api.calendar.mock.calls.length - 1][0]
    expect(last()).toBe(addDaysISO(api.calendar.mock.calls[0][0], 7))
    await user.click(screen.getByRole('button', { name: 'Hoje' }))
    await waitFor(() => expect(last()).toBe(api.calendar.mock.calls[0][0]))
  })

  it('a visão escolhida fica guardada', async () => {
    const user = await open()
    await screen.findByRole('button', { name: /Reunião/ })
    await user.click(screen.getByRole('button', { name: 'Mês' }))
    expect(await screen.findByRole('grid', { name: 'Mês' })).toBeTruthy()
    expect(localStorage.getItem('kaguya-next:calendar-view')).toBe('month')
  })
})

describe('Calendário — eventos', () => {
  it('o popover abre a tarefa no painel', async () => {
    const user = await open()
    await user.click(await screen.findByRole('button', { name: /Reunião, 10:00/ }))
    const pop = await screen.findByRole('dialog', { name: 'Evento: Reunião' })
    await user.click(within(pop).getByRole('button', { name: 'Abrir tarefa' }))
    expect(window.location.hash).toContain('/t/10')
  })

  it('concluir pelo popover usa a ação em massa (com Desfazer)', async () => {
    const user = await open()
    await user.click(await screen.findByRole('button', { name: /Reunião, 10:00/ }))
    const pop = await screen.findByRole('dialog', { name: 'Evento: Reunião' })
    await user.click(within(pop).getByRole('button', { name: 'Concluir' }))
    await waitFor(() => expect(api.bulk).toHaveBeenCalled())
  })

  it('renomear uma tarefa grava no blur', async () => {
    const user = await open()
    await user.click(await screen.findByRole('button', { name: /Reunião, 10:00/ }))
    const input = await screen.findByLabelText('Título do evento')
    await user.clear(input)
    await user.type(input, 'Reunião de planejamento')
    await user.tab()
    await waitFor(() => expect(api.updateTask).toHaveBeenCalledWith(10, { title: 'Reunião de planejamento' }))
  })

  it('excluir evento do Google pede confirmação', async () => {
    const user = await open()
    await user.click(await screen.findByRole('button', { name: /Dentista, 15:00/ }))
    const pop = await screen.findByRole('dialog', { name: 'Evento: Dentista' })
    await user.click(within(pop).getByRole('button', { name: 'Excluir' }))
    expect(api.deleteCalendarEvent).not.toHaveBeenCalled()
    const dialog = await screen.findByRole('alertdialog')
    await user.click(within(dialog).getByRole('button', { name: 'Excluir' }))
    await waitFor(() => expect(api.deleteCalendarEvent).toHaveBeenCalledWith('gcal-g1', 'c1'))
  })

  it('item de outro agente é só leitura, com atalho para abrir na origem', async () => {
    const user = await open()
    await user.click(await screen.findByRole('button', { name: 'Fatura do cartão' }))
    const pop = await screen.findByRole('dialog', { name: 'Evento: Fatura do cartão' })
    expect(within(pop).queryByRole('button', { name: 'Excluir' })).toBeNull()
    expect(within(pop).getByRole('button', { name: /Abrir em/ })).toBeTruthy()
  })

  it('o clique direito abre o menu com as ações', async () => {
    await open()
    const ev = await screen.findByRole('button', { name: /Reunião, 10:00/ })
    fireEvent.contextMenu(ev)
    const menu = await screen.findByRole('menu', { name: 'Ações de Reunião' })
    expect(within(menu).getByRole('menuitem', { name: 'Duplicar' })).toBeTruthy()
    await userEvent.setup().click(within(menu).getByRole('menuitem', { name: 'Duplicar' }))
    await waitFor(() => expect(api.duplicateTask).toHaveBeenCalledWith(10))
  })
})

describe('Calendário — fontes, bandejas e soltar', () => {
  it('desligar um calendário Google esconde os eventos sem nova consulta e grava a preferência', async () => {
    const user = await open()
    await screen.findByRole('button', { name: /Dentista/ })
    const calls = api.calendarEvents.mock.calls.length
    await user.click(screen.getByRole('checkbox', { name: 'Ocultar Pessoal' }))
    await waitFor(() => expect(screen.queryByRole('button', { name: /Dentista/ })).toBeNull())
    expect(api.setCalendarPref).toHaveBeenCalledWith('gcal:c1', { visible: false })
    expect(api.calendarEvents.mock.calls.length).toBeLessThanOrEqual(calls + 1)
  })

  it('trocar o contexto Trabalho/Pessoal do calendário Google', async () => {
    const user = await open()
    await user.click(await screen.findByRole('button', { name: /Pessoal: Pessoal \(clique para Trabalho\)/ }))
    await waitFor(() => expect(api.setCalendarPref).toHaveBeenCalledWith('gcal:c1', { context: 'work' }))
  })

  it('falha ao salvar reverte a alteração otimista', async () => {
    api.setCalendarPref.mockRejectedValueOnce(new Error('HTTP 500'))
    const user = await open()
    await user.click(await screen.findByRole('checkbox', { name: 'Ocultar Pessoal' }))
    await waitFor(() => expect(screen.getByRole('checkbox', { name: 'Ocultar Pessoal' }).getAttribute('aria-checked')).toBe('true'))
  })

  it('as bandejas listam “Sem horário” e “Sem data”', async () => {
    await open()
    const tray = await screen.findByRole('region', { name: 'Sem horário' })
    expect(within(tray).getByText('Pagar luz')).toBeTruthy()
    expect(within(await screen.findByRole('region', { name: 'Sem data' })).getByText('Sem data ainda')).toBeTruthy()
  })

  it('soltar uma tarefa da bandeja na grade agenda o dia e o horário', async () => {
    await open()
    await screen.findByRole('region', { name: 'Sem horário' })
    const col = document.querySelector(`.cg-col[data-day="${TODAY}"]`)!
    const data = { getData: () => '11', types: ['text/task-id'], dropEffect: 'move' }
    fireEvent.drop(col, { dataTransfer: data, clientY: 0 })
    await waitFor(() => expect(api.setTimeBlock).toHaveBeenCalled())
    expect(api.updateTask).toHaveBeenCalledWith(11, { due_date: TODAY })
  })

  it('no mês, soltar uma tarefa com horário reservado noutro dia leva o horário junto, com Desfazer', async () => {
    api.bulk.mockResolvedValue({ status: 'ok', undo: { kind: 'restore_fields', rows: [] }, changed: 1 })
    const user = await open()
    await user.click(await screen.findByRole('button', { name: 'Mês' }))
    const target = addDaysISO(TODAY, 2)
    // O nome do mês entra na busca: a grade também mostra dias do mês vizinho, com o mesmo número.
    const label = new RegExp(`^${Number(target.slice(8))} de ${MONTHS_SHORT[Number(target.slice(5, 7)) - 1]}`, 'i')
    const cell = (await screen.findAllByRole('gridcell')).find((c) => label.test(c.getAttribute('aria-label') ?? ''))!
    // A tarefa 10 tem bloco das 10h às 11h. Antes só a data mudava, e o bloco ficava no dia antigo.
    fireEvent.drop(cell, { dataTransfer: { getData: () => '10', types: ['text/task-id'] } })
    await waitFor(() => expect(api.bulk).toHaveBeenCalledWith([10], 'move_to_day', { day: target, from: TODAY }))
    await user.click(await screen.findByRole('button', { name: /Desfazer/ }))
    await waitFor(() => expect(api.bulkUndo).toHaveBeenCalled())
  })

  it('o espaço Trabalho esconde os itens pessoais (Google pessoal e outros agentes)', async () => {
    localStorage.setItem('ds:prefs:kaguya', JSON.stringify({ space: 'work' }))
    await open()
    await screen.findByRole('button', { name: /Reunião/ })
    expect(screen.queryByRole('button', { name: /Dentista/ })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Fatura do cartão' })).toBeNull()
  })
})

describe('Calendário — período de sono e arraste', () => {
  const stored = () => JSON.parse(localStorage.getItem('ds:prefs:kaguya') ?? '{}')

  it('o botão da barra esconde do dormir ao acordar e lembra a escolha', async () => {
    const user = await open()
    await screen.findByRole('button', { name: /Reunião/ })
    expect(screen.getByText('03:00')).toBeTruthy()
    const grid = () => document.querySelector('.cal-grid') as HTMLElement
    expect(grid().style.height).toContain('24 * var(--hh)')
    await user.click(screen.getByRole('button', { name: 'Ocultar o período de sono' }))
    expect(screen.queryByText('03:00')).toBeNull()
    expect(screen.getByText('08:00')).toBeTruthy()
    expect(grid().style.height).toContain('16 * var(--hh)') // 07h–23h
    expect(stored().calHideSleep).toBe(true)
    await user.click(screen.getByRole('button', { name: 'Mostrar as 24 horas' }))
    expect(screen.getByText('03:00')).toBeTruthy()
  })

  it('em Ajustes a mesma preferência liga e desliga', async () => {
    window.location.hash = '#ajustes'
    const user = userEvent.setup()
    render(<ShellRouter base="/kaguya"><KaguyaShell /></ShellRouter>)
    await user.click(await screen.findByRole('switch', { name: 'Ocultar o período de sono no calendário' }))
    await waitFor(() => expect(stored().calHideSleep).toBe(true))
  })

  // A grade mede em pixels; no jsdom não há layout, então damos uma coluna de 1248 px (24 h × 52 px) para o ponteiro.
  const withLayout = (col: HTMLElement) => {
    const rect = { top: 0, left: 0, right: 100, bottom: 1248, width: 100, height: 1248, x: 0, y: 0, toJSON: () => ({}) }
    col.getBoundingClientRect = () => rect as DOMRect
    Object.defineProperty(col, 'offsetHeight', { configurable: true, value: 1248 })
  }

  it('arrastar um horário vazio abre “Nova tarefa” com o horário e a duração', async () => {
    await open()
    await screen.findByRole('button', { name: /Reunião/ })
    const col = document.querySelector(`.cg-col[data-day="${TODAY}"]`) as HTMLElement
    withLayout(col)
    fireEvent.pointerDown(col, { clientX: 10, clientY: 520, pointerId: 1, button: 0 }) // 10:00
    fireEvent.pointerMove(col, { clientX: 10, clientY: 650, pointerId: 1 }) // 12:30
    fireEvent.pointerUp(col, { clientX: 10, clientY: 650, pointerId: 1 })
    expect(await screen.findByRole('dialog', { name: 'Nova tarefa' })).toBeTruthy()
  })

  it('arrastar um evento muda o horário (e redimensionar muda o fim)', async () => {
    await open()
    const evBtn = await screen.findByRole('button', { name: /Reunião, 10:00 às 11:00/ })
    withLayout(document.querySelector(`.cg-col[data-day="${TODAY}"]`) as HTMLElement)
    fireEvent.pointerDown(evBtn, { clientX: 10, clientY: 520, pointerId: 1, button: 0 }) // 10:00
    fireEvent.pointerMove(window, { clientX: 10, clientY: 572, pointerId: 1 }) // +1 h
    fireEvent.pointerUp(window, { clientX: 10, clientY: 572, pointerId: 1 })
    await waitFor(() => expect(api.setTimeBlock).toHaveBeenCalled())
    const [id, body] = api.setTimeBlock.mock.calls[0]
    expect(id).toBe(10)
    expect(body.start_at.slice(0, 16)).toBe(`${TODAY}T11:00`)
    expect(body.end_at.slice(0, 16)).toBe(`${TODAY}T12:00`)
  })
})

describe('Calendário — Filtros (só o que é da Kaguya)', () => {
  const filters = async (user: ReturnType<typeof userEvent.setup>) => {
    await screen.findByRole('button', { name: /Reunião/ })
    await user.click(screen.getByRole('button', { name: /^Filtros/ }))
    return screen.findByRole('dialog', { name: 'Filtros' })
  }
  beforeEach(() => {
    api.calendar.mockResolvedValue([
      task({ id: 10, title: 'Reunião', type: 'event', due_date: TODAY, due_time: '10:00', start_at: `${TODAY}T10:00:00-03:00`, end_at: `${TODAY}T11:00:00-03:00` }),
      task({ id: 11, title: 'Pagar luz', type: 'task', due_date: TODAY }),
      task({ id: 12, title: 'Aniversário da Ana', type: 'birthday', due_date: addDaysISO(TODAY, 1) }),
    ])
  })

  it('tem o botão “Filtros” na barra e abre o mesmo modal das outras telas', async () => {
    api.sidebar.mockResolvedValue({ groups: [], projects: [
      { id: 1, name: 'Casa', group_id: null, color: null, icon: null, is_inbox: false, position: 1, has_board: false, open_count: 0, context: 'personal' },
      { id: 2, name: 'Banco', group_id: null, color: null, icon: null, is_inbox: false, position: 2, has_board: false, open_count: 0, context: 'personal' },
    ], filters: [] })
    const user = await open()
    const dlg = await filters(user)
    for (const g of ['Tipo', 'Prioridade', 'Vencimento']) expect(within(dlg).getByText(g), g).toBeTruthy()
    expect(within(dlg).getByRole('group', { name: 'Modo: Lista' })).toBeTruthy() // o calendário cruza listas
    expect(within(dlg).getByRole('heading', { name: 'Regras avançadas (E/OU)' })).toBeTruthy()
  })

  it('filtra por Tipo e o contador aparece no botão; Google e outros agentes seguem aparecendo', async () => {
    const user = await open()
    const dlg = await filters(user)
    await user.click(within(dlg).getByRole('button', { name: 'Aniversário' }))
    await waitFor(() => expect(screen.queryByRole('button', { name: /Reunião/ })).toBeNull())
    expect(screen.queryAllByRole('button', { name: 'Pagar luz' })).toHaveLength(0)
    // O que não é da Kaguya não é filtrado:
    expect(screen.getByRole('button', { name: /Dentista/ })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Fatura do cartão' })).toBeTruthy()
    await user.click(within(dlg).getByRole('button', { name: /^Ver/ }))
    expect(screen.getByRole('button', { name: 'Filtros · 1' })).toBeTruthy()
    await user.click(screen.getByRole('button', { name: 'Limpar os filtros do calendário' }))
    expect(await screen.findByRole('button', { name: /Reunião/ })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Filtros' })).toBeTruthy()
  })

  it('“todas menos estas” tira uma lista do calendário', async () => {
    api.sidebar.mockResolvedValue({ groups: [], projects: [
      { id: 1, name: 'Casa', group_id: null, color: null, icon: null, is_inbox: false, position: 1, has_board: false, open_count: 0, context: 'personal' },
      { id: 2, name: 'Banco', group_id: null, color: null, icon: null, is_inbox: false, position: 2, has_board: false, open_count: 0, context: 'personal' },
    ], filters: [] })
    api.calendar.mockResolvedValue([
      task({ id: 10, title: 'Reunião', project_id: 1, due_date: TODAY, due_time: '10:00', start_at: `${TODAY}T10:00:00-03:00`, end_at: `${TODAY}T11:00:00-03:00` }),
      task({ id: 11, title: 'Pagar luz', project_id: 2, due_date: TODAY }),
    ])
    const user = await open()
    const dlg = await filters(user)
    await user.click(within(dlg).getByRole('button', { name: 'Todas menos estas' }))
    await user.click(within(dlg).getByRole('button', { name: 'Banco' }))
    await waitFor(() => expect(screen.queryAllByRole('button', { name: 'Pagar luz' })).toHaveLength(0))
    expect(screen.getByRole('button', { name: /Reunião/ })).toBeTruthy()
  })

  it('as regras avançadas usam os ids do servidor (a série de uma recorrente conta pelo id da tarefa viva)', async () => {
    api.taskFilterIds.mockResolvedValue({ status: 'ok', ids: [12] })
    api.calendar.mockResolvedValue([
      task({ id: 10, title: 'Reunião', due_date: TODAY, due_time: '10:00', start_at: `${TODAY}T10:00:00-03:00`, end_at: `${TODAY}T11:00:00-03:00` }),
      { ...task({ id: 0, title: 'Ligar toda semana', due_date: WEDNESDAY }), id: null as unknown as number, is_virtual: true, series_task_id: 12 },
    ])
    const user = await open()
    const dlg = await filters(user)
    await user.click(within(dlg).getByRole('button', { name: 'Adicionar condição' }))
    await user.click(within(dlg).getByRole('button', { name: 'Aplicar regras' }))
    await waitFor(() => expect(api.taskFilterIds).toHaveBeenCalledWith({ combinator: 'and', conditions: [{ field: 'tag', op: 'has', value: '' }] }, undefined))
    await waitFor(() => expect(screen.queryByRole('button', { name: /Reunião/ })).toBeNull())
    expect(screen.getAllByRole('button', { name: /Ligar toda semana/ }).length).toBeGreaterThan(0)
  })
})

describe('Calendário — ocorrências virtuais de série/experimento', () => {
  it('posiciona cada virtual na coluna do seu dia, não vaza para Sem horário e abre a série no popover', async () => {
    const d0 = WEDNESDAY
    const d1 = addDaysISO(WEDNESDAY, 1)
    const d2 = addDaysISO(WEDNESDAY, 2)
    api.calendar.mockResolvedValue([
      task({ id: 50, title: 'Experimento', due_date: d0, start_at: `${d0}T09:00:00-03:00`, end_at: `${d0}T09:30:00-03:00`, series_id: 'exp1' }),
      { ...task({ id: 0, title: 'Experimento', due_date: d1, start_at: `${d1}T09:00:00-03:00`, end_at: `${d1}T09:30:00-03:00`, series_id: 'exp1' }), id: null as unknown as number, is_virtual: true, series_task_id: 50 },
      { ...task({ id: 0, title: 'Experimento', due_date: d2, start_at: `${d2}T09:00:00-03:00`, end_at: `${d2}T09:30:00-03:00`, series_id: 'exp1' }), id: null as unknown as number, is_virtual: true, series_task_id: 50 },
      { ...task({ id: 0, title: 'Sem hora prevista', due_date: d1, series_id: 'exp2' }), id: null as unknown as number, is_virtual: true, series_task_id: 51 },
    ])
    const user = await open()
    const btns = await screen.findAllByRole('button', { name: /Experimento, 09:00 às 09:30/ })
    expect(btns).toHaveLength(3)

    // Cada ocorrência (1 viva + 2 virtuais) fica em sua própria coluna, nunca empilhada no mesmo dia.
    for (const day of [d0, d1, d2]) {
      const col = document.querySelector(`.cg-col[data-day="${day}"]`)
      if (col) {
        const expEvents = [...col.querySelectorAll('.cg-event')].filter((el) => el.textContent?.includes('Experimento'))
        expect(expEvents).toHaveLength(1)
      }
    }

    // Virtuais têm classe .virtual e não têm alça de resize; não entram na bandeja "Sem horário".
    const virtualEls = document.querySelectorAll('.cg-event.virtual')
    expect(virtualEls.length).toBeGreaterThanOrEqual(2)
    for (const el of virtualEls) expect(el.querySelector('.cg-resize')).toBeNull()
    const tray = screen.queryByRole('region', { name: 'Sem horário' })
    expect(tray ? within(tray).queryByText('Sem hora prevista') : null).toBeNull()

    // Clicar numa virtual abre popover somente leitura com "Abrir série" e sem "Excluir".
    await user.click(virtualEls[0] as HTMLElement)
    const pop = await screen.findByRole('dialog', { name: 'Evento: Experimento' })
    expect(within(pop).queryByRole('button', { name: 'Excluir' })).toBeNull()
    expect(within(pop).getByText(/prevista/)).toBeTruthy()
    await user.click(within(pop).getByRole('button', { name: 'Abrir série' }))
    expect(window.location.hash).toContain('/t/50')
  })
})

describe('Calendário — Cartões', () => {
  // Abre direto nesta visão e devolve a célula de um dia (hoje é a que tem `aria-current`).
  const openCards = async () => {
    localStorage.setItem('kaguya-next:calendar-view', 'cards')
    const user = await open()
    await screen.findByRole('table', { name: 'Mês em cartões' })
    await screen.findByRole('button', { name: /^Pagar luz/ })
    return { user, today: document.querySelector<HTMLElement>('.kc-day.today')! }
  }

  it('soltar noutro dia grava com Desfazer; no mesmo dia não grava nada', async () => {
    api.bulk.mockResolvedValue({ status: 'ok', undo: { kind: 'restore_fields', rows: [] }, changed: 1 })
    const { user, today } = await openCards()
    const data = { getData: () => '11', types: ['text/task-id'], dropEffect: 'move' }
    fireEvent.drop(today, { dataTransfer: data })
    expect(api.bulk).not.toHaveBeenCalled()
    // Qualquer outro dia da grade serve. O segundo dia da primeira semana só é hoje se hoje for ele: aí vale o terceiro.
    const days = [...document.querySelectorAll<HTMLElement>('.kc-day')]
    const target = days[1] === today ? days[2] : days[1]
    fireEvent.drop(target, { dataTransfer: data })
    // O cartão já está no dia novo antes de qualquer dado voltar do servidor.
    expect(within(target).getByRole('button', { name: /^Pagar luz/ })).toBeTruthy()
    await waitFor(() => expect(api.bulk).toHaveBeenCalledWith([11], 'move_to_day', { day: expect.not.stringMatching(TODAY), from: TODAY }))
    await user.click(await screen.findByRole('button', { name: /Desfazer/ }))
    await waitFor(() => expect(api.bulkUndo).toHaveBeenCalled())
  })

  it('criar pelo + do dia grava naquele dia e o Desfazer manda para a lixeira', async () => {
    api.createTask.mockResolvedValue({ status: 'ok', id: 77 })
    api.getTask.mockResolvedValue(task({ id: 77, title: 'Comprar pão', due_date: TODAY }))
    const { user, today } = await openCards()
    await user.click(within(today).getByRole('button', { name: /^Criar tarefa em/ }))
    await user.type(within(today).getByRole('textbox', { name: /^Nova tarefa em/ }), 'Comprar pão{Enter}')
    await waitFor(() => expect(api.createTask).toHaveBeenCalledWith(expect.objectContaining({ title: 'Comprar pão', due_date: TODAY })))
    await user.click(await screen.findByRole('button', { name: /Desfazer/ }))
    await waitFor(() => expect(api.bulk).toHaveBeenCalledWith([77], 'delete'))
  })
})
