// Arrastar o card com o dedo para responder. Só vale para toque: com o mouse, arrastar serve para selecionar texto.
import { useEffect, useRef, useState, type RefObject } from 'react'
import { dragCard, resetCard } from './overdrive'

/** Um passo do gesto. `x` e `y` são da tela: o card anda junto com o dedo, então medidas relativas a ele mudariam. */
export interface DragStep { phase: 'start' | 'move' | 'end' | 'cancel'; x: number; y: number }
export type SwipeSetting = 'off' | 'short' | 'long'
/** Quantos pixels o dedo anda até valer como resposta. */
export const swipeDistance: Record<SwipeSetting, number> = { off: 0, short: 64, long: 112 }

const KEY = 'makima:cards:swipe'
const SLOP = 10 // px: menos que isto ainda é um toque
const STRETCH = 0.35 // depois do ponto de soltar, o card resiste como um elástico

/** Preferência deste aparelho: o tamanho da tela e o jeito de segurar mudam de um para outro. */
export function useSwipeSetting() {
  const [setting, setSetting] = useState<SwipeSetting>(() => {
    try {
      const saved = localStorage.getItem(KEY)
      return saved === 'off' || saved === 'short' ? saved : 'long'
    } catch { return 'long' }
  })
  function choose(next: SwipeSetting) {
    setSetting(next)
    try { localStorage.setItem(KEY, next) } catch { /* sem armazenamento, vale até fechar a tela */ }
  }
  return [setting, choose] as const
}

/** A página está ampliada com a pinça? Nesse caso, arrastar para os lados serve para ler o card. */
export function useZoomed() {
  const [zoomed, setZoomed] = useState(() => (window.visualViewport?.scale ?? 1) > 1)
  useEffect(() => {
    const view = window.visualViewport
    if (!view) return
    const update = () => setZoomed(view.scale > 1)
    update()
    view.addEventListener('resize', update)
    return () => view.removeEventListener('resize', update)
  }, [])
  return zoomed
}

/** `distance` zero desliga o gesto, mesmo no meio dele. `aim` diz qual lado responde se a pessoa soltar agora. */
export function useSwipe(card: RefObject<HTMLElement | null>, distance: number, onSwipe: (right: boolean) => void) {
  const from = useRef<{ x: number; y: number; moving: boolean }>(undefined)
  const [aim, setAim] = useState<'left' | 'right'>()
  function drag({ phase, x, y }: DragStep) {
    if (phase === 'start') {
      from.current = distance ? { x, y, moving: false } : undefined
      return
    }
    const start = from.current
    if (!start) return
    const dx = x - start.x
    const reach = Math.abs(dx)
    if (phase === 'move' && distance) {
      // Só começa quando o movimento é mais deitado do que em pé, para não brigar com a rolagem.
      if (!start.moving && (reach < SLOP || reach <= Math.abs(y - start.y))) return
      start.moving = true
      dragCard(card.current, Math.sign(dx) * (Math.min(reach, distance) + Math.max(0, reach - distance) * STRETCH))
      setAim(reach < distance ? undefined : dx > 0 ? 'right' : 'left')
      return
    }
    from.current = undefined
    setAim(undefined)
    if (!start.moving) return
    if (phase === 'end' && distance && reach >= distance) onSwipe(dx > 0)
    else resetCard(card.current, true)
  }
  /** Toques na moldura do card. Os de dentro do iframe chegam pelo CardStage. */
  function pointer(phase: DragStep['phase']) {
    return (e: React.PointerEvent) => {
      if (e.pointerType !== 'touch' || !e.isPrimary) return
      if (phase === 'start' && (e.target as Element).closest('a,button,input,select,textarea,summary')) return
      drag({ phase, x: e.screenX, y: e.screenY })
    }
  }
  return { aim, drag, handlers: { onPointerDown: pointer('start'), onPointerUp: pointer('end'), onPointerCancel: pointer('cancel') }, move: pointer('move') }
}
