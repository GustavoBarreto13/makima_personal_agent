import { describe, expect, it } from 'vitest'
import { ago, chipInfo, describePreview, summarize } from './sync'
import type { SyncStatus } from '../types'

const base = {
  configured: true, missing: [], enabled: true, repo: 'a/b', branch: 'master', root: '', running: false, pending: 0,
  synced_at: '2026-12-05T11:55:00Z', last_error: null, last_error_at: null, stats: {}, include: [], readonly: [], pending_items: [], history: [], merges: [], ai_merge: true,
} as SyncStatus

describe('chipInfo', () => {
  const now = Date.parse('2026-12-05T12:00:00Z')
  it('cobre os cinco estados, do mais urgente ao mais calmo', () => {
    expect(chipInfo({ ...base, enabled: false }, now).state).toBe('off')
    expect(chipInfo({ ...base, running: true, last_error: 'x' }, now).state).toBe('running')
    expect(chipInfo({ ...base, last_error: 'x', pending: 3 }, now).state).toBe('error')
    expect(chipInfo({ ...base, pending: 1 }, now)).toEqual({ state: 'pending', text: '1 pendente' })
    expect(chipInfo({ ...base, pending: 2 }, now).text).toBe('2 pendentes')
    expect(chipInfo(base, now)).toEqual({ state: 'synced', text: 'Sincronizado há 5 min' })
  })
})

describe('describePreview', () => {
  const none = { push: 0, pull: 0 }
  it('diz o que vai acontecer em uma frase', () => {
    expect(describePreview({ counts: { import: 1044 }, attachments: none })).toBe('Vai importar 1.044 notas do repositório.')
  })
  it('sem diferença, avisa que está tudo igual', () => {
    expect(describePreview({ counts: {}, attachments: none })).toMatch(/estão iguais/)
  })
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
