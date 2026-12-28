// "Compartilhar com a Makima" (spec 099, história 1): mostra o que chegou de outro app, um por vez, por cima da tela aberta.

import { useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button, Modal, toast, useCommandProvider, type CommandProvider } from '../design'
import { Inbox } from './Inbox'
import { Review } from './Review'
import { openInbox, putBack, settle, useIncoming } from './store'

const COMMANDS: CommandProvider = { id: 'inbox', commands: [{ id: 'inbox.open', label: 'Guardados', icon: 'inbox', keywords: 'caixa de entrada depois link salvo compartilhado', run: () => openInbox() }] }

/** Camada global: o que chegou e os Guardados. */
export function Incoming() {
  const { items, inbox } = useIncoming()
  useCommandProvider(COMMANDS)
  if (items.length) return <Receive />
  return inbox ? <Inbox key={inbox.focus} focus={inbox.focus} open={inbox.open} /> : null
}

function Receive() {
  const { items } = useIncoming()
  const navigate = useNavigate()
  // Cada item ganha uma tela nova: nome e saúde não passam de um para o outro.
  const keys = useRef(new WeakMap<object, number>())
  const last = useRef(0)
  const item = items[0]
  if (!keys.current.has(item)) keys.current.set(item, ++last.current)

  const cancel = () => {
    settle(item)
    toast('Cancelado. Nada foi enviado.', { undo: () => putBack(item) })
  }
  const cancelAll = () => {
    const all = [...items]
    all.forEach(settle)
    toast('Cancelados. Nada foi enviado.', { undo: () => [...all].reverse().forEach(putBack) })
  }
  const left = items.length - 1
  return (
    <Modal title="Chegou para você" onClose={cancel}>
      <Review key={keys.current.get(item)} item={item} full go={(href) => navigate(href)} onDone={() => settle(item)} onCancel={cancel} />
      {left > 0 && <div className="in-row"><p role="status">{left === 1 ? 'Mais 1 espera depois deste.' : `Mais ${left} esperam depois deste.`}</p><Button size="sm" variant="ghost" onClick={cancelAll}>Cancelar todos</Button></div>}
    </Modal>
  )
}
