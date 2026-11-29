// Movimento que precisa de JS: ler a duração de um token, animar a saída antes de desmontar e medir o indicador
// deslizante de abas/segmentos. As animações em si continuam no catálogo de src/design/motion.css.

import { useCallback, useLayoutEffect, useRef, useState, type RefObject } from 'react'

/** Duração (ms) de um token de movimento no elemento, ou 0 se o movimento estiver desligado
 *  (prefers-reduced-motion, toggle "Reduzir animações") ou se o CSS não estiver carregado (testes). */
export function motionMs(el: Element | null, token: string): number {
  if (!el || typeof window === 'undefined') return 0
  if (el.closest('[data-ds-motion="off"]')) return 0
  if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return 0
  const raw = getComputedStyle(el).getPropertyValue(`--ds-${token}`).trim()
  const n = parseFloat(raw)
  if (!Number.isFinite(n) || n <= 0) return 0
  return raw.endsWith('ms') ? n : raw.endsWith('s') ? n * 1000 : n
}

/** Saída animada: `close()` liga `closing` (o contêiner ganha .ds-closing e toca a animação de saída) e só chama
 *  `onDone` depois do token (padrão --ds-dur-quick: fechar é mais rápido que abrir). Sem movimento, fecha na hora. */
export function useExit(ref: RefObject<HTMLElement | null>, onDone: () => void, token = 'dur-quick'): { closing: boolean; close: () => void } {
  const [closing, setClosing] = useState(false)
  const done = useRef(onDone)
  done.current = onDone
  const pending = useRef(false)
  const close = useCallback(() => {
    if (pending.current) return
    const ms = motionMs(ref.current, token)
    if (!ms) { done.current(); return }
    pending.current = true
    setClosing(true)
    window.setTimeout(() => { pending.current = false; done.current() }, ms)
  }, [ref, token])
  return { closing, close }
}

/** Indicador deslizante (aba ativa, segmento ativo): grava --ds-ind-x e --ds-ind-w no contêiner a partir do item
 *  ativo ([aria-selected="true"] ou [aria-pressed="true"]) e marca data-ds-ind para o CSS desenhar o indicador.
 *  Remede quando o ativo muda ou o contêiner muda de tamanho. */
export function useIndicator(ref: RefObject<HTMLElement | null>, active: unknown): void {
  useLayoutEffect(() => {
    const root = ref.current
    if (!root) return
    const measure = () => {
      const item = root.querySelector<HTMLElement>('[aria-selected="true"],[aria-pressed="true"]')
      if (!item) { root.removeAttribute('data-ds-ind'); return }
      root.style.setProperty('--ds-ind-x', `${item.offsetLeft}px`)
      root.style.setProperty('--ds-ind-w', `${item.offsetWidth}px`)
      root.style.setProperty('--ds-ind-n', String(item.offsetWidth)) // sem unidade, para scaleX (sublinhado)
      root.setAttribute('data-ds-ind', '')
    }
    measure()
    if (typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver(measure)
    ro.observe(root)
    return () => ro.disconnect()
  }, [ref, active])
}
