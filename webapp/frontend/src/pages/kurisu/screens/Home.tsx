// Início: o caderno de relance — fixadas e recentes, e um atalho para escrever.

import { useState } from 'react'
import { Button, EmptyState, ErrorState, Hero, Icon, LoadingState, Page, SectionHeader } from '../../../design'
import { fmtNumber, fmtRelative } from '../../../design/core/format'
import { localDay } from '../lib/dates'
import { useKurisu } from '../context'
import { kurisuApi } from '../kurisuApi'
import { useLoad } from '../lib/useLoad'
import { AskDialog } from '../components/AskDialog'
import type { NoteSummary } from '../types'

export function Home() {
  const k = useKurisu()
  const [asking, setAsking] = useState(false)
  const { state, retry } = useLoad(() => kurisuApi.home(), [k.rev, k.listRev])

  if (state.status === 'loading') return <Page><LoadingState variant="stat" count={3} /></Page>
  if (state.status === 'error') return <Page><ErrorState onRetry={retry} /></Page>
  const { recent, pinned, counts } = state.data

  if (counts.notes === 0) {
    return (
      <Page>
        <EmptyState icon="journal" title="Seu caderno começa aqui"
          hint="Escreva em Markdown, organize em pastas e use #tags para achar depois. Tudo fica guardado e com versões."
          action={<Button variant="primary" icon="add" onClick={() => void k.newNote()}>Primeira nota</Button>} />
      </Page>
    )
  }

  return (
    <Page>
      <Hero
        eyebrow="Caderno"
        eyebrowIcon="journal"
        title="O que vale a pena guardar hoje?"
        meta={<span className="ds-mono">{fmtNumber(counts.notes)} {counts.notes === 1 ? 'nota' : 'notas'}{counts.trash ? ` · ${counts.trash} na lixeira` : ''}</span>}
        actions={<>
          <Button variant="primary" icon="add" onClick={() => void k.newNote()}>Nova nota</Button>
          <Button icon="calendar" onClick={() => void k.openDaily()}>Nota de hoje</Button>
          <Button icon="search" kbd="Ctrl+O" onClick={k.openQuick}>Abrir nota</Button>
          <Button variant="ghost" icon="journal" onClick={k.newFromTemplate}>De um modelo</Button>
          <Button variant="ghost" icon="sparkles" onClick={() => setAsking(true)}>Perguntar às notas</Button>
        </>}
      />
      {asking && <AskDialog onClose={() => setAsking(false)} onOpenNote={(id) => k.openNote(id)} />}
      {pinned.length > 0 && (
        <section aria-label="Fixadas">
          <SectionHeader title="Fixadas" />
          <NoteGrid notes={pinned} />
        </section>
      )}
      <section aria-label="Recentes">
        <SectionHeader title="Recentes" action={<Button size="sm" variant="ghost" onClick={() => k.goto('notes')}>Ver todas</Button>} />
        <NoteGrid notes={recent} />
      </section>
    </Page>
  )
}

function NoteGrid({ notes }: { notes: NoteSummary[] }) {
  const k = useKurisu()
  return (
    <div className="kr-grid">
      {notes.map((n) => (
        <button key={n.id} type="button" className="kr-card" onClick={() => k.openNote(n.id)}>
          <b>{n.pinned && <Icon name="pin" size={12} />}{n.title}</b>
          <span className="kr-card-prev">{n.preview || 'Sem texto'}</span>
          <span className="ds-mono kr-note-meta">{fmtRelative(localDay(n.updated_at), k.today)}{n.folder ? ` · ${n.folder.split('/').pop()}` : ''} · {n.words} palavras</span>
        </button>
      ))}
    </div>
  )
}
