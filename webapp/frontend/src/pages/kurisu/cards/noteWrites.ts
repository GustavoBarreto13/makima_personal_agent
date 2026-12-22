import { ApiError } from '../../../lib/api'
import { cardsApi, type NewNote, type Note, type NoteChanges } from './api/cardsApi'
import { isFinal, undoRevisions } from './undo'

/** O que a pessoa quer ver salvo. `deck_id` 0 mantém os cards nos baralhos em que estão. */
export type Target = Pick<NewNote, 'notetype_id' | 'deck_id' | 'fields' | 'tags'>
type Request = { create: NewNote } | { id: number; update: NoteChanges }
/** Pedidos deste salvamento que ainda não terminou, em ordem. Vão junto do rascunho, para repetir iguais. */
export type Pending = readonly Request[]
type Content = { fields: Record<string, string>; tags: string[]; deck_id?: number }

const content = ({ fields, tags, cards }: Note): Content =>
  ({ fields, tags, deck_id: new Set(cards.map(c => c.deck_id)).size === 1 ? cards[0].deck_id : undefined })
// O servidor troca espaços por _ e tira etiquetas repetidas.
const tagKey = (tags: string[]) => [...new Set(tags.map(tag => tag.trim().replace(/\s+/g, '_')).filter(Boolean))].join('\n')

/** O que falta gravar para `from` ficar como `to`. */
function difference(from: Content, to: Content) {
  const names = Object.keys(to.fields).filter(name => to.fields[name] !== (from.fields[name] ?? ''))
  const changes: Partial<Content> = {}
  if (names.length) changes.fields = Object.fromEntries(names.map(name => [name, to.fields[name]]))
  if (tagKey(to.tags) !== tagKey(from.tags)) changes.tags = to.tags
  if (to.deck_id && to.deck_id !== from.deck_id) changes.deck_id = to.deck_id
  return Object.keys(changes).length ? changes : undefined
}

/**
 * Cria ou edita (quando há `original`) sem gravar em dobro nem passar por cima de outro aparelho.
 * Pedidos que ficaram sem resposta são repetidos idênticos; o que a pessoa mudou depois entra como edição.
 * `track` recebe os pedidos em aberto antes de cada envio: recarregar a página no meio não perde o identificador.
 */
export async function saveNote(target: Target, original: Note | undefined, pending: Pending, track: (pending: Pending) => void) {
  let open = pending
  let revisions: number[] = []
  const notices = new Set<string>() // o que o servidor avisou ao gravar
  const keep = (next: Pending) => { open = next; track(next) }
  async function send(request: Request) {
    if (!open.includes(request)) keep([...open, request])
    try {
      const reply = 'create' in request ? await cardsApi.createNote(request.create) : await cardsApi.updateNote(request.id, request.update)
      if ('avisos' in reply) reply.avisos?.forEach(text => notices.add(text))
      if (reply.revision_id) revisions.push(reply.revision_id)
      return reply.note
    } catch (err) {
      // Recusado: este pedido não gravou nada e não precisa ser repetido.
      if (isFinal(err)) keep(open.filter(r => r !== request))
      throw err
    }
  }
  const startOver = () => { keep([]); revisions = []; notices.clear() }

  let note = original
  let known = original && content(original) // o que o servidor deve ter, segundo este aparelho
  for (const request of pending) {
    let reply: Note | null
    try { reply = await send(request) } catch (err) {
      if (isFinal(err)) continue // o pedido novo, logo abaixo, mostra o motivo se ele ainda valer
      throw err
    }
    if (!reply) {
      startOver()
      if (original) throw new ApiError('Esta nota foi apagada em outro lugar.', 404)
      note = undefined // criada antes e já apagada: esta é outra nota
      break
    }
    note = reply
    if ('create' in request) known = request.create
    else known = { ...known!, ...request.update, fields: { ...known!.fields, ...request.update.fields } }
  }
  // Nada mudou desde que a nota foi aberta: vale o que está na tela.
  if (original && note?.version === original.version) known = content(original)

  if (note && note.notetype_id !== target.notetype_id) {
    // O tipo não muda em uma nota existente: desfaz a criação antiga. Se ela já mudou em outro lugar, fica como está.
    try { await undoRevisions(revisions) } catch (err) { if (!isFinal(err)) throw err }
    startOver()
    note = undefined
  }
  if (note && known) {
    const changes = difference(known, target)
    if (!changes) return { note, revisions, notices: [...notices] }
    if (!difference(known, content(note))) {
      const saved = await send({ id: note.id, update: { ...changes, base_version: note.version, client_op_id: crypto.randomUUID() } })
      return { note: saved ?? note, revisions, notices: [...notices] }
    }
    // Outro aparelho mexeu na nota depois do pedido sem resposta.
    startOver()
    if (original) throw new ApiError('A nota mudou em outro lugar.', 409)
  }
  const created = await send({ create: { ...target, client_op_id: crypto.randomUUID() } })
  return { note: created!, revisions, notices: [...notices] }
}
