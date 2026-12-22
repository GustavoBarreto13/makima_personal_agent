import { useEffect, useRef, useState } from 'react'
import { Button, Chip, Field, Icon, Input, Modal, Select, SettingRow, Toggle, pluralize, toast } from '../../../design'
import { cardsApi, type Deck, type FilteredCall, type FilteredChanges, type FilteredDone, type NewFiltered, type Shortcut } from './api/cardsApi'
import { problem } from './core/searchQuery'
import { canUndo, exclusive, explainSave, isFinal, offerUndo, track, type Action } from './undo'
import './cards.css'

type Source = Shortcut | 'query'
const SOURCES: [id: Source, label: string, hint: string][] = [
  ['forgotten', 'Esquecidos há pouco', 'Os cards que você errou nos últimos dias.'],
  ['tag', 'Por etiqueta', 'Os cards com uma etiqueta, na hora que quiser.'],
  ['extra_new', 'Novos extras', 'Cards novos além dos de hoje.'],
  ['query', 'Por busca', 'Os cards de uma busca escrita por você.'],
]
const MAX_CARDS = 9999
const MAX_DAYS = 365
const LOST = 'A resposta não chegou, e a mudança pode ter sido feita.'
const pretty = (name: string) => name.split('::').join(' / ')
/** Número inteiro de 1 a `max`, ou nada se o texto não for um. */
const whole = (text: string, max: number) => /^\d+$/.test(text.trim()) && +text >= 1 && +text <= max ? +text : undefined
const back = (n?: number) => n ? ` ${pluralize(n, 'card voltou', 'cards voltaram')} ao baralho de origem.` : ''
type Errors = Partial<Record<'tag' | 'days' | 'query' | 'name' | 'limit', string>>

/** Estudo personalizado: cria um baralho filtrado ou, com `deck`, cuida de um que já existe. Os cards são só emprestados. */
export function FilteredDeckModal({ deck, decks, onClose, onDone }: { deck?: Deck; decks: Deck[]; onClose: () => void; onDone: () => void }) {
  const start = { query: deck?.filter_query ?? '', limit: String(deck?.filter_limit ?? 100), reschedule: deck?.filter_reschedule ?? true }
  const [source, setSource] = useState<Source>(deck ? 'query' : 'forgotten')
  const [query, setQuery] = useState(start.query)
  const [limit, setLimit] = useState(start.limit)
  const [reschedule, setReschedule] = useState(start.reschedule)
  const [tag, setTag] = useState('')
  const [days, setDays] = useState('7')
  const [from, setFrom] = useState(0)
  const [typedName, setName] = useState<string>()
  const [errors, setErrors] = useState<Errors>({})
  const [error, setError] = useState('')
  const [task, setTask] = useState<FilteredCall['do']>()
  const more = useRef<HTMLDetailsElement>(null)
  const body = useRef<HTMLDivElement>(null)
  // Pedido cuja resposta se perdeu: repetir usa o mesmo, e `unsure` já deixa o Desfazer pronto.
  const last = useRef<{ key: string; call: FilteredCall; unsure?: Action }>(undefined)
  const alive = useRef(false)
  useEffect(() => { alive.current = true; return () => { alive.current = false } }, [])

  function suggestion() {
    const base = source === 'forgotten' ? 'Esquecidos recentes' : source === 'extra_new' ? 'Novos extras' : source === 'query' ? 'Minha busca'
      : tag.trim() ? 'Etiqueta ' + pretty(tag.trim()).slice(0, 100) : 'Por etiqueta'
    const taken = new Set(decks.map(d => d.name))
    let free = base
    for (let n = 2; taken.has(free); n++) free = base + ' ' + n
    return free
  }
  const name = typedName ?? suggestion()
  const edited = !!deck && (query !== start.query || limit !== start.limit || reschedule !== start.reschedule)
  const dirty = deck ? edited : !!tag || !!query || typedName !== undefined

  async function send(call: FilteredCall, action: { kind: Action['kind']; text: (done: FilteredDone) => string; nothing: string }) {
    // O identificador do pedido não entra na comparação: ele é o que se repete.
    const key = JSON.stringify(call.do === 'create' ? { ...call.body, client_op_id: '' } : call)
    let op = last.current
    if (op?.key !== key || (op.unsure && !canUndo(op.unsure))) op = last.current = { key, call }
    const ran = await exclusive(async () => {
      setTask(call.do)
      setError('')
      try {
        const done = await track(cardsApi.filtered(op.call))
        // Uma repetição sem tentativa perdida é de uma ação que já tem o próprio Desfazer.
        if (done.revision_id && (!done.duplicate || op.unsure)) offerUndo({ kind: action.kind, text: action.text(done), steps: [{ on: 'decks', revision: done.revision_id }] }, false, op.unsure)
        else toast(action.nothing)
        onDone()
        if (alive.current) onClose()
      } catch (err) {
        const final = isFinal(err)
        if (!final) {
          if (!op.unsure) {
            op.unsure = { kind: action.kind, text: LOST, lostDeck: op.call }
            offerUndo(op.unsure, true)
          }
          // A lista recarrega e pode já trazer este baralho: o nome sugerido não pode mudar entre as tentativas.
          if (op.call.do === 'create') setName(op.call.body.name)
          onDone()
        }
        const text = final ? explainSave(err) : LOST + ' Tente de novo ou feche e use o Desfazer.'
        if (!alive.current) return void toast(text)
        setError(text)
        if (final && more.current) more.current.open = true
      } finally { setTask(undefined) }
    })
    if (!ran) toast('Só um instante: a ação anterior está terminando.')
  }

  function submit() {
    const size = whole(limit, MAX_CARDS)
    const window = whole(days, MAX_DAYS)
    const wrong: Errors = {
      ...!size && { limit: `Use um número de 1 a ${MAX_CARDS}.` },
      ...source === 'tag' && !tag.trim() && { tag: 'Escreva a etiqueta.' },
      ...source === 'forgotten' && !window && { days: `Use um número de 1 a ${MAX_DAYS}.` },
      ...source === 'query' && problem(query) && { query: problem(query) },
      ...!deck && !name.trim() && { name: 'Escreva um nome.' },
      ...!deck && name.includes('::') && { name: 'O nome não pode ter “::”.' },
    }
    setErrors(wrong)
    if (Object.keys(wrong).length) {
      if (more.current && (wrong.name || wrong.limit)) more.current.open = true
      requestAnimationFrame(() => body.current?.querySelector<HTMLElement>('[aria-invalid=true]')?.focus())
      return
    }
    if (deck) {
      const changes: FilteredChanges = { ...query !== start.query && { query: query.trim() }, ...limit !== start.limit && { limit: size }, ...reschedule !== start.reschedule && { reschedule } }
      return void send({ do: 'rebuild', id: deck.id, changes }, { kind: 'filtered_rebuild', nothing: 'Já estava em dia. Nada mudou.',
        text: ({ cards = 0 }) => `“${pretty(deck.name)}” foi reconstruído, ${cards ? 'com ' + pluralize(cards, 'card', 'cards') : 'mas nenhum card combina agora'}.` })
    }
    const base = { name: name.trim(), limit: size!, reschedule, client_op_id: crypto.randomUUID() }
    const request: NewFiltered = source === 'query' ? { ...base, query: query.trim() }
      : { ...base, shortcut: source, ...from && { deck_id: from }, ...source === 'tag' && { tag: tag.trim() }, ...source === 'forgotten' && { days: window } }
    void send({ do: 'create', body: request }, { kind: 'filtered_create', nothing: 'Este baralho já estava criado.',
      text: ({ cards = 0 }) => cards ? `“${base.name}” está pronto, com ${pluralize(cards, 'card', 'cards')}.` : `“${base.name}” foi criado, mas nenhum card combina agora.` })
  }
  const empty = (id: number) => void send({ do: 'empty', id }, { kind: 'filtered_empty', nothing: 'Já estava vazio. Nada mudou.',
    text: ({ returned }) => `“${pretty(deck!.name)}” foi esvaziado.${back(returned)}` })
  const remove = (id: number) => void send({ do: 'delete', id }, { kind: 'filtered_delete', nothing: 'Este baralho já estava apagado.',
    text: ({ returned }) => `“${pretty(deck!.name)}” foi apagado.${back(returned)}` })

  const size = <Field label="Máximo de cards" error={errors.limit}>{control => <Input {...control} inputMode="numeric" value={limit} onChange={e => setLimit(e.target.value)} />}</Field>
  return <Modal title={deck ? 'Opções de ' + pretty(deck.name) : 'Estudo personalizado'} size="sm" onClose={onClose} dirty={dirty} footer={<>
    {error && <div className="kc-same" role="alert"><Icon name="info" size={16} /><p>{error}</p></div>}
    <Button variant="ghost" onClick={onClose}>{task ? 'Fechar' : 'Cancelar'}</Button>
    <Button variant="primary" icon={deck ? 'refresh' : 'check'} disabled={!!task} onClick={submit}>{task ? 'Só um instante…' : deck ? 'Reconstruir' : 'Criar baralho'}</Button>
  </>}>
    <div className="kc-form" ref={body}>
      {deck ? <p>Reconstruir devolve os cards e busca de novo com estas opções.</p> : <>
        <div className="kc-links" role="group" aria-label="O que estudar">{SOURCES.map(([id, label]) =>
          <Chip key={id} on={source === id} onClick={() => { setSource(id); setErrors({}) }}>{label}</Chip>)}</div>
        <p role="status">{SOURCES.find(([id]) => id === source)![2]}</p>
      </>}
      {source === 'tag' && <Field label="Etiqueta" error={errors.tag}>{control => <Input {...control} autoCapitalize="off" value={tag} onChange={e => setTag(e.target.value)} />}</Field>}
      {source === 'forgotten' && <Field label="Últimos dias" error={errors.days}>{control => <Input {...control} inputMode="numeric" value={days} onChange={e => setDays(e.target.value)} />}</Field>}
      {source === 'query' ? <Field label="Busca" hint="Como em Buscar cards: deck:, tag:, is:… Vazia, vale para todos." error={errors.query}>{control =>
        <Input {...control} autoCapitalize="off" autoComplete="off" spellCheck={false} maxLength={1000} value={query} onChange={e => setQuery(e.target.value)} />}</Field>
        : <Field label="Baralho">{control => <Select {...control} value={from} onChange={e => setFrom(+e.target.value)}>
          <option value={0}>Todos</option>
          {decks.filter(d => !d.is_filtered).map(d => <option key={d.id} value={d.id}>{pretty(d.name)}</option>)}
        </Select>}</Field>}
      <SettingRow title="Atualizar as datas de revisão" help={reschedule ? 'As respostas contam como revisão.' : 'Só treino: responder não muda nada no agendamento.'}>
        <Toggle label="Atualizar as datas de revisão" checked={reschedule} onChange={setReschedule} /></SettingRow>
      {deck ? <>
        {size}
        <div className="kc-links">
          <Button size="sm" disabled={!!task || edited} onClick={() => empty(deck.id)}>Esvaziar</Button>
          <Button size="sm" variant="ghost" icon="delete" disabled={!!task || edited} onClick={() => remove(deck.id)}>Apagar baralho</Button>
        </div>
        <p>Nos dois, os cards voltam ao baralho de origem.</p>
      </> : <details className="kc-more" ref={more}><summary>Mais opções</summary>
        <div className="kc-form">
          <Field label="Nome" error={errors.name}>{control => <Input {...control} maxLength={120} value={name} onChange={e => setName(e.target.value)} />}</Field>
          {size}
        </div>
      </details>}
    </div>
  </Modal>
}
