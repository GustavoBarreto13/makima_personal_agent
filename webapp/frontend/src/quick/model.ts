// Regras do painel Registrar sem tela: da prévia do servidor (mais o que a pessoa corrigiu) sai o rascunho, e dele o
// que será enviado. Puro, para dar para testar sem abrir o painel.

import type { CaptureItem, Kind, Preview } from './types'

/** O que será salvo, já no formato dos campos da tela. */
export interface Draft {
  kind: Kind
  title: string
  valor: number | null
  categoria: string
  /** 'account:<id>', 'card:<id>' ou '' (não escolhida). */
  source: string
  /** AAAA-MM-DD ou ''. Dinheiro sem data = hoje. */
  data: string
  /** Texto da nota. */
  body: string
}

/** Campos que a pessoa corrigiu à mão. Valem por cima do que o servidor entendeu. */
export type Hand = Partial<Draft>

const KINDS: readonly string[] = ['expense', 'income', 'task', 'note']
export const isKind = (k: string): k is Kind => KINDS.includes(k)
export const isMoney = (k: string): boolean => k === 'expense' || k === 'income'
const str = (v: unknown): string => (v === null || v === undefined ? '' : String(v))

/** Lê os campos do servidor (prévia ou item salvo) para o formato da tela. */
function fromFields(kind: Kind, f: Record<string, unknown>): Draft {
  return {
    kind, title: str(f.name ?? f.title), valor: typeof f.valor === 'number' ? f.valor : null, categoria: str(f.categoria) || 'Inbox',
    source: f.card_id ? `card:${str(f.card_id)}` : f.account_id ? `account:${str(f.account_id)}` : '',
    data: str(f.data ?? f.due_date), body: str(f.body),
  }
}

/**
 * Monta o rascunho mostrado na tela.
 *
 * Trocar o tipo de "Gasto" para "Tarefa" volta ao texto original: em "3 maçãs" o servidor separou o 3 como valor, e a
 * tarefa precisa dele de volta. A data também não passa de um para o outro (o "hoje" do gasto viraria um prazo).
 */
export function draftOf(p: Preview | null, text: string, hand: Hand): Draft {
  const said = text.trim()
  const parsed = p && isKind(p.kind) ? p.kind : null
  const kind = hand.kind ?? parsed ?? 'task'
  const base = fromFields(kind, p?.fields ?? {})
  const sameFamily = parsed !== null && isMoney(parsed) === isMoney(kind) && (parsed === 'note') === (kind === 'note')
  if (!sameFamily) {
    base.data = ''
    // De tarefa para gasto, o título já limpo serve de descrição; nos outros casos vale a frase inteira.
    if (!(parsed === 'task' && isMoney(kind))) base.title = said
  }
  if (parsed !== 'note') base.body = said
  return { ...base, ...hand, kind }
}

/** Rascunho de um item já salvo, para corrigir. */
export const draftFromItem = (item: CaptureItem): Draft => fromFields(item.kind, item.fields)

/** A correção feita à mão continua valendo depois de mudar o texto? Só se o tipo não mudou, ou se a pessoa escolheu o tipo. */
export function keepHand(hand: Hand, before: Preview | null, after: Preview): Hand {
  return hand.kind || !before || before.kind === after.kind ? hand : {}
}

/** Campos no formato que o servidor espera para cada tipo. */
export function fieldsOf(d: Draft): Record<string, unknown> {
  if (d.kind === 'note') return { body: d.body.trim() }
  if (d.kind === 'task') return { title: d.title.trim(), due_date: d.data || null }
  const [type, id] = d.source.split(':')
  return {
    name: d.title.trim(), valor: d.valor, tipo: d.kind === 'income' ? 'Receita' : 'Despesa',
    categoria: d.kind === 'income' ? 'Receita' : d.categoria, ...(d.data ? { data: d.data } : {}),
    // Os dois sempre vão: ao trocar de cartão para conta, o cartão antigo precisa sair.
    account_id: type === 'account' ? id : null, card_id: type === 'card' ? id : null,
  }
}

/** O primeiro dado obrigatório que falta, com a pergunta a mostrar (`null` = pode salvar). */
export function missingOf(d: Draft, accounts: number): { field: 'valor' | 'title' | 'body' | 'source'; ask: string } | null {
  if (isMoney(d.kind) && !(d.valor !== null && d.valor > 0)) return { field: 'valor', ask: 'Qual foi o valor?' }
  // Só pergunta se há o que escolher: sem internet a lista vem vazia, e o servidor usa a conta genérica.
  if (isMoney(d.kind) && !d.source && accounts > 0) return { field: 'source', ask: d.kind === 'income' ? 'Em qual conta entrou?' : 'De qual conta saiu?' }
  if (d.kind === 'task' && !d.title.trim()) return { field: 'title', ask: 'O que precisa ser feito?' }
  if (d.kind === 'note' && !d.body.trim()) return { field: 'body', ask: 'Escreva o texto da nota.' }
  return null
}

/** Prévia montada no aparelho quando não há internet para entender a frase: a pessoa escolhe o tipo. */
export function offlinePreview(text = ''): Preview {
  // O diário é privado: mesmo sem internet, "/diario …" nunca pode virar tarefa ou nota.
  const diary = /^\s*\/di[áa]rio\s+(\S[\s\S]*)$/i.exec(text)
  if (diary) {
    return {
      kind: 'action', agent: 'violet', confidence: 'high', fields: { do: 'diary' }, people: [], warnings: [], options: { categories: [], accounts: [] },
      choices: [{ kind: 'do', do: 'diary', label: 'Guardar no diário', args: { content: diary[1].trim() } }],
    }
  }
  return {
    kind: 'empty', agent: null, confidence: 'low', fields: {}, people: [], warnings: [], options: { categories: [], accounts: [] },
    choices: [{ kind: 'task', label: 'Tarefa' }, { kind: 'expense', label: 'Gasto' }, { kind: 'note', label: 'Nota' }],
  }
}
