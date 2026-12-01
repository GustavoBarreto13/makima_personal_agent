// Cinema (Akane): "o que assistir hoje" — um filme sorteado da watchlist, fixo para o dia (pickMovie).
// "Outro" anda para o próximo da ordem embaralhada do dia; "Vi hoje" registra a sessão (POST /api/movies/{id}/watch) com Desfazer.

import { useMemo, useState } from 'react'
import { Icon } from '../../../design'
import { Cover, Frame, Header, Stale, hue, stateBody, type CommonProps } from './shared'
import { WATCHLIST, localDayKey, pickMovie } from './widgetData'

export function CinemaWidget({ cols, state, discreet, time }: CommonProps & { cols: number }) {
  const [skips, setSkips] = useState(0)
  const [seen, setSeen] = useState(false)
  const day = useMemo(() => localDayKey(), [])
  const m = pickMovie(WATCHLIST, day, skips)
  const wide = cols > 2
  const body = stateBody(state, { icon: 'cinema', text: 'Watchlist vazia' }, !wide)
  const meta = m ? `${m.year} · ${Math.floor(m.runtime / 60)}h${String(m.runtime % 60).padStart(2, '0')} · ${m.genre}` : ''
  const poster = m ? (discreet ? <span className="wg-cover wg-hue" data-size="lg" style={hue(m.hue)} aria-hidden="true"><Icon name="cinema" size={22} /></span> : <Cover title={m.title} h={m.hue} size="lg" />) : null

  return (
    <Frame cols={cols} rows={2} name="Filme de hoje" agent="akane">
      <Header title={wide ? 'Filme de hoje' : 'Hoje'} add={false} icon="cinema" />
      {body ?? (m && (
        <div className="wg-cn wg-hue" style={hue(m.hue)} data-wide={wide}>
          <div className="wg-cn-m">
            {wide && poster}
            <span className="wg-cn-t">
              <b>{discreet ? 'Filme da watchlist' : m.title}</b>
              <small>{discreet ? `${WATCHLIST.length} na fila` : seen ? 'Registrado na sua cinemateca' : meta}</small>
            </span>
          </div>
          <div className="wg-cn-a">
            {seen
              ? <span className="wg-undo"><Icon name="success" size={16} />Visto hoje<button type="button" onClick={() => setSeen(false)}>Desfazer</button></span>
              : <>
                  <button type="button" className="wg-step wg-step-ghost" aria-label="Sortear outro filme" onClick={() => setSkips((n) => n + 1)}>{wide ? 'Outro' : <Icon name="rewatch" size={16} />}</button>
                  <button type="button" className="wg-step" aria-label={`Marcar como visto: ${m.title}`} onClick={() => setSeen(true)}>{wide ? 'Vi hoje' : 'Vi'}</button>
                </>}
          </div>
        </div>
      ))}
      <Stale state={state} time={time} />
    </Frame>
  )
}
