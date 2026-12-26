// @vitest-environment jsdom
// A área de trabalho fica à vista: título de saúde só aparece quando a pessoa pede.

import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, it, vi } from 'vitest'

vi.mock('../pages/makima/makimaApi', () => ({ makimaApi: { today: () => Promise.resolve({
  date: '2026-12-26', now: { focus: null, next: null }, attention: [], numbers: {}, events: [
    { id: 'a', agent: 'kaguya', title: 'Tomar remédio', href: '/kaguya', day: '2026-12-26', habit: 1, private: true },
    { id: 'b', agent: 'kaguya', title: 'Ler 10 páginas', href: '/kaguya', day: '2026-12-26', habit: 2 },
  ] }) } }))
// O jsdom não tem `matchMedia`, que o tema claro/escuro consulta.
vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }))
const w = window as { __TAURI_INTERNALS__?: unknown }
afterEach(() => { cleanup(); delete w.__TAURI_INTERNALS__ })

it('esconde o item privado até a pessoa revelar neste widget', async () => {
  const invoke = vi.fn((c: string) => Promise.resolve(c === 'desktop_info' ? { version: '0.3.0', features: ['widgets'] } : c === 'widgets_list' ? { widgets: [{ id: 0, kind: 'habitos', reveal: false }], hidden: false } : null))
  w.__TAURI_INTERNALS__ = { invoke, metadata: { currentWindow: { label: 'widget-0' } } }
  const { Janela } = await import('./Janela')
  const { Routes, Route } = await import('react-router-dom')
  render(<MemoryRouter initialEntries={['/janela/widget/habitos/0']}><Routes><Route path="/janela/*" element={<Janela />} /></Routes></MemoryRouter>)
  await screen.findByText('Ler 10 páginas')
  expect(document.body.innerHTML).not.toContain('remédio')
  fireEvent.click(screen.getByRole('button', { name: 'Opções do widget' }))
  fireEvent.click(screen.getByRole('menuitem', { name: 'Mostrar itens privados' }))
  await screen.findByText('Tomar remédio')
  expect(invoke).toHaveBeenCalledWith('widget_reveal', { id: 0, reveal: true })
})
