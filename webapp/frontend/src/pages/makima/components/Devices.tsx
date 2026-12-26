// Preferências > Aparelhos conectados (spec 093, história 12): nome, último uso e desconectar.

import { useEffect, useState } from 'react'
import { Button, ErrorState, LoadingState, SettingRow, confirm, toast } from '../../../design'
import { devicesApi, lastUse, type Device } from '../../../handoff/devicesApi'

const PLATFORM = { android: 'Celular', windows: 'Computador' }

export function Devices() {
  const [devices, setDevices] = useState<Device[] | null>()
  const load = () => { setDevices(undefined); devicesApi.list().then(setDevices, () => setDevices(null)) }
  useEffect(load, [])

  const disconnect = async (d: Device) => {
    const ok = await confirm({ title: `Desconectar ${d.name}?`, body: 'Ele volta para a tela de login em até 1 minuto. Não dá para desfazer: para usar de novo, é preciso entrar com o Google nele.', confirmLabel: 'Desconectar', danger: true })
    if (!ok) return
    try {
      await devicesApi.disconnect(d.id)
      setDevices((cur) => cur?.filter((x) => x.id !== d.id))
      toast(`${d.name} foi desconectado.`)
    } catch { toast('Não deu para desconectar agora.', { tone: 'error' }) }
  }
  return (
    <>
      <h3 className="mk-label">Aparelhos conectados</h3>
      {devices === undefined && <LoadingState variant="row" count={2} />}
      {devices === null && <ErrorState onRetry={load} />}
      {devices?.length === 0 && <p>Nenhum app conectado. Os navegadores não aparecem aqui.</p>}
      {devices?.map((d) => (
        <SettingRow key={d.id} title={d.name} help={d.current ? 'Este aparelho' : `${PLATFORM[d.platform] ?? 'Aparelho'} · último uso ${lastUse(d.last_used_at)}`}>
          {!d.current && <Button size="sm" variant="ghost" aria-label={`Desconectar ${d.name}`} onClick={() => void disconnect(d)}>Desconectar</Button>}
        </SettingRow>
      ))}
    </>
  )
}
