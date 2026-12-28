// Card (grade) e linha (lista) de uma série.

import { hueFromName, Icon, MediaCard, ProgressBar, StatusChip } from '../../../design'
import { useMai } from '../context'
import { progressOf, progressText, years } from '../lib/log'
import { STATUS } from '../lib/status'
import type { Series } from '../types'

/** "HBO · 2019–2023" (o que houver). */
export const byline = (s: Series): string => [s.network, years(s)].filter(Boolean).join(' · ')

/** Vale mostrar o progresso: em andamento, pausada ou reassistindo. */
const inProgress = (s: Series): boolean => s.status === 'assistindo' || s.status === 'pausada' || !!s.is_rewatching

export function SeriesCard({ series: s, index, showStatus = true }: { series: Series; index?: number; showStatus?: boolean }) {
  const mai = useMai()
  const tone = STATUS[s.status].tone
  const progress = progressOf(s)
  return (
    <MediaCard
      title={s.title}
      subtitle={byline(s) || undefined}
      image={s.poster_url}
      icon="series"
      hue={hueFromName(s.title)}
      rating={s.rating ?? undefined}
      cover="poster"
      badge={s.is_rewatching
        ? <span className="ma-badge">{s.current_cycle}ª vez</span>
        : showStatus && tone && tone !== 'done' ? <StatusChip status={tone} label={STATUS[s.status].label} /> : undefined}
      meta={inProgress(s) ? (
        <span className="ma-meta-prog">
          {progress !== null && <ProgressBar value={progress * 100} label={`${Math.round(progress * 100)}% assistido`} />}
          <span className="ds-mono" title="Episódios assistidos">{progressText(s)}</span>
        </span>
      ) : undefined}
      index={index}
      onOpen={() => mai.open(s.id)}
    />
  )
}

export function SeriesRow({ series: s }: { series: Series }) {
  const mai = useMai()
  const tone = STATUS[s.status].tone
  const meta = [byline(s), inProgress(s) ? progressText(s) : s.episodes_count ? `${s.episodes_count} eps` : null].filter(Boolean).join(' · ')
  return (
    <button type="button" className="ds-lrow" onClick={() => mai.open(s.id)}>
      <span className="ds-lead"><Icon name={s.is_rewatching ? 'rewatch' : STATUS[s.status].icon} size={18} /></span>
      <span className="ds-t"><b>{s.title}</b>{meta && <span>{meta}</span>}</span>
      {!s.is_rewatching && tone && tone !== 'done' && <StatusChip status={tone} label={STATUS[s.status].label} />}
      {s.rating ? <span className="ds-num">{s.rating.toFixed(1)}</span> : null}
      <Icon name="right" size={16} />
    </button>
  )
}
