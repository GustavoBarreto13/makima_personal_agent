// Busca, filtros e ordenações da lista de viagens (useCollection guarda a escolha por `scope`).

import { defineCollection, type CollectionSchema } from '../../../design/core/collection'
import { diffDays } from '../../../design/core/format'
import type { Trip } from '../types'
import { PROFILE_LABEL, STATUS_LABEL } from './trips'

const options = (labels: Record<string, string>) => Object.entries(labels).map(([value, label]) => ({ value, label }))

export const makeTripsSchema = (trips: Trip[]): CollectionSchema<Trip> => defineCollection<Trip>({
  scope: 'yato:viagens',
  search: (t) => [t.title ?? '', t.city, t.state_uf, t.notes ?? ''],
  facets: [
    { kind: 'enum', id: 'status', label: 'Situação', get: (t) => t.status, options: options(STATUS_LABEL) },
    { kind: 'enum', id: 'uf', label: 'Estado', get: (t) => t.state_uf, options: [...new Set(trips.map((t) => t.state_uf))].sort().map((value) => ({ value })) },
    { kind: 'enum', id: 'profile', label: 'Perfil', get: (t) => t.profile, options: options(PROFILE_LABEL) },
    { kind: 'dateRange', id: 'start', label: 'Ida', get: (t) => t.start_date, buckets: ['last90', 'thisYear', 'all'], defaultBucket: 'all' },
  ],
  groups: [
    { id: 'year', label: 'Ano', key: (t) => t.start_date.slice(0, 4) },
    { id: 'status', label: 'Situação', key: (t) => STATUS_LABEL[t.status] },
  ],
  sorts: [
    { id: 'start', label: 'Data de ida', value: (t) => t.start_date },
    { id: 'city', label: 'Cidade', value: (t) => t.city.toLowerCase() },
    { id: 'days', label: 'Duração', value: (t) => diffDays(t.start_date, t.end_date) },
  ],
  defaults: { groupBy: 'year', sortBy: 'start', dir: 'desc' },
})
