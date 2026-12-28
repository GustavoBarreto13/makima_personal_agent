// Continuar em outro aparelho (specs 093 e 103): enviar uma tela ou um conteúdo e perguntar no destino.
//
// Só o app do celular e o programa do Windows recebem. O navegador envia, mas não tem identidade para receber.
// Nada abre sozinho: a pessoa escolhe, e a pergunta espera se ela estiver escrevendo.

import { useEffect, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { Button, Modal, toast, useCommandProvider, type CommandProvider } from '../design'
import { openInbox } from '../incoming/store'
import { isNativeApp } from '../native/nativeAuth'
import { windowName } from '../native/desktop'
import { desktopRoute } from '../native/DesktopGo'
import { typingNow } from '../native/DesktopKeys'
import { HANDOFF_PUSH } from '../native/push'
import { agentById, agentFromPath } from './screenName'
import { devicesApi, type Incoming } from './devicesApi'
import { SendContent, SendScreen } from './SendContent'
import { openSend, useSend } from './store'
import { check, failed } from './waiting'

const EVERY_MS = 60_000

const COMMANDS: CommandProvider = { id: 'handoff', commands: [
  { id: 'handoff.send', label: 'Continuar em outro aparelho', icon: 'phone', keywords: 'enviar tela celular computador android windows', run: () => openSend('screen') },
  { id: 'handoff.content', label: 'Enviar link, texto ou arquivo a outro aparelho', icon: 'send', keywords: 'mandar celular computador compartilhar pdf foto', run: () => openSend('content') },
] }

export function Handoff() {
  const navigate = useNavigate()
  const { pathname, search, hash } = useLocation()
  const here = pathname + search + hash
  const [incoming, setIncoming] = useState<Incoming | null>(null)
  const [busy, setBusy] = useState(false)
  const sending = useSend()
  useCommandProvider(COMMANDS)

  useEffect(() => {
    if (!isNativeApp() && windowName() !== 'main') return
    let live = true
    const look = () => {
      if (document.visibilityState === 'hidden') return
      check().then(({ incoming: list, onlyActive }) => {
        if (live && !typingNow()) setIncoming((cur) => list.find((i) => i.id === cur?.id) ?? list[0] ?? null)
        // Só com a opção "avisar só no aparelho em uso" ligada: o servidor guarda apenas a hora.
        if (onlyActive) devicesApi.active().catch(() => {})
      }, () => { /* sem internet: tenta no próximo minuto */ })
    }
    look()
    const timer = setInterval(look, EVERY_MS)
    window.addEventListener('focus', look)
    window.addEventListener(HANDOFF_PUSH, look)
    document.addEventListener('visibilitychange', look)
    return () => {
      live = false
      clearInterval(timer)
      window.removeEventListener('focus', look)
      window.removeEventListener(HANDOFF_PUSH, look)
      document.removeEventListener('visibilitychange', look)
    }
  }, [])

  const run = async (work: () => Promise<void>) => {
    setBusy(true)
    try { await work() } catch (e) { setIncoming(null); failed(e) } finally { setBusy(false) }
  }
  const accept = (item: Incoming) => run(async () => {
    const to = desktopRoute(item.path)
    await devicesApi.answer(item.id, 'accept')
    setIncoming(null)
    if (item.kind === 'item') { openInbox(item.inbox_id!, true); return }
    if (!to) return
    navigate(to)
    if (to !== here) toast('Continuando daqui', { undo: () => navigate(here) })
  })
  /** Guardar ou recusar, com volta: a pergunta aparece de novo. */
  const put = (item: Incoming, answer: 'save' | 'refuse', back: 'unsave' | 'reopen', message: string) => run(async () => {
    await devicesApi.answer(item.id, answer)
    setIncoming(null)
    toast(message, { undo: () => void devicesApi.answer(item.id, back).then(() => setIncoming(item), failed) })
  })

  if (sending === 'screen') {
    const title = document.title && document.title !== 'Makima' ? document.title : agentById(agentFromPath(here))
    return <SendScreen path={here} title={title} onClose={() => openSend(null)} />
  }
  if (sending) return <SendContent item={sending === 'content' ? undefined : sending} onClose={() => openSend(null)} />
  if (!incoming) return null

  const from = incoming.from_name || 'outro aparelho'
  const isItem = incoming.kind === 'item'
  const refuse = () => void put(incoming, 'refuse', 'reopen', isItem && !incoming.gone ? 'Recusado. O item continua nos Guardados.' : 'Recusado. Nada mudou.')
  if (incoming.gone) return (
    <Modal title="Este item foi apagado" size="sm" onClose={() => setIncoming(null)} footer={<Button variant="primary" disabled={busy} onClick={refuse}>Entendi</Button>}>
      <p>Ele foi enviado de {from} e apagado antes de você abrir.</p>
    </Modal>
  )
  return (
    // Fechar sem escolher não responde: a pergunta volta no próximo minuto em que a tela for conferida.
    <Modal title={isItem ? 'Chegou de outro aparelho' : 'Continuar aqui?'} size="sm" onClose={() => setIncoming(null)}
      footer={<>
        <Button variant="ghost" disabled={busy} onClick={refuse}>Recusar</Button>
        {isItem && <Button disabled={busy} onClick={() => void put(incoming, 'save', 'unsave', 'Está nos Guardados.')}>Guardar</Button>}
        <Button variant="primary" disabled={busy} onClick={() => void accept(incoming)}>Abrir aqui</Button>
      </>}>
      <p>{incoming.private ? 'Um item protegido' : incoming.title ? `“${incoming.title}”` : 'Uma tela da Makima'}, de {from}.</p>
    </Modal>
  )
}
