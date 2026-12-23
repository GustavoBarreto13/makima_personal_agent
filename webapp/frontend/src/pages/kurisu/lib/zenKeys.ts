// Teclas do modo foco. Servem à tela Notas e ao canvas do desenho, que mora no shell e não passa pela tela.
import type { KeyboardEvent } from 'react'

export function zenKeys(e: KeyboardEvent, zen: boolean, setZen: (next: boolean | ((cur: boolean) => boolean)) => void): void {
  if ((e.ctrlKey || e.metaKey) && e.key === '\\') { e.preventDefault(); setZen((f) => !f); return }
  // Esc sai do zen, mas só se ninguém usou a tecla antes (menu de sugestões do editor, popover, diálogo…).
  // Menus e popovers fecham com Esc pelo documento (depois deste handler): dentro deles, o Esc é só deles.
  const inOverlay = e.target instanceof Element && e.target.closest('[role="menu"], [role="dialog"], [role="listbox"], .kr-pop')
  if (e.key === 'Escape' && zen && !e.defaultPrevented && !inOverlay) { e.preventDefault(); setZen(false) }
}
