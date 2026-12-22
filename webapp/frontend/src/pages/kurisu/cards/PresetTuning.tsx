import { useEffect, useRef, useState } from 'react'
import { Button, Icon, SettingRow, confirm, fmtNumber, toast } from '../../../design'
import { cardsApi } from './api/cardsApi'
import type { Preset } from './core/presets'
import { exclusive, explainSave, isFinal, offerUndo, pastAction, track } from './undo'

const RETENTIONS = [0.8, 0.85, 0.9, 0.95]
const percent = (n: number) => Math.round(n * 100) + '%'

/** Um cálculo do servidor. O resultado só vale para as opções que o geraram: se elas mudam, ele sai da tela. */
function useCalc<T>(preset: Preset, run: () => Promise<T>) {
  const key = JSON.stringify(preset)
  const [result, setResult] = useState<{ key: string; data?: T; error?: string }>()
  const [busy, setBusy] = useState(false)
  const start = async () => {
    setBusy(true)
    setResult(undefined)
    try {
      const data = await run()
      setResult({ key, data })
    } catch (err) {
      setResult({ key, error: isFinal(err) ? explainSave(err) : 'Não foi possível calcular agora. Tente de novo em instantes.' })
    } finally { setBusy(false) }
  }
  const { data, error } = result?.key === key ? result : {}
  return { data, error, busy, start }
}
const Problem = ({ text }: { text?: string }) => text ? <div className="kc-same" role="alert"><Icon name="info" size={16} /><p>{text}</p></div> : null

/** Quanto estudo cada nível de lembrança pede. Escolher um só mexe no controle; gravar continua no Salvar. */
export function LoadSimulator({ preset, retention, onPick }: { preset: Preset; retention: number; onPick: (retention: number) => void }) {
  const { data, error, busy, start } = useCalc(preset, () => cardsApi.simulate(preset.id, [...new Set([...RETENTIONS, retention])].sort()))
  const empty = data && !data.cards && !data.new_cards
  return <details className="kc-more"><summary>Ver a carga prevista</summary>
    <div className="kc-form">
      <p className="kc-hint">Uma estimativa de quanto estudo cada nível pede, com as opções já salvas.</p>
      <Button icon="graph" disabled={busy} onClick={() => void start()}>{busy ? 'Calculando…' : 'Simular 90 dias'}</Button>
      <Problem text={error} />
      <div role="status">
        {empty && <p className="kc-hint">Ainda não há cards para simular.</p>}
        {data && !empty && data.results.map(r => {
          const used = percent(r.retention) === percent(retention)
          return <SettingRow key={r.retention} title={'Lembrar ' + percent(r.retention)}
            help={`Cerca de ${fmtNumber(Math.round(r.avg_reviews_per_day))} cards e ${fmtNumber(Math.ceil(r.avg_minutes_per_day))} min por dia${r.retention === data.recommended_retention ? '. Rende mais pelo tempo.' : ''}`}>
            <Button size="sm" disabled={used} aria-label={used ? `Lembrar ${percent(r.retention)}: em uso` : 'Usar ' + percent(r.retention)}
              onClick={() => onPick(r.retention)}>{used ? 'Em uso' : 'Usar'}</Button>
          </SettingRow>
        })}
      </div>
    </div>
  </details>
}

/** Procura, no histórico de respostas, parâmetros que preveem melhor a memória. Aplicar pede confirmação e tem Desfazer. */
export function WeightsTuner({ preset, users, disabled, onApplied }: { preset: Preset; users: string[]; disabled: boolean; onApplied: () => void }) {
  const { data, error, busy, start } = useCalc(preset, () => cardsApi.optimize(preset.id))
  const [applying, setApplying] = useState(false)
  const [refused, setRefused] = useState('')
  const search = useRef<HTMLDivElement>(null)
  const alive = useRef(false)
  useEffect(() => { alive.current = true; return () => { alive.current = false } }, [])

  async function apply(weights: number[]) {
    setRefused('')
    const others = users.length ? ` Também vale para ${users.slice(0, 2).join(', ')}${users.length > 2 ? ` e mais ${users.length - 2}` : ''}.` : ''
    if (!await confirm({ title: 'Aplicar o ajuste?', body: `As próximas revisões passam a usar os novos parâmetros.${others} Dá para desfazer depois.`, confirmLabel: 'Aplicar' })) return
    const ran = await exclusive(async () => {
      setApplying(true)
      const unsure = pastAction(a => a.lostWeights?.preset === preset.id && String(a.lostWeights.weights) === String(weights))
      try {
        const { revision_id } = await track(cardsApi.applyWeights(preset.id, weights))
        if (revision_id) offerUndo({ kind: 'preset', text: 'Ajuste aplicado.', steps: [{ on: 'presets', revision: revision_id }] }, false, unsure)
        else toast('As opções já estavam assim.')
      } catch (err) {
        if (isFinal(err)) {
          if (alive.current) setRefused(explainSave(err))
          else toast(explainSave(err))
          return
        }
        offerUndo({ kind: 'preset', text: 'A resposta não chegou, e a mudança pode ter sido feita.', lostWeights: { preset: preset.id, weights } }, false, unsure)
      } finally { setApplying(false) }
      // O botão Aplicar some: o foco volta para o que fica.
      search.current?.querySelector('button')?.focus()
      onApplied()
    })
    if (!ran) toast('Só um instante: a ação anterior está terminando.')
  }

  return <section><h3>Ajuste ao seu histórico</h3>
    <p className="kc-hint">Procura, nas suas respostas, a melhor hora de cada card voltar. Pode levar uns 20 segundos.</p>
    <div className="kc-links" ref={search}>
      <Button icon="sparkles" disabled={busy || applying} onClick={() => { setRefused(''); void start() }}>{busy ? 'Procurando…' : 'Procurar ajuste'}</Button>
      {data?.ready && data.improved && <Button variant="primary" icon="check" disabled={disabled || applying} onClick={() => void apply(data.weights)}>
        {applying ? 'Aplicando…' : 'Aplicar ajuste'}</Button>}
    </div>
    <Problem text={error || refused} />
    <p className="kc-hint" role="status">{!data ? '' : !data.ready ? `O ajuste funciona a partir de ${data.required} respostas. Até lá, os valores de fábrica já servem bem.`
      : !data.improved ? 'As opções de agora já são as melhores para o seu histórico.' : 'Encontrei um ajuste que combina melhor com as suas respostas.'}</p>
  </section>
}
