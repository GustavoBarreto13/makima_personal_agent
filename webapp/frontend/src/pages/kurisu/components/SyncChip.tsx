// Indicador sempre visível da sincronização (como a barra de status do plugin Obsidian Git): estado, pendentes e um clique para abrir.

import { Icon, type IconName } from '../../../design'
import { chipInfo, type ChipState } from '../lib/sync'
import { useSync } from '../lib/SyncProvider'

const ICON: Record<ChipState, IconName> = { off: 'refresh', running: 'refresh', error: 'warning', pending: 'refresh', synced: 'check' }

export function SyncChip({ onOpen }: { onOpen: () => void }) {
  const { st } = useSync()
  if (!st || !st.configured) return null     // servidor sem espelho configurado: nada a mostrar
  const { state, text } = chipInfo(st)
  return (
    <button type="button" className="kr-sync-chip" data-state={state} onClick={onOpen} aria-label={`Sincronização com o Obsidian: ${text}`} title={text}>
      <Icon name={ICON[state]} size={14} />
      <span className="kr-sync-chip-text">{text}</span>
    </button>
  )
}
