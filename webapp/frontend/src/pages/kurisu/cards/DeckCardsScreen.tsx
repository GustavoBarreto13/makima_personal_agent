import { useEffect, useLayoutEffect, useRef, useState, type MouseEvent, type PointerEvent } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { Button, EmptyState, ErrorState, Icon, Input, ListRow, LoadingState, Page, SegmentedControl, Toggle, fmtDate, fmtNumber, isoDate, pluralize, toast } from '../../../design'
import { getAgent } from '../../../design/core/agents'
import { useLoad } from '../lib/useLoad'
import { cardsApi, type BrowserQuery, type CardRow } from './api/cardsApi'
import { deckTerm, words } from './core/searchQuery'
import { cardActions, doneText, type CardAction } from './deckActions'
import { Hinted } from './Hinted'
import { useConnection } from './offline/useConnection'
import { exclusive, explainSave, isFinal, useUndo } from './undo'
import { UndoButton } from './UndoButton'
import { ROW, useBrowser, useWindow } from './useBrowser'
import { useBulk } from './useBulk'
import { useKept } from './useKept'
import { useSelection } from './useSelection'
import './cards.css'

const HUE = getAgent('kurisu').hue
const SETTLE_MS = 80 // espera a rolagem parar antes de pedir mais linhas
const TYPING_MS = 250 // espera a pessoa parar de digitar antes de buscar
const HOLD_MS = 450 // tempo segurando o dedo para entrar no modo de seleção
const SLOP = 10 // px: mais que isto é rolagem, e não um toque parado
const filters = { todos: { label: 'Todos', q: '' }, ativos: { label: 'Ativos', q: '-is:suspended' }, desativados: { label: 'Desativados', q: 'is:suspended' } }
type Filter = keyof typeof filters
const states: Record<string, string> = { new: 'Novo', learn: 'Aprendendo', day_learn: 'Aprendendo', review: 'Em revisão', suspended: 'Desativado', user_buried: 'Escondido até amanhã', sched_buried: 'Escondido até amanhã' }
const cards = (n: number) => pluralize(n, 'card', 'cards')

// Ao abrir um card no editor, a tela fecha. Isto guarda onde a pessoa estava, para a volta abrir no mesmo lugar.
let place: { deckId: number; top: number; picked: ReadonlySet<number> } | undefined

/** Cards de um baralho, com os dos filhos: `/kurisu/cards/baralho/:id`. */
export default function DeckCardsScreen({ deckId }: { deckId: number }) {
  const navigate = useNavigate()
  const online = useConnection()
  const { state, retry } = useLoad(() => cardsApi.decks().then(r => r.decks), [deckId, online])
  // Se a conexão oscila, a lista que já estava aberta continua na tela, com a seleção.
  const deck = useKept(state, false)?.find(d => d.id === deckId)
  // Guardado aqui em cima: uma falha ou recarga da lista nunca tira o Desfazer da tela.
  return <Page className="kc-list">
    <div className="kc-row">
      <Button icon="left" variant="ghost" onClick={() => navigate('/kurisu/cards')}>Baralhos</Button>
      <UndoButton hotkey />
    </div>
    {deck ? <Cards key={deck.id} deckId={deck.id} name={deck.name} online={online} />
      : !online ? <EmptyState icon="cards" title="Sem internet agora" hint="A lista de cards abre quando a conexão voltar. Você ainda pode revisar o que está no aparelho." />
      : state.status === 'loading' ? <LoadingState variant="stat" count={3} />
      : state.status === 'error' ? <ErrorState title="Não foi possível abrir os cards" onRetry={retry} />
      : <EmptyState icon="cards" title="Este baralho não está mais aqui" hint="Ele pode ter sido apagado ou trocado de lugar." />}
  </Page>
}

function Cards({ deckId, name, online }: { deckId: number; name: string; online: boolean }) {
  const navigate = useNavigate()
  // O filtro e a busca ficam no endereço: ao voltar do editor eles continuam como estavam.
  const [params, setParams] = useSearchParams()
  const asked = params.get('mostrar') ?? ''
  const filter: Filter = asked in filters ? asked as Filter : 'todos'
  const text = params.get('q') ?? ''
  const [typed, setTyped] = useState(text)
  function show(next: { mostrar?: string; q?: string }) {
    const now = { mostrar: filter as string, q: text, ...next }
    setParams({ ...now.mostrar !== 'todos' && { mostrar: now.mostrar }, ...now.q && { q: now.q } }, { replace: true })
  }
  useEffect(() => {
    if (typed.trim() === text) return
    const timer = setTimeout(() => show({ q: typed.trim() }), TYPING_MS)
    return () => clearTimeout(timer)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [typed])

  const query: BrowserQuery = { q: [deckTerm(deckId), filters[filter].q, words(text)].filter(Boolean).join(' '), mode: 'cards', sort: 'created', order: 'asc' }
  const { undone, edits, running } = useUndo()
  const [changes, setChanges] = useState(0)
  const stamp = [undone, edits, changes].join()
  const { found, stale, error, row, need, retry } = useBrowser(query, stamp)
  const total = found?.total ?? 0
  const { list, first, last } = useWindow(total)
  useEffect(() => {
    if (last < first) return
    const timer = setTimeout(() => need(first, last), SETTLE_MS)
    return () => clearTimeout(timer)
  }, [first, last, need, found])

  const at = (index: number) => row(index) as CardRow | undefined
  const [back] = useState(() => place?.deckId === deckId ? place : undefined)
  const { picked, checking, toggle, extend, step, all, clear } = useSelection({ query, stamp, total, idAt: index => at(index)?.card_id, initial: back?.picked, reload: () => setChanges(n => n + 1) })
  const locked = checking || stale // a lista à vista pode não ser a atual: nada é marcado nela
  const ready = !!found
  useLayoutEffect(() => {
    place = undefined
    if (ready && back) list.current?.closest('.ds-content')?.scrollTo({ top: back.top, behavior: 'instant' })
  }, [ready, back, list])

  // ── gravar ──
  const write = useBulk()
  const [busy, setBusy] = useState(false)
  // Enquanto a resposta não chega, o interruptor já mostra o que foi pedido.
  const [flip, setFlip] = useState<{ id: number; on: boolean }>()
  useEffect(() => { if (!stale) setFlip(undefined) }, [stale])
  function run(kind: CardAction, ids: number[], batch = false) {
    void exclusive(async () => {
      setBusy(true)
      try {
        await write({ card_ids: ids }, cardActions[kind].body, doneText(kind, ids.length), cardActions[kind].undo)
        if (batch) clear() // o interruptor de uma linha não mexe no que está selecionado
      } catch (err) {
        setFlip(undefined)
        toast(isFinal(err) ? explainSave(err) : 'A resposta não chegou, e a mudança pode ter sido feita. Tente de novo ou use o Desfazer.')
      } finally { setBusy(false); setChanges(n => n + 1) }
    })
  }
  function turn(card: CardRow, on: boolean) {
    setFlip({ id: card.card_id, on })
    run(on ? 'on' : 'off', [card.card_id])
  }
  function edit(card: CardRow) {
    place = { deckId, top: list.current?.closest('.ds-content')?.scrollTop ?? 0, picked }
    navigate('/kurisu/cards/nota/' + card.note_id)
  }

  // ── seleção pelo dedo: segurar um card entra no modo; "Até aqui" fecha o intervalo ──
  const [holding, setHolding] = useState(false)
  const touching = holding && picked.size > 0
  useEffect(() => { if (!picked.size) setHolding(false) }, [picked])
  const hold = useRef<{ timer: ReturnType<typeof setTimeout>; x: number; y: number; done: boolean }>(undefined)
  const release = () => clearTimeout(hold.current?.timer)
  useEffect(() => release, [])
  function press(e: PointerEvent, index: number) {
    release()
    hold.current = undefined
    if (e.pointerType !== 'touch' || locked || touching || (e.target as Element).closest('label,.ds-tgl')) return
    const grip = { x: e.clientX, y: e.clientY, done: false, timer: setTimeout(() => {
      grip.done = true
      setHolding(true)
      const card = at(index)
      if (card && !picked.has(card.card_id)) toggle(index)
    }, HOLD_MS) }
    hold.current = grip
  }
  function drift(e: PointerEvent) {
    const grip = hold.current
    if (grip && Math.hypot(e.clientX - grip.x, e.clientY - grip.y) > SLOP) release()
  }
  /** Vem antes do clique da linha: Shift, Ctrl e o modo de seleção marcam o card em vez de abri-lo. */
  function click(e: MouseEvent, index: number) {
    if (!(e.target as Element).closest('.ds-lrow')) return
    const held = hold.current?.done // soltar o dedo depois de segurar também gera um clique
    hold.current = undefined
    if (!held && !e.shiftKey && !e.ctrlKey && !e.metaKey && !touching) return
    e.preventDefault()
    e.stopPropagation()
    if (held || locked) return
    if (e.shiftKey) extend(index)
    else toggle(index)
  }

  // ── teclado: Ctrl+A marca todos, Esc limpa, Shift + setas estende ──
  const keys = useRef<(e: KeyboardEvent) => void>(undefined)
  useLayoutEffect(() => {
    keys.current = e => {
      const target = e.target instanceof Element ? e.target : null
      // Dentro de um campo de texto, de uma janela ou de um menu, as teclas são deles.
      if (e.defaultPrevented || target?.closest('input:not([type=checkbox]),textarea,select,[contenteditable=true]')
        || document.querySelector('[role="dialog"],[role="alertdialog"],[role="menu"]')) return
      if (e.key === 'Escape' && (picked.size || checking)) { e.preventDefault(); clear(); return }
      if (!total || locked) return
      if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === 'a') { e.preventDefault(); all(); return }
      if (!e.shiftKey || e.ctrlKey || e.metaKey || e.altKey || (e.key !== 'ArrowDown' && e.key !== 'ArrowUp')) return
      e.preventDefault()
      const focused = target?.closest<HTMLElement>('[data-index]')?.dataset.index
      const index = step(e.key === 'ArrowDown' ? 1 : -1, focused === undefined ? undefined : +focused)
      // O foco acompanha a ponta do intervalo, e o navegador rola até ela.
      list.current?.querySelector<HTMLElement>(`[data-index="${index}"] input`)?.focus()
    }
  })
  useEffect(() => {
    const listen = (e: KeyboardEvent) => keys.current?.(e)
    window.addEventListener('keydown', listen)
    return () => window.removeEventListener('keydown', listen)
  }, [])

  const blocked = !online || busy || running
  const narrowed = filter !== 'todos' || !!text
  return <>
    <h2>{name.split('::').join(' / ')}</h2>
    <p>Desligue um card para tirá-lo da revisão. Ele continua guardado, com o progresso.</p>
    <div className="kc-tune">
      <SegmentedControl label="Mostrar" value={filter} onChange={v => show({ mostrar: v })} options={Object.entries(filters).map(([value, { label }]) => ({ value, label }))} />
      <Input type="search" aria-label="Buscar neste baralho" placeholder="Buscar neste baralho" maxLength={200} value={typed} onChange={e => setTyped(e.target.value)} />
    </div>
    {!online && <p role="status">Sem internet agora. Dá para ver a lista; mudar os cards, só quando a conexão voltar.</p>}
    {!found ? error ? <ErrorState title="Não foi possível abrir os cards" onRetry={retry} /> : <LoadingState variant="stat" count={3} /> : <>
      {!!error && <div className="kc-same" role="alert"><Icon name="info" size={16} /><p>{stale ? 'A lista não atualizou. Esta é a anterior.' : 'Parte da lista não carregou.'}</p><Button size="sm" icon="refresh" onClick={retry}>Tentar de novo</Button></div>}
      {!total ? <EmptyState icon="cards" title={narrowed ? 'Nenhum card aqui' : 'Este baralho está vazio'} hint={narrowed ? 'Tente outra palavra ou veja todos os cards.' : 'Os cards que você criar neste baralho aparecem aqui.'}
        action={narrowed ? <Button onClick={() => { setTyped(''); show({ mostrar: 'todos', q: '' }) }}>Ver todos</Button> : undefined} /> : <>
        <div className="kc-row"><span role="status">{cards(total)}</span>
          <Button size="sm" variant="ghost" icon="check" disabled={locked || picked.size >= total} onClick={all}>Selecionar todos</Button></div>
        <ul className="kc-hits" ref={list} style={{ height: total * ROW }}>{Array.from({ length: Math.max(0, last - first + 1) }, (_, i) => {
          const index = first + i
          const card = at(index)
          if (!card) return <li key={index} className="kc-hit" style={{ top: index * ROW }}><span className="ds-sk" aria-hidden="true" /></li>
          const title = card.sort_field.trim() || 'Sem texto'
          const on = flip?.id === card.card_id ? flip.on : card.queue !== 'suspended'
          const marked = picked.has(card.card_id)
          const when = card.queue === 'review' && card.due_at ? 'Revisar em ' + fmtDate(isoDate(new Date(card.due_at))) : states[card.queue] ?? card.queue
          return <li key={index} className="kc-hit" data-index={index} data-on={marked} data-off={!on} aria-setsize={total} aria-posinset={index + 1} style={{ top: index * ROW }}
            onPointerDown={e => press(e, index)} onPointerMove={drift} onPointerUp={release} onPointerCancel={release}
            onContextMenu={e => { if (hold.current) e.preventDefault() }} onClickCapture={e => click(e, index)}>
            <label><input type="checkbox" aria-label={'Selecionar ' + title} checked={marked} disabled={locked}
              onChange={e => (e.nativeEvent as globalThis.MouseEvent).shiftKey ? extend(index) : toggle(index)} /></label>
            <ListRow hue={HUE} icon="cards" title={title} meta={card.deck_name === name ? when : when + ' · ' + card.deck_name.split('::').join(' / ')} onOpen={() => edit(card)} />
            {touching ? !marked && <Button size="sm" disabled={locked} aria-label={'Até aqui: ' + title} onClick={() => extend(index)}>Até aqui</Button>
              : <Toggle label={'Ativo: ' + title} checked={on} disabled={blocked || stale} onChange={v => turn(card, v)} />}
          </li>
        })}</ul>
        <div className="kc-bulk" role="group" aria-label="Ações da seleção" data-empty={!picked.size}>
          <div className="kc-row"><strong role="status">{checking ? 'Contando…' : picked.size ? `${fmtNumber(picked.size)} ${picked.size === 1 ? 'selecionado' : 'selecionados'}` : 'Marque os cards que quer mudar'}</strong>
            {picked.size > 0 && <Button size="sm" variant="ghost" icon="close" onClick={clear}>Limpar</Button>}</div>
          <div className="kc-acts">{(Object.keys(cardActions) as CardAction[]).map(kind =>
            <Hinted key={kind} size="sm" hint={cardActions[kind].hint} disabled={!picked.size || locked || blocked} onClick={() => run(kind, [...picked], true)}>{cardActions[kind].label}</Hinted>)}</div>
        </div>
      </>}
    </>}
  </>
}
