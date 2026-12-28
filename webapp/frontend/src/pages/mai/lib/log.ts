// Registrar sessão: o que a linha rápida ("The Bear t3e2", "Severance ep 5-6 ★4.5 ontem") entende. Sem React nem rede.

import { createCaptureParser, type CaptureResult } from '../../../design/core/capture'
import type { LogBody } from '../maiApi'
import type { Series, WatchLog } from '../types'

export const logParser = createCaptureParser({ rules: ['progress', 'rating', 'date'], dateDirection: 'past' })

export interface LogDraft {
  /** Sessão que está sendo corrigida; null = sessão nova. */
  logId: string | null
  seriesId: string | null
  /** O que foi digitado, para procurar a série. */
  title: string
  season: number | null
  epStart: number | null
  epEnd: number | null
  date: string
  rating: number | null
  review: string
}

/** Minúsculas, sem acento nem pontuação. */
export const norm = (s: string): string => s.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim()

const names = (s: Series): string[] => [s.title, s.title_original ?? ''].map(norm).filter(Boolean)

/** Rascunho novo, já no próximo episódio da série quando ela é conhecida. */
export function newDraft(today: string, s: Series | null = null): LogDraft {
  // Série concluída volta ao começo: registrar nela inicia uma nova rodada.
  const restart = s?.status === 'concluida' && !s.is_rewatching
  const ep = restart ? 1 : s?.next_episode ?? null
  return { logId: null, seriesId: s?.id ?? null, title: '', season: restart ? 1 : s?.next_season ?? null, epStart: ep, epEnd: ep, date: today, rating: null, review: '' }
}

export const draftFromLog = (l: WatchLog): LogDraft => ({
  logId: l.id, seriesId: l.series_id, title: '', season: l.season_number, epStart: l.ep_start, epEnd: l.ep_end ?? l.ep_start,
  date: l.watched_date, rating: l.rating, review: l.review ?? '',
})

export const bodyFrom = (d: LogDraft): LogBody => ({
  watched_date: d.date, season_number: d.season, ep_start: d.epStart, ep_end: d.epEnd ?? d.epStart, rating: d.rating, review: d.review.trim() || null,
})

/** Séries para o seletor: as que estão em andamento primeiro. */
export function searchSeries(q: string, all: Series[]): Series[] {
  const n = norm(q)
  const rank = (s: Series) => (s.is_rewatching ? 0 : ['assistindo', 'pausada', 'quero_assistir', 'concluida', 'abandonada'].indexOf(s.status))
  return all.filter((s) => !n || names(s).some((x) => x.includes(n)) || norm(s.network ?? '').includes(n)).sort((a, b) => rank(a) - rank(b))
}

/** A série certa para o que foi digitado, só quando não há dúvida; empate devolve null e o formulário pergunta. */
export function pickSeries(title: string, all: Series[]): Series | null {
  const t = norm(title)
  const only = (list: Series[]) => (list.length === 1 ? list[0] : null)
  if (!t) return only(all.filter((s) => s.status === 'assistindo' || s.is_rewatching))
  const exact = all.filter((s) => names(s).includes(t))
  return exact.length ? only(exact) : only(all.filter((s) => names(s).some((n) => n.startsWith(t))))
}

export function draftFromCapture(r: CaptureResult, today: string, all: Series[]): LogDraft {
  let title = r.fields.title.trim()
  let season: number | null = null
  let eps: [number, number] | null = null
  // "t3e2", "s3e1-4" ou só "t3": o leitor comum não conhece temporada, então ela sobra no título.
  const m = /(?:^|\s)[ts](?:emporada\s*)?(\d{1,2})(?:\s*e(\d{1,3})(?:-e?(\d{1,3}))?)?(?=\s|$)/i.exec(title)
  if (m) {
    season = Number(m[1])
    if (m[2]) eps = [Number(m[2]), Number(m[3] ?? m[2])]
    title = title.replace(m[0], ' ').trim()
  }
  const p = r.fields.progress
  if (!eps && p?.unit === 'ep') eps = [p.from ?? p.to, p.to]
  const s = pickSeries(title, all)
  const d = newDraft(today, s)
  if (eps) { d.epStart = eps[0]; d.epEnd = eps[1] }
  // Só a temporada, e outra que não a do próximo episódio: não dá para adivinhar qual deles foi visto.
  else if (season !== null && season !== d.season) { d.epStart = d.epEnd = null }
  return { ...d, title, season: season ?? d.season ?? (eps ? 1 : null), date: r.fields.dueDate ?? today, rating: r.fields.rating }
}

/** Erro no campo certo, ou null quando dá para salvar. */
export function validate(d: LogDraft, today: string): { field: 'series' | 'eps' | 'date'; message: string } | null {
  if (!d.seriesId) return { field: 'series', message: 'Escolha a série.' }
  if (!d.date) return { field: 'date', message: 'Escolha o dia.' }
  if (d.date > today) return { field: 'date', message: 'A data não pode ser no futuro.' }
  if (d.epStart === null && d.epEnd !== null) return { field: 'eps', message: 'Preencha também o primeiro episódio.' }
  if (d.epStart !== null && d.season === null) return { field: 'eps', message: 'Preencha também a temporada.' }
  if ([d.season, d.epStart, d.epEnd].some((n) => n !== null && (!Number.isInteger(n) || n < 0)) || d.epStart === 0) return { field: 'eps', message: 'Use números inteiros a partir de 1.' }
  if (d.epStart !== null && d.epEnd !== null && d.epEnd < d.epStart) return { field: 'eps', message: 'O último episódio vem antes do primeiro.' }
  return null
}

/** "T3 E2", "T3 E2–4", "2 episódios" ou "Sessão". */
export function epLabel(season: number | null, start: number | null, end: number | null, count: number | null = null): string {
  if (start !== null) return `${season !== null ? `T${season} ` : ''}E${start}${end !== null && end !== start ? `–${end}` : ''}`
  if (season !== null) return `Temporada ${season}`
  return count ? `${count} ${count === 1 ? 'episódio' : 'episódios'}` : 'Sessão'
}
export const logLabel = (l: WatchLog): string => epLabel(l.season_number, l.ep_start, l.ep_end, l.episodes_count)

/** Fração vista (0 a 1); null sem total conhecido. */
export const progressOf = (s: Series): number | null => (s.episodes_count ? Math.min(1, s.episodes_watched / s.episodes_count) : null)
export const progressText = (s: Series): string => (s.episodes_count ? `${s.episodes_watched}/${s.episodes_count}` : String(s.episodes_watched))

/** "2019–2023", "2024" ou vazio. */
export function years(s: Series): string {
  const [a, b] = [s.first_air_date?.slice(0, 4), s.last_air_date?.slice(0, 4)]
  return a ? (b && b !== a && s.series_status !== 'no_ar' ? `${a}–${b}` : a) : ''
}
