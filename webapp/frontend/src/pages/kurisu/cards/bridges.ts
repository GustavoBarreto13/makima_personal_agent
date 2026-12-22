import { cardsApi, type BridgeCall } from './api/cardsApi'
import { isFinal, offerUndo, pastAction, track } from './undo'

// O identificador do pedido fica de fora: a mesma criação, repetida, é a mesma ação.
const same = (a: BridgeCall, b: BridgeCall) => {
  const key = (call: BridgeCall) => JSON.stringify(call.do === 'note' ? { ...call, body: { ...call.body, client_op_id: '' } } : call)
  return key(a) === key(b)
}

/**
 * Cria cards a partir de uma nota do Caderno ou de uma correção do Tutor, já com o Desfazer. Chame só depois da
 * aprovação da pessoa. Se a resposta da tentativa anterior se perdeu, repete aquele pedido em vez de criar outra vez.
 */
export async function sendBridge(call: BridgeCall, done: string, already = done) {
  const kind = call.do === 'note' ? 'bridge_note' : 'bridge_tutor'
  const unsure = pastAction(a => !!a.lostBridge && same(a.lostBridge, call))
  const request = unsure?.lostBridge ?? call
  const result = await track(cardsApi.bridge(request)).catch(err => {
    if (!isFinal(err) && !unsure) offerUndo({ kind, text: 'A resposta não chegou, e a criação pode ter dado certo.', lostBridge: request })
    throw err
  })
  const { lote_id, deck_revision_id, avisos = [] } = result
  const text = [result.duplicate && !unsure ? already : done, ...avisos].join(' ')
  const action = { kind, text, bridge: { lote_id, ...(deck_revision_id && { deck_revision_id }) } } as const
  offerUndo(action, false, unsure ?? pastAction(a => a.bridge?.lote_id === lote_id))
  return action
}
