// @vitest-environment jsdom
// Metas e Experimentos: listas, a página de escrever a meta, a semana com "Fiz hoje", o fim do experimento, os
// check-ins, os vínculos e o Desfazer de cada ação.

import { ShellRouter } from '../../../design/test-router'
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { mockLayoutApis, mockMatchMedia, setMockWidth } from '../../../design/test-utils'
import { __resetToasts } from '../../../design/headless/toast'
import { addDaysISO, todayISO } from '../../../design/core/format'
import { metricSummary } from './Goals'
import { expDeadline } from './Experiments'
import { checkinCount } from '../components/GoalModals'

const api = vi.hoisted(() => ({
  sidebar: vi.fn(), viewCounts: vi.fn(), viewTasks: vi.fn(),
  complete: vi.fn(), reopen: vi.fn(), createTask: vi.fn(), updateTask: vi.fn(), addToMyDay: vi.fn(),
  checkin: vi.fn(), removeCheckin: vi.fn(), createHabit: vi.fn(), listHabitSourceProviders: vi.fn(),
  listContexts: vi.fn(), listColumns: vi.fn(),
  goals: {
    list: vi.fn(), get: vi.fn(), create: vi.fn(), update: vi.fn(), del: vi.fn(), addMilestone: vi.fn(), updateMilestone: vi.fn(), delMilestone: vi.fn(),
    link: vi.fn(), unlink: vi.fn(), review: vi.fn(), linkable: vi.fn(), linkProviders: vi.fn(), setMetricMode: vi.fn(), valueAreas: vi.fn(), experimentIdeas: vi.fn(), restore: vi.fn(), log: vi.fn(), removeLog: vi.fn(), setWeek: vi.fn(), undoReview: vi.fn(), searchLinkItems: vi.fn(), linkExternal: vi.fn(), unlinkExternal: vi.fn(),
  },
  experiments: {
    list: vi.fn(), get: vi.fn(), create: vi.fn(), update: vi.fn(), del: vi.fn(),
    log: vi.fn(), removeLog: vi.fn(), pause: vi.fn(), resume: vi.fn(), review: vi.fn(), reopen: vi.fn(), reading: vi.fn(),
    attachTask: vi.fn(), detachTask: vi.fn(), forTask: vi.fn(),
  },
  search: vi.fn(),
  focus: { active: vi.fn() },
  schedule: { get: vi.fn(), overrides: vi.fn() },
}))
vi.mock('../api', () => ({ kaguyaApi: api }))

import { KaguyaShell } from '../KaguyaShell'
import type { Experiment, Goal } from '../types'

const TODAY = todayISO()
const MONDAY = '2026-01-05' // uma segunda qualquer: a tela só repassa o que o servidor mandou
const goal = (over: Partial<Goal> = {}): Goal => ({
  id: 1, title: 'Ler 12 livros', why: 'Crescer', life_area: 'Crescimento', metric_target: 12, metric_unit: 'livros', metric_current: 3, metric_mode: 'manual',
  deadline: addDaysISO(TODAY, 40), anti_goals: null, accountability: null, status: 'active', outcome: null, review: null, metric_pct: 25, milestones_total: 2, milestones_done: 1,
  milestones_pct: 50, progress_pct: 38, days_remaining: 40, value_area: null, about_health: null, is_health: null, weekly_target: 3, weekly_current: null, minimum_text: null, starter_text: null, obstacle_text: null,
  week: { start: MONDAY, done: 1, target: 3, hard: false, cared: false }, previous_week: { start: addDaysISO(MONDAY, -7), done: 2, target: 3, hard: false, cared: false, note: null, ask: false },
  total_done: 9, logged_today: null, last_review_id: null, review_invite: null, created_at: '2026-01-01T00:00:00Z', updated_at: '2026-01-01T00:00:00Z',
  milestones: [{ id: 11, title: 'Terminar o primeiro', done: true }, { id: 12, title: 'Terminar o quinto', done: false }],
  movements: { experiments: [{ id: 5, title: 'Ler 20 min por dia', status: 'active', adherence_pct: 80 }], tasks: [{ id: 9, title: 'Comprar livro', completed: false }], habits: [{ id: 3, name: 'Leitura', consistency: 70 }] },
  ...over,
} as Goal)
const exp = (over: Partial<Experiment> = {}): Experiment => ({
  id: 5, title: 'Vou ler 20 min por dia', why: 'Foco', hypothesis: null, cadence: 'daily', start_date: addDaysISO(TODAY, -5), end_date: addDaysISO(TODAY, 9), status: 'active',
  verdict: null, review: null, goal_id: 1, goal_title: 'Ler 12 livros', periods_done: 4, periods_expected: 5, adherence_pct: 80, logged_current: false, days_remaining: 9, is_overdue: false,
  about_health: null, is_health: false, review_surprise: null, review_compare: null, ai_reading: null, closed_on: null, has_task: false, series_id: null, created_at: '2026-01-01T00:00:00Z', updated_at: '2026-01-01T00:00:00Z', ...over,
})

beforeAll(() => { mockMatchMedia(false); mockLayoutApis() })
beforeEach(() => {
  for (const group of [api, api.goals, api.experiments, api.focus, api.schedule] as Record<string, unknown>[]) {
    Object.values(group).forEach((m) => { if (typeof m === 'function' && 'mockReset' in m) (m as ReturnType<typeof vi.fn>).mockReset() })
  }
  api.sidebar.mockResolvedValue({ groups: [], projects: [{ id: 1, name: 'Inbox', is_inbox: true, context: 'personal', has_board: false }], filters: [] })
  api.viewCounts.mockResolvedValue({ all: 0, today: 0, tomorrow: 0, next7: 0, inbox: 0 })
  api.viewTasks.mockResolvedValue([])
  api.complete.mockResolvedValue({ status: 'ok' })
  api.reopen.mockResolvedValue({ status: 'ok' })
  api.createTask.mockResolvedValue({ status: 'ok', id: 77 })
  api.updateTask.mockResolvedValue({ status: 'ok' })
  api.addToMyDay.mockResolvedValue({ status: 'ok' })
  api.checkin.mockResolvedValue({ status: 'ok' })
  api.removeCheckin.mockResolvedValue({ status: 'ok' })
  api.createHabit.mockResolvedValue({ status: 'ok', id: 88 })
  api.listHabitSourceProviders.mockResolvedValue([])
  api.listContexts.mockResolvedValue([])
  api.listColumns.mockResolvedValue([])
  api.focus.active.mockResolvedValue(null)
  api.goals.list.mockResolvedValue([goal(), goal({ id: 2, title: 'Meditar', life_area: null, metric_target: null, progress_pct: null }), goal({ id: 3, title: 'Corrida', status: 'closed', outcome: 'achieved', review: 'Foi bom' })])
  api.goals.get.mockResolvedValue(goal())
  api.goals.linkable.mockResolvedValue([{ id: 7, label: 'Meditar 5 min', linked_goal_id: null }, { id: 8, label: 'Outro', linked_goal_id: 99 }])
  api.goals.linkProviders.mockResolvedValue([])
  for (const f of ['create', 'update', 'del', 'addMilestone', 'updateMilestone', 'delMilestone', 'link', 'unlink', 'review', 'setMetricMode', 'restore', 'undoReview']) api.goals[f as 'create'].mockResolvedValue({ status: 'ok', id: 50 })
  api.goals.log.mockResolvedValue({ status: 'ok', done_on: TODAY, previous: 'minimum' })
  api.goals.removeLog.mockResolvedValue({ status: 'ok' })
  api.goals.setWeek.mockResolvedValue({ status: 'ok', previous: { hard: false, note: null } })
  api.goals.review.mockResolvedValue({ status: 'ok', review_id: 31 })
  api.goals.valueAreas.mockResolvedValue({ available: true, areas: [{ key: 'educacao', label: 'Educação', text: 'Quero aprender com calma.', importance: 8 }] })
  api.experiments.list.mockResolvedValue([exp(), exp({ id: 6, title: 'Meditar de manhã', status: 'completed', verdict: 'persist', review: 'Funcionou', logged_current: true })])
  api.experiments.get.mockResolvedValue({
    ...exp({ has_task: true, series_id: 'abc' }),
    logs: [{ id: 1, period_date: addDaysISO(TODAY, -1), done: true, feeling: 4, note: 'Boa', auto_logged: false }],
    periods: [
      { period_date: addDaysISO(TODAY, -2), state: 'missed', done: false, feeling: null, note: null, task_id: 30 },
      { period_date: addDaysISO(TODAY, -1), state: 'done', done: true, feeling: 4, note: 'Boa', task_id: 31 },
      { period_date: TODAY, state: 'today' },
      { period_date: addDaysISO(TODAY, 1), state: 'future' },
    ],
    task: { id: 32, title: 'Ler 20 min', due_date: TODAY, due_time: '07:00', completed: false, project_id: 1, project_name: 'Inbox', recurrence_text: 'todo dia até 16/12/2026' },
  })
  api.experiments.forTask.mockResolvedValue({ experiment: null, available: [] })
  api.search.mockResolvedValue([{ id: 15, title: 'Preparar livro', parent_id: null, completed_at: null }, { id: 16, title: 'Sub', parent_id: 15, completed_at: null }])
  for (const f of ['create', 'update', 'del', 'log', 'removeLog', 'pause', 'resume', 'review', 'reopen', 'attachTask', 'detachTask']) api.experiments[f as 'create'].mockResolvedValue({ status: 'ok', id: 60 })
  api.schedule.get.mockResolvedValue({ work_days: [1], work_start: '09:00', work_end: '18:00', lunch_start: null, lunch_end: null, lunch_is_free: false, wake_time: '07:00', sleep_time: '23:00' })
  api.schedule.overrides.mockResolvedValue([])
})
afterEach(() => { cleanup(); __resetToasts(); localStorage.clear(); setMockWidth(1200); window.location.hash = '' })

const open = async (hash: string) => {
  window.location.hash = hash
  const user = userEvent.setup()
  render(<ShellRouter base="/kaguya"><KaguyaShell /></ShellRouter>)
  return user
}

describe('helpers puros', () => {
  it('resume métrica e fim do teste', () => {
    expect(metricSummary({ metric_target: 12, metric_current: 3, metric_unit: 'livros', milestones_total: 2, milestones_done: 1 })).toBe('3/12 livros · 1/2 marcos')
    expect(metricSummary({ metric_target: null, metric_current: null, metric_unit: null, milestones_total: 0, milestones_done: 0 })).toBe('')
    expect(expDeadline({ days_remaining: 0, end_date: TODAY })).toBe('termina hoje')
  })
})

describe('Metas', () => {
  it('agrupa as ativas por área (sem área por último) e separa as encerradas', async () => {
    await open('#metas')
    await screen.findByRole('article', { name: 'Ler 12 livros' })
    const sections = screen.getAllByRole('region').map((r) => r.getAttribute('aria-label'))
    expect(sections.indexOf('Crescimento')).toBeLessThan(sections.indexOf('Sem área'))
    expect(within(screen.getByRole('region', { name: 'Encerradas' })).getByText('Corrida')).toBeTruthy()
    expect(within(screen.getByRole('article', { name: 'Ler 12 livros' })).getByText('3/12 livros · 1/2 marcos')).toBeTruthy()
  })

  it('escrever a meta: o texto vai igual, a ajuda só pergunta e Desfazer manda para a lixeira', async () => {
    const user = await open('#metas')
    await user.click((await screen.findAllByRole('button', { name: 'Nova meta' }))[0])
    await user.click(await screen.findByRole('button', { name: 'Salvar meta' }))
    expect(api.goals.create).not.toHaveBeenCalled()
    await user.type(screen.getByLabelText('O que você quer?'), 'ler mais ')
    expect(screen.getByText('Como você vai saber que fez?')).toBeTruthy()
    await user.click(screen.getByRole('button', { name: 'Salvar meta' }))
    await waitFor(() => expect(api.goals.create).toHaveBeenCalled())
    expect(api.goals.create.mock.calls[0][0]).toMatchObject({ title: 'ler mais ', deadline: addDaysISO(TODAY, 90), weekly_target: null })
    await user.click(await screen.findByRole('button', { name: /Desfazer/ }))
    await waitFor(() => expect(api.goals.del).toHaveBeenCalledWith(50))
  })

  it('Testar antes: a meta só vira rascunho quando o teste é confirmado, e Desfazer leva os dois', async () => {
    api.goals.experimentIdeas.mockResolvedValue({ status: 'ok', ideas: [{ title: 'Eu vou ler 1 página por 5 dias', days: 5 }] })
    const user = await open('#metas/nova')
    await user.type(await screen.findByLabelText('O que você quer?'), 'ler mais')
    await user.click(screen.getByRole('button', { name: 'Testar antes' }))
    await user.click(await screen.findByRole('button', { name: 'Ver 3 ideias' }))
    await user.click(await screen.findByRole('button', { name: 'Eu vou ler 1 página por 5 dias' }))
    expect(api.goals.create).not.toHaveBeenCalled()
    await user.click(await screen.findByRole('button', { name: 'Salvar' }))
    await waitFor(() => expect(api.experiments.create).toHaveBeenCalled())
    expect(api.goals.create.mock.calls[0][0]).toMatchObject({ title: 'ler mais', draft: true })
    expect(api.experiments.create.mock.calls[0][0]).toMatchObject({ goal_id: 50, end_date: addDaysISO(TODAY, 4) })
    await user.click(await screen.findByRole('button', { name: /Desfazer/ }))
    await waitFor(() => expect(api.goals.del).toHaveBeenCalledWith(50))
    expect(api.experiments.del).toHaveBeenCalledWith(60, true)
  })

  it('"Fiz hoje" e "Semana difícil" voltam ao que havia antes', async () => {
    const user = await open('#metas/1')
    await user.click(await screen.findByRole('button', { name: 'Fiz hoje' }))
    await user.click(await screen.findByRole('button', { name: /Desfazer/ }))
    await waitFor(() => expect(api.goals.removeLog).toHaveBeenCalledWith(1, TODAY, 'minimum'))
    await user.click(screen.getByRole('button', { name: 'Semana difícil' }))
    await waitFor(() => expect(api.goals.setWeek).toHaveBeenCalledWith(1, MONDAY, { hard: true }))
  })

  it('o detalhe edita a métrica, marca marcos e adiciona um novo', async () => {
    const user = await open('#metas/1')
    await screen.findByRole('tab', { name: 'Acompanhar' })
    const metric = await screen.findByLabelText(/Valor atual/)
    await user.clear(metric)
    await user.type(metric, '5')
    await user.click(screen.getByRole('button', { name: 'Salvar' }))
    await waitFor(() => expect(api.goals.update).toHaveBeenCalledWith(1, { metric_current: 5 }))
    await user.click(screen.getByRole('checkbox', { name: 'Concluir o marco “Terminar o quinto”' }))
    await waitFor(() => expect(api.goals.updateMilestone).toHaveBeenCalledWith(1, 12, { done: true }))
    await user.type(screen.getByLabelText('Novo marco'), 'Terminar o décimo{Enter}')
    await waitFor(() => expect(api.goals.addMilestone).toHaveBeenCalledWith(1, 'Terminar o décimo'))
  })

  it('movimentos: lista, desvincula e vincula (avisando quando o item é de outra meta)', async () => {
    const user = await open('#metas/1')
    await user.click(await screen.findByRole('tab', { name: 'Movimentos' }))
    expect(await screen.findByText('Comprar livro')).toBeTruthy()
    await user.click(screen.getByRole('button', { name: 'Desvincular Comprar livro' }))
    await waitFor(() => expect(api.goals.unlink).toHaveBeenCalledWith(1, 'task', 9))
    await waitFor(() => expect(api.goals.linkable).toHaveBeenCalled())
    await user.selectOptions(await screen.findByLabelText('Item a vincular'), '8')
    expect(screen.getByText(/já pertence a outra meta/)).toBeTruthy()
    await user.selectOptions(screen.getByLabelText('Item a vincular'), '7')
    await user.click(screen.getByRole('button', { name: 'Vincular' }))
    await waitFor(() => expect(api.goals.link).toHaveBeenCalledWith(1, 'experiment', 7))
  })

  it('deixar a meta ir não exige nada e tem Desfazer', async () => {
    const user = await open('#metas/1')
    await user.click(await screen.findByRole('button', { name: 'Repensar a meta' }))
    await user.click(await screen.findByRole('button', { name: 'Deixar ir' }))
    await waitFor(() => expect(api.goals.review).toHaveBeenCalledWith(1, { decision: 'let_go', feels_good: null, note: null, new_deadline: null }))
    await user.click(await screen.findByRole('button', { name: /Desfazer/ }))
    await waitFor(() => expect(api.goals.undoReview).toHaveBeenCalledWith(1, 31))
  })

  it('excluir a meta volta para a lista e Desfazer traz de volta', async () => {
    const user = await open('#metas/1/editar')
    await user.click(await screen.findByRole('button', { name: 'Excluir' }))
    await waitFor(() => expect(api.goals.del).toHaveBeenCalledWith(1))
    await waitFor(() => expect(window.location.hash).toBe('#metas'))
    await user.click(await screen.findByRole('button', { name: /Desfazer/ }))
    await waitFor(() => expect(api.goals.restore).toHaveBeenCalledWith(1))
  })

  it('vazio e erro', async () => {
    api.goals.list.mockResolvedValueOnce([])
    await open('#metas')
    expect(await screen.findByText('Nenhuma meta ainda')).toBeTruthy()
    cleanup()
    api.goals.list.mockRejectedValueOnce(new Error('HTTP 500'))
    const user = await open('#metas')
    await user.click(await screen.findByRole('button', { name: /Tentar de novo/i }))
    expect(await screen.findByRole('article', { name: 'Ler 12 livros' })).toBeTruthy()
  })
})

describe('Experimentos', () => {
  it('quantos check-ins o experimento terá', () => {
    expect(checkinCount('daily', '2026-12-07', '2026-12-11')).toBe(5)
    expect(checkinCount('weekly', '2026-12-07', '2026-12-31')).toBe(4)
    expect(checkinCount('daily', '2026-12-11', '2026-12-07')).toBe(0)
  })

  it('lista ativos com “Fiz hoje” (manual registra; com tarefa conclui a ocorrência) e concluídos com o veredicto', async () => {
    api.experiments.list.mockResolvedValue([
      exp(),
      exp({ id: 7, title: 'Acordar cedo', has_task: true, series_id: 'abc', task: { id: 40, due_date: TODAY } }),
      exp({ id: 6, title: 'Meditar de manhã', status: 'completed', verdict: 'persist', review: 'Funcionou', logged_current: true }),
    ])
    const user = await open('#experimentos')
    const active = await screen.findByRole('article', { name: 'Vou ler 20 min por dia' })
    expect(within(active).getByText('Feito em 4 de 5 dias')).toBeTruthy()
    const done = screen.getByRole('region', { name: 'Concluídos' })
    expect(within(done).getByText('Continuar')).toBeTruthy()
    expect(within(done).getByText('“Funcionou”')).toBeTruthy()
    await user.click(within(active).getByRole('button', { name: 'Fiz hoje' }))
    await waitFor(() => expect(api.experiments.log).toHaveBeenCalledWith(5, { period_date: TODAY, done: true }))
    await user.click(within(screen.getByRole('article', { name: 'Acordar cedo' })).getByRole('button', { name: 'Fiz hoje' }))
    await waitFor(() => expect(api.complete).toHaveBeenCalledWith(40, true))
  })

  it('criar já com a tarefa do check-in (horário e prévia) e vinculado à meta', async () => {
    api.goals.list.mockResolvedValue([goal()])
    const user = await open('#experimentos')
    await user.click((await screen.findAllByRole('button', { name: 'Novo experimento' }))[0])
    await user.type(await screen.findByLabelText('Fórmula'), 'Vou caminhar 10 min')
    expect(screen.getByText(/Vou caminhar 10 min · todo dia · 15 vezes/)).toBeTruthy()
    await user.selectOptions(await screen.findByLabelText('Meta (opcional)'), '1')
    await user.click(screen.getByRole('button', { name: 'Salvar' }))
    await waitFor(() => expect(api.experiments.create).toHaveBeenCalled())
    expect(api.experiments.create.mock.calls[0][0]).toMatchObject({ title: 'Vou caminhar 10 min', start_date: TODAY, end_date: addDaysISO(TODAY, 14), cadence: 'daily', create_task: true, due_time: null })
    expect(api.experiments.create.mock.calls[0][0]).toMatchObject({ goal_id: 1 })
  })

  it('criar sem tarefa: o check-in fica manual', async () => {
    const user = await open('#experimentos')
    await user.click((await screen.findAllByRole('button', { name: 'Novo experimento' }))[0])
    await user.type(await screen.findByLabelText('Fórmula'), 'Vou escrever')
    await user.click(screen.getByRole('switch', { name: 'Criar a tarefa do check-in' }))
    expect(screen.getByText(/o check-in é manual/)).toBeTruthy()
    await user.click(screen.getByRole('button', { name: 'Salvar' }))
    await waitFor(() => expect(api.experiments.create.mock.calls[0][0]).toMatchObject({ create_task: false }))
  })

  it('o detalhe mostra a tarefa e a linha do tempo; corrigir um período e remover o registro', async () => {
    const user = await open('#experimentos/5')
    const strip = await screen.findByLabelText('Tarefa do check-in')
    expect(within(strip).getByText(/todo dia até 16\/12\/2026/)).toBeTruthy()
    expect(screen.getByRole('button', { name: /: Não fiz$/ })).toBeTruthy()
    expect((screen.getByRole('button', { name: /: Ainda não$/ }) as HTMLButtonElement).disabled).toBe(true)
    await user.click(screen.getByRole('button', { name: /: Fiz$/ }))
    expect((screen.getByLabelText('Nota (opcional)') as HTMLInputElement).value).toBe('Boa')
    await user.click(screen.getByRole('button', { name: 'Não fiz' }))
    await user.click(screen.getByRole('button', { name: 'Salvar' }))
    await waitFor(() => expect(api.experiments.log).toHaveBeenCalledWith(5, { period_date: addDaysISO(TODAY, -1), done: false, feeling: 4, note: 'Boa' }))
    await user.click(screen.getByRole('button', { name: /: Não fiz$/ }))
    await user.click(await screen.findByRole('button', { name: 'Remover registro' }))
    await waitFor(() => expect(api.experiments.removeLog).toHaveBeenCalledWith(5, addDaysISO(TODAY, -2)))
  })

  it('hoje: marcar “Fiz” registra o período de hoje', async () => {
    const user = await open('#experimentos/5')
    await user.click(await screen.findByRole('button', { name: /: Hoje$/ }))
    await user.click(screen.getByRole('button', { name: 'Salvar' }))
    await waitFor(() => expect(api.experiments.log).toHaveBeenCalledWith(5, { period_date: TODAY, done: true, feeling: null, note: null }))
  })

  it('desvincular a tarefa pede confirmação', async () => {
    const user = await open('#experimentos/5')
    await user.click(within(await screen.findByLabelText('Tarefa do check-in')).getByRole('button', { name: 'Desvincular' }))
    expect(api.experiments.detachTask).not.toHaveBeenCalled()
    await user.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Desvincular' }))
    await waitFor(() => expect(api.experiments.detachTask).toHaveBeenCalledWith(5))
  })

  it('sem tarefa: criar agora ou usar uma existente (só tarefas raiz)', async () => {
    api.experiments.get.mockResolvedValue({ ...exp(), periods: [{ period_date: TODAY, state: 'today' }], task: null })
    const user = await open('#experimentos/5')
    await user.click(await screen.findByRole('button', { name: 'Criar tarefa do check-in' }))
    await waitFor(() => expect(api.createTask).toHaveBeenCalledWith({ title: 'Vou ler 20 min por dia', due_date: TODAY }))
    await waitFor(() => expect(api.experiments.attachTask).toHaveBeenCalledWith(5, 77))
    await user.click(screen.getByRole('button', { name: 'Usar tarefa existente' }))
    await user.type(screen.getByLabelText('Buscar tarefa'), 'Prep')
    await user.click(await screen.findByRole('button', { name: 'Preparar livro' }))
    expect(screen.queryByRole('button', { name: 'Sub' })).toBeNull()
    await waitFor(() => expect(api.experiments.attachTask).toHaveBeenCalledWith(5, 15))
  })

  it('o fim: encerrar só com a escolha, Desfazer reabre e o próximo só existe se for confirmado', async () => {
    api.experiments.get.mockResolvedValue({ ...exp({ start_date: addDaysISO(TODAY, -7), end_date: addDaysISO(TODAY, -1), days_remaining: -1 }), analysis: { done: 6, expected: 7, enough: false, feelings: [], notes: [], pattern: null } })
    const user = await open('#experimentos/5')
    expect(await screen.findByText('6 de 7')).toBeTruthy()          // já abre no resultado
    await user.click(screen.getByRole('button', { name: 'Mudar' }))
    await waitFor(() => expect(api.experiments.review).toHaveBeenCalledWith(5, { verdict: 'pivot', review: null, surprise: null, compare: null }))
    expect((await screen.findByLabelText('Fórmula') as HTMLInputElement).value).toBe('Vou ler 20 min por dia')
    expect(api.experiments.create).not.toHaveBeenCalled()
    await user.click(screen.getByRole('button', { name: /Desfazer/ }))
    await waitFor(() => expect(api.experiments.reopen).toHaveBeenCalledWith(5))
  })

  it('experimento de saúde não oferece IA; sem saber, pergunta antes de enviar', async () => {
    const logs = [{ id: 1, period_date: TODAY, done: true, feeling: null, note: null }]
    api.experiments.get.mockResolvedValue({ ...exp({ is_health: true, status: 'completed', verdict: 'pause' }), logs })
    await open('#experimentos/5')
    expect(await screen.findByText(/fica só na Makima/)).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Pedir leitura da IA' })).toBeNull()
    cleanup()
    api.experiments.get.mockResolvedValue({ ...exp({ is_health: null, status: 'completed', verdict: 'pause' }), logs })
    api.experiments.reading.mockResolvedValue({ status: 'needs_health_answer' })
    const user = await open('#experimentos/5')
    await user.click(await screen.findByRole('button', { name: 'Pedir leitura da IA' }))
    await user.click(await screen.findByRole('button', { name: 'É sobre saúde' }))
    await waitFor(() => expect(api.experiments.reading).toHaveBeenLastCalledWith(5, true))
  })
})
