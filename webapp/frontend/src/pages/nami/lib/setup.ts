// Regras do assistente de começo, sem tela: o rascunho, a conferência de cada passo e o corpo que vai ao servidor.

import type { SetupBody, SetupInfo } from '../types'
import { MAX_BUSINESS_DAY } from './recurring'

export interface BillDraft { key: string; name: string; categoria: string; on: boolean; custom: boolean; valor: number | null; dia: string; aproximado: boolean }
export interface CardDraft { name: string; last4: string; due: string }

/** Tudo que a pessoa digitou. `skipped` marca passos pulados: o texto fica, mas não é enviado (menos o saldo, que é opcional). */
export interface SetupDraft {
  step: number
  renda: number | null
  rendaDia: string
  /** true = cai num dia útil (`rendaUtil`), e não num dia fixo (`rendaDia`). Os dois ficam guardados ao trocar. */
  rendaNoUtil: boolean
  rendaUtil: string
  saldo: number | null
  bills: BillDraft[]
  cards: CardDraft[]
  skipped: boolean[]
}

export const EMPTY_CARD: CardDraft = { name: '', last4: '', due: '' }
export const EMPTY_DRAFT: SetupDraft = { step: 0, renda: null, rendaDia: '', rendaNoUtil: false, rendaUtil: '5', saldo: null, bills: [], cards: [EMPTY_CARD], skipped: [false, false, false] }

/** Só algarismos, com tamanho máximo ("dia 5" → "5"). */
export const digits = (text: string, max: number) => text.replace(/\D/g, '').slice(0, max)
const validBusinessDay = (d: string) => Number(d) >= 1 && Number(d) <= MAX_BUSINESS_DAY
const validDay = (d: string) => Number(d) >= 1 && Number(d) <= 31

/** Junta as sugestões do servidor ao rascunho, sem mexer no que já foi escolhido. */
export function withSuggestions(draft: SetupDraft, info: SetupInfo): SetupDraft {
  const known = new Set(draft.bills.map((b) => b.key))
  const fresh = info.contas_sugeridas.filter((c) => !known.has(c.key))
    .map((c): BillDraft => ({ key: c.key, name: c.name, categoria: c.categoria, on: false, custom: false, valor: null, dia: '', aproximado: true }))
  return fresh.length > 0 ? { ...draft, bills: [...draft.bills, ...fresh] } : draft
}

/** Erros do passo, por campo. Vazio = pode continuar. */
export function stepErrors(d: SetupDraft, step: number): Record<string, string> {
  const e: Record<string, string> = {}
  if (step === 0) {
    if (d.renda === null || !(d.renda > 0)) e.renda = 'Ponha um valor aproximado, ou toque em “Pular por agora”.'
    if (d.rendaNoUtil) { if (!validBusinessDay(d.rendaUtil)) e.rendaUtil = `De 1 a ${MAX_BUSINESS_DAY}.` }
    else if (!validDay(d.rendaDia)) e.rendaDia = 'Um dia de 1 a 31.'
  }
  if (step === 1) {
    const chosen = d.bills.filter((b) => b.on)
    if (chosen.length === 0) e.bills = 'Toque nas contas que você tem, ou em “Pular por agora”.'
    for (const b of chosen) {
      if (!b.name.trim()) e[`${b.key}.name`] = 'Dê um nome.'
      if (b.valor === null || !(b.valor > 0)) e[`${b.key}.valor`] = 'Um valor aproximado já serve.'
      if (!validDay(b.dia)) e[`${b.key}.dia`] = 'Um dia de 1 a 31.'
    }
  }
  if (step === 2) {
    d.cards.forEach((c, i) => {
      if (!c.name.trim()) e[`${i}.name`] = 'Ponha o nome do cartão, ou toque em “Pular por agora”.'
      if (c.last4 && c.last4.length !== 4) e[`${i}.last4`] = 'São 4 números. Pode deixar vazio.'
      if (!validDay(c.due)) e[`${i}.due`] = 'Um dia de 1 a 31.'
    })
  }
  return e
}

/** Corpo do POST /setup, ou null quando não sobrou nada para gravar (tudo pulado).
 *  O saldo vai sempre que foi digitado: quem não tem renda fixa pula o passo 1, mas sabe quanto tem na conta. */
export function toBody(d: SetupDraft): SetupBody | null {
  const [noIncome, noBills, noCards] = d.skipped
  const body: SetupBody = {
    renda: noIncome || d.renda === null ? null : { valor: d.renda, ...(d.rendaNoUtil ? { dia_util: Number(d.rendaUtil) } : { dia: Number(d.rendaDia) }) },
    saldo: d.saldo,
    contas: noBills ? [] : d.bills.filter((b) => b.on).map((b) => ({ name: b.name.trim(), categoria: b.categoria, valor: b.valor as number, dia: Number(b.dia), aproximado: b.aproximado })),
    cartoes: noCards ? [] : d.cards.map((c) => ({ name: c.name.trim(), last4: c.last4, due_day: Number(c.due) })),
  }
  return body.renda === null && body.saldo === null && body.contas.length === 0 && body.cartoes.length === 0 ? null : body
}
