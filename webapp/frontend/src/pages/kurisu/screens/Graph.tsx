// Grafo das notas: quem aponta para quem. Global (as notas mais ligadas) ou em volta de uma nota. Carregado sob demanda
// (o shell o importa com `lazy`), então o desenho e a disposição das forças não pesam no resto do Caderno.

import { useEffect, useMemo, useState } from 'react'
import { Button, EmptyState, ErrorState, LoadingState, Page, SectionHeader, SegmentedControl } from '../../../design'
import { fmtNumber } from '../../../design/core/format'
import { useKurisu } from '../context'
import { kurisuApi } from '../kurisuApi'
import { folderPalette, layoutGraph, nodeRadius, topFolder, type Placed } from '../lib/graphLayout'
import { useLoad } from '../lib/useLoad'

// Quantos "saltos" (ligações seguidas) a partir da nota central entram no grafo em volta de uma nota.
const DEPTHS = [{ value: '1', label: '1 salto' }, { value: '2', label: '2 saltos' }, { value: '3', label: '3 saltos' }]
/** Acima disso só os nós mais ligados (ou o selecionado) mostram o nome, para o desenho continuar legível. */
const LABEL_ALL_UP_TO = 40

/** Largura disponível do contêiner; arredondada para não recalcular a disposição a cada pixel do redimensionamento. */
// (o ref é uma função de callback, não um objeto: assim o efeito reage quando o elemento aparece ou troca)
function useWidth(): [(el: HTMLDivElement | null) => void, number] {
  const [el, setEl] = useState<HTMLDivElement | null>(null)
  // 720 é só o valor inicial, até o primeiro `clientWidth` real ser lido.
  const [width, setWidth] = useState(720)
  useEffect(() => {
    if (!el) return undefined
    const read = () => setWidth(Math.max(280, Math.round(el.clientWidth / 40) * 40))
    read()
    // Ambientes sem ResizeObserver (testes/jsdom) ficam com a largura lida uma vez.
    if (typeof ResizeObserver === 'undefined') return undefined
    const ro = new ResizeObserver(read)
    ro.observe(el)
    return () => ro.disconnect()
  }, [el])
  return [setEl, width]
}

/** Tela do grafo (export default porque o shell a importa com `lazy`). `graphFrom` na rota = nota central. */
export default function Graph() {
  const k = useKurisu()
  const from = k.route.graphFrom
  const [depth, setDepth] = useState(1)
  // Nota tocada: realça as ligações dela e esmaece o resto.
  const [picked, setPicked] = useState<string | null>(null)
  const [ref, width] = useWidth()
  const { state, retry } = useLoad(() => kurisuApi.graph(from, depth, k.prefs.space), [from, depth, k.rev, k.prefs.space])

  // Altura proporcional à largura, com limites para não ficar achatado no celular nem gigante no desktop.
  const height = Math.round(Math.min(620, Math.max(340, width * 0.66)))
  const data = state.status === 'ok' ? state.data : null
  // A disposição (forças) só roda quando os dados ou o tamanho mudam, não a cada toque.
  const placed = useMemo<Placed[]>(() => (data ? layoutGraph(data.nodes, data.edges, { width, height }) : []), [data, width, height])
  const byId = useMemo(() => new Map(placed.map((p) => [p.id, p])), [placed])
  // Cada pasta de topo ganha uma cor; a legenda embaixo usa a mesma paleta.
  const palette = useMemo(() => folderPalette(placed), [placed])
  const colorOf = (p: Placed) => palette.get(topFolder(p.folder))
  // Vizinhas diretas da nota tocada (as ligações valem nos dois sentidos).
  const neighbours = useMemo(() => {
    const set = new Set<string>()
    if (picked && data) for (const e of data.edges) { if (e.source === picked) set.add(e.target); if (e.target === picked) set.add(e.source) }
    return set
  }, [picked, data])

  // Voltar ao grafo global = rota sem `graphFrom`.
  const goGlobal = () => { setPicked(null); k.goto({ view: 'graph', filter: { kind: 'all' } }) }
  const goAround = (id: string) => { setPicked(null); k.goto({ view: 'graph', filter: { kind: 'all' }, graphFrom: id }) }
  // Rótulos: com poucos nós mostra todos; com muitos, só os mais ligados, o central, o tocado e os vizinhos.
  const showAll = (p: Placed) => (placed.length <= LABEL_ALL_UP_TO || p.degree >= 3 || p.center || p.id === picked || neighbours.has(p.id))
  const sel = picked ? byId.get(picked) : undefined

  // O corpo muda por estado: carregando → erro → vazio (sem nenhuma ligação) → grafo.
  let body: React.ReactNode
  if (state.status === 'loading') body = <LoadingState variant="stat" count={2} />
  else if (state.status === 'error') body = <ErrorState onRetry={retry} />
  else if (placed.length === 0 || (data && data.edges.length === 0 && !from)) {
    body = (
      <EmptyState icon="graph" title="Nenhuma nota ligada ainda"
        hint="Escreva [[Nome de outra nota]] em uma nota para ligá-la a outra. As ligações aparecem aqui." />
    )
  } else {
    body = (
      <>
        <div className="kr-graph" ref={ref}>
          <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} role="group" aria-label={`Grafo com ${placed.length} notas`}>
            <g className="kr-graph-edges">
              {data!.edges.map((e) => {
                const a = byId.get(e.source)
                const b = byId.get(e.target)
                if (!a || !b) return null
                const lit = picked !== null && (e.source === picked || e.target === picked)
                return <line key={`${e.source}>${e.target}`} x1={a.x} y1={a.y} x2={b.x} y2={b.y} className={lit ? 'kr-graph-edge kr-graph-edge-lit' : 'kr-graph-edge'} />
              })}
            </g>
            <g>
              {placed.map((p) => {
                const dim = picked !== null && p.id !== picked && !neighbours.has(p.id)
                const r = nodeRadius(p.degree, p.center)
                const tone = colorOf(p)
                return (
                  <g key={p.id} className={`kr-graph-node${tone !== undefined ? ` kr-gf${tone}` : ''}${p.center ? ' is-center' : ''}${p.id === picked ? ' is-picked' : ''}${dim ? ' is-dim' : ''}`}
                    role="button" tabIndex={0} aria-label={`${p.title}, ${p.degree} ${p.degree === 1 ? 'ligação' : 'ligações'}`} aria-pressed={p.id === picked}
                    onClick={() => setPicked(p.id === picked ? null : p.id)}
                    onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); setPicked(p.id === picked ? null : p.id) } }}>
                    <circle cx={p.x} cy={p.y} r={r} />
                    {showAll(p) && <text x={p.x} y={p.y + r + 13} textAnchor="middle">{p.title.length > 26 ? `${p.title.slice(0, 25)}…` : p.title}</text>}
                  </g>
                )
              })}
            </g>
          </svg>
        </div>
        {palette.size > 0 && (
          <ul className="kr-graph-legend" aria-label="Pastas">
            {[...palette.entries()].map(([folder, tone]) => (
              <li key={folder}><span className={`kr-graph-dot kr-gf${tone}`} aria-hidden="true" />{folder}</li>
            ))}
          </ul>
        )}
        {data?.truncated && <p className="kr-graph-note">Mostrando só as {fmtNumber(placed.length)} notas mais ligadas.</p>}
        <div className="kr-graph-pick" aria-live="polite">
          {sel ? (
            <>
              <div className="kr-graph-pick-text">
                <strong>{sel.title}</strong>
                <span>{sel.folder || 'Raiz'} · {sel.degree} {sel.degree === 1 ? 'ligação' : 'ligações'}</span>
              </div>
              <Button size="sm" variant="primary" icon="journal" onClick={() => k.openNote(sel.id)}>Abrir nota</Button>
              {sel.id !== from && <Button size="sm" icon="graph" onClick={() => goAround(sel.id)}>Ver em volta</Button>}
            </>
          ) : <span className="kr-graph-hint">Toque em uma nota para ver as ligações dela.</span>}
        </div>
      </>
    )
  }

  const around = data && from ? data.nodes.find((n) => n.id === from)?.title : undefined
  return (
    <Page>
      <SectionHeader title={from ? `Em volta de “${around ?? 'uma nota'}”` : 'Todas as ligações'}
        action={(
          <div className="kr-graph-tools">
            {from && <SegmentedControl label="Saltos" value={String(depth)} options={DEPTHS} onChange={(v) => setDepth(Number(v))} />}
            {from && <Button size="sm" variant="ghost" onClick={goGlobal}>Ver tudo</Button>}
          </div>
        )} />
      {body}
    </Page>
  )
}
