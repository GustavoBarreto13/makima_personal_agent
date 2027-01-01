// Excluir uma sessão do diário com confirmação e "Desfazer" (usado no Diário e no detalhe do filme).

import { confirm } from '../../../design/headless/confirm'
import { toast } from '../../../design/headless/toast'
import { akaneApi } from '../akaneApi'
import { undoWith } from './undo'
import type { DiaryEntry } from '../types'

/** Devolve true se excluiu (false = o usuário cancelou ou deu erro). */
export async function deleteSession(e: DiaryEntry, title: string, reload: () => void): Promise<boolean> {
  const day = `${e.watched_date.slice(8)}/${e.watched_date.slice(5, 7)}`
  const ok = await confirm({
    title: 'Excluir esta sessão?',
    body: `A sessão de ${title} em ${day} sai do diário. Você poderá desfazer logo depois.`,
    confirmLabel: 'Excluir',
    danger: true,
  })
  if (!ok) return false
  try {
    await akaneApi.deleteDiary(e.id)
  } catch {
    toast('Não foi possível excluir a sessão.', { tone: 'error' })
    return false
  }
  reload()
  // O servidor guardou a sessão inteira: ela volta com a mesma origem, pessoas e ordem do dia.
  toast('Sessão excluída', { undo: undoWith(() => akaneApi.restoreDiary(e.id), reload) })
  return true
}
