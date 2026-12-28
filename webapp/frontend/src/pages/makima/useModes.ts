// Liga os modos (modes.ts) às preferências deste aparelho. O Hoje e o painel Registrar leem daqui, então mudam juntos.

import { useCallback, useEffect, useMemo } from 'react'
import { todayISO } from '../../design/core/format'
import { usePrefs } from '../../design/headless/usePrefs'
import { DEFAULT_PINS } from '../../quick/catalog'
import { DEFAULT_PREFS, type HomePrefs, type ModePrefs } from './lib'
import { DAY, allModes, convert, currentMode, editMode, modeShortcuts, type Mode } from './modes'

export interface Modes {
  prefs: HomePrefs
  setPrefs: (p: Partial<HomePrefs>) => void
  /** Hoje, no relógio de quem usa. */
  today: string
  mode: Mode
  modes: Mode[]
  shortcuts: (mode: Mode) => string[]
  /** Muda parte de um modo e devolve o que leva de volta. */
  edit: (id: string, change: ModePrefs) => () => void
}

export function useModes(): Modes {
  const [raw, setPrefs] = usePrefs<HomePrefs>('makima', DEFAULT_PREFS)
  const [quick, setQuick] = usePrefs('quick', { pins: DEFAULT_PINS })
  const today = todayISO()
  // A conversão de antes dos modos já vale nesta mesma tela, sem esperar gravar: o Hoje não pisca com outra ordem.
  const converted = useMemo(() => convert(raw, today), [raw, today])
  useEffect(() => { if (converted) setPrefs(converted) }, [converted, setPrefs])
  const prefs = useMemo(() => (converted ? { ...raw, ...converted } : raw), [raw, converted])

  const edit = useCallback((id: string, { shortcuts, ...change }: ModePrefs) => {
    // Os atalhos de Meu dia são os do painel Registrar, que já existiam: continuam morando lá.
    if (id === DAY && shortcuts) setQuick({ pins: shortcuts })
    else if (shortcuts) (change as ModePrefs).shortcuts = shortcuts
    const before = prefs.modes?.[id] ?? {}
    setPrefs(editMode(prefs, id, change))
    return () => {
      if (id === DAY && shortcuts) setQuick({ pins: quick.pins })
      setPrefs({ modes: { ...prefs.modes, [id]: before } })
    }
  }, [prefs, quick.pins, setPrefs, setQuick])

  return {
    prefs, setPrefs, today, edit, mode: currentMode(prefs, today), modes: allModes(prefs),
    shortcuts: useCallback((mode: Mode) => modeShortcuts(mode, quick.pins), [quick.pins]),
  }
}
