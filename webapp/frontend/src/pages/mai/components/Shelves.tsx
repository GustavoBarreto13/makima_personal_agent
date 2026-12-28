// Blocos do Início: em andamento, favoritas, atividade recente, próximos episódios, acervo e fila.

import { useState } from 'react'
import { Button, Icon, ProgressBar, SectionHeader, Stars } from '../../../design'
import { fmtRelative } from '../../../design/core/format'
import { useMai } from '../context'
import { epLabel, logLabel, progressOf, progressText } from '../lib/log'
import { STATUS, STATUS_ORDER } from '../lib/status'
import type { Series, UpcomingEpisode, WatchLog } from '../types'
import { Poster } from './Poster'

/** Botão de um toque: registra o próximo episódio. Trava enquanto salva, para dois toques não pularem um episódio. */
export function AdvanceButton({ series: s, size }: { series: Series; size?: 'sm' }) {
  const mai = useMai()
  const [busy, setBusy] = useState(false)
  if (s.next_episode == null) return <Button size={size} icon="episode" onClick={() => mai.openLog(s.id)}>Registrar</Button>
  const label = epLabel(s.next_season ?? null, s.next_episode, null)
  return (
    <Button size={size} variant="primary" icon="check" disabled={busy} aria-label={`Vi ${label} de ${s.title}`} onClick={() => { setBusy(true); void mai.advance(s).finally(() => setBusy(false)) }}>
      Vi {label}
    </Button>
  )
}

/** Até 6 séries em andamento, cada uma com o episódio à mão. */
export function WatchingShelf({ series }: { series: Series[] }) {
  const mai = useMai()
  if (series.length === 0) return null
  return (
    <section aria-labelledby="ma-watching">
      <SectionHeader title="Assistindo agora" id="ma-watching" action={<Button variant="ghost" size="sm" iconRight="right" onClick={() => mai.goto('catalog', 'assistindo')}>Ver todas</Button>} />
      <div className="ma-watch-grid">
        {series.slice(0, 6).map((s) => {
          const p = progressOf(s)
          return (
            <div key={s.id} className="ds-card ma-watch">
              <Poster title={s.title} src={s.poster_url} titleOnCover={false} onOpen={() => mai.open(s.id)} />
              <div className="ma-watch-b">
                <b className="ma-watch-t">{s.title}</b>
                <span className="ma-watch-s">{s.is_rewatching && <Icon name="rewatch" size={12} label="Reassistindo" />} {progressText(s)} episódios{s.next_title ? ` · ${s.next_title}` : ''}</span>
                {p !== null && <ProgressBar value={p * 100} label={`${Math.round(p * 100)}% de ${s.title}`} />}
                <AdvanceButton series={s} size="sm" />
              </div>
            </div>
          )
        })}
      </div>
    </section>
  )
}

export function FavoriteShelf({ favorites, onPick }: { favorites: Series[]; onPick: () => void }) {
  const mai = useMai()
  return (
    <section aria-labelledby="ma-fav">
      <SectionHeader title="Séries favoritas" id="ma-fav" action={<Button variant="ghost" size="sm" icon="edit" onClick={onPick}>{favorites.length ? 'Editar' : 'Escolher'}</Button>} />
      <div className="ma-fav-grid">
        {favorites.map((s) => <Poster key={s.id} title={s.title} src={s.poster_url} onOpen={() => mai.open(s.id)} />)}
        {favorites.length === 0 && <button type="button" className="ma-fav-add" onClick={onPick}><Icon name="add" size={20} /><span>Escolher favoritas</span></button>}
      </div>
    </section>
  )
}

export function RecentPanel({ logs }: { logs: WatchLog[] }) {
  const mai = useMai()
  return (
    <section className="ds-card ma-panel" aria-labelledby="ma-recent">
      <SectionHeader title="Atividade recente" id="ma-recent" action={<Button variant="ghost" size="sm" iconRight="right" onClick={() => mai.goto('diary')}>Diário</Button>} />
      {logs.length === 0 ? <p className="ds-hint">Nenhuma sessão ainda.</p> : (
        <div className="ma-plist">
          {logs.slice(0, 5).map((l) => (
            <button key={l.id} type="button" className="ma-prow" onClick={() => mai.open(l.series_id)}>
              <span className="ma-ptitle">{l.series_title}</span>
              <span className="ma-psub">{logLabel(l)} · {fmtRelative(l.watched_date, mai.today)}</span>
              {l.rating ? <Stars value={l.rating} /> : null}
            </button>
          ))}
        </div>
      )}
    </section>
  )
}

export function UpcomingPanel({ items }: { items: UpcomingEpisode[] }) {
  const mai = useMai()
  return (
    <section className="ds-card ma-panel" aria-labelledby="ma-up">
      <SectionHeader title="Próximos episódios" id="ma-up" action={<Button variant="ghost" size="sm" iconRight="right" onClick={() => mai.goto('upcoming')}>Ver todos</Button>} />
      {items.length === 0 ? <p className="ds-hint">Nenhuma data marcada para as séries que você está vendo.</p> : (
        <div className="ma-plist">
          {items.slice(0, 4).map((i) => (
            <button key={`${i.series_id}-${i.season_number}-${i.episode_number}`} type="button" className="ma-prow ma-prow-cal" onClick={() => mai.open(i.series_id)}>
              <span className="ma-cal" aria-hidden="true"><b>{Number(i.air_date.slice(8, 10))}</b><i>{i.air_date.slice(5, 7)}</i></span>
              <span className="ma-ptitle">{i.series_title}</span>
              <span className="ma-psub">{epLabel(i.season_number, i.episode_number, null)} · {fmtRelative(i.air_date, mai.today)}</span>
            </button>
          ))}
        </div>
      )}
    </section>
  )
}

/** Quantas séries há em cada situação; tocar abre o Catálogo filtrado. */
export function StatusPanel({ series }: { series: Series[] }) {
  const mai = useMai()
  const count = (st: string) => series.filter((s) => s.status === st).length
  return (
    <section className="ds-card ma-panel" aria-labelledby="ma-acervo">
      <SectionHeader title="Seu acervo" id="ma-acervo" mono={String(series.length)} />
      <div className="ma-split-bar" aria-hidden="true">
        {/* A largura de cada trecho é o dado: a fatia do acervo. */}
        {STATUS_ORDER.filter(count).map((st) => <i key={st} className={`ma-seg-${st}`} style={{ flexGrow: count(st) }} />)}
      </div>
      <div className="ma-legend">
        {STATUS_ORDER.map((st) => <button key={st} type="button" onClick={() => mai.goto('catalog', st)}><i className={`ma-dot ma-seg-${st}`} />{STATUS[st].label} <b>{count(st)}</b></button>)}
      </div>
    </section>
  )
}

export function QueueStrip({ series }: { series: Series[] }) {
  const mai = useMai()
  if (series.length === 0) return null
  return (
    <section aria-labelledby="ma-want">
      <SectionHeader title="Esperando na fila" id="ma-want" action={<Button variant="ghost" size="sm" iconRight="right" onClick={() => mai.goto('watchlist')}>Ver tudo</Button>} />
      <div className="ma-strip">
        {series.slice(0, 12).map((s) => (
          <div key={s.id} className="ma-want">
            <Poster title={s.title} src={s.poster_url} titleOnCover={false} onOpen={() => mai.open(s.id)} />
            <b className="ma-want-t">{s.title}</b>
            <span className="ma-want-s">{[s.network, s.seasons_count ? `${s.seasons_count} temp.` : null].filter(Boolean).join(' · ')}</span>
          </div>
        ))}
      </div>
    </section>
  )
}
