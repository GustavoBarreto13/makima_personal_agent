// Regras e frases de "Minhas dívidas" (spec 092, US 10). Só texto e escolha, sem tela: os números já vêm do servidor.
// Tom: diz o que é e qual o próximo passo. Nunca fala em culpa, falha ou comparação com o ideal.

import { fmtRelative, MONTHS_LONG } from '../../../design/core/format'
import type { PayRequest } from '../context'
import type { Debt, DebtsOverview, LateCost, RenegotiationResult, Transaction } from '../types'

type Money = (value: number) => string

/** "2027-06" → "junho de 2027". */
export const monthName = (ym: string) => `${MONTHS_LONG[Number(ym.slice(5, 7)) - 1]} de ${ym.slice(0, 4)}`

/** Há quantos dias está atrasada e quanto isso custa, sempre dito como estimativa (FR-053). */
export function lateText(days: number, cost: LateCost | null | undefined, money: Money): string {
  const late = `Atrasada há ${days} ${days === 1 ? 'dia' : 'dias'}.`
  if (!cost || cost.custo_por_dia <= 0) return late
  const why = cost.taxa_estimada ? ', pela taxa média do mercado' : ''
  return `${late} Estimativa: cerca de ${money(cost.custo_por_dia)} por dia${why}.`
}

/** A segunda linha de cada dívida na lista: quanto por mês, quando acaba e a situação. */
export function debtDetail(d: Debt, today: string, money: Money, agreed?: number): string {
  // No cartão, o "por mês" do servidor é a fatura inteira; só o combinado no plano ou o parcelamento é de fato mensal.
  const monthly = d.tipo === 'cartao' && d.situacao !== 'parcelada' ? agreed ?? 0 : d.valor_por_mes
  const end = d.data_termino_plano ?? d.data_termino
  return [
    monthly > 0 && `${money(monthly)} por mês`,
    end && `acaba em ${monthName(end)}`,
    d.situacao === 'desconto_folha' && 'já sai do salário',
    d.situacao === 'parcelada' && 'fatura parcelada',
    d.situacao === 'sem_data' && 'sem data combinada',
    d.atrasada ? `atrasada há ${d.dias_atraso} ${d.dias_atraso === 1 ? 'dia' : 'dias'}` : d.situacao === 'em_dia' && d.proximo_vencimento && `vence ${fmtRelative(d.proximo_vencimento, today)}`,
  ].filter(Boolean).join(' · ')
}

/** O nome que o servidor dá à saída da conta quando se paga a parte do mês de um cartão, e ao extra de um empréstimo. */
const PAID_CARD = 'Plano de dívidas — '
const PAID_EXTRA = 'Amortização extra — '

/** Quanto já foi pago neste mês além das parcelas, por nome da dívida. */
export function paidThisMonth(txs: Transaction[]): Record<string, number> {
  const paid: Record<string, number> = {}
  for (const tx of txs) {
    const prefix = [PAID_CARD, PAID_EXTRA].find((p) => tx.name.startsWith(p))
    if (!prefix) continue
    const name = tx.name.slice(prefix.length)
    paid[name] = (paid[name] ?? 0) + Math.abs(tx.valor)
  }
  return paid
}

/** A única coisa a fazer agora, ou null quando este mês já está resolvido. */
export type Step = { debt: Debt; pay: Extract<PayRequest, { kind: 'divida' }>; why: 'late' | 'installment' | 'plan' }

/** Primeiro o atraso (cartão antes, que custa mais), depois a parcela do mês, por último o valor extra do plano. */
export function nextStep(o: DebtsOverview, paid: Record<string, number>, today: string): Step | null {
  const step = (debt: Debt, valor: number, why: Step['why'], tipo: Step['pay']['tipo'] = debt.tipo): Step =>
    ({ debt, why, pay: { kind: 'divida', tipo, id: debt.id, name: debt.name, valor: Math.round(valor * 100) / 100 } })
  // Com plano, o combinado do mês para um cartão é só a parte dele: sugerir a fatura inteira tiraria do livre mais do que
  // foi combinado. Parte já paga = nada a cobrar neste mês, mesmo que a fatura siga aberta no banco.
  const plan = o.plano_ativo
  const agreed = (d: Debt) => (plan && d.tipo === 'cartao' ? (plan.proxima_divida?.id === d.id ? plan.proxima_divida.valor_mes : 0) - (paid[d.name] ?? 0) : null)
  const late = o.dividas
    .filter((d) => d.atrasada && (agreed(d) ?? 1) > 0.01)
    .sort((a, b) => Number(b.tipo === 'cartao') - Number(a.tipo === 'cartao') || b.taxa_juros_mensal - a.taxa_juros_mensal)[0]
  if (late) return step(late, agreed(late) ?? (late.tipo === 'cartao' ? (late.faturas_atrasadas ?? []).reduce((s, f) => s + f.restante, 0) : late.valor_por_mes), 'late')

  // Vencimento ainda dentro deste mês = parcela que falta pagar.
  const due = o.dividas
    .filter((d) => d.tipo !== 'cartao' && d.situacao === 'em_dia' && d.valor_por_mes > 0 && d.proximo_vencimento?.slice(0, 7) === today.slice(0, 7))
    .sort((a, b) => (a.proximo_vencimento ?? '').localeCompare(b.proximo_vencimento ?? ''))[0]
  if (due) return step(due, due.valor_por_mes, 'installment')

  const next = plan?.proxima_divida
  const target = next && o.dividas.find((d) => d.id === next.id && d.tipo === next.tipo)
  if (!next || !target || target.tipo === 'pessoa') return null
  const left = (target.tipo === 'cartao' ? next.valor_mes : next.extra_mes) - (paid[target.name] ?? 0)
  return left > 0.01 ? step(target, left, 'plan', target.tipo === 'cartao' ? 'cartao' : 'emprestimo_extra') : null
}

/** A resposta sobre a proposta do banco, em uma ou duas frases. */
export function offerText(r: RenegotiationResult, money: Money): string {
  const fits = r.proposta.cabe_no_mes === false ? ' Mas a parcela passa do que cabe no mês: vale pedir uma menor.' : ''
  if (r.economia_juros === null) return `No ritmo de hoje esta dívida não acaba. A proposta termina em ${monthName(r.proposta.data_termino)}.${fits}`
  if (r.economia_juros > 0) return `Economiza cerca de ${money(r.economia_juros)} de juros.${fits}`
  if (r.economia_juros < 0) return `Sai cerca de ${money(-r.economia_juros)} mais cara em juros do que o seu plano.${fits}`
  return `Custa o mesmo que o seu plano.${fits}`
}
