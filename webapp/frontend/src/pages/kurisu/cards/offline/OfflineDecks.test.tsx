// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { OfflineDeckButton, type useOfflineDecks } from './OfflineDecks'

afterEach(cleanup)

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
