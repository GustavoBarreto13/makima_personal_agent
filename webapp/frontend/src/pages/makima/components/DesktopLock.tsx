// Preferências do bloqueio do Makima Desktop (spec 093). Só aparece dentro do programa do Windows: no
// navegador e no Android este componente não mostra nada (o Android tem o próprio bloqueio).

import { useEffect, useState } from 'react'
import { Button, Select, SettingRow, Toggle, toast } from '../../../design'
import { desktopPrefs, lockDesktop, setDesktopPref, type DesktopPrefs } from '../../../native/desktop'

type Key = Exclude<keyof DesktopPrefs, 'hello'>

export function DesktopLock() {
  const [prefs, setPrefs] = useState<DesktopPrefs | null>(null)
  useEffect(() => {
    let active = true
    // Se o programa não responder, a seção só não aparece
    desktopPrefs().then((p) => { if (active) setPrefs(p) }, () => {})
    return () => { active = false }
  }, [])
  if (!prefs) return null

  /** Grava no computador e só então muda a tela. `undoTo` = valor para onde o Desfazer volta. */
  async function save<K extends Key>(key: K, value: DesktopPrefs[K], message: string, undoTo?: DesktopPrefs[K]) {
    try {
      await setDesktopPref(key, value)
      setPrefs((p) => p && { ...p, [key]: value })
      toast(message, { tone: 'success', undo: undoTo === undefined ? undefined : () => void save(key, undoTo, 'Desfeito.') })
    } catch {
      toast('Não deu para guardar. Tente de novo.', { tone: 'error' })
    }
  }

  const how = prefs.hello
    ? 'Para abrir de novo, use o PIN, a digital ou o rosto do Windows.'
    : 'Este computador não tem Windows Hello. A confirmação será pelo navegador, que protege menos se o Google já estiver aberto nele.'
  return (
    <>
      <h3 className="mk-label">Bloqueio neste computador</h3>
      <SettingRow title="Pedir identificação" help={`Ao abrir a Makima e quando o computador suspender. ${how}`}>
        <Toggle label="Pedir identificação" checked={prefs.lock_enabled}
          onChange={(on) => void save('lock_enabled', on, on ? 'Bloqueio ligado.' : 'Bloqueio desligado.', !on)} />
      </SettingRow>
      {prefs.lock_enabled && <>
        <SettingRow title="Depois de um tempo parado">
          <Select aria-label="Depois de um tempo parado" value={prefs.lock_idle_minutes}
            onChange={(e) => void save('lock_idle_minutes', Number(e.target.value), 'Tempo alterado.', prefs.lock_idle_minutes)}>
            <option value={5}>5 minutos</option>
            <option value={15}>15 minutos</option>
            <option value={30}>30 minutos</option>
            <option value={0}>Nunca</option>
          </Select>
        </SettingRow>
        <SettingRow title="Também ao minimizar">
          <Toggle label="Também ao minimizar" checked={prefs.lock_on_minimize}
            onChange={(on) => void save('lock_on_minimize', on, on ? 'Vai bloquear ao minimizar.' : 'Não bloqueia mais ao minimizar.', !on)} />
        </SettingRow>
        <Button onClick={() => void lockDesktop().catch(() => toast('Não deu para bloquear. Tente de novo.', { tone: 'error' }))}>
          Bloquear agora
        </Button>
      </>}
    </>
  )
}
