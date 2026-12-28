// Próximos: episódios com data marcada das séries que você está vendo, dia a dia.

import { addDaysISO, fmtDateLong } from '../../../design/core/format'
import { EmptyState, ErrorState, LoadingState, Page, SectionHeader } from '../../../design'
import { Poster } from '../components/Poster'
import { useMai } from '../context'
import { epLabel } from '../lib/log'
import { useLoad } from '../lib/useLoad'
import { maiApi } from '../maiApi'

export function Upcoming() {
  const mai = useMai()
  const { state, retry } = useLoad(() => maiApi.upcoming(), [mai.rev])
  if (state.status === 'loading') return <Page><LoadingState variant="row" count={4} /></Page>
  if (state.status === 'error') return <Page><ErrorState onRetry={retry} /></Page>
  if (state.data.length === 0) return <Page><EmptyState icon="airing" title="Nenhuma data marcada" hint="Quando uma série que você está vendo ganhar episódio novo, ele aparece aqui." /></Page>
  const label = (d: string) => (d === mai.today ? 'Hoje' : d === addDaysISO(mai.today, 1) ? 'Amanhã' : fmtDateLong(d))
  // O servidor já manda em ordem de data.
  const days = [...new Set(state.data.map((i) => i.air_date))]
  return (
    <Page>
      {days.map((day) => (
        <section key={day}>
          <SectionHeader title={label(day)} />
          {state.data.filter((i) => i.air_date === day).map((i) => (
            <div key={`${i.series_id}-${i.season_number}-${i.episode_number}`} className="ma-row">
              <Poster title={i.series_title} src={i.poster_url} small onOpen={() => mai.open(i.series_id)} />
              <button type="button" className="ma-link ma-row-main" onClick={() => mai.open(i.series_id)}>
                <b className="ma-row-t">{i.series_title}</b>
                <span className="ma-row-s">{epLabel(i.season_number, i.episode_number, null)}{i.title ? ` · ${i.title}` : ''}</span>
              </button>
            </div>
          ))}
        </section>
      ))}
    </Page>
  )
}
