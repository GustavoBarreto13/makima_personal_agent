// "O que pode sair do aparelho" em Preferências (spec 099): cada autorização dada na hora do uso pode ser retirada aqui.

import { useEffect, useState } from 'react'
import { SettingRow, Toggle, toast } from '../design'
import { voiceMode, type VoiceMode } from '../native/voice'
import { hasConsent, setConsent, type Consent } from './consent'

const LIST: { id: Consent; title: string; help: string }[] = [
  { id: 'chat-photos', title: 'Fotos no Chat', help: 'As fotos vão para a IA que responde o Chat.' },
  { id: 'meal-photo', title: 'Ler foto de refeição', help: 'A foto vai para o Gemini só quando você toca em Ler a foto.' },
  { id: 'cloud-voice', title: 'Voz do Google', help: 'Sua fala vai para o Google quando o português não está no aparelho.' },
]

export function Permissions() {
  const [, redraw] = useState(0)
  const [voice, setVoice] = useState<VoiceMode>('none')
  useEffect(() => { void voiceMode().then(setVoice) }, [])
  const set = (id: Consent, on: boolean) => { setConsent(id, on); redraw((n) => n + 1) }
  return (
    <>
      <h3 className="mk-label">O que pode sair do aparelho</h3>
      {LIST.filter((c) => c.id !== 'cloud-voice' || voice === 'cloud' || voice === 'download').map((c) => (
        <SettingRow key={c.id} title={c.title} help={c.help}>
          <Toggle label={c.title} checked={hasConsent(c.id)} onChange={(on) => { set(c.id, on); toast(on ? 'Autorizado' : 'Autorização retirada', { undo: () => set(c.id, !on) }) }} />
        </SettingRow>
      ))}
    </>
  )
}
