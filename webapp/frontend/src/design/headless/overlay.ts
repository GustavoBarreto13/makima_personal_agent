// Comportamento de camadas sobrepostas (modal, sheet, popover): fechar com Esc, clicar fora, prender o foco.

import { useEffect, useRef, type PointerEvent as ReactPointerEvent, type RefObject } from 'react'
import { motionMs } from './motion'

/**
 * Camada que está por cima de todas (janela, painel, paleta ou a gaveta do menu no celular); `null` se não há.
 * As que já estão saindo da tela não contam.
 */
export function topLayer(doc: Document = document): HTMLElement | null {
  const open = [...doc.querySelectorAll<HTMLElement>('[aria-modal="true"], .ds-drawer-open > .ds-side')]
  return open.filter((el) => !el.closest('.ds-closing')).at(-1) ?? null
}

/** Fecha com Esc e com mousedown fora do elemento. */
export function useDismissable(ref: RefObject<HTMLElement | null>, onDismiss: () => void, enabled = true, ignore?: RefObject<HTMLElement | null>): void {
  const cb = useRef(onDismiss)
  cb.current = onDismiss
  useEffect(() => {
    if (!enabled) return
    // Esc chama o fechamento.
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.stopPropagation()
        cb.current()
      }
    }
    // Clique fora do elemento (e fora do `ignore`) chama o fechamento.
    const onDown = (e: MouseEvent) => {
      const t = e.target as Node
      if (ref.current?.contains(t) || ignore?.current?.contains(t)) return
      cb.current()
    }
    document.addEventListener('keydown', onKey)
    document.addEventListener('mousedown', onDown)
    return () => {
      document.removeEventListener('keydown', onKey)
      document.removeEventListener('mousedown', onDown)
    }
  }, [ref, enabled, ignore])
}

const FOCUSABLE = 'a[href],button:not([disabled]),input:not([disabled]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])'

/** Toque (celular/tablet)? Sem `matchMedia` (testes), conta como mouse. */
function isTouchDevice(): boolean {
  try { return window.matchMedia('(pointer: coarse)').matches } catch { return false }
}

/** Campo onde se digita (abre o teclado do celular ao receber foco). */
// Seletor de campos onde se digita (abrem o teclado no celular).
const TEXT_ENTRY = 'input:not([type=checkbox]):not([type=radio]):not([type=range]):not([type=button]):not([type=submit]),textarea,select,[contenteditable="true"]'

/**
 * Prende o Tab dentro do elemento, foca o primeiro campo e devolve o foco ao fechar.
 * No toque, o foco inicial vai para o próprio diálogo (e não para o primeiro campo de texto): focar um campo abriria o
 * teclado sozinho, cobrindo metade da folha antes de a pessoa tocar em qualquer coisa. Um `data-autofocus` explícito
 * continua mandando.
 */
export function useFocusTrap(ref: RefObject<HTMLElement | null>, enabled = true): void {
  useEffect(() => {
    const root = ref.current
    if (!enabled || !root) return
    const previous = document.activeElement as HTMLElement | null
    // Só conta elementos realmente visíveis e não bloqueados.
    const visible = (el: HTMLElement) => !el.hidden && el.getAttribute('aria-hidden') !== 'true' && !el.closest('[inert]') && getComputedStyle(el).visibility !== 'hidden' && getComputedStyle(el).display !== 'none'
    // Elementos focáveis visíveis do diálogo, em ordem.
    const items = () => [...root.querySelectorAll<HTMLElement>(FOCUSABLE)].filter(visible)
    const explicit = root.querySelector<HTMLElement>('[data-autofocus]')
    if (explicit) explicit.focus()
    else if (isTouchDevice()) {
      // O diálogo recebe o foco (leitores de tela anunciam o título); o Tab entra nele a partir daí.
      if (!root.hasAttribute('tabindex')) root.setAttribute('tabindex', '-1')
      root.focus({ preventScroll: true })
    } else items()[0]?.focus()
    // Tab no último volta ao primeiro; Shift+Tab no primeiro vai ao último.
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Tab') return
      const list = items()
      if (!list.length) return
      const a = list[0]
      const z = list[list.length - 1]
      if (e.shiftKey && (document.activeElement === a || document.activeElement === root)) { e.preventDefault(); z.focus() }
      else if (!e.shiftKey && document.activeElement === z) { e.preventDefault(); a.focus() }
    }
    root.addEventListener('keydown', onKey)
    return () => {
      root.removeEventListener('keydown', onKey)
      // Devolver o foco a um campo de texto reabriria o teclado no celular; no toque só se devolve a botões e afins.
      if (!(isTouchDevice() && previous?.matches?.(TEXT_ENTRY))) previous?.focus?.()
    }
  }, [ref, enabled])
}

/**
 * Teclado do celular aberto: o campo focado dentro do elemento rola para a vista (a folha sobe com o teclado e o
 * campo ficaria escondido atrás dele). Espera o teclado terminar de subir antes de rolar.
 */
export function useScrollFocusIntoView(ref: RefObject<HTMLElement | null>, enabled = true): void {
  useEffect(() => {
    const root = ref.current
    if (!enabled || !root) return
    let t: ReturnType<typeof setTimeout> | undefined
    // Ao focar um campo de texto, espera o teclado subir e rola o campo para a vista.
    const show = (el: HTMLElement | null, wait: number) => {
      if (!el?.matches?.(TEXT_ENTRY) || !root.contains(el)) return
      clearTimeout(t)
      t = setTimeout(() => el.scrollIntoView?.({ block: 'nearest', behavior: 'smooth' }), wait)
    }
    const onFocus = (e: FocusEvent) => show(e.target as HTMLElement, 320)
    // O teclado pode demorar mais que isso, ou abrir com o campo já em foco: quando a altura muda, confere de novo.
    const onResize = () => show(document.activeElement as HTMLElement | null, 60)
    const view = window.visualViewport
    root.addEventListener('focusin', onFocus)
    view?.addEventListener('resize', onResize)
    return () => { root.removeEventListener('focusin', onFocus); view?.removeEventListener('resize', onResize); clearTimeout(t) }
  }, [ref, enabled])
}

// Opções do arrastar-para-fechar.
export interface SwipeDismissOptions {
  /** `y`: a folha desce (modal no celular); `x`: o painel vai para a direita (Sheet). */
  axis: 'y' | 'x'
  /** O gesto vale agora? (ex.: só quando a folha de baixo está com o tracinho de puxar visível). */
  enabled?: () => boolean
  /** Pode fechar? (ex.: confirmar "Descartar alterações?"). `false` faz a folha voltar para o lugar. */
  canDismiss?: () => boolean | Promise<boolean>
  /** Fecha de verdade (o `close` do `useExit`). */
  onDismiss: () => void
}

/** Mínimo de arrasto, em px, antes de o gesto começar a mover a folha (toque normal não vira arrasto). */
const SWIPE_SLOP = 6
/** Fração da altura/largura que, passada, fecha ao soltar. */
const SWIPE_FRACTION = 0.25
/** Velocidade (px/ms) acima da qual um puxão curto também fecha. */
const SWIPE_FLICK = 0.5

/**
 * Arrastar para fechar: devolve os props de ponteiro para o "puxador" (tracinho e cabeçalho). A folha (`ref`) acompanha
 * o dedo; ao soltar, fecha se passou de 25% do tamanho ou foi um puxão rápido, senão volta ao lugar. Para o lado
 * contrário ela resiste (elástico). Só vale com toque/caneta (o mouse usa o X e o Esc). Com "Reduzir animações" a
 * folha não acompanha o dedo: o gesto só decide, ao soltar.
 */
export function useSwipeDismiss(ref: RefObject<HTMLElement | null>, opts: SwipeDismissOptions) {
  const o = useRef(opts)
  o.current = opts
  const drag = useRef<{ id: number; start: number; at: number; last: number; moving: boolean; follow: boolean } | null>(null)

  // Posição do ponteiro no eixo do gesto.
  const coord = (e: ReactPointerEvent) => (o.current.axis === 'y' ? e.clientY : e.clientX)
  // Move a folha acompanhando o dedo (com resistência para o lado errado).
  const place = (el: HTMLElement, d: number) => {
    // Para o lado "errado" a folha só cede um pouco (resistência), nunca sai do lugar de verdade.
    const v = d < 0 ? d * 0.12 : d
    el.style.transform = o.current.axis === 'y' ? `translateY(${v}px)` : `translateX(${v}px)`
  }
  // Anima a folha até a posição final com os tokens de movimento.
  const settle = (el: HTMLElement, to: string, token: string, ease: string) => {
    el.style.transition = `transform var(--ds-${token}) var(--ds-${ease})`
    el.style.transform = to
  }
  // Devolve a folha ao lugar e limpa os estilos temporários.
  const reset = (el: HTMLElement) => {
    settle(el, 'none', 'dur-fast', 'ease-out')
    const clear = () => { el.style.transition = ''; el.style.transform = ''; el.removeEventListener('transitionend', clear) }
    el.addEventListener('transitionend', clear)
    window.setTimeout(clear, 400) // garantia: sem movimento (testes, "Reduzir animações") o transitionend nunca chega
  }

  return {
    onPointerDown: (e: ReactPointerEvent<HTMLElement>) => {
      if (e.pointerType === 'mouse' || !ref.current || o.current.enabled?.() === false) return
      // O X e outros botões do cabeçalho continuam sendo botões.
      if ((e.target as HTMLElement).closest('button,a,input,select,textarea')) return
      drag.current = { id: e.pointerId, start: coord(e), at: e.timeStamp, last: 0, moving: false, follow: motionMs(ref.current, 'dur-fast') > 0 }
      e.currentTarget.setPointerCapture?.(e.pointerId)
    },
    onPointerMove: (e: ReactPointerEvent<HTMLElement>) => {
      const d = drag.current
      const el = ref.current
      if (!d || d.id !== e.pointerId || !el) return
      const delta = coord(e) - d.start
      if (!d.moving) {
        if (Math.abs(delta) < SWIPE_SLOP) return
        d.moving = true
        el.style.transition = 'none'
      }
      d.last = delta
      if (d.follow) place(el, delta)
    },
    onPointerUp: async (e: ReactPointerEvent<HTMLElement>) => {
      const d = drag.current
      const el = ref.current
      drag.current = null
      if (!d || d.id !== e.pointerId || !el || !d.moving) return
      const size = o.current.axis === 'y' ? el.offsetHeight : el.offsetWidth
      const speed = d.last / Math.max(1, e.timeStamp - d.at)
      const pass = d.last > size * SWIPE_FRACTION || (d.last > 40 && speed > SWIPE_FLICK)
      if (!pass) { reset(el); return }
      // "Descartar alterações?": enquanto a pessoa decide, a folha fica onde foi solta; se desistir, volta.
      if (!(await (o.current.canDismiss?.() ?? true))) { reset(el); return }
      // Sai pelo caminho que o dedo apontou. A saída padrão (CSS) é desligada neste elemento para não "pular" de volta.
      el.dataset.swiped = 'true'
      settle(el, o.current.axis === 'y' ? 'translateY(100%)' : 'translateX(100%)', 'dur-quick', 'ease-in')
      o.current.onDismiss()
    },
    onPointerCancel: () => {
      const el = ref.current
      drag.current = null
      if (el) reset(el)
    },
  }
}
