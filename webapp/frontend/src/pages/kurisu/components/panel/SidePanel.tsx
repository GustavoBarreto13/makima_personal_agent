// Moldura do painel direito: três ferramentas (Sumário, Conexões, Kurisu), uma por vez, e o botão de fechar.

import { useEffect, useRef, type KeyboardEvent, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { IconButton, usePortalRoot, type IconName } from '../../../../design'
import { usePresence } from '../../../../design/headless/motion'
import { useFocusTrap } from '../../../../design/headless/overlay'
import type { PanelTool } from '../../context'
import type { NotePanel } from './useNotePanel'
import './panel.css'

const TOOLS: { id: PanelTool; label: string; icon: IconName }[] = [
  { id: 'outline', label: 'Sumário', icon: 'subtasks' }, { id: 'connections', label: 'Conexões', icon: 'graph' }, { id: 'kurisu', label: 'Kurisu', icon: 'sparkles' },
]
/** Botão da barra da nota que abre e fecha o painel: recebe o foco de volta quando ele fecha. */
export const PANEL_TOGGLE = 'kr-panel-toggle'

export function SidePanel({ panel, slot, children }: { panel: NotePanel; slot: HTMLElement | null; children: ReactNode }) {
  const ref = useRef<HTMLElement>(null)
  const root = usePortalRoot()
  const { show, closing } = usePresence(panel.open, ref)
  const drawer = panel.mode === 'drawer'
  useFocusTrap(ref, drawer && panel.open)
  const hide = () => { panel.hide(); document.getElementById(PANEL_TOGGLE)?.focus() }
  // Na gaveta o Esc fecha de qualquer lugar; ao lado do texto ele continua sendo do editor.
  const hideRef = useRef(hide)
  hideRef.current = hide
  useEffect(() => {
    if (!drawer || !panel.open) return
    const onKey = (e: globalThis.KeyboardEvent) => { if (e.key === 'Escape') hideRef.current() }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [drawer, panel.open])

  const target = drawer ? root : slot
  if (!show || !target) return null
  const tool = TOOLS.find((t) => t.id === panel.tool) ?? TOOLS[0]
  const onTabs = (e: KeyboardEvent<HTMLDivElement>) => {
    const i = TOOLS.indexOf(tool)
    const to = { ArrowRight: (i + 1) % 3, ArrowLeft: (i + 2) % 3, Home: 0, End: 2 }[e.key]
    if (to === undefined) return
    e.preventDefault()
    panel.setTool(TOOLS[to].id)
    e.currentTarget.querySelectorAll('button')[to].focus()
  }
  return createPortal(
    <>
      {drawer && <div className="kr-panel-scrim" data-closing={closing || undefined} onClick={hide} />}
      <aside ref={ref} className="kr-panel" data-kurisu-caderno="" data-mode={panel.mode} data-closing={closing || undefined} aria-label="Ferramentas da nota" id="kr-panel"
        role={drawer ? 'dialog' : undefined} aria-modal={drawer || undefined}
        onKeyDown={(e) => { if (e.key === 'Escape' && panel.mode === 'over' && !e.defaultPrevented) { e.preventDefault(); hide() } }}>
        <div className="kr-panel-head">
          <div role="tablist" aria-label="Ferramentas" className="kr-panel-tabs" onKeyDown={onTabs}>
            {TOOLS.map((t) => (
              <IconButton key={t.id} id={`kr-panel-${t.id}`} role="tab" icon={t.icon} label={t.label} aria-selected={t === tool} aria-controls="kr-panel-body" tabIndex={t === tool ? 0 : -1} onClick={() => panel.setTool(t.id)} />
            ))}
          </div>
          <IconButton icon="detail-close" label="Fechar o painel" onClick={hide} />
        </div>
        <div key={tool.id} id="kr-panel-body" className="kr-panel-body" role="tabpanel" aria-labelledby={`kr-panel-${tool.id}`}>
          <h2>{tool.label}</h2>
          {children}
        </div>
      </aside>
    </>, target)
}
