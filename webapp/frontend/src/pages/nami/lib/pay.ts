// Traduz um item de "A pagar" do plano para o pedido que o formulário de pagamento entende.

import type { PayRequest } from '../context'
import type { PlanPayable } from '../types'

export const payRequestOf = (item: PlanPayable): PayRequest => (item.plano_divida
  // Parte do mês de um cartão que está no plano: paga pela rota das dívidas, que sabe comemorar e desfazer.
  ? { kind: 'divida', tipo: 'cartao', id: item.id, name: item.name.replace(/^Fatura /, ''), valor: item.valor }
  : item.kind === 'fatura'
  ? { kind: 'fatura', cardId: item.id, name: item.name.replace(/^Fatura /, ''), valor: item.valor, invoice: item.invoice }
  : item.kind === 'emprestimo' || item.kind === 'pessoa'
    ? { kind: 'divida', tipo: item.kind, id: item.id, name: item.name, valor: item.valor, vencimento: item.due }
  : { kind: item.kind, id: item.id, name: item.name, valor: item.valor, due: item.due, vencimento: item.due })

/** Pagou em outro lugar (no aviso, noutra aba) e esta tela ainda não sabia. Não é erro: ela só se atualiza. */
export const ALREADY_PAID = 'Já estava pago'

/** Identifica uma conta NAQUELE vencimento: pagar a de outubro não esconde a de novembro. */
export const payableKey = (p: PlanPayable) => `${p.kind}-${p.id}-${p.due}-${p.invoice ?? ''}`
