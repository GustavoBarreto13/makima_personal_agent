// Endpoints /api/series/* com tipos. As telas nunca fazem fetch direto.

import { api } from '../../lib/api'
import type { Change, Episode, MaiStatus, SearchResult, Series, SeriesDetail, StatsResponse, UpcomingEpisode, WatchLog } from './types'

const BASE = '/api/series'

/** O que uma sessão guarda. Na edição vai tudo, porque `null` apaga o campo. */
export interface LogBody {
  watched_date: string
  season_number: number | null
  ep_start: number | null
  ep_end: number | null
  rating: number | null
  review: string | null
}

export const maiApi = {
  // ── leitura ──
  search: (q: string) => api.get<{ results?: SearchResult[] }>(`${BASE}/search?q=${encodeURIComponent(q)}`).then((r) => r.results ?? []),
  list: () => api.get<{ series?: Series[] }>(`${BASE}?limit=500`).then((r) => r.series ?? []),
  detail: (id: string) => api.get<SeriesDetail>(`${BASE}/${id}`),
  episodes: (id: string, season: number) => api.get<{ episodes?: Episode[] }>(`${BASE}/${id}/seasons/${season}/episodes`).then((r) => r.episodes ?? []),
  diary: (limit = 1000) => api.get<{ logs?: WatchLog[] }>(`${BASE}/diary?limit=${limit}`).then((r) => r.logs ?? []),
  upcoming: () => api.get<{ upcoming?: UpcomingEpisode[] }>(`${BASE}/upcoming`).then((r) => r.upcoming ?? []),
  stats: (year: number) => api.get<StatsResponse>(`${BASE}/stats?year=${year}`),
  favorites: () => api.get<{ favorites?: Series[] }>(`${BASE}/favorites`).then((r) => r.favorites ?? []),

  // ── gravações com `previous` (Desfazer em `undo`) ──
  logWatch: (id: string, b: LogBody) => api.post<Change>(`${BASE}/${id}/log`, b),
  updateLog: (logId: string, b: LogBody) => api.patch<Change>(`${BASE}/logs/${logId}`, b),
  deleteLog: (logId: string) => api.del<Change>(`${BASE}/logs/${logId}`),
  startRewatch: (id: string) => api.post<Change>(`${BASE}/${id}/rewatch`, {}),
  cancelRewatch: (id: string) => api.del<Change>(`${BASE}/${id}/rewatch`),
  updateStatus: (id: string, status: MaiStatus) => api.patch<Change>(`${BASE}/${id}/status`, { status }),
  rate: (id: string, rating: number | null) => api.patch<Change>(`${BASE}/${id}/rating`, { rating }),
  /** Marcar vale até este episódio; desmarcar, dele em diante. */
  setEpisode: (id: string, season: number, ep: number, watched: boolean) => api.patch<Change>(`${BASE}/${id}/episodes/${season}/${ep}`, { watched }),
  setSeason: (id: string, season: number, watched: boolean) => api.patch<Change>(`${BASE}/${id}/seasons/${season}/watched`, { watched }),
  undo: (id: string, c: Change) => api.post(`${BASE}/${id}/undo`, { previous: c.previous, expected_updated_at: c.updated_at }),

  // ── outras gravações ──
  /** `restored`: tinha sido removida e voltou com o histórico. `already_exists`: já estava no catálogo, nada mudou. */
  add: (b: { tmdb_id?: number; title: string; status: MaiStatus }) => api.post<{ series_id?: string; restored?: boolean; already_exists?: boolean }>(BASE, b),
  remove: (id: string) => api.del(`${BASE}/${id}`),
  restore: (id: string) => api.post(`${BASE}/${id}/restore`, {}),
  sync: (id: string) => api.post(`${BASE}/${id}/sync-metadata`, {}),
  setFavorites: (ids: string[]) => api.put<{ previous?: string[] }>(`${BASE}/favorites`, { ids }),
}
