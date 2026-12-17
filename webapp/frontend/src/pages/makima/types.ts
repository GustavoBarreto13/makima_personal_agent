// Tipos da home da Makima ("Hoje") — espelham GET /api/hub/today e GET /api/hub/summary.

/** Número já formatado pelo backend (o front só exibe). */
export interface Stat {
  v: string
  k: string
  href?: string
}

/** Resumo por agente (GET /api/hub/summary). `null` = o agente falhou naquele cálculo. */
export type HubSummary = Record<string, { stat: Stat; stat2: Stat } | null>

// Sessão de foco em andamento exibida no bloco "Agora".
export interface FocusNow {
  id: number
  title: string
  phase: 'foco' | 'pausa' | null
  remaining_sec: number | null
  href: string
}

// Próximo compromisso agendado exibido no bloco "Agora".
export interface NextEvent {
  id?: string
  title: string
  time: string
  href: string
}

// Nível de urgência visual de um aviso de atenção.
export type AttentionTone = 'danger' | 'warn' | 'info'

// Item de atenção pendente retornado por um agente para a home.
export interface AttentionItem {
  id: string
  agent: string
  tone: AttentionTone
  /** Ícone do tipo do aviso (tarefa, conta, aniversário). A cor vem do `tone`, o significado vem do ícone. */
  icon?: 'task' | 'money' | 'cake'
  label: string
  action: string
  href: string
}

// Payload completo da tela "Hoje" (GET /api/hub/today).
export interface TodayPayload {
  events?: HubEvent[]
  errors?: string[]
  resume?: HubEvent[]
  date: string
  now: { focus: FocusNow | null; next: NextEvent | null }
  attention: AttentionItem[]
  numbers: Record<string, Stat | null>
}

// ── Captura universal ──────────────────────────────────────────────────────

// Tipos de registro suportados pela captura universal.
export type CaptureKind = 'expense' | 'income' | 'task'

// Prévia interpretada pelo backend antes de confirmar a captura universal.
export interface CapturePreview {
  kind: CaptureKind | 'empty'
  agent: 'nami' | 'kaguya' | null
  confidence: 'high' | 'low'
  title: string
  summary: string
  fields: Record<string, unknown>
  people: { id: string; name: string; mention: string }[]
  warnings: string[]
  /** Categorias da Nami para o seletor da prévia editável. */
  options?: { categories: string[] }
}

// Referência mínima para desfazer uma captura recém-salva.
export interface CaptureUndo {
  kind: CaptureKind
  id: string
}

// ── Busca global ───────────────────────────────────────────────────────────

// Resultado individual da busca global entre agentes.
export interface SearchHit {
  id: string
  group: string
  agent: string
  label: string
  icon: string
  href: string
}

// ── Chat com o Hermes ──────────────────────────────────────────────────────

// Ação executada por uma ferramenta de agente durante uma resposta do chat.
export interface ChatAction {
  state?: "confirmed" | "failed"
  call_id?: string
  agent: string | null
  tool: string
  label: string
  /** Só uma consulta (leitura): não vira cartão, apenas mostra o retrato do agente na resposta. */
  read?: boolean
}

// Mensagem do histórico do chat com o Hermes.
export interface ChatMessage {
  id: number | string
  role: 'user' | 'assistant'
  content: string
  actions: ChatAction[]
  created_at?: string
  /** O usuário apertou Parar: a resposta ficou pela metade. */
  stopped?: boolean
}

export interface HubEvent {
  id: string
  agent: string
  title: string
  href: string
  day: string
  time?: string
  task?: number
  habit?: number
  target?: number
  unit?: string
  overdue?: boolean
}

export interface ChatSession {
  id: string
  title: string
  archived: boolean
  seed?: string
}
