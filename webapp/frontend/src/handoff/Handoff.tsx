// Continuar em outro aparelho (spec 093, história 12): enviar a tela atual e perguntar "Continuar aqui?" no destino.
//
// Só o app do celular e o programa do Windows recebem. O navegador envia, mas não tem identidade para receber.
// Nada abre sozinho: a pessoa aceita ou recusa, e a pergunta espera se ela estiver escrevendo.

import { useEffect, useMemo, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { Button, ErrorState, LoadingState, Modal, SettingRow, toast, useCommandProvider } from '../design'
import { agentById, agentFromPath } from './screenName'
import { readJSON, writeJSON } from '../design/core/ports'
import { webStorage } from '../design/headless/web'
import { isNativeApp } from '../native/nativeAuth'
import { windowName } from '../native/desktop'
import { desktopRoute } from '../native/DesktopGo'
import { typingNow } from '../native/DesktopKeys'
import { friendly } from '../quick/actions'
import { devicesApi, lastUse, type Device, type Incoming } from './devicesApi'

const EVERY_MS = 60_000
/** Envios deste aparelho que ainda esperam resposta, para avisar uma vez quando ela chegar. */
const WAITING = 'handoff:waiting'
const waitingIds = () => readJSON<{ ids: string[] }>(webStorage, WAITING, { ids: [] }).ids
const keepWaiting = (ids: string[]) => writeJSON(webStorage, WAITING, { ids: ids.slice(-10) })
const failed = (e: unknown) => toast(friendly(e, 'Não deu certo agora. Tente de novo.'), { tone: 'error' })

/** Avisa o que aconteceu com os envios que esperavam resposta. */
async function check(): Promise<Incoming[]> {
  const { incoming, sent } = await devicesApi.handoffs()
  const waiting = waitingIds()
  const answered = sent.filter((s) => waiting.includes(s.id) && s.status !== 'pending')
  for (const s of answered) {
    if (s.status === 'accepted') toast(`${s.to_name} abriu a tela.`)
    if (s.status === 'refused' || s.status === 'expired') toast(`${s.to_name} não abriu a tela. Tudo continua aqui.`)
  }
  if (answered.length) keepWaiting(waiting.filter((id) => !answered.some((s) => s.id === id)))
  return incoming
}

export function Handoff() {
  const navigate = useNavigate()
  const { pathname, search, hash } = useLocation()
  const here = pathname + search + hash
  const [incoming, setIncoming] = useState<Incoming | null>(null)
  const [sending, setSending] = useState(false)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (!isNativeApp() && windowName() !== 'main') return
    let live = true
    const look = () => {
      if (document.visibilityState === 'hidden') return
      check().then((list) => { if (live && !typingNow()) setIncoming((cur) => list.find((i) => i.id === cur?.id) ?? list[0] ?? null) }, () => { /* sem internet: tenta no próximo minuto */ })
    }
    look()
    const timer = setInterval(look, EVERY_MS)
    window.addEventListener('focus', look)
    document.addEventListener('visibilitychange', look)
    return () => { live = false; clearInterval(timer); window.removeEventListener('focus', look); document.removeEventListener('visibilitychange', look) }
  }, [])

  useCommandProvider(useMemo(() => ({ id: 'handoff', commands: [{
    id: 'handoff.send', label: 'Continuar em outro aparelho', icon: 'phone', keywords: 'enviar tela celular computador android windows', run: () => setSending(true),
  }] }), []))

  const accept = async (item: Incoming) => {
    const to = desktopRoute(item.path)
    setBusy(true)
    try {
      await devicesApi.answer(item.id, 'accept')
      setIncoming(null)
      if (!to) return
      navigate(to)
      if (to !== here) toast('Continuando daqui', { undo: () => navigate(here) })
    } catch (e) { setIncoming(null); failed(e) } finally { setBusy(false) }
  }
  const refuse = async (item: Incoming) => {
    setBusy(true)
    try {
      await devicesApi.answer(item.id, 'refuse')
      setIncoming(null)
      toast('Recusado. Nada mudou.', { undo: () => void devicesApi.answer(item.id, 'reopen').then(() => setIncoming(item), failed) })
    } catch (e) { setIncoming(null); failed(e) } finally { setBusy(false) }
  }

  if (sending) return <SendModal path={here} onClose={() => setSending(false)} />
  if (!incoming) return null
  return (
    // Fechar sem escolher não responde: a pergunta volta no próximo minuto em que a tela for conferida.
    <Modal title="Continuar aqui?" size="sm" onClose={() => setIncoming(null)}
      footer={<><Button variant="ghost" disabled={busy} onClick={() => void refuse(incoming)}>Recusar</Button><Button variant="primary" disabled={busy} onClick={() => void accept(incoming)}>Abrir aqui</Button></>}>
      <p>{incoming.title || 'Uma tela da Makima'}, enviada de {incoming.from_name || 'outro aparelho'}.</p>
    </Modal>
  )
}

/** Escolhe para qual aparelho vai a tela aberta. */
function SendModal({ path, onClose }: { path: string; onClose: () => void }) {
  const [devices, setDevices] = useState<Device[] | null>()
  const [busy, setBusy] = useState(false)
  const load = () => { setDevices(undefined); devicesApi.list().then((all) => setDevices(all.filter((d) => !d.current)), () => setDevices(null)) }
  useEffect(load, [])
  const title = document.title && document.title !== 'Makima' ? document.title : agentById(agentFromPath(path))

  const send = async (d: Device) => {
    setBusy(true)
    try {
      const { id } = await devicesApi.send(d.id, path, title.slice(0, 120))
      keepWaiting([...waitingIds(), id])
      onClose()
      toast(`Enviado. ${d.name} pergunta ao abrir a Makima, até amanhã.`, {
        undo: () => void devicesApi.answer(id, 'cancel').then(() => {
          keepWaiting(waitingIds().filter((x) => x !== id))
          toast('Envio cancelado')
        }, failed),
      })
    } catch (e) { failed(e); setBusy(false) }
  }
  return (
    <Modal title="Continuar em outro aparelho" size="sm" onClose={onClose}>
      {devices === undefined && <LoadingState variant="row" count={2} />}
      {devices === null && <ErrorState onRetry={load} />}
      {devices?.length === 0 && <p>Nenhum outro aparelho está conectado. Entre na Makima pelo app do celular ou pelo programa do Windows.</p>}
      {devices?.map((d) => (
        <SettingRow key={d.id} title={d.name} help={`Último uso ${lastUse(d.last_used_at)}`}>
          <Button size="sm" icon="send" aria-label={`Enviar para ${d.name}`} disabled={busy} onClick={() => void send(d)}>Enviar</Button>
        </SettingRow>
      ))}
    </Modal>
  )
}
