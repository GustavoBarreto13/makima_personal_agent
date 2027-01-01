// "Adicionar ao Quero ver": busca o filme no TMDB e um toque no resultado já guarda na lista.
// Filme que já está no catálogo (guardado ou visto) não é criado de novo nem alterado: abre a ficha dele.

import { useState } from 'react'
import { Button, Field, Icon, Img, Input, Modal } from '../../../design'
import { toast } from '../../../design/headless/toast'
import { akaneApi } from '../akaneApi'
import { useAkane } from '../context'
import { useFilmSearch } from '../lib/useFilmSearch'
import type { MovieStatus, TmdbResult } from '../types'

// O que dizer de um filme que já está no catálogo, conforme a situação dele.
const KNOWN: Record<MovieStatus, string> = { watchlist: 'já está no Quero ver', watched: 'você já viu' }

/** Janela de busca que guarda um filme no Quero ver. */
export function AddFilmForm({ onClose }: { onClose: () => void }) {
  const akane = useAkane()
  const [query, setQuery] = useState('')
  const { results, state } = useFilmSearch(query)
  // Id do filme que está sendo guardado: trava os outros botões, para dois toques não virarem dois envios.
  const [adding, setAdding] = useState<number | null>(null)
  const typed = query.trim().length >= 2

  // Abre a ficha de um filme que já existe e fecha a janela.
  const openFilm = (id: string) => { onClose(); akane.goto({ view: 'films', movieId: id }) }

  // Tira da lista o filme recém-guardado. Se falhar, o aviso de erro traz o Desfazer de novo.
  const undoAdd = (id: string) => {
    akaneApi.delete(id).then(akane.reload).catch(() => toast('Não foi possível desfazer.', { tone: 'error', undo: () => undoAdd(id) }))
  }

  const add = async (r: TmdbResult) => {
    if (r.local_id) { openFilm(r.local_id); return }
    setAdding(r.tmdb_id)
    try {
      const made = await akaneApi.add({ tmdb_id: r.tmdb_id, title: r.title, status: 'watchlist', ...(r.year ? { year: r.year } : {}) })
      const id = made.id
      // O servidor reconheceu pelo título um filme antigo, sem ligação com o TMDB. Nada foi criado, então
      // não há o que desfazer: um Desfazer aqui apagaria o registro antigo, com notas e sessões.
      if (made.status === 'merged' && id) { toast(`${r.title} já estava no seu catálogo`); openFilm(id); return }
      akane.reload()
      toast(`${r.title} está no Quero ver`, { tone: 'success', undo: id ? () => undoAdd(id) : undefined })
      onClose()
      akane.goto('watchlist') // quem abriu pelo Ctrl+K em outra tela também vê o filme na lista
    } catch (e) {
      toast(e instanceof Error ? e.message : 'Não foi possível adicionar o filme.', { tone: 'error' })
      setAdding(null)
    }
  }

  return (
    <Modal title="Adicionar ao Quero ver" size="md" onClose={onClose} footer={<Button onClick={onClose}>Fechar</Button>}>
      <div className="ds-stack">
        <Field label="Filme" hint="Digite o título e toque no filme para guardar.">
          {(a) => <Input {...a} value={query} autoFocus autoComplete="off" placeholder="Ex.: Perfect Blue" onChange={(e) => setQuery(e.target.value)} />}
        </Field>
        <div className="ds-list" aria-label="Resultados da busca" aria-busy={state === 'loading'}>
          {results.map((r) => (
            <button key={r.tmdb_id} type="button" className="ds-lrow ax-hit" disabled={adding !== null} onClick={() => void add(r)}>
              <Img src={r.poster_url} ratio="poster" size="mini" className="ax-mini" fallback={<Icon name="movie" size={16} />} />
              <span className="ds-t">
                <b>{r.title}</b>
                <span>{[r.year, r.local_id && (r.local_status ? KNOWN[r.local_status] : 'já está no catálogo')].filter(Boolean).join(' · ')}</span>
              </span>
              {/* Seta = abre a ficha; mais = guarda na lista. */}
              <Icon name={r.local_id ? 'right' : adding === r.tmdb_id ? 'refresh' : 'add'} size={16} />
            </button>
          ))}
          {typed && state === 'loading' && results.length === 0 && <p className="ds-hint">Buscando…</p>}
          {typed && state === 'ok' && results.length === 0 && <p className="ds-hint">Nenhum filme encontrado. Confira a grafia.</p>}
          {state === 'error' && <p className="ds-hint">A busca não respondeu. Tente de novo em instantes.</p>}
        </div>
      </div>
    </Modal>
  )
}
