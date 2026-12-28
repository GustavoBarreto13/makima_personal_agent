// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { ToastHost } from '../design'
import { mockLayoutApis, mockMatchMedia } from '../design/test-utils'

const bridge = vi.hoisted(() => ({ installed: vi.fn(), actions: vi.fn(), add: vi.fn(), configure: vi.fn(), undo: vi.fn(), refresh: vi.fn() }))
vi.mock('../native/widgets', () => ({ phoneWidgets: bridge }))
import { Gallery } from './Gallery'

const show = () => render(<div className="ds-root"><Gallery onClose={() => {}} /><ToastHost /></div>)
afterEach(cleanup)
beforeEach(() => {
  mockMatchMedia(false)
  mockLayoutApis()
  Object.values(bridge).forEach((f) => f.mockReset().mockResolvedValue(undefined))
  bridge.installed.mockResolvedValue([{ appWidgetId: 7, model: 'tarefas', detail: 'Hoje · Casa' }, { appWidgetId: 8, model: 'tarefas', detail: 'Meu dia' }])
  bridge.actions.mockResolvedValue([{ id: 'a1', text: 'Concluída', label: 'Comprar café', at: Date.now(), state: 'done', waiting: false, message: '', canUndo: true }])
})

it('mostra os quatro principais, diferencia dois do mesmo tipo e desfaz o que foi feito na tela inicial', async () => {
  show()
  expect(await screen.findAllByRole('button', { name: /^Adicionar/ })).toHaveLength(4)
  fireEvent.click(screen.getByRole('button', { name: 'Ajustar Tarefas · Hoje · Casa' }))
  expect(bridge.configure).toHaveBeenCalledWith(7)
  fireEvent.click(screen.getByRole('button', { name: /^Desfazer: Concluída/ }))
  await waitFor(() => expect(bridge.undo).toHaveBeenCalledWith('a1'))
})

it('celular que não aceita o pedido ganha o passo a passo; cancelar não mostra nada', async () => {
  bridge.add.mockResolvedValueOnce('cancelled').mockResolvedValueOnce('unsupported')
  show()
  const add = await screen.findByRole('button', { name: 'Adicionar Agenda' })
  fireEvent.click(add)
  await waitFor(() => expect(bridge.installed).toHaveBeenCalledTimes(2))
  expect(screen.queryByText(/está na tela inicial/)).toBeNull()
  fireEvent.click(add)
  expect(await screen.findByText('Segure um espaço vazio')).toBeTruthy()
})

it('app antigo: pede para atualizar', async () => {
  bridge.installed.mockRejectedValue(new Error('not implemented'))
  show()
  expect(await screen.findByText('Atualize o app para usar a galeria.')).toBeTruthy()
})
