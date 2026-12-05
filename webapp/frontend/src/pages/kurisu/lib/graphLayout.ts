// Disposição do grafo de notas: simulação de forças simples e DETERMINÍSTICA (sem Math.random), em TS puro.
// Repulsão entre todos os pares, mola nas arestas e gravidade leve para o centro. Roda em passos fixos antes de
// desenhar (não anima): o resultado é sempre o mesmo para o mesmo grafo, então a tela não "pula" a cada visita.

export interface GraphNode { id: string; title: string; folder: string; degree: number; center: boolean }
export interface GraphEdge { source: string; target: string }
export interface Placed extends GraphNode { x: number; y: number }

export interface LayoutOptions { width: number; height: number; steps?: number }

/** Número pseudo-aleatório estável a partir de um texto (posição inicial reprodutível). */
function hash01(text: string, salt: number): number {
  let h = 2166136261 ^ salt
  for (let i = 0; i < text.length; i++) { h ^= text.charCodeAt(i); h = Math.imul(h, 16777619) }
  return ((h >>> 0) % 10000) / 10000
}

/**
 * Posiciona os nós dentro de `width × height`. O nó central (grafo local) fica no meio. Para grafos grandes
 * (centenas de nós) os passos caem sozinhos para o custo continuar abaixo de ~20 ms por passo.
 */
export function layoutGraph(nodes: GraphNode[], edges: GraphEdge[], { width, height, steps = 220 }: LayoutOptions): Placed[] {
  const n = nodes.length
  if (n === 0) return []
  const cx = width / 2
  const cy = height / 2
  const index = new Map(nodes.map((node, i) => [node.id, i]))
  const px = new Float64Array(n)
  const py = new Float64Array(n)
  nodes.forEach((node, i) => {
    const angle = hash01(node.id, 1) * Math.PI * 2
    const radius = (0.15 + 0.35 * hash01(node.id, 2)) * Math.min(width, height)
    px[i] = cx + Math.cos(angle) * radius
    py[i] = cy + Math.sin(angle) * radius
  })
  const links = edges
    .map((e) => [index.get(e.source), index.get(e.target)] as const)
    .filter((l): l is readonly [number, number] => l[0] !== undefined && l[1] !== undefined)

  // Distância "de repouso" da mola cresce com a área disponível e encolhe com o número de nós.
  const rest = Math.min(130, Math.max(28, Math.sqrt((width * height) / n) * 0.7))
  const repel = rest * rest * 0.08
  const total = n > 250 ? Math.min(steps, 120) : steps
  const fx = new Float64Array(n)
  const fy = new Float64Array(n)

  for (let step = 0; step < total; step++) {
    const cool = 1 - step / total
    fx.fill(0)
    fy.fill(0)
    for (let i = 0; i < n; i++) {
      for (let j = i + 1; j < n; j++) {
        let dx = px[i] - px[j]
        let dy = py[i] - py[j]
        let d2 = dx * dx + dy * dy
        if (d2 < 0.01) { dx = hash01(nodes[i].id, 3 + step) - 0.5; dy = hash01(nodes[j].id, 4 + step) - 0.5; d2 = dx * dx + dy * dy + 0.01 }
        const f = repel / Math.sqrt(d2)
        const d = Math.sqrt(d2)
        fx[i] += (dx / d) * f; fy[i] += (dy / d) * f
        fx[j] -= (dx / d) * f; fy[j] -= (dy / d) * f
      }
    }
    for (const [a, b] of links) {
      const dx = px[b] - px[a]
      const dy = py[b] - py[a]
      const d = Math.sqrt(dx * dx + dy * dy) || 0.01
      const f = (d - rest) * 0.14
      fx[a] += (dx / d) * f; fy[a] += (dy / d) * f
      fx[b] -= (dx / d) * f; fy[b] -= (dy / d) * f
    }
    const limit = 12 * cool + 0.5
    for (let i = 0; i < n; i++) {
      fx[i] += (cx - px[i]) * 0.012
      fy[i] += (cy - py[i]) * 0.012
      const mag = Math.sqrt(fx[i] * fx[i] + fy[i] * fy[i]) || 1
      const move = Math.min(mag, limit)
      px[i] += (fx[i] / mag) * move
      py[i] += (fy[i] / mag) * move
    }
  }

  const pad = 24
  return nodes.map((node, i) => {
    if (node.center) return { ...node, x: cx, y: cy }
    return { ...node, x: Math.min(width - pad, Math.max(pad, px[i])), y: Math.min(height - pad, Math.max(pad, py[i])) }
  })
}

/** Raio do círculo de um nó: cresce devagar com o número de ligações. */
export function nodeRadius(degree: number, center = false): number {
  return (center ? 9 : 5) + Math.min(9, Math.sqrt(Math.max(0, degree)) * 1.6)
}
