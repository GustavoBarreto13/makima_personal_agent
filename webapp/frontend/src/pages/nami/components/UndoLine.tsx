// A linha "Desfazer · …" do Início e de Minhas dívidas: continua à mão depois que o aviso some.
// Se o servidor recusou por enquanto (ex.: "Reabra na Kaguya antes"), a ação fica aqui para tentar de novo, e aparece um
// jeito de deixar aquela para lá e chegar na anterior.

import { Button } from '../../../design'
import { useNami } from '../context'

export function UndoLine({ onUse }: { onUse?: () => void }) {
  const nami = useNami()
  const last = nami.lastUndo
  if (!last) return null
  return (
    <div className="nm-undo-line">
      <Button className="nm-undo" variant="ghost" size="sm" icon="undo" onClick={() => { onUse?.(); nami.undoLatest() }}>{`Desfazer · ${last.message}`}</Button>
      {last.stuck && <Button variant="ghost" size="sm" aria-label={`Deixar pra lá: ${last.message}`} onClick={() => { onUse?.(); nami.letGoUndo() }}>Deixar pra lá</Button>}
    </div>
  )
}
