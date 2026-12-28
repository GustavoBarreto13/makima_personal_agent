// Canais: para cada tipo de aviso, além da central, onde mais ele deve chegar.
// É aqui que a central substitui os digests do WhatsApp/Discord: desligue o canal e o digest só chega aqui.

import { useCallback, useEffect, useState } from 'react'
import { Button, ErrorState, LoadingState, SettingRow, Toggle, toast } from '../../../design'
import { devicesApi } from '../../../handoff/devicesApi'
import { agentOf } from '../lib'
import { avisosApi } from '../notificationsApi'
import type { Channel, DevicePrefs, KindPref, PrefsPayload } from '../types'
import { AgentMark } from '../components/AgentMark'

// Nome mostrado de cada canal extra (a Central é sempre ligada e fica à parte).
const CHANNEL_LABEL: Record<Channel, string> = { push: 'Push no app', whatsapp: 'WhatsApp', discord: 'Discord', telegram: 'Telegram' }

const QUIET = [{ label: '1 hora', minutes: 60 }, { label: '3 horas', minutes: 180 }]

export function Channels() {
  // O que este aparelho mostra. Fica vazio no site, que não recebe push.
  const [mine, setMine] = useState<DevicePrefs | null>(null)
  useEffect(() => { avisosApi.devicePrefs().then(setMine, () => {}) }, [])
  const setHere = async (body: Parameters<typeof avisosApi.setDevicePrefs>[0], undo: typeof body, message: string) => {
    const put = (b: typeof body) => avisosApi.setDevicePrefs(b).then(setMine)
    try {
      await put(body)
      toast(message, { undo: () => void put(undo).catch(() => toast('Não deu para desfazer agora.', { tone: 'error' })) })
    } catch { toast('Não consegui salvar neste aparelho.', { tone: 'error' }) }
  }
  // "Só no aparelho em uso" vale para a conta toda (spec 103).
  const [onlyActive, setOnlyActive] = useState<boolean | null>(null)
  useEffect(() => { devicesApi.onlyActive().then(setOnlyActive, () => {}) }, [])
  const changeActive = async (on: boolean) => {
    const put = (v: boolean) => devicesApi.setOnlyActive(v).then(() => setOnlyActive(v))
    try {
      await put(on)
      toast(on ? 'Os avisos aparecem só onde você está.' : 'Os avisos aparecem em todos os aparelhos.', { undo: () => void put(!on).catch(() => toast('Não deu para desfazer agora.', { tone: 'error' })) })
    } catch { toast('Não consegui salvar agora.', { tone: 'error' }) }
  }
  const quiet = mine?.quiet_until && new Date(mine.quiet_until) > new Date() ? new Date(mine.quiet_until) : null
  // Desfazer o "ligar de novo" devolve o tempo que faltava.
  const left = quiet ? Math.max(1, Math.round((quiet.getTime() - Date.now()) / 60000)) : 0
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
      {mine && (
        <SettingRow title="Silêncio neste aparelho" help={quiet ? `Até ${quiet.toLocaleTimeString('pt-BR', { timeZone: 'America/Sao_Paulo', hour: '2-digit', minute: '2-digit' })}. Os avisos continuam chegando na central.` : 'Nenhum aviso toca por um tempo. Nada é mandado por outro canal no lugar.'}>
          {quiet ? <Button size="sm" onClick={() => void setHere({ quiet_minutes: 0 }, { quiet_minutes: left }, 'Avisos ligados de novo.')}>Ligar de novo</Button>
            : QUIET.map((q) => <Button key={q.minutes} size="sm" onClick={() => void setHere({ quiet_minutes: q.minutes }, { quiet_minutes: 0 }, `Silêncio por ${q.label}.`)}>{q.label}</Button>)}
        </SettingRow>
      )}
      {onlyActive !== null && (
        <SettingRow title="Avisar só no aparelho em uso" help="Sem resposta em 5 minutos, o aviso aparece no outro também. Lembrete com hora marcada sempre vai ao celular. A Makima guarda só a hora do último uso.">
          <Toggle label="Avisar só no aparelho em uso" checked={onlyActive} onChange={(on) => void changeActive(on)} />
        </SettingRow>
      )}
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
              {mine && k.channels.includes('push') && (
                <span className="av-ch">
                  <span>Neste aparelho</span>
                  <Toggle label={`Neste aparelho para ${k.label}`} checked={mine.kinds[k.kind] !== false}
                    onChange={(on) => void setHere({ kinds: { [k.kind]: on } }, { kinds: { [k.kind]: !on } }, on ? `${k.label} aparece neste aparelho.` : `${k.label} não aparece mais neste aparelho.`)} />
                </span>
              )}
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
