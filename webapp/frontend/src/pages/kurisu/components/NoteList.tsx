// Coluna de notas: busca (título e texto, ignora acento) + lista da pasta/tag escolhida.
// Com texto na busca, a lista vira o resultado da busca no servidor (com o trecho encontrado).

import { useEffect, useState } from 'react'
import { Button, EmptyState, ErrorState, Icon, Input, LoadingState } from '../../../design'
import { fmtRelative } from '../../../design/core/format'
import { localDay } from '../lib/dates'
import { useKurisu } from '../context'
import { kurisuApi } from '../kurisuApi'
import { filterLabel } from '../lib/routes'
import { useLoad } from '../lib/useLoad'
import type { NoteFilter, NoteSummary } from '../types'

interface Item { note: NoteSummary; snippet?: string }

interface Props {
  filter: NoteFilter
  selectedId?: string
  onOpen: (id: string) => void
  /** Cabeçalho extra (ações da pasta, botão Voltar no celular). */
  head?: React.ReactNode
}

export function NoteList({ filter, selectedId, onOpen, head }: Props) {
  const k = useKurisu()
  const [query, setQuery] = useState('')
  const [debounced, setDebounced] = useState('')
  useEffect(() => {
    const t = setTimeout(() => setDebounced(query.trim()), 250)
    return () => clearTimeout(t)
  }, [query])

  const key = filter.kind === 'folder' || filter.kind === 'tag' ? `${filter.kind}:${filter.path}` : filter.kind
  const { state, retry } = useLoad<Item[]>(async () => {
    if (debounced) {
      const r = await kurisuApi.search(debounced, 20, k.prefs.space)
      return r.items.map((h) => ({ note: h.note, snippet: h.snippet }))
    }
    const r = await kurisuApi.list(filter, 300, k.prefs.space)
    return r.items.map((note) => ({ note }))
  }, [key, debounced, k.rev, k.listRev, k.prefs.space])

  const items = state.status === 'ok' ? state.data : []
  const label = debounced ? `Busca: “${debounced}”` : filterLabel(filter)

  return (
    <section className="kr-list" aria-label="Notas">
      <div className="kr-list-head">
        {head}
        <label className="ds-search kr-search">
          <Icon name="search" size={15} />
          <Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Buscar nas notas" aria-label="Buscar nas notas" />
        </label>
        <p className="ds-mono kr-list-count">{label} · {items.length} {items.length === 1 ? 'nota' : 'notas'}</p>
      </div>
      <div className="kr-list-items" role="listbox" aria-label="Notas">
        {state.status === 'loading' && <LoadingState variant="row" count={5} />}
        {state.status === 'error' && <ErrorState onRetry={retry} />}
        {state.status === 'ok' && items.map(({ note, snippet }) => (
          <button key={note.id} type="button" role="option" aria-selected={note.id === selectedId} aria-current={note.id === selectedId ? 'true' : undefined} className="kr-note" onClick={() => onOpen(note.id)}>
            <b>{note.pinned && <Icon name="pin" size={12} />}{note.title}{k.syncEnabled && note.sync === 'pending' && <i className="kr-pend" role="img" aria-label="Ainda não sincronizada com o repositório" title="Ainda não sincronizada com o repositório" />}</b>
            <span className="kr-note-prev">{snippet ?? (note.preview || 'Sem texto')}</span>
            <span className="ds-mono kr-note-meta">{fmtRelative(localDay(note.updated_at), k.today)}{note.folder ? ` · ${note.folder.split('/').pop()}` : ''}</span>
          </button>
        ))}
        {state.status === 'ok' && items.length === 0 && (
          debounced
            ? <EmptyState icon="search" title="Nada encontrado" hint="Tente outras palavras: a busca ignora acento e maiúsculas." />
            : <EmptyState icon="journal" title="Nenhuma nota aqui" hint="Escreva a primeira. Ela já nasce no lugar certo."
                action={<Button size="sm" variant="primary" icon="add" onClick={() => void k.newNote({ folder: filter.kind === 'folder' ? filter.path : undefined })}>Nova nota</Button>} />
        )}
      </div>
    </section>
  )
}
