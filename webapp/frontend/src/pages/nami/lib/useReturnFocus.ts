// Devolve o foco do teclado para um lugar lógico quando o botão usado some da tela (ou fica desabilitado enquanto
// envia). Sem isso, o navegador joga o foco para o começo da página, e quem usa teclado ou leitor de tela se perde.

import { useCallback, useLayoutEffect, useRef } from 'react'

/**
 * `go(find, within)`: no próximo desenho em que `find()` achar um elemento utilizável, ele recebe o foco.
 * Se a pessoa já foi para outro lugar por conta própria, não mexe (a não ser que ainda esteja dentro de `within`).
 */
export function useReturnFocus() {
  const wish = useRef<{ find: () => HTMLElement | null | undefined; within?: HTMLElement | null } | null>(null)

  useLayoutEffect(() => {
    if (!wish.current) return
    const { find, within } = wish.current
    const active = document.activeElement
    const lost = active === null || active === document.body || active.matches(':disabled') || !!within?.contains(active)
    if (!lost) { wish.current = null; return }
    const el = find()
    if (!el || el.matches(':disabled')) return   // ainda não dá: tenta de novo no próximo desenho
    wish.current = null
    el.focus({ preventScroll: true })
  })

  return useCallback((find: () => HTMLElement | null | undefined, within?: HTMLElement | null) => { wish.current = { find, within } }, [])
}
