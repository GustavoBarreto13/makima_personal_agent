// Conferência antes de recriar algo que foi excluído. Sem ela, um Desfazer poderia gravar por cima de algo mais novo,
// ou criar duas vezes quando a resposta do servidor se perdeu no caminho ("não sei se gravou").

import type { namiApi } from '../namiApi'
import type { UndoAction } from './undo'

export type LookApi = Pick<typeof namiApi, 'listTransactions' | 'getInstallments' | 'getSubscriptions' | 'getShoppingList' | 'getBudgets'>

const same = (a?: string | null, b?: string | null) => (a ?? '').trim().toLowerCase() === (b ?? '').trim().toLowerCase()
/** Compara dinheiro em centavos e sem sinal: a saída de uma transferência vem negativa. */
const cents = (a: number, b: number) => Math.round(Math.abs(a) * 100) === Math.round(Math.abs(b) * 100)

/** Os ids do que já existe no servidor igual ao que seria recriado; null se a ação não recria nada. */
export async function twins(a: UndoAction, api: LookApi): Promise<string[] | null> {
  switch (a.type) {
    case 'tx-deleted': {
      const { transactions } = await api.listTransactions({ start: a.body.data, end: a.body.data, limit: 200 })
      return transactions.filter((t) => t.tipo === a.body.tipo && same(t.name, a.body.name) && cents(t.valor, a.body.valor)
        && (a.body.card_id ? t.card_id === a.body.card_id : same(t.conta, a.body.conta))).map((t) => t.id)
    }
    case 'transfer-deleted': {
      const { transactions } = await api.listTransactions({ start: a.body.data, end: a.body.data, tipo: 'Transferencia', limit: 200 })
      const legs = transactions.filter((t) => t.transfer_id && cents(t.valor, a.body.valor))
      const to = a.body.to_account ?? a.body.to_card
      // Uma transferência são duas linhas com o mesmo `transfer_id`: a que sai (negativa) e a que entra.
      return legs.filter((t) => t.valor < 0 && same(t.conta, a.body.from_account) && legs.some((o) => o.transfer_id === t.transfer_id && o.valor > 0 && same(o.conta, to)))
        .map((t) => t.transfer_id as string)
    }
    case 'installment-deleted': {
      const { installments } = await api.getInstallments()
      return installments.filter((g) => same(g.name, a.body.name) && cents(g.total_valor, a.body.valor_total) && g.num_parcelas === a.body.num_parcelas).map((g) => g.id)
    }
    // Recorrente e item valem pelo nome: "Internet" cadastrada de novo com outro valor já está no lugar da antiga.
    case 'subscription-deleted': return (await api.getSubscriptions()).subscriptions.filter((s) => same(s.name, a.body.name)).map((s) => s.id)
    case 'shopping-item-deleted': return (await api.getShoppingList(a.listId)).items.filter((i) => same(i.name, a.name)).map((i) => i.id)
    // Só cabe um limite por categoria no mês; o "id" é o próprio limite, para saber se é o nosso.
    case 'budget-deleted': return (await api.getBudgets(a.body.month)).envelopes.filter((b) => b.categoria === a.body.categoria && b.limite > 0).map((b) => String(b.limite))
    default: return null
  }
}

/** Duas exclusões com a mesma chave são de coisas iguais (mesmo critério de `twins`). null: não recria, ou só cabe uma. */
export function twinKey(a: UndoAction): string | null {
  const text = (s?: string | null) => (s ?? '').trim().toLowerCase()
  const money = (v: number) => Math.round(Math.abs(v) * 100)
  switch (a.type) {
    case 'tx-deleted': return JSON.stringify([a.type, a.body.tipo, text(a.body.name), money(a.body.valor), a.body.data, a.body.card_id || text(a.body.conta)])
    case 'transfer-deleted': return JSON.stringify([a.type, text(a.body.from_account), text(a.body.to_account ?? a.body.to_card), money(a.body.valor), a.body.data])
    case 'installment-deleted': return JSON.stringify([a.type, text(a.body.name), money(a.body.valor_total), a.body.num_parcelas])
    case 'subscription-deleted': return JSON.stringify([a.type, text(a.body.name)])
    case 'shopping-item-deleted': return JSON.stringify([a.type, a.listId, text(a.name)])
    default: return null
  }
}

/** O que apareceu depois da nossa tentativa é mesmo o que mandamos? Só o orçamento pode ser outro no mesmo lugar. */
export const isOurs = (a: UndoAction, id: string): boolean => a.type !== 'budget-deleted' || cents(Number(id), a.body.limite)
