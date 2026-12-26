// Nome de uma tela pelo endereço, para quando ela não tem título próprio.

import { AGENTS } from '../design/core/agents'

/** Primeiro pedaço do caminho: `/kurisu/nota/1` → `kurisu`; `/` → `makima`. */
export const agentFromPath = (path: string): string => /^\/([\w-]+)/.exec(path)?.[1] ?? 'makima'

export const agentById = (id: string): string => AGENTS.find((a) => a.id === id)?.name ?? 'Makima'
