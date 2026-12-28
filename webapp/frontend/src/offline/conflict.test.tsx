// @vitest-environment jsdom
// Conflito entre aparelhos e saída com pendências (spec 102): nada é decidido sozinho, e nada privado aparece na lista.

import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { QueuedRequest } from '../design/core/offlineQueue'
import { mockLayoutApis, mockMatchMedia } from '../design/test-utils'
import CompareFields from './CompareFields'
import { describeWrite } from './PendingWrites'

const resolve = vi.fn(async (_id: string, _fields: Record<string, unknown>) => {})
const discard = vi.fn((_id: string) => () => {})
vi.mock('../lib/offlineWrites', async (original) => ({
  ...(await original<object>()), resolveFailedWrite: (id: string, f: Record<string, unknown>) => resolve(id, f), discardFailedWrite: (id: string) => discard(id),
}))

const item: QueuedRequest = {
  id: 'a', method: 'PATCH', path: '/api/tasks/5', createdAt: '2026-12-27T12:00:00Z', attempts: 0, status: 409, body: { title: 'Meu', description: 'texto meu' },
  base: { title: 'Antes', description: '' }, conflict: { fields: ['title', 'description'], theirs: { title: 'Dele', description: 'texto dele' } },
}

describe('escolher o que fica', () => {
  beforeEach(() => { mockMatchMedia(); mockLayoutApis(); resolve.mockClear(); discard.mockClear() })
  afterEach(cleanup)

  it('texto pode ficar com os dois; nada é gravado antes de Guardar', async () => {
    render(<CompareFields item={item} onClose={() => {}} />)
    expect(screen.getByText('texto dele')).toBeTruthy()
    fireEvent.click(screen.getByText('Os dois'))
    expect(resolve).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Guardar' }))
    await waitFor(() => expect(resolve).toHaveBeenCalledWith('a', { title: 'Meu', description: 'texto dele\n\ntexto meu' }))
  })

  it('ficar com a do outro descarta a minha', () => {
    render(<CompareFields item={item} onClose={() => {}} />)
    fireEvent.click(screen.getByRole('button', { name: 'Ficar com a do outro' }))
    expect(discard).toHaveBeenCalledWith('a')
  })
})

it('a lista de envios nunca mostra texto do diário, da saúde nem das notas', () => {
  expect(describeWrite({ method: 'POST', path: '/api/journal/bullets', body: { content: 'x', title: 'segredo' } })).toBe('Momento do diário')
  expect(describeWrite({ method: 'POST', path: '/api/maomao/meals', body: { title: 'segredo' } })).toBe('Refeição')
  expect(describeWrite({ method: 'POST', path: '/api/kurisu/notes', body: { title: 'segredo' } })).toBe('Nota')
  expect(describeWrite({ method: 'POST', path: '/api/tasks', body: { title: 'Pilhas' } })).toBe('Tarefa: Pilhas')
})
