import { Button } from '../../../design'
import { undo, undoLabel, useUndo } from './undo'
import { useCardHotkeys } from './useCardHotkeys'

/** Desfaz a ação mais recente, e diz qual é. `hotkey` liga o Ctrl+Z nas telas que não têm atalhos próprios. */
export function UndoButton({ hotkey = false }: { hotkey?: boolean }) {
  const { last, running } = useUndo()
  const ready = !!last && !running
  useCardHotkeys(hotkey && ready, () => void undo(), true)
  return <Button icon="undo" variant="ghost" disabled={!ready} onClick={() => void undo()}>{undoLabel(last)}</Button>
}
