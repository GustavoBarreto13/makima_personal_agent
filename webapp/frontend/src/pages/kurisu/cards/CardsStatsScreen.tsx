import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button, Distribution, EmptyState, ErrorState, Field, LoadingState, Page, SegmentedControl, Select, StatsPage, fmtNumber, pluralize, todayISO } from '../../../design'
import { useLoad } from '../lib/useLoad'
import { cardsApi, type CardsStats } from './api/cardsApi'
import { bucketRows, calendarPayload, dueRows, hourRows, maturityRows, retentionRows, type Horizon } from './core/stats'
import './cards.css'

type Period = keyof CardsStats['true_retention']
const PERIODS: { value: Period; label: string }[] = [{ value: 'today', label: 'Hoje' }, { value: 'week', label: 'Semana' }, { value: 'month', label: 'Mês' }, { value: 'year', label: 'Ano' }]
const HORIZONS: { value: `${Horizon}`; label: string }[] = [{ value: '7', label: '7 dias' }, { value: '30', label: '30 dias' }, { value: '90', label: '90 dias' }]

function Panels({ stats, today }: { stats: CardsStats; today: string }) {
  const [period, setPeriod] = useState<Period>('month')
  const [horizon, setHorizon] = useState<Horizon>(7)
  const { future_due: due, distributions, hours } = stats
  const load = { 7: due.next_7, 30: due.next_30, 90: due.next_90 }[horizon]
  const byHour = hourRows(hours.by_hour)
  return <>
    <section className="ds-panel ds-card">
      <div className="kc-row"><h3>Quanto você lembra</h3>
        <SegmentedControl label="Período" value={period} options={PERIODS} onChange={setPeriod} /></div>
      <Distribution max={100} buckets={retentionRows(stats.true_retention[period])} />
      <p className="kc-hint">Meta: {Math.round(stats.desired_retention * 100)}%. Ficar um pouco acima ou abaixo é normal. Maduro é o card com 21 dias ou mais entre revisões.</p>
      {hours.best_hour !== null && <p className="kc-hint">Você costuma lembrar mais por volta das {hours.best_hour}h.</p>}
    </section>
    <details className="ds-panel ds-card kc-more"><summary>Próximas revisões</summary>
      <div className="kc-form">
        <SegmentedControl label="Horizonte" value={`${horizon}`} options={HORIZONS} onChange={v => setHorizon(+v as Horizon)} />
        <Distribution buckets={dueRows(due.daily, horizon, today)} />
        <p className="kc-hint">{pluralize(load, 'card', 'cards')} em {horizon} dias. O primeiro dia inclui o que já está esperando.</p>
      </div>
    </details>
    <details className="ds-panel ds-card kc-more"><summary>Mais detalhes</summary>
      <div className="kc-form">
        <h3>Fase dos cards</h3><Distribution buckets={maturityRows(stats.maturity)} />
        <h3>Estabilidade</h3><p className="kc-hint">Por quanto tempo a memória de cada card tende a durar.</p>
        <Distribution buckets={bucketRows(distributions.stability)} />
        <h3>Dificuldade</h3><p className="kc-hint">De 1 (mais fácil) a 10 (mais difícil).</p>
        <Distribution buckets={bucketRows(distributions.difficulty)} />
        {byHour.length > 0 && <><h3>Acertos por hora</h3><Distribution max={100} buckets={byHour} /></>}
      </div>
    </details>
  </>
}

function Numbers({ deckId }: { deckId?: number }) {
  const today = todayISO()
  const year = +today.slice(0, 4)
  const { state, retry } = useLoad(() => cardsApi.stats(deckId), [])
  if (state.status === 'loading') return <Page wide><LoadingState variant="stat" count={4} /></Page>
  if (state.status === 'error') return <Page wide><ErrorState title="Não foi possível abrir as estatísticas" onRetry={retry} /></Page>
  const stats = state.data
  const cards = Object.values(stats.maturity).reduce((sum, n) => sum + n, 0)
  if (!cards && !stats.calendar.length) return <Page wide><EmptyState icon="stats" title="Ainda não há o que mostrar" hint="Os números aparecem aqui depois das primeiras revisões." /></Page>
  const answers = (n: number) => pluralize(n, 'resposta', 'respostas')
  return <StatsPage compare={false} payload={calendarPayload(stats, year)} today={today}
    hero={{ eyebrow: 'Kurisu · Flashcards', summary: <span>{fmtNumber(cards)} {cards === 1 ? 'card' : 'cards'} na coleção. Cada um no seu ritmo.</span> }}
    afterHero={<Panels stats={stats} today={today} />}
    minYear={year} maxYear={year} onYear={() => {}} // o calendário cobre 365 dias: o ano anterior viria pela metade
    heatThresholds={[1, 20, 50, 100]} formatDaily={answers} heatmapTitle={`Dias com estudo em ${year}`} monthlyTitle="Respostas por mês"
    emptyHint="Os números deste ano aparecem depois da primeira revisão." />
}

/** Estatísticas dos flashcards: `/kurisu/cards/estatisticas`. Sem sequências, recordes ou dias perdidos. */
export default function CardsStatsScreen() {
  const navigate = useNavigate()
  const [deckId, setDeckId] = useState(0)
  // Sem a lista de baralhos, as estatísticas da coleção continuam abrindo.
  const { state } = useLoad(() => cardsApi.decks().then(r => r.decks), [])
  const decks = state.status === 'ok' ? state.data : []
  return <div className="kc-stats">
    <Page wide>
      <div className="kc-row">
        <Button icon="left" variant="ghost" onClick={() => navigate('/kurisu/cards')}>Baralhos</Button>
        <Field label="Baralho">{control => <Select {...control} value={deckId} onChange={e => setDeckId(+e.target.value)}>
          <option value={0}>Todos</option>
          {decks.map(d => <option key={d.id} value={d.id}>{d.name.split('::').join(' / ')}</option>)}
        </Select>}</Field>
      </div>
    </Page>
    <Numbers key={deckId} deckId={deckId || undefined} />
  </div>
}
