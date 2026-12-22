// @vitest-environment jsdom
// Vibrações da revisão no app Android (spec 089, T052): cada momento tem a sua, e o site fica em silêncio.
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { Capacitor } from '@capacitor/core'
import { Haptics } from '@capacitor/haptics'
import { cardHaptic } from '../../../native/haptics'
import { reward } from './overdrive'

vi.mock('@capacitor/haptics', async original => ({ ...await original<object>(), Haptics: { impact: vi.fn(async () => {}), notification: vi.fn(async () => {}) } }))
const calls = () => [...vi.mocked(Haptics.impact).mock.calls.map(c => c[0]?.style), ...vi.mocked(Haptics.notification).mock.calls.map(c => c[0]?.type)].join('+')

beforeEach(() => { vi.useFakeTimers(); vi.clearAllMocks() })
afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks() })
const native = (on: boolean) => vi.spyOn(Capacitor, 'isNativePlatform').mockReturnValue(on)

async function felt(run: () => unknown) {
  vi.clearAllMocks()
  run()
  await vi.runAllTimersAsync()
  return calls()
}

it('virar, Bom, Fácil e bloco concluído vibram de quatro jeitos diferentes', async () => {
  native(true)
  const patterns = [
    await felt(() => cardHaptic('flip')),
    await felt(() => reward(null, null, 3, false, false)),
    await felt(() => reward(null, null, 4, false, false)),
    await felt(() => reward(null, null, 3, true, false)),
  ]
  expect(patterns).not.toContain('')
  expect(new Set(patterns).size).toBe(4)
})

it('fica em silêncio na web e enquanto o áudio do card toca', async () => {
  native(false)
  expect(await felt(() => { void cardHaptic('flip'); void reward(null, null, 4, true, false) })).toBe('')
  native(true)
  expect(await felt(() => reward(null, null, 4, true, false, true))).toBe('')
})

it('um aparelho sem vibrador não atrapalha a revisão', async () => {
  native(true)
  vi.mocked(Haptics.impact).mockRejectedValueOnce(new Error('sem vibrador'))
  await expect(cardHaptic('good')).resolves.toBeUndefined()
})
