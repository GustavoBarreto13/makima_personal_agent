import { useEffect, useMemo, useRef, useState, type PointerEvent } from 'react'
import { Button } from '../../../design'
import type { GraphPrefs } from '../lib/graphPrefs'
import type { GraphPayload } from '../types'
import { folderPalette, layoutGraph, nodeRadius, topFolder, type Placed } from '../lib/graphLayout'

type Point = { x: number; y: number }
const initial = { x: 0, y: 0, z: 1 }
type Dot = Placed & { r: number }
const distance = (a: Point, b: Point) => Math.hypot(a.x - b.x, a.y - b.y)

function zoom(camera: typeof initial, anchor: Point, factor: number) {
  const z = Math.max(.5, Math.min(12, camera.z * factor))
  return { z, x: anchor.x - (anchor.x - camera.x) * z / camera.z, y: anchor.y - (anchor.y - camera.y) * z / camera.z }
}

function useLayout(graph: GraphPayload, width: number, height: number, { spacing, repulsion }: GraphPrefs) {
  const [placed, setPlaced] = useState<Placed[]>([])
  useEffect(() => {
    const options = { width, height, spacing, repulsion }
    const fallback = () => setPlaced(layoutGraph(graph.nodes, graph.edges, options))
    if (typeof Worker === 'undefined') return fallback()
    const worker = new Worker(new URL('../lib/graph.worker.ts', import.meta.url), { type: 'module' })
    worker.onmessage = e => setPlaced(e.data)
    worker.onerror = fallback
    const timer = window.setTimeout(() => worker.postMessage({ nodes: graph.nodes, edges: graph.edges, ...options }), 90)
    return () => { clearTimeout(timer); worker.terminate() }
  }, [graph, width, height, spacing, repulsion])
  return placed
}

// Reserva o espaço dos títulos em pixels de tela, priorizando seleção e vizinhos.
function labels(points: Dot[], active: string | undefined, near: Set<string>, width: number, height: number, density: number, zoom: number) {
  const result = new Map<string, { text: string; offset: number; left: number }>()
  // Ao investigar uma nota, os pontos esmaecidos não disputam espaço com seus vizinhos.
  const visible = active ? points.filter(p => p.id === active || near.has(p.id)) : points
  const boxes = visible.map(p => ({ x: p.x, y: p.y, w: p.r, h: p.r }))
  const budget = Math.ceil(width * height * density * Math.min(3, zoom) / 1500000)
  const score = (p: Placed) => p.id === active ? Infinity : (near.has(p.id) ? 10000 : 0) + (p.center ? 5000 : 0) + p.degree
  for (const p of [...visible].sort((a, b) => score(b) - score(a))) {
    if (p.x < 0 || p.x > width || p.y < 0 || p.y > height) continue
    if (p.id !== active && (!density || result.size >= budget && !near.has(p.id))) continue
    const max = p.id === active ? 32 : Math.min(28, Math.round(13 + zoom * 3))
    const text = p.title.length > max ? p.title.slice(0, max - 1) + '…' : p.title
    const w = Math.min(width / 2, text.length * 3.65 + 5)
    const dy = p.r + 12
    const dx = p.r + w + 4
    const candidates = [[0, dy], [0, -dy], [dx, 0], [-dx, 0], [dx * .75, dy], [-dx * .75, -dy]]
    for (const [left, offset] of candidates) {
      const x = Math.max(w, Math.min(width - w, p.x + left))
      const y = p.y + offset
      if (y < 10 || y > height - 10 || boxes.some(b => Math.abs(b.x - x) < b.w + w && Math.abs(b.y - y) < b.h + 8)) continue
      boxes.push({ x, y, w, h: 9 })
      result.set(p.id, { text, offset, left: x - p.x })
      break
    }
  }
  return result
}

export function StarMap({ graph, picked, choose, prefs }: { prefs: GraphPrefs; graph: GraphPayload; picked?: string; choose: (id?: string) => void }) {
  const layer = useRef<SVGGElement>(null)
  const svg = useRef<SVGSVGElement>(null)
  const [width, setWidth] = useState(720)
  const [height, setHeight] = useState(510)
  const [camera, setCamera] = useState(initial)
  const [hover, setHover] = useState<string>()
  const [moved, setMoved] = useState<Record<string, Point>>({})
  const placed = useLayout(graph, width, height, prefs)
  const palette = useMemo(() => folderPalette(placed), [placed])
  const pointers = useRef(new Map<number, Point>())
  const drag = useRef<{ start: Point; id?: string; moved: boolean } | undefined>(undefined)
  const active = picked ?? hover
  const near = useMemo(() => {
    const ids = new Set<string>()
    for (const e of graph.edges) {
      if (e.source === active) ids.add(e.target)
      if (e.target === active) ids.add(e.source)
    }
    return ids
  }, [active, graph])
  const inspected = picked && hover && near.has(hover) ? hover : undefined
  const origin = { x: width / 2, y: height / 2 }
  useEffect(() => {
    const el = svg.current!
    const wheel = (e: WheelEvent) => {
      e.preventDefault()
      const rect = el.getBoundingClientRect()
      setCamera(c => zoom(c, { x: e.clientX - rect.left, y: e.clientY - rect.top }, Math.exp(-e.deltaY * .002)))
    }
    el.addEventListener('wheel', wheel, { passive: false })
    const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(() => {
      setWidth(Math.max(240, Math.round(el.clientWidth)))
      setHeight(Math.max(200, Math.round(el.clientHeight)))
    })
    observer?.observe(el)
    return () => { observer?.disconnect(); el.removeEventListener('wheel', wheel) }
  }, [])
  useEffect(() => {
    setMoved({})
    setCamera(initial)
    setHover(undefined)
  }, [placed])
  useEffect(() => {
    const p = placed.find(n => n.id === picked)
    if (!p) return
    setHover(undefined)
    const panel = window.innerWidth > 800 ? Math.min(310, width * .35) : 0
    const pos = moved[p.id] ?? p
    const x = (width - panel) / 2 - pos.x * camera.z
    const y = height / 2 - pos.y * camera.z
    setCamera({ x, y, z: camera.z })
    if (layer.current?.animate && !window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      const ms = parseFloat(getComputedStyle(layer.current).getPropertyValue('--ds-dur-fast'))
      const motion = layer.current.animate([{ transform: `translate(${camera.x - x}px,${camera.y - y}px)` }, { transform: 'none' }],
        { duration: ms || 0, easing: 'ease-out' })
      return () => motion.cancel()
    }
    // Arrastar um nó não deve recentralizar a câmera.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [picked, placed, width, height])

  function down(e: PointerEvent<SVGSVGElement>) {
    const start = { x: e.clientX, y: e.clientY }
    pointers.current.set(e.pointerId, start)
    const target = (e.target as Element).closest('[data-node]')
    drag.current = { start, id: target?.getAttribute('data-node') ?? undefined, moved: pointers.current.size > 1 }
    e.currentTarget.setPointerCapture?.(e.pointerId)
  }
  function move(e: PointerEvent<SVGSVGElement>) {
    const prev = pointers.current.get(e.pointerId)
    const d = drag.current
    if (!prev || !d) return
    const next = { x: e.clientX, y: e.clientY }
    if (!d.moved && distance(next, d.start) < 4) return
    d.moved = true
    const other = [...pointers.current.values()].find(p => p !== prev)
    pointers.current.set(e.pointerId, next)
    const dx = next.x - prev.x, dy = next.y - prev.y
    if (other) {
      d.id = undefined
      const rect = e.currentTarget.getBoundingClientRect()
      const anchor = { x: other.x - rect.left, y: other.y - rect.top }
      setCamera(c => zoom(c, anchor, distance(next, other) / Math.max(1, distance(prev, other))))
    } else if (d.id) {
      const p = placed.find(n => n.id === d.id)
      if (!p) return
      setMoved(m => ({ ...m, [p.id]: { x: (m[p.id] ?? p).x + dx / camera.z, y: (m[p.id] ?? p).y + dy / camera.z } }))
    } else setCamera(c => ({ ...c, x: c.x + dx, y: c.y + dy }))
  }
  // Agrega os segmentos passivos por tipo para evitar milhares de elementos SVG.
  const scale = Math.min(1, Math.sqrt(width * height / Math.max(1, placed.length)) / 27)
  const points = placed.map(p => {
    const pos = moved[p.id] ?? p
    const focused = p.id === active || (inspected ? p.id === inspected : near.has(p.id))
    const r = Math.max(1.5, nodeRadius(p.degree, p.center) * .49 * prefs.size / 100 * scale * Math.min(1.6, Math.sqrt(camera.z)))
    return { ...p, r: focused ? Math.max(4, r * 1.25) : r, x: pos.x * camera.z + camera.x, y: pos.y * camera.z + camera.y }
  })
  const byId = new Map(points.map(p => [p.id, p]))
  const captions = labels(points, active, inspected ? new Set([inspected]) : near, width, height, prefs.titles, camera.z)
  const paths = { tag: '', link: '' }
  const highlighted = []
  for (const edge of graph.edges) {
    const a = byId.get(edge.source), b = byId.get(edge.target)
    if (!a || !b) continue
    if ((active === a.id || active === b.id) && (!inspected || inspected === a.id || inspected === b.id)) highlighted.push(edge)
    else paths[edge.kind ?? 'link'] += `M${a.x.toFixed(1)} ${a.y.toFixed(1)}L${b.x.toFixed(1)} ${b.y.toFixed(1)}`
  }
  return <div className="kr-graph">
    <div className="kr-graph-zoom">
      <Button size="sm" aria-label="Diminuir zoom" onClick={() => setCamera(c => zoom(c, origin, .8))}>−</Button>
      <Button size="sm" onClick={() => { setCamera(initial); setMoved({}); choose() }}>Enquadrar</Button>
      <span>{Math.round(camera.z * 100)}%</span>
      <Button size="sm" aria-label="Aumentar zoom" onClick={() => setCamera(c => zoom(c, origin, 1.25))}>+</Button>
    </div>
    <svg ref={svg} width="100%" viewBox={`0 0 ${width} ${height}`} role="group" aria-label="Mapa de notas e tags"
      onPointerDown={down} onPointerMove={move}
      onPointerCancel={e => pointers.current.delete(e.pointerId)}
      onPointerUp={e => {
        pointers.current.delete(e.pointerId)
        const d = drag.current
        if (d && !d.moved) choose(d.id === picked ? undefined : d.id)
      }}
      onKeyDown={e => { if (e.key === 'Escape') choose() }}>
      <defs>
        <radialGradient id="kr-halo">
          <stop stopColor="var(--ds-white)" stopOpacity=".6" />
          <stop offset="1" stopColor="var(--ds-white)" stopOpacity="0" />
        </radialGradient>
        <marker id="kr-arrow" markerWidth="5" markerHeight="5" refX="3" refY="3" orient="auto">
          <path d="M0 0L6 3L0 6Z" fill="var(--ds-accent)" />
        </marker>
      </defs>
      <g ref={layer}>
      <g className={'kr-graph-edge' + (active ? ' is-dim' : '')} fill="none" style={{ strokeOpacity: prefs.lines / 100 }}>
        <path d={paths.link} />
        <path d={paths.tag} strokeDasharray="4 5" />
      </g>
      {highlighted.map(e => {
        const a = byId.get(e.source), b = byId.get(e.target)
        if (!a || !b) return null
        const arrow = e.kind !== 'tag'
        // Setas afastadas do centro continuam distintas mesmo com muitos backlinks.
        const mid = arrow && distance(a, b) > 22
        return <polyline key={a.id + '>' + b.id} className="kr-graph-edge is-lit" fill="none"
          points={`${a.x},${a.y} ${a.x * .4 + b.x * .6},${a.y * .4 + b.y * .6} ${b.x},${b.y}`}
          strokeDasharray={arrow ? undefined : '4 5'} markerMid={mid ? 'url(#kr-arrow)' : undefined} />
      })}
      {points.map(p => {
        const tone = palette.get(topFolder(p.folder))
        const r = p.r, caption = captions.get(p.id)
        const dim = active && p.id !== active && (inspected ? inspected !== p.id : !near.has(p.id))
        const tag = p.kind === 'tag'
        return <g key={p.id} data-node={p.id} transform={`translate(${p.x} ${p.y})`}
          className={`kr-graph-node ${tag ? 'is-tag' : tone === undefined ? '' : 'kr-gf' + tone}${dim ? ' is-dim' : ''}`}
          role="button" tabIndex={0} aria-label={`${p.title}, ${p.degree} ${p.degree === 1 ? 'ligação' : 'ligações'}`} aria-pressed={picked === p.id}
          onMouseEnter={() => { if (!pointers.current.size) setHover(p.id) }} onMouseLeave={() => setHover(undefined)}
          onFocus={() => {
            setHover(p.id)
            if (p.x < 10 || p.x > width - 10 || p.y < 10 || p.y > height - 10) {
              setCamera(c => ({ ...c, x: c.x + width / 2 - p.x, y: c.y + height / 2 - p.y }))
            }
          }} onBlur={() => setHover(undefined)}
          onClick={e => { if (!e.detail) choose(p.id === picked ? undefined : p.id) }}
          onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); choose(p.id === picked ? undefined : p.id) } }}>
          <title>{p.title}</title>
          <circle r={Math.max(r, Math.min(12, scale * 8 * camera.z))} fill="transparent" />
          <g pointerEvents="none" opacity={p.id === active ? 1 : prefs.glow / 100}>
            <circle r={r * 3} fill="url(#kr-halo)" opacity=".34" />
            <circle r={r * 2.3} fill="currentColor" opacity=".09" />
            <circle r={r * 1.5} fill="currentColor" opacity=".17" />
          </g>
          {(p.center || picked === p.id) && <circle r={r + 6} fill="none" stroke="currentColor" strokeDasharray={picked === p.id ? undefined : '2 3'} />}
          {tag ? <path d={`M0 ${-r-2} L${r+2} 0 L0 ${r+2} L${-r-2} 0Z`} fill="currentColor" /> : <circle r={r} fill="currentColor" />}
          {r > 3.5 && <circle r={r * .35} fill="var(--ds-white)" />}
          {caption && <text x={caption.left} y={caption.offset} dominantBaseline="central" textAnchor="middle">{caption.text}</text>}
        </g>
      })}
      </g>
    </svg>
    <ul className="kr-graph-legend" aria-label="Legenda">
      {graph.edges.some(e => e.kind !== 'tag') && <li><i />Citação</li>}
      {graph.edges.some(e => e.kind === 'tag') && <li><i className="is-tag" />Tag</li>}
      {[...palette].map(([folder, tone]) => <li key={folder}><span className={'kr-graph-dot kr-gf' + tone} />{folder}</li>)}
    </ul>
  </div>
}
