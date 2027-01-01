// Grava um rascunho de sessão: cria o filme se ainda não está no catálogo, o local se for novo, loga a
// sessão e devolve um "Desfazer" que apaga exatamente o que esta gravação criou.

import type { akaneApi } from '../akaneApi'
import type { LogDraft } from './log'

type Api = Pick<typeof akaneApi, 'add' | 'logWatch' | 'like' | 'createWatchLocation' | 'deleteWatchLocation' | 'deleteDiary' | 'undoWatch' | 'delete'>

export interface SubmitResult {
  message: string
  undo: () => Promise<void>
}

export async function submitLog(d: LogDraft, api: Api): Promise<SubmitResult> {
  const film = d.film
  if (!film) throw new Error('Escolha o filme antes de salvar.')

  let movieId = film.local_id
  let created = false
  if (!movieId) {
    const added = await api.add({ tmdb_id: film.tmdb_id, title: film.title, status: 'watched', ...(film.year ? { year: film.year } : {}) })
    if (!added.id) throw new Error('Não foi possível adicionar o filme ao catálogo.')
    movieId = added.id
    // `merged`: o servidor achou pelo título um filme que já era seu. Ele não pode sumir no Desfazer.
    created = added.status === 'ok'
  }

  let locationId: string | null = null
  let newPlace = false   // o local nasceu nesta gravação?
  if (d.place && 'id' in d.place) locationId = d.place.id
  else if (d.place) {
    const made = await api.createWatchLocation(d.place.name, d.place.kind)
    locationId = made.location.id
    newPlace = made.created
  }

  const logged = await api.logWatch(movieId, {
    watched_date: d.date,
    rating: d.rating,
    review: d.review.trim() || null,
    tags: d.tags,
    companion_ids: d.people.map((p) => p.id),
    watch_location_id: locationId,
    source: 'manual',
  })
  if (d.liked) await api.like(movieId, true)

  const diaryId = logged.diary_id
  const filmId = movieId
  return {
    message: `${film.title} registrado`,
    undo: async () => {
      // Com `previous`, o servidor devolve também o Quero ver, a nota e o coração. Sem ele (gravado sem internet), só tira a sessão.
      if (diaryId) await (logged.previous ? api.undoWatch(diaryId, logged.previous) : api.deleteDiary(diaryId))
      if (created) await api.delete(filmId)   // filme novo desta gravação: some junto com a sessão
      // O local novo também sai. Se outra sessão já o usa, o servidor recusa e ele fica, sem erro para a pessoa.
      if (newPlace && locationId) await api.deleteWatchLocation(locationId).catch(() => undefined)
    },
  }
}
