import { describe, expect, it } from 'vitest'
import { folderPalette, layoutGraph, nodeRadius, topFolder, type GraphEdge, type GraphNode } from './graphLayout'

const node = (id: string, degree = 1, center = false): GraphNode => ({ id, title: id.toUpperCase(), folder: '', degree, center })

describe('layoutGraph', () => {
  const nodes = ['a', 'b', 'c', 'd', 'e'].map((id) => node(id))
  const edges: GraphEdge[] = [{ source: 'a', target: 'b' }, { source: 'b', target: 'c' }, { source: 'c', target: 'd' }, { source: 'd', target: 'e' }]

  it('é determinístico: o mesmo grafo dá as mesmas posições', () => {
    expect(layoutGraph(nodes, edges, { width: 600, height: 400 })).toEqual(layoutGraph(nodes, edges, { width: 600, height: 400 }))
  })

  it('mantém todos os nós dentro da área e sem sobrepor no mesmo ponto', () => {
    const placed = layoutGraph(nodes, edges, { width: 600, height: 400 })
    for (const p of placed) {
      expect(p.x).toBeGreaterThanOrEqual(24); expect(p.x).toBeLessThanOrEqual(576)
      expect(p.y).toBeGreaterThanOrEqual(24); expect(p.y).toBeLessThanOrEqual(376)
    }
    const keys = new Set(placed.map((p) => `${Math.round(p.x)}:${Math.round(p.y)}`))
    expect(keys.size).toBe(placed.length)
  })

  it('o nó central fica no meio', () => {
    const placed = layoutGraph([node('a', 2, true), node('b'), node('c')], [{ source: 'a', target: 'b' }, { source: 'a', target: 'c' }], { width: 600, height: 400 })
    expect(placed[0]).toMatchObject({ id: 'a', x: 300, y: 200 })
  })

  it('grupos de notas ligadas entre si ficam separados dos outros grupos', () => {
    const two = ['a', 'b', 'c', 'd', 'e', 'f'].map((id) => node(id, 2))
    const tri: GraphEdge[] = [['a', 'b'], ['b', 'c'], ['a', 'c'], ['d', 'e'], ['e', 'f'], ['d', 'f']].map(([source, target]) => ({ source, target }))
    const placed = Object.fromEntries(layoutGraph(two, tri, { width: 600, height: 400 }).map((p) => [p.id, p]))
    const dist = (a: string, b: string) => Math.hypot(placed[a].x - placed[b].x, placed[a].y - placed[b].y)
    const within = [dist('a', 'b'), dist('b', 'c'), dist('a', 'c'), dist('d', 'e'), dist('e', 'f'), dist('d', 'f')]
    const across = ['a', 'b', 'c'].flatMap((x) => ['d', 'e', 'f'].map((y) => dist(x, y)))
    const mean = (xs: number[]) => xs.reduce((s, x) => s + x, 0) / xs.length
    expect(mean(within)).toBeLessThan(mean(across))
  })

  it('um grafo pequeno ocupa o quadro, não fica boiando no meio', () => {
    const small = ['a', 'b', 'c', 'd'].map((id) => node(id, 2))
    const e: GraphEdge[] = [{ source: 'a', target: 'b' }, { source: 'b', target: 'c' }, { source: 'c', target: 'd' }, { source: 'd', target: 'a' }]
    const placed = layoutGraph(small, e, { width: 1000, height: 660 })
    const xs = placed.map((p) => p.x); const ys = placed.map((p) => p.y)
    expect(Math.max(...xs) - Math.min(...xs)).toBeGreaterThan(1000 * 0.35)
    expect(Math.max(...ys) - Math.min(...ys)).toBeGreaterThan(660 * 0.35)
    for (const p of placed) { expect(p.x).toBeGreaterThanOrEqual(24); expect(p.x).toBeLessThanOrEqual(976); expect(p.y).toBeGreaterThanOrEqual(24); expect(p.y).toBeLessThanOrEqual(636) }
  })

  it('no grafo local o nó central continua no meio depois de ampliar', () => {
    const placed = layoutGraph([node('a', 2, true), node('b'), node('c')], [{ source: 'a', target: 'b' }, { source: 'a', target: 'c' }], { width: 1000, height: 660 })
    expect(placed[0]).toMatchObject({ id: 'a', x: 500, y: 330 })
  })

  it('grafo vazio e arestas para nós ausentes não quebram', () => {
    expect(layoutGraph([], [], { width: 100, height: 100 })).toEqual([])
    expect(layoutGraph([node('a')], [{ source: 'a', target: 'zzz' }], { width: 100, height: 100 })).toHaveLength(1)
  })

  it('o raio cresce com as ligações, com teto', () => {
    expect(nodeRadius(0)).toBeLessThan(nodeRadius(9))
    expect(nodeRadius(10_000)).toBeLessThanOrEqual(14)
    expect(nodeRadius(1, true)).toBeGreaterThan(nodeRadius(1))
  })
})

describe('folderPalette', () => {
  const n = (id: string, folder: string): GraphNode => ({ id, title: id, folder, degree: 1, center: false })

  it('agrupa pela pasta de primeiro nível; as mais cheias ganham as primeiras cores', () => {
    const palette = folderPalette([n('a', 'Livros'), n('b', 'Livros/Ficção'), n('c', 'Filmes'), n('d', ''), n('e', 'Livros')])
    expect(topFolder('Faculdade/Cálculo')).toBe('Faculdade')
    expect(palette.get('Livros')).toBe(0)
    expect(palette.get('Filmes')).toBe(1)
    expect(palette.has('')).toBe(false)
  })

  it('passou de 8 pastas, as menores ficam sem cor', () => {
    const nodes = Array.from({ length: 10 }, (_, i) => n(`n${i}`, `P${i}`))
    expect(folderPalette(nodes).size).toBe(8)
  })
})

it('distribui 400 notas e 150 tags sem perder o centro nem gerar coordenadas inválidas', () => {
  const notes = Array.from({ length: 400 }, (_, i) => node(String(i)))
  const tags = Array.from({ length: 150 }, (_, i) => ({ ...node('tag:' + i, i ? 3 : 400, !i), kind: 'tag' as const }))
  const edges = notes.flatMap(n => [tags[0], tags[1 + Number(n.id) % 149]].map(t => ({ source: n.id, target: t.id, kind: 'tag' as const })))
  const result = layoutGraph([...notes, ...tags], edges, { width: 360, height: 380 })
  expect(result[400]).toMatchObject({ x: 180, y: 190 })
  expect(result.every(p => p.x >= 24 && p.x <= 336 && p.y >= 24 && p.y <= 356)).toBe(true)
})

it('separa os pontos mesmo quando centenas de notas citam os mesmos centros', () => {
  const notes = Array.from({ length: 400 }, (_, i) => node(String(i)))
  const links = notes.slice(3).map((n, i) => ({ source: n.id, target: String(i % 3) }))
  const points = layoutGraph(notes, links, { width: 1100, height: 620 })
  const crowded = points.filter(a => points.some(b => a !== b && Math.hypot(a.x - b.x, a.y - b.y) < 10))
  expect(crowded.length).toBeLessThan(20)
})
