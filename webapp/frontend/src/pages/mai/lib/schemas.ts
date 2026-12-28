// Busca, filtros e ordenações de cada coleção da Mai (useCollection guarda a escolha por `scope`).

import { defineCollection, type CollectionSchema } from '../../../design/core/collection'
import { MONTHS_LONG } from '../../../design/core/format'
import type { Series, WatchLog } from '../types'
import { progressOf } from './log'
import { STATUS, STATUS_ORDER } from './status'

export type SeriesSort = 'updated' | 'rating' | 'title' | 'progress' | 'year'

/** Opções de um filtro: sem repetir, sem vazios, em ordem alfabética. */
const options = (values: (string | null)[]) => [...new Set(values.filter((v): v is string => !!v))].sort((a, b) => a.localeCompare(b, 'pt-BR')).map((value) => ({ value }))
const search = (s: Series) => [s.title, s.title_original ?? '', s.network ?? '', ...(s.genres ?? [])]

/** Catálogo inteiro (`queue` = false) ou só a fila de "Quero assistir". */
export function makeSeriesSchema(all: Series[], sortBy: SeriesSort | 'added', queue = false): CollectionSchema<Series> {
  return defineCollection<Series>({
    ...(queue ? { scope: 'mai:querover' } : { scope: 'mai:series' }),
    search,
    facets: [
      ...(queue ? [] : [
        { kind: 'enum' as const, id: 'status', label: 'Situação', get: (s: Series) => s.status, options: STATUS_ORDER.map((v) => ({ value: v, label: STATUS[v].label })) },
        { kind: 'flag' as const, id: 'rewatching', label: 'Reassistindo agora', get: (s: Series) => !!s.is_rewatching },
        { kind: 'range' as const, id: 'rating', label: 'Nota mínima', get: (s: Series) => s.rating, min: 0.5, max: 5, step: 0.5, display: 'stars' as const },
      ]),
      { kind: 'tags', id: 'genre', label: 'Gênero', get: (s) => s.genres ?? [] },
      { kind: 'enum', id: 'network', label: 'Canal', get: (s) => s.network ?? '', options: options(all.map((s) => s.network)) },
      { kind: 'dateRange', id: 'added', label: 'Adicionada em', get: (s) => s.created_at.slice(0, 10), buckets: ['last30', 'last90', 'thisYear', 'all'], defaultBucket: 'all' },
    ],
    groups: [
      ...(queue ? [] : [{ id: 'status', label: 'Situação', key: (s: Series) => STATUS[s.status].label }]),
      { id: 'network', label: 'Canal', key: (s) => s.network || 'Sem canal' },
    ],
    sorts: [
      { id: 'updated', label: 'Atualizada', value: (s) => s.updated_at },
      { id: 'added', label: 'Adicionada', value: (s) => s.created_at },
      { id: 'title', label: 'Título', value: (s) => s.title.toLowerCase() },
      { id: 'year', label: 'Estreia', value: (s) => s.first_air_date ?? '' },
      ...(queue
        ? [{ id: 'episodes', label: 'Nº de episódios', value: (s: Series) => s.episodes_count ?? 0 }]
        : [{ id: 'rating', label: 'Nota', value: (s: Series) => s.rating ?? 0 }, { id: 'progress', label: 'Progresso', value: (s: Series) => progressOf(s) ?? 0 }]),
    ],
    defaults: { groupBy: 'none', sortBy, dir: sortBy === 'title' ? 'asc' : 'desc' },
  })
}

export const DIARY_SCHEMA = defineCollection<WatchLog>({
  scope: 'mai:diario',
  search: (l) => [l.series_title ?? '', l.review ?? ''],
  facets: [
    { kind: 'flag', id: 'rewatch', label: 'Só reassistidas', get: (l) => !!l.is_rewatch },
    { kind: 'range', id: 'rating', label: 'Nota mínima', get: (l) => l.rating, min: 0.5, max: 5, step: 0.5, display: 'stars' },
    { kind: 'dateRange', id: 'date', label: 'Período', get: (l) => l.watched_date, buckets: ['last7', 'last30', 'last90', 'thisYear', 'all'], defaultBucket: 'all' },
  ],
  groups: [
    { id: 'month', label: 'Mês', key: (l) => `${MONTHS_LONG[Number(l.watched_date.slice(5, 7)) - 1]} de ${l.watched_date.slice(0, 4)}` },
    { id: 'series', label: 'Série', key: (l) => l.series_title ?? '' },
  ],
  sorts: [
    { id: 'date', label: 'Data', value: (l) => l.watched_date },
    { id: 'rating', label: 'Nota', value: (l) => l.rating ?? 0 },
    { id: 'title', label: 'Título', value: (l) => (l.series_title ?? '').toLowerCase() },
    { id: 'episodes', label: 'Episódios na sessão', value: (l) => l.episodes_count ?? 0 },
  ],
  defaults: { groupBy: 'month', sortBy: 'date', dir: 'desc' },
})
