// Transparência dos widgets da área de trabalho: um valor só, para todos, guardado neste computador.
//
// Só vale no programa que cria a janela transparente (recurso `glass`). No antigo o cartão é sempre cheio.

import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { Slider, toast } from '../design'
import { hasFeature } from '../native/desktop'

const PLACE = 'makima-widget-transparencia'
/** Avisa esta mesma janela: o evento `storage` do navegador só chega às outras. */
const CHANGED = 'makima:transparencia'
/** Em porcentagem. Acima do máximo o texto se perderia em cima do papel de parede. */
const DEFAULT = 15
const MAX = 80
/** Parado por este tempo = terminou de arrastar. Sem isto, cada passo da barra daria um aviso. */
const SETTLED_MS = 700

/** Valor em uso quando não há armazenamento (janela privada); vale até fechar. */
let memory: string | null = null

function read(): number {
  let raw = memory
  try { raw = localStorage.getItem(PLACE) ?? memory } catch { /* fica com o da memória */ }
  const value = Number(raw ?? DEFAULT)
  return value >= 0 && value <= MAX ? value : DEFAULT // texto estragado vira NaN e também cai no padrão
}

function save(value: number): void {
  memory = String(value)
  try { localStorage.setItem(PLACE, memory) } catch { /* continua valendo nesta janela */ }
  window.dispatchEvent(new Event(CHANGED))
}

function subscribe(listener: () => void): () => void {
  window.addEventListener('storage', listener)
  window.addEventListener(CHANGED, listener)
  return () => { window.removeEventListener('storage', listener); window.removeEventListener(CHANGED, listener) }
}

/** Transparência em porcentagem. Muda sozinha quando outra janela mexe na barra. */
export const useTransparency = (): number => useSyncExternalStore(subscribe, read)

/** O programa instalado deixa ver através da janela? */
export function useHasGlass(): boolean {
  const [has, setHas] = useState(false)
  useEffect(() => { void hasFeature('glass').then(setHas) }, [])
  return has
}

/** Barra de ajuste. Muda na hora e, quando a pessoa para de mexer, oferece Desfazer. */
export function TransparencySlider() {
  const value = useTransparency()
  const before = useRef<number | null>(null) // como estava antes deste arraste
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined)
  const change = (next: number) => {
    before.current ??= value
    save(next)
    clearTimeout(timer.current)
    // Fechar o ajuste antes do tempo não cancela o aviso: o Desfazer precisa aparecer do mesmo jeito.
    timer.current = setTimeout(() => {
      const old = before.current
      before.current = null
      if (old !== null && old !== next) toast('Transparência guardada', { tone: 'success', undo: () => save(old) })
    }, SETTLED_MS)
  }
  return <Slider label="Transparência dos widgets" value={value} min={0} max={MAX} step={5} onChange={change} format={(v) => (v ? `${v}%` : 'Sem')} ends={['Cheio', 'Transparente']} />
}
