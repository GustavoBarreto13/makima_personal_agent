// Aparelhos conectados e "continuar em outro aparelho" (spec 093, história 12).

import { api } from '../lib/api'

export interface Device {
  id: string
  name: string
  platform: 'android' | 'windows'
  last_used_at: string
  /** É o aparelho em que a pessoa está. */
  current: boolean
}

/** Tela que outro aparelho enviou e espera resposta aqui. */
export interface Incoming { id: string; from_name: string; path: string; title: string }
export interface Sent { id: string; to_name: string; title: string; status: 'pending' | 'accepted' | 'refused' | 'cancelled' | 'expired' }

const BASE = '/api/devices'

export const devicesApi = {
  list: () => api.get<{ devices: Device[] }>(BASE).then((r) => r.devices),
  disconnect: (id: string) => api.del(`${BASE}/${encodeURIComponent(id)}`),
  handoffs: () => api.get<{ incoming: Incoming[]; sent: Sent[] }>(`${BASE}/handoff`),
  send: (to_device: string, path: string, title: string) => api.post<{ id: string }>(`${BASE}/handoff`, { to_device, path, title }),
  /** `reopen` desfaz a recusa; `cancel` é de quem enviou. */
  answer: (id: string, answer: 'accept' | 'refuse' | 'reopen' | 'cancel') => api.post(`${BASE}/handoff/${encodeURIComponent(id)}/${answer}`, {}),
}

/** "hoje às 14:05" ou "24 dez. às 09:10", no horário de São Paulo. */
export function lastUse(iso: string, now = new Date()): string {
  const at = new Date(iso)
  const day = (d: Date) => d.toLocaleDateString('pt-BR', { timeZone: 'America/Sao_Paulo', day: 'numeric', month: 'short' })
  const time = at.toLocaleTimeString('pt-BR', { timeZone: 'America/Sao_Paulo', hour: '2-digit', minute: '2-digit' })
  return `${day(at) === day(now) ? 'hoje' : day(at)} às ${time}`
}
