// Excluir uma sessão do diário com confirmação e "Desfazer" (usado no Diário e no detalhe do anime).
// O Desfazer devolve a mesma sessão e o anime como estavam (progresso, datas, rodada), pelo que o servidor guardou.

import { confirm } from '../../../design/headless/confirm'
import { toast } from '../../../design/headless/toast'
import { marinApi, type PreviousState } from '../marinApi'
import type { Session } from '../types'
import { epLabel } from './log'
import { undoAction } from './undo'

/** Devolve true se excluiu (false = o usuário cancelou ou deu erro). */
export async function deleteSession(s: Session, reload: () => void): Promise<boolean> {
  const day = `${s.date.slice(8)}/${s.date.slice(5, 7)}`
  const ok = await confirm({
    title: 'Excluir esta sessão?',
    body: `${epLabel(s.epStart, s.epEnd, s.count)} de ${s.title} em ${day} saem do diário e o progresso é recalculado. Você poderá desfazer logo depois.`,
    confirmLabel: 'Excluir',
    danger: true,
  })
  if (!ok) return false
  let previous: PreviousState | undefined
  try {
    previous = (await marinApi.deleteLog(s.id)).previous
  } catch {
    toast('Não foi possível excluir a sessão.', { tone: 'error' })
    return false
  }
  reload()
  toast('Sessão excluída', {
    // Sem `previous` (exclusão feita sem internet), regrava a sessão e o servidor recalcula o progresso.
    undo: undoAction(() => (previous ? marinApi.undo(s.animeId, previous) : marinApi.restoreLog({
      id: s.id, anime_id: s.animeId, watched_date: s.date, ep_start: s.epStart, ep_end: s.epEnd,
      episodes_count: s.count || null, stars: s.rating, notes: s.notes || null, source: s.source,
      cycle: s.cycle, is_rewatch: s.isRewatch,
    })), reload),
  })
  return true
}
