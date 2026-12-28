// Preferências > Aparelhos conectados (specs 093 e 103): nome, o que cada um recebe, último uso e desconectar.

import { useEffect, useState } from 'react'
import { Button, ErrorState, Field, Input, LoadingState, Modal, SettingRow, Toggle, confirm, toast } from '../../../design'
import { devicesApi, lastUse, type Device, type DeviceChange } from '../../../handoff/devicesApi'

const PLATFORM = { android: 'Celular', windows: 'Computador' }

export function Devices() {
  const [devices, setDevices] = useState<Device[] | null>()
  const load = () => { setDevices(undefined); devicesApi.list().then(setDevices, () => setDevices(null)) }
  useEffect(load, [])

  const [editing, setEditing] = useState<string | null>(null)
  const edited = devices?.find((d) => d.id === editing)
  const change = async (d: Device, body: DeviceChange, message: string) => {
    const put = async (b: DeviceChange) => {
      const { previous, ...now } = await devicesApi.edit(d.id, b)
      setDevices((cur) => cur?.map((x) => (x.id === d.id ? { ...x, ...now } : x)))
      return previous
    }
    try {
      const previous = await put(body)
      toast(message, { undo: () => void put(previous).catch(() => toast('Não deu para desfazer agora.', { tone: 'error' })) })
    } catch { toast('Não consegui salvar agora.', { tone: 'error' }) }
  }

  const disconnect = async (d: Device) => {
    const ok = await confirm({ title: `Desconectar ${d.name}?`, body: 'Ele volta para a tela de login em até 1 minuto, e o que esperava resposta entre ele e os outros é cancelado. Não dá para desfazer: para usar de novo, é preciso entrar com o Google nele.', confirmLabel: 'Desconectar', danger: true })
    if (!ok) return
    try {
      await devicesApi.disconnect(d.id)
      setDevices((cur) => cur?.filter((x) => x.id !== d.id))
      toast(`${d.name} foi desconectado.`)
    } catch { toast('Não deu para desconectar agora.', { tone: 'error' }) }
  }
  const release = async (d: Device) => {
    const ok = await confirm({ title: `Liberar ${d.name}?`, body: 'Por 10 minutos, ele pode criar um código novo da Makima sem o antigo. Use só se você esqueceu o código e o celular está com você. Não dá para desfazer; o prazo acaba sozinho.', confirmLabel: 'Liberar', cancelLabel: 'Cancelar' })
    if (!ok) return
    try {
      await devicesApi.unlock(d.id)
      toast('Liberado por 10 minutos. No celular, toque em “Já liberei”.')
    } catch { toast('Não deu para liberar agora.', { tone: 'error' }) }
  }
  return (
    <>
      <h3 className="mk-label">Aparelhos conectados</h3>
      {devices === undefined && <LoadingState variant="row" count={2} />}
      {devices === null && <ErrorState onRetry={load} />}
      {devices?.length === 0 && <p>Nenhum app conectado. Os navegadores não aparecem aqui.</p>}
      {devices?.map((d) => (
        <SettingRow key={d.id} title={d.name} help={d.current ? 'Este aparelho' : `${PLATFORM[d.platform] ?? 'Aparelho'} · último uso ${lastUse(d.last_used_at)}`}>
          <Button size="sm" variant="ghost" aria-label={`Ajustar ${d.name}`} onClick={() => setEditing(d.id)}>Ajustar</Button>
        </SettingRow>
      ))}
      {edited && <Edit key={edited.name} device={edited} onClose={() => setEditing(null)} onChange={(body, message) => void change(edited, body, message)}
        onRelease={() => void release(edited)} onDisconnect={() => void disconnect(edited)} />}
    </>
  )
}

/** Nome e permissões de um aparelho. Cada mudança vale na hora e tem Desfazer. */
function Edit({ device: d, onClose, onChange, onRelease, onDisconnect }: {
  device: Device; onClose: () => void; onChange: (body: DeviceChange, message: string) => void; onRelease: () => void; onDisconnect: () => void
}) {
  const [name, setName] = useState(d.name)
  const rename = () => { const next = name.trim(); if (next && next !== d.name) onChange({ name: next }, 'Nome mudado') }
  return (
    <Modal title={d.name} size="sm" onClose={() => { rename(); onClose() }}>
      <Field label="Nome">{(a) => <Input {...a} value={name} maxLength={60} onChange={(e) => setName(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') rename() }} />}</Field>
      <SettingRow title="Receber conteúdo" help="Links, textos e arquivos enviados de outro aparelho. Telas continuam chegando.">
        <Toggle label="Receber conteúdo" checked={d.accepts_items} onChange={(on) => onChange({ accepts_items: on }, on ? `${d.name} recebe conteúdo.` : `${d.name} não recebe mais conteúdo.`)} />
      </SettingRow>
      <SettingRow title="Receber avisos" help="Desligado, nenhum aviso aparece nele, nem lembrete. Tudo continua na Central.">
        <Toggle label="Receber avisos" checked={d.accepts_push} onChange={(on) => onChange({ accepts_push: on }, on ? `${d.name} recebe avisos.` : `${d.name} não recebe mais avisos.`)} />
      </SettingRow>
      {!d.current && d.platform === 'android' && <SettingRow title="Esqueci o código da Makima" help="Deixa este celular criar um código novo, por 10 minutos.">
        <Button size="sm" onClick={onRelease}>Liberar</Button>
      </SettingRow>}
      {!d.current && <SettingRow title="Desconectar" help="Ele volta para a tela de login.">
        <Button size="sm" variant="danger" onClick={onDisconnect}>Desconectar</Button>
      </SettingRow>}
    </Modal>
  )
}
