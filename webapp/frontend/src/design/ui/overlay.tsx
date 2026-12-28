// Camadas sobrepostas: Modal (vira bottom sheet no celular), Sheet (painel lateral), Menu, ConfirmHost.
// Todas renderizam por portal dentro do .ds-app (OverlayRootContext), então cobrem sidebar e conteúdo
// e respeitam a container query da moldura.

import { createContext, useContext, useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type KeyboardEvent as ReactKeyboardEvent, type ReactNode, type RefObject } from 'react'
import { createPortal } from 'react-dom'
import { answerConfirm, confirm, usePendingConfirm } from '../headless/confirm'
import { useExit } from '../headless/motion'
import { topLayer, useDismissable, useFocusTrap, useScrollFocusIntoView, useSwipeDismiss } from '../headless/overlay'
import { useKeyboardInset } from '../headless/useKeyboardInset'
import { DraftNotice, type DraftState } from './feedback'
import { Icon } from './Icon'
import type { IconName } from './icons'
import { useBreakpoint } from '../headless/useBreakpoint'
import { Button, cx, IconButton, SegmentedControl, type SegmentedControlProps } from './primitives'

// ── raiz dos portais ─────────────────────────────────────────────────────────

// Contexto que define o elemento DOM raiz para portais de camadas sobrepostas.
export const OverlayRootContext = createContext<HTMLElement | null>(null)

/** Elemento onde modais e menus são desenhados (o do AppShell, ou o body como plano B). */
// Retorna o elemento DOM raiz onde os portais de overlay devem ser montados.
export function usePortalRoot(): HTMLElement | null {
  const ctx = useContext(OverlayRootContext)
  if (ctx) return ctx
  return typeof document === 'undefined' ? null : document.body
}

// Desenha os filhos fora da árvore normal (por cima de tudo), na raiz dos portais.
function Portal({ children }: { children: ReactNode }) {
  const root = usePortalRoot()
  return root ? createPortal(children, root) : null
}

// ── Modal ────────────────────────────────────────────────────────────────────

// Propriedades do modal.
export interface ModalProps {
  title: string
  onClose: () => void
  /** Rascunho do formulário (`useFormDraft`): mostra a faixa de continuar e fecha sem perguntar quando o texto já está guardado. */
  draft?: DraftState
  /** Há alterações não salvas? Fechar pede confirmação. */
  dirty?: boolean
  size?: 'sm' | 'md' | 'lg' | 'xl'
  footer?: ReactNode
  /** Área extra no cabeçalho, antes do botão de fechar (abas, ações). */
  headerExtra?: ReactNode
  /** Folha sem cabeçalho no celular (o conteúdo já é a barra toda) e com a página visível atrás. O título fica para leitores de tela. */
  bare?: boolean
  /** Recebe a função que fecha com animação, para o conteúdo fechar a janela depois de salvar. */
  closer?: RefObject<(() => void) | null>
  children: ReactNode
}

// Largura máxima em pixels para cada tamanho de modal.
const MODAL_WIDTH = { sm: 420, md: 540, lg: 720, xl: 920 } as const

/** Janela modal (folha de baixo no celular): Esc, clique fora e arrastar fecham; `dirty` pede confirmação. */
// Componente Modal acessível com animação de saída, foco preso e suporte a descarte.
export function Modal({ title, onClose, draft, dirty: unsaved, size = 'md', footer, headerExtra, bare, closer, children }: ModalProps) {
  // Com rascunho, só pergunta antes de fechar se o aparelho não conseguiu guardar.
  const dirty = draft ? draft.written && !draft.stored : unsaved
  // Referência do contêiner do diálogo para foco e gestos.
  const ref = useRef<HTMLDivElement>(null)
  // ID único do título para aria-labelledby.
  const titleId = useRef(`m-${Math.random().toString(36).slice(2, 8)}`).current
  // Controla a animação de fechamento antes de desmontar o modal.
  const { closing, close } = useExit(ref, onClose)
  // Entrega a função de fechar a quem abriu a janela.
  useEffect(() => { if (closer) closer.current = close }, [closer, close])
  // Teclado do celular aberto: a folha sobe acima dele (--ds-kb) e o campo focado rola para a vista.
  const kb = useKeyboardInset()

  // Com alterações não salvas, fechar pede confirmação; vale para o X, o Esc, o clique fora e o arrastar.
  const confirmDiscard = async (): Promise<boolean> => {
    if (!dirty) return true
    return confirm({ title: 'Descartar alterações?', body: 'O que você preencheu será perdido.', confirmLabel: 'Descartar', danger: true })
  }
  // Fecha só se não houver alterações ou se a pessoa confirmar o descarte.
  const tryClose = async () => { if (await confirmDiscard()) close() }

  // Arrastar para fechar: só na folha de baixo do celular (quando o tracinho de puxar está visível).
  const swipe = useSwipeDismiss(ref, {
    axis: 'y',
    enabled: () => { const g = ref.current?.querySelector('.ds-grab'); return !!g && getComputedStyle(g).display !== 'none' },
    canDismiss: confirmDiscard,
    onDismiss: close,
  })

  // Prende o foco dentro do modal e rola o campo focado para a vista (teclado do celular).
  useFocusTrap(ref, true)
  useScrollFocusIntoView(ref, true)
  useEffect(() => {
    // Esc tenta fechar o modal.
    const onKey = (e: KeyboardEvent) => {
      // Com outra janela por cima, o Esc é dela.
      if (e.key !== 'Escape' || e.defaultPrevented || topLayer() !== ref.current) return
      // Controles flutuantes devem consumir o primeiro Escape, sem descartar o formulário.
      if (document.querySelector('.tp-ui-modal.show')) return
      if (ref.current?.querySelector('.ds-dp, .ds-lp-list, [aria-expanded=true][aria-haspopup=dialog], .ds-combo-list')) return
      e.stopPropagation()
      void tryClose()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dirty])

  return (
    <Portal>
      <div className={cx('ds-ov', closing && 'ds-closing')} data-bare={bare || undefined} style={{ '--ds-kb': `${kb}px` } as CSSProperties}>
        <div className="ds-ov-s" onClick={() => void tryClose()} />
        <div ref={ref} className="ds-modal" role="dialog" aria-modal="true" aria-labelledby={titleId} style={{ maxWidth: MODAL_WIDTH[size] }}>
          <div className="ds-grab" aria-hidden="true" {...swipe} />
          <div className="ds-m-h" {...swipe}>
            <h2 id={titleId}>{title}</h2>
            {headerExtra}
            <IconButton icon="close" label="Fechar" onClick={() => void tryClose()} />
          </div>
          <div className="ds-m-b">{draft && <DraftNotice draft={draft} />}{children}</div>
          {footer && <div className="ds-m-f">{footer}</div>}
        </div>
      </div>
    </Portal>
  )
}

/** Botão de sair do formulário sem salvar. Com algo escrito, vira "Descartar" (com Desfazer no aviso). */
export function CancelButton({ draft, onClose, disabled }: { draft: DraftState; onClose: () => void; disabled?: boolean }) {
  return <Button variant="ghost" disabled={disabled} onClick={() => { if (draft.written) draft.discard(); onClose() }}>{draft.written ? 'Descartar' : 'Cancelar'}</Button>
}

// ── Sheet (painel lateral de vidro) ──────────────────────────────────────────

// Propriedades do painel lateral.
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

/** Painel lateral de vidro; com `modal=false` não trava a página. */
// Componente Sheet lateral com modo modal opcional e fechamento por gesto ou Esc.
export function Sheet({ title, onClose, footer, modal = true, children }: SheetProps) {
  // Referência do painel lateral.
  const ref = useRef<HTMLElement>(null)
  // ID único do título para aria-labelledby.
  const titleId = useRef(`s-${Math.random().toString(36).slice(2, 8)}`).current
  // Painel: fecha em --ds-dur-medium (350 ms), abre em --ds-dur-slow (400 ms).
  const { closing, close } = useExit(ref, onClose, 'dur-medium')
  // Altura ocupada pelo teclado virtual no celular.
  const kb = useKeyboardInset()
  useFocusTrap(ref, modal)
  useScrollFocusIntoView(ref, true)
  // Arrastar o painel para a direita fecha (toque). O gesto sai pelo cabeçalho.
  // No celular o painel sobe do pé, então o gesto é para baixo.
  const [bottom] = useState(() => modal && window.matchMedia?.('(max-width: 639px)').matches)
  const swipe = useSwipeDismiss(ref, { axis: bottom ? 'y' : 'x', onDismiss: close })
  // Esc fecha o painel (sem travar a página, só com o foco dentro dele).
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      // Painel que não trava a página: o Esc só vale com o foco dentro dele (fora, o Esc é do que a pessoa está fazendo).
      if (!modal && !ref.current?.contains(document.activeElement)) return
      if (e.key === 'Escape' && (!modal || topLayer() === ref.current)) { e.stopPropagation(); close() }
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [close, modal])
  return (
    <Portal>
      <div className={cx('ds-ov ds-right', closing && 'ds-closing')} data-modeless={modal ? undefined : 'true'} style={{ '--ds-kb': `${kb}px` } as CSSProperties}>
        {modal && <div className="ds-ov-s" onClick={close} />}
        <aside ref={ref} className="ds-sheet ds-glass" style={bottom ? undefined : { borderRadius: 0 }} data-bottom={bottom || undefined} role="dialog" aria-modal={modal} aria-labelledby={titleId}>
          {bottom && <div className="ds-grab" aria-hidden="true" {...swipe} />}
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

// Um item de menu: rótulo, ação, desabilitado e marcado.
export interface MenuItem {
  id: string
  label: string
  /** Ícone antes do rótulo (menus de navegação). */
  icon?: IconName
  onSelect: () => void
  checked?: boolean
  disabled?: boolean
}

/**
 * Menu de ações em popover; abre para o lado/cima que couber na tela.
 *
 * `beside`: abre à direita desse botão, por cima da tela (portal). É para botões dentro de áreas que cortam o que sai
 * delas, como a barra lateral estreita. Nesse modo o foco entra no menu, as setas ↑/↓ andam pelos itens e, ao fechar,
 * o foco volta para o botão.
 */
// Componente Menu popover com reposicionamento automático nas bordas da viewport.
export function Menu({ items, onClose, label, className, beside }: { items: MenuItem[]; onClose: () => void; label: string; className?: string; beside?: RefObject<HTMLElement | null> }) {
  // Referência do menu para medição e dismiss externo.
  const ref = useRef<HTMLDivElement>(null)
  // Controla a animação de saída do menu.
  const { closing, close } = useExit(ref, () => {
    // O foco só volta para o botão se ainda estava no menu: quem clicou em outro lugar continua onde clicou.
    const at = document.activeElement
    if (beside && (!at || at === document.body || ref.current?.contains(at))) beside.current?.focus()
    onClose()
  })
  useDismissable(ref, close, true, beside)
  // Posição ao lado do botão, medida dentro da moldura (só com `beside`).
  const [pos, setPos] = useState<{ left: number; top: number }>()
  // Menu perto da borda direita (ex.: "…" no fim da linha) abria para fora da tela; se não couber, alinha pela direita.
  const [flip, setFlip] = useState(false)
  // Se não houver espaço embaixo, abre para cima.
  const [up, setUp] = useState(false)
  // Mede o menu antes de pintar e corrige o lado/altura se ele sair da tela.
  useLayoutEffect(() => {
    if (beside) {
      const el = ref.current
      const frame = el?.offsetParent?.getBoundingClientRect()
      const button = beside.current?.getBoundingClientRect()
      // `offsetHeight` ignora a animação de entrada, que começa com o menu um pouco menor. Perto do fim da tela, sobe.
      if (el && frame && button) setPos({ left: button.right - frame.left + 12, top: Math.max(8, Math.min(button.top - frame.top, frame.height - el.offsetHeight - 8)) })
      el?.querySelector<HTMLButtonElement>('.ds-mi:not([disabled])')?.focus({ preventScroll: true })
      return
    }
    const r = ref.current?.getBoundingClientRect()
    if (!r) return
    if (r.right > window.innerWidth - 8) setFlip(true)
    // Sem espaço embaixo do botão: abre para cima, se lá houver mais espaço.
    if (r.bottom > window.innerHeight - 8 && r.top > window.innerHeight - r.bottom) setUp(true)
  }, [beside])
  // Setas ↑/↓ andam pelos itens (e dão a volta no fim da lista).
  const onKey = (e: ReactKeyboardEvent) => {
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return
    e.preventDefault()
    const all = [...(ref.current?.querySelectorAll<HTMLButtonElement>('.ds-mi:not([disabled])') ?? [])]
    const i = all.indexOf(document.activeElement as HTMLButtonElement)
    all[(i + (e.key === 'ArrowDown' ? 1 : -1) + all.length) % all.length]?.focus()
  }
  const menu = (
    <div ref={ref} className={cx('ds-menu', beside && 'ds-menu-side', flip && 'ds-menu-r', up && 'ds-pop-up', closing && 'ds-closing', className)} style={pos} role="menu" aria-label={label} onKeyDown={beside ? onKey : undefined}>
      {items.map((it) => (
        <button
          key={it.id}
          type="button"
          role="menuitem"
          disabled={it.disabled}
          className={cx('ds-mi', it.checked && 'ds-on')}
          onClick={() => { it.onSelect(); close() }}
        >
          {it.icon ? <span className="ds-mi-l"><Icon name={it.icon} size={18} />{it.label}</span> : it.label}
          {it.checked && <Icon name="check" size={14} />}
        </button>
      ))}
    </div>
  )
  return beside ? <Portal>{menu}</Portal> : menu
}

/**
 * Escolha entre poucas opções para o topo da página: segmentos lado a lado no computador e, no celular, um botão só
 * que abre as opções com nome. Assim o título da página não fica espremido.
 */
export function SegmentedMenu<V extends string>(props: SegmentedControlProps<V>) {
  const phone = useBreakpoint() === 'sm'
  const [open, setOpen] = useState(false)
  if (!phone) return <SegmentedControl {...props} />
  const now = props.options.find((o) => o.value === props.value)
  return (
    <span className="ds-anchor">
      <IconButton icon={now?.icon ?? 'more'} label={`${props.label}: ${now?.label ?? ''}`} aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((v) => !v)} />
      {open && (
        <Menu
          label={props.label} onClose={() => setOpen(false)}
          items={props.options.map((o) => ({ id: o.value, label: String(o.label), icon: o.icon, checked: o.value === props.value, onSelect: () => props.onChange(o.value) }))}
        />
      )}
    </span>
  )
}

// ── Confirmação (substitui window.confirm) ───────────────────────────────────

/** Desenha a confirmação pendente (substitui window.confirm); uma por app. */
// Host global que renderiza diálogos de confirmação disparados via confirm().
export function ConfirmHost() {
  // Requisição de confirmação atualmente pendente (ou null).
  const req = usePendingConfirm()
  // Referência do diálogo de confirmação para o focus trap.
  const ref = useRef<HTMLDivElement>(null)
  useFocusTrap(ref, !!req)
  // Esc responde “não” enquanto houver confirmação aberta.
  useEffect(() => {
    if (!req) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') { e.stopPropagation(); answerConfirm(false) }
    }
    document.addEventListener('keydown', onKey, true)
    return () => document.removeEventListener('keydown', onKey, true)
  }, [req])
  // Sem confirmação pendente não desenha nada.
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
