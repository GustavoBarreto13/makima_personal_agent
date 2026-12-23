import { useEffect, useRef, useState } from 'react'
import { Button, Chip, Field, Icon, Input, Modal, Select, TagInput, pluralize, toast } from '../../../design'
import { useLoad } from '../lib/useLoad'
import { cardsApi, type BrowserMode, type BulkAction, type BulkTarget, type Deck } from './api/cardsApi'
import { exclusive, explainSave, isFinal, type Action } from './undo'
import { useBulk } from './useBulk'

export type BulkKind = 'move' | 'tags' | 'flag' | 'delete'
/** Itens escolhidos, pelo id no modo da lista: os cards de cada um que bateram com a busca. */
export type Picked = ReadonlyMap<number, number[]>

const words: Record<BulkKind, { title: string; go: string }> = {
  move: { title: 'Mover para outro baralho', go: 'Mover' }, tags: { title: 'Etiquetas', go: 'Salvar etiquetas' },
  flag: { title: 'Bandeira', go: 'Aplicar' },
  delete: { title: 'Apagar notas', go: 'Apagar' },
}
const NEW = -1 // opção "Novo subbaralho…" na lista de destinos
const cards = (n: number) => pluralize(n, 'card', 'cards')
const notes = (n: number) => pluralize(n, 'nota', 'notas')

/** Uma ação sobre tudo que está selecionado. Mostra o alcance antes de gravar. */
export function BulkModal({ kind, mode, filtered, picked, decks, home, onClose, onDone }: {
  kind: BulkKind; mode: BrowserMode; filtered: boolean; picked: Picked; decks: Deck[]; home?: number; onClose: () => void; onDone: () => void
}) {
  // A lista recarrega por baixo depois de gravar; esta janela segue com o que foi escolhido ao abrir.
  const [chosen] = useState(picked)
  const [deckId, setDeckId] = useState(0)
  // Subbaralho novo: nasce dentro do baralho da tela, e a pessoa pode trocar.
  const targets = decks.filter(d => !d.is_filtered)
  const [name, setName] = useState('')
  const [parentId, setParentId] = useState(() => (targets.find(d => d.id === home) ?? targets[0])?.id ?? 0)
  const [add, setAdd] = useState<string[]>([])
  const [remove, setRemove] = useState<string[]>([])
  const [flag, setFlag] = useState<number>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const write = useBulk()
  const alive = useRef(false)
  useEffect(() => { alive.current = true; return () => { alive.current = false } }, [])

  const target: BulkTarget = { card_ids: [...chosen.values()].flat() }
  const { state, retry } = useLoad(() => cardsApi.bulkReach(target, kind === 'delete'), [])
  const reach = state.status === 'ok' ? state.data : undefined
  const uncounted = kind === 'delete' && !reach // apagar leva a nota inteira: só libera depois de dizer quanto
  const total = reach?.cards ?? target.card_ids!.length

  function fail(text: string) {
    if (alive.current) setError(text)
    else toast(text)
  }
  async function whole(action: BulkAction, done: string, undoKind: Action['kind']) {
    await write(target, action, done, undoKind)
    return true
  }
  const submit = () => void exclusive(async () => {
    setError('')
    if (kind === 'move' && !deckId) return setError('Escolha o baralho.')
    if (kind === 'move' && deckId === NEW) {
      if (!name.trim()) return setError('Dê um nome ao subbaralho.')
      if (name.includes('::')) return setError('Escreva só o nome, sem “::”. O lugar dele você escolhe em “Dentro de”.')
    }
    if (kind === 'tags' && !add.length && !remove.length) return setError('Escreva ao menos uma etiqueta.')
    if (kind === 'flag' && flag === undefined) return setError('Escolha uma bandeira.')
    setBusy(true)
    try {
      const many = total > 1
      const label = (id: number) => decks.find(d => d.id === id)?.name.split('::').join(' / ')
      const deck = deckId === NEW ? `${label(parentId)} / ${name.trim()}` : label(deckId)
      const move: BulkAction = deckId === NEW ? { action: 'move_deck', new_deck_name: name.trim(), parent_id: parentId } : { action: 'move_deck', deck_id: deckId }
      const done = await (kind === 'move' ? whole(move, `${cards(total)} ${many ? 'foram' : 'foi'} para ${deck}.`, 'bulk_move')
        : kind === 'tags' ? whole({ action: 'tags', add, remove }, `Etiquetas atualizadas em ${reach ? notes(reach.notes) : 'toda a seleção'}.`, 'bulk_tags')
        : kind === 'flag' ? whole({ action: 'set_flag', flag: flag! }, `${flag ? `Bandeira ${flag}` : 'Sem bandeira'} em ${cards(total)}.`, 'bulk_flag')
        : whole({ action: 'delete' }, `${pluralize(reach!.notes, 'nota apagada', 'notas apagadas')}, com ${cards(total)}.`, 'bulk_delete'))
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
    <Button variant="primary" icon="check" disabled={busy || uncounted} onClick={() => setTimeout(submit)}>{busy ? 'Só um instante…' : words[kind].go}</Button>
  </>}>
    <div className="kc-form">
      <p role="status">{size || (state.status === 'loading' ? 'Contando…' : uncounted ? 'Não foi possível contar o que sai com estas notas.' : `Vale para ${mode === 'notes' ? notes(chosen.size) : cards(chosen.size)}.`)}</p>
      {uncounted && state.status === 'error' && <Button size="sm" icon="refresh" onClick={retry}>Contar de novo</Button>}
      {kind === 'move' && <Field label="Baralho">{control => <Select {...control} value={deckId} disabled={busy} onChange={e => setDeckId(+e.target.value)}>
        <option value={0}>Escolher…</option>
        <option value={NEW}>Novo subbaralho…</option>
        {targets.map(d => <option key={d.id} value={d.id}>{d.name.split('::').join(' / ')}</option>)}
      </Select>}</Field>}
      {kind === 'move' && deckId === NEW && <>
        <Field label="Nome do subbaralho">{control => <Input {...control} value={name} maxLength={300} disabled={busy} onChange={e => setName(e.target.value)} />}</Field>
        <Field label="Dentro de" hint="Ele nasce com as mesmas opções de estudo desse baralho.">{control => <Select {...control} value={parentId} disabled={busy} onChange={e => setParentId(+e.target.value)}>
          {targets.map(d => <option key={d.id} value={d.id}>{d.name.split('::').join(' / ')}</option>)}
        </Select>}</Field>
      </>}
      {kind === 'tags' && <>
        <Field label="Acrescentar">{control => <TagInput id={control.id} keepCase value={add} onChange={setAdd} />}</Field>
        <Field label="Tirar">{control => <TagInput id={control.id} keepCase value={remove} onChange={setRemove} />}</Field>
      </>}
      {kind === 'flag' && <div className="kc-links" role="group" aria-label="Bandeira">{Array.from({ length: 8 }, (_, n) =>
        <Chip key={n} on={flag === n} disabled={busy} icon={n ? 'flag' : undefined} aria-label={n ? 'Bandeira ' + n : undefined} onClick={() => setFlag(n)}>{n || 'Sem bandeira'}</Chip>)}</div>}
    </div>
  </Modal>
}
