// @vitest-environment jsdom
// Toda ação do card diz, em uma frase curta, o que faz.
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { Hinted } from './Hinted'
import { actions } from './useCardHotkeys'

afterEach(cleanup)

it('o botão leva a frase como descrição, sem mudar o nome dele', () => {
  render(<Hinted hint="Esconde só este card até amanhã." onClick={vi.fn()}>Enterrar card</Hinted>)
  const button = screen.getByRole('button', { name: 'Enterrar card' })
  expect(document.getElementById(button.getAttribute('aria-describedby')!)!.textContent).toBe('Esconde só este card até amanhã.')
})

it('todas as ações da revisão têm a sua frase', () => {
  const hints = Object.fromEntries(actions.map(([, label, hint]) => [label, hint]))
  expect(hints).toMatchObject({
    'Enterrar card': 'Esconde só este card até amanhã.', 'Enterrar nota': 'Esconde todos os cards desta nota até amanhã.',
    'Suspender card': 'Tira este card da revisão até você reativar.', 'Suspender nota': 'Tira todos os cards desta nota até você reativar.',
  })
  for (const [, , hint] of actions) expect(hint).toMatch(/^[A-Z].{10,60}\.$/)
})
