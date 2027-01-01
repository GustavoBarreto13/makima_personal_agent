// Grava um rascunho de leitura: registra a sessão (se avançou de página) e, se marcou "terminei", conclui o
// livro. Devolve a mensagem do aviso e um "Desfazer" que volta o livro exatamente ao estado de antes.

import { toast } from '../../../design/headless/toast'
import { ApiError } from '../../../lib/api'
import type { FrierenApi, UndoStep } from '../frierenApi'
import type { Book } from '../types'
import { startPosition, type LogDraft } from './log'
import { unitCount } from './units'

type Api = Pick<FrierenApi, 'log' | 'finish' | 'updateMetadata' | 'undo'>

export interface SubmitResult {
  message: string
  /** Ausente quando não dá para desfazer tudo de uma vez (ver `undoOf`). */
  undo?: () => Promise<unknown>
}

/** O Desfazer de uma ou mais gravações seguidas. Só existe se o servidor disse como desfazer todas. Gravação guardada sem
 *  internet traz só um número provisório (`tmp`): a fila o reconhece e cancela o envio (offline/hold.ts). Se uma foi ao
 *  servidor e outra ficou na fila, não há como desfazer as duas juntas, então o aviso não oferece. */
export function undoOf(api: Pick<FrierenApi, 'undo'>, bookId: string, answers: { undo?: UndoStep }[]): SubmitResult['undo'] {
  const steps = answers.flatMap((a) => (a.undo ? [a.undo] : []))
  const waiting = steps.filter((s) => 'tmp' in s).length
  const whole = steps.length > 0 && steps.length === answers.length && (waiting === 0 || waiting === steps.length)
  return whole ? () => api.undo(bookId, steps) : undefined
}

/** Liga o Desfazer ao botão do aviso. Se a rede falhar, o novo aviso traz o botão de volta; se o servidor recusou
 *  (o livro mudou depois), mostra o motivo, porque tentar de novo daria no mesmo. */
export function undoAction(undo: SubmitResult['undo'], reload: () => void): (() => void) | undefined {
  if (!undo) return undefined
  const run = () => {
    undo().then(reload).catch((e: unknown) => {
      reload()
      const refused = e instanceof ApiError && e.status < 500
      toast(refused ? e.message : 'Não foi possível desfazer. Tente de novo.', { tone: 'error', undo: refused ? undefined : run })
    })
  }
  return run
}

export async function submitLog(d: LogDraft, book: Book, api: Api): Promise<SubmitResult> {
  const startingReread = book.status === 'lido' && !book.isRereading
  const inReread = book.isRereading || startingReread
  const from = startPosition(book)
  const advances = d.page !== null && d.page > from
  // Respostas de cada gravação, na ordem: juntas, elas dizem como desfazer tudo.
  const answers: { undo?: UndoStep }[] = []

  // 1) A sessão só existe se houve avanço (o servidor recusa "nenhum progresso").
  if (advances && d.page !== null) {
    answers.push(await api.log(book.id, {
      current_page: d.page,
      ...(d.note.trim() ? { session_notes: d.note.trim() } : {}),
      log_date: d.date,
      ...(startingReread ? { reread: true } : {}),
    }))
  }

  // Em releitura, se o log já atingiu total_pages o servidor já concluiu a releitura sozinho;
  // evita chamar finish() duas vezes (o que sobrescreveria date_finished original).
  const autoCompletedReread = inReread && advances && !!book.pages && d.page !== null && d.page >= book.pages

  // 2) Terminou: conclui o livro (ou releitura se não foi concluída automaticamente pelo log).
  if (d.finished) {
    if (autoCompletedReread) {
      if (d.rating) answers.push(await api.updateMetadata(book.id, { rating: d.rating }))
    } else {
      answers.push(await api.finish(book.id, { date_finished: d.date, ...(d.rating ? { rating: d.rating } : {}) }))
    }
  }

  const delta = advances && d.page !== null ? d.page - from : 0
  const message = d.finished || autoCompletedReread
    ? (inReread ? `Releitura de ${book.title} concluída!` : `${book.title} terminado — que jornada!`)
    : `+${unitCount(book.unit, delta)} em ${book.title}`

  return { message, undo: undoOf(api, book.id, answers) }
}
