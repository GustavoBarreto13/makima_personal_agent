// Regras e frases de "Minhas dívidas" (spec 092, US 10). Só texto e escolha, sem tela: os números já vêm do servidor.
// Tom: diz o que é e qual o próximo passo. Nunca fala em culpa, falha ou comparação com o ideal.

import { fmtRelative, MONTHS_LONG } from '../../../design/core/format'
import type { PayRequest } from '../context'
import type { Debt, DebtsOverview, LateCost, RenegotiationResult } from '../types'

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
export function debtDetail(d: Debt, today: string, money: Money, hasPlan = false): string {
  // No cartão, o "por mês" do servidor é a fatura inteira; só o combinado no plano ou o parcelamento é de fato mensal.
  const monthly = hasPlan && !d.desconto_folha ? d.parte_mes_plano ?? d.valor_por_mes : d.tipo === 'cartao' && d.situacao !== 'parcelada' ? 0 : d.valor_por_mes
  const end = d.data_termino_plano ?? d.data_termino
  return [
    monthly > 0 && `${money(monthly)} por mês`,
    monthly > 0 && end && `acaba em ${monthName(end)}`,
    d.situacao === 'desconto_folha' && 'já sai do salário',
    d.situacao === 'parcelada' && 'fatura parcelada',
    d.situacao === 'sem_data' && 'sem data combinada',
    d.mes_quitado && 'a parte deste mês já foi paga',
    d.atrasada ? `atrasada há ${d.dias_atraso} ${d.dias_atraso === 1 ? 'dia' : 'dias'}` : d.situacao === 'em_dia' && d.proximo_vencimento && `vence ${fmtRelative(d.proximo_vencimento, today)}`,
  ].filter(Boolean).join(' · ')
}

/** A única coisa a fazer agora, ou null quando este mês já está resolvido. */
export type Step = { debt: Debt; pay: Extract<PayRequest, { kind: 'divida' }>; why: 'late' | 'installment' | 'plan' }

/**
 * O vencimento que o passo mostra. Pessoa que já recebeu uma parte neste mês fica sem ele: o que falta é outro pagamento, e
 * o servidor responderia que o mês já foi pago.
 */
const shownDue = (d: Debt, why: Step['why']) =>
  (why === 'plan' || d.tipo === 'cartao' || (d.tipo === 'pessoa' && (d.pago_mes ?? 0) > 0) ? undefined : d.proximo_vencimento ?? undefined)

/**
 * Primeiro o atraso (cartão antes, que custa mais), depois a parcela do mês, por último o valor extra do plano.
 * O servidor também sugere um passo (`proximo_passo_mes`), mas ele inclui parcela que só vence no mês que vem. Por isso
 * a escolha é feita aqui, com os números de cada dívida (`parte_mes_restante`) e a data do vencimento.
 */
export function nextStep(o: DebtsOverview, today: string): Step | null {
  const step = (debt: Debt, valor: number, why: Step['why'], tipo: Step['pay']['tipo'] = debt.tipo): Step =>
    ({ debt, why, pay: { kind: 'divida', tipo, id: debt.id, name: debt.name, valor: Math.round(valor * 100) / 100, vencimento: shownDue(debt, why) } })
  const plan = o.plano_ativo
  const left = (d: Debt) => d.parte_mes_restante ?? 0
  // Desconto em folha nunca pede "Paguei": a parcela sai antes de o salário cair.
  const mine = o.dividas.filter((d) => !d.desconto_folha && d.situacao !== 'desconto_folha')

  // Com plano, o cartão pede só a parte do mês; parte já paga não volta a ser cobrada, mesmo com a fatura aberta no banco.
  const late = mine
    .filter((d) => d.atrasada && (d.tipo !== 'cartao' || !plan || left(d) > 0.01))
    .sort((a, b) => Number(b.tipo === 'cartao') - Number(a.tipo === 'cartao') || b.taxa_juros_mensal - a.taxa_juros_mensal)[0]
  if (late) {
    const invoices = (late.faturas_atrasadas ?? []).reduce((s, f) => s + f.restante, 0)
    return step(late, late.tipo !== 'cartao' ? late.valor_por_mes : plan ? left(late) : invoices, 'late')
  }

  // Vencimento ainda dentro deste mês = parcela que falta pagar.
  const due = mine
    .filter((d) => d.tipo !== 'cartao' && d.situacao === 'em_dia' && d.valor_por_mes > 0 && d.proximo_vencimento?.slice(0, 7) === today.slice(0, 7))
    .sort((a, b) => (a.proximo_vencimento ?? '').localeCompare(b.proximo_vencimento ?? ''))[0]
  if (due) return step(due, due.valor_por_mes, 'installment')

  // O valor além das parcelas vai para uma dívida por vez: a próxima do plano.
  const next = plan?.proxima_divida
  const target = next && mine.find((d) => d.id === next.id && d.tipo === next.tipo)
  if (!next || !target) return null
  const extra = target.tipo === 'cartao' ? left(target) : Math.min(left(target), next.extra_mes)
  return extra > 0.01 ? step(target, extra, 'plan', target.tipo === 'emprestimo' ? 'emprestimo_extra' : target.tipo) : null
}

/** A resposta sobre a proposta do banco, em uma ou duas frases. */
export function offerText(r: RenegotiationResult, money: Money): string {
  const fits = r.proposta.cabe_no_mes === false ? ' Mas a parcela passa do que cabe no mês: vale pedir uma menor.' : ''
  if (r.economia_juros === null) return `No ritmo de hoje esta dívida não acaba. A proposta termina em ${monthName(r.proposta.data_termino)}.${fits}`
  if (r.economia_juros > 0) return `Economiza cerca de ${money(r.economia_juros)} de juros.${fits}`
  if (r.economia_juros < 0) return `Sai cerca de ${money(-r.economia_juros)} mais cara em juros do que o seu plano.${fits}`
  return `Custa o mesmo que o seu plano.${fits}`
}
