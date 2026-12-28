// Envios deste aparelho que ainda esperam resposta, para avisar uma vez quando ela chegar.

import { toast } from '../design'
import { readJSON, writeJSON } from '../design/core/ports'
import { webStorage } from '../design/headless/web'
import { friendly } from '../quick/actions'
import { devicesApi, type Incoming, type Sent } from './devicesApi'

const WAITING = 'handoff:waiting'
const waitingIds = () => readJSON<{ ids: string[] }>(webStorage, WAITING, { ids: [] }).ids
const keep = (ids: string[]) => writeJSON(webStorage, WAITING, { ids: ids.slice(-10) })

export const failed = (e: unknown) => toast(friendly(e, 'Não deu certo agora. Tente de novo.'), { tone: 'error' })

/** Uma frase sobre a resposta; `null` = não há o que contar. */
export function answerText({ kind, status, to_name: name }: Sent): string | null {
  const item = kind === 'item'
  if (status === 'accepted') return item ? `${name} abriu o que você enviou.` : `${name} abriu a tela.`
  if (status === 'saved') return `O que você enviou para ${name} está nos Guardados.`
  if (status === 'refused') return item ? `${name} não abriu. O item continua nos Guardados.` : `${name} não abriu a tela. Tudo continua aqui.`
  return status === 'expired' ? `${name} não abriu a tela. Tudo continua aqui.` : null
}

/** Conta as respostas que chegaram e devolve o que espera uma escolha aqui. */
export async function check(): Promise<{ incoming: Incoming[]; onlyActive: boolean }> {
  const { incoming, sent, only_active } = await devicesApi.handoffs()
  const ids = waitingIds()
  const answered = sent.filter((s) => ids.includes(s.id) && s.status !== 'pending')
  for (const s of answered) { const text = answerText(s); if (text) toast(text) }
  if (answered.length) keep(ids.filter((id) => !answered.some((s) => s.id === id)))
  return { incoming, onlyActive: only_active }
}

/** Envio feito: espera a resposta e oferece desfazer, que vale até o destino abrir. */
export function sent(id: string, message: string, cancelled: string): void {
  keep([...waitingIds(), id])
  toast(message, {
    undo: () => void devicesApi.answer(id, 'cancel').then(() => {
      keep(waitingIds().filter((x) => x !== id))
      toast(cancelled)
    }, failed),
  })
}
