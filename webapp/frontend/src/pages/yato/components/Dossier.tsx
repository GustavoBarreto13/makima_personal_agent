// Dossiê de mobilidade de uma cidade: a estratégia, os 7 passos com o que foi visto, e o assistente que faz um passo por vez.

import { useState } from 'react'
import { fmtDate } from '../../../design/core/format'
import { Button, ErrorState, Field, Icon, LoadingState, Modal, ProgressBar, SectionHeader, Select, Tag, Textarea, type IconName } from '../../../design'
import { useLoad } from '../../mai/lib/useLoad'
import { useYato } from '../context'
import { localDay } from '../lib/trips'
import { DEFAULT_SOURCE, SOURCES, STEPS, STEP_BY_KEY, STRATEGY } from '../steps'
import type { CheckKey, CheckSource, DossierResponse, MobilityCheck, Verdict } from '../types'
import { yatoApi, type CheckBody } from '../yatoApi'

const VERDICT: Record<Verdict, { label: string; icon: IconName }> = {
  confirmado: { label: 'Tem', icon: 'check' }, ausente: { label: 'Não tem', icon: 'close' }, inconclusivo: { label: 'Não deu para saber', icon: 'info' },
  pendente: { label: 'Falta ver', icon: 'clock' }, na: { label: 'Não se aplica', icon: 'info' },
}
/** Passos sobre carro e ônibus, que não fazem sentido em vila sem rua. */
const MOTOR: CheckKey[] = ['uber', '99', 'indrive', 'transporte_publico']
const SOURCE: Record<string, string> = Object.fromEntries(SOURCES)

/** Assistente: abre no primeiro passo que falta e avança sozinho ao salvar. Dá para pular e parar a qualquer hora. */
function Protocol({ data, start, onClose }: { data: DossierResponse; start: CheckKey; onClose: () => void }) {
  const yato = useYato()
  const { city, state_uf: uf, pedestrian_scale } = data.dossier
  const steps = pedestrian_scale ? STEPS.filter((s) => !MOTOR.includes(s.key)) : STEPS
  const [at, setAt] = useState(Math.max(0, steps.findIndex((s) => s.key === start)))
  const step = steps[at]
  const current = data.checks.find((c) => c.check_key === step.key)
  const fresh = (key: CheckKey) => {
    const c = data.checks.find((x) => x.check_key === key)
    return { evidence: c?.evidence ?? '', source: c?.source ?? DEFAULT_SOURCE[key] }
  }
  const [f, setF] = useState<{ evidence: string; source: CheckSource }>(() => fresh(step.key))
  const [saving, setSaving] = useState(false)
  const go = (n: number) => { if (n >= steps.length) { onClose(); return } setAt(n); setF(fresh(steps[n].key)) }
  const save = async (verdict: CheckBody['verdict']) => {
    setSaving(true)
    const ok = await yato.act(() => yatoApi.saveCheck(uf, city, step.key, { verdict, source: f.source, evidence: f.evidence.trim() || null }), `${step.name}: ${VERDICT[verdict].label.toLowerCase()}`, (r) => yatoApi.undoCheck(uf, city, r))
    setSaving(false)
    if (ok) go(at + 1)
  }
  return (
    <Modal title={`Como me locomover em ${city}`} onClose={onClose}
      footer={<><Button variant="ghost" icon="left" disabled={at === 0} onClick={() => go(at - 1)}>Voltar</Button><Button onClick={() => go(at + 1)}>Pular por ora</Button></>}>
      <div className="ds-stack">
        <div className="yt-prog"><ProgressBar value={at + 1} max={steps.length} label={`Passo ${at + 1} de ${steps.length}`} /><span className="ds-mono">{at + 1} de {steps.length}</span></div>
        <h3 className="yt-step">{step.name}</h3>
        {current && current.verdict !== 'pendente' && <p className="yt-note"><Icon name={VERDICT[current.verdict].icon} size={16} /> Já anotado: {VERDICT[current.verdict].label.toLowerCase()}{current.checked_at && `, em ${fmtDate(localDay(current.checked_at))}`}</p>}
        <p>{step.instr}</p>
        <Field label="O que você viu" hint="Opcional. Número e endereço ajudam depois.">{(a) => <Textarea {...a} rows={3} value={f.evidence} onChange={(e) => setF({ ...f, evidence: e.target.value })} />}</Field>
        <Field label="Onde viu">{(a) => <Select {...a} value={f.source} onChange={(e) => setF({ ...f, source: e.target.value as CheckSource })}>{SOURCES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select>}</Field>
        <div className="yt-verdicts" role="group" aria-label="Resultado">
          {(['confirmado', 'ausente', 'inconclusivo'] as const).map((v) => <Button key={v} icon={VERDICT[v].icon} disabled={saving} onClick={() => void save(v)}>{VERDICT[v].label}</Button>)}
        </div>
        <p className="ds-hint">“Não deu para saber” também é resposta. Pode parar aqui e continuar outro dia.</p>
      </div>
    </Modal>
  )
}

function StepRow({ check, onOpen }: { check: MobilityCheck; onOpen: () => void }) {
  const step = STEP_BY_KEY[check.check_key]
  const v = VERDICT[check.verdict] ?? VERDICT.pendente
  const seen = check.verdict !== 'pendente'
  return (
    <button type="button" className="ds-lrow yt-stepr" onClick={onOpen}>
      <span className="ds-lead"><Icon name={v.icon} size={18} /></span>
      <span className="ds-t">
        <b>{step.name}</b>
        {seen && check.evidence && <span>{check.evidence}</span>}
        {seen && <span>{[check.checked_at && fmtDate(localDay(check.checked_at)), check.source && SOURCE[check.source]].filter(Boolean).join(' · ')}</span>}
      </span>
      <Tag pr={check.verdict === 'confirmado'}>{v.label}</Tag>
    </button>
  )
}

export function Dossier({ uf, city }: { uf: string; city: string }) {
  const yato = useYato()
  const [step, setStep] = useState<CheckKey | null>(null)
  const [showMotor, setShowMotor] = useState(false)
  const { state, retry } = useLoad(async () => {
    const [data, strategy, apps] = await Promise.all([yatoApi.getDossier(uf, city), yatoApi.getStrategy(uf, city).catch(() => null), yatoApi.suggestApps(uf, city).then((r) => r.apps).catch(() => [])])
    return { data, strategy, apps }
  }, [uf, city, yato.rev])
  if (state.status === 'loading') return <LoadingState count={5} />
  if (state.status === 'error') return <ErrorState title="Não foi possível abrir o dossiê" hint="Confira o nome da cidade e o estado, ou tente de novo." onRetry={retry} />

  const { data, strategy, apps } = state.data
  const { dossier: d } = data
  const checks = STEPS.flatMap((s) => data.checks.find((c) => c.check_key === s.key) ?? [])
  const main = d.pedestrian_scale ? checks.filter((c) => !MOTOR.includes(c.check_key)) : checks
  const left = main.filter((c) => c.verdict === 'pendente')
  const plan = strategy?.strategy ? STRATEGY[strategy.strategy] : null
  return (
    <div className="ds-stack">
      <section className="ds-panel ds-card yt-strategy" aria-labelledby="yt-estrategia">
        <Icon name={plan?.icon ?? 'globe'} size={26} />
        <div>
          <small>{left.length ? 'Por enquanto' : 'O melhor jeito'}</small>
          <h3 id="yt-estrategia">{plan?.label ?? 'Ainda não dá para dizer'}</h3>
          <p>{strategy?.rationale || d.summary || 'Sem dossiê, sem estratégia: veja o primeiro passo e a resposta começa a aparecer.'}</p>
        </div>
        {left.length > 0 && <Button variant="primary" icon="right" onClick={() => setStep(left[0].check_key)}>{left.length === main.length ? 'Começar' : 'Continuar'}</Button>}
      </section>
      {d.stale && <p className="yt-note"><Icon name="info" size={16} /> Visto há mais de 6 meses. A cobertura dos apps muda: vale simular de novo perto da viagem.</p>}
      <section aria-labelledby="yt-passos">
        <SectionHeader title="O que já sei" id="yt-passos" mono={`${main.length - left.length} de ${main.length}`} />
        <div className="ds-list">{main.map((c) => <StepRow key={c.check_key} check={c} onOpen={() => setStep(c.check_key)} />)}</div>
        {d.pedestrian_scale && (
          <>
            <p className="yt-note"><Icon name="steps" size={16} /> Aqui se anda a pé: não há rua para carro, então apps, táxi e ônibus não se aplicam. <Button size="sm" variant="ghost" aria-expanded={showMotor} onClick={() => setShowMotor((v) => !v)}>{showMotor ? 'Esconder' : 'Ver os 4 passos'}</Button></p>
            {showMotor && <div className="ds-list">{MOTOR.map((k) => <div key={k} className="ds-lrow yt-place"><span className="ds-t"><b>{STEP_BY_KEY[k].name}</b><span>Não se aplica</span></span></div>)}</div>}
          </>
        )}
      </section>
      {apps.length > 0 && !d.pedestrian_scale && (
        <section aria-labelledby="yt-apps">
          <SectionHeader title="Apps para testar" id="yt-apps" />
          <div className="ds-list">
            {apps.map((a) => (
              <div key={a.name} className="ds-lrow yt-place">
                <span className="ds-lead"><Icon name={a.kind === 'transporte_publico' ? 'run' : 'car'} size={18} /></span>
                <span className="ds-t"><b>{a.name}</b><span>{a.label}</span></span>
                {a.url && <a className="ds-iconbtn" href={a.url} target="_blank" rel="noopener noreferrer" aria-label={`Abrir o site de ${a.name}`}><Icon name="outlink" size={18} /></a>}
              </div>
            ))}
          </div>
        </section>
      )}
      {step && <Protocol data={data} start={step} onClose={() => setStep(null)} />}
    </div>
  )
}
