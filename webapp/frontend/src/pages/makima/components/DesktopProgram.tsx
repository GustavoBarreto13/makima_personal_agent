// Preferências do programa do Windows (spec 093): início, bandeja, Registrar rápido e avisos. Valem só neste computador.
// No navegador, no Android e em versões antigas do programa, este componente não mostra nada.

import { Button, Select, SettingRow, Toggle } from '../../../design'
import { ACTIVE_AGENTS } from '../../../design/core/agents'
import type { DesktopPrefs } from '../../../native/desktop'
import { openRoutines } from '../../../routines/Routines'
import { useDesktopFeature } from '../../../native/DesktopKeys'
import { useDesktopPrefs } from '../../../native/useDesktopPrefs'

export function DesktopProgram() {
  const { prefs, save } = useDesktopPrefs()
  const ready = useDesktopFeature('tray')
  const voice = useDesktopFeature('voice')
  const routines = useDesktopFeature('routines')
  if (!prefs || !ready) return null
  return (
    <>
      <h3 className="mk-label">Programa neste computador</h3>
      <SettingRow title="Abrir com o Windows">
        <Toggle label="Abrir com o Windows" checked={prefs.start_with_windows}
          onChange={(on) => void save('start_with_windows', on, on ? 'Vai abrir com o Windows.' : 'Não abre mais com o Windows.', !on)} />
      </SettingRow>
      {prefs.start_with_windows && (
        <SettingRow title="Começar recolhida" help="Fica só o ícone ao lado do relógio.">
          <Toggle label="Começar recolhida" checked={prefs.start_minimized}
            onChange={(on) => void save('start_minimized', on, on ? 'Vai começar recolhida.' : 'Vai começar com a janela aberta.', !on)} />
        </SettingRow>
      )}
      <SettingRow title="Ao fechar a janela" help="Recolhida, fica só o ícone ao lado do relógio.">
        <Select aria-label="Ao fechar a janela" value={prefs.close_action}
          onChange={(e) => void save('close_action', e.target.value as DesktopPrefs['close_action'], 'Escolha guardada.', prefs.close_action)}>
          <option value="ask">Perguntar</option>
          <option value="tray">Recolher</option>
          <option value="quit">Encerrar</option>
        </Select>
      </SettingRow>
      <SettingRow title="Ao abrir o programa, mostrar">
        <Select aria-label="Ao abrir o programa, mostrar" value={prefs.open_at} onChange={(e) => void save('open_at', e.target.value, 'Escolha guardada.', prefs.open_at)}>
          <option value="/">Minha página inicial</option>
          <option value="/avisos">Avisos</option>
          {ACTIVE_AGENTS.map((a) => <option key={a.id} value={a.route}>{a.name}</option>)}
        </Select>
      </SettingRow>
      <SettingRow title="Atalho do Registrar rápido" help="Abre um campo por cima de qualquer programa. Esc fecha.">
        <Select aria-label="Atalho do Registrar rápido" value={prefs.quick_shortcut}
          onChange={(e) => void save('quick_shortcut', e.target.value, e.target.value ? 'Atalho ligado.' : 'Atalho desligado.', prefs.quick_shortcut)}>
          {prefs.shortcuts.map((s) => <option key={s} value={s}>{s ? s.replace('Space', 'Espaço').replaceAll('+', ' + ') : 'Desligado'}</option>)}
        </Select>
      </SettingRow>
      <SettingRow title="Avisos no Windows" help="Usa os canais escolhidos em Avisos.">
        <Toggle label="Avisos no Windows" checked={prefs.notices} onChange={(on) => void save('notices', on, on ? 'Avisos ligados.' : 'Avisos desligados.', !on)} />
      </SettingRow>
      {prefs.notices && (
        <SettingRow title="Mostrar o conteúdo do aviso" help="Desligado, aparece só “Você tem um aviso”. Ligado, quem estiver por perto pode ler.">
          <Toggle label="Mostrar o conteúdo do aviso" checked={prefs.notices_text}
            onChange={(on) => void save('notices_text', on, on ? 'Vai mostrar o conteúdo.' : 'Vai esconder o conteúdo.', !on)} />
        </SettingRow>
      )}
      {routines && (
        <SettingRow title="Rotinas" help="Uma sequência de telas, foco e programas que você escolhe.">
          <Button size="sm" onClick={openRoutines}>Abrir</Button>
        </SettingRow>
      )}
      {voice && <>
        <SettingRow title="Falar com a Makima" help="Segure o microfone no Chat e fale. O Windows transcreve pelo serviço da Microsoft: não use para assuntos de saúde.">
          <Toggle label="Falar com a Makima" checked={!!prefs.voice}
            onChange={(on) => void save('voice', on, on ? 'O microfone aparece no Chat.' : 'Voz desligada.', !on)} />
        </SettingRow>
        <SettingRow title="Personagem na tela" help="Clique nela para conversar. Some em tela cheia, em apresentação e no bloqueio.">
          <Toggle label="Personagem na tela" checked={!!prefs.character}
            onChange={(on) => void save('character', on, on ? 'A personagem está na tela.' : 'Personagem escondida.', !on)} />
        </SettingRow>
      </>}
    </>
  )
}
