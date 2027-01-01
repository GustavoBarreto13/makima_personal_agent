// @vitest-environment jsdom
// Casca da Mai: rotas, compartilhamento, um toque para registrar e o Desfazer que devolve ao servidor o que ele guardou.

import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { mockLayoutApis, mockMatchMedia } from '../../design/test-utils'
import type { Series } from './types'

const calls = vi.hoisted(() => ({ logWatch: vi.fn(), undo: vi.fn(), setFavorites: vi.fn(), deleteLog: vi.fn(), search: vi.fn(), add: vi.fn() }))

const RUPTURA: Series = {
  id: 's1', tmdb_id: 1, title: 'Ruptura', title_original: 'Severance', first_air_date: '2022-02-18', last_air_date: null, series_status: 'no_ar',
  network: 'Apple TV+', seasons_count: 2, episodes_count: 19, episodes_watched: 12, status: 'assistindo', rating: null, poster_url: null, genres: ['Drama'],
  date_started: null, date_finished: null, created_at: '2026-01-01T00:00:00', updated_at: '2026-01-01T00:00:00', next_season: 2, next_episode: 4, next_title: null,
}
const CHANGE = { log_id: 'l1', previous: { fields: { episodes_watched: 12 } }, updated_at: '2026-12-27T10:00:00Z' }

vi.mock('./maiApi', () => ({
  maiApi: {
    list: async () => [RUPTURA], diary: async () => [], upcoming: async () => [], favorites: async () => [],
    stats: async () => Promise.reject(new Error('sem rede')), ...calls,
  },
}))

import { MaiShell } from './MaiShell'

beforeAll(() => { mockMatchMedia(false); mockLayoutApis() })
beforeEach(() => {
  localStorage.clear()
  for (const f of Object.values(calls)) f.mockReset()
  calls.logWatch.mockResolvedValue(CHANGE)
  calls.undo.mockResolvedValue({})
  calls.setFavorites.mockResolvedValue({ previous: [] })
  calls.search.mockResolvedValue([])
})
afterEach(cleanup)

const open = (entry: string) => render(<MemoryRouter initialEntries={[entry]}><MaiShell /></MemoryRouter>)

describe('MaiShell', () => {
  it.each([
    ['/mai', 'Início'], ['/mai/catalogo', 'Catálogo'], ['/mai/diario', 'Diário'], ['/mai/watchlist', 'Quero assistir'],
    ['/mai/proximos', 'Próximos'], ['/mai/estatisticas', 'Estatísticas'],
  ])('%s abre %s', async (entry, title) => {
    open(entry)
    expect(await screen.findByRole('heading', { level: 1, name: title })).toBeTruthy()
  })

  it('/mai/compartilhar/<busca> abre o adicionar já com o texto', async () => {
    open('/mai/compartilhar/the-bear')
    expect((await screen.findByLabelText<HTMLInputElement>('Título')).value).toBe('the bear')
  })

  it('um toque registra o próximo episódio, e o Desfazer manda de volta o que o servidor guardou', async () => {
    const user = userEvent.setup()
    open('/mai')
    await user.click((await screen.findAllByRole('button', { name: 'Vi T2 E4 de Ruptura' }))[0])
    await waitFor(() => expect(calls.logWatch).toHaveBeenCalledWith('s1', expect.objectContaining({ season_number: 2, ep_start: 4, ep_end: 4 })))
    await user.click(await screen.findByRole('button', { name: /Desfazer/ }))
    await waitFor(() => expect(calls.undo).toHaveBeenCalledWith('s1', CHANGE))
  })

  it('adicionar uma série que já estava no catálogo não oferece um Desfazer que a removeria', async () => {
    const user = userEvent.setup()
    calls.search.mockResolvedValue([{ tmdb_id: 9, title: 'Duplicada', title_original: null, first_air_date: null, overview: null, poster_url: null, in_catalog: false, catalog_id: null }])
    calls.add.mockResolvedValue({ series_id: 's1', already_exists: true })
    open('/mai/compartilhar/duplicada')
    await user.click(await screen.findByRole('button', { name: /Duplicada/ }, { timeout: 3000 }))
    await screen.findByText(/Duplicada já estava/)
    expect(screen.queryByRole('button', { name: /Desfazer/ })).toBeNull()
  })

  it('favoritas guardadas no navegador sobem uma vez para o servidor', async () => {
    localStorage.setItem('mai.favorites', JSON.stringify(['s1', 'sumiu']))
    open('/mai')
    await waitFor(() => expect(calls.setFavorites).toHaveBeenCalledWith(['s1']))
    await waitFor(() => expect(localStorage.getItem('mai.favorites')).toBeNull())
  })
})
