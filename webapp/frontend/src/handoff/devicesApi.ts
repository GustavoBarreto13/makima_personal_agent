// Aparelhos conectados e "continuar em outro aparelho" (spec 093, história 12, e spec 103).

import { api } from '../lib/api'

export interface Device {
  id: string
  name: string
  platform: 'android' | 'windows'
  last_used_at: string
  /** É o aparelho em que a pessoa está. */
  current: boolean
  accepts_items: boolean
  accepts_push: boolean
}
export type DeviceChange = Partial<Pick<Device, 'name' | 'accepts_items' | 'accepts_push'>>

/** Tela ou item dos Guardados que outro aparelho enviou e espera resposta aqui. */
export interface Incoming {
  id: string; from_name: string; path: string; title: string
  kind: 'screen' | 'item'
  inbox_id: string | null
  /** Assunto de saúde: vem sem título. */
  private: boolean
  /** O item foi apagado depois do envio. */
  gone: boolean
}
export interface Sent { id: string; to_name: string; title: string; kind: 'screen' | 'item'; status: 'pending' | 'accepted' | 'saved' | 'refused' | 'cancelled' | 'expired' }

const BASE = '/api/devices'

export const devicesApi = {
  list: () => api.get<{ devices: Device[] }>(BASE).then((r) => r.devices),
  /** Muda nome ou permissão e devolve o que era antes, para o Desfazer. */
  edit: (id: string, body: DeviceChange) => api.patch<DeviceChange & { previous: DeviceChange }>(`${BASE}/${encodeURIComponent(id)}`, body),
  /** "Avisar só no aparelho em uso", para a conta toda. */
  onlyActive: () => api.get<{ only_active: boolean }>(BASE).then((r) => r.only_active),
  setOnlyActive: (on: boolean) => api.put(`${BASE}/only-active`, { on }),
  /** Este aparelho está em uso agora. */
  active: () => api.post(`${BASE}/active`, {}),
  disconnect: (id: string) => api.del(`${BASE}/${encodeURIComponent(id)}`),
  /** Deixa outro aparelho criar um código novo da Makima (10 minutos, uma vez). */
  unlock: (id: string) => api.post(`${BASE}/${encodeURIComponent(id)}/unlock`, {}),
  /** Este aparelho usa a liberação. 404 = não foi liberado, já usou ou passou do prazo. */
  useUnlock: () => api.post(`${BASE}/me/unlock/use`, {}),
  handoffs: () => api.get<{ incoming: Incoming[]; sent: Sent[]; only_active: boolean }>(`${BASE}/handoff`),
  send: (to_device: string, what: { path: string; title: string } | { inbox_id: string }) => api.post<{ id: string }>(`${BASE}/handoff`, { to_device, ...what }),
  /** `reopen` desfaz a recusa; `unsave`, o Guardar; `cancel` é de quem enviou. */
  answer: (id: string, answer: 'accept' | 'save' | 'unsave' | 'refuse' | 'reopen' | 'cancel') => api.post(`${BASE}/handoff/${encodeURIComponent(id)}/${answer}`, {}),
}

/** "hoje às 14:05" ou "24 dez. às 09:10", no horário de São Paulo. */
export function lastUse(iso: string, now = new Date()): string {
  const at = new Date(iso)
  const day = (d: Date) => d.toLocaleDateString('pt-BR', { timeZone: 'America/Sao_Paulo', day: 'numeric', month: 'short' })
  const time = at.toLocaleTimeString('pt-BR', { timeZone: 'America/Sao_Paulo', hour: '2-digit', minute: '2-digit' })
  return `${day(at) === day(now) ? 'hoje' : day(at)} às ${time}`
}
