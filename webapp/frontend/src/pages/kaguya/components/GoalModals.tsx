// Criar/editar uma meta e um experimento. Meta: título, porquê, área, prazo, métrica numérica opcional (alvo + unidade),
// anti-metas e accountability — o VALOR ATUAL e os MARCOS ficam no detalhe. Experimento: fórmula, porquê, hipótese,
// cadência, início/fim, a meta a que pertence e, ao criar, a tarefa do check-in (cada ocorrência = um período). Excluir pede confirmação e diz o que acontece com o que está vinculado.

import { useEffect, useState } from 'react'
import { Button, CancelButton, Chip, DatePicker, Field, Input, Modal, MoreFields, NumberInput, Select, TimePicker, Toggle, confirm, toast } from '../../../design'
import { useFormDraft } from '../../../lib/useFormDraft'
import { addDaysISO, fmtDate } from '../../../design/core/format'
import { kaguyaApi } from '../api'
import { useKaguya } from '../context'
import type { Experiment, ExperimentCadence, Goal } from '../types'

/** Quantos check-ins (ocorrências da tarefa) o experimento terá entre o início e o fim, inclusive. */
export function checkinCount(cadence: ExperimentCadence, start: string, end: string): number {
  if (!start || !end || end < start) return 0
  const days = Math.round((Date.parse(`${end}T12:00:00`) - Date.parse(`${start}T12:00:00`)) / 86_400_000)
  return cadence === 'weekly' ? Math.floor(days / 7) + 1 : days + 1
}

// Mensagem de erro legível; o genérico "HTTP 500" não ajuda, então cai no texto padrão.
const reason = (e: unknown, fallback: string) => (e instanceof Error && e.message && !/^HTTP \d+$/.test(e.message) ? e.message : fallback)

// Modal de meta: serve para criar (sem `goal`) e editar (com `goal`); só o excluir exige `goal`.
export function GoalModal({ goal, onClose, onSaved, onDeleted }: { goal?: Goal; onClose: () => void; onSaved: () => void; onDeleted?: () => void }) {
  const k = useKaguya()
  const [title, setTitle] = useState(goal?.title ?? '') // título da meta
  const [why, setWhy] = useState(goal?.why ?? '') // por que a meta importa
  const [area, setArea] = useState(goal?.life_area ?? '') // área da vida (vazio = sem área)
  const [hasMetric, setHasMetric] = useState(goal?.metric_target != null) // a meta tem métrica numérica?
  const [target, setTarget] = useState(goal?.metric_target != null ? String(goal.metric_target) : '') // valor-alvo da métrica (texto do campo)
  const [unit, setUnit] = useState(goal?.metric_unit ?? '') // unidade da métrica (ex.: kg, livros)
  // Prazo padrão: daqui a 90 dias (um trimestre), contado do dia local.
  const [deadline, setDeadline] = useState(goal?.deadline ?? addDaysISO(k.today, 90))
  const [anti, setAnti] = useState(goal?.anti_goals ?? '') // anti-metas: o que NÃO fazer
  const [account, setAccount] = useState(goal?.accountability ?? '') // quem/como cobra a meta
  const [saving, setSaving] = useState(false) // salvando (trava o botão)
  const [error, setError] = useState('') // mensagem de erro do formulário

  // Rascunho: o que ainda não foi salvo fica no aparelho e volta quando a janela abrir de novo.
  const kept = useFormDraft('meta', { title, why, area, hasMetric, target, unit, deadline, anti, account }, (v) => { setTitle(v.title); setWhy(v.why); setArea(v.area); setHasMetric(v.hasMetric); setTarget(v.target); setUnit(v.unit); setDeadline(v.deadline); setAnti(v.anti); setAccount(v.account) }, { item: goal?.id, title: (v) => v.title.trim() || 'uma meta' })
  // Valida antes de enviar (título, prazo, métrica > 0); campos opcionais vazios viram null para limpar no servidor.
  const save = async () => {
    if (!title.trim()) { setError('Dê um título à meta.'); return }
    if (!deadline) { setError('Informe o prazo.'); return }
    const mt = hasMetric && target.trim() ? Number(target) : null
    if (hasMetric && !(mt != null && mt > 0)) { setError('Informe uma métrica-alvo maior que zero.'); return }
    setSaving(true)
    try {
      const body = {
        title: title.trim(), deadline, why: why.trim() || null, life_area: area.trim() || null,
        metric_target: mt, metric_unit: hasMetric ? unit.trim() || null : null, anti_goals: anti.trim() || null, accountability: account.trim() || null,
      }
      if (goal) await kaguyaApi.goals.update(goal.id, body)
      else await kaguyaApi.goals.create(body)
      toast(goal ? 'Meta atualizada.' : 'Meta criada.', { tone: 'success' })
      onSaved()
      kept.done()
      onClose()
    } catch (e) { kept.failed(e); setError(reason(e, 'Não foi possível salvar a meta.')) } finally { setSaving(false) }
  }

  // Excluir pede confirmação, mas os itens vinculados só são desvinculados, nunca apagados.
  const remove = async () => {
    if (!goal) return
    const ok = await confirm({ title: `Excluir a meta “${goal.title}”?`, body: 'Os itens vinculados são desvinculados, nunca apagados.', confirmLabel: 'Excluir meta', danger: true })
    if (!ok) return
    try { await kaguyaApi.goals.del(goal.id); toast('Meta excluída.', { tone: 'success' }); onSaved(); onDeleted?.(); kept.done(); onClose() }
    catch (e) { toast(reason(e, 'Não foi possível excluir a meta.'), { tone: 'error' }) }
  }

  return (
    <Modal
      title={goal ? 'Editar meta' : 'Nova meta'}
      size="md"
      draft={kept}
      onClose={onClose}
      footer={(
        <>
          {goal && <Button variant="danger" icon="delete" onClick={() => void remove()}>Excluir meta</Button>}
          <CancelButton draft={kept} onClose={onClose} />
          <Button variant="primary" disabled={saving} onClick={() => void save()}>{saving ? 'Salvando…' : 'Salvar'}</Button>
        </>
      )}
    >
      <Field label="Título" error={error || undefined}>{(c) => <Input {...c} autoFocus value={title} placeholder="Ex.: Ler 12 livros em 2026" onChange={(e) => { setTitle(e.target.value); setError('') }} />}</Field>
      <Field label="Por quê? (opcional)">{(c) => <Input {...c} value={why} placeholder="O valor por trás da meta" onChange={(e) => setWhy(e.target.value)} />}</Field>
      <div className="kn-props">
        <Field label="Área da vida (opcional)">{(c) => <Input {...c} value={area} placeholder="Ex.: Saúde, Crescimento…" onChange={(e) => setArea(e.target.value)} />}</Field>
        <Field label="Prazo">{(c) => <DatePicker id={c.id} value={deadline} onChange={setDeadline} />}</Field>
      </div>
      <Toggle checked={hasMetric} onChange={setHasMetric} label="Medir por uma métrica numérica" />
      {hasMetric && (
        <div className="kn-props">
          <Field label="Alvo">{(c) => <NumberInput {...c} min={1} value={target} placeholder="12" onChange={(e) => setTarget(e.target.value)} />}</Field>
          <Field label="Unidade">{(c) => <Input {...c} value={unit} placeholder="livros, kg…" onChange={(e) => setUnit(e.target.value)} />}</Field>
        </div>
      )}
      <MoreFields filled={!!(anti || account)}>
        <Field label="Anti-metas (opcional)">{(c) => <Input {...c} value={anti} placeholder="O que evitar no caminho" onChange={(e) => setAnti(e.target.value)} />}</Field>
        <Field label="Accountability (opcional)">{(c) => <Input {...c} value={account} placeholder="Com quem/como se responsabilizar" onChange={(e) => setAccount(e.target.value)} />}</Field>
      </MoreFields>
    </Modal>
  )
}

// Opções de cadência (de quanto em quanto tempo há check-in).
const CADENCES: { value: ExperimentCadence; label: string }[] = [{ value: 'daily', label: 'Diária' }, { value: 'weekly', label: 'Semanal' }]

// Texto de prévia da tarefa de check-in ("Meditar · todo dia · 15 vezes (…)"), para a pessoa ver o que será criado.
function previewText(title: string, cadence: ExperimentCadence, start: string, end: string): string {
  const n = checkinCount(cadence, start, end)
  if (!n) return 'Escolha o início e o fim para ver as ocorrências.'
  const freq = cadence === 'weekly' ? 'toda semana' : 'todo dia'
  return `${title.trim() || 'Tarefa'} · ${freq} · ${n} ${n === 1 ? 'vez' : 'vezes'} (${fmtDate(start)} → ${fmtDate(end)})`
}

// Modal de experimento (criar/editar), com vínculo opcional a uma meta e, ao criar, a tarefa recorrente do check-in.
export function ExperimentModal({ experiment, goalId, onClose, onSaved, onDeleted }: { experiment?: Experiment; goalId?: number; onClose: () => void; onSaved: () => void; onDeleted?: () => void }) {
  const k = useKaguya()
  const [title, setTitle] = useState(experiment?.title ?? '') // título do experimento
  const [why, setWhy] = useState(experiment?.why ?? '') // motivação
  const [hypothesis, setHypothesis] = useState(experiment?.hypothesis ?? '') // hipótese a testar
  const [cadence, setCadence] = useState<ExperimentCadence>(experiment?.cadence ?? 'daily') // frequência dos check-ins
  // Prazo padrão: do dia local até daqui a 14 dias.
  const [start, setStart] = useState(experiment?.start_date ?? k.today)
  const [end, setEnd] = useState(experiment?.end_date ?? addDaysISO(k.today, 14)) // data de fim
  const [goals, setGoals] = useState<Goal[]>([]) // metas disponíveis para vincular
  const [goal, setGoal] = useState<number | null>(goalId ?? experiment?.goal_id ?? null) // meta vinculada (null = nenhuma)
  // Só na criação: a tarefa recorrente cujas ocorrências são os check-ins (ligada por padrão).
  const [withTask, setWithTask] = useState(true)
  const [dueTime, setDueTime] = useState('') // horário do check-in (opcional)
  const [saving, setSaving] = useState(false) // salvando (trava o botão)
  const [error, setError] = useState('') // mensagem de erro do formulário

  // Carrega as metas ativas para o seletor de vínculo (falha = lista vazia).
  useEffect(() => { kaguyaApi.goals.list(false).then(setGoals).catch(() => setGoals([])) }, [])

  // Rascunho: o que ainda não foi salvo fica no aparelho e volta quando a janela abrir de novo.
  const kept = useFormDraft('experimento', { title, why, hypothesis, cadence, start, end, goal, withTask, dueTime }, (v) => { setTitle(v.title); setWhy(v.why); setHypothesis(v.hypothesis); setCadence(v.cadence); setStart(v.start); setEnd(v.end); setGoal(v.goal); setWithTask(v.withTask); setDueTime(v.dueTime) }, { item: experiment?.id, title: (v) => v.title.trim() || 'um experimento' })
  // Cria/edita e depois acerta o vínculo com a meta; falha só no vínculo avisa mas não desfaz o experimento já salvo.
  const save = async () => {
    if (!title.trim()) { setError('Escreva a fórmula do experimento.'); return }
    if (!start || !end) { setError('Informe o início e o fim.'); return }
    if (end < start) { setError('O fim não pode ser antes do início.'); return }
    setSaving(true)
    try {
      const body = { title: title.trim(), start_date: start, end_date: end, why: why.trim() || null, hypothesis: hypothesis.trim() || null, cadence }
      if (!experiment) {
        const res = await kaguyaApi.experiments.create({ ...body, create_task: withTask, due_time: withTask && dueTime ? dueTime : null })
        // Nasce vinculado à meta escolhida (inclusive quando vem do fluxo “Novo experimento” da própria meta).
        if (goal != null && res.id != null) {
          try { await kaguyaApi.goals.link(goal, 'experiment', res.id) } catch { toast('Experimento criado, mas não foi possível vinculá-lo à meta.', { tone: 'error' }) }
        }
      } else {
        await kaguyaApi.experiments.update(experiment.id, body)
        const original = experiment.goal_id ?? null
        if (goal !== original) {
          try {
            if (goal != null) await kaguyaApi.goals.link(goal, 'experiment', experiment.id)
            else await kaguyaApi.goals.unlink(original!, 'experiment', experiment.id)
          } catch { toast('Experimento salvo, mas não foi possível atualizar a meta.', { tone: 'error' }) }
        }
      }
      toast(experiment ? 'Experimento atualizado.' : withTask ? 'Experimento criado, com a tarefa do check-in.' : 'Experimento criado.', { tone: 'success' })
      onSaved()
      kept.done()
      onClose()
    } catch (e) { kept.failed(e); setError(reason(e, 'Não foi possível salvar o experimento.')) } finally { setSaving(false) }
  }

  // Exclui o experimento; os check-ins vão junto e não há desfazer (a confirmação avisa).
  const remove = async () => {
    if (!experiment) return
    const ok = await confirm({ title: `Excluir “${experiment.title}”?`, body: 'Os check-ins são apagados junto e não dá para desfazer.', confirmLabel: 'Excluir experimento', danger: true })
    if (!ok) return
    try { await kaguyaApi.experiments.del(experiment.id); toast('Experimento excluído.', { tone: 'success' }); onSaved(); onDeleted?.(); kept.done(); onClose() }
    catch (e) { toast(reason(e, 'Não foi possível excluir o experimento.'), { tone: 'error' }) }
  }

  return (
    <Modal
      title={experiment ? 'Editar experimento' : 'Novo experimento'}
      size="md"
      draft={kept}
      onClose={onClose}
      footer={(
        <>
          {experiment && <Button variant="danger" icon="delete" onClick={() => void remove()}>Excluir experimento</Button>}
          <CancelButton draft={kept} onClose={onClose} />
          <Button variant="primary" disabled={saving} onClick={() => void save()}>{saving ? 'Salvando…' : 'Salvar'}</Button>
        </>
      )}
    >
      <Field label="Fórmula" error={error || undefined}>{(c) => <Input {...c} autoFocus value={title} placeholder="Ex.: Vou meditar 5 min por dia" onChange={(e) => { setTitle(e.target.value); setError('') }} />}</Field>
      <Field label="Por quê? (opcional)">{(c) => <Input {...c} value={why} placeholder="Ex.: ter mais foco" onChange={(e) => setWhy(e.target.value)} />}</Field>
      <MoreFields filled={!!hypothesis}>
        <Field label="Hipótese (opcional)">{(c) => <Input {...c} value={hypothesis} placeholder="Ex.: talvez se eu meditar de manhã, então rendo mais" onChange={(e) => setHypothesis(e.target.value)} />}</Field>
      </MoreFields>
      <Field label="Cadência do check-in">{() => (
        <div className="kn-chips" role="group" aria-label="Cadência do check-in">
          {CADENCES.map((c) => <Chip key={c.value} on={cadence === c.value} aria-pressed={cadence === c.value} onClick={() => setCadence(c.value)}>{c.label}</Chip>)}
        </div>
      )}</Field>
      <div className="kn-props">
        <Field label="Início">{(c) => <DatePicker id={c.id} value={start} onChange={setStart} />}</Field>
        <Field label="Fim">{(c) => <DatePicker id={c.id} value={end} onChange={setEnd} />}</Field>
      </div>
      {!experiment && (
        <section className="kn-exp-task" aria-label="Tarefa do check-in">
          <Toggle checked={withTask} onChange={setWithTask} label="Criar a tarefa do check-in" />
          {withTask ? (
            <>
              <p className="ds-hint">{previewText(title, cadence, start, end)}</p>
              <Field label="Horário (opcional)">{(c) => <TimePicker id={c.id} value={dueTime} onChange={setDueTime} />}</Field>
              <p className="ds-hint">Cada ocorrência é o check-in do período: concluir marca “fiz”; se o dia passar sem concluir, fica “não fiz”.</p>
            </>
          ) : <p className="ds-hint">Sem tarefa, o check-in é manual (“Fiz hoje” no experimento).</p>}
        </section>
      )}
      <Field label="Meta (opcional)">{(c) => (
        <Select {...c} value={goal ?? ''} onChange={(e) => setGoal(e.target.value ? Number(e.target.value) : null)}>
          <option value="">Nenhuma meta</option>
          {goals.map((g) => <option key={g.id} value={g.id}>{g.title}</option>)}
        </Select>
      )}</Field>
    </Modal>
  )
}
