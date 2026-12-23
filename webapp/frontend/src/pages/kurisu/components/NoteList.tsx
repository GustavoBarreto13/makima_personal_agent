import { clickIntent, type OpenIntent } from '../lib/tabLayout'
// Coluna de notas: busca (título e texto, ignora acento) + lista da pasta/tag escolhida.
// Com texto na busca, a lista vira o resultado da busca no servidor (com o trecho encontrado).

import { useEffect, useState } from 'react'
import { Button, EmptyState, ErrorState, Icon, IconButton, LoadingState } from '../../../design'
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
  onOpen: (id: string, intent?: OpenIntent) => void
  /** Cabeçalho extra (ações da pasta, botão Voltar no celular). */
  head?: React.ReactNode
  /** Sem o campo de busca (modo Tags do explorador). */
  noSearch?: boolean
  /** Campo de busca, para o explorador pôr o foco nele ao entrar no modo Busca. */
  searchRef?: React.Ref<HTMLInputElement>
}

export function NoteList({ filter, selectedId, onOpen, head, noSearch, searchRef }: Props) {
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
  // "Só títulos" vale para navegar; na busca o trecho encontrado é o que importa, então a prévia volta.
  const titles = k.prefs.listView === 'titles' && !debounced
  const toggleLabel = k.prefs.listView === 'titles' ? 'Mostrar a prévia das notas' : 'Mostrar só os títulos'

  return (
    <section className="kr-list" aria-label="Notas" data-view={titles ? 'titles' : 'preview'} data-font={k.prefs.font}>
      <div className="kr-list-head">
        {head}
        {/* Campo próprio: o DS esconde todo `.ds-search` no celular (é a busca do topo), e a daqui precisa aparecer. */}
        {!noSearch && (
          <label className="kr-find">
            <Icon name="search" size={15} />
            <input ref={searchRef} type="text" enterKeyHint="search" autoComplete="off" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Buscar nas notas" aria-label="Buscar nas notas" />
            {query && <IconButton icon="close" size={14} label="Limpar a busca" onClick={() => setQuery('')} />}
          </label>
        )}
        <div className="kr-list-bar">
          <p className="kr-list-count">{label} · {items.length} {items.length === 1 ? 'nota' : 'notas'}</p>
          <IconButton icon={k.prefs.listView === 'titles' ? 'page' : 'list'} size={16} label={toggleLabel} aria-pressed={k.prefs.listView === 'titles'}
            className="kr-list-view" onClick={() => k.setPrefs({ listView: k.prefs.listView === 'titles' ? 'preview' : 'titles' })} />
        </div>
      </div>
      {/* `key` pela forma da lista: trocar de modo remonta os itens e eles entram de novo, escalonados (sem pulo). */}
      <div key={titles ? 'titles' : 'preview'} className="kr-list-items" role="listbox" aria-label="Notas">
        {state.status === 'loading' && <LoadingState variant="row" count={5} />}
        {state.status === 'error' && <ErrorState onRetry={retry} />}
        {state.status === 'ok' && items.map(({ note, snippet }) => (
          <button key={note.id} type="button" role="option" aria-selected={note.id === selectedId} aria-current={note.id === selectedId ? 'true' : undefined} className="kr-note" onClick={e => onOpen(note.id, clickIntent(e))} onAuxClick={e => { if (e.button === 1) onOpen(note.id, clickIntent(e)) }}>
            <b>{note.pinned && <Icon name="pin" size={12} />}<span className="kr-note-title">{note.title}</span>{k.syncEnabled && note.sync === 'pending' && <i className="kr-pend" role="img" aria-label="Ainda não sincronizada com o repositório" title="Ainda não sincronizada com o repositório" />}</b>
            {!titles && <span className="kr-note-prev">{snippet ?? (note.preview || 'Sem texto')}</span>}
            {!titles && <span className="kr-note-meta">{fmtRelative(localDay(note.updated_at), k.today)}{note.folder ? ` · ${note.folder.split('/').pop()}` : ''}</span>}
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
