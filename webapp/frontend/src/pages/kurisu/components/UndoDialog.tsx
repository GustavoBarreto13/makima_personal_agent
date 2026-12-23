// Últimas ações que ainda dá para desfazer (organizar, editar propriedades, mudar a aparência). O registro mora no servidor: vale depois de o aviso sumir,
// de recarregar a página e em outro aparelho.

import { useState } from 'react'
import { Button, EmptyState, ErrorState, LoadingState, Modal } from '../../../design'
import { useKurisu } from '../context'
import { kurisuApi } from '../kurisuApi'
import { runUndo } from '../lib/undo'
import { useLoad } from '../lib/useLoad'

export function UndoDialog({ onClose }: { onClose: () => void }) {
  const k = useKurisu()
  const [busy, setBusy] = useState(false)
  const { state, retry } = useLoad(() => k.saver.idle().then(() => kurisuApi.undoList()).then((r) => r.items), [k.rev])
  // A aparência vive neste navegador; a última mudança dela entra na mesma lista.
  const look = k.prefs.appearanceUndo
  const when = (iso: string) => new Date(iso).toLocaleString('pt-BR', { timeZone: 'America/Sao_Paulo', day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })
  return (
    <Modal title="Desfazer ações recentes" size="sm" onClose={onClose} footer={<Button onClick={onClose}>Fechar</Button>}>
      {state.status === 'loading' && <LoadingState variant="row" count={3} />}
      {state.status === 'error' && <ErrorState onRetry={retry} />}
      {state.status === 'ok' && !state.data.length && !look && <EmptyState icon="undo" title="Nada para desfazer" hint="Mover, renomear, fixar, apagar e editar propriedades aparecem aqui por 30 dias." />}
      {state.status === 'ok' && (
        <ul className="kr-undo">
          {look && (
            <li>
              <span>Mudar a aparência do texto<small>Neste navegador</small></span>
              <Button size="sm" icon="undo" onClick={() => k.setPrefs({ ...look, appearanceUndo: null })}>Desfazer</Button>
            </li>
          )}
          {state.data.map((it) => (
            <li key={it.id}>
              <span>{it.label}<small>{when(it.created_at)}</small></span>
              <Button size="sm" icon="undo" disabled={busy} onClick={() => { setBusy(true); void runUndo(k, [it.id]).finally(() => setBusy(false)) }}>{it.redo ? 'Refazer' : 'Desfazer'}</Button>
            </li>
          ))}
        </ul>
      )}
    </Modal>
  )
}
