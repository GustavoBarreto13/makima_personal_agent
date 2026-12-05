// Liga o `TitleFollower` ao editor: uma instância por nota aberta (`noteId`), que assenta ao trocar de nota ou desmontar.

import { useEffect, useMemo, useRef } from 'react'
import type { EditorActivity } from '../../../design/ui/note-editor'
import { TitleFollower } from './titleFollow'

/**
 * @param noteId Nota aberta (trocar de nota assenta a anterior).
 * @param run O que fazer quando o título assentou (gravar o texto e pedir `sync-name`).
 * @returns `onActivity`, para passar ao `NoteEditor`.
 */
export function useTitleFollow(noteId: string | null, run: (id: string) => Promise<void>): (e: EditorActivity) => void {
  const runRef = useRef(run)
  runRef.current = run
  const follower = useMemo(() => (noteId ? new TitleFollower(() => runRef.current(noteId)) : null), [noteId])
  useEffect(() => () => { follower?.settle(); follower?.dispose() }, [follower])
  return useMemo(() => (e: EditorActivity) => {
    if (!follower) return
    if (e.kind === 'edit') follower.edit(e.line)
    else if (e.kind === 'move') follower.move(e.line)
    else follower.settle()
  }, [follower])
}
