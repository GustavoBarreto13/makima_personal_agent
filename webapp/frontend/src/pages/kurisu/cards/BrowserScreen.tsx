// Tela de cards no modelo do navegador do Anki: filtros em árvore, tabela e o card aberto ao lado.
// Atende um baralho (`/kurisu/cards/baralho/:id`) ou a coleção toda (`/kurisu/cards/navegar`).
import { useEffect, useLayoutEffect, useRef, useState, type MouseEvent, type PointerEvent } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { Button, Chip, EmptyState, ErrorState, Field, Icon, IconButton, ListRow, LoadingState, Menu, Page, SegmentedControl, Select, Sheet, Toggle, fmtNumber, pluralize, toast, useBreakpoint, usePrefs } from '../../../design'
import { getAgent } from '../../../design/core/agents'
import { useLoad } from '../lib/useLoad'
import { cardsApi, type BrowserMode, type BrowserQuery, type CardRow, type Deck, type Row } from './api/cardsApi'
import { BrowserSearch } from './BrowserSearch'
import { BulkModal, type BulkKind, type Picked } from './BulkModal'
import { CardFilters, pickLabel, SECTIONS, type Picks, type Section } from './CardFilters'
import { CardInfo } from './CardInfoDrawer'
import { CardTable } from './CardTable'
import { COLUMNS, deckLabel, defaultColumns, idOf, isCard, noteText, sortFor, sortsFor, titleOf, whenText, type ColumnId } from './core/cardColumns'
import { combine, deckTerm } from './core/searchQuery'
import { cardActions, doneText, type CardAction } from './deckActions'
import NoteEditorScreen from './NoteEditorScreen'
import { useConnection } from './offline/useConnection'
import { exclusive, explainSave, isFinal, useUndo } from './undo'
import { UndoButton } from './UndoButton'
import { ROW, scroller, TABLE_ROW, useBrowser, useWindow } from './useBrowser'
import { useBulk } from './useBulk'
import { useKept } from './useKept'
import { useSelection } from './useSelection'
import './cards.css'

const HUE = getAgent('kurisu').hue
const SETTLE_MS = 80 // espera a rolagem parar antes de pedir mais linhas
const HOLD_MS = 450 // tempo segurando o dedo para entrar no modo de seleção
const SLOP = 10 // px: mais que isto é rolagem, e não um toque parado
const PICK_PAGE = 1000 // maior página que o servidor entrega
const AMPLE = 1400 // px de janela: abaixo disto, filtros e card aberto juntos esconderiam colunas da tabela
const NO_DECKS: Deck[] = []
const count = (n: number, mode: BrowserMode) => mode === 'notes' ? pluralize(n, 'nota', 'notas') : pluralize(n, 'card', 'cards')

/** Se a janela tem pelo menos esta largura; acompanha o redimensionamento. */
function useWider(px: number) {
  const [wider, setWider] = useState(() => window.innerWidth >= px)
  useEffect(() => {
    const measure = () => setWider(window.innerWidth >= px)
    window.addEventListener('resize', measure)
    return () => window.removeEventListener('resize', measure)
  }, [px])
  return wider
}

/** Os cards de cada nota escolhida que bateram com a busca: em Notas, a ação nunca alcança o que não está na lista. */
async function cardsOfNotes(query: BrowserQuery, notes: ReadonlySet<number>): Promise<Picked> {
  const found = new Map<number, number[]>()
  for (let offset = 0; ; offset += PICK_PAGE) {
    const { rows, total } = await cardsApi.browser({ ...query, limit: PICK_PAGE, offset })
    for (const row of rows) if (!isCard(row) && notes.has(row.note_id)) found.set(row.note_id, row.card_ids)
    if (found.size >= notes.size || rows.length < PICK_PAGE || offset + PICK_PAGE >= total) return found
  }
}

export default function BrowserScreen({ deckId }: { deckId?: number }) {
  const navigate = useNavigate()
  const online = useConnection()
  const size = useBreakpoint()
  const wide = size === 'lg' || size === 'xl' // cabe a tabela
  const roomy = size === 'xl' // cabe também o card aberto, ao lado da tabela
  const ample = useWider(AMPLE) // cabem os três: filtros, tabela e card aberto

  // ── o que a lista mostra: busca e filtros ficam no endereço, e Voltar os devolve ──
  const [params, setParams] = useSearchParams()
  const q = params.get('q') ?? ''
  const editing = Number(params.get('editar')) || undefined
  const openCard = Number(params.get('card')) || undefined
  const beside = roomy && (ample || !editing) // filtros ao lado da tabela; senão, na gaveta
  const picks: Picks = Object.fromEntries(SECTIONS.flatMap(s => params.get(s) ? [[s, params.get(s)!]] : []))
  const active = SECTIONS.filter(s => picks[s])
  function change(next: Record<string, string | undefined>, replace = true) {
    const now = new URLSearchParams(params)
    for (const [key, value] of Object.entries(next)) if (value) now.set(key, value); else now.delete(key)
    setParams(now, { replace })
  }
  const reset = () => setParams({}, { replace: true })

  const [prefs, setPrefs] = usePrefs('kurisu.cards.table', { mode: 'cards' as BrowserMode, sort: 'sort_field', order: 'asc', columns: null as ColumnId[] | null, tree: true })
  const { mode } = prefs
  const { sort, order } = sortFor(mode, prefs.sort, prefs.order)
  const scope = deckId ? deckTerm(deckId) : ''
  const query: BrowserQuery = { q: combine([scope, ...active.map(s => picks[s]!)], q), mode, sort, order }

  const { undone, edits, running } = useUndo()
  const [changes, setChanges] = useState(0)
  const refresh = () => setChanges(n => n + 1)
  const stamp = [undone, edits, changes].join()
  const { found, stale, error, row, loaded, need, retry } = useBrowser(query, stamp)
  const { state: deckState, retry: retryDecks } = useLoad(() => cardsApi.decks().then(r => r.decks), [deckId, online, stamp])
  const { state: facetState, retry: retryFacets } = useLoad(() => cardsApi.facets(scope), [scope, online, stamp])
  // Uma recarga que falha não tira da tela o que já estava nela.
  const decks = useKept(deckState, false) ?? NO_DECKS
  const facets = useKept(facetState, false)
  const deck = decks.find(d => d.id === deckId)
  const total = found?.total ?? 0
  const table = wide && found?.mode === 'cards'
  const full = !!editing && !roomy // sem espaço ao lado, o editor ocupa a tela
  const { list, first, last } = useWindow<HTMLDivElement & HTMLUListElement>(full ? -1 : total, table ? TABLE_ROW : ROW)
  useEffect(() => {
    if (last < first) return
    const timer = setTimeout(() => need(first, last), SETTLE_MS)
    return () => clearTimeout(timer)
  }, [first, last, need, found])
  const columns = COLUMNS.filter(c => (prefs.columns ?? defaultColumns(!!facets?.tags.length)).includes(c.id))
  function flipColumn(id: ColumnId) {
    const now = columns.map(c => c.id)
    const next = now.includes(id) ? now.filter(c => c !== id) : [...now, id]
    if (next.length) setPrefs({ columns: next }) // sem nenhuma coluna não haveria o que clicar
  }

  // ── seleção ──
  const { picked, checking, toggle, extend, step, all, clear } = useSelection({ query, stamp, total, idAt: i => { const r = row(i); return r && idOf(r) }, reload: refresh })
  const locked = checking || stale // a lista à vista pode não ser a atual: nada é marcado nela
  const every = () => picked.size >= total ? clear() : all()

  // ── gravar ──
  const write = useBulk()
  const [busy, setBusy] = useState(false)
  const blocked = !online || busy || running
  // Enquanto a resposta não chega, o interruptor já mostra o que foi pedido.
  const [flip, setFlip] = useState<{ id: number; on: boolean }>()
  useEffect(() => { if (!stale) setFlip(undefined) }, [stale])
  const isOn = (card: CardRow) => flip?.id === card.card_id ? flip.on : card.queue !== 'suspended'
  /** Cards da seleção, por item. Em Notas, o servidor diz quais cards de cada nota estão na busca. */
  const reach = async (): Promise<Picked> => mode === 'notes' ? cardsOfNotes(query, picked) : new Map([...picked].map(id => [id, [id]]))
  // Um botão que desativa ou some durante a gravação solta o foco do teclado no nada.
  // Guardamos onde ele estava: ao terminar, volta para lá ou, se o botão não existe mais, para a lista.
  const main = useRef<HTMLDivElement>(null)
  const held = useRef<Element>(null)
  const lost = () => document.activeElement === document.body || !document.activeElement
  const rest = () => main.current?.focus({ preventScroll: true })
  function run(kind: CardAction, ids: () => Promise<number[]>, batch = false) {
    held.current = document.activeElement
    void exclusive(async () => {
      setBusy(true)
      try {
        const card_ids = await ids()
        await write({ card_ids }, cardActions[kind].body, doneText(kind, card_ids.length), cardActions[kind].undo)
        if (batch) clear() // o interruptor de uma linha não mexe no que está selecionado
      } catch (err) {
        setFlip(undefined)
        toast(isFinal(err) ? explainSave(err) : 'A resposta não chegou, e a mudança pode ter sido feita. Tente de novo ou use o Desfazer.')
      } finally { setBusy(false); refresh() }
    })
  }
  const batch = (kind: CardAction) => run(kind, async () => [...(await reach()).values()].flat(), true)
  function turn(card: CardRow, on: boolean) {
    setFlip({ id: card.card_id, on })
    run(on ? 'on' : 'off', async () => [card.card_id])
  }
  const [task, setTask] = useState<{ kind: BulkKind; picked: Picked }>()
  async function start(kind: BulkKind) {
    held.current = document.activeElement
    setBusy(true)
    try { setTask({ kind, picked: await reach() }) } catch { toast('Não foi possível abrir a seleção. Tente de novo.') } finally { setBusy(false) }
  }
  useEffect(() => {
    const from = held.current
    if (!from || busy || running || stale || checking || task) return
    held.current = null
    if (!lost()) return // a pessoa já foi para outro lugar
    if (from !== document.body && from.isConnected && !from.matches(':disabled')) (from as HTMLElement).focus({ preventScroll: true })
    else rest()
  }, [busy, running, stale, checking, task])
  const seen = useRef(undone)
  useEffect(() => {
    if (seen.current === undone) return
    seen.current = undone
    if (lost()) rest() // o próprio botão Desfazer desativa depois de usado
  }, [undone])

  // ── card aberto ──
  const place = useRef(0) // ao voltar do editor em tela cheia, a lista reabre no mesmo lugar
  const seat = useRef(-1) // linha do último card aberto: ao fechar, o foco volta para ela
  function edit(item: Row, index: number) {
    seat.current = index
    place.current = scroller(list.current)?.scrollTop ?? 0
    change({ editar: String(item.note_id), card: isCard(item) ? String(item.card_id) : undefined }, !!editing)
  }
  const sit = () => {
    const line = list.current?.querySelector<HTMLElement>(`[data-index="${seat.current}"] :is(.kc-cellopen,.ds-lrow)`)
    if (line) line.focus({ preventScroll: true })
    else rest()
  }
  const shut = () => { change({ editar: undefined, card: undefined }); sit() }
  useLayoutEffect(() => {
    if (full) return
    if (place.current && list.current) scroller(list.current)?.scrollTo({ top: place.current, behavior: 'instant' })
    place.current = 0
    if (seat.current >= 0 && lost()) sit() // voltou do editor em tela cheia
  }, [full, list])
  const here = loaded.find(({ item }) => openCard ? isCard(item) && item.card_id === openCard : item.note_id === editing)
  const near = (by: 1 | -1) => here && row(here.index + by)
  function move(by: 1 | -1) {
    const next = near(by)
    if (!next || !here) return
    edit(next, here.index + by)
    place.current = 0
    list.current?.querySelector(`[data-index="${here.index + by}"]`)?.scrollIntoView({ block: 'nearest' })
  }
  // O painel é remontado a cada card. Quem trocou pelo botão continua nele, para apertar de novo.
  const stepped = useRef<1 | -1>(undefined)
  const panes = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!stepped.current) return
    const button = panes.current?.querySelector<HTMLButtonElement>(`.kc-panelhead [data-step="${stepped.current}"]`)
    stepped.current = undefined
    if (button && !button.disabled) button.focus()
    else panes.current?.querySelector<HTMLElement>('.kc-panel')?.focus() // chegou à ponta da lista
  }, [editing, openCard])
  const stepper = (by: 1 | -1) => <IconButton icon={by < 0 ? 'up' : 'down'} label={by < 0 ? 'Card anterior' : 'Próximo card'} data-step={by} disabled={!near(by)} onClick={() => { stepped.current = by; move(by) }} />

  // ── seleção pelo dedo: segurar um item entra no modo; "Até aqui" fecha o intervalo ──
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
      const item = row(index)
      if (item && !picked.has(idOf(item))) toggle(index)
    }, HOLD_MS) }
    hold.current = grip
  }
  function drift(e: PointerEvent) {
    const grip = hold.current
    if (grip && Math.hypot(e.clientX - grip.x, e.clientY - grip.y) > SLOP) release()
  }
  /** Vem antes do clique da linha: Shift, Ctrl e o modo de seleção marcam o item em vez de abri-lo. */
  function click(e: MouseEvent, index: number) {
    if ((e.target as Element).closest('label,.ds-tgl,.kc-hit>.ds-btn')) return
    const held = hold.current?.done // soltar o dedo depois de segurar também gera um clique
    hold.current = undefined
    if (!held && !e.shiftKey && !e.ctrlKey && !e.metaKey && !touching) return
    e.preventDefault()
    e.stopPropagation()
    if (held || locked) return
    if (e.shiftKey) extend(index)
    else toggle(index)
  }

  // ── teclado: Ctrl+A marca todos, Esc limpa, Shift + setas estende, setas trocam o card aberto ──
  const keys = useRef<(e: KeyboardEvent) => void>(undefined)
  useLayoutEffect(() => {
    keys.current = e => {
      const target = e.target instanceof Element ? e.target : null
      // Dentro de um campo de texto, de uma janela ou de um menu, as teclas são deles.
      if (full || e.defaultPrevented || target?.closest('input:not([type=checkbox]),textarea,select,[contenteditable=true],[role=radiogroup]')
        || document.querySelector('[role="dialog"],[role="alertdialog"],[role="menu"]')) return
      if (e.key === 'Escape' && (picked.size || checking)) { e.preventDefault(); clear(); return }
      if (e.key === 'Escape' && editing) { e.preventDefault(); shut(); return }
      if (!total || locked) return
      if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === 'a') { e.preventDefault(); all(); return }
      if (e.ctrlKey || e.metaKey || e.altKey || (e.key !== 'ArrowDown' && e.key !== 'ArrowUp')) return
      const by = e.key === 'ArrowDown' ? 1 : -1
      if (!e.shiftKey) { if (editing) { e.preventDefault(); move(by) } return }
      e.preventDefault()
      const focused = target?.closest<HTMLElement>('[data-index]')?.dataset.index
      const index = step(by, focused === undefined ? undefined : +focused)
      // O foco acompanha a ponta do intervalo, e o navegador rola até ela.
      list.current?.querySelector<HTMLElement>(`[data-index="${index}"] input`)?.focus()
    }
  })
  useEffect(() => {
    const listen = (e: KeyboardEvent) => keys.current?.(e)
    window.addEventListener('keydown', listen)
    return () => window.removeEventListener('keydown', listen)
  }, [])

  const [drawer, setDrawer] = useState(false)
  const [setup, setSetup] = useState(false)
  const [menu, setMenu] = useState(false)
  const openRow = here && isCard(here.item) ? here.item : undefined
  if (full) return <NoteEditorScreen key={`${editing}.${openCard}`} noteId={editing} ord={openRow?.template_ord} onOpenNote={id => change({ editar: String(id), card: undefined }, false)} />

  const refused = found && isFinal(error) ? (error.message.startsWith('HTTP') ? 'Não entendi esta busca.' : error.message) : undefined
  const narrowed = !!q || active.length > 0
  const tree = <CardFilters facets={facets} failed={facetState.status === 'error'} onRetry={retryFacets} picks={picks} onPick={(section: Section, value) => change({ [section]: value })} />
  const lateral = beside && prefs.tree
  const gone = !!deckId && !deck
  const selection = picked.size > 0 || checking
  const nothing = !online ? <EmptyState icon="cards" title="Sem internet agora" hint="A lista de cards abre quando a conexão voltar. Você ainda pode revisar o que está no aparelho." />
    : deckState.status === 'loading' ? <LoadingState variant="stat" count={3} />
    : deckState.status === 'error' ? <ErrorState title="Não foi possível abrir os cards" onRetry={retryDecks} />
    : <EmptyState icon="cards" title="Este baralho não está mais aqui" hint="Ele pode ter sido apagado ou trocado de lugar." />

  return <Page full fill={wide} className="kc-browser">
    <div className="kc-row kc-top">
      <Button icon="left" variant="ghost" onClick={() => navigate('/kurisu/cards')}>Baralhos</Button>
      <h2>{deckId ? deckLabel(deck?.name ?? 'Cards') : 'Todos os cards'}</h2>
      {/* Fica aqui em cima: uma falha ou recarga da lista nunca tira o Desfazer da tela. */}
      <UndoButton hotkey />
    </div>
    {gone ? nothing : <>
      <div className="kc-tune">
        <Chip icon="filter" on={beside ? prefs.tree : active.length > 0} onClick={() => beside ? setPrefs({ tree: !prefs.tree }) : setDrawer(true)}>Filtros</Chip>
        <BrowserSearch value={q} decks={decks} tags={facets?.tags.map(t => t.name) ?? []} types={facets?.notetypes.map(t => t.name) ?? []} cards={[...new Set(facets?.notetypes.flatMap(t => t.cards.map(c => c.name)))]}
          refused={refused} onSearch={next => change({ q: next || undefined })} />
        <SegmentedControl label="Mostrar" value={mode} onChange={v => setPrefs({ mode: v })} options={[{ value: 'cards', label: 'Cards' }, { value: 'notes', label: 'Notas' }]} />
        <Button size="sm" icon="sort" onClick={() => setSetup(true)}>{table ? 'Colunas' : 'Ordenar'}</Button>
      </div>
      {active.length > 0 && <div className="kc-links" role="group" aria-label="Filtros ligados">{active.map(s => {
        const label = pickLabel(facets, s, picks[s]!)
        return <Chip key={s} on icon="close" aria-label={'Tirar o filtro ' + label} onClick={() => change({ [s]: undefined })}>{label}</Chip>
      })}</div>}
      {!online && <p role="status">Sem internet agora. Dá para ver a lista; mudar os cards, só quando a conexão voltar.</p>}
      <div className="kc-panes" ref={panes} data-tree={lateral} data-panel={roomy && !!editing}>
        {lateral && <aside className="kc-aside">{tree}</aside>}
        <div className="kc-main" ref={main} tabIndex={-1} role="region" aria-label="Lista de cards">
          {!found ? error ? <ErrorState title="Não foi possível abrir os cards" hint={isFinal(error) && !error.message.startsWith('HTTP') ? error.message : undefined} onRetry={retry} /> : <LoadingState variant="stat" count={3} /> : <>
            {!!error && !refused && <div className="kc-same" role="alert"><Icon name="info" size={16} /><p>{stale ? 'A lista não atualizou. Esta é a anterior, só para consulta.' : 'Parte da lista não carregou.'}</p><Button size="sm" icon="refresh" onClick={retry}>Tentar de novo</Button></div>}
            <div className="kc-row"><span role="status">{count(total, found.mode)}</span>
              {!table && total > 0 && <Button size="sm" variant="ghost" icon="check" disabled={locked || picked.size >= total} onClick={all}>Selecionar todos</Button>}</div>
            {!total ? <EmptyState icon="search" title={narrowed ? 'Nada com essa busca' : 'Nenhum card por aqui'} hint={narrowed ? 'Tente menos palavras ou tire um filtro.' : 'Os cards que você criar ou importar aparecem aqui.'}
              action={narrowed ? <Button onClick={reset}>Limpar busca</Button> : undefined} />
            : table ? <div className="kc-pane"><CardTable columns={columns} sort={{ sort, order }} body={list} total={total} first={first} last={last} at={i => row(i) as CardRow | undefined}
              onSort={by => setPrefs({ sort: by, order: by === sort && order === 'asc' ? 'desc' : 'asc' })}
              openId={openRow?.card_id} isOn={isOn} picked={picked} locked={locked} onPickAll={every} onPick={(i, shift) => shift ? extend(i) : toggle(i)} onRowClick={click} onOpen={edit}
              toggle={card => <Toggle label={'Ativo: ' + titleOf(card)} checked={isOn(card)} disabled={blocked || stale} onChange={v => turn(card, v)} />} /></div>
            : <div className={wide ? 'kc-pane' : undefined}><ul className="kc-hits" ref={list} style={{ height: total * ROW }}>{Array.from({ length: Math.max(0, last - first + 1) }, (_, i) => {
              const index = first + i
              const item = row(index)
              if (!item) return <li key={index} className="kc-hit" style={{ top: index * ROW }}><span className="ds-sk" aria-hidden="true" /></li>
              const title = titleOf(item)
              const marked = picked.has(idOf(item))
              return <li key={index} className="kc-hit" data-index={index} data-on={marked} data-off={isCard(item) && !isOn(item)} aria-setsize={total} aria-posinset={index + 1} style={{ top: index * ROW }}
                onPointerDown={e => press(e, index)} onPointerMove={drift} onPointerUp={release} onPointerCancel={release}
                onContextMenu={e => { if (hold.current) e.preventDefault() }} onClickCapture={e => click(e, index)}>
                <label><input type="checkbox" aria-label={'Selecionar ' + title} checked={marked} disabled={locked}
                  onChange={e => (e.nativeEvent as globalThis.MouseEvent).shiftKey ? extend(index) : toggle(index)} /></label>
                <ListRow hue={HUE} icon="cards" title={title} meta={isCard(item) ? `${item.card_type} · ${isOn(item) ? whenText(item) : 'Desativado'}` : noteText(item)} onOpen={() => edit(item, index)}
                  trailing={isCard(item) && item.flag > 0 && <span className="kc-flag" role="img" aria-label={'Bandeira ' + item.flag}><Icon name="flag" size={14} />{item.flag}</span>} />
                {touching ? !marked && <Button size="sm" disabled={locked} aria-label={'Até aqui: ' + title} onClick={() => extend(index)}>Até aqui</Button>
                  : isCard(item) && <Toggle label={'Ativo: ' + title} checked={isOn(item)} disabled={blocked || stale} onChange={v => turn(item, v)} />}
              </li>
            })}</ul></div>}
          </>}
          {selection && <div className="kc-bulk" role="group" aria-label="Ações da seleção">
            <div className="kc-row"><strong role="status">{checking ? 'Contando…' : `${fmtNumber(picked.size)} ${mode === 'notes' ? picked.size === 1 ? 'nota selecionada' : 'notas selecionadas' : picked.size === 1 ? 'selecionado' : 'selecionados'}`}</strong>
              <IconButton icon="close" label="Limpar seleção" onClick={clear} /></div>
            <div className="kc-iobar">
              <Button size="sm" disabled={locked || blocked} title={cardActions.off.hint} onClick={() => batch('off')}>Desativar</Button>
              <Button size="sm" disabled={locked || blocked} title={cardActions.on.hint} onClick={() => batch('on')}>Reativar</Button>
              <Button size="sm" disabled={locked || blocked} onClick={() => void start('move')}>Mover</Button>
              <Button size="sm" disabled={locked || blocked} onClick={() => void start('tags')}>Etiquetas</Button>
              <div className="ds-anchor"><IconButton icon="more" label="Mais ações" aria-haspopup="menu" aria-expanded={menu} disabled={locked || blocked} onClick={() => setMenu(!menu)} />
                {menu && <Menu label="Mais ações" onClose={() => setMenu(false)} items={[
                  // A bandeira é de cada card: só existe no modo Cards.
                  ...mode === 'cards' ? [{ id: 'flag', label: 'Bandeira', onSelect: () => void start('flag') }] : [],
                  { id: 'forget', label: cardActions.forget.label, onSelect: () => batch('forget') }, { id: 'delete', label: 'Apagar', onSelect: () => void start('delete') }]} />}</div>
            </div>
          </div>}
        </div>
        {roomy && editing && <NoteEditorScreen key={`${editing}.${openCard}`} noteId={editing} ord={openRow?.template_ord} onOpenNote={id => change({ editar: String(id), card: undefined }, false)}
          panel={{ onClose: shut, onChanged: refresh,
            tools: <><strong>{openRow?.card_type ?? 'Card'}</strong>{stepper(-1)}{stepper(1)}</>,
            info: openRow && <Details card={openRow} /> }} />}
      </div>
    </>}
    {drawer && !beside && <Sheet title="Filtros" onClose={() => setDrawer(false)} footer={<>
      <Button variant="ghost" disabled={!narrowed} onClick={reset}>Limpar tudo</Button><Button variant="primary" onClick={() => setDrawer(false)}>Ver {count(total, mode)}</Button></>}>{tree}</Sheet>}
    {setup && <Sheet title={table ? 'Colunas' : 'Ordenar'} onClose={() => setSetup(false)}><div className="kc-form">
      <Field label="Ordenar por">{control => <Select {...control} value={sort} onChange={e => setPrefs({ sort: e.target.value })}>{sortsFor(mode).map(c => <option key={c.id} value={c.sort}>{c.label}</option>)}</Select>}</Field>
      <SegmentedControl label="Direção" value={order} onChange={v => setPrefs({ order: v })} options={[{ value: 'asc', label: 'Crescente' }, { value: 'desc', label: 'Decrescente' }]} />
      {table && <section><h3>Mostrar na tabela</h3><div className="kc-links">{COLUMNS.map(c => <Chip key={c.id} on={columns.includes(c)} onClick={() => flipColumn(c.id)}>{c.label}</Chip>)}</div>
        <Button size="sm" variant="ghost" disabled={!prefs.columns} onClick={() => setPrefs({ columns: null })}>Voltar às colunas iniciais</Button></section>}
    </div></Sheet>}
    {task && <BulkModal kind={task.kind} mode={mode} filtered={narrowed} picked={task.picked} decks={decks} home={deckId ?? openRow?.deck_id} onClose={() => setTask(undefined)} onDone={refresh} />}
  </Page>
}

/** "Informações" do card aberto: só busca o histórico quando a pessoa abre. */
function Details({ card }: { card: CardRow }) {
  const [open, setOpen] = useState(false)
  return <details className="kc-glass kc-info" onToggle={e => { if (e.target === e.currentTarget) setOpen(e.currentTarget.open) }}><summary>Informações</summary>
    {open && <CardInfo cardId={card.card_id} where={deckLabel(card.deck_name) + ' · ' + card.notetype_name} tags={card.tags} />}</details>
}
