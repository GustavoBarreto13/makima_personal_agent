// @vitest-environment jsdom
// Voltar a uma tela encontra a rolagem de antes; abrir pelo caminho normal começa do topo; sair da conta esquece tudo.

import { act, cleanup, render } from '@testing-library/react'
import { useNavigate, type NavigateFunction } from 'react-router-dom'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, it } from 'vitest'
import { NavMemory, RESUME } from './NavMemoryObserver'
import { forgetPlaces, lastPath } from './navMemory'

let go: NavigateFunction
const Nav = () => { go = useNavigate(); return null }
afterEach(() => { cleanup(); forgetPlaces() })

it('guarda a tela e a rolagem de cada agente e repõe as duas ao voltar', () => {
  const { container } = render(<MemoryRouter initialEntries={['/nami/lancamentos']}><NavMemory /><Nav /><main className="ds-content" /></MemoryRouter>)
  const box = container.querySelector('main')!
  const scroll = (top: number) => { box.scrollTop = top; box.dispatchEvent(new Event('scroll')) }

  scroll(420)
  act(() => void go('/kaguya?registrar=1')) // pedido de uma vez só: não vira "última tela"
  expect(lastPath('kaguya')).toBeNull()
  act(() => void go('/kaguya'))
  scroll(0)

  // Pela barra ou por Apps: mesma tela, mesma altura.
  act(() => void go(lastPath('nami')!, { state: RESUME }))
  expect(box.scrollTop).toBe(420)
  scroll(300)
  act(() => void go('/kaguya'))
  scroll(0)
  act(() => void go(-1)) // botão Voltar
  expect(box.scrollTop).toBe(300)

  forgetPlaces()
  expect(lastPath('nami')).toBeNull()
})
