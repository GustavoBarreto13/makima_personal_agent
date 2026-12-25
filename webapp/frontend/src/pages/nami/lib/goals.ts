// Frases das metas (spec 092, US 5). Regras puras, sem React: curtas, sem jargão e sem falar em atraso.

import { fmtDate, fmtMonthYear, todayISO } from '../../../design/core/format'
import type { DebtWay, Goal } from '../goalsApi'

type Money = (v: number) => string

/** "2027-07" ou "2027-07-01" → "julho de 2027". */
export const monthOf = (d: string): string => fmtMonthYear(d.length === 7 ? `${d}-01` : d)

/** Dia da meta, com o ano quando não é este: "15 de ago." sozinho deixaria dúvida de qual agosto. */
export const dayOf = (d: string, today: string = todayISO()): string =>
  d.slice(0, 4) === today.slice(0, 4) ? fmtDate(d) : `${fmtDate(d).replace(/\.$/, '')} de ${d.slice(0, 4)}`

/** A linha de baixo do nome, na lista: o próximo passo ou a situação. */
export function goalLine(g: Goal, money: Money): string {
  if (g.situacao === 'pronta') return g.tipo === 'divida' ? 'Dívida zerada' : 'Você chegou lá'
  if (g.situacao === 'sem_divida') return 'Essa dívida não está mais em Minhas dívidas'
  if (g.divida) {
    const now = g.divida.caminhos?.opcoes[0]
    if (!now) return 'Escolha um valor por mês'
    // Só afirma quanto vai por mês quando isso já está combinado; sem isso, é uma possibilidade.
    return g.divida.pagando_hoje > 0 && now.quita && now.mes ? `${money(now.por_mes)} por mês, livre em ${monthOf(now.mes)}` : debtWay(now, money)
  }
  if (g.situacao === 'escolher_data') return 'Vamos escolher uma nova data?'
  if (g.situacao === 'sem_ritmo') return 'Separe quando der'
  const until = g.data_alvo ?? g.data_estimada
  return `${money(g.por_semana)} por semana${until ? ` até ${dayOf(until)}` : ''}`
}

/** Um dos dois valores da dívida: "Pagando R$ 750 por mês, acaba em maio de 2027". */
export const debtWay = (w: DebtWay, money: Money): string =>
  w.quita && w.mes ? `Pagando ${money(w.por_mes)} por mês, acaba em ${monthOf(w.mes)}` : `Pagando ${money(w.por_mes)} por mês, os juros ainda crescem`
