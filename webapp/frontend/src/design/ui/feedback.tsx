// Feedback: ToastHost, Skeleton, EmptyState, ErrorState.
// Regra: TODA lista/tela trata os 4 estados: carregando (skeleton), vazio, erro e com dados.

import { useEffect, useRef, useSyncExternalStore, type CSSProperties, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { dismissToast, useToastItems, type ToastItem } from '../headless/toast'
import { Icon } from './Icon'
import type { IconName } from './icons'
import { usePortalRoot } from './overlay'
import { shortcutLabel } from '../headless/web'
import { Button } from './primitives'

// Renderiza um aviso individual com temporizador de fechamento automático.
function ToastView({ t }: { t: ToastItem }) {
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  const start = (ms: number) => { clearTimeout(timer.current); timer.current = setTimeout(() => dismissToast(t.id), ms) }
  useEffect(() => { start(t.duration); return () => clearTimeout(timer.current) }, [t.id, t.duration]) // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div
      className={`ds-toast${t.tone === 'error' ? ' ds-err' : ''}`}
      role={t.tone === 'error' ? 'alert' : 'status'}
      onMouseEnter={() => clearTimeout(timer.current)}
      onMouseLeave={() => start(2000)}
    >
      <span>{t.message}</span>
      {t.action && <button type="button" onClick={() => { t.action?.run(); dismissToast(t.id) }}>{t.action.label}</button>}
      {t.undo && (
        <button type="button" title={`Desfazer (${shortcutLabel('mod+z')})`} onClick={() => { t.undo?.(); dismissToast(t.id) }}>Desfazer</button>
      )}
      <button type="button" className="ds-tx" aria-label="Fechar aviso" onClick={() => { t.onClose?.(); dismissToast(t.id) }}><Icon name="close" size={14} /></button>
    </div>
  )
}

/** Host global dos avisos. Um por app (o AppShell já inclui). */
export function ToastHost() {
  const items = useToastItems()
  const root = usePortalRoot()
  if (!root) return null
  return createPortal(
    <div className="ds-toasts" aria-live="polite">{items.map((t) => <ToastView key={t.id} t={t} />)}</div>,
    root,
  )
}

// ── Skeleton ─────────────────────────────────────────────────────────────────

// Variantes visuais suportadas pelo componente Skeleton.
export type SkeletonVariant = 'line' | 'card' | 'poster' | 'stat' | 'row'

// Dimensões padrão em CSS para cada variante de skeleton.
const SKELETON_STYLE: Record<SkeletonVariant, CSSProperties> = {
  line: { height: 14, borderRadius: 7 },
  row: { height: 60 },
  card: { height: 236 },
  poster: { aspectRatio: '2 / 3' },
  stat: { height: 96 },
}

/** Mesmas dimensões do conteúdo final (sem layout shift). */
export function Skeleton({ variant = 'row', count = 1, style }: { variant?: SkeletonVariant; count?: number; style?: CSSProperties }) {
  return (
    <>
      {Array.from({ length: count }, (_, i) => (
        <div key={i} className="ds-sk" style={{ ...SKELETON_STYLE[variant], ...style }} aria-hidden="true" />
      ))}
    </>
  )
}

/** Painel de carregamento acessível: skeletons + aviso para leitores de tela. */
export function LoadingState({ variant = 'row', count = 3, label = 'Carregando…' }: { variant?: SkeletonVariant; count?: number; label?: string }) {
  const grid = variant === 'card' || variant === 'poster' || variant === 'stat'
  return (
    <div role="status" aria-label={label} className={grid ? 'ds-grid' : 'ds-list'}>
      <Skeleton variant={variant} count={count} />
    </div>
  )
}

// ── Vazio e erro ─────────────────────────────────────────────────────────────

// Propriedades do componente de estado vazio.
export interface EmptyStateProps {
  icon?: IconName
  title: string
  hint?: ReactNode
  /** Ação principal: convida a fazer o primeiro registro. */
  action?: ReactNode
  /** Retrato do agente (opcional). */
  portrait?: string | null
}

// Exibe um estado vazio com ícone ou retrato, título, dica e ação opcional.
export function EmptyState({ icon = 'sparkles', title, hint, action, portrait }: EmptyStateProps) {
  return (
    <div className="ds-empty">
      {portrait ? <img src={portrait} alt="" width={64} height={64} style={{ borderRadius: 18, objectFit: 'cover' }} /> : <div className="ds-eic"><Icon name={icon} size={24} /></div>}
      <h3>{title}</h3>
      {hint && <p>{hint}</p>}
      {action}
    </div>
  )
}

/** Pedido de abrir o Registrar para anotar algo que só dá para fazer com internet. Quem monta o app escuta. */
export const NOTE_FOR_LATER = 'makima:note-for-later'
const watchNetwork = (cb: () => void) => {
  window.addEventListener('online', cb)
  window.addEventListener('offline', cb)
  return () => { window.removeEventListener('online', cb); window.removeEventListener('offline', cb) }
}
/** O aparelho está sem internet agora? */
export const useOffline = (): boolean => useSyncExternalStore(watchNetwork, () => navigator.onLine === false, () => false)

// Exibe um estado de erro com mensagem e botão opcional para tentar novamente.
export function ErrorState({ title = 'Não foi possível carregar', hint = 'A conexão com o servidor falhou. Seus dados estão salvos. Tente de novo.', onRetry }: { title?: string; hint?: ReactNode; onRetry?: () => void }) {
  const offline = useOffline()
  // Sem internet não é erro: a cópia do aparelho não tem esta parte. Dá para anotar e resolver depois.
  if (offline) {
    return (
      <div className="ds-empty" role="status">
        <div className="ds-eic"><Icon name="cloudOff" size={24} /></div>
        <h3>Esta parte precisa de internet</h3>
        <p>O resto da Makima continua funcionando.</p>
        <Button onClick={() => window.dispatchEvent(new Event(NOTE_FOR_LATER))}>Deixar anotado</Button>
      </div>
    )
  }
  return (
    <div className="ds-empty" role="alert">
      <div className="ds-eic" style={{ background: 'var(--ds-danger-tint)', color: 'var(--ds-danger)' }}><Icon name="warning" size={24} /></div>
      <h3>{title}</h3>
      <p>{hint}</p>
      {onRetry && <Button onClick={onRetry}>Tentar de novo</Button>}
    </div>
  )
}

// ── Rascunho guardado ────────────────────────────────────────────────────────

/** O rascunho de um formulário, visto pela janela dele. Quem guarda é o `lib/useFormDraft` (o Design System não grava nada). */
export interface DraftState {
  /** Nome do rascunho de antes, para oferecer (`null` se não há). */
  offer: string | null
  /** O item em edição mudou desde esse rascunho. */
  changed: boolean
  /** Há algo escrito agora? */
  written: boolean
  /** O que está escrito já está guardado no aparelho? Se não, fechar precisa perguntar. */
  stored: boolean
  /** O item em edição não existe mais: salvar não vai funcionar. */
  gone: boolean
  /** Continua o rascunho oferecido. O que já tinha sido escrito aqui vira outro rascunho, e não se perde. */
  resume: () => void
  /** Descarta o rascunho oferecido e segue com o formulário como está. */
  discardOffer: () => void
  /** Descarta o que está escrito agora (quem chama fecha o formulário). */
  discard: () => void
  /** Copia os textos escritos. */
  copy: () => void
}

/** Faixa no alto do formulário: havia algo começado. A pessoa continua dali ou descarta; ignorar também vale. */
export function DraftNotice({ draft }: { draft: DraftState }) {
  if (draft.gone) return (
    <div className="ds-draft" role="alert">
      <Icon name="info" size={16} />
      <p>Este item foi apagado em outro lugar. Seu texto continua aqui.</p>
      <Button size="sm" onClick={draft.copy}>Copiar texto</Button>
    </div>
  )
  if (!draft.offer) return null
  return (
    <div className="ds-draft" role="group" aria-label="Rascunho guardado">
      <Icon name="edit" size={16} />
      <p>Você tinha começado: <b>{draft.offer}</b>{draft.changed && ' O item mudou depois disso.'}</p>
      <Button size="sm" onClick={draft.resume}>Continuar</Button>
      <Button size="sm" variant="ghost" onClick={draft.discardOffer}>Descartar</Button>
    </div>
  )
}
