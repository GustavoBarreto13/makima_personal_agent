// @vitest-environment jsdom
import { act, cleanup, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { ToastHost } from '../../../../design'
import { __resetToasts } from '../../../../design/headless/toast'
import { __resetUndo, canUndo, offerUndo, undo, type Action } from '../undo'
import { fakeIndexedDB } from './fakeIdb'
import { offlineCards } from './runtime'
import { OfflineDeckStatus, offlineItem, type useOfflineDecks } from './OfflineDecks'

afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); sessionStorage.clear(); __resetToasts(); __resetUndo() })

const offline = (online: boolean): ReturnType<typeof useOfflineDecks> => ({
  state: { pins: new Map([[1, true]]), bytes: 10, refused: [] },
  job: undefined, online, running: false, change: vi.fn(), discard: vi.fn(), available: true,
})
it('sem internet, apagar a mídia fica travado e diz por quê, porque o Desfazer precisa baixar de novo', () => {
  expect(offlineItem(1, offline(false))).toMatchObject({ disabled: true, label: 'Apagar do aparelho (só com internet)' })
  expect(offlineItem(1, offline(true))).toMatchObject({ disabled: false, label: 'Apagar mídia do aparelho' })
  expect(offlineItem(2, offline(false))).toBeUndefined()
  const now = offline(true)
  offlineItem(2, now)!.onSelect()
  expect(now.change).toHaveBeenCalledWith(2, false)
})

it('a linha de mídia só aparece quando há mídia guardada', () => {
  const now = offline(true)
  const { rerender } = render(<OfflineDeckStatus offline={now} />)
  expect(screen.getByText(/Mídia no aparelho/)).toBeTruthy()
  rerender(<OfflineDeckStatus offline={{ ...now, state: { ...now.state!, bytes: 0 } }} />)
  expect(screen.queryByText(/Mídia no aparelho/)).toBeNull()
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
