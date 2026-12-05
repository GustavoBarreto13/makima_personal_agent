// @vitest-environment jsdom
// Indicador de sincronização do topo do Caderno (spec 080, fatia 5b).

import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { mockLayoutApis, mockMatchMedia } from '../../../design/test-utils'
import type { SyncStatus } from '../types'

const api = vi.hoisted(() => ({ syncStatus: vi.fn() }))
vi.mock('../kurisuApi', () => ({ kurisuApi: api }))

import { SyncProvider } from '../lib/SyncProvider'
import { SyncChip } from './SyncChip'

beforeAll(() => { mockMatchMedia(false); mockLayoutApis() })
afterEach(() => { cleanup(); api.syncStatus.mockReset() })

const status = (over: Partial<SyncStatus> = {}): SyncStatus => ({
  configured: true, missing: [], enabled: true, repo: 'a/b', branch: 'master', root: '', running: false, pending: 0,
  synced_at: new Date().toISOString(), last_error: null, last_error_at: null, stats: {}, include: [], readonly: [], pending_items: [], history: [], merges: [], ai_merge: true, ...over,
})
const show = (onOpen: () => void = () => undefined) => render(<SyncProvider><SyncChip onOpen={onOpen} /></SyncProvider>)

describe('SyncChip', () => {
  it('mostra os pendentes e abre o diálogo ao clicar', async () => {
    api.syncStatus.mockResolvedValue(status({ pending: 2 }))
    const open = vi.fn()
    const user = userEvent.setup()
    show(open)
    await user.click(await screen.findByRole('button', { name: /2 pendentes/ }))
    expect(open).toHaveBeenCalled()
  })

  it('mostra o erro', async () => {
    api.syncStatus.mockResolvedValue(status({ last_error: 'O GitHub recusou o token.' }))
    show()
    expect(await screen.findByRole('button', { name: /Erro na sincronização/ })).toBeTruthy()
  })

  it('some quando o servidor não tem o espelho configurado', async () => {
    api.syncStatus.mockResolvedValue(status({ configured: false, enabled: false }))
    show()
    await vi.waitFor(() => expect(api.syncStatus).toHaveBeenCalled())
    await new Promise((r) => setTimeout(r, 30))
    expect(screen.queryByRole('button')).toBeNull()
  })
})
