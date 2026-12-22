import { useLayoutEffect } from 'react'

export const actions = [
  ['-', 'Enterrar card'], ['=', 'Enterrar nota'], ['@', 'Suspender card'], ['!', 'Suspender nota'],
  ['i', 'Informações'], ['e', 'Editar'], ['r', 'Repetir áudio'],
] as const

/** `undoOnly` escuta só o Ctrl+Z e deixa as outras teclas passarem. */
export function useCardHotkeys(enabled: boolean, run: (key: string) => void, undoOnly = false) {
  useLayoutEffect(() => {
    if (!enabled) return
    function keydown(e: KeyboardEvent) {
      if (e.repeat || e.isComposing || e.defaultPrevented || e.altKey || document.querySelector('[role="dialog"]')) return
      const target = e.target
      const key = e.key.toLowerCase()
      if (target instanceof Element && (target.closest('input,textarea,select,[contenteditable=true]') ||
        ((key === ' ' || key === 'enter') && target.closest('button,summary,a')))) return
      const ctrl = e.ctrlKey || e.metaKey
      if (undoOnly && !(ctrl && key === 'z')) return
      if (ctrl ? !/^[z1-7]$/.test(key) : !/^( |enter|[1-4ire@!=\-])$/.test(key)) return
      e.preventDefault()
      e.stopImmediatePropagation()
      run(ctrl ? 'ctrl+' + key : key)
    }
    window.addEventListener('keydown', keydown, true)
    return () => window.removeEventListener('keydown', keydown, true)
  }, [enabled, run, undoOnly])
}
