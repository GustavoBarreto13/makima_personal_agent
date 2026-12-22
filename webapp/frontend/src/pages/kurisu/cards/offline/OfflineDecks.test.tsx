// @vitest-environment jsdom
import { act, cleanup, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { ToastHost } from '../../../../design'
import { __resetToasts } from '../../../../design/headless/toast'
import { __resetUndo, canUndo, offerUndo, undo, type Action } from '../undo'
import { fakeIndexedDB } from './fakeIdb'
import { offlineCards } from './runtime'
import { OfflineDeckButton, type useOfflineDecks } from './OfflineDecks'

afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); sessionStorage.clear(); __resetToasts(); __resetUndo() })

const offline = (online: boolean): ReturnType<typeof useOfflineDecks> => ({
  state: { pins: new Map([[1, true]]), bytes: 10, refused: [] },
  job: undefined, online, running: false, change: vi.fn(), discard: vi.fn(), available: true,
})
const button = () => screen.getByText('Apagar mídia do aparelho').closest('button')!

it('sem internet, apagar a mídia fica desabilitado e explica o motivo, porque o Desfazer precisa baixar de novo', () => {
  const { rerender } = render(<OfflineDeckButton id={1} offline={offline(false)} />)
  expect(button().disabled).toBe(true)
  const hint = document.getElementById(button().getAttribute('aria-describedby')!)
  expect(hint?.textContent).toContain('internet')
  rerender(<OfflineDeckButton id={1} offline={offline(true)} />)
  expect(button().disabled).toBe(false)
  expect(button().hasAttribute('aria-describedby')).toBe(false)
})

it.each(['offline_download', 'offline_remove'] as const)('sem internet, o Desfazer de %s não mexe na mídia, explica e continua disponível', async kind => {
  vi.stubGlobal('indexedDB', fakeIndexedDB())
  vi.stubGlobal('caches', { open: vi.fn(), delete: vi.fn() })
  vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(false)
  const download = vi.spyOn(await offlineCards(), 'download').mockResolvedValue(undefined)
  const action: Action = { kind, offlineDeck: 1, text: 'Pronto.' }
  render(<ToastHost />)
  act(() => offerUndo(action))
  await act(() => undo())
  expect(download).not.toHaveBeenCalled()
  expect(canUndo(action)).toBe(true)
  expect(screen.getByText(/conecte-se à internet/)).toBeTruthy()
})
