// Enviar a outro aparelho (specs 093 e 103): a tela aberta, um item dos Guardados, ou um texto, link ou arquivo na hora.
// O conteúdo entra nos Guardados antes de ser enviado: se o destino sumir, nada se perde.

import { useEffect, useRef, useState } from 'react'
import { Button, ErrorState, Field, LoadingState, Modal, SettingRow, Textarea, Toggle } from '../design'
import { keepFile } from '../incoming/files'
import { fromText, looksHealth, prepare, type Incoming } from '../incoming/incoming'
import { inboxApi } from '../incoming/inboxApi'
import { friendly, newId } from '../quick/actions'
import { devicesApi, lastUse, type Device } from './devicesApi'
import { failed, sent } from './waiting'
import type { SendItem } from './store'
import './handoff.css'

const ACCEPT = '.pdf,.png,.jpg,.jpeg,.gif,.webp,.avif,.txt,.md,.csv,.ofx'

/** Lista os outros aparelhos, com um botão de enviar em cada um. */
function DeviceList({ content, disabled, onSend }: { content?: boolean; disabled: boolean; onSend: (d: Device) => void }) {
  const [devices, setDevices] = useState<Device[] | null>()
  const load = () => { setDevices(undefined); devicesApi.list().then((all) => setDevices(all.filter((d) => !d.current)), () => setDevices(null)) }
  useEffect(load, [])
  return <>
    {devices === undefined && <LoadingState variant="row" count={2} />}
    {devices === null && <ErrorState onRetry={load} />}
    {devices?.length === 0 && <p>Nenhum outro aparelho está conectado. Entre na Makima pelo app do celular ou pelo programa do Windows.</p>}
    {devices?.map((d) => {
      const refuses = content && !d.accepts_items
      return (
        <SettingRow key={d.id} title={d.name} help={refuses ? 'Não recebe conteúdo. Dá para mudar em Preferências.' : `Último uso ${lastUse(d.last_used_at)}`}>
          {!refuses && <Button size="sm" icon="send" aria-label={`Enviar para ${d.name}`} disabled={disabled} onClick={() => onSend(d)}>Enviar</Button>}
        </SettingRow>
      )
    })}
  </>
}

/** Escolhe para qual aparelho vai a tela aberta. */
export function SendScreen({ path, title, onClose }: { path: string; title: string; onClose: () => void }) {
  const [busy, setBusy] = useState(false)
  const send = async (d: Device) => {
    setBusy(true)
    try {
      const { id } = await devicesApi.send(d.id, { path, title: title.slice(0, 120) })
      onClose()
      sent(id, `Enviado. ${d.name} pergunta ao abrir a Makima, até amanhã.`, 'Envio cancelado')
    } catch (e) { failed(e); setBusy(false) }
  }
  return <Modal title="Continuar em outro aparelho" size="sm" onClose={onClose}><DeviceList disabled={busy} onSend={(d) => void send(d)} /></Modal>
}

/** Envia um item dos Guardados ou, sem ele, o que a pessoa escrever ou escolher aqui. */
export function SendContent({ item, onClose }: { item?: SendItem; onClose: () => void }) {
  const [text, setText] = useState('')
  const [file, setFile] = useState<Incoming | null>(null)
  const [health, setHealth] = useState<boolean | null>(null) // `null` = a pessoa não mexeu: vale o palpite
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const picker = useRef<HTMLInputElement>(null)
  // Já guardado: tentar de novo depois de uma falha não cria outro.
  const kept = useRef<{ key: string; id: string } | null>(null)
  const isPrivate = health ?? looksHealth(file ? `${file.title} ${file.text}` : text)

  const pick = async (f?: File) => {
    if (!f) return
    setError('')
    try { setFile(await prepare(f)) } catch (e) { setError(friendly(e, 'Não consegui ler este arquivo.')) }
  }
  /** Põe o conteúdo nos Guardados e devolve o id dele. */
  const keep = async (): Promise<string> => {
    if (item) return item.id
    const what = file ?? fromText(text)
    const key = `${isPrivate} ${file ? `${file.file.name} ${file.file.size} ${file.file.lastModified}` : text}`
    if (kept.current?.key === key) return kept.current.id
    const id = newId()
    const hasFile = what.kind === 'pdf' || what.kind === 'image'
    if (hasFile) await keepFile(id, what.file, isPrivate)
    const r = await inboxApi.add(id, { kind: what.kind, title: what.title, url: what.url, body: hasFile ? undefined : what.text || undefined, source: what.source ?? '', private: isPrivate, ...(hasFile ? { has_file: true as const } : {}) })
    if (r.queued) { onClose(); throw new Error('Sem internet. Está guardado neste aparelho e vai para os Guardados quando ela voltar; aí dá para enviar.') }
    const saved = r.data.existing?.id ?? r.data.item?.id ?? id
    kept.current = { key, id: saved }
    return saved
  }
  const send = async (d: Device) => {
    setBusy(true)
    try {
      const { id } = await devicesApi.send(d.id, { inbox_id: await keep() })
      onClose()
      sent(id, `Enviado. ${d.name} pergunta ao abrir a Makima.`, 'Envio cancelado. O item continua nos Guardados.')
    } catch (e) { failed(e); setBusy(false) }
  }
  return (
    <Modal title="Enviar a outro aparelho" size="sm" onClose={onClose} dirty={!item && (!!text.trim() || !!file)}>
      <div className="ho-content">
        {item ? <p>{item.title || 'Item protegido'}</p> : <>
          {file ? <div className="ho-row"><p>{file.file.name}</p><Button size="sm" variant="ghost" disabled={busy} onClick={() => setFile(null)}>Trocar</Button></div> : <>
            <Field label="Link ou texto">{(a) => <Textarea {...a} rows={3} value={text} onChange={(e) => setText(e.target.value)} />}</Field>
            {!text.trim() && <Button size="sm" icon="files" onClick={() => picker.current?.click()}>Escolher um arquivo</Button>}
            <input ref={picker} type="file" accept={ACCEPT} hidden onChange={(e) => { void pick(e.target.files?.[0]); e.target.value = '' }} />
          </>}
          {error && <p role="alert">{error}</p>}
          {(file || text.trim()) && <SettingRow title="É assunto de saúde" help="O outro aparelho pergunta sem mostrar o nome.">
            <Toggle label="É assunto de saúde" checked={isPrivate} onChange={setHealth} />
          </SettingRow>}
        </>}
      </div>
      {(item || file || text.trim()) && <DeviceList content disabled={busy} onSend={(d) => void send(d)} />}
    </Modal>
  )
}
