// @vitest-environment jsdom
// O bloqueio só aparece no programa do Windows, e ligar por engano pode ser desfeito.

import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { undoLast } from '../../../design/headless/toast'
import { DesktopLock } from './DesktopLock'

const w = window as { __TAURI_INTERNALS__?: unknown }
afterEach(() => {
  cleanup()
  delete w.__TAURI_INTERNALS__
})

it('no navegador não mostra nada', async () => {
  const { container } = render(<DesktopLock />)
  await act(async () => {})
  expect(container.innerHTML).toBe('')
})

it('liga no computador e o Desfazer volta ao que era', async () => {
  const saved: unknown[] = []
  w.__TAURI_INTERNALS__ = {
    invoke: vi.fn(async (command: string, args?: unknown) => {
      if (command === 'desktop_info') return { version: '0.1.1', features: ['login', 'lock'] }
      if (command === 'get_prefs') return { lock_enabled: false, lock_on_minimize: false, lock_idle_minutes: 15, hello: true }
      saved.push(args)
    }),
  }
  render(<DesktopLock />)
  const toggle = await screen.findByRole('switch', { name: 'Pedir identificação' })
  fireEvent.click(toggle)
  await waitFor(() => expect(toggle.getAttribute('aria-checked')).toBe('true'))
  act(() => { undoLast() })
  await waitFor(() => expect(toggle.getAttribute('aria-checked')).toBe('false'))
  expect(saved).toEqual([{ key: 'lock_enabled', value: true }, { key: 'lock_enabled', value: false }])
})
