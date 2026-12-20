// "Padrões" da Maomao (spec 084, Fatia 3): leitura gentil dos últimos dias para levar à consulta.
// Sem sequência, sem percentual, sem meta, sem cor de alerta e sem apontar alimento como causa de sintoma.
import { useEffect, useState } from 'react'
import { Button, EmptyState, ErrorState, Hero, InfoRow, LoadingState, RankList, SectionHeader, SegmentedControl } from '../../design'
import { gutLabels, getExperiments, getStats, liters, pluralize, shortDay, verdictLabels, type Experiment, type GutState, type Stats, type TimelineDay } from './maomao'
import type { Actions } from './MaomaoShell'

const levels = ['', 'baixo', 'médio', 'alto']
const sleepLabels = ['', 'sono ruim', 'sono ok', 'sono bom']

type Loaded<T> = { status: 'loading' } | { status: 'error' } | { status: 'ok'; data: T }

/**
 * Carrega algo para um conjunto de parâmetros (`deps`). O resultado é amarrado a esses parâmetros:
 * ao trocar o período, nunca aparecem dados do período anterior; mostra carregando e, se falhar, erro recuperável.
 */
function useRemote<T>(load: () => Promise<T>, deps: unknown[]): [Loaded<T>, () => void] {
  const key = JSON.stringify(deps)
  const [result, setResult] = useState<{ key: string; state: Loaded<T> }>({ key, state: { status: 'loading' } })
  const [tries, setTries] = useState(0)
  useEffect(() => {
    let live = true
    load()
      .then((data) => live && setResult({ key, state: { status: 'ok', data } }))
      .catch(() => live && setResult({ key, state: { status: 'error' } }))
    return () => {
      live = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, tries])
  const state: Loaded<T> = result.key === key ? result.state : { status: 'loading' }
  return [state, () => { setResult({ key, state: { status: 'loading' } }); setTries((n) => n + 1) }]
}

/** Uma frase com o contexto do dia: fase sempre; sono, estresse, cansaço e Violet quando existirem. */
function contextOf(t: TimelineDay): string {
  const parts: string[] = []
  if (t.sleep_quality) parts.push(sleepLabels[t.sleep_quality])
  if (t.stress_level) parts.push(`estresse ${levels[t.stress_level]}`)
  if (t.fatigue_level) parts.push(`cansaço ${levels[t.fatigue_level]}`)
  if (t.violet.length) parts.push(`Violet: ${t.violet.slice(0, 3).map((e) => (e.intensity == null ? e.name : `${e.name} (${e.intensity})`)).join(', ')}`)
  if (t.frequencia_max != null) parts.push(`${t.frequencia_max}x ao banheiro`)
  if (t.consistencias.length) parts.push(`consistência ${t.consistencias.join('/')}`)
  parts.push(`${t.blocks_nourished} ${t.blocks_nourished === 1 ? 'bloco nutrido' : 'blocos nutridos'}`)
  return parts.join(' · ')
}

function ExperimentHistory({ rev }: { rev: number }) {
  const [state, retry] = useRemote(getExperiments, [rev])
  if (state.status === 'loading') return <LoadingState variant="row" />
  if (state.status === 'error') return <ErrorState title="Não consegui carregar os experimentos" onRetry={retry} />
  const items: Experiment[] = [...(state.data.active_experiment ? [state.data.active_experiment] : []), ...state.data.recent]
  if (!items.length) return <EmptyState icon="sparkles" title="Nenhum experimento ainda" hint="Quando quiser, comece um pequeno na tela Hoje." />
  return (
    <div className="ds-list">
      {items.map((e) => (
        <InfoRow key={e.id} title={e.title} detail={
            e.status === 'completed'
              ? [e.verdict ? verdictLabels[e.verdict] : 'Concluído', e.review].filter(Boolean).join(' · ')
              : `Em andamento · ${e.periods_done} ${e.periods_done === 1 ? 'dia registrado' : 'dias registrados'}`
          } />
      ))}
    </div>
  )
}

export function StatsView({ open, rev }: Actions & { rev: number }) {
  const [days, setDays] = useState(30)
  const [state, retry] = useRemote(() => getStats(days), [days, rev])
  const cta = (
    <Button variant="primary" icon="page" onClick={() => open({ kind: 'report' })}>
      Relatório de consulta
    </Button>
  )
  return (
    <>
      <Hero
        eyebrow="Padrões"
        eyebrowIcon="stats"
        title="Um retrato gentil dos seus dias"
        meta={<span>Para entender com calma e levar à consulta. Nada aqui é cobrança.</span>}
        actions={cta}
      />
      <SegmentedControl<string>
        label="Período"
        value={String(days)}
        options={[14, 30, 60].map((d) => ({ value: String(d), label: `${d} dias` }))}
        onChange={(v) => setDays(Number(v))}
      />
      {state.status === 'loading' && <LoadingState variant="row" />}
      {state.status === 'error' && <ErrorState onRetry={retry} />}
      {state.status === 'ok' && <StatsBody stats={state.data} rev={rev} />}
      <section>
        <SectionHeader title="Experimentos semanais" />
        <ExperimentHistory rev={rev} />
      </section>
    </>
  )
}

/** Barra proporcional só dos dias com fase anotada (sem segmento de "sem registro", para não parecer lacuna). */
function PhaseBar({ timeline }: { timeline: TimelineDay[] }) {
  const count = (g: GutState) => timeline.filter((t) => t.gut_state === g).length
  const parts: { key: string; label: string; n: number }[] = [
    { key: 'estavel', label: 'Estável', n: count('estavel') },
    { key: 'sensivel', label: 'Sensível', n: count('sensivel') },
    { key: 'crise', label: 'Crise', n: count('crise') },
  ]
  const sum = parts.reduce((n, p) => n + p.n, 0)
  if (!sum) return <p className="mm-soft">Ainda não há fases anotadas neste período.</p>
  return (
    <div className="mm-phase">
      <div className="mm-phasebar" role="img" aria-label={parts.map((p) => `${p.label}: ${p.n} ${pluralize(p.n, 'dia', 'dias')}`).join(', ')}>
        {parts.filter((p) => p.n > 0).map((p) => (
          <span key={p.key} data-phase={p.key} style={{ flexGrow: p.n }} />
        ))}
      </div>
      <ul className="mm-legend">
        {parts.map((p) => (
          <li key={p.key} data-phase={p.key}>
            <i aria-hidden="true" />
            {p.label} · {p.n} {pluralize(p.n, 'dia', 'dias')}
          </li>
        ))}
      </ul>
      <p className="mm-soft">{sum} {pluralize(sum, 'dia anotado', 'dias anotados')} no período.</p>
    </div>
  )
}

/** Série de peso em pontos e linha neutra (sem cor de ganho ou perda). */
function WeightLine({ series }: { series: Stats['weight_series'] }) {
  const pts = series.slice(-12)
  const values = pts.map((p) => p.weight_kg)
  const lo = Math.min(...values)
  const hi = Math.max(...values)
  const span = hi - lo || 1
  const x = (i: number) => (pts.length === 1 ? 150 : 12 + (i * 276) / (pts.length - 1))
  const y = (v: number) => hi === lo ? 48 : 80 - ((v - lo) / span) * 64
  return (
    <figure className="mm-weight">
      <svg viewBox="0 0 300 96" role="img" aria-label={`Peso: de ${String(pts[0].weight_kg).replace('.', ',')} kg a ${String(pts[pts.length - 1].weight_kg).replace('.', ',')} kg`}>
        {pts.length > 1 && <polyline points={pts.map((p, i) => `${x(i)},${y(p.weight_kg)}`).join(' ')} />}
        {pts.map((p, i) => (
          <circle key={p.day} cx={x(i)} cy={y(p.weight_kg)} r="4" />
        ))}
      </svg>
      <figcaption className="mm-readings">
        {pts.map((p) => (
          <span key={p.day}>
            {shortDay(p.day)}
            <strong>{String(p.weight_kg).replace('.', ',')} kg</strong>
          </span>
        ))}
      </figcaption>
    </figure>
  )
}

function StatsBody({ stats, rev }: { stats: Stats; rev: number }) {
  void rev
  const thermo = stats.gentle_thermometer
  const windows = stats.appetite_windows.filter((w) => w.count > 0)
  const timeline = stats.multifactor_timeline.filter((t) => t.has_symptoms || t.blocks_nourished > 0 || (t.gut_state !== null && t.gut_state !== 'estavel') || t.violet.length > 0)
  const recent = [...timeline].reverse().slice(0, 14)
  const water = stats.hydration_daily_ml
  const avg = water.length ? Math.round(water.reduce((s, h) => s + h.total_ml, 0) / water.length) : 0
  const stableDays = stats.multifactor_timeline.filter((t) => t.gut_state === 'estavel').length
  const avgValue = avg >= 1000 ? (avg / 1000).toFixed(1).replace('.', ',') : String(avg)
  const maxWater = Math.max(1, ...water.slice(-14).map((h) => h.total_ml))
  const kpis = [
    { key: 'care', label: 'Dias com cuidado', value: String(thermo.days_with_care), unit: pluralize(thermo.days_with_care, 'dia', 'dias') },
    { key: 'blocks', label: 'Blocos nutridos', value: String(thermo.blocks_nourished), unit: '' },
    { key: 'stable', label: 'Dias estáveis', value: String(stableDays), unit: pluralize(stableDays, 'dia', 'dias') },
    { key: 'water', label: 'Hidratação média', value: water.length ? avgValue : '—', unit: water.length ? (avg >= 1000 ? 'L' : 'ml') : '' },
  ]
  return (
    <>
      <div className="mm-kpis" aria-label="Resumo do período">
        {kpis.map((k) => (
          <div key={k.key} className="ds-kpi ds-card">
            <span className="ds-mono">{k.label}</span>
            <span className="ds-v">
              {k.value}
              {k.unit && <small>{k.unit}</small>}
            </span>
          </div>
        ))}
      </div>

      <section>
        <SectionHeader title="Termômetro Gentil de Nutrição" />
        <p className="mm-note">{thermo.message}</p>
      </section>

      <section>
        <SectionHeader title="Fases do intestino" mono="dias por fase" />
        <PhaseBar timeline={stats.multifactor_timeline} />
      </section>

      <div className="mm-two">
        <section className="mm-card">
          <SectionHeader title="Top Safe Foods" mono="o que caiu bem" />
          {stats.top_safe_foods.length ? (
            <RankList
              items={stats.top_safe_foods.map((f) => ({
                label: [f.title, f.confirmed_count ? `caiu bem ${f.confirmed_count}×` : '', f.consumed_count ? `comido sem avaliação ${f.consumed_count}×` : ''].filter(Boolean).join(' · '),
                count: f.times,
              }))}
            />
          ) : (
            <EmptyState icon="food" title="Ainda sem dados suficientes" hint="Conforme você registra como cada prato caiu, ele aparece aqui." />
          )}
        </section>
        <section className="mm-card">
          <SectionHeader title="Janela de Melhor Apetite" mono="quando você mais se alimenta" />
          {windows.length ? (
            <RankList items={windows.map((w) => ({ label: w.window, count: w.count }))} />
          ) : (
            <EmptyState icon="clock" title="Sem registros neste período" hint="Os horários aparecem conforme você registra os blocos." />
          )}
        </section>
      </div>

      <section>
        <SectionHeader title="Linha do tempo multifatorial" />
        <p className="mm-note">
          Sintomas variam com a fase do intestino, o sono, o estresse e o cansaço. Por isso este quadro não aponta nenhum alimento como causa.
        </p>
        {recent.length ? (
          <div className="ds-list">
            {recent.map((t) => (
              <InfoRow
                key={t.day}
                title={shortDay(t.day)}
                value={t.gut_state ? gutLabels[t.gut_state] : 'Sem fase'}
                detail={[contextOf(t), t.has_symptoms ? t.note : ''].filter(Boolean).join(' — ')}
              />
            ))}
          </div>
        ) : (
          <EmptyState icon="days" title="Nada registrado neste período" hint="Quando houver registros, o contexto de cada dia aparece aqui." />
        )}
      </section>

      <div className="mm-two">
        <section className="mm-card">
          <SectionHeader title="Hidratação" />
          {water.length ? (
            <>
              <p className="mm-soft">Média de {liters(avg)} nos dias com registro.</p>
              <div className="mm-minibars">
                {water.slice(-14).reverse().map((h) => (
                  <div key={h.day}>
                    <span>{shortDay(h.day)}</span>
                    <i aria-hidden="true" style={{ inlineSize: `${(h.total_ml / maxWater) * 100}%` }} />
                    <strong>{liters(h.total_ml)}</strong>
                  </div>
                ))}
              </div>
            </>
          ) : (
            <EmptyState icon="water" title="Sem registros de líquidos" hint="Marque as garrafas na tela Hoje quando quiser." />
          )}
        </section>
        {stats.weight_series.length > 0 && (
          <section className="mm-card">
            <SectionHeader title="Peso" mono="só para a consulta" />
            <WeightLine series={stats.weight_series} />
          </section>
        )}
      </div>

      <section>
        <SectionHeader title="Suplementação" />
        <p>{stats.supplement_summary}</p>
      </section>
    </>
  )
}
