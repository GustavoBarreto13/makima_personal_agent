// Textos da pergunta "é o estorno desta compra parcelada?": dizem o que vai acontecer antes de a pessoa responder.
// Só frases, sem tela: `money` vem de fora porque respeita o "Ocultar valores".

import { fmtDate } from '../../../design/core/format'
import type { InstallmentRefundOption } from '../types'

type Money = (value: number) => string

/** "20 de dez", ou "20 de dez de 2025" quando não é deste ano: compras iguais podem ter um ano de diferença. */
function shortDay(date: string, today: string): string {
  const day = fmtDate(date).replace(/\.$/, '')
  return date.slice(0, 4) === today.slice(0, 4) ? day : `${day} de ${date.slice(0, 4)}`
}

/** A pergunta. Com uma compra, já diz qual é; com várias iguais, os detalhes ficam para a hora de escolher. */
export function refundQuestion(options: InstallmentRefundOption[], today: string, money: Money): string {
  const [o] = options
  if (options.length > 1) return `Parece o estorno de uma destas ${options.length} compras iguais em “${o.name}”.`
  return `Parece o estorno de “${o.name}”, ${money(o.total_valor)} em ${o.num_parcelas}x, com a 1ª parcela em ${shortDay(o.first_due, today)}.`
}

/** O que "É essa" faz, em português simples. */
export function refundEffect(o: InstallmentRefundOption, money: Money): string {
  const cancels = o.parcelas_futuras === 1 ? 'a parcela que falta' : `as ${o.parcelas_futuras} parcelas que faltam`
  return o.valor_cobrado > 0
    ? `Se for, a Nami cancela ${cancels} e devolve os ${money(o.valor_cobrado)} já cobrados.`
    : `Se for, a Nami cancela ${cancels}. Nada foi cobrado ainda.`
}

/** As duas linhas de uma opção da escolha: qual compra é, e o que acontece com ela. */
export function refundOption(o: InstallmentRefundOption, today: string, money: Money): { which: string; effect: string } {
  const cancels = `Cancela ${o.parcelas_futuras} ${o.parcelas_futuras === 1 ? 'parcela' : 'parcelas'}`
  return {
    which: `1ª parcela em ${shortDay(o.first_due, today)} · ${o.num_parcelas}x`,
    effect: o.valor_cobrado > 0 ? `${cancels} e devolve ${money(o.valor_cobrado)}` : `${cancels}, nada cobrado ainda`,
  }
}
