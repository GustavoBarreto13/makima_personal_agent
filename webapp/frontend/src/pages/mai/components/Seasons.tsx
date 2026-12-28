// Temporadas da série: abrir uma mostra os episódios. Marcar um episódio vale até ele; desmarcar, dele em diante.

import { useEffect, useState } from 'react'
import { Button, Icon, Img, ProgressBar } from '../../../design'
import { fmtDate } from '../../../design/core/format'
import { useMai } from '../context'
import { maiApi } from '../maiApi'
import type { Episode, Season } from '../types'

export function Seasons({ seriesId, seasons }: { seriesId: string; seasons: Season[] }) {
  const mai = useMai()
  // Abre na temporada em andamento, que é a que interessa.
  const [open, setOpen] = useState<number | null>(() => seasons.find((s) => s.season_number > 0 && s.watched_count > 0 && s.watched_count < (s.episode_count ?? 0))?.season_number ?? null)
  const [busy, setBusy] = useState(false)
  const change = async (run: Parameters<typeof mai.change>[1], done: string) => { setBusy(true); await mai.change(seriesId, run, done); setBusy(false) }

  return (
    <div className="ds-stack">
      {seasons.map((s) => {
        const n = s.season_number
        const total = s.episode_count ?? 0
        const done = total > 0 && s.watched_count >= total
        const name = s.name || `Temporada ${n}`
        return (
          <section key={s.id} className="ds-card ma-season">
            <div className="ma-season-h">
              <button type="button" className="ma-link" aria-expanded={open === n} onClick={() => setOpen(open === n ? null : n)}>
                <Icon name={open === n ? 'down' : 'right'} size={16} />
                <span><b>{name}</b><span className="ds-mono"> {s.watched_count}/{total}{s.air_date ? ` · ${s.air_date.slice(0, 4)}` : ''}</span></span>
              </button>
              {total > 0 && <Button size="sm" variant={done ? 'ghost' : undefined} icon={done ? undefined : 'check'} disabled={busy} onClick={() => void change(() => maiApi.setSeason(seriesId, n, !done), done ? `${name} desmarcada` : `${name} marcada`)}>{done ? 'Desmarcar' : 'Marcar toda'}</Button>}
            </div>
            {total > 0 && <ProgressBar value={(s.watched_count / total) * 100} label={`${s.watched_count} de ${total} episódios`} />}
            {open === n && <EpisodeList seriesId={seriesId} season={n} busy={busy} onToggle={(e) => void change(() => maiApi.setEpisode(seriesId, n, e.episode_number, !e.watched), e.watched ? `Desmarcado a partir do E${e.episode_number}` : `Marcado até o E${e.episode_number}`)} />}
          </section>
        )
      })}
    </div>
  )
}

function EpisodeList({ seriesId, season, busy, onToggle }: { seriesId: string; season: number; busy: boolean; onToggle: (e: Episode) => void }) {
  const { rev } = useMai()
  const [eps, setEps] = useState<Episode[] | null>()
  // Recarrega a cada gravação sem apagar a lista da tela.
  useEffect(() => {
    let live = true
    maiApi.episodes(seriesId, season).then((r) => { if (live) setEps(r) }).catch(() => { if (live) setEps((cur) => cur ?? null) })
    return () => { live = false }
  }, [seriesId, season, rev])
  if (eps === undefined) return <p className="ds-hint">Carregando episódios…</p>
  if (!eps?.length) return <p className="ds-hint">Sem lista de episódios. “Atualizar dados”, no menu, busca de novo.</p>
  return (
    <ul className="ma-eps">
      {eps.map((e) => {
        const title = e.title || `Episódio ${e.episode_number}`
        const soon = e.airing_status === 'agendado'
        return (
          <li key={e.id}>
            <details>
              <summary>
                <Img src={e.still_url} className="ma-still" fallback={<span className="ds-mono">{e.episode_number}</span>} />
                <span className="ds-t"><b>{title}</b><span>E{e.episode_number}{e.air_date ? ` · ${fmtDate(e.air_date)}` : ''}</span></span>
              </summary>
              <p>{e.overview || 'Sem sinopse.'}</p>
            </details>
            {soon
              ? <span className="ds-hint">Ainda não saiu</span>
              : <button type="button" role="checkbox" className="ma-check" aria-checked={e.watched} aria-label={`${title}: visto`} disabled={busy} onClick={() => onToggle(e)}>{e.watched && <Icon name="check" size={16} />}</button>}
          </li>
        )
      })}
    </ul>
  )
}
