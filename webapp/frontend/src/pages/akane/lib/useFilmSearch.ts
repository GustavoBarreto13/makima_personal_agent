// Busca de filmes no TMDB enquanto a pessoa digita. Usada por "Adicionar ao Quero ver" e por "Trocar filme".

import { useEffect, useState } from 'react'
import { akaneApi } from '../akaneApi'
import type { TmdbResult } from '../types'

/** Em que pé está a busca: esperando a resposta, respondida ou com falha. */
export type FilmSearchState = 'loading' | 'ok' | 'error'

/** Devolve os resultados do TMDB para o texto digitado e a situação da busca. */
export function useFilmSearch(query: string): { results: TmdbResult[]; state: FilmSearchState } {
  const [results, setResults] = useState<TmdbResult[]>([])
  // Com um título já preenchido ao abrir, começa em "esperando" para não piscar "nenhum filme encontrado".
  const [state, setState] = useState<FilmSearchState>(query.trim().length < 2 ? 'ok' : 'loading')

  useEffect(() => {
    // Menos de 2 letras não busca (evita resposta enorme e chamadas inúteis à API do TMDB).
    const q = query.trim()
    if (q.length < 2) { setResults([]); setState('ok'); return }
    // `live` descarta respostas atrasadas: se a pessoa digitou de novo, a resposta da busca antiga é ignorada.
    let live = true
    setState('loading')
    // Espera 300 ms depois da última tecla, em vez de fazer uma chamada por letra.
    const t = setTimeout(() => {
      akaneApi.tmdbSearch(q)
        .then((r) => { if (live) { setResults(r.results); setState('ok') } })
        // Na falha a lista antiga sai: ela era de outro texto e poderia levar ao filme errado.
        .catch(() => { if (live) { setResults([]); setState('error') } })
    }, 300)
    // Ao digitar de novo ou fechar a janela: cancela a espera e ignora a busca em andamento.
    return () => { live = false; clearTimeout(t) }
  }, [query])

  return { results, state }
}
