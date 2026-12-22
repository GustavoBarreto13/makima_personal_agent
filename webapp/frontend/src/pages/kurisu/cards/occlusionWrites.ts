import { ApiError } from '../../../lib/api'
import { cardsApi, type NewOcclusion, type Note, type NoteChanges } from './api/cardsApi'
import { fromHtml, toHtml } from './core/editor'
import { adopt, numbered, sameMasks, sameShapes, wire, type Drawn } from './core/occlusion'
import type { OcclusionForm } from './occlusionDrafts'
import { isFinal } from './undo'

/** Um envio: o corpo exato (repetido igual se a rede cair), as máscaras que foram e o que a tela mostrava. */
interface Request { body: { create: NewOcclusion } | { id: number; update: NoteChanges }; keys: string[]; form: OcclusionForm }
export type OcclusionPending = readonly Request[]

export const MIXED = 0 // cards da nota em mais de um baralho
/** O que o servidor tem, no formato da tela. */
export function formOf(note: Note): OcclusionForm {
  const { mode, image, masks, field, image_field } = note.occlusion!
  const decks = new Set(note.cards.map(c => c.deck_id))
  return { deckId: decks.size === 1 ? note.cards[0].deck_id : MIXED, tags: note.tags, drawing: { mode, image, masks: numbered(masks) },
    fields: Object.fromEntries(Object.entries(note.fields).filter(([name]) => name !== field && name !== image_field).map(([name, html]) => [name, fromHtml(html)])) }
}
// O servidor troca espaços por _ e tira etiquetas repetidas.
const tagKey = (tags: string[]) => [...new Set(tags.map(tag => tag.trim().replace(/\s+/g, '_')).filter(Boolean))].join('\n')

/** O que falta gravar para `known` ficar como `form`. */
function difference(known: OcclusionForm, form: OcclusionForm, masks: Drawn[], sent: ReturnType<typeof wire>) {
  const changes: Partial<NoteChanges> = {}
  const names = Object.keys(form.fields).filter(name => (form.fields[name] ?? '') !== (known.fields[name] ?? ''))
  if (names.length) changes.fields = Object.fromEntries(names.map(name => [name, toHtml(form.fields[name])]))
  if (tagKey(form.tags) !== tagKey(known.tags)) changes.tags = form.tags
  if (form.deckId && form.deckId !== known.deckId) changes.deck_id = form.deckId
  const { mode, image } = form.drawing
  const newImage = image && image !== known.drawing.image ? { image } : {}
  if (mode !== known.drawing.mode || 'image' in newImage || !sameMasks(masks, known.drawing.masks)) changes.occlusion = { mode, ...newImage, masks: sent.masks }
  return Object.keys(changes).length ? changes : undefined
}
/** A resposta é mesmo o que este aparelho enviou? Em uma repetição, a nota vem como está agora. */
function matches(sent: OcclusionForm, now: OcclusionForm) {
  return tagKey(sent.tags) === tagKey(now.tags) && (!sent.deckId || sent.deckId === now.deckId) &&
    Object.keys(sent.fields).every(name => sent.fields[name] === (now.fields[name] ?? '')) &&
    sent.drawing.mode === now.drawing.mode && sent.drawing.image === now.drawing.image && sameShapes(sent.drawing.masks, now.drawing.masks)
}

/**
 * Cria ou edita (quando há `original`, com `saved` sendo o que ele tem) sem gravar em dobro nem passar por cima de
 * outro aparelho. `track` recebe os pedidos em aberto antes de cada envio, para repetir iguais.
 */
export async function saveOcclusion(form: OcclusionForm, original: Note | undefined, saved: OcclusionForm, pending: OcclusionPending, track: (pending: OcclusionPending) => void) {
  let open = pending
  let revisions: number[] = []
  const notices = new Set<string>()
  let note = original
  let known = saved
  let masks = form.drawing.masks
  const keep = (next: OcclusionPending) => { open = next; track(next) }
  async function send(request: Request) {
    if (!open.includes(request)) keep([...open, request])
    const { body, keys } = request
    try {
      const reply = 'create' in body ? await cardsApi.createNote(body.create) : await cardsApi.updateNote(body.id, body.update)
      if ('avisos' in reply) reply.avisos?.forEach(text => notices.add(text))
      if (reply.revision_id) revisions.push(reply.revision_id)
      const list = reply.note?.occlusion?.masks
      if (list) masks = adopt(masks, keys, list)
      if (list) known = { ...request.form, drawing: { ...request.form.drawing, masks: adopt(request.form.drawing.masks, keys, list) } }
      return reply.note
    } catch (err) {
      if (isFinal(err)) keep(open.filter(r => r !== request)) // recusado: não gravou nada
      throw err
    }
  }

  for (const request of pending) {
    const drawn = masks
    let reply: Note | null
    try { reply = await send(request) } catch (err) {
      if (isFinal(err)) continue // o pedido novo, logo abaixo, mostra o motivo se ele ainda valer
      throw err
    }
    if (reply && (matches(request.form, formOf(reply)))) { note = reply; continue }
    // A nota foi apagada ou mudou em outro aparelho depois do pedido sem resposta.
    keep([])
    if (original) throw reply ? new ApiError('A nota mudou em outro lugar.', 409) : new ApiError('Esta nota foi apagada em outro lugar.', 404)
    revisions = []
    masks = drawn
    note = undefined
    break
  }
  for (let more = true; more;) {
    const sent = wire(masks, !note)
    more = sent.held
    const inside = new Set(sent.keys)
    const now = { ...form, drawing: { ...form.drawing, masks: masks.filter(m => inside.has(m.key)) } }
    const id = crypto.randomUUID()
    if (!note) {
      const { mode, image } = form.drawing
      note = (await send({ keys: sent.keys, form: now, body: { create: { deck_id: form.deckId, tags: form.tags, client_op_id: id,
        fields: Object.fromEntries(Object.entries(form.fields).map(([name, text]) => [name, toHtml(text)])), occlusion: { mode, image: image!, masks: sent.masks } } } }))!
      continue
    }
    const changes = difference(known, form, masks, sent)
    if (!changes) break
    note = await send({ keys: sent.keys, form: now, body: { id: note.id, update: { ...changes, base_version: note.version, client_op_id: id } } }) ?? note
  }
  return { note: note!, revisions, notices: [...notices] }
}
