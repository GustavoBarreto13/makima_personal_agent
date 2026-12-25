// Tipos do registro rápido (spec 097). Espelham `webapp/backend/universal_capture.py` e `capture_store.py`.

/** O que o painel sabe gravar sozinho. */
export type Kind = 'expense' | 'income' | 'task' | 'note'

/** Opção de resposta quando há dúvida. `href` = o registro mora em outro agente. */
export interface Choice { kind: Kind | 'open' | 'chat'; label: string; href?: string; agent?: string }

/** Conta ou cartão para o seletor. */
export interface Account { id: string; name: string; type: 'account' | 'card' }

/** O que o servidor entendeu da frase. Nada foi gravado. */
export interface Preview {
  kind: Kind | 'open' | 'chat' | 'empty'
  agent: string | null
  confidence: 'high' | 'low'
  fields: Record<string, unknown>
  people: { id: string; name: string }[]
  warnings: string[]
  /** Até 3 opções; vazio = sem dúvida. */
  choices: Choice[]
  options: { categories: string[]; accounts: Account[] }
}

/** Resposta de um registro gravado. */
export interface Saved { status: string; summary: string; capture_id: string; href: string }

/** Um registro do histórico de 30 dias. */
export interface CaptureItem {
  id: string
  kind: Kind
  agent: string
  label: string
  /** Valor já em reais ("R$ 32"). Vem separado para o modo discreto poder esconder. */
  amount: string | null
  day: string | null
  status: 'saved' | 'undone'
  created_at: string
  href: string
  editable: boolean
  fields: Record<string, unknown>
}

/** Corpo do 409: o item mudou no agente depois do registro. */
export interface Conflict { message: string; changed: string[]; current: CaptureItem; saved: CaptureItem }
