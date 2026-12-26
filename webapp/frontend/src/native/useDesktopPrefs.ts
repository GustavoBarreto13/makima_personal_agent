// Preferências guardadas neste computador pelo programa do Windows: ler, mudar e desfazer.

import { useEffect, useState } from 'react'
import { toast } from '../design/headless/toast'
import { desktopPrefs, setDesktopPref, type DesktopPrefKey, type DesktopPrefs } from './desktop'

/** Avisa a tela aberta que uma preferência do computador mudou. */
export const PREFS_CHANGED = 'makima:desktop-prefs'

export function useDesktopPrefs() {
  const [prefs, setPrefs] = useState<DesktopPrefs | null>(null)
  useEffect(() => {
    let active = true
    // Se o programa não responder, a seção só não aparece
    desktopPrefs().then((p) => { if (active) setPrefs(p) }, () => {})
    return () => { active = false }
  }, [])

  /** Grava no computador e só então muda a tela. `undoTo` = valor para onde o Desfazer volta. */
  async function save<K extends DesktopPrefKey>(key: K, value: DesktopPrefs[K], message: string, undoTo?: DesktopPrefs[K]) {
    try {
      await setDesktopPref(key, value)
      setPrefs((p) => p && { ...p, [key]: value })
      window.dispatchEvent(new Event(PREFS_CHANGED))
      toast(message, { tone: 'success', undo: undoTo === undefined ? undefined : () => void save(key, undoTo, 'Desfeito.') })
    } catch (e) {
      toast(e === 'atalho-em-uso' ? 'Outro programa já usa esse atalho. O anterior continua valendo.' : 'Não deu para guardar. Tente de novo.', { tone: 'error' })
    }
  }
  return { prefs, save }
}
