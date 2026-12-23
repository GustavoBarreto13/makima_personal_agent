import { useEffect, useId, useRef, useState, type CSSProperties } from 'react'
import { createPortal } from 'react-dom'
import { Button, IconButton, SegmentedControl, Slider, Toggle, useBreakpoint, usePortalRoot } from '../../../design'
import { useDismissable } from '../../../design/headless/overlay'
import { usePresence } from '../../../design/headless/motion'
import { dismissToast, toast } from '../../../design/headless/toast'
import { DEFAULT_PREFS, LEADING, MEASURE, TEXT_SIZE, type AppearancePatch, type KurisuPrefs } from '../context'
import './notebookDocument.css'

const FONT_OPTIONS = [{ value: 'serif' as const, label: 'Letra de livro' }, { value: 'sans' as const, label: 'Letra lisa' }]
const RESET = {
  font: DEFAULT_PREFS.font, textSize: DEFAULT_PREFS.textSize, leading: DEFAULT_PREFS.leading,
  measure: DEFAULT_PREFS.measure, smartTypography: DEFAULT_PREFS.smartTypography,
} satisfies AppearancePatch

export function effectiveAppearance(p: KurisuPrefs) {
  return { size: p.textSize ?? TEXT_SIZE.initial, leading: p.leading ?? LEADING.initial, measure: p.measure }
}

export function appearanceStyle(p: KurisuPrefs): CSSProperties {
  const { size, leading, measure } = effectiveAppearance(p)
  return { '--kr-note-size': `${size}px`, '--kr-note-leading': String(leading), '--kr-measure': String(measure) } as CSSProperties
}

interface ControlsProps {
  prefs: KurisuPrefs
  setPrefs: (patch: Partial<KurisuPrefs>) => void
}

function inverseOf(prefs: KurisuPrefs, patch: AppearancePatch): AppearancePatch {
  return Object.fromEntries((Object.keys(patch) as (keyof AppearancePatch)[])
    .filter(key => prefs[key] !== patch[key]).map(key => [key, prefs[key]]))
}

export function AppearanceControls({ prefs, setPrefs }: ControlsProps) {
  const eff = effectiveAppearance(prefs)
  const current = useRef(prefs)
  current.current = prefs
  const notification = useRef<number>(undefined)
  const gesture = useRef<{ pointer: number; undo?: AppearancePatch } | null>(null)

  useEffect(() => {
    const finish = (event: PointerEvent) => {
      if (gesture.current?.pointer === event.pointerId) gesture.current = null
    }
    window.addEventListener('pointerup', finish)
    window.addEventListener('pointercancel', finish)
    return () => {
      window.removeEventListener('pointerup', finish)
      window.removeEventListener('pointercancel', finish)
      if (notification.current !== undefined) dismissToast(notification.current)
    }
  }, [])

  function update(patch: Partial<KurisuPrefs>) {
    current.current = { ...current.current, ...patch }
    setPrefs(patch)
  }

  function undo(inverse: AppearancePatch) {
    if (current.current.appearanceUndo !== inverse) return
    gesture.current = null
    update({ ...inverse, appearanceUndo: null })
    if (notification.current !== undefined) dismissToast(notification.current)
  }

  function change(patch: AppearancePatch) {
    const inverse = inverseOf(current.current, patch)
    if (!Object.keys(inverse).length) return
    if (gesture.current?.undo) {
      update(patch)
      return
    }
    if (gesture.current) gesture.current.undo = inverse
    update({ ...patch, appearanceUndo: inverse })
    if (notification.current !== undefined) dismissToast(notification.current)
    notification.current = toast('Aparência atualizada', { undo: () => undo(inverse) })
  }

  const custom = Object.keys(inverseOf(prefs, RESET)).length > 0
  const number = (n: number) => String(n).replace('.', ',')
  return (
    <div className="kr-appear kr-notebook-appearance" onPointerDownCapture={event => {
      if (event.target instanceof HTMLInputElement && event.target.type === 'range') {
        gesture.current = { pointer: event.pointerId }
      }
    }}>
      <SegmentedControl label="Fonte do texto" value={prefs.font} options={FONT_OPTIONS} onChange={font => change({ font })} />
      <Slider label="Espaço entre linhas" value={eff.leading} min={LEADING.min} max={LEADING.max} step={0.05}
        format={number} onChange={leading => change({ leading })} />
      <Slider label="Tamanho da letra" value={eff.size} min={TEXT_SIZE.min} max={TEXT_SIZE.max} step={0.5}
        format={v => `${number(v)} px`} onChange={textSize => change({ textSize })} />
      <Slider label="Largura do texto" value={eff.measure} min={MEASURE.min} max={MEASURE.max} step={1}
        format={v => `${v} letras`} onChange={measure => change({ measure })} />
      <div className="kr-appear-toggle">
        <span>
          <b>Tipografia esperta</b>
          <small>Aspas “curvas”, -- vira —, ... vira …, -&gt; vira →. Ctrl+Z volta ao que foi digitado.</small>
        </span>
        <Toggle label="Tipografia esperta" checked={prefs.smartTypography} onChange={smartTypography => change({ smartTypography })} />
      </div>
      <div className="kr-appearance-actions">
        {custom && <Button size="sm" variant="ghost" icon="refresh" onClick={() => change(RESET)}>Voltar ao padrão</Button>}
        {prefs.appearanceUndo && <Button size="sm" variant="ghost" icon="undo" onClick={() => undo(prefs.appearanceUndo!)}>Desfazer</Button>}
      </div>
    </div>
  )
}

export function AppearanceButton({ prefs, setPrefs }: ControlsProps) {
  const [open, setOpen] = useState(false)
  const panelId = useId()
  const boxRef = useRef<HTMLDivElement>(null)
  const btnRef = useRef<HTMLSpanElement>(null)
  const root = usePortalRoot()
  const sheet = useBreakpoint() === 'sm'
  const { show, closing } = usePresence(open, boxRef)
  function close(restoreFocus = false) {
    setOpen(false)
    if (restoreFocus || boxRef.current?.contains(document.activeElement)) btnRef.current?.querySelector('button')?.focus()
  }
  useDismissable(boxRef, () => close(), open, btnRef)
  useEffect(() => {
    if (open) boxRef.current?.focus({ preventScroll: true })
  }, [open, show])

  const panel = (
    <div ref={boxRef} id={panelId} className="kr-pop kr-appearance-panel" data-kurisu-caderno=""
      data-sheet={sheet ? 'true' : undefined} data-closing={closing ? 'true' : undefined}
      inert={!open} role="dialog" aria-label="Aparência do texto" tabIndex={-1} onKeyDown={event => {
        if (event.key === 'Escape') {
          event.stopPropagation()
          close(true)
        }
      }}>
      <div className="kr-pop-head">
        <p className="kr-pop-title">Aparência do texto</p>
        <IconButton icon="close" label="Fechar" onClick={() => close(true)} />
      </div>
      <AppearanceControls prefs={prefs} setPrefs={setPrefs} />
    </div>
  )
  return (
    <span className="kr-menu kr-appear-wrap" ref={btnRef}>
      <Button variant="ghost" size="sm" aria-label="Aparência do texto" aria-haspopup="dialog"
        aria-expanded={open} aria-controls={show ? panelId : undefined} onClick={() => open ? close(true) : setOpen(true)}>Aa</Button>
      {show && (sheet && root ? createPortal(panel, root) : panel)}
    </span>
  )
}
