// Início: o caderno de relance — fixadas e recentes, e um atalho para escrever.

import { codeNoteBody, drawingBody } from '../lib/newNotes'
import { useState } from 'react'
import { Button, EmptyState, ErrorState, Hero, Icon, LoadingState, Page, SectionHeader, useShellSide } from '../../../design'
import { fmtNumber, fmtRelative } from '../../../design/core/format'
import { localDay } from '../lib/dates'
import { useKurisu } from '../context'
import { kurisuApi } from '../kurisuApi'
import { useLoad } from '../lib/useLoad'
import { AskDialog } from '../components/AskDialog'
import type { NoteSummary } from '../types'

/** Tela inicial do Caderno: convite para continuar, notas fixadas e recentes. */
export function Home() {
  const k = useKurisu()
  const side = useShellSide()
  const [asking, setAsking] = useState(false)  // controla o diálogo "Perguntar às notas"
  const { state, retry } = useLoad(() => kurisuApi.home(k.prefs.space), [k.rev, k.listRev, k.prefs.space])

  if (state.status === 'loading') return <Page><LoadingState variant="stat" count={3} /></Page>
  if (state.status === 'error') return <Page><ErrorState onRetry={retry} /></Page>
  // recent/pinned: resumos das notas; counts: totais para decidir o estado vazio e o texto do cabeçalho.
  const { recent, pinned, counts } = state.data

  // Caderno vazio: mostra só o convite para criar a primeira nota.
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
          <Button icon="edit" onClick={() => void k.newNote({ title: 'Novo desenho', body: drawingBody('Novo desenho') })}>Novo desenho</Button>
          <Button icon="code" onClick={() => void k.newNote({ title: 'Nova nota de código', body: codeNoteBody('Nova nota de código') })}>Nota de código</Button>
          <Button icon="sparkles" onClick={() => setAsking(true)}>Perguntar às notas</Button>
          <Button variant="ghost" icon="calendar" onClick={() => void k.openDaily()}>Nota de hoje</Button>
        </>}
      />
      {asking && <AskDialog space={k.prefs.space} onClose={() => setAsking(false)} onOpenNote={(id) => k.openNote(id)} />}
      {/* o convite a seguir escrevendo vem primeiro: as fixadas não podem empurrá-lo para fora da tela */}
      {recent[0] && <ContinueCard note={recent[0]} />}
      {pinned.length > 0 && (
        <section aria-label="Fixadas">
          <SectionHeader title="Fixadas" />
          <NoteGrid notes={pinned} />
        </section>
      )}
      {recent.length > 1 && (
        <section aria-label="Recentes">
          <SectionHeader title="Recentes" action={<Button size="sm" variant="ghost" onClick={() => { k.pickFilter({ kind: 'all' }, 'search'); side.show() }}>Ver todas</Button>} />
          <NoteGrid notes={recent.slice(1)} />
        </section>
      )}
    </Page>
  )
}

/**
 * A nota mexida por último, em destaque: título e um trecho maior, e um clique leva direto ao fim do texto, com o
 * cursor pronto. É o convite a seguir de onde se parou, em vez de procurar a nota na lista.
 */
function ContinueCard({ note: n }: { note: NoteSummary }) {
  const k = useKurisu()
  return (
    <section aria-label="Continuar de onde parou" className="kr-continue-wrap">
      <button type="button" className="kr-card kr-continue" data-font={k.prefs.font} onClick={() => k.openNote(n.id, { atEnd: true })}>
        <span className="kr-continue-eyebrow"><Icon name="review" size={14} />Continuar de onde parou</span>
        <b>{n.pinned && <Icon name="pin" size={12} />}{n.title}</b>
        <span className="kr-card-prev">{n.preview || 'Sem texto ainda. É só começar.'}</span>
        <span className="kr-continue-foot">
          <span className="kr-note-meta">{fmtRelative(localDay(n.updated_at), k.today)}{n.folder ? ` · ${n.folder.split('/').pop()}` : ''} · {fmtNumber(n.words)} palavras</span>
          <span className="kr-continue-go">Continuar escrevendo<Icon name="forward" size={14} /></span>
        </span>
      </button>
    </section>
  )
}

/** Grade de cartões de notas (título, trecho e metadados); um clique abre a nota. */
function NoteGrid({ notes }: { notes: NoteSummary[] }) {
  const k = useKurisu()
  return (
    <div className="kr-grid" data-font={k.prefs.font}>
      {notes.map((n) => (
        <button key={n.id} type="button" className="kr-card" onClick={() => k.openNote(n.id)}>
          <b>{n.pinned && <Icon name="pin" size={12} />}{n.title}</b>
          <span className="kr-card-prev">{n.preview || 'Sem texto'}</span>
          <span className="kr-note-meta">{fmtRelative(localDay(n.updated_at), k.today)}{n.folder ? ` · ${n.folder.split('/').pop()}` : ''} · {fmtNumber(n.words)} palavras</span>
        </button>
      ))}
    </div>
  )
}
