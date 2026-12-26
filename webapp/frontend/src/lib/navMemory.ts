// Onde a pessoa estava em cada agente: a última tela e o quanto ela tinha rolado.
//
// Vive só na memória da página. Fechar o app começa do zero, e sair da conta apaga tudo (`forgetPlaces`).

import { AGENTS, type AgentId } from '../design/core/agents'

/** Linha que estava no topo de uma nota: `pos` no texto e quantos px ela já tinha subido. Sem linha, vale `top`. */
export interface NoteSpot { top: number; pos: number | null; offset: number }

const paths = new Map<AgentId, string>()
const scrolls = new Map<string, number>()
/** Rolagem das notas do Caderno, por nota: o editor tem rolagem própria, fora da área de conteúdo comum. */
export const noteSpots = new Map<string, NoteSpot>()

/** Agente dono de um endereço ('/nami/cartoes' → 'nami'); a home é da Makima. */
export function agentOf(path: string): AgentId | null {
  const first = '/' + (path.split(/[/?#]/)[1] ?? '')
  return AGENTS.find((a) => a.route === first)?.id ?? null
}

/** Guarda a última tela de um agente e a rolagem dela. */
export function remember(agent: AgentId, path: string, scroll: number): void {
  paths.set(agent, path)
  scrolls.set(path, scroll)
}

/** Última tela aberta do agente nesta sessão (`null` se ele ainda não foi aberto). */
export const lastPath = (agent: AgentId): string | null => paths.get(agent) ?? null

/** Rolagem guardada de uma tela. */
export const scrollOf = (path: string): number => scrolls.get(path) ?? 0

/** Esquece tudo (ao sair da conta). */
export function forgetPlaces(): void {
  paths.clear()
  scrolls.clear()
  noteSpots.clear()
}
