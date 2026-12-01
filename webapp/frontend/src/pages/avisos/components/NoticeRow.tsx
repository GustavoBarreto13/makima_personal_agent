// Linha de um aviso na lista: agente, título, resumo, hora e as ações rápidas (lida/não lida, arquivar).

import { cx, IconButton } from '../../../design'
import { agentOf, timeLabel } from '../lib'
import type { Notice } from '../types'
import { AgentMark } from './AgentMark'

export interface NoticeRowProps {
  notice: Notice
  selected: boolean
  onOpen: () => void
  onToggleRead: () => void
  onToggleArchive: () => void
}

export function NoticeRow({ notice: n, selected, onOpen, onToggleRead, onToggleArchive }: NoticeRowProps) {
  const agent = agentOf(n.agent)
  return (
    <li className={cx('av-row', !n.read && 'av-unread', selected && 'av-sel')} data-notice={n.id}>
      <button type="button" className="av-row-main" aria-current={selected ? 'true' : undefined} onClick={onOpen}>
        <AgentMark agent={n.agent} />
        <span className="av-row-txt">
          <span className="av-row-top">
            <span className="av-row-title">{!n.read && <span className="av-dot" role="img" aria-label="Não lida" />}{n.title}</span>
            <time className="av-row-time ds-mono" dateTime={n.created_at}>{timeLabel(n.created_at)}</time>
          </span>
          <span className="av-row-sum">{n.summary}</span>
          <span className="av-row-meta ds-mono">{agent?.name ?? n.agent} · {n.kind_label}</span>
        </span>
      </button>
      <span className="av-row-act">
        <IconButton icon={n.read ? 'undo' : 'check'} size={16} label={n.read ? 'Marcar como não lida' : 'Marcar como lida'} onClick={onToggleRead} />
        <IconButton icon={n.archived ? 'restore' : 'archive'} size={16} label={n.archived ? 'Desarquivar' : 'Arquivar'} onClick={onToggleArchive} />
      </span>
    </li>
  )
}
