// @vitest-environment jsdom
// Diálogo de sincronização com o Obsidian (spec 080, fatia 5), com a API da Kurisu simulada.

import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { mockLayoutApis, mockMatchMedia } from '../../../design/test-utils'
import type { SyncStatus } from '../types'

const api = vi.hoisted(() => ({ syncStatus: vi.fn(), syncConnect: vi.fn(), syncRun: vi.fn() }))
vi.mock('../kurisuApi', () => ({ kurisuApi: api }))

import { ago, summarize, SyncDialog } from './SyncDialog'

beforeAll(() => { mockMatchMedia(false); mockLayoutApis() })
afterEach(() => { cleanup(); Object.values(api).forEach((m) => m.mockReset()) })

const status = (over: Partial<SyncStatus> = {}): SyncStatus => ({
  configured: true, missing: [], enabled: true, repo: 'dono/vault', branch: 'main', root: '', running: false, pending: 0,
  synced_at: new Date().toISOString(), last_error: null, last_error_at: null, stats: {}, ...over,
})

describe('ago / summarize', () => {
  const now = Date.parse('2026-12-05T12:00:00Z')
  it('conta o tempo em português', () => {
    expect(ago(null, now)).toBe('nunca')
    expect(ago('2026-12-05T11:59:40Z', now)).toBe('agora há pouco')
    expect(ago('2026-12-05T11:55:00Z', now)).toBe('há 5 min')
    expect(ago('2026-12-05T09:00:00Z', now)).toBe('há 3 h')
    expect(ago('2026-12-03T12:00:00Z', now)).toBe('há 2 dias')
  })
  it('resume o ciclo e fica vazio quando nada mudou', () => {
    expect(summarize({ pushed: 2, imported: 1, attachments_pushed: 3 })).toBe('2 enviadas · 1 importada · 3 anexos enviados')
    expect(summarize({ idle: true })).toBe('')
  })
})

describe('SyncDialog', () => {
  it('servidor sem configuração lista o que falta, sem botão de conectar', async () => {
    api.syncStatus.mockResolvedValue(status({ configured: false, enabled: false, missing: ['NOTES_GIT_TOKEN'] }))
    render(<SyncDialog onClose={() => undefined} onChanged={() => undefined} />)
    expect(await screen.findByText('NOTES_GIT_TOKEN')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Conectar' })).toBeNull()
  })

  it('configurado mas desligado: conecta e mostra o resultado', async () => {
    api.syncStatus.mockResolvedValueOnce(status({ enabled: false })).mockResolvedValue(status({ enabled: true }))
    api.syncConnect.mockResolvedValue({ enabled: true, message: 'Conectado. O repositório tem 12 nota(s) e o Caderno 3.' })
    const user = userEvent.setup()
    render(<SyncDialog onClose={() => undefined} onChanged={() => undefined} />)
    await user.click(await screen.findByRole('button', { name: 'Conectar' }))
    expect(api.syncConnect).toHaveBeenCalledWith(true)
    expect(await screen.findByText(/Sincronizado/)).toBeTruthy()
  })

  it('ligado: mostra o estado e "Sincronizar agora" dispara o ciclo', async () => {
    api.syncStatus.mockResolvedValue(status({ pending: 2, stats: { pushed: 1 } }))
    api.syncRun.mockResolvedValue({ status: 'started' })
    const user = userEvent.setup()
    render(<SyncDialog onClose={() => undefined} onChanged={() => undefined} />)
    expect(await screen.findByText(/2 notas esperam/)).toBeTruthy()
    expect(screen.getByText('1 enviada')).toBeTruthy()
    await user.click(screen.getByRole('button', { name: 'Sincronizar agora' }))
    await waitFor(() => expect(api.syncRun).toHaveBeenCalled())
  })

  it('erro e conflitos aparecem com a explicação de que nada se perdeu', async () => {
    api.syncStatus.mockResolvedValue(status({ last_error: 'O GitHub recusou o token.', last_error_at: new Date().toISOString(), stats: { conflicts: ['Ideia'] } }))
    render(<SyncDialog onClose={() => undefined} onChanged={() => undefined} />)
    expect(await screen.findByRole('alert')).toBeTruthy()
    expect(screen.getByText(/O GitHub recusou o token\./)).toBeTruthy()
    expect(screen.getByText(/nada foi perdido/)).toBeTruthy()
    expect(screen.getByText(/Ideia/)).toBeTruthy()
  })

  it('terminar um ciclo avisa a tela para recarregar as notas', async () => {
    api.syncStatus.mockResolvedValueOnce(status({ running: true })).mockResolvedValue(status({ running: false }))
    const changed = vi.fn()
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      render(<SyncDialog onClose={() => undefined} onChanged={changed} />)
      expect(await screen.findByText('Sincronizando…')).toBeTruthy()
      await vi.advanceTimersByTimeAsync(3100)
      await waitFor(() => expect(changed).toHaveBeenCalled())
    } finally { vi.useRealTimers() }
  })
})
