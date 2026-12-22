import { useEffect, useRef, useState } from 'react'
import { Button, Chip, Field, Icon, Modal, Select, TagInput, pluralize, toast } from '../../../design'
import { useLoad } from '../lib/useLoad'
import { cardsApi, type BrowserMode, type BulkAction, type BulkTarget, type Deck } from './api/cardsApi'
import { canUndo, each, exclusive, explainSave, isFinal, offerUndo, track, type Action } from './undo'

export type BulkKind = 'move' | 'tags' | 'flag' | 'suspend' | 'resume' | 'delete'
/** Um item escolhido: os cards dele que bateram com a busca e a nota, quando já se sabe. */
export interface Pick { note?: number; cards: number[] }
/** Itens escolhidos, pelo id no modo da lista. */
export type Picked = ReadonlyMap<number, Pick>

export const ONE_BY_ONE = 200 // bandeira e exclusão vão uma por uma ao servidor
const words: Record<BulkKind, { title: string; go: string }> = {
  move: { title: 'Mover para outro baralho', go: 'Mover' }, tags: { title: 'Etiquetas', go: 'Salvar etiquetas' },
  flag: { title: 'Bandeira', go: 'Aplicar' }, suspend: { title: 'Suspender cards', go: 'Suspender' },
  resume: { title: 'Reativar cards', go: 'Reativar' }, delete: { title: 'Apagar notas', go: 'Apagar' },
}
const cards = (n: number) => pluralize(n, 'card', 'cards')
const notes = (n: number) => pluralize(n, 'nota', 'notas')

/** Uma ação sobre tudo que está selecionado. Mostra o alcance antes de gravar. */
export function BulkModal({ kind, mode, filtered, picked, decks, onClose, onDone }: {
  kind: BulkKind; mode: BrowserMode; filtered: boolean; picked: Picked; decks: Deck[]; onClose: () => void; onDone: () => void
}) {
  // A lista recarrega por baixo depois de gravar; esta janela segue com o que foi escolhido ao abrir.
  const [chosen] = useState(picked)
  const ids = [...chosen.keys()]
  const single = kind === 'flag' || kind === 'delete'
  const owners = [...new Set([...chosen.values()].map(p => p.note))]
  const tooMany = single && (ids.length > ONE_BY_ONE || (kind === 'delete' && owners.includes(undefined)))
  const [left, setLeft] = useState(() => kind === 'delete' ? owners as number[] : ids) // o que falta, quando vai um por um
  const [deckId, setDeckId] = useState(0)
  const [add, setAdd] = useState<string[]>([])
  const [remove, setRemove] = useState<string[]>([])
  const [flag, setFlag] = useState<number>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  // A rede pode ter caído só na resposta: repetir usa o mesmo identificador, e `unsure` já deixa o Desfazer pronto.
  const last = useRef<{ key: string; id: string; unsure?: Action }>(undefined)
  // O que as tentativas um por um já fizeram: tudo cabe em um só Desfazer.
  const past = useRef<{ flag?: number; action?: Action; before: Map<number, number>; sure: Set<number>; deleted: Map<number, number>; lost: Set<number> }>(undefined)
  const alive = useRef(false)
  useEffect(() => { alive.current = true; return () => { alive.current = false } }, [])

  const target: BulkTarget = { card_ids: [...chosen.values()].flatMap(p => p.cards) }
  const { state } = useLoad(() => tooMany ? Promise.resolve(undefined) : cardsApi.bulkReach(kind === 'delete' ? { note_ids: owners as number[] } : target), [])
  const reach = state.status === 'ok' ? state.data : undefined
  const total = reach?.cards ?? target.card_ids!.length

  function fail(text: string) {
    if (alive.current) setError(text)
    else toast(text)
  }
  async function whole(action: BulkAction, done: string, undoKind: Action['kind']) {
    const body = { ...target, ...action, approved: true }
    const key = JSON.stringify(body)
    let op = last.current
    // Já desfeita, a tentativa anterior acabou: a próxima é um pedido novo.
    if (op?.key !== key || (op.unsure && !canUndo(op.unsure))) op = last.current = { key, id: crypto.randomUUID() }
    const request = { ...body, client_op_id: op.id }
    const { revision_id, avisos = [] } = await track(cardsApi.bulk(request)).catch(err => {
      if (!isFinal(err) && !op.unsure) {
        op.unsure = { kind: undoKind, text: 'A resposta não chegou, e a mudança pode ter sido feita.', lostBulk: request }
        offerUndo(op.unsure, true)
      }
      throw err
    })
    if (revision_id) offerUndo({ kind: undoKind, text: [done, ...avisos].join(' '), bulk: revision_id }, false, op.unsure)
    else toast(['Já estava assim. Nada mudou.', ...avisos].join(' '))
    return true
  }
  /** Um por um: o que deu certo já ganha Desfazer, e o que falhou fica para a próxima tentativa. */
  async function oneByOne() {
    // Outra bandeira ou uma tentativa já desfeita começam uma ação nova.
    if (!past.current || past.current.flag !== flag || (past.current.action && !canUndo(past.current.action))) past.current = { flag, before: new Map(), sure: new Set(), deleted: new Map(), lost: new Set() }
    const { before, sure, deleted, lost, action: earlier } = past.current
    const failed = await track(each(left, async id => {
      if (kind === 'delete') {
        try { deleted.set(id, (await cardsApi.deleteNote(id)).revision_id); lost.delete(id) } catch (err) {
          if (isFinal(err)) lost.delete(id)
          else lost.add(id)
          throw err
        }
        return
      }
      const { card } = await cardsApi.details(id)
      if (card.flag === flag) return void (before.has(id) && sure.add(id))
      const first = !before.has(id)
      if (first) before.set(id, card.flag) // entra antes do envio: se só a resposta se perder, o Desfazer ainda alcança
      try { await cardsApi.flag(id, flag!); sure.add(id) } catch (err) {
        if (first && isFinal(err)) before.delete(id)
        throw err
      }
    }))
    const again = failed.filter(f => !isFinal(f.error)).map(f => f.item)
    const gone = failed.length - again.length
    const skipped = gone ? ` ${gone} já não ${gone > 1 ? 'estavam' : 'estava'} aqui.` : ''
    // O aviso conta só o que o servidor confirmou; o Desfazer cobre também o que ficou sem resposta.
    const done = kind === 'delete' ? deleted.size : sure.size
    if (deleted.size + lost.size + before.size) {
      const action: Action = kind === 'delete'
        ? { kind: 'bulk_delete', deleted: [...deleted.values()], lostNotes: [...lost], text: pluralize(done, 'nota apagada', 'notas apagadas') + '.' + skipped }
        : { kind: 'bulk_flag', flags: [...before].map(([card_id, old]) => ({ card_id, flag: old })), text: (flag ? `Bandeira ${flag} em ` : 'Sem bandeira em ') + cards(done) + '.' + skipped }
      past.current.action = action
      offerUndo(action, !done, earlier)
    } else if (!again.length) toast('Nada mudou.' + skipped)
    if (!again.length) return true
    setLeft(again)
    fail(`${again.length > 1 ? 'Faltam' : 'Falta'} ${again.length}. É só tentar de novo.`)
    return false
  }
  const submit = () => void exclusive(async () => {
    setError('')
    if (kind === 'move' && !deckId) return setError('Escolha o baralho.')
    if (kind === 'tags' && !add.length && !remove.length) return setError('Escreva ao menos uma etiqueta.')
    if (kind === 'flag' && flag === undefined) return setError('Escolha uma bandeira.')
    setBusy(true)
    try {
      const many = total > 1
      const deck = decks.find(d => d.id === deckId)?.name.split('::').join(' / ')
      const done = await (kind === 'move' ? whole({ action: 'move_deck', deck_id: deckId }, `${cards(total)} ${many ? 'foram' : 'foi'} para ${deck}.`, 'bulk_move')
        : kind === 'tags' ? whole({ action: 'tags', add, remove }, `Etiquetas atualizadas em ${reach ? notes(reach.notes) : 'toda a seleção'}.`, 'bulk_tags')
        : kind === 'suspend' ? whole({ action: 'suspend', suspended: true }, `${cards(total)} ${many ? 'suspensos' : 'suspenso'}.`, 'bulk_suspend')
        : kind === 'resume' ? whole({ action: 'suspend', suspended: false }, `${cards(total)} de volta ao estudo.`, 'bulk_resume')
        : oneByOne())
      onDone()
      if (done && alive.current) onClose()
    } catch (err) {
      if (isFinal(err)) return fail(explainSave(err))
      fail('A resposta não chegou, e a mudança pode ter sido feita. Tente de novo ou feche e use o Desfazer.')
      onDone()
    }
    finally { setBusy(false) }
  })

  const size = !reach ? '' : kind === 'tags' ? `Vale para a nota inteira, com todos os cards dela: ${notes(reach.notes)}.`
    : kind === 'delete' ? `${notes(reach.notes)}, com ${cards(reach.cards)}. A nota sai inteira, e o histórico de revisões fica guardado.`
    : `${cards(reach.cards)} de ${notes(reach.notes)}.${mode === 'notes' && filtered ? ' Só entram os cards que estão na busca.' : ''}`
  return <Modal title={words[kind].title} size="sm" onClose={onClose} footer={<>
    {error && <div className="kc-same" role="alert"><Icon name="info" size={16} /><p>{error}</p></div>}
    <Button variant="ghost" onClick={onClose}>{busy ? 'Fechar' : 'Cancelar'}</Button>
    <Button variant="primary" icon="check" disabled={busy || tooMany} onClick={() => setTimeout(submit)}>{busy ? 'Só um instante…' : words[kind].go}</Button>
  </>}>
    <div className="kc-form">
      {tooMany ? <p>Esta ação vai até {ONE_BY_ONE} de cada vez. Refine a busca ou selecione menos.</p> : <p role="status">{size || (state.status === 'loading' ? 'Contando…' : `Vale para ${mode === 'notes' ? notes(ids.length) : cards(ids.length)}.`)}</p>}
      {kind === 'move' && <Field label="Baralho">{control => <Select {...control} value={deckId} disabled={busy} onChange={e => setDeckId(+e.target.value)}>
        <option value={0}>Escolher…</option>
        {decks.filter(d => !d.is_filtered).map(d => <option key={d.id} value={d.id}>{d.name.split('::').join(' / ')}</option>)}
      </Select>}</Field>}
      {kind === 'tags' && <>
        <Field label="Acrescentar">{control => <TagInput id={control.id} keepCase value={add} onChange={setAdd} />}</Field>
        <Field label="Tirar">{control => <TagInput id={control.id} keepCase value={remove} onChange={setRemove} />}</Field>
      </>}
      {kind === 'flag' && !tooMany && <div className="kc-links" role="group" aria-label="Bandeira">{Array.from({ length: 8 }, (_, n) =>
        <Chip key={n} on={flag === n} disabled={busy} icon={n ? 'flag' : undefined} aria-label={n ? 'Bandeira ' + n : undefined} onClick={() => setFlag(n)}>{n || 'Sem bandeira'}</Chip>)}</div>}
      {kind === 'suspend' && <p>Suspenso, o card sai do estudo até você reativar.</p>}
    </div>
  </Modal>
}
