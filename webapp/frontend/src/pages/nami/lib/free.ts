// O que o destaque do Início diz: "livre esta semana", "livre no mês" ou, no mês estourado, quanto passou no mês e
// um passo pequeno (spec 092, US 4). Regras puras, sem React: os números já vêm prontos do servidor.

import { fmtDate, MONTHS_LONG } from '../../../design/core/format'
import type { Plan } from '../types'

/** O período mostrado no destaque. A tela sempre abre na semana. */
export type Span = 'week' | 'month'

/** O destaque pronto para desenhar: rótulo, valor e as frases curtas de baixo. */
export interface FreeView {
  label: string
  value: number
  lines: string[]
  /** Há mesmo dois números para alternar? (no mês estourado, só existe o valor que passou) */
  canSwitch: boolean
}

/** Último dia do mês "AAAA-MM", em "AAAA-MM-DD". O dia 0 do mês seguinte é o último deste. */
export function monthEnd(month: string): string {
  const [year, m] = month.split('-').map(Number)
  return `${month}-${String(new Date(year, m, 0).getDate()).padStart(2, '0')}`
}

/** Monta o destaque. `money` formata respeitando "ocultar valores"; `today` é o dia de hoje em "AAAA-MM-DD". */
export function freeView(plan: Plan, span: Span, today: string, money: (v: number) => string): FreeView {
  const index = Number(plan.month.slice(5, 7)) - 1
  const month = MONTHS_LONG[index]
  const end = fmtDate(monthEnd(plan.month))   // já termina em ponto: "31 de dez."
  const since = plan.tracking_since
  const estimate = plan.base === 'estimativa'
    ? [`Estimativa, contando ${since && since !== today ? `desde ${fmtDate(since)}` : 'a partir de hoje.'}`]
    : []

  if (plan.livre < 0) {
    const value = -plan.livre
    // Sem renda cadastrada não dá para dizer que "passou": só se sabe o que sai.
    if (plan.renda_total === 0) return { label: `Já saiu ou vai sair em ${month}`, value, canSwitch: false, lines: ['Ainda não sei quanto entra por mês, então só conto o que sai.'] }
    // Gastar menos não aumenta o "livre" (ele já desconta tudo que está previsto), só evita que passe mais. Por isso o
    // passo é ficar no que já está previsto, sem prometer que o mês se recupera.
    const until = plan.dias_restantes === 1 ? 'Por hoje' : `Até ${end}`
    const hint = `${until}, só o que já está previsto. Em ${MONTHS_LONG[(index + 1) % 12]} a conta começa de novo.`
    return { label: `Passou do que entra em ${month}`, value, canSwitch: false, lines: [hint, ...estimate] }
  }

  // Sem o número da semana (aparelho com a data errada, resposta guardada de uma versão antiga), vale o do mês.
  const week = plan.livre_semana ?? null
  const perDay = plan.dias_restantes === 1
    ? ['Hoje é o último dia do mês.']
    : plan.livre_por_dia !== null ? [`≈ ${money(plan.livre_por_dia)} por dia até ${end}`] : []
  // De onde vem a diferença: sem isto, o livre cairia sem explicação ao criar uma meta (FR-030).
  const kept = Math.max((plan.reservado_metas_semana ?? 0) + (plan.metas_separado_mes ?? 0), 0)
  const goals = kept > 0 ? [`Já descontei ${money(kept)} para as metas`] : []
  const weekly = span === 'week' && week !== null
  return { label: weekly ? 'Livre esta semana' : `Livre em ${month}`, value: weekly ? week : plan.livre, canSwitch: week !== null, lines: [...perDay, ...goals, ...estimate] }
}
