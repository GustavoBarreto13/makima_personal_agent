// Gasto da viagem: o que a linha rápida ("Almoço 45 ontem") entende e a categoria mais provável. Sem React nem rede.

import { createCaptureParser, type CaptureResult } from '../../../design/core/capture'
import type { BudgetCategory } from '../types'

export const expenseParser = createCaptureParser({ rules: ['amount', 'bareAmount', 'date'], dateDirection: 'past' })

export interface ExpenseDraft {
  category: BudgetCategory
  amount: number | null
  description: string
  date: string
}

// Palavras inteiras, sem acento. Na dúvida fica "Outros", e a pessoa troca no formulário.
const HINTS: [BudgetCategory, RegExp][] = [
  ['alimentacao', /\b(almoco|jantar|cafe|lanche|restaurante|mercado|sorvete|bar|padaria|comida)\b/],
  ['hospedagem', /\b(hotel|pousada|hostel|airbnb|diaria|hospedagem)\b/],
  ['mobilidade_local', /\b(uber|99|indrive|taxi|mototaxi|metro|onibus|transfer|estacionamento|corrida)\b/],
  ['passeios', /\b(ingresso|museu|passeio|entrada|guia|trilha|show|parque|tour)\b/],
]

export function guessCategory(text: string): BudgetCategory {
  const t = text.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase()
  return HINTS.find(([, re]) => re.test(t))?.[0] ?? 'outros'
}

export function draftFromCapture(r: CaptureResult, today: string): ExpenseDraft {
  const description = r.fields.title.trim()
  return { category: guessCategory(description), amount: r.fields.amount, description, date: r.fields.dueDate ?? today }
}
