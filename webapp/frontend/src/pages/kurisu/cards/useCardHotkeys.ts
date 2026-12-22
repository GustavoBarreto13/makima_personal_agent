import { useLayoutEffect } from 'react'

// Tecla, nome e uma frase curta que explica a ação. Uma nota é o conteúdo; ela pode gerar mais de um card.
export const actions = [
  ['-', 'Enterrar card', 'Esconde só este card até amanhã.'],
  ['=', 'Enterrar nota', 'Esconde todos os cards desta nota até amanhã.'],
  ['@', 'Suspender card', 'Tira este card da revisão até você reativar.'],
  ['!', 'Suspender nota', 'Tira todos os cards desta nota até você reativar.'],
  ['i', 'Informações', 'Mostra os dados e o histórico deste card.'],
  ['e', 'Editar', 'Abre o conteúdo do card para você mudar.'],
  ['r', 'Repetir áudio', 'Toca o som deste card de novo.'],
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
