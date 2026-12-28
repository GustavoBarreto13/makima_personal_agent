// Tipos do registro rápido (spec 097). Espelham `webapp/backend/universal_capture.py` e `capture_store.py`.

/** O que o painel sabe gravar sozinho. */
export type Kind = 'expense' | 'income' | 'task' | 'note'

/** Opção de resposta quando há dúvida. `href` = o registro mora em outro agente. */
export interface Choice {
  kind: Kind | 'open' | 'chat' | 'do'
  label: string
  href?: string
  agent?: string
  /** Só em `do`: qual ação direta (`direct.ts`) e os dados dela. */
  do?: string
  args?: Record<string, unknown>
}

/** Conta ou cartão para o seletor. */
export interface Account { id: string; name: string; type: 'account' | 'card' }

/** O que o servidor entendeu da frase. Nada foi gravado. */
export interface Preview {
  /** `action`: vira uma ação direta em outro agente; o nome dela vem em `fields.do`. */
  kind: Kind | 'open' | 'chat' | 'action' | 'empty'
  agent: string | null
  confidence: 'high' | 'low'
  fields: Record<string, unknown>
  people: { id: string; name: string }[]
  warnings: string[]
  /** Pessoas que a tarefa parece citar sem `@`. Só entram no registro se a pessoa tocar. */
  contacts?: { id: string; name: string }[]
  /** Segundo pedido da mesma linha, que fica para depois deste. */
  rest?: string
  /** Até 3 opções; vazio = sem dúvida. */
  choices: Choice[]
  options: { categories: string[]; accounts: Account[] }
  /** Dois ou mais pedidos na mesma frase: cada um com o próprio trecho e a própria prévia. */
  items?: Item[]
}

/** Um dos pedidos de uma frase com vários. */
export type Item = Omit<Preview, 'items' | 'rest'> & { text: string }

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
