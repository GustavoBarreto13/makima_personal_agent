// Tipos da Central de Avisos — espelham o que /api/notifications devolve (notifications/store.py).

export type ListView = 'unread' | 'all' | 'newsletters' | 'archived'
export type View = ListView | 'channels' | 'senders'

export interface Notice {
  id: number
  kind: string
  kind_label: string
  agent: string
  title: string
  summary: string
  body_format: 'telegram_html' | 'html'
  link: string | null
  sender_id: number | null
  created_at: string
  read_at: string | null
  archived_at: string | null
  read: boolean
  archived: boolean
  /** Só no detalhe (GET /{id}); já vem sanitizado do servidor. */
  body?: string
}

export interface NoticePage {
  items: Notice[]
  next_cursor: number | null
}

export interface UnreadCount {
  total: number
  by_agent: Record<string, number>
}

export type Channel = 'push' | 'whatsapp' | 'discord' | 'telegram'

export interface KindPref {
  kind: string
  agent: string
  label: string
  description: string
  long: boolean
  channels: Channel[]
  customized: boolean
}

export interface PrefsPayload {
  kinds: KindPref[]
  channels: Channel[]
}

export interface Sender {
  id: number
  from_addr: string
  from_name: string
  can_unsubscribe: boolean
  state: 'active' | 'hidden' | 'unsubscribed'
  editions: number
  last_seen_at: string | null
}

export interface UnsubscribeResult {
  action: 'done' | 'open' | 'none'
  url?: string
  message: string
}

export type BulkAction = 'read' | 'unread' | 'archive' | 'unarchive' | 'archive_read'

export interface ReaderPrefsState {
  art: string
  reader: import('../../design').ReaderPrefs
}
