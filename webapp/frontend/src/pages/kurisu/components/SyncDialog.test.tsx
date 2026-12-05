// @vitest-environment jsdom
// Diálogo de sincronização com o Obsidian (spec 080, fatia 5), com a API da Kurisu simulada.

import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { mockLayoutApis, mockMatchMedia } from '../../../design/test-utils'
import type { SyncStatus } from '../types'

const api = vi.hoisted(() => ({ syncStatus: vi.fn(), syncConnect: vi.fn(), syncRun: vi.fn(), syncPreview: vi.fn(), syncRestoreMerge: vi.fn() }))
vi.mock('../kurisuApi', () => ({ kurisuApi: api }))

import { SyncProvider } from '../lib/SyncProvider'
import { SyncDialog } from './SyncDialog'

beforeAll(() => { mockMatchMedia(false); mockLayoutApis() })
afterEach(() => { cleanup(); Object.values(api).forEach((m) => m.mockReset()) })

const status = (over: Partial<SyncStatus> = {}): SyncStatus => ({
  configured: true, missing: [], enabled: true, repo: 'dono/vault', branch: 'main', root: '', running: false, pending: 0, include: [], readonly: [], pending_items: [], history: [], merges: [], ai_merge: true,
  synced_at: new Date().toISOString(), last_error: null, last_error_at: null, stats: {}, ...over,
})

const open = () => render(<SyncProvider><SyncDialog onClose={() => undefined} onOpenNote={() => undefined} /></SyncProvider>)

describe('SyncDialog', () => {
  it('servidor sem configuração lista o que falta, sem botão de conectar', async () => {
    api.syncStatus.mockResolvedValue(status({ configured: false, enabled: false, missing: ['NOTES_GIT_TOKEN'] }))
    open()
    expect(await screen.findByText('NOTES_GIT_TOKEN')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Conectar' })).toBeNull()
  })

  it('notas que a IA juntou aparecem com a opção de voltar a uma das versões', async () => {
    const merge = { id: 7, note_id: 'n1', title: 'Ideia', path: 'Ideia.md', restored: null, at: new Date().toISOString() }
    api.syncStatus.mockResolvedValue(status({ merges: [merge], stats: { ai_merged: [{ id: 'n1', merge_id: 7, title: 'Ideia' }] } }))
    api.syncRestoreMerge.mockResolvedValue({ status: 'ok' })
    const user = userEvent.setup()
    open()
    expect(await screen.findByText(/A IA juntou 1 nota/)).toBeTruthy()
    await user.click(screen.getByRole('button', { name: 'Versão do Obsidian' }))
    await waitFor(() => expect(api.syncRestoreMerge).toHaveBeenCalledWith(7, 'theirs'))
  })

  it('ligado: "Sincronizar agora" dispara o ciclo', async () => {
    api.syncStatus.mockResolvedValue(status({ pending: 0 }))
    api.syncRun.mockResolvedValue({ status: 'started' })
    const user = userEvent.setup()
    open()
    await user.click(await screen.findByRole('button', { name: 'Sincronizar agora' }))
    await waitFor(() => expect(api.syncRun).toHaveBeenCalled())
  })
})
