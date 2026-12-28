// A linha rápida da Mai: temporada, episódios, série certa e erros antes de salvar.

import { describe, expect, it } from 'vitest'
import { addDaysISO, todayISO } from '../../../design/core/format'
import type { Series } from '../types'
import { draftFromCapture, epLabel, logParser, newDraft, pickSeries, validate } from './log'

const TODAY = todayISO()
const make = (id: string, title: string, extra: Partial<Series> = {}): Series => ({
  id, tmdb_id: null, title, title_original: null, first_air_date: null, last_air_date: null, series_status: null, network: null, seasons_count: null,
  episodes_count: 10, episodes_watched: 0, status: 'assistindo', rating: null, poster_url: null, genres: null, date_started: null, date_finished: null,
  created_at: '2026-01-01', updated_at: '2026-01-01', next_season: 2, next_episode: 4, ...extra,
})
const BEAR = make('bear', 'The Bear')
const ALL = [BEAR, make('dark', 'Dark', { status: 'concluida', next_season: null, next_episode: null })]
const read = (text: string) => draftFromCapture(logParser(text), TODAY, ALL)

describe('linha rápida', () => {
  it.each([
    ['The Bear t3e2', 3, 2, 2],
    ['the bear s1e5-7', 1, 5, 7],
    ['The Bear ep 5', 2, 5, 5],
    ['The Bear', 2, 4, 4],
    ['The Bear t3', 3, null, null],
  ])('%s', (text, season, from, to) => {
    expect(read(text)).toMatchObject({ seriesId: 'bear', season, epStart: from, epEnd: to })
  })
  it('entende nota e dia', () => {
    expect(read('The Bear t2e4 ★4.5 ontem')).toMatchObject({ rating: 4.5, date: addDaysISO(TODAY, -1), epStart: 4 })
  })
  it('empate não escolhe sozinho', () => {
    expect(pickSeries('the', [BEAR, make('boys', 'The Boys')])).toBeNull()
  })
})

it('série concluída recomeça do primeiro episódio', () => {
  expect(newDraft(TODAY, ALL[1])).toMatchObject({ season: 1, epStart: 1 })
})

it('não salva data futura nem episódios invertidos', () => {
  const d = newDraft(TODAY, BEAR)
  expect(validate(d, TODAY)).toBeNull()
  expect(validate({ ...d, date: addDaysISO(TODAY, 1) }, TODAY)?.field).toBe('date')
  expect(validate({ ...d, epEnd: 1 }, TODAY)?.field).toBe('eps')
})

it('rótulo dos episódios', () => {
  expect([epLabel(2, 4, 4), epLabel(2, 4, 6), epLabel(null, null, null, 3), epLabel(null, null, null)]).toEqual(['T2 E4', 'T2 E4–6', '3 episódios', 'Sessão'])
})
