// Caixa de entrada (spec 099): chamadas a /api/inbox. Guardar passa pela fila de escritas, então vale sem internet.

import { api } from '../lib/api'
import { writeOrQueue, type WriteResult } from '../lib/offlineWrites'
import type { IncomingKind } from './incoming'

export interface InboxItem {
  id: string
  kind: IncomingKind
  /** "Item protegido" quando é assunto de saúde. */
  title: string
  url: string | null
  text: string | null
  attachment_id: string | null
  source: string
  private: boolean
  project_id: number | null
  status: 'open' | 'sent' | 'archived' | 'deleted'
  sent_to: string | null
  created_at: string
}
export type InboxStatus = 'open' | 'sent' | 'archived'
export type SendTo = 'note' | 'task' | 'book' | 'movie' | 'series' | 'anime' | 'game' | 'place' | 'card' | 'meal'

export interface NewItem {
  kind: IncomingKind
  title: string
  url?: string
  body?: string
  source: string
  private: boolean
  /** Há um arquivo guardado no aparelho com a mesma chave (ver files.ts). */
  has_file?: true
}

const BASE = '/api/inbox'
const at = (id: string, step = '') => `${BASE}/${encodeURIComponent(id)}${step}`

export const inboxApi = {
  list: (status: InboxStatus, before?: string) =>
    api.get<{ items: InboxItem[]; has_more: boolean }>(`${BASE}?${new URLSearchParams({ status, ...(before ? { before } : {}) })}`),
  /** O item inteiro, com o conteúdo do protegido. */
  get: (id: string) => api.get<InboxItem>(at(id)),
  add: (id: string, body: NewItem): Promise<WriteResult<{ item?: InboxItem; existing?: InboxItem }>> => writeOrQueue('POST', BASE, body, id, true),
  edit: (id: string, body: { title?: string; project_id?: number | null; private?: boolean }) =>
    api.patch<InboxItem & { previous: { title?: string; project_id?: number | null; private?: boolean } }>(at(id), body),
  send: (id: string, to: SendTo, fields: Record<string, unknown>) => api.post<{ ref: string | null; href: string }>(at(id, '/send'), { to, fields }),
  archive: (id: string) => api.post<InboxItem>(at(id, '/archive'), {}),
  remove: (id: string) => api.post<InboxItem>(at(id, '/delete'), {}),
  undo: (id: string, force = false) => api.post<InboxItem>(at(id, '/undo'), { force }),
}
