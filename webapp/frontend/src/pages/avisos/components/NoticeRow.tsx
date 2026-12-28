// Linha de um aviso na lista: agente, título, resumo, hora e as ações rápidas (lida/não lida, arquivar).

import { cx, IconButton } from '../../../design'
import { agentOf, timeLabel } from '../lib'
import type { Notice } from '../types'
import { isProtected } from '../../../native/protection'
import { AgentMark } from './AgentMark'

export interface NoticeRowProps {
  notice: Notice
  selected: boolean
  onOpen: () => void
  onToggleRead: () => void
  onToggleArchive: () => void
  /** Mostra ou recolhe os avisos mais antigos do mesmo assunto. */
  onMore?: () => void
  opened?: boolean
}

export function NoticeRow({ notice: n, selected, onOpen, onToggleRead, onToggleArchive, onMore, opened }: NoticeRowProps) {
  const agent = agentOf(n.agent)
  const locked = isProtected(n.agent)
  return (
    <li className={cx('av-row', !n.read && 'av-unread', selected && 'av-sel')} data-notice={n.id}>
      <button type="button" className="av-row-main" aria-current={selected ? 'true' : undefined} onClick={onOpen}>
        <AgentMark agent={n.agent} />
        <span className="av-row-txt">
          <span className="av-row-top">
            <span className="av-row-title">{!n.read && <span className="av-dot" role="img" aria-label="Não lida" />}{locked ? 'Aviso protegido' : n.title}</span>
            <time className="av-row-time ds-mono" dateTime={n.created_at}>{timeLabel(n.created_at)}</time>
          </span>
          <span className="av-row-sum">{locked ? `Abra para ver o que é da ${agent?.name ?? 'Makima'}.` : n.summary}</span>
          <span className="av-row-meta ds-mono">{agent?.name ?? n.agent}{!locked && ` · ${n.kind_label}`}</span>
        </span>
      </button>
      {onMore && !!n.more && <button type="button" className="av-row-more" aria-expanded={opened} onClick={onMore}>{opened ? 'Recolher' : `Mais ${n.more} sobre isto`}</button>}
      <span className="av-row-act">
        <IconButton icon={n.read ? 'undo' : 'check'} size={16} label={n.read ? 'Marcar como não lida' : 'Marcar como lida'} onClick={onToggleRead} />
        <IconButton icon={n.archived ? 'restore' : 'archive'} size={16} label={n.archived ? 'Desarquivar' : 'Arquivar'} onClick={onToggleArchive} />
      </span>
    </li>
  )
}
