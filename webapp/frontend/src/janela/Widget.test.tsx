// @vitest-environment jsdom
// A área de trabalho fica à vista: título de saúde só aparece quando a pessoa pede.

import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, it, vi } from 'vitest'

vi.mock('../pages/makima/makimaApi', () => ({ makimaApi: { widgetHabits: () => Promise.resolve({ date: '2026-12-26', items: [
  { id: 'a', agent: 'kaguya', title: 'Tomar remédio', href: '/kaguya', day: '2026-12-26', habit: 1, times: 1, every: 1, icon: null, color: null, private: true },
  { id: 'b', agent: 'kaguya', title: 'Ler 10 páginas', href: '/kaguya', day: '2026-12-26', habit: 2, times: 3, every: 7, icon: null, color: null },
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

it('o filtro da agenda só deixa passar o que combina, e nome de saúde não aparece fechado', async () => {
  const { passes, describe: say } = await import('./filters')
  const base = { id: 'a', agent: 'kaguya', title: 'x', href: '/', day: '2026-12-26' }
  const task = { ...base, list: { id: 3, name: 'Trabalho', color: null }, priority: 3, space: 'work' as const, tags: ['casa'] }
  const film = { ...base, agent: 'akane' }
  expect(passes(task, { list: { id: '3', name: 'Trabalho' }, priority: [2, 3], tag: { id: 'casa', name: 'casa' }, space: 'work' })).toBe(true)
  expect(passes(task, { priority: [0] })).toBe(false)
  // Sem lista nem prioridade, um filme não passa num filtro de tarefa
  expect([passes(film, {}), passes(film, { priority: [0] }), passes(film, { type: 'compromissos' })]).toEqual([true, false, true])
  const health = { list: { id: '9', name: 'Médicos', private: true } }
  expect([say(health, false), say(health, true)]).toEqual(['Filtro privado', 'Médicos'])
})
