// Painel de leitura de um aviso: papel, fonte à escolha, texto na íntegra. Em newsletters, imagens sob
// demanda e os botões Ocultar / Descadastrar.

import { useEffect, useMemo, useState } from 'react'
import {
  Button, IconButton, readerClass, ReaderSettings, readerStyle, type ReaderPrefs,
} from '../../../design'
import { agentOf, hasBlockedImages, longStamp, withImages } from '../lib'
import type { Notice } from '../types'
import { AgentMark } from './AgentMark'

export interface ReaderProps {
  notice: Notice
  prefs: ReaderPrefs
  onPrefs: (patch: Partial<ReaderPrefs>) => void
  onBack: () => void
  onToggleRead: () => void
  onToggleArchive: () => void
  /** `null` quando o aviso não aponta para uma tela do app. */
  onOpenAgent: (() => void) | null
  /** Abre a conversa com a Makima sobre este aviso (spec 082); `null` quando o tipo não tem conversa (newsletter). */
  onChat?: (() => void) | null
  /** `true` quando já existe conversa sobre o aviso: o botão vira "Continuar conversa". */
  chatExists?: boolean
  onHideSender: () => void
  onUnsubscribe: () => void
}

export function Reader({ notice: n, prefs, onPrefs, onBack, onToggleRead, onToggleArchive, onOpenAgent, onChat, chatExists, onHideSender, onUnsubscribe }: ReaderProps) {
  const [images, setImages] = useState(false)
  useEffect(() => setImages(false), [n.id]) // cada aviso começa com as imagens bloqueadas
  const html = useMemo(() => withImages(n.body ?? '', images), [n.body, images])
  const agent = agentOf(n.agent)
  const isNewsletter = n.kind === 'newsletter'

  return (
    <article className="av-reader" aria-label={n.title}>
      <header className="av-reader-head">
        <IconButton className="av-back" icon="back" label="Voltar à lista" onClick={onBack} />
        <AgentMark agent={n.agent} size={36} />
        <div className="av-reader-id">
          <b>{agent?.name ?? n.agent}</b>
          <span className="ds-mono">{n.kind_label}</span>
        </div>
        <span className="av-reader-tools">
          <ReaderSettings value={prefs} onChange={onPrefs} />
          <IconButton icon={n.read ? 'undo' : 'check'} label={n.read ? 'Marcar como não lida' : 'Marcar como lida'} onClick={onToggleRead} />
          <IconButton icon={n.archived ? 'restore' : 'archive'} label={n.archived ? 'Desarquivar' : 'Arquivar'} onClick={onToggleArchive} />
        </span>
      </header>

      <div className="av-paper">
        <h2 className="av-title">{n.title}</h2>
        <time className="av-stamp ds-mono" dateTime={n.created_at}>{longStamp(n.created_at)}</time>
        {isNewsletter && hasBlockedImages(n.body ?? '') && !images && (
          <p className="av-imgbar">
            <span>Imagens bloqueadas para proteger sua privacidade.</span>
            <Button size="sm" icon="eye" onClick={() => setImages(true)}>Carregar imagens</Button>
          </p>
        )}
        {/* O corpo já chega sanitizado do servidor (notifications/sanitize.py, nh3). */}
        <div
          className={readerClass(prefs, n.body_format === 'telegram_html' ? 'ds-prewrap' : undefined)}
          style={readerStyle(prefs)}
          dangerouslySetInnerHTML={{ __html: html }}
        />
      </div>

      <footer className="av-reader-foot">
        {onChat && <Button variant="primary" icon="journal" onClick={onChat}>{chatExists ? 'Continuar conversa' : 'Conversar sobre isso'}</Button>}
        {onOpenAgent && <Button icon="right" onClick={onOpenAgent}>Abrir no {agent?.name ?? 'app'}</Button>}
        {isNewsletter && n.sender_id !== null && (
          <>
            <Button icon="eye-off" onClick={onHideSender}>Ocultar esta newsletter</Button>
            <Button variant="danger" icon="close" onClick={onUnsubscribe}>Descadastrar</Button>
          </>
        )}
      </footer>
    </article>
  )
}
