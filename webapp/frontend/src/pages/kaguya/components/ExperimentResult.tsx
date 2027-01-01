// O fim do experimento: a hipótese, quantas vezes foi feito, como a pessoa se sentiu e o que os registros mostram.
// As contas vêm prontas do servidor e funcionam sem IA. A leitura por IA só acontece se a pessoa pedir, e nunca em
// assunto de saúde. Não há nota: qualquer resultado é informação, e quem escolhe o próximo passo é a pessoa.

import { useState } from 'react'
import { Button, Chip, Field, Icon, Textarea, toast } from '../../../design'
import { diffDays, fmtDate } from '../../../design/core/format'
import { kaguyaApi } from '../api'
import { useKaguya } from '../context'
import { reason } from '../lib/reason'
import type { Experiment, ExperimentCompare, ExperimentPattern, ExperimentVerdict } from '../types'
import { ExperimentModal, type ExperimentPrefill } from './GoalModals'

export const VERDICT_LABEL: Record<ExperimentVerdict, string> = { persist: 'Continuar', pivot: 'Mudar', pause: 'Deixei ir' }
const COMPARE: { value: ExperimentCompare; label: string }[] = [{ value: 'better', label: 'Melhor' }, { value: 'same', label: 'Igual' }, { value: 'worse', label: 'Pior' }]
const COMPARE_LABEL = Object.fromEntries(COMPARE.map((c) => [c.value, c.label])) as Record<ExperimentCompare, string>

const one = (n: number) => n.toLocaleString('pt-BR', { maximumFractionDigits: 1 })
const pct = (n: number) => `${Math.round(n * 100)}%`

/** O padrão em palavras, sem dizer a causa: é algo para a pessoa observar. */
export function patternText({ kind, a, b }: ExperimentPattern): string {
  switch (kind) {
    case 'weekend_feeling': return `No fim de semana, sua sensação ficou em ${one(a.avg)}. Nos outros dias, em ${one(b.avg)}.`
    case 'halves_feeling': return `Na primeira metade, sua sensação ficou em ${one(a.avg)}. Na segunda, em ${one(b.avg)}.`
    case 'weekend_done': return `No fim de semana, você fez em ${pct(a.avg)} dos registros. Nos outros dias, em ${pct(b.avg)}.`
    case 'halves_done': return `Na primeira metade, você fez em ${pct(a.avg)} dos registros. Na segunda, em ${pct(b.avg)}.`
  }
}

/** Os dias que mostram o padrão, para a pessoa poder conferir. */
const Days = ({ dates }: { dates: string[] }) => <span className="kn-note">{dates.map(fmtDate).join(', ')}</span>

export function ExperimentResult({ exp }: { exp: Experiment }) {
  const k = useKaguya()
  const [learned, setLearned] = useState('')
  const [surprise, setSurprise] = useState('')
  const [compare, setCompare] = useState<ExperimentCompare | null>(null)
  const [busy, setBusy] = useState(false) // gravando ou esperando a IA
  const [askHealth, setAskHealth] = useState(false) // falta saber se é de saúde antes de usar a IA
  const [aiNote, setAiNote] = useState('') // recado quando a IA não leu
  const [next, setNext] = useState<ExperimentPrefill | null>(null) // próximo teste, aberto para confirmar
  const a = exp.analysis
  const closed = exp.status === 'completed'
  const running = !closed && exp.days_remaining >= 0

  // Encerra com a escolha. "Continuar" e "Mudar" abrem o próximo já preenchido, mas ele só nasce se for confirmado.
  const close = async (verdict: ExperimentVerdict) => {
    setBusy(true)
    try {
      await kaguyaApi.experiments.review(exp.id, { verdict, review: learned.trim() || null, surprise: surprise.trim() || null, compare })
      toast(verdict === 'pause' ? 'Você deixou este teste ir.' : 'Teste encerrado.', {
        tone: 'success',
        undo: () => { setNext(null); void kaguyaApi.experiments.reopen(exp.id).then(k.reload).catch(() => toast('Não foi possível desfazer.', { tone: 'error' })) },
      })
      k.reload()
      if (verdict !== 'pause') {
        setNext({
          title: exp.title, why: exp.why ?? '', hypothesis: exp.hypothesis ?? '', cadence: exp.cadence,
          days: diffDays(exp.start_date, exp.end_date) + 1, aboutHealth: exp.is_health === true, goalId: exp.goal_id, next: true,
        })
      }
    } catch (e) { toast(reason(e, 'Não foi possível encerrar.'), { tone: 'error' }) } finally { setBusy(false) }
  }

  const read = async (aboutHealth?: boolean) => {
    setBusy(true); setAiNote('')
    try {
      const res = await kaguyaApi.experiments.reading(exp.id, aboutHealth)
      setAskHealth(res.status === 'needs_health_answer')
      if (res.status === 'health') setAiNote('O que é de saúde fica só na Makima. Nada foi enviado.')
      if (res.status === 'unavailable') setAiNote('A IA não respondeu agora. O resto do resultado continua aqui.')
      if (res.status === 'ok' || res.status === 'health') k.reload()
    } catch (e) { toast(reason(e, 'Não foi possível pedir a leitura.'), { tone: 'error' }) } finally { setBusy(false) }
  }
  const removeReading = async () => {
    try { await kaguyaApi.experiments.removeReading(exp.id); toast('Leitura retirada. Dá para pedir outra.'); k.reload() }
    catch (e) { toast(reason(e, 'Não foi possível retirar a leitura.'), { tone: 'error' }) }
  }

  return (
    <div className="kn-er">
      <div className="kn-er-col">
        {running && <p className="kn-note">O teste vai até {fmtDate(exp.end_date)}. Dá para olhar agora ou esperar o fim.</p>}
        {exp.hypothesis && <blockquote className="kn-ge-quote">{exp.hypothesis}</blockquote>}
        {a && <p className="kn-gw-total">Você fez em <b>{a.done} de {a.expected}</b> {exp.cadence === 'weekly' ? 'semanas' : 'dias'}.</p>}

        {a && a.feelings.length > 0 && (
          <figure className="kn-er-fig">
            <figcaption>Como você se sentiu, de 1 a 5</figcaption>
            <ol className="kn-er-bars">
              {a.feelings.map((p) => (
                <li key={p.date} title={`${fmtDate(p.date)}: ${p.value} de 5`}>
                  <span className="ds-mono">{p.value}</span><i style={{ blockSize: `${p.value * 20}%` }} /><span className="ds-sr-only">de 5 em {fmtDate(p.date)}</span>
                </li>
              ))}
            </ol>
            <p className="kn-note">De {fmtDate(a.feelings[0].date)} a {fmtDate(a.feelings[a.feelings.length - 1].date)}</p>
          </figure>
        )}

        {a && !a.enough && <p className="kn-note">São poucos registros para enxergar um padrão. Ainda assim, o que você percebeu vale.</p>}
        {a?.pattern && (
          <section className="kn-ge-box" aria-label="Algo a observar">
            <h3>Algo a observar</h3>
            <p>{patternText(a.pattern)}</p>
            <details><summary>Ver os dias</summary><p><Days dates={a.pattern.a.dates} /></p><p><Days dates={a.pattern.b.dates} /></p></details>
          </section>
        )}
        {a && a.notes.length > 0 && (
          <section aria-label="O que você anotou">
            <h3 className="kn-er-h">O que você anotou</h3>
            <ul className="kn-er-notes">{a.notes.map((n) => <li key={n.date}><span className="ds-mono">{fmtDate(n.date)}</span> {n.text}</li>)}</ul>
          </section>
        )}
      </div>

      <div className="kn-er-col">
        {closed ? (
          <section className="kn-ge-box" aria-label="O que você respondeu">
            <h3>{exp.verdict ? `Você escolheu: ${VERDICT_LABEL[exp.verdict]}` : 'Teste encerrado'}</h3>
            {exp.review && <p>{exp.review}</p>}
            {exp.review_surprise && <p><b>O que surpreendeu:</b> {exp.review_surprise}</p>}
            {exp.review_compare && <p><b>Comparado com antes:</b> {COMPARE_LABEL[exp.review_compare]}</p>}
          </section>
        ) : (
          <section className="kn-ge-box" aria-labelledby="kn-er-q">
            <h3 id="kn-er-q">{running ? 'Quando quiser encerrar' : 'E agora?'}</h3>
            <p className="kn-note">As perguntas são opcionais. Só a escolha já encerra.</p>
            <Field label="O que você aprendeu?">{(c) => <Textarea {...c} rows={2} value={learned} onChange={(e) => setLearned(e.target.value)} />}</Field>
            <Field label="O que te surpreendeu?">{(c) => <Textarea {...c} rows={2} value={surprise} onChange={(e) => setSurprise(e.target.value)} />}</Field>
            <div className="kn-chips" role="group" aria-label="Comparado com antes do teste">
              <span>Comparado com antes:</span>
              {COMPARE.map((c) => <Chip key={c.value} on={compare === c.value} onClick={() => setCompare(compare === c.value ? null : c.value)}>{c.label}</Chip>)}
            </div>
            <div className="kn-chips kn-ge-actions">
              <Button disabled={busy} onClick={() => void close('persist')}>Continuar</Button>
              <Button disabled={busy} onClick={() => void close('pivot')}>Mudar</Button>
              <Button disabled={busy} onClick={() => void close('pause')}>Deixar ir</Button>
            </div>
            {exp.has_task && <p className="kn-note">A tarefa em aberto do teste vai para a lixeira. Desfazer traz de volta.</p>}
          </section>
        )}

        {exp.ai_reading ? (
          <section className="kn-ge-box" aria-label="Leitura da IA">
            <h3>Leitura da IA</h3>
            <ul>{exp.ai_reading.observations.map((o) => <li key={o.text}>{o.text} <Days dates={o.dates} /></li>)}</ul>
            {exp.ai_reading.question && <p>{exp.ai_reading.question}</p>}
            <div><Button size="sm" variant="ghost" onClick={() => void removeReading()}>Tirar esta leitura</Button></div>
          </section>
        ) : exp.is_health === true ? (
          <p className="kn-note kn-ic"><Icon name="blocked" size={14} /> O que é de saúde fica só na Makima. Por isso, aqui não tem IA.</p>
        ) : !!exp.logs?.length && (
          <section className="kn-ge-ask" aria-label="Leitura da IA">
            {askHealth ? (
              <>
                <p>Este teste é sobre saúde? Se for, nada sai da Makima.</p>
                <Button disabled={busy} onClick={() => void read(true)}>É sobre saúde</Button>
                <Button disabled={busy} onClick={() => void read(false)}>Não é</Button>
              </>
            ) : (
              <>
                <Button icon="sparkles" disabled={busy} onClick={() => void read()}>Pedir leitura da IA</Button>
                <span className="kn-note">Envia só os registros deste teste.</span>
              </>
            )}
          </section>
        )}
        {aiNote && <p role="status">{aiNote}</p>}
      </div>

      {next && <ExperimentModal prefill={next} onClose={() => setNext(null)} onSaved={k.reload} />}
    </div>
  )
}
