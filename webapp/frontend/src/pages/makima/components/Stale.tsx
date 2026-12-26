// Aviso de dados antigos: a última atualização falhou, mas o que já estava na tela continua valendo.

import { Button, Icon } from '../../../design'
import { formatClock, type Loaded } from '../lib'

/** Mostra desde quando os dados são, com um botão para tentar de novo. Some quando a atualização volta a funcionar. */
export function Stale({ state, onRetry }: { state: Loaded<unknown>; onRetry: () => void }) {
  if (state.status !== 'ok' || !state.stale) return null
  return (
    <p className="mk-stale" role="status">
      <Icon name="clock" size={14} /><span>Atualizado às {formatClock(state.at)}. Não deu para atualizar agora.</span>
      <Button variant="ghost" size="sm" onClick={onRetry}>Tentar de novo</Button>
    </p>
  )
}
