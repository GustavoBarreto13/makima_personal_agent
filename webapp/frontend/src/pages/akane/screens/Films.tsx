// Filmes (catálogo todo) e Quero ver: a mesma lista com esquemas diferentes. Grade de pôsteres ou lista.

import { useMemo } from 'react'
import { useCollection } from '../../../design/headless/useCollection'
import { Button, CollectionBody, CollectionLayout, EmptyState, Page } from '../../../design'
import { akaneApi } from '../akaneApi'
import { FilmCard, FilmRow } from '../components/FilmCard'
import { useAkane } from '../context'
import { makeFilmsSchema, makeWatchlistSchema } from '../lib/schemas'
import { useLoad } from '../lib/useLoad'
import type { Movie } from '../types'

const NONE: Movie[] = []   // referência estável enquanto carrega (o esquema e a coleção dependem dela)

// Duas telas, um só componente: muda a fonte dos dados e o esquema de filtros/ordenação.
// Rota "Filmes": o catálogo inteiro.
export function Films() {
  return <MovieCollection mode="films" />
}

// Rota "Quero ver": só os filmes guardados para assistir depois.
export function Watchlist() {
  return <MovieCollection mode="watchlist" />
}

// Carrega do servidor (recarrega quando o app sinaliza mudança, `rev`, ou a tela troca de modo); `useCollection` aplica busca, filtros, agrupamento e ordem.
function MovieCollection({ mode }: { mode: 'films' | 'watchlist' }) {
  const akane = useAkane()
  const { state, retry } = useLoad(
    () => (mode === 'films' ? akaneApi.list() : akaneApi.watchlist()).then((r) => r.movies),
    [akane.rev, mode],
  )
  const movies = state.status === 'ok' ? state.data : NONE
  // O esquema é recalculado só quando os dados mudam: ele monta as opções de filtro a partir dos filmes.
  const schema = useMemo(() => (mode === 'films' ? makeFilmsSchema(movies) : makeWatchlistSchema(movies)), [mode, movies])
  const c = useCollection(schema, movies, { today: akane.today })
  // Singular e plural para os contadores ("1 filme", "3 filmes").
  const noun: [string, string] = ['filme', 'filmes']
  const layout = akane.prefs.layout

  return (
    <Page wide>
      <CollectionLayout
        schema={schema}
        c={c} items={movies} noun={noun}
        view={layout}
        onView={(v) => akane.setPrefs({ layout: v })}
        searchPlaceholder={mode === 'films' ? 'Buscar por título, diretor ou gênero' : 'Buscar no Quero ver'}
        // Só no Quero ver, e só com filmes na lista: vazia, o convite do meio da tela já traz o mesmo botão.
        extra={mode === 'watchlist' && movies.length > 0 && <Button variant="primary" size="sm" icon="add" onClick={akane.openAdd}>Adicionar filme</Button>}
      >
        <CollectionBody
          c={c}
          view={layout}
          gridClass="ds-grid-poster"
          renderCard={(m, i) => <FilmCard key={m.id} movie={m} index={i} showStatus={mode === 'films'} />}
          renderRow={(m) => <FilmRow key={m.id} movie={m} />}
          loading={state.status === 'loading'}
          error={state.status === 'error'}
          onRetry={retry}
          emptyTitle="Nenhum filme com esses filtros"
          firstRun={
            mode === 'films' ? (
              <EmptyState icon="movie" title="Nenhum filme ainda" hint="Logue o primeiro filme que você viu ou guarde um no Quero ver." action={<Button variant="primary" icon="add" onClick={() => akane.openLog()}>Logar filme</Button>} />
            ) : (
              <EmptyState icon="watchlist" title="Nada guardado para ver depois" hint="Quando alguém recomendar um filme, guarde aqui. Ele sai da lista no dia em que você logar a sessão." action={<Button variant="primary" icon="add" onClick={akane.openAdd}>Adicionar filme</Button>} />
            )
          }
        />
      </CollectionLayout>
    </Page>
  )
}
