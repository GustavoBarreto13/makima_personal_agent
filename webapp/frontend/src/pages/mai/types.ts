// Formatos que o servidor devolve em /api/series/* (agents/mai/tools.py), sem conversão.

/** Situação da série para a pessoa (`series.status`). */
export type MaiStatus = 'quero_assistir' | 'assistindo' | 'concluida' | 'pausada' | 'abandonada'

/** Telas da Mai; `detail` é uma série aberta. */
export type MaiView = 'home' | 'catalog' | 'diary' | 'watchlist' | 'upcoming' | 'stats' | 'detail'

/** Tela aberta e o parâmetro dela (série, ou a situação já filtrada no Catálogo). */
export interface NavState { view: MaiView; param: string | null }

export interface Series {
  id: string
  tmdb_id: number | null
  title: string
  title_original: string | null
  first_air_date: string | null
  last_air_date: string | null
  /** 'no_ar' | 'finalizada' | 'cancelada' | 'nao_lancada'. */
  series_status: string | null
  network: string | null
  seasons_count: number | null
  episodes_count: number | null
  episodes_watched: number
  status: MaiStatus
  /** 0,5 a 5. */
  rating: number | null
  poster_url: string | null
  backdrop_url?: string | null
  overview?: string | null
  genres: string[] | null
  date_started: string | null
  date_finished: string | null
  date_abandoned?: string | null
  is_rewatching?: boolean
  rewatch_count?: number
  current_cycle?: number
  created_at: string
  updated_at: string
  /** Próximo episódio já lançado e não visto (só vem na lista). */
  next_season?: number | null
  next_episode?: number | null
  next_title?: string | null
}

export interface Season {
  id: string
  season_number: number
  name: string | null
  episode_count: number | null
  air_date: string | null
  watched_count: number
}

export interface Episode {
  id: string
  season_number: number
  episode_number: number
  title: string | null
  air_date: string | null
  overview: string | null
  still_url: string | null
  airing_status: 'lancado' | 'agendado' | null
  watched: boolean
  watched_date: string | null
}

/** Uma sessão do diário. */
export interface WatchLog {
  id: string
  series_id: string
  series_title: string | null
  poster_url?: string | null
  watched_date: string
  season_number: number | null
  ep_start: number | null
  ep_end: number | null
  episodes_count: number | null
  rating: number | null
  review: string | null
  /** 1 = primeira vez; 2 em diante = reassistindo. */
  cycle?: number
  is_rewatch?: boolean
}

export interface SeriesDetail { series: Series; seasons: Season[]; recent_logs: WatchLog[] }

export interface UpcomingEpisode {
  series_id: string
  series_title: string
  poster_url: string | null
  season_number: number
  episode_number: number
  title: string | null
  air_date: string
}

/** Resultado da busca no TMDB. */
export interface SearchResult {
  tmdb_id: number
  title: string
  title_original: string | null
  first_air_date: string | null
  overview: string | null
  poster_url: string | null
  network: string | null
  in_catalog: boolean
  catalog_id: string | null
}

/** Resposta de toda gravação que dá para desfazer: `previous` volta para o servidor sem ser lido aqui. */
export interface Change { log_id?: string; previous?: unknown; updated_at?: string }

/** Estatísticas no contrato do Design System, mais o ano da primeira sessão. */
export type StatsResponse = import('../../design/core/stats').StatsPayload & { first_year: number }
