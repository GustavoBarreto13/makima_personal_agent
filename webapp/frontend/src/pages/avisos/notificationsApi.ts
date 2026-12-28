// Camada de API da Central de Avisos (/api/notifications/*). Componentes nunca chamam `fetch` direto.

import { api } from '../../lib/api'
import type {
  BulkAction, Channel, DevicePrefs, ListView, Notice, NoticePage, PrefsPayload, Sender, UnreadCount, UnsubscribeResult,
} from './types'

const BASE = '/api/notifications'

/** Evento global: algo mudou (lida, arquivada…). O sino e a navegação recontam sozinhos. */
export const AVISOS_CHANGED = 'avisos:changed'
export const notifyChanged = (): void => { window.dispatchEvent(new Event(AVISOS_CHANGED)) }

export const avisosApi = {
  list: (view: ListView, opts: { read?: boolean; agent?: string | null; cursor?: number | null; limit?: number; subject?: string; state?: 'open' | 'decision'; group?: boolean } = {}) => {
    const q = new URLSearchParams({ view, limit: String(opts.limit ?? 40) })
    if (opts.read !== undefined) q.set('read', String(opts.read))
    if (opts.agent) q.set('agent', opts.agent)
    if (opts.cursor) q.set('cursor', String(opts.cursor))
    if (opts.subject) q.set('subject', opts.subject)
    if (opts.state) q.set('state', opts.state)
    if (opts.group) q.set('group', 'subject')
    return api.get<NoticePage>(`${BASE}?${q}`)
  },
  unreadCount: () => api.get<UnreadCount>(`${BASE}/unread-count`),
  get: (id: number) => api.get<Notice>(`${BASE}/${id}`),
  setState: (id: number, patch: { read?: boolean; archived?: boolean }) => api.patch<Notice>(`${BASE}/${id}`, patch),
  bulk: (body: { action: BulkAction; ids?: number[]; view?: ListView; agent?: string | null }) =>
    api.post<{ ids: number[]; count: number }>(`${BASE}/bulk`, body),

  prefs: () => api.get<PrefsPayload>(`${BASE}/prefs`),
  setChannels: (kind: string, channels: Channel[]) => api.put<{ kind: string; channels: Channel[] }>(`${BASE}/prefs/${kind}`, { channels }),

  /** Só no app do celular e no programa do Windows: o site responde 400. */
  devicePrefs: () => api.get<DevicePrefs>(`${BASE}/device-prefs`),
  setDevicePrefs: (body: { kinds?: Record<string, boolean>; quiet_minutes?: number }) => api.put<DevicePrefs>(`${BASE}/device-prefs`, body),

  senders: () => api.get<{ senders: Sender[] }>(`${BASE}/newsletters`),
  hideSender: (id: number) => api.post<{ status: string }>(`${BASE}/newsletters/${id}/hide`, {}),
  unhideSender: (id: number) => api.post<{ status: string }>(`${BASE}/newsletters/${id}/unhide`, {}),
  unsubscribe: (id: number) => api.post<UnsubscribeResult>(`${BASE}/newsletters/${id}/unsubscribe`, {}),
}
