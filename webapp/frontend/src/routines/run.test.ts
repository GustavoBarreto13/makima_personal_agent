// Rotina: para no meio sem perder a volta, falha sem derrubar o resto e nunca troca um foco em andamento.

import { afterEach, expect, it, vi } from 'vitest'
import type { Routine } from '../native/desktop'

const api = vi.hoisted(() => ({ active: vi.fn(), start: vi.fn(), discard: vi.fn(), openProgram: vi.fn(), openMini: vi.fn() }))
vi.mock('../pages/kaguya/api', () => ({ kaguyaApi: { focus: api } }))
vi.mock('../native/desktop', () => ({ openProgram: api.openProgram, openMini: api.openMini }))
import { closeRun, currentRun, nextStep, startRun, stopRun, undoRun } from './run'

const routine: Routine = { id: 'a', name: 'Trabalho', steps: [
  { kind: 'program', id: 1 }, { kind: 'focus', minutes: 25 }, { kind: 'screen', path: '/kaguya#hoje', label: 'Tarefas' }, { kind: 'mini', mini: 'foco' },
] }
const states = () => currentRun()?.steps.map((s) => s.state)
let screen = '/'
const hands = { go: (p: string) => { screen = p }, here: () => screen }
afterEach(() => { closeRun(); vi.resetAllMocks(); screen = '/' })

it('espera na tela, para no meio e desfaz só o que tem volta', async () => {
  api.openProgram.mockRejectedValue('sumiu')
  api.active.mockResolvedValue(null)
  api.start.mockResolvedValue({ id: 9 })
  await startRun(routine, () => 'passo', [true, true, true, true], hands)
  expect(states()).toEqual(['failed', 'done', 'done', 'waiting'])
  expect(currentRun()?.paused).toBe(true)
  stopRun()
  await nextStep() // um clique atrasado em "Continuar" não retoma a rotina parada
  expect(api.openMini).not.toHaveBeenCalled()
  await undoRun()
  expect(states()).toEqual(['failed', 'undone', 'undone', 'stopped'])
  expect(api.discard).toHaveBeenCalledWith(9)
  expect(screen).toBe('/')
})

it('mantém o foco em andamento e respeita os passos desmarcados', async () => {
  api.active.mockResolvedValue({ id: 3 })
  await startRun(routine, () => 'passo', [false, true, false, true], hands)
  expect(states()).toEqual(['skipped', 'skipped', 'skipped', 'done'])
  expect(api.start).not.toHaveBeenCalled()
  expect(api.openProgram).not.toHaveBeenCalled()
  expect(currentRun()?.finished).toBe(true)
})
