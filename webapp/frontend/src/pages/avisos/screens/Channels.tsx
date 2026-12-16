// Canais: para cada tipo de aviso, além da central, onde mais ele deve chegar.
// É aqui que a central substitui os digests do WhatsApp/Discord: desligue o canal e o digest só chega aqui.

import { useCallback, useEffect, useState } from 'react'
import { ErrorState, LoadingState, Toggle, toast } from '../../../design'
import { agentOf } from '../lib'
import { avisosApi } from '../notificationsApi'
import type { Channel, KindPref, PrefsPayload } from '../types'
import { AgentMark } from '../components/AgentMark'

// Nome mostrado de cada canal extra (a Central é sempre ligada e fica à parte).
const CHANNEL_LABEL: Record<Channel, string> = { push: 'Push no app', whatsapp: 'WhatsApp', discord: 'Discord', telegram: 'Telegram' }

export function Channels() {
  const [data, setData] = useState<PrefsPayload | null>(null)
  const [error, setError] = useState(false)

  // Busca as preferências; em falha mostra o estado de erro com "Tentar de novo".
  const load = useCallback(() => {
    setError(false)
    avisosApi.prefs().then(setData).catch(() => setError(true))
  }, [])
  useEffect(load, [load])

  // Atualização otimista: a chave muda na hora; se o servidor recusar, volta ao valor anterior (pref) e avisa.
  const change = async (pref: KindPref, channel: Channel, on: boolean) => {
    const next = on ? [...pref.channels, channel] : pref.channels.filter((c) => c !== channel)
    setData((cur) => cur && { ...cur, kinds: cur.kinds.map((k) => (k.kind === pref.kind ? { ...k, channels: next, customized: true } : k)) })
    try {
      const saved = await avisosApi.setChannels(pref.kind, next)
      setData((cur) => cur && { ...cur, kinds: cur.kinds.map((k) => (k.kind === pref.kind ? { ...k, channels: saved.channels } : k)) })
    } catch {
      setData((cur) => cur && { ...cur, kinds: cur.kinds.map((k) => (k.kind === pref.kind ? pref : k)) })
      toast('Não consegui salvar esse canal.', { tone: 'error' })
    }
  }

  if (error) return <ErrorState onRetry={load} />
  if (!data) return <LoadingState variant="row" count={6} />

  return (
    <div className="av-channels">
      <p className="av-lede">
        Tudo o que os agentes enviam fica guardado na central, sempre. Aqui você escolhe onde mais cada tipo de aviso deve chegar.
        Para parar de receber o digest no WhatsApp ou no Discord, desligue o canal: ele continua aqui, pronto para ler.
      </p>
      <ul className="av-kinds">
        {data.kinds.map((k) => (
          <li key={k.kind} className="av-kind">
            <AgentMark agent={k.agent} size={36} />
            <div className="av-kind-txt">
              <b>{k.label}</b>
              <span>{k.description}</span>
              <span className="ds-mono">{agentOf(k.agent)?.name ?? k.agent}{k.long ? ' · texto longo' : ' · aviso curto'}</span>
            </div>
            <div className="av-kind-ch" role="group" aria-label={`Canais de ${k.label}`}>
              <span className="av-ch av-ch-fixed"><span>Central</span><Toggle label="Central (sempre ligada)" checked onChange={() => { /* fixo */ }} /></span>
              {data.channels.map((c) => (
                <span key={c} className="av-ch">
                  <span>{CHANNEL_LABEL[c]}</span>
                  <Toggle label={`${CHANNEL_LABEL[c]} para ${k.label}`} checked={k.channels.includes(c)} onChange={(on) => void change(k, c, on)} />
                </span>
              ))}
            </div>
          </li>
        ))}
      </ul>
    </div>
  )
}
