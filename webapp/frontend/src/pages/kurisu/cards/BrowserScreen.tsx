import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { Button, Chip, EmptyState, ErrorState, Icon, IconButton, ListRow, LoadingState, Menu, Page, SegmentedControl, Select, fmtDate, fmtNumber, isoDate, toast, usePrefs } from '../../../design'
import { getAgent } from '../../../design/core/agents'
import { useLoad } from '../lib/useLoad'
import { cardsApi, type BrowserQuery, type Deck, type Row } from './api/cardsApi'
import { BrowserFilters, BrowserSearch } from './BrowserSearch'
import { BulkModal, ONE_BY_ONE, type BulkKind, type Pick, type Picked } from './BulkModal'
import NoteEditorScreen from './NoteEditorScreen'
import { isFinal, useUndo } from './undo'
import { UndoButton } from './UndoButton'
import { ROW, useBrowser, useWindow } from './useBrowser'
import './cards.css'

const HUE = getAgent('kurisu').hue
const NONE: Picked = new Map()
const SETTLE_MS = 80
const MAX_PICK = 50_000 // teto do servidor para uma ação
const PICK_PAGE = 1000 // maior página que o servidor entrega
const NO_DECKS: Deck[] = []
const sorts: Record<string, [label: string, sort: BrowserQuery['sort'], order: BrowserQuery['order']]> = {
  recent: ['Mais novos', 'created', 'desc'], old: ['Mais antigos', 'created', 'asc'], text: ['Texto, A a Z', 'sort_field', 'asc'],
  due: ['Próxima revisão', 'due', 'asc'], deck: ['Baralho', 'deck', 'asc'], lapses: ['Mais esquecidos', 'lapses', 'desc'], hard: ['Mais difíceis', 'difficulty', 'desc'],
}
const states: Record<string, string> = { new: 'Novo', learn: 'Aprendendo', day_learn: 'Aprendendo', review: 'Em revisão', suspended: 'Suspenso', user_buried: 'Enterrado', sched_buried: 'Enterrado' }
const count = (n: number, mode: BrowserQuery['mode']) => `${fmtNumber(n)} ${mode === 'notes' ? (n === 1 ? 'nota' : 'notas') : n === 1 ? 'card' : 'cards'}`
const idOf = (row: Row) => 'card_id' in row ? row.card_id : row.note_id
const pickOf = (row: Row): Pick => ({ note: row.note_id, cards: 'card_id' in row ? [row.card_id] : row.card_ids })
/** Tudo que bate com a busca. Em Notas, cada nota traz só os cards dela que bateram. Para quando `live` diz que não interessa mais. */
async function everything(query: BrowserQuery, total: number, live: () => boolean): Promise<{ picked: Picked; all: number }> {
  if (query.mode === 'cards' && total > ONE_BY_ONE) {
    const { ids, total: all } = await cardsApi.browserIds(query)
    return { picked: new Map(ids.map(id => [id, { cards: [id] }])), all }
  }
  const picked = new Map<number, Pick>()
  let cards = 0
  for (let offset = 0; ; offset += PICK_PAGE) {
    const { rows, total: all } = await cardsApi.browser({ ...query, limit: PICK_PAGE, offset })
    for (const row of rows) {
      const pick = pickOf(row)
      cards += pick.cards.length
      if (cards > MAX_PICK) return { picked, all }
      picked.set(idOf(row), pick)
    }
    if (rows.length < PICK_PAGE || offset + PICK_PAGE >= all || !live()) return { picked, all }
  }
}
const deckLabel = (name: string) => name.split('::').join(' / ')
function about(row: Row) {
  const [where, what] = 'card_id' in row
    ? [deckLabel(row.deck_name), row.queue === 'review' && row.due_at ? 'Revisar em ' + fmtDate(isoDate(new Date(row.due_at))) : states[row.queue] ?? row.queue]
    : [row.deck_names.map(deckLabel).join(', '), count(row.card_count, 'cards')]
  return [what, where, ...row.tags.map(t => '#' + t)].join(' · ')
}

/** Navegador de cards: `/kurisu/cards/navegar?q=`. O editor abre por cima (`?editar=<nota>`) sem perder a seleção. */
export default function BrowserScreen() {
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const q = params.get('q') ?? ''
  const editing = Number(params.get('editar')) || undefined
  const [prefs, setPrefs] = usePrefs('kurisu.cards.browser', { mode: 'cards' as BrowserQuery['mode'], sort: 'recent' })
  const { mode } = prefs
  const [, sort, order] = sorts[prefs.sort] ?? sorts.recent
  const { undone, edits } = useUndo()
  const [changes, setChanges] = useState(0)
  const stamp = [undone, edits, changes, !editing].join()
  const { found, stale, error, row, tags, need, retry } = useBrowser({ q, mode, sort, order }, stamp)
  const { state } = useLoad(() => cardsApi.decks().then(r => r.decks), [])
  const decks = state.status === 'ok' ? state.data : NO_DECKS
  const total = found?.total ?? 0
  const { list, first, last } = useWindow(editing ? -1 : total)
  // Uma rolagem longa passa por muitas páginas: só pedimos onde ela para.
  useEffect(() => {
    if (last < first) return
    const timer = setTimeout(() => need(first, last), SETTLE_MS)
    return () => clearTimeout(timer)
  }, [first, last, need, found])

  // ── seleção ──
  const [picked, setPicked] = useState(NONE)
  const [checking, setChecking] = useState(false)
  const [filters, setFilters] = useState(false)
  const [menu, setMenu] = useState(false)
  const [task, setTask] = useState<BulkKind>()
  const anchor = useRef<number>(undefined) // última linha marcada, para o Shift
  // Só o pedido de seleção mais recente vale: trocar a busca, limpar ou mudar algo descarta a resposta dos anteriores.
  const job = useRef(0)
  function clear() {
    job.current++
    setChecking(false)
    setPicked(NONE)
    anchor.current = undefined
  }
  useEffect(clear, [q, mode])
  // Depois de uma mudança, um item pode ter saído da busca: ele sai da seleção, para nenhuma ação atingir o que não se vê.
  const seen = useRef(stamp)
  useEffect(() => {
    if (seen.current === stamp) return
    seen.current = stamp
    anchor.current = undefined
    const mine = ++job.current
    const live = () => mine === job.current
    setChecking(picked.size > 0)
    if (!picked.size) return
    // Sempre por card: uma nota pode continuar na busca com menos cards.
    cardsApi.browserIds({ q, mode: 'cards', sort, order }).then(({ ids }) => {
      const here = new Set(ids)
      if (live()) setPicked(old => new Map([...old].map(([id, p]) => [id, { ...p, cards: p.cards.filter(c => here.has(c)) }] as const).filter(([, p]) => p.cards.length)))
    }).catch(() => { if (live()) setPicked(NONE) }).finally(() => { if (live()) setChecking(false) })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [stamp])
  function toggle(index: number, item: Row, range: boolean) {
    const next = new Map(picked)
    const from = anchor.current
    anchor.current = index
    if (range && from !== undefined) {
      const rows = Array.from({ length: Math.abs(index - from) + 1 }, (_, i) => row(Math.min(index, from) + i))
      if (rows.every(r => r !== undefined)) {
        rows.forEach(r => next.set(idOf(r), pickOf(r)))
        return setPicked(next)
      }
      toast('Parte do intervalo ainda não carregou. Marquei só este.')
      next.set(idOf(item), pickOf(item))
    } else if (!next.delete(idOf(item))) next.set(idOf(item), pickOf(item))
    setPicked(next)
  }
  async function pickAll() {
    const mine = ++job.current
    const live = () => mine === job.current
    setChecking(true)
    try {
      const { picked: next, all } = await everything({ q, mode, sort, order }, total, live)
      if (!live()) return
      setPicked(next)
      if (all > next.size) toast(`Selecionei os primeiros ${fmtNumber(next.size)}, o limite de uma vez.`)
    } catch { if (live()) toast('Não foi possível selecionar todos. Tente de novo.') }
    finally { if (live()) setChecking(false) }
  }

  const search = (next: string) => setParams(next ? { q: next } : {}, { replace: true })
  // Ao voltar do editor, a lista reabre no mesmo lugar.
  const place = useRef(0)
  function edit(id: number) {
    place.current = list.current?.closest('.ds-content')?.scrollTop ?? 0
    setParams({ ...q && { q }, editar: String(id) })
  }
  useLayoutEffect(() => {
    if (editing) return
    const area = list.current?.closest('.ds-content')
    if (area && place.current) area.scrollTo({ top: place.current, behavior: 'instant' })
    place.current = 0
  }, [editing, list])
  if (editing) return <NoteEditorScreen key={editing} noteId={editing} onOpenNote={edit} />

  const refused = found && isFinal(error) ? (error.message.startsWith('HTTP') ? 'Não entendi esta busca.' : error.message) : undefined
  const used = ['is', 'deck', 'flag', 'tag'].some(key => new RegExp(`(^|[\\s(-])${key}:`, 'i').test(q))
  const start = (kind: BulkKind) => () => setTask(kind)
  return <Page className="kc-browser">
    <div className="kc-row">
      <Button icon="left" variant="ghost" onClick={() => navigate('/kurisu/cards')}>Baralhos</Button>
      <UndoButton hotkey />
    </div>
    <h2>Buscar cards</h2>
    <BrowserSearch value={q} decks={decks} tags={tags} refused={refused} onSearch={search} />
    <div className="kc-tune">
      <Chip icon="filter" on={used} onClick={() => setFilters(true)}>Filtros</Chip>
      <SegmentedControl label="Mostrar" value={mode} onChange={v => setPrefs({ mode: v })} options={[{ value: 'cards', label: 'Cards' }, { value: 'notes', label: 'Notas' }]} />
      <Select aria-label="Ordenar" value={prefs.sort} onChange={e => setPrefs({ sort: e.target.value })}>{Object.entries(sorts).map(([id, [label]]) => <option key={id} value={id}>{label}</option>)}</Select>
    </div>
    {!found ? (error ? <ErrorState title="Não foi possível abrir os cards" hint={isFinal(error) && !error.message.startsWith('HTTP') ? error.message : undefined} onRetry={retry} /> : <LoadingState variant="stat" count={3} />) : <>
      {!!error && !refused && <div className="kc-same" role="alert"><Icon name="info" size={16} /><p>{stale ? 'A nova busca não carregou. Esta é a lista anterior, só para consulta.' : 'Parte da lista não carregou.'}</p><Button size="sm" icon="refresh" onClick={retry}>Tentar de novo</Button></div>}
      {!total ? <EmptyState icon="search" title={q ? 'Nada com essa busca' : 'Nenhum card por aqui'} hint={q ? 'Tente menos palavras ou tire um filtro.' : 'Crie um card ou importe um arquivo em Baralhos.'}
        action={q ? <Button onClick={() => search('')}>Limpar busca</Button> : undefined} /> : <>
        <div className="kc-row"><span role="status">{count(total, found.mode)}</span>
          <Button size="sm" variant="ghost" icon="check" disabled={checking || stale || picked.size >= total} onClick={() => void pickAll()}>Selecionar todos</Button></div>
        <ul className="kc-hits" ref={list} style={{ height: total * ROW }}>{Array.from({ length: Math.max(0, last - first + 1) }, (_, i) => {
          const index = first + i
          const item = row(index)
          const title = item && (item.sort_field.trim() || 'Sem texto')
          return <li key={index} className="kc-hit" aria-setsize={total} aria-posinset={index + 1} data-on={!!item && picked.has(idOf(item))} style={{ top: index * ROW }}>{item ? <>
            <label><input type="checkbox" aria-label={'Selecionar ' + title} checked={picked.has(idOf(item))} disabled={checking || stale}
              onChange={e => toggle(index, item, (e.nativeEvent as MouseEvent).shiftKey)} /></label>
            <ListRow hue={HUE} icon="cards" title={title!} meta={about(item)} onOpen={() => edit(item.note_id)}
              trailing={'flag' in item && item.flag > 0 && <span className="kc-flag" role="img" aria-label={'Bandeira ' + item.flag}><Icon name="flag" size={14} />{item.flag}</span>} />
          </> : <span className="ds-sk" aria-hidden="true" />}</li>
        })}</ul>
      </>}
    </>}
    {picked.size > 0 && <div className="kc-bulk" role="group" aria-label="Ações da seleção">
      <div className="kc-row"><strong role="status">{count(picked.size, mode)}</strong><IconButton icon="close" label="Limpar seleção" onClick={clear} /></div>
      <div className="kc-iobar">
        <Button size="sm" icon="cards" disabled={checking} onClick={start('move')}>Mover</Button>
        <Button size="sm" icon="tag" disabled={checking} onClick={start('tags')}>Etiquetas</Button>
        <Button size="sm" icon="flag" disabled={checking || mode === 'notes'} title={mode === 'notes' ? 'A bandeira é de cada card. Mude para Cards.' : undefined} onClick={start('flag')}>Bandeira</Button>
        <div className="ds-anchor"><IconButton icon="more" label="Mais ações" aria-haspopup="menu" aria-expanded={menu} disabled={checking} onClick={() => setMenu(!menu)} />
          {menu && <Menu label="Mais ações" onClose={() => setMenu(false)} items={[
            { id: 'suspend', label: 'Suspender', onSelect: start('suspend') }, { id: 'resume', label: 'Reativar', onSelect: start('resume') }, { id: 'delete', label: 'Apagar', onSelect: start('delete') }]} />}</div>
      </div>
    </div>}
    {filters && <BrowserFilters q={q} decks={decks} tags={tags} onSearch={search} onClose={() => setFilters(false)} />}
    {task && <BulkModal kind={task} mode={mode} filtered={!!q} picked={picked} decks={decks} onClose={() => setTask(undefined)} onDone={() => setChanges(n => n + 1)} />}
  </Page>
}
