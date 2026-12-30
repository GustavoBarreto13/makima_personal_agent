import { useEffect, useMemo, useState } from 'react'
import { Button, EmptyState, ErrorState, FilterBar, FilterGroup, FilterLink, FilterSplit, Input, LoadingState, Page, SectionHeader, SegmentedControl, Slider, toast, useFilterPanel } from '../../../design'
import { useKurisu } from '../context'
import { useLoad } from '../lib/useLoad'
import { kurisuApi } from '../kurisuApi'
import type { GraphMode, GraphPayload, TreeNode } from '../types'
import type { GraphNode } from '../lib/graphLayout'
import { webStorage } from '../../../design/headless/web'
import { controls, defaults, readPrefs, type GraphPrefs } from '../lib/graphPrefs'
import { StarMap } from './StarMap'

const modes = [{ value: 'all', label: 'Tudo' }, { value: 'notes', label: 'Notas' }, { value: 'tags', label: 'Tags' }]
const depths = [1, 2, 3].map(n => ({ value: String(n), label: n === 1 ? '1 salto' : n + ' saltos' }))
const all = { kind: 'all' } as const
const isTag = (n: GraphNode) => n.kind === 'tag'
const normalize = (s: string) => s.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase()

export default function Graph() {
  const k = useKurisu()
  const { graphFrom, graphTag } = k.route
  const [choice, setChoice] = useState<GraphMode>('all')
  const [depth, setDepth] = useState(1)
  const mode = graphTag && choice === 'notes' ? 'all' : choice
  const [full, setFull] = useState(false)
  useEffect(() => {
    if (!full) return
    const escape = (e: KeyboardEvent) => { if (e.key === 'Escape') setFull(false) }
    window.addEventListener('keydown', escape)
    return () => window.removeEventListener('keydown', escape)
  }, [full])
  return <Page full className={'kr-graph-page' + (full ? ' is-full' : '')}>
    <div className="kr-graph-tools">
      <SegmentedControl label="Ligações" options={modes} value={mode} onChange={v => {
        if (graphTag && v === 'notes') k.goto({ view: 'graph', filter: all })
        setChoice(v as GraphMode)
      }} />
      {(graphFrom || graphTag) && <>
        <SegmentedControl label="Saltos" options={depths} value={String(depth)} onChange={v => setDepth(Number(v))} />
        <Button size="sm" variant="ghost" onClick={() => k.goto({ view: 'graph', filter: all })}>Ver tudo</Button>
      </>}
      <Button className="kr-graph-expand" size="sm" aria-pressed={full} onClick={() => setFull(!full)}>
        {full ? 'Sair da tela cheia' : 'Tela cheia'}
      </Button>
    </div>
    <GraphQuery key={JSON.stringify([graphFrom, graphTag, mode, depth, k.prefs.space])} mode={mode} depth={depth} />
  </Page>
}

const emptyGraph: GraphPayload = { status: 'ok', scope: 'global', nodes: [], edges: [], truncated: false }
function folderPaths(nodes: TreeNode[]): string[] {
  return nodes.flatMap(n => [n.path, ...folderPaths(n.children)])
}

function GraphQuery({ mode, depth }: { mode: GraphMode; depth: number }) {
  const k = useKurisu()
  const { graphFrom, graphTag } = k.route
  const key = 'kurisu.graph.v2.' + k.prefs.space
  const [prefs, setPrefs] = useState(() => readPrefs(key))
  const panel = useFilterPanel('kurisu')
  useEffect(() => { webStorage.set(key, JSON.stringify(prefs)) }, [key, prefs])
  const { single } = prefs
  const [query, setQuery] = useState('')
  const [picked, pick] = useState<string>()
  const folder = prefs.folder
  const { state, retry } = useLoad(async () => {
    const data = await kurisuApi.graph(graphFrom, depth, k.prefs.space, mode, graphTag, folder ? folder.slice(1) : undefined)
    return { data, folder }
  }, [k.rev, folder])
  const data = state.status === 'ok' && state.data.folder === folder ? state.data.data : emptyGraph
  const center = data.nodes.find(n => n.center)
  // O grafo global pode omitir pastas inteiras. A árvore já respeita o espaço ativo.
  const folders = new Set(k.tree ? folderPaths(k.tree.folders) : data.nodes.filter(n => !isTag(n)).map(n => n.folder))
  if (k.tree?.counts.root) folders.add('')
  if (folder) folders.add(folder.slice(1))
  const topics = data.nodes.filter(isTag).sort((a, b) => a.title.localeCompare(b.title, 'pt-BR'))
  const tag = topics.some(t => t.id === prefs.tag) ? prefs.tag : ''
  const graph = useMemo(() => {
    const members = new Set(data.edges.filter(e => e.target === tag).map(e => e.source))
    const notes = new Set(data.nodes.filter(n => !isTag(n) && (n.center || !tag || members.has(n.id))).map(n => n.id))
    const attached = new Set(data.edges.filter(e => notes.has(e.source)).map(e => e.target))
    const ids = new Set(data.nodes.filter(n => isTag(n) && (n.center || (attached.has(n.id) && (single || n.degree > 1 || n.id === tag)))).map(n => n.id))
    const edges = data.edges.filter(e => notes.has(e.source) && (notes.has(e.target) || ids.has(e.target)))
    const linked = new Set(edges.flatMap(e => [e.source, e.target]))
    const nodes = data.nodes.filter(n => ids.has(n.id) || (notes.has(n.id) && (n.center || linked.has(n.id) || folder || single && data.truncated)))
    return { ...data, nodes, edges }
  }, [data, folder, single, tag])
  if (state.status === 'loading') return <LoadingState variant="stat" count={2} />
  if (state.status === 'error') return <ErrorState onRetry={retry} />
  const matches = query.trim() ? graph.nodes.filter(n => normalize(n.title).includes(normalize(query.trim()))) : []
  const sel = graph.nodes.find(n => n.id === picked)
  const choose = (id?: string) => { pick(id); setQuery('') }
  const tags = graph.nodes.filter(isTag).length
  // ── filtros do mapa: escolher um solta o ponto selecionado, que pode ter saído da vista ──
  const set = (next: Partial<GraphPrefs>) => { setPrefs(p => ({ ...p, ...next })); choose() }
  // Tirar filtros ou voltar ao padrão tem Desfazer.
  const drop = (next: Partial<GraphPrefs>, message: string) => { set(next); toast(message, { undo: () => set(prefs) }) }
  const names = { folder: folder.slice(1) || 'Raiz', tag: topics.find(t => t.id === tag)?.title ?? '', single: 'Sem tags únicas' }
  const active = [folder && 'folder', tag && 'tag', !single && mode !== 'notes' && 'single'].filter(Boolean) as (keyof typeof names)[]
  const chips = active.map(id => ({ key: id, label: names[id], onRemove: () => drop({ [id]: defaults[id] }, `Filtro “${names[id]}” removido.`) }))
  const clear = () => drop({ folder: '', tag: '', single: true }, 'Filtros limpos.')
  const filters = <>
    <FilterGroup single startOpen label="Pasta" selected={[folder]} summary={folder && names.folder}
      options={[{ value: '', label: 'Todas as pastas' }, ...[...folders].sort().map(f => ({ value: '/' + f, label: f || 'Raiz' }))]}
      onToggle={value => set({ folder: value, tag: '' })} />
    {mode !== 'notes' && <>
      <FilterGroup single startOpen={!panel.narrow} label="Tag" selected={[tag]} summary={names.tag}
        options={[{ value: '', label: 'Todas as tags' }, ...topics.map(t => ({ value: t.id, label: t.title }))]} onToggle={value => set({ tag: value })} />
      <FilterGroup label="Mais" options={[{ value: 'single', label: 'Esconder tags de uma nota só' }]} selected={single ? [] : ['single']} onToggle={() => set({ single: !single })} />
    </>}
    <FilterGroup label="Aparência do mapa">
      <div className="kr-graph-look">{controls.map(([name, label, min, max]) => <Slider key={name} label={label} min={min} max={max}
        step={5} value={prefs[name]} format={n => n + '%'} onChange={n => setPrefs({ ...prefs, [name]: n })} />)}</div>
      <FilterLink onClick={() => drop(defaults, 'Mapa de volta ao padrão.')}>Restaurar padrão</FilterLink>
    </FilterGroup>
  </>
  return <>
    {center && <SectionHeader title={'Em volta de “' + center.title + '”'} />}
    <div className="kr-graph-tools">
      <div className="kr-graph-search">
        <Input type="search" aria-label="Buscar no mapa" placeholder="Buscar no mapa" value={query}
          onChange={e => setQuery(e.target.value)} onKeyDown={e => {
            if (e.key === 'Escape') setQuery('')
            if (e.key === 'Enter' && matches.length) choose(matches[0].id)
          }} />
        {query.trim() && <div className="kr-graph-results">
          {matches.length ? matches.map(n => <Button key={n.id} variant="ghost" onClick={() => choose(n.id)}>{n.title} {n.folder && ' · ' + n.folder}</Button>) : 'Nenhum resultado neste mapa'}
        </div>}
      </div>
    </div>
    <FilterBar panel={panel} chips={chips} onClear={clear} />
    <FilterSplit panel={panel} className="kr-graph-workspace" action="Ver o mapa" filters={filters}>
      <div className="kr-graph-frame">
        {data === emptyGraph ? <LoadingState variant="stat" count={2} /> :
          !folder && !data.nodes.length ? <EmptyState icon="graph" title="Nenhuma nota ligada ainda"
            hint={mode === 'tags' ? 'Adicione uma #tag ao texto de uma nota.' : 'Use [[Nome de outra nota]] para criar uma ligação.'} /> :
          graph.nodes.length ? <StarMap prefs={prefs} graph={graph} picked={sel?.id} choose={choose} /> :
          <EmptyState icon="graph" title="Os filtros esconderam tudo" hint="Tire um deles ou limpe para ver o mapa de novo." action={<Button onClick={clear}>Limpar filtros</Button>} />}
        {sel && <Details node={sel} graph={graph} choose={choose} />}
      </div>
    </FilterSplit>
    <p className="kr-graph-note">{folder && (folder.slice(1) || 'Raiz') + ' · '}{graph.nodes.length - tags} {graph.nodes.length - tags === 1 ? 'nota' : 'notas'} · {tags} {tags === 1 ? 'tag' : 'tags'} · {graph.edges.length} {graph.edges.length === 1 ? 'ligação visível' : 'ligações visíveis'}</p>
    {data.truncated && <p className="kr-graph-note">Mostrando só as {data.nodes.filter(n => !isTag(n)).length} notas mais ligadas do recorte. Algumas notas ou tags ficaram de fora.</p>}
  </>
}

function Details({ node, graph, choose }: { node: GraphNode; graph: GraphPayload; choose: (id?: string) => void }) {
  const k = useKurisu()
  const tag = isTag(node)
  const name = node.title.slice(1)
  const incoming = graph.edges.filter(e => e.target === node.id)
  const outgoing = graph.edges.filter(e => e.source === node.id)
  const members = new Set(incoming.map(e => e.source))
  const topics = new Set(outgoing.filter(e => e.kind === 'tag').map(e => e.target))
  const links = new Set(outgoing.filter(e => e.kind !== 'tag').map(e => e.target))
  const shared = new Map<string, number>()
  for (const e of graph.edges) {
    if (e.kind !== 'tag' || !(tag ? members.has(e.source) : topics.has(e.target))) continue
    const id = tag ? e.target : e.source
    if (id !== node.id) shared.set(id, (shared.get(id) ?? 0) + 1)
  }
  function group(label: string, ids: Set<string>, rank = false) {
    const list = graph.nodes.filter(n => ids.has(n.id))
    if (rank) list.sort((a, b) => shared.get(b.id)! - shared.get(a.id)!)
    return list.length > 0 && <section>
      <strong>{label}</strong>
      {list.map(n => <Button key={n.id} variant="ghost" size="sm" onClick={() => choose(n.id)}>
        {n.title}{rank && ' · ' + shared.get(n.id)}
      </Button>)}
    </section>
  }
  return <aside className="kr-graph-details" aria-label="Detalhes da seleção" aria-live="polite" key={node.id}>
    <div className="kr-graph-tools"><strong>{node.title}</strong>
      <Button size="sm" variant="ghost" aria-label="Fechar detalhes" onClick={() => choose()}>×</Button></div>
    <span>{tag ? 'Tag' : node.folder || 'Raiz'} · {incoming.length + outgoing.length} de {node.degree} {tag ? 'notas' : 'ligações'} no mapa</span>
    <div className="kr-graph-tools">
      <Button size="sm" variant="primary" onClick={() => tag ? k.goto({ view: 'notes', filter: { kind: 'tag', path: name } }) : k.openNote(node.id)}>
        {tag ? 'Ver notas da tag' : 'Abrir nota'}
      </Button>
      {!node.center && <Button size="sm" onClick={() => k.goto({ view: 'graph', filter: all, ...(tag ? { graphTag: name } : { graphFrom: node.id }) })}>
        {tag ? 'Explorar constelação' : 'Ver em volta'}
      </Button>}
    </div>
    {group(tag ? 'Notas com esta tag' : 'Mencionada por', members)}
    {group('Menciona', links)}
    {group('Tags', topics)}
    {group(tag ? 'Tags em conjunto' : 'Notas com tags em comum', new Set(shared.keys()), true)}
  </aside>
}
