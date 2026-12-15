// Camadas sobrepostas: Modal (vira bottom sheet no celular), Sheet (painel lateral), Menu, ConfirmHost.
// Todas renderizam por portal dentro do .ds-app (OverlayRootContext), então cobrem sidebar e conteúdo
// e respeitam a container query da moldura.

import { createContext, useContext, useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { answerConfirm, confirm, usePendingConfirm } from '../headless/confirm'
import { useExit } from '../headless/motion'
import { useDismissable, useFocusTrap, useScrollFocusIntoView, useSwipeDismiss } from '../headless/overlay'
import { useKeyboardInset } from '../headless/useKeyboardInset'
import { Icon } from './Icon'
import { Button, cx, IconButton } from './primitives'

// ── raiz dos portais ─────────────────────────────────────────────────────────

export const OverlayRootContext = createContext<HTMLElement | null>(null)

export function usePortalRoot(): HTMLElement | null {
  const ctx = useContext(OverlayRootContext)
  if (ctx) return ctx
  return typeof document === 'undefined' ? null : document.body
}

function Portal({ children }: { children: ReactNode }) {
  const root = usePortalRoot()
  return root ? createPortal(children, root) : null
}

// ── Modal ────────────────────────────────────────────────────────────────────

export interface ModalProps {
  title: string
  onClose: () => void
  /** Há alterações não salvas? Fechar pede confirmação. */
  dirty?: boolean
  size?: 'sm' | 'md' | 'lg' | 'xl'
  footer?: ReactNode
  /** Área extra no cabeçalho, antes do botão de fechar (abas, ações). */
  headerExtra?: ReactNode
  children: ReactNode
}

const MODAL_WIDTH = { sm: 420, md: 540, lg: 720, xl: 920 } as const

export function Modal({ title, onClose, dirty, size = 'md', footer, headerExtra, children }: ModalProps) {
  const ref = useRef<HTMLDivElement>(null)
  const titleId = useRef(`m-${Math.random().toString(36).slice(2, 8)}`).current
  const { closing, close } = useExit(ref, onClose)
  // Teclado do celular aberto: a folha sobe acima dele (--ds-kb) e o campo focado rola para a vista.
  const kb = useKeyboardInset()

  // Com alterações não salvas, fechar pede confirmação; vale para o X, o Esc, o clique fora e o arrastar.
  const confirmDiscard = async (): Promise<boolean> => {
    if (!dirty) return true
    return confirm({ title: 'Descartar alterações?', body: 'O que você preencheu será perdido.', confirmLabel: 'Descartar', danger: true })
  }
  const tryClose = async () => { if (await confirmDiscard()) close() }

  // Arrastar para fechar: só na folha de baixo do celular (quando o tracinho de puxar está visível).
  const swipe = useSwipeDismiss(ref, {
    axis: 'y',
    enabled: () => { const g = ref.current?.querySelector('.ds-grab'); return !!g && getComputedStyle(g).display !== 'none' },
    canDismiss: confirmDiscard,
    onDismiss: close,
  })

  useFocusTrap(ref, true)
  useScrollFocusIntoView(ref, true)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') { e.stopPropagation(); void tryClose() }
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dirty])

  return (
    <Portal>
      <div className={cx('ds-ov', closing && 'ds-closing')} style={{ '--ds-kb': `${kb}px` } as CSSProperties}>
        <div className="ds-ov-s" onClick={() => void tryClose()} />
        <div ref={ref} className="ds-modal" role="dialog" aria-modal="true" aria-labelledby={titleId} style={{ maxWidth: MODAL_WIDTH[size] }}>
          <div className="ds-grab" aria-hidden="true" {...swipe} />
          <div className="ds-m-h" {...swipe}>
            <h2 id={titleId}>{title}</h2>
            {headerExtra}
            <IconButton icon="close" label="Fechar" onClick={() => void tryClose()} />
          </div>
          <div className="ds-m-b">{children}</div>
          {footer && <div className="ds-m-f">{footer}</div>}
        </div>
      </div>
    </Portal>
  )
}

// ── Sheet (painel lateral de vidro) ──────────────────────────────────────────

export interface SheetProps {
  title: string
  onClose: () => void
  footer?: ReactNode
  /**
   * `false` = painel que NÃO trava a página: sem véu e sem prender o foco, então dá para mexer na tela enquanto ele está
   * aberto (ex.: mudar tamanho e tema vendo o resultado). Fecha pelo X ou pelo Esc. Padrão: `true` (modal).
   */
  modal?: boolean
  children: ReactNode
}

export function Sheet({ title, onClose, footer, modal = true, children }: SheetProps) {
  const ref = useRef<HTMLElement>(null)
  const titleId = useRef(`s-${Math.random().toString(36).slice(2, 8)}`).current
  // Painel: fecha em --ds-dur-medium (350 ms), abre em --ds-dur-slow (400 ms).
  const { closing, close } = useExit(ref, onClose, 'dur-medium')
  const kb = useKeyboardInset()
  useFocusTrap(ref, modal)
  useScrollFocusIntoView(ref, true)
  // Arrastar o painel para a direita fecha (toque). O gesto sai pelo cabeçalho.
  const swipe = useSwipeDismiss(ref, { axis: 'x', onDismiss: close })
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      // Painel que não trava a página: o Esc só vale com o foco dentro dele (fora, o Esc é do que a pessoa está fazendo).
      if (!modal && !ref.current?.contains(document.activeElement)) return
      if (e.key === 'Escape') { e.stopPropagation(); close() }
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [close, modal])
  return (
    <Portal>
      <div className={cx('ds-ov ds-right', closing && 'ds-closing')} data-modeless={modal ? undefined : 'true'} style={{ '--ds-kb': `${kb}px` } as CSSProperties}>
        {modal && <div className="ds-ov-s" onClick={close} />}
        <aside ref={ref} className="ds-sheet ds-glass" style={{ borderRadius: 0 }} role="dialog" aria-modal={modal} aria-labelledby={titleId}>
          <div className="ds-m-h" {...swipe}>
            <h2 id={titleId}>{title}</h2>
            <IconButton icon="close" label="Fechar" onClick={close} />
          </div>
          <div className="ds-m-b">{children}</div>
          {footer && <div className="ds-m-f">{footer}</div>}
        </aside>
      </div>
    </Portal>
  )
}

// ── Menu (popover de ações) ──────────────────────────────────────────────────

export interface MenuItem {
  id: string
  label: string
  onSelect: () => void
  checked?: boolean
  disabled?: boolean
}

export function Menu({ items, onClose, label, className }: { items: MenuItem[]; onClose: () => void; label: string; className?: string }) {
  const ref = useRef<HTMLDivElement>(null)
  const { closing, close } = useExit(ref, onClose)
  useDismissable(ref, close)
  // Menu perto da borda direita (ex.: "…" no fim da linha) abria para fora da tela; se não couber, alinha pela direita.
  const [flip, setFlip] = useState(false)
  const [up, setUp] = useState(false)
  useLayoutEffect(() => {
    const r = ref.current?.getBoundingClientRect()
    if (!r) return
    if (r.right > window.innerWidth - 8) setFlip(true)
    // Sem espaço embaixo do botão: abre para cima, se lá houver mais espaço.
    if (r.bottom > window.innerHeight - 8 && r.top > window.innerHeight - r.bottom) setUp(true)
  }, [])
  return (
    <div ref={ref} className={cx('ds-menu', flip && 'ds-menu-r', up && 'ds-pop-up', closing && 'ds-closing', className)} role="menu" aria-label={label}>
      {items.map((it) => (
        <button
          key={it.id}
          type="button"
          role="menuitem"
          disabled={it.disabled}
          className={cx('ds-mi', it.checked && 'ds-on')}
          onClick={() => { it.onSelect(); close() }}
        >
          {it.label}
          {it.checked && <Icon name="check" size={14} />}
        </button>
      ))}
    </div>
  )
}

// ── Confirmação (substitui window.confirm) ───────────────────────────────────

export function ConfirmHost() {
  const req = usePendingConfirm()
  const ref = useRef<HTMLDivElement>(null)
  useFocusTrap(ref, !!req)
  useEffect(() => {
    if (!req) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') { e.stopPropagation(); answerConfirm(false) }
    }
    document.addEventListener('keydown', onKey, true)
    return () => document.removeEventListener('keydown', onKey, true)
  }, [req])
  if (!req) return null
  return (
    <Portal>
      <div className="ds-ov ds-ov-confirm">
        <div className="ds-ov-s" onClick={() => answerConfirm(false)} />
        <div ref={ref} className="ds-modal" role="alertdialog" aria-modal="true" aria-labelledby="ds-cf-t" aria-describedby="ds-cf-b" style={{ maxWidth: 420 }}>
          <div className="ds-grab" aria-hidden="true" />
          <div className="ds-m-h"><h2 id="ds-cf-t">{req.title}</h2></div>
          {req.body && <div className="ds-m-b"><p id="ds-cf-b">{req.body}</p></div>}
          <div className="ds-m-f">
            {/* Perigo: o foco inicial é em Cancelar, de propósito. */}
            <Button data-autofocus={req.danger ? '' : undefined} onClick={() => answerConfirm(false)}>{req.cancelLabel ?? 'Cancelar'}</Button>
            <Button data-autofocus={req.danger ? undefined : ''} variant={req.danger ? 'danger' : 'primary'} onClick={() => answerConfirm(true)}>
              {req.confirmLabel ?? 'Confirmar'}
            </Button>
          </div>
        </div>
      </div>
    </Portal>
  )
}
