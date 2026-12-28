// Diário: cada sessão, por mês. Dá para corrigir e apagar, com Desfazer.

import { useState } from 'react'
import { fmtRelative, parseISODate, WEEKDAYS_SHORT } from '../../../design/core/format'
import { useCollection } from '../../../design/headless/useCollection'
import { Button, CollectionBody, CollectionMeta, CollectionToolbar, EmptyState, FilterSheet, IconButton, Page, SectionHeader, Stars, Tag } from '../../../design'
import { Poster } from '../components/Poster'
import { useMai } from '../context'
import { draftFromLog, logLabel } from '../lib/log'
import { DIARY_SCHEMA } from '../lib/schemas'
import { deleteSession } from '../lib/sessions'
import { useLoad } from '../lib/useLoad'
import { maiApi } from '../maiApi'
import type { WatchLog } from '../types'

// Lista vazia sempre igual, para a coleção não recalcular enquanto carrega.
const NONE: WatchLog[] = []
const NOUN: [string, string] = ['sessão', 'sessões']

/** Corrigir e apagar uma sessão (usado aqui e na página da série). */
export function SessionActions({ log }: { log: WatchLog }) {
  const mai = useMai()
  const what = `${logLabel(log)} de ${log.series_title}`
  return (
    <>
      <IconButton icon="edit" label={`Corrigir ${what}`} size={16} onClick={() => mai.openLog(draftFromLog(log))} />
      <IconButton icon="delete" label={`Apagar ${what}`} size={16} onClick={() => void deleteSession(mai, log)} />
    </>
  )
}

export function Diary() {
  const mai = useMai()
  const { state, retry } = useLoad(() => maiApi.diary(), [mai.rev])
  const logs = state.status === 'ok' ? state.data : NONE
  const c = useCollection(DIARY_SCHEMA, logs, { today: mai.today })
  const [filters, setFilters] = useState(false)
  return (
    <Page wide>
      <CollectionToolbar schema={DIARY_SCHEMA} c={c} onOpenFilters={() => setFilters(true)} searchPlaceholder="Buscar por série ou impressão" />
      <CollectionMeta c={c} noun={NOUN} />
      <CollectionBody
        c={c}
        view="list"
        renderCard={() => null}
        renderGroupHeader={(name, count) => <SectionHeader title={name.charAt(0).toUpperCase() + name.slice(1)} mono={String(count)} />}
        renderRow={(l) => (
          <div key={l.id} className="ma-drow">
            <div className="ma-dday" title={fmtRelative(l.watched_date, mai.today)}><b>{Number(l.watched_date.slice(8, 10))}</b><span>{WEEKDAYS_SHORT[parseISODate(l.watched_date).getDay()]}</span></div>
            <Poster title={l.series_title ?? ''} src={l.poster_url ?? null} small onOpen={() => mai.open(l.series_id)} />
            <button type="button" className="ma-link ma-dmain" onClick={() => mai.open(l.series_id)}>
              <span className="ma-dtitle">{l.series_title} {l.is_rewatch && <Tag>{l.cycle ?? 2}ª vez</Tag>}</span>
              <span className="ma-deps">{logLabel(l)}{l.ep_start !== null && (l.episodes_count ?? 0) > 1 ? ` · ${l.episodes_count} eps` : ''}</span>
              {l.review && <span className="ma-dnote">{l.review}</span>}
            </button>
            <div className="ma-dright">{l.rating ? <Stars value={l.rating} /> : null}<SessionActions log={l} /></div>
          </div>
        )}
        loading={state.status === 'loading'}
        error={state.status === 'error'}
        onRetry={retry}
        emptyTitle="Nenhuma sessão com esses filtros"
        firstRun={<EmptyState icon="series" title="O diário está vazio" hint="Cada vez que você registra episódios, a sessão aparece aqui." action={<Button variant="primary" icon="add" onClick={() => mai.openLog()}>Registrar sessão</Button>} />}
      />
      {filters && <FilterSheet schema={DIARY_SCHEMA} c={c} items={logs} onClose={() => setFilters(false)} noun={NOUN} />}
    </Page>
  )
}
