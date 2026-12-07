// Grava um rascunho de leitura: registra a sessão (se avançou de página) e, se marcou "terminei", conclui o
// livro. Devolve a mensagem do aviso e um "Desfazer" que volta o livro exatamente ao estado de antes.

import type { FrierenApi, MetadataPatch } from '../frierenApi'
import type { Book } from '../types'
import type { LogDraft } from './log'
import { basePosition, unitCount } from './units'

type Api = Pick<FrierenApi, 'log' | 'finish' | 'deleteSession' | 'setStatus' | 'updateMetadata'>

export interface SubmitResult {
  message: string
  undo: () => Promise<void>
}

export async function submitLog(d: LogDraft, book: Book, api: Api): Promise<SubmitResult> {
  const startingReread = book.status === 'lido' && !book.isRereading
  const inReread = book.isRereading || startingReread
  const effectivePos = startingReread ? basePosition(book.first, book.unit) : book.page
  const advances = d.page !== null && d.page > effectivePos
  let logId: string | null = null

  // 1) A sessão só existe se houve avanço (o servidor recusa "nenhum progresso").
  if (advances && d.page !== null) {
    const r = await api.log(book.id, {
      current_page: d.page,
      ...(d.note.trim() ? { session_notes: d.note.trim() } : {}),
      log_date: d.date,
      ...(startingReread ? { reread: true } : {}),
    })
    logId = r.log_id
  }

  // Em releitura, se o log já atingiu total_pages o servidor já concluiu a releitura sozinho;
  // evita chamar finish() duas vezes (o que sobrescreveria date_finished original).
  const autoCompletedReread = inReread && advances && !!book.pages && d.page !== null && d.page >= book.pages

  // 2) Terminou: conclui o livro (ou releitura se não foi concluída automaticamente pelo log).
  if (d.finished) {
    if (autoCompletedReread) {
      if (d.rating) await api.updateMetadata(book.id, { rating: d.rating })
    } else {
      await api.finish(book.id, { date_finished: d.date, ...(d.rating ? { rating: d.rating } : {}) })
    }
  }

  const delta = advances && d.page !== null ? d.page - effectivePos : 0
  const message = d.finished || autoCompletedReread
    ? (inReread ? `Releitura de ${book.title} concluída!` : `${book.title} terminado — que jornada!`)
    : `+${unitCount(book.unit, delta)} em ${book.title}`

  // Foto do livro antes da gravação: o "Desfazer" devolve status, datas e nota a estes valores.
  const before = { status: book.status, started: book.started, finished: book.finished, rating: book.rating }

  return {
    message,
    undo: async () => {
      if (logId) await api.deleteSession(book.id, logId)
      // Em releitura o status permanece 'lido'; só devolve status na 1ª leitura.
      if (!inReread && before.status !== (d.finished ? 'lido' : 'lendo')) await api.setStatus(book.id, before.status)
      const patch: MetadataPatch = {}
      const clear: string[] = []
      if (!before.started) clear.push('date_started')
      if (d.finished && !inReread) {
        if (before.finished) patch.date_finished = before.finished
        else clear.push('date_finished')
        if (d.rating) {
          if (before.rating) patch.rating = before.rating
          else clear.push('rating')
        }
      } else if (d.finished && inReread && d.rating) {
        if (before.rating) patch.rating = before.rating
        else clear.push('rating')
      }
      if (clear.length) patch.clear = clear
      if (Object.keys(patch).length) await api.updateMetadata(book.id, patch)
    },
  }
}
