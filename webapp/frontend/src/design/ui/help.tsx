// <HelpTerm>: uma palavra que se explica. Um toque abre uma ou duas frases ali perto; outro toque, Esc, rolar a tela ou
// tocar fora fecha. É para palavra difícil no meio da tela, não para instrução longa.
// Regra de uso: no máximo uma por bloco, onde a palavra aparece pela primeira vez, e nunca dentro de outro botão.

import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { useExit } from '../headless/motion'
import { useDismissable } from '../headless/overlay'
import { Icon } from './Icon'
import { usePortalRoot } from './overlay'
import { cx } from './primitives'

export interface HelpTermProps {
  /** A palavra explicada; vira o título do balão. */
  title: string
  /** Uma ou duas frases, sem jargão. */
  text: string
  /** O que fica escrito na tela (padrão: a própria palavra). */
  children?: ReactNode
  /** Mostra o "?" ao lado. No meio de uma frase, deixe sem: o sublinhado pontilhado já avisa. */
  icon?: boolean
  className?: string
}

/** Palavra tocável com explicação curta. */
export function HelpTerm({ title, text, children, icon, className }: HelpTermProps) {
  const [open, setOpen] = useState(false)
  const button = useRef<HTMLButtonElement>(null)
  return (
    <>
      <button ref={button} type="button" className={cx('ds-term', className)} aria-haspopup="dialog" aria-expanded={open} onClick={() => setOpen(!open)}>
        {children ?? title}
        {icon && <Icon name="help" size={14} />}
        {!icon && <span className="ds-sr-only">: o que é?</span>}
      </button>
      {open && <HelpPop title={title} text={text} anchor={button} onClose={() => setOpen(false)} />}
    </>
  )
}

/** O balão. Sai por portal: dentro de um cartão de vidro ele ficaria atrás do cartão seguinte. */
function HelpPop({ title, text, anchor, onClose }: { title: string; text: string; anchor: { current: HTMLButtonElement | null }; onClose: () => void }) {
  const root = usePortalRoot()
  const ref = useRef<HTMLDivElement>(null)
  const [pos, setPos] = useState<{ left: number; top: number }>()
  const { closing, close } = useExit(ref, () => {
    // Quem fechou pelo teclado volta para a palavra; quem tocou em outro lugar continua onde tocou.
    if (ref.current?.contains(document.activeElement)) anchor.current?.focus({ preventScroll: true })
    onClose()
  })
  useDismissable(ref, close, true, anchor)

  // Logo abaixo da palavra, sem passar das bordas; sem espaço embaixo, abre para cima.
  useLayoutEffect(() => {
    const el = ref.current
    el?.focus({ preventScroll: true })   // o leitor de tela lê a explicação assim que ela abre
    const frame = el?.offsetParent?.getBoundingClientRect()
    const word = anchor.current?.getBoundingClientRect()
    if (!el || !frame || !word) return
    const left = Math.max(12, Math.min(word.left - frame.left, frame.width - el.offsetWidth - 12))
    const below = word.bottom - frame.top + 8
    setPos({ left, top: below + el.offsetHeight > frame.height - 8 ? Math.max(8, word.top - frame.top - el.offsetHeight - 8) : below })
  }, [anchor])

  // A palavra saiu do lugar (rolagem, giro do celular): o balão solto no meio da tela confundiria.
  useEffect(() => {
    document.addEventListener('scroll', close, true)
    window.addEventListener('resize', close)
    return () => { document.removeEventListener('scroll', close, true); window.removeEventListener('resize', close) }
  }, [close])

  if (!root) return null
  return createPortal(
    <div ref={ref} className={cx('ds-help', closing && 'ds-closing')} style={pos} role="dialog" aria-label={title} tabIndex={-1}>
      <b>{title}</b>
      <p>{text}</p>
    </div>,
    root,
  )
}
