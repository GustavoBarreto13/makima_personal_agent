// Preferências do bloqueio do Makima Desktop (spec 093). Só aparece dentro do programa do Windows: no
// navegador e no Android este componente não mostra nada (o Android tem o próprio bloqueio).

import { Button, Select, SettingRow, Toggle, toast } from '../../../design'
import { lockDesktop } from '../../../native/desktop'
import { useDesktopPrefs } from '../../../native/useDesktopPrefs'

export function DesktopLock() {
  const { prefs, save } = useDesktopPrefs()
  if (!prefs) return null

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
