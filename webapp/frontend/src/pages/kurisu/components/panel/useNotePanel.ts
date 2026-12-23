// Painel direito da nota (spec 090, visual.md §2): ao lado do texto a partir de 920 px, por cima dele entre 681 e 919 px
// e gaveta até 680 px. Só a escolha feita ao lado do texto fica guardada; por cima ele sempre começa fechado.

import { useCallback, useEffect, useLayoutEffect, useMemo, useState } from 'react'
import { useShellSide } from '../../../../design'
import { useKurisu, type PanelTool } from '../../context'

export type PanelMode = 'docked' | 'over' | 'drawer'
export interface NotePanel { mode: PanelMode; open: boolean; width: number; tool: PanelTool; setTool: (t: PanelTool) => void; show: () => void; hide: () => void }

export function useNotePanel(root: HTMLElement | null, focus: boolean, split = false): NotePanel {
  const { prefs, setPrefs, legacyNav } = useKurisu()
  const side = useShellSide()
  const [frame, setFrame] = useState(0)
  const [over, setOver] = useState(false)
  useLayoutEffect(() => {
    const el = root?.closest<HTMLElement>('.ds-frame')
    if (!el) return
    const measure = () => setFrame(el.clientWidth)
    measure()
    const ro = new ResizeObserver(measure)
    ro.observe(el)
    return () => ro.disconnect()
  }, [root])

  const mode: PanelMode = frame <= 680 ? 'drawer' : frame < 920 || legacyNav || split ? 'over' : 'docked'
  const docked = mode === 'docked'
  // Uma gaveta por vez, e nada aberto por baixo do foco ou ao mudar de largura.
  const blocked = docked || focus || (side.isPhone && side.open)
  useEffect(() => { if (blocked) setOver(false) }, [blocked])

  const set = useCallback((open: boolean) => { if (docked) setPrefs({ panelHidden: !open }); else setOver(open) }, [docked, setPrefs])
  const open = frame > 0 && !focus && (docked ? !prefs.panelHidden : over)
  return useMemo(() => ({
    mode, open, width: Math.round(Math.min(280, Math.max(206, frame * 0.22))), tool: prefs.panelTool,
    setTool: (panelTool: PanelTool) => setPrefs({ panelTool }), show: () => set(true), hide: () => set(false),
  }), [mode, open, frame, prefs.panelTool, setPrefs, set])
}
