// Cliente das rotas da busca global e dos itens fixados (/api/hub/search e /api/hub/pins). Componentes não chamam `fetch`.

import { api } from '../lib/api'
import { withHide } from '../native/protection'
import type { AgentId } from '../design/core/agents'
import type { IconName } from '../design/ui/icons'

/** Um item achado em algum agente. */
export interface SearchHit {
  /** `tipo:id`, único na lista inteira. */
  id: string
  /** Tipo do item: `task`, `note`, `trip`… */
  kind: string
  ref_id: string
  /** Nome do tipo na tela ("Notas"). */
  group: string
  agent: AgentId
  label: string
  /** Onde o item mora: lista, pasta, cidade, categoria. Pode vir vazio. */
  context: string
  icon: IconName
  href: string
  date: string | null
  pinnable: boolean
}

export interface SearchAnswer {
  q: string
  results: SearchHit[]
  /** Tipos que não responderam. O resto da busca vale. */
  errors: string[]
  /** Assunto de saúde: o aparelho não pode guardar esta busca nas recentes. */
  private: boolean
}

/** Atalho para um item, mostrado na busca, no Hoje e em Apps. */
export interface Pin {
  id: number
  kind: string
  ref_id: string
  agent: AgentId
  label: string
  icon: IconName
  href: string
  /** O item original foi apagado. */
  missing: boolean
}

export interface SearchFilter { agent?: string; kind?: string; since?: string; limit?: number }

export const searchApi = {
  search: (q: string, filter: SearchFilter = {}) => {
    const query = new URLSearchParams({ q })
    // Filtro vazio não vai no endereço: para o servidor, ausente quer dizer "todos".
    for (const [name, value] of Object.entries(filter)) if (value) query.set(name, String(value))
    return api.get<SearchAnswer>(withHide(`/api/hub/search?${query}`))
  },
  pins: () => api.get<Pin[]>(withHide('/api/hub/pins')),
  pin: (kind: string, ref_id: string) => api.post<Pin>('/api/hub/pins', { kind, ref_id }),
  unpin: (id: number) => api.del(`/api/hub/pins/${id}`),
  restore: (id: number) => api.post(`/api/hub/pins/${id}/restore`, {}),
  order: (ids: number[]) => api.put('/api/hub/pins/order', { ids }),
}
