// "Padrões" da Maomao (spec 084, Fatia 3): leitura gentil dos últimos dias para levar à consulta.
// Sem sequência, sem percentual, sem meta, sem cor de alerta e sem apontar alimento como causa de sintoma.
import { useEffect, useState } from 'react'
import { Button, EmptyState, ErrorState, Hero, LoadingState, RankList, SectionHeader, SegmentedControl } from '../../design'
import { gutLabels, getExperiments, getStats, liters, shortDay, verdictLabels, type Experiment, type Stats, type TimelineDay } from './maomao'
import type { Actions } from './MaomaoShell'

const levels = ['', 'baixo', 'médio', 'alto']
const sleepLabels = ['', 'sono ruim', 'sono ok', 'sono bom']

/** Linha estática (sem clique): título + detalhe, só com tokens do design. */
function StaticRow({ title, meta }: { title: string; meta?: string }) {
  return (
    <div className="mm-row">
      <div className="mm-row-body">
        <strong>{title}</strong>
        {meta ? <span className="mm-soft">{meta}</span> : null}
      </div>
    </div>
  )
}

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
  const parts = [`Fase: ${t.gut_state ? gutLabels[t.gut_state] : 'não registrada'}`]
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
    <>
      {items.map((e) => (
        <StaticRow key={e.id} title={e.title} meta={
            e.status === 'completed'
              ? [e.verdict ? verdictLabels[e.verdict] : 'Concluído', e.review].filter(Boolean).join(' · ')
              : `Em andamento · ${e.periods_done} ${e.periods_done === 1 ? 'dia registrado' : 'dias registrados'}`
          } />
      ))}
    </>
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

function StatsBody({ stats, rev }: { stats: Stats; rev: number }) {
  void rev
  const thermo = stats.gentle_thermometer
  const windows = stats.appetite_windows.filter((w) => w.count > 0)
  const timeline = stats.multifactor_timeline.filter((t) => t.has_symptoms || t.blocks_nourished > 0 || (t.gut_state !== null && t.gut_state !== 'estavel') || t.violet.length > 0)
  const recent = [...timeline].reverse().slice(0, 14)
  const water = stats.hydration_daily_ml
  const avg = water.length ? Math.round(water.reduce((s, h) => s + h.total_ml, 0) / water.length) : 0
  return (
    <>
      <section>
        <SectionHeader title="Termômetro Gentil de Nutrição" />
        <p className="mm-note">{thermo.message}</p>
        {thermo.days_with_care > 0 && (
          <p className="mm-soft">
            {thermo.days_with_care} {thermo.days_with_care === 1 ? 'dia' : 'dias'} com cuidado · {thermo.blocks_nourished} blocos nutridos
          </p>
        )}
      </section>

      <section>
        <SectionHeader title="Top Safe Foods" mono="o que caiu bem" />
        {stats.top_safe_foods.length ? (
          <RankList items={stats.top_safe_foods.map((f) => ({
              label: [f.title, f.confirmed_count ? `caiu bem ${f.confirmed_count}×` : '', f.consumed_count ? `comido sem avaliação ${f.consumed_count}×` : ''].filter(Boolean).join(' · '),
              count: f.times,
            }))} />
        ) : (
          <EmptyState icon="food" title="Ainda sem dados suficientes" hint="Conforme você registra como cada prato caiu, ele aparece aqui." />
        )}
      </section>

      <section>
        <SectionHeader title="Janela de Melhor Apetite" mono="quando você mais se alimenta" />
        {windows.length ? (
          <RankList items={windows.map((w) => ({ label: w.window, count: w.count }))} />
        ) : (
          <EmptyState icon="clock" title="Sem registros neste período" hint="Os horários aparecem conforme você registra os blocos." />
        )}
      </section>

      <section>
        <SectionHeader title="Linha do tempo multifatorial" />
        <p className="mm-note">
          Sintomas variam com a fase do intestino, o sono, o estresse e o cansaço. Por isso este quadro não aponta nenhum alimento como causa.
        </p>
        {recent.length ? (
          recent.map((t) => (
            <StaticRow key={t.day} title={shortDay(t.day)} meta={[contextOf(t), t.has_symptoms ? t.note : ''].filter(Boolean).join(' — ')} />
          ))
        ) : (
          <EmptyState icon="days" title="Nada registrado neste período" hint="Quando houver registros, o contexto de cada dia aparece aqui." />
        )}
      </section>

      <section>
        <SectionHeader title="Hidratação" />
        {water.length ? (
          <>
            <p className="mm-soft">Média de {liters(avg)} nos dias com registro.</p>
            {water.slice(-7).map((h) => (
              <StaticRow key={h.day} title={shortDay(h.day)} meta={liters(h.total_ml)} />
            ))}
          </>
        ) : (
          <EmptyState icon="water" title="Sem registros de líquidos" hint="Marque as garrafas na tela Hoje quando quiser." />
        )}
      </section>

      {stats.weight_series.length > 0 && (
        <section>
          <SectionHeader title="Peso" mono="só para a consulta" />
          {stats.weight_series.slice(-8).map((w) => (
            <StaticRow key={w.day} title={shortDay(w.day)} meta={`${String(w.weight_kg).replace('.', ',')} kg`} />
          ))}
        </section>
      )}

      <section>
        <SectionHeader title="Suplementação" />
        <p>{stats.supplement_summary}</p>
      </section>
    </>
  )
}
