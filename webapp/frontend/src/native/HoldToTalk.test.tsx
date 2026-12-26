// @vitest-environment jsdom
// Microfone: vem desligado, desliga ao soltar ou cancelar, e o texto só vai para revisão.

import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'

const w = window as { __TAURI_INTERNALS__?: unknown }
afterEach(() => { cleanup(); vi.resetModules(); delete w.__TAURI_INTERNALS__ })

async function open(voice: boolean) {
  const invoke = vi.fn((c: string) => Promise.resolve(c === 'desktop_info' ? { version: '0.3.0', features: ['lock', 'voice'] } : c === 'get_prefs' ? { voice } : c === 'voice_stop' ? ' comprar pão ' : null))
  w.__TAURI_INTERNALS__ = { invoke }
  const { HoldToTalk } = await import('./HoldToTalk')
  const onText = vi.fn()
  render(<HoldToTalk onText={onText} />)
  const asked = () => invoke.mock.calls.map(([c]) => c).filter((c) => c.startsWith('voice_'))
  return { invoke, onText, asked }
}

it('desligada em Preferências, não há botão nem microfone', async () => {
  const { invoke, asked } = await open(false)
  await waitFor(() => expect(invoke).toHaveBeenCalledWith('get_prefs'))
  expect(screen.queryByRole('button')).toBeNull()
  expect(asked()).toEqual([])
})

it('soltar desliga e entrega o texto; Esc desliga e joga fora', async () => {
  const { onText, asked } = await open(true)
  const button = await screen.findByRole('button', { name: 'Segure para falar' })
  fireEvent.pointerDown(button, { button: 0 })
  fireEvent.pointerUp(button)
  await waitFor(() => expect(onText).toHaveBeenCalledWith('comprar pão'))
  expect(asked()).toEqual(['voice_start', 'voice_stop'])

  await waitFor(() => expect((button as HTMLButtonElement).disabled).toBe(false))
  fireEvent.keyDown(button, { key: ' ' })
  fireEvent.keyDown(button, { key: 'Escape' })
  fireEvent.keyUp(button, { key: ' ' })
  expect(asked().slice(2)).toEqual(['voice_start', 'voice_cancel'])
  expect(onText).toHaveBeenCalledTimes(1)
})
