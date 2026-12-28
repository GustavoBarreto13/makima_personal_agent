// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { Experiments } from './Experiments'
import { DAYS, EXPERIMENTS, daysLeft, running, turnOff, turnOn, type Experiment } from './registry'

vi.mock('../native/nativeAuth', async (load) => ({ ...(await load<object>()), isNativeApp: () => true }))
afterEach(cleanup)

const make = (id: string): Experiment => ({ id, name: `Teste ${id}`, what: 'Faz algo', permission: 'Nenhuma', risk: 'Baixo', manual: 'Fazer à mão', start: vi.fn(async () => {}), stop: vi.fn(async () => {}) })

it('nada vem ligado, e sem experimento aprovado a seção não aparece', () => {
  expect(EXPERIMENTS).toEqual([])
  expect(running().id).toBeNull()
  expect(render(<Experiments />).container.textContent).toBe('')
})

it('explica antes de ligar, e só um fica ligado por vez', async () => {
  const [a, b] = [make('a'), make('b')]
  render(<Experiments list={[a, b]} />)
  fireEvent.click(screen.getByLabelText('Ver Teste a'))
  expect(screen.getByText('Fazer à mão')).toBeTruthy()
  expect(a.start).not.toHaveBeenCalled()
  fireEvent.click(screen.getByText('Ligar por 14 dias'))
  await waitFor(() => expect(running().id).toBe('a'))
  await expect(turnOn(b)).rejects.toThrow('Já há um')
  expect(b.start).not.toHaveBeenCalled()
  // Se apagar falhar, a tela não pode dizer que apagou.
  vi.mocked(a.stop).mockRejectedValueOnce(new Error('x'))
  await expect(turnOff(a)).rejects.toThrow()
  expect(running().id).toBe('a')
  await turnOff(a)
  expect(running().id).toBeNull()
})

it('conta os dias até decidir', () => {
  expect(daysLeft(0, 0)).toBe(DAYS)
  expect(daysLeft(0, (DAYS + 3) * 86_400_000)).toBe(0)
})
