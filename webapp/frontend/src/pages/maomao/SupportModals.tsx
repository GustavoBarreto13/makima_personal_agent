// Apoio e experimentos da Maomao (spec 084, Fatia 3): "Tá difícil comer agora", experimento semanal e relatório.
// Tom: acolhedor, sem cobrança. Nada aqui usa cor de alerta; o timer é só texto e botões do design/.
import { openExport, textFormats } from '../../media/exportStore'
import { useEffect, useRef, useState } from 'react'
import { Button, CancelButton, ErrorState, Field, Input, LoadingState, Modal, SegmentedControl, Textarea, toast } from '../../design'
import { useFormDraft } from '../../lib/useFormDraft'
import type { Actions } from './MaomaoShell'
import { api } from '../../lib/api'
import {
  base,
  undoCreated,
  createExperiment,
  getDifficultSupport,
  getReport,
  reviewExperiment,
  situationLabels,
  verdictLabels,
  type DifficultSupport,
  type Experiment,
  type Situation,
  type Verdict,
} from './maomao'

type Run = Actions['run']
type BaseProps = { run: Run; close: () => void; busy: boolean }

const situations = Object.keys(situationLabels) as Situation[]

/** Respiração guiada de 60s: iniciar, pausar e reiniciar. A instrução do momento muda a cada passo. */
function BreathingTimer({ steps, total }: { steps: DifficultSupport['breathing_steps']; total: number }) {
  const [elapsed, setElapsed] = useState(0)
  const [running, setRunning] = useState(false)
  const tick = useRef<ReturnType<typeof setInterval> | undefined>(undefined)
  useEffect(() => {
    if (!running) return
    tick.current = setInterval(() => setElapsed((s) => s + 1), 1000)
    return () => clearInterval(tick.current)
  }, [running])
  // Ao chegar no fim, para sozinho: sem alarme, sem cobrança.
  useEffect(() => {
    if (elapsed >= total) setRunning(false)
  }, [elapsed, total])

  const cycle = steps.reduce((sum, s) => sum + s.seconds, 0) || 1
  let at = elapsed % cycle
  const current = steps.find((s) => (at < s.seconds ? true : ((at -= s.seconds), false))) ?? steps[0]
  const finished = elapsed >= total
  return (
    <div className="mm-breath" role="group" aria-label="Respiração de 1 minuto">
      <p className="mm-breath-step" aria-live="polite">
        {finished ? 'Muito bem. Se quiser, siga para as 3 colheradas.' : running || elapsed > 0 ? current?.text : 'Respire fundo, no seu ritmo.'}
      </p>
      <span className="mm-breath-time" role="timer" aria-label="Segundos restantes">
        {Math.max(0, total - elapsed)}s
      </span>
      <div className="mm-chips">
        {!finished && (
          <Button variant="primary" icon={running ? 'pause' : 'timer'} onClick={() => setRunning((r) => !r)}>
            {running ? 'Pausar' : elapsed > 0 ? 'Continuar' : 'Iniciar respiração'}
          </Button>
        )}
        {(elapsed > 0 || finished) && (
          <Button
            icon="refresh"
            onClick={() => {
              setRunning(false)
              setElapsed(0)
            }}
          >
            Reiniciar
          </Button>
        )}
      </div>
    </div>
  )
}

/** "Tá difícil comer agora": respiração, 3 colheradas, 2 resgates (1 toque registra) e plano suave de 24h. */
export function DifficultMealModal({ run, close, busy, gut }: BaseProps & { gut: string }) {
  const [situacao, setSituacao] = useState<Situation>('bloqueio')
  const [state, setState] = useState<{ status: 'loading' } | { status: 'error' } | { status: 'ok'; data: DifficultSupport }>({ status: 'loading' })
  const [tries, setTries] = useState(0)
  useEffect(() => {
    let live = true
    setState({ status: 'loading' })
    getDifficultSupport(situacao, gut)
      .then((data) => live && setState({ status: 'ok', data }))
      .catch(() => live && setState({ status: 'error' }))
    return () => {
      live = false
    }
  }, [situacao, gut, tries])

  return (
    <Modal title="Tá difícil comer agora" onClose={close} size="lg">
      <div className="mm-stack">
        <SegmentedControl<Situation>
          label="O que está acontecendo?"
          value={situacao}
          options={situations.map((s) => ({ value: s, label: situationLabels[s] }))}
          onChange={setSituacao}
        />
        {state.status === 'loading' && <LoadingState variant="row" />}
        {state.status === 'error' && <ErrorState title="Não consegui abrir o apoio" onRetry={() => setTries((n) => n + 1)} />}
        {state.status === 'ok' && (
          <>
            {state.data.welcome_message && <p className="mm-note">{state.data.welcome_message}</p>}
            <section>
              <h3 className="mm-label">1. Respirar um minuto</h3>
              <BreathingTimer steps={state.data.breathing_steps} total={state.data.breathing_total_seconds} />
            </section>
            <section>
              <h3 className="mm-label">2. Regra das 3 colheradas</h3>
              <p>{state.data.three_bites_prompt}</p>
            </section>
            <section>
              <h3 className="mm-label">3. Algo leve para hoje</h3>
              {state.data.rescue_options.map((r) => (
                <div key={`${r.id ?? 'x'}-${r.name}`} className="mm-row">
                  <div className="mm-row-body">
                    <strong>{r.name}</strong>
                    {r.texture_note ? <span className="mm-soft">{r.texture_note}</span> : null}
                  </div>
                  <Button
                    icon="check"
                    aria-label={`Registrar resgate: ${r.name}`}
                    disabled={busy}
                    onClick={() =>
                      run(
                        () =>
                          api.post(`${base}/meals`, {
                            block: 'pequena_dose',
                            status: 'resgate',
                            title: r.name,
                            portion_eaten: 'poucas_garfadas',
                            ...(r.id ? { recipe_ids: [r.id] } : {}),
                          }),
                        'Anotado. Qualquer porção é cuidado.',
                        close,
                        undoCreated('meals'),
                      )
                    }
                  >
                    Fiz esta
                  </Button>
                </div>
              ))}
            </section>
            {state.data.recovery_24h && (
              <section>
                <h3 className="mm-label">Plano suave das próximas 24h</h3>
                {state.data.recovery_24h.map((s) => (
                  <p key={s.when}>
                    <strong>{s.when}:</strong> {s.text}
                  </p>
                ))}
              </section>
            )}
          </>
        )}
      </div>
    </Modal>
  )
}

/** Criar o experimento semanal: poucos campos, ação mínima e duração de 7 dias por padrão. */
export function ExperimentCreateModal({ run, close, busy }: BaseProps) {
  const [title, setTitle] = useState('')
  const [hypothesis, setHypothesis] = useState('')
  const [action, setAction] = useState('')
  const [days, setDays] = useState('7')
  // Rascunho: o que ainda não foi salvo fica no aparelho. O nome na faixa é genérico, para nada de saúde aparecer.
  const kept = useFormDraft('experimento-comida', { title, hypothesis, action, days }, (v) => { setTitle(v.title); setHypothesis(v.hypothesis); setAction(v.action); setDays(v.days) }, { title: () => 'um experimento' })
  return (
    <Modal
      title="Novo experimento da semana"
      onClose={close}
      draft={kept}
      footer={
        <>
        <CancelButton draft={kept} onClose={close} disabled={busy} />
        <Button
          variant="primary"
          disabled={busy || !title.trim()}
          onClick={() => run(kept.saving(() => createExperiment({ title: title.trim(), hypothesis: hypothesis.trim(), action: action.trim(), days: Number(days) })), 'Experimento criado. Sem pressa.')}
        >
          Criar
        </Button>
        </>
      }
    >
      <div className="mm-stack">
        <p className="mm-soft">Uma curiosidade pequena, só uma por vez. Não existe resposta errada.</p>
        <Field label="O que você quer experimentar?">
          {(c) => <Input {...c} value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Comer algo leve ao acordar" autoFocus />}
        </Field>
        <Field label="Ação mínima de cada dia">
          {(c) => <Input {...c} value={action} onChange={(e) => setAction(e.target.value)} placeholder="Uma fruta ou um caldo" />}
        </Field>
        <Field label="Hipótese (opcional)">
          {(c) => <Textarea {...c} value={hypothesis} onChange={(e) => setHypothesis(e.target.value)} placeholder="Talvez isso ajude no apetite da manhã" />}
        </Field>
        <SegmentedControl
          label="Duração"
          value={days}
          options={[
            { value: '3', label: '3 dias' },
            { value: '7', label: '7 dias' },
            { value: '14', label: '14 dias' },
          ]}
          onChange={setDays}
        />
      </div>
    </Modal>
  )
}

/** Revisão do experimento com veredito acolhedor e o que você aprendeu. */
export function ExperimentReviewModal({ run, close, busy, experiment }: BaseProps & { experiment: Experiment }) {
  const [verdict, setVerdict] = useState<Verdict>('persist')
  const [learned, setLearned] = useState('')
  return (
    <Modal
      title="Revisar o experimento"
      onClose={close}
      footer={
        <Button variant="primary" disabled={busy} onClick={() => run(() => reviewExperiment(experiment.id, verdict, learned.trim()), 'Revisão guardada. Observar já é cuidado.')}>
          Concluir
        </Button>
      }
    >
      <div className="mm-stack">
        <p>
          <strong>{experiment.title}</strong>
        </p>
        <SegmentedControl<Verdict>
          label="O que fazer agora?"
          value={verdict}
          options={(Object.keys(verdictLabels) as Verdict[]).map((v) => ({ value: v, label: verdictLabels[v] }))}
          onChange={setVerdict}
        />
        <Field label="O que você percebeu? (opcional)">
          {(c) => <Textarea {...c} value={learned} onChange={(e) => setLearned(e.target.value)} placeholder="Em uma frase, do seu jeito" />}
        </Field>
      </div>
    </Modal>
  )
}

/** Relatório de consulta de 30 dias: ler, copiar ou baixar em .md. */
export function ConsultationReportModal({ close }: { close: () => void }) {
  const [state, setState] = useState<{ status: 'loading' } | { status: 'error' } | { status: 'ok'; markdown: string }>({ status: 'loading' })
  const [tries, setTries] = useState(0)
  useEffect(() => {
    let live = true
    setState({ status: 'loading' })
    getReport(30)
      .then((r) => live && setState({ status: 'ok', markdown: r.markdown }))
      .catch(() => live && setState({ status: 'error' }))
    return () => {
      live = false
    }
  }, [tries])

  const copy = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text)
      toast('Relatório copiado', { tone: 'success' })
    } catch {
      toast('Não consegui copiar. Tente baixar o arquivo.', { tone: 'error' })
    }
  }
  return (
    <Modal
      title="Relatório de consulta"
      onClose={close}
      size="lg"
      footer={
        state.status === 'ok' ? (
          <>
            <Button icon="copy" onClick={() => void copy(state.markdown)}>
              Copiar
            </Button>
            <Button variant="primary" icon="download" onClick={() => openExport({ title: 'Relatório de consulta', sensitive: 'saúde', formats: textFormats('Relatório de consulta', () => state.markdown) })}>
              Exportar
            </Button>
          </>
        ) : undefined
      }
    >
      {state.status === 'loading' && <LoadingState variant="row" />}
      {state.status === 'error' && <ErrorState title="Não consegui montar o relatório" onRetry={() => setTries((n) => n + 1)} />}
      {state.status === 'ok' && <pre className="mm-report">{state.markdown}</pre>}
    </Modal>
  )
}
