import { describe, expect, it } from 'vitest'
import { layoutGraph, nodeRadius, type GraphEdge, type GraphNode } from './graphLayout'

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
