// Tipos da home da Makima ("Hoje") — espelham GET /api/hub/today e GET /api/hub/summary.

import type { AgentId } from '../../design/core/agents'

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
  /** Foco pausado: o tempo fica parado. */
  paused?: boolean
  remaining_sec: number | null
  /** Cronômetro: conta para cima, a partir de `elapsed_sec`. */
  count_up?: boolean
  elapsed_sec?: number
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

/** Detalhes de uma tarefa da Kaguya. Faltam quando o item não é uma tarefa. */
export interface TaskDetails {
  list?: { id: number; name: string; color: string | null }
  /** 0 nenhuma · 1 baixa · 2 média · 3 alta */
  priority?: number
  space?: 'work' | 'personal'
  tags?: string[]
}

/** Tarefa sugerida: destaque do "Agora", prioridade ou uma das recolhidas. */
export interface Step extends TaskDetails {
  task_id: number
  title: string
  /** Primeira subtarefa aberta, se a tarefa já foi dividida. */
  first_step: string | null
  minutes: number
  /** Por que ela foi sugerida ("É rápida", "Cabe antes das 14:00"). */
  reason: string
  href: string
  /** Parece saúde: o widget da área de trabalho esconde o título. */
  private?: boolean
}

/** O que o botão de um item de "Quando quiser" faz. Sem ação, o item só abre. */
export type ResumeAction =
  | { type: 'episode'; label: string; payload: { agent: 'mai' | 'marin'; id: string; season?: number; episode: number } }
  | { type: 'pages'; label: string; payload: { agent: 'frieren'; id: string; at: number; total: number | null; unit: string } }
  | { type: 'focus'; label: string; payload: Record<string, never> }

/** Algo em andamento para continuar: livro, anime, série, jogo, nota, viagem. */
export interface ResumeItem {
  id: string
  agent: string
  title: string
  href: string
  action?: ResumeAction | null
}

// Payload completo da tela "Hoje" (GET /api/hub/today).
export interface TodayPayload {
  events?: HubEvent[]
  errors?: string[]
  resume?: ResumeItem[]
  /** Candidatas ao destaque; "Trocar" passa de uma para a outra. */
  first_steps?: Step[]
  /** No máximo três, contando o destaque. */
  priorities?: Step[]
  /** Até dez das que ficaram recolhidas; `more_count` diz quantas são ao todo. */
  more?: Step[]
  more_count?: number
  date: string
  now: { focus: FocusNow | null; next: NextEvent | null }
  attention: AttentionItem[]
  numbers: Record<string, Stat | null>
}

// ── Busca global ───────────────────────────────────────────────────────────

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
  /** Fotos que foram com a mensagem (ids dos anexos do Caderno). */
  images?: string[]
  created_at?: string
  /** O usuário apertou Parar: a resposta ficou pela metade. */
  stopped?: boolean
}

export interface HubEvent extends TaskDetails {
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
  /** Valor já registrado hoje no hábito, para o Desfazer devolver exatamente ele. */
  value?: number | null
  /** É um pagamento: abre a Nami e respeita "esconder valores". */
  payment?: boolean
  overdue?: boolean
  /** Compromisso da Kaguya: tem hora, mas não se conclui. */
  appointment?: boolean
  /** Parece saúde: o widget da área de trabalho esconde o título. */
  private?: boolean
}

/** Hábito do widget, feito ou não. */
export interface WidgetHabit extends HubEvent {
  habit: number
  icon: string | null
  color: string | null
  /** Meta: `times` vezes a cada `every` dias. */
  times: number
  every: number
  my_day: boolean
  done: boolean
  /** Outro agente marcou: não dá para desmarcar aqui. */
  auto: boolean
}

/** Opção de um filtro. `private` = o nome parece saúde e não aparece no widget fechado. */
export interface FilterOption { id: string; name: string; private?: boolean }

/** Sugestão do modo Lazer (GET /api/hub/leisure). */
export interface LeisureItem { agent: AgentId; ref: string; title: string; cover: string | null; reason: string; href: string }

/** Nota mostrada nos blocos de modo. */
export interface NoteLink { id: string; title: string; href: string }

/** Bloco do modo Trabalho (GET /api/hub/project/{id}). `found: false` = o projeto não existe mais. */
export type ProjectPayload = { found: false } | { found: true; id: number; name: string; tasks: HubEvent[]; total: number; notes: NoteLink[]; errors: string[] }

/** Bloco do modo Estudos (GET /api/hub/study). */
export type StudyPayload = { found: false } | { found: true; folder: string; name: string; notes: NoteLink[] }

export interface ChatSession {
  id: string
  title: string
  archived: boolean
  seed?: string
}
