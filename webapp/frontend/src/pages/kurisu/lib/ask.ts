// Resposta da Kurisu às perguntas sobre as notas: o texto traz citações `[1]` / `[1, 2]` que abrem a nota de origem.
// Aqui só a parte pura (sem React): quebrar o texto em pedaços de texto e de citação, e dizer "há quanto" nas propostas.

import type { AskSource } from '../types'

export type AnswerPart = { kind: 'text'; text: string } | { kind: 'cite'; n: number; source: AskSource }

const CITE = /\[(\d{1,3}(?:\s*,\s*\d{1,3})*)\]/g

/** Quebra a resposta em texto e citações. Número sem fonte correspondente continua como texto (nunca vira link falso). */
export function splitAnswer(text: string, sources: AskSource[]): AnswerPart[] {
  const byN = new Map(sources.map((s) => [s.n, s]))
  const parts: AnswerPart[] = []
  let last = 0
  const push = (t: string) => { if (t) parts.push({ kind: 'text', text: t }) }
  for (const m of text.matchAll(CITE)) {
    const start = m.index ?? 0
    const nums = m[1].split(',').map((x) => Number(x.trim()))
    if (!nums.every((n) => byN.has(n))) continue
    push(text.slice(last, start))
    nums.forEach((n, i) => {
      if (i > 0) push(' ')
      parts.push({ kind: 'cite', n, source: byN.get(n) as AskSource })
    })
    last = start + m[0].length
  }
  push(text.slice(last))
  return parts
}

/** Título curto da ação, para o cabeçalho e o botão de aceitar. */
export const AI_LABEL = {
  summary: { title: 'Resumir', accept: 'Acrescentar o resumo', empty: 'A IA não conseguiu resumir essa nota.' },
  links: { title: 'Sugerir links', accept: 'Linkar as marcadas', empty: 'Não achei outras notas que valham um link.' },
  tags: { title: 'Sugerir tags', accept: 'Acrescentar as marcadas', empty: 'Não tenho tags novas para sugerir.' },
  tasks: { title: 'Extrair tarefas', accept: 'Criar na Kaguya', empty: 'Não vi tarefas nessa nota.' },
} as const
