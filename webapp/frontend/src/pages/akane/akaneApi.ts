// Wrapper tipado dos endpoints /api/movies/*. Componentes nunca fazem fetch direto.
// Usa api.* de lib/api.ts (já inclui credentials:'include').

import { api } from '../../lib/api'
import { normalizeDetail, normalizeEntry, normalizeHome, normalizeMovie } from './lib/normalize'
import type {
  DiaryEntry, FavoriteFilm, HeatmapDay, HomeData, Movie, MovieDetail, MovieList, MovieListDetail, StatsResponse, SyncResult,
  Tag, TmdbResult, WatchLocation,
} from './types'

interface Ok { status: 'ok'; message?: string; [k: string]: unknown }
/** Resposta de adicionar filme. `merged` = ele já existia (o servidor achou pelo título) e nada novo foi criado. */
interface AddResult { status: 'ok' | 'merged'; id?: string; message?: string }
/** O filme antes de um registro: volta ao servidor sem mudança quando a pessoa toca em Desfazer. */
export type PreviousFilm = Record<string, unknown>
/** O que uma mudança trocou (antes e depois). O servidor manda, e o Desfazer devolve sem mexer. Falta se foi gravada sem internet. */
export type Previous = Record<string, unknown>
/** Cópia do que foi apagado (lista ou item do Cofre), para o servidor recriar igual. */
export type Kept = Record<string, unknown>
interface Changed extends Ok { previous?: Previous }
interface Removed extends Ok { kept: Kept }
interface MovieResult { status: 'ok'; movie: Movie; previous?: Previous }

export interface WatchBody {
  watched_date?: string
  rating?: number | null
  review?: string | null
  tags?: string[]
  rewatch?: boolean | null
  source?: string
  companion_ids?: string[]
  watch_location_id?: string | null
}

/** Lista de filmes sem `null` nas colunas de array (ver lib/normalize.ts). */
const movies = (r: { status: 'ok'; movies: Movie[] }) => ({ ...r, movies: (r.movies ?? []).map(normalizeMovie) })

export const akaneApi = {
  // ── busca e catálogo ──
  tmdbSearch: (q: string) => api.get<{ status: 'ok'; results: TmdbResult[] }>(`/api/movies/tmdb/search?q=${encodeURIComponent(q)}`),
  list: () => api.get<{ status: 'ok'; movies: Movie[] }>('/api/movies').then(movies),
  watchlist: () => api.get<{ status: 'ok'; movies: Movie[] }>('/api/movies/watchlist').then(movies),
  diary: (limit = 500) => api.get<{ status: 'ok'; entries: DiaryEntry[] }>(`/api/movies/diary?limit=${limit}`).then((r) => ({ ...r, entries: (r.entries ?? []).map(normalizeEntry) })),
  detail: (id: string) => api.get<{ status: 'ok' } & MovieDetail>(`/api/movies/${id}`).then((r) => ({ ...r, ...normalizeDetail(r) })),

  // ── mutações do filme ──
  add: (body: { title?: string; tmdb_id?: number; status?: string; year?: number }) => api.post<AddResult>('/api/movies', body),
  logWatch: (movieId: string, body: WatchBody) => api.post<Ok & { diary_id?: string; previous?: PreviousFilm }>(`/api/movies/${movieId}/watch`, body),
  like: (movieId: string, liked: boolean) => api.patch<Ok>(`/api/movies/${movieId}/like`, { liked }),
  updateStatus: (movieId: string, status: string) => api.patch<Changed>(`/api/movies/${movieId}/status`, { status }),
  /** Desfaz uma mudança de situação, de dados ou de filme do TMDB. */
  undoChange: (movieId: string, previous: Previous) => api.post<Ok>(`/api/movies/${movieId}/undo`, { previous }),
  setNotes: (movieId: string, notes: string) => api.patch<Ok>(`/api/movies/${movieId}/notes`, { notes }),
  delete: (movieId: string) => api.del<Ok>(`/api/movies/${movieId}`),
  /** Devolve um filme excluído, com diário, listas, Cofre e vitrine. */
  restore: (movieId: string) => api.post<Ok>(`/api/movies/${movieId}/restore`, {}),
  refreshMetadata: (movieId: string, tmdbId?: number) => api.post<MovieResult>(`/api/movies/${movieId}/refresh-metadata`, { tmdb_id: tmdbId ?? null }),
  updateCatalog: (movieId: string, body: Partial<{ title: string; year: number; director: string[]; genres: string[]; runtime: number; overview: string }>) =>
    api.patch<MovieResult>(`/api/movies/${movieId}/catalog`, body),

  // ── sessões ──
  deleteDiary: (diaryId: string) => api.del<Ok>(`/api/movies/diary/${diaryId}`),
  /** Devolve uma sessão apagada, igual a como era. */
  restoreDiary: (diaryId: string) => api.post<Ok>(`/api/movies/diary/${diaryId}/restore`, {}),
  /** Desfaz um registro: tira a sessão e devolve o filme a como estava (Quero ver, nota e coração). */
  undoWatch: (diaryId: string, previous: PreviousFilm) => api.post<Ok>(`/api/movies/diary/${diaryId}/undo`, { previous }),
  updateDiaryEntry: (diaryId: string, body: Partial<{
    watched_date: string; rating: number; review: string; tags: string[]; rewatch: boolean; companion_ids: string[]; watch_location_id: string | null
  }>) => api.patch<Changed>(`/api/movies/diary/${diaryId}`, body),
  /** Desfaz a edição de uma sessão. */
  undoDiaryEdit: (diaryId: string, previous: Previous) => api.post<Ok>(`/api/movies/diary/${diaryId}/undo-edit`, { previous }),
  reorderDiary: (watchedDate: string, orderedIds: string[]) => api.patch<Ok>('/api/movies/diary/reorder', { watched_date: watchedDate, ordered_ids: orderedIds }),
  watchLocations: (q = '') => api.get<{ status: 'ok'; locations: WatchLocation[] }>(`/api/movies/watch-locations?q=${encodeURIComponent(q)}`),
  createWatchLocation: (name: string, kind: WatchLocation['kind']) =>
    api.post<{ status: 'ok'; location: WatchLocation; created: boolean }>('/api/movies/watch-locations', { name, kind }),
  /** Desfaz o cadastro de um local; o servidor recusa se alguma sessão já o usa. */
  deleteWatchLocation: (id: string) => api.del<Ok>(`/api/movies/watch-locations/${id}`),

  // ── agregações ──
  home: () => api.get<HomeData>('/api/movies/home').then((r) => ({ ...r, ...normalizeHome(r) })),
  heatmap: (year?: number) => api.get<{ status: 'ok'; year: number; days: HeatmapDay[] }>(`/api/movies/heatmap${year ? `?year=${year}` : ''}`),
  /** Estatísticas + Rewind no contrato StatsPayload (spec 072). */
  statsPayload: (year?: number, month?: number) => {
    const q = new URLSearchParams()
    if (year) q.set('year', String(year))
    if (month) q.set('month', String(month))
    const qs = q.toString()
    return api.get<StatsResponse>(`/api/movies/stats${qs ? `?${qs}` : ''}`)
  },
  setFavorites: (ids: string[]) => api.put<{ status: 'ok'; favorites: FavoriteFilm[] }>('/api/movies/favorites', { ids }),

  // ── listas e etiquetas ──
  lists: () => api.get<{ status: 'ok'; lists: MovieList[] }>('/api/movies/lists'),
  listDetail: (id: string) => api.get<{ status: 'ok' } & MovieListDetail>(`/api/movies/lists/${id}`),
  createList: (body: { name: string; description?: string; accent?: string; ranked?: boolean }) => api.post<Ok & { id?: string }>('/api/movies/lists', body),
  updateList: (id: string, body: Partial<{ name: string; description: string; accent: string; ranked: boolean }>) => api.patch<Ok>(`/api/movies/lists/${id}`, body),
  deleteList: (id: string) => api.del<Removed>(`/api/movies/lists/${id}`),
  restoreList: (id: string, kept: Kept) => api.post<Ok>(`/api/movies/lists/${id}/restore`, kept),
  addToList: (listId: string, movieId: string, position?: number) => api.post<Ok & { already?: boolean }>(`/api/movies/lists/${listId}/items`, { movie_id: movieId, position }),
  removeFromList: (listId: string, movieId: string) => api.del<Ok>(`/api/movies/lists/${listId}/items/${movieId}`),
  tags: () => api.get<{ status: 'ok'; tags: Tag[] }>('/api/movies/tags'),

  // ── Letterboxd e Cofre ──
  syncLetterboxd: () => api.post<SyncResult>('/api/movies/sync-letterboxd', {}),
  addVault: (movieId: string, body: { type: string; title: string; url?: string; source?: string }) => api.post<Ok & { id: string }>(`/api/movies/${movieId}/vault`, body),
  deleteVault: (vaultId: string) => api.del<Removed>(`/api/movies/vault/${vaultId}`),
  restoreVault: (vaultId: string, kept: Kept) => api.post<Ok>(`/api/movies/vault/${vaultId}/restore`, kept),
}
