// @vitest-environment jsdom
// Aviso entre o campo de seção e a "Nota completa" da mesma página (spec 080, fatia 7c).

import { describe, expect, it, vi } from 'vitest'
import { announceItemNote, onItemNoteChanged } from './itemNoteSync'

describe('itemNoteSync', () => {
  it('quem grava não se ouve; o outro editor da mesma nota ouve', () => {
    const section = vi.fn()
    const full = vi.fn()
    const offSection = onItemNoteChanged('frieren', 'book', 'b1', 'section', section)
    const offFull = onItemNoteChanged('frieren', 'book', 'b1', 'full', full)
    announceItemNote('frieren', 'book', 'b1', 'full')
    expect(section).toHaveBeenCalledTimes(1)
    expect(full).not.toHaveBeenCalled()
    offSection(); offFull()
  })

  it('não vaza para a nota de outro item e para de ouvir depois de desligar', () => {
    const fn = vi.fn()
    const off = onItemNoteChanged('akane', 'movie', 'm1', 'section', fn)
    announceItemNote('akane', 'movie', 'm2', 'full')
    announceItemNote('frieren', 'movie', 'm1', 'full')
    expect(fn).not.toHaveBeenCalled()
    off()
    announceItemNote('akane', 'movie', 'm1', 'full')
    expect(fn).not.toHaveBeenCalled()
  })
})
