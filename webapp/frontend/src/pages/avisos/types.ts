// Tipos da Central de Avisos — espelham o que /api/notifications devolve (notifications/store.py).

// Abas de listagem de avisos na Central de Avisos.
export type ListView = 'notifications' | 'newsletters' | 'archived'
/** Filtro de leitura das abas Notificações e Newsletters (o padrão é `unread`). */
export type ReadFilter = 'unread' | 'read'
// Todas as visões navegáveis da Central de Avisos.
export type View = ListView | 'channels' | 'senders'

// Registro de um aviso ou newsletter retornado pela API de notificações.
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
  /** Item de que o aviso fala (`task:42`). */
  subject?: string | null
  /** Quantos avisos mais antigos do mesmo assunto ficaram atrás deste. */
  more?: number
  /** Ainda espera uma resposta da pessoa. */
  decision?: boolean
  /** Só no detalhe (GET /{id}); já vem sanitizado do servidor. */
  body?: string
}

// Página de avisos com cursor para paginação incremental.
export interface NoticePage {
  items: Notice[]
  next_cursor: number | null
}

// Contadores de avisos não lidos por agente e newsletters.
export interface UnreadCount {
  /** Notificações não lidas (o que o sino conta — newsletters ficam de fora). */
  total: number
  by_agent: Record<string, number>
  /** Newsletters não lidas (número ao lado da aba Newsletters). */
  newsletters: number
}

// Canais de entrega suportados para envio de notificações.
export type Channel = 'push' | 'whatsapp' | 'discord' | 'telegram'

// Preferência de canais configurada para um tipo específico de notificação.
export interface KindPref {
  kind: string
  agent: string
  label: string
  description: string
  long: boolean
  channels: Channel[]
  customized: boolean
}

// Resposta do endpoint de preferências com os tipos e canais disponíveis.
export interface PrefsPayload {
  kinds: KindPref[]
  channels: Channel[]
}

/** O que ESTE aparelho mostra (spec 100). `quiet_until` = silêncio até essa hora. */
export interface DevicePrefs { kinds: Record<string, boolean>; quiet_until: string | null }

// Remetente de newsletter rastreado pela Central de Avisos.
export interface Sender {
  id: number
  from_addr: string
  from_name: string
  can_unsubscribe: boolean
  state: 'active' | 'hidden' | 'unsubscribed'
  editions: number
  last_seen_at: string | null
}

// Resultado da tentativa de descadastro (unsubscribe) de um remetente.
export interface UnsubscribeResult {
  action: 'done' | 'open' | 'none'
  url?: string
  message: string
}

// Ações em lote suportadas sobre múltiplos avisos.
export type BulkAction = 'read' | 'unread' | 'archive' | 'unarchive' | 'archive_read'

// Estado de preferências visuais e de leitura persistido pela Central de Avisos.
export interface ReaderPrefsState {
  art: string
  reader: import('../../design').ReaderPrefs
}
