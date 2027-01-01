// Criar/editar um experimento: fórmula, porquê, hipótese, cadência, início/fim, a meta a que pertence e, ao criar, a
// tarefa do check-in (cada ocorrência = um período). Pode abrir preenchido (uma ideia escolhida, o próximo teste), mas
// nada existe até a pessoa salvar. A meta em si é escrita na página `screens/GoalEditor.tsx`.

import { useEffect, useState } from 'react'
import { Button, CancelButton, Chip, DatePicker, Field, Input, Modal, MoreFields, Select, TimePicker, Toggle, confirm, toast } from '../../../design'
import { useFormDraft } from '../../../lib/useFormDraft'
import { addDaysISO, fmtDate } from '../../../design/core/format'
import { kaguyaApi } from '../api'
import { useKaguya } from '../context'
import { reason } from '../lib/reason'
import type { Experiment, ExperimentCadence, Goal } from '../types'

/** Valores para abrir o formulário já preenchido. */
export interface ExperimentPrefill { title: string; days: number; why?: string; hypothesis?: string; cadence?: ExperimentCadence; aboutHealth?: boolean; goalId?: number | null; /** É a continuação de um teste que acabou de ser encerrado. */ next?: boolean }

/** Quantos check-ins (ocorrências da tarefa) o experimento terá entre o início e o fim, inclusive. */
export function checkinCount(cadence: ExperimentCadence, start: string, end: string): number {
  if (!start || !end || end < start) return 0
  const days = Math.round((Date.parse(`${end}T12:00:00`) - Date.parse(`${start}T12:00:00`)) / 86_400_000)
  return cadence === 'weekly' ? Math.floor(days / 7) + 1 : days + 1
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
export function ExperimentModal({ experiment, goalId, prefill, draftGoal, onClose, onSaved, onDeleted }: {
  experiment?: Experiment
  goalId?: number
  prefill?: ExperimentPrefill
  /** Meta ainda não salva: vira rascunho junto com o experimento (e sai junto no Desfazer). */
  draftGoal?: { title: string; create: () => Promise<number> }
  onClose: () => void
  /** Recebe a meta a que o experimento ficou ligado, se houver. */
  onSaved: (goalId?: number | null) => void
  onDeleted?: () => void
}) {
  const k = useKaguya()
  const [title, setTitle] = useState(experiment?.title ?? prefill?.title ?? '') // título do experimento
  const [why, setWhy] = useState(experiment?.why ?? prefill?.why ?? '') // motivação
  const [hypothesis, setHypothesis] = useState(experiment?.hypothesis ?? prefill?.hypothesis ?? '') // hipótese a testar
  const [cadence, setCadence] = useState<ExperimentCadence>(experiment?.cadence ?? prefill?.cadence ?? 'daily') // frequência dos check-ins
  // Prazo padrão: do dia local até daqui a 14 dias, ou a duração que veio preenchida.
  const [start, setStart] = useState(experiment?.start_date ?? k.today)
  const [end, setEnd] = useState(experiment?.end_date ?? addDaysISO(k.today, prefill ? Math.max(1, prefill.days) - 1 : 14)) // data de fim
  const [goals, setGoals] = useState<Goal[]>([]) // metas disponíveis para vincular
  const [goal, setGoal] = useState<number | null>(goalId ?? experiment?.goal_id ?? prefill?.goalId ?? null) // meta vinculada (null = nenhuma)
  const [aboutHealth, setAboutHealth] = useState(experiment?.about_health ?? prefill?.aboutHealth ?? false) // é sobre saúde?
  // De saúde pelo próprio experimento ou pela meta escolhida.
  const goalIsHealth = goals.find((g) => g.id === goal)?.is_health === true
  const health = aboutHealth || goalIsHealth
  // Só na criação: a tarefa recorrente cujas ocorrências são os check-ins. Ligada por padrão, menos em saúde: a tarefa
  // aparece nas listas e pode ir para o Google Agenda, fora da Makima. `null` = a pessoa ainda não mexeu.
  const [taskChoice, setWithTask] = useState<boolean | null>(null)
  const withTask = taskChoice ?? !health
  const [dueTime, setDueTime] = useState('') // horário do check-in (opcional)
  const [saving, setSaving] = useState(false) // salvando (trava o botão)
  const [error, setError] = useState('') // mensagem de erro do formulário

  // Carrega as metas ativas para o seletor de vínculo (falha = lista vazia).
  useEffect(() => { kaguyaApi.goals.list(false).then(setGoals).catch(() => setGoals([])) }, [])

  // Rascunho: o que ainda não foi salvo fica no aparelho e volta quando a janela abrir de novo.
  const kept = useFormDraft('experimento', { title, why, hypothesis, cadence, start, end, goal, aboutHealth, taskChoice, dueTime }, (v) => { setTitle(v.title); setWhy(v.why); setHypothesis(v.hypothesis); setCadence(v.cadence); setStart(v.start); setEnd(v.end); setGoal(v.goal); setAboutHealth(v.aboutHealth); setWithTask(v.taskChoice); setDueTime(v.dueTime) }, { item: experiment?.id, title: (v) => v.title.trim() || 'um experimento' })
  // Cria/edita e depois acerta o vínculo com a meta; falha só no vínculo avisa mas não desfaz o experimento já salvo.
  const save = async () => {
    if (!title.trim()) { setError('Escreva a fórmula do experimento.'); return }
    if (!start || !end) { setError('Informe o início e o fim.'); return }
    if (end < start) { setError('O fim não pode ser antes do início.'); return }
    setSaving(true)
    try {
      const body = { title: title.trim(), start_date: start, end_date: end, why: why.trim() || null, hypothesis: hypothesis.trim() || null, cadence, about_health: aboutHealth ? true : experiment?.about_health == null ? null : false }
      let linked = goal
      if (!experiment) {
        // A meta que ainda não existia nasce como rascunho só agora, com a confirmação da pessoa.
        if (draftGoal) linked = await draftGoal.create()
        let created: number
        try {
          const res = await kaguyaApi.experiments.create({ ...body, goal_id: linked, create_task: withTask, due_time: withTask && dueTime ? dueTime : null })
          created = res.id!
        } catch (e) {
          // O experimento não nasceu: o rascunho criado para ele também não fica.
          if (draftGoal && linked != null) await kaguyaApi.goals.del(linked).catch(() => {})
          throw e
        }
        toast(withTask ? 'Experimento criado, com a tarefa do check-in.' : 'Experimento criado.', {
          tone: 'success',
          undo: () => {
            void kaguyaApi.experiments.del(created, true)
              .then(() => (draftGoal && linked != null ? kaguyaApi.goals.del(linked) : undefined))
              .then(() => { if (draftGoal) k.goto({ view: 'goals' }); k.reload() })
              .catch(() => toast('Não foi possível desfazer.', { tone: 'error' }))
          },
        })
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
      if (experiment) toast('Experimento atualizado.', { tone: 'success' })
      onSaved(linked)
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
      title={experiment ? 'Editar experimento' : prefill?.next ? 'Próximo teste' : 'Novo experimento'}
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
      {prefill?.next && <p className="kn-note">O teste anterior já foi encerrado. Este só começa se você salvar.</p>}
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
      {goalIsHealth
        ? <p className="ds-hint">A meta é de saúde, então este experimento também fica só na Makima.</p>
        : <div className="kn-ge-tgl"><Toggle checked={aboutHealth} onChange={setAboutHealth} label="É sobre saúde" /><span>É sobre saúde (o conteúdo fica só na Makima)</span></div>}
      {!experiment && (
        <section className="kn-exp-task" aria-label="Tarefa do check-in">
          <div className="kn-ge-tgl"><Toggle checked={withTask} onChange={setWithTask} label="Criar a tarefa do check-in" /><span>Criar a tarefa do check-in</span></div>
          {health && <p className="ds-hint">{withTask ? 'Atenção: o título da tarefa aparece nas listas e pode ir para o Google Agenda.' : 'Sem tarefa, o assunto de saúde não aparece nas listas nem no Google Agenda.'}</p>}
          {withTask ? (
            <>
              <p className="ds-hint">{previewText(title, cadence, start, end)}</p>
              <Field label="Horário (opcional)">{(c) => <TimePicker id={c.id} value={dueTime} onChange={setDueTime} />}</Field>
              <p className="ds-hint">Cada ocorrência é o check-in do período: concluir marca “fiz”; se o dia passar sem concluir, fica “não fiz”.</p>
            </>
          ) : <p className="ds-hint">Sem tarefa, o check-in é manual (“Fiz hoje” no experimento).</p>}
        </section>
      )}
      {draftGoal
        ? <p className="ds-hint">Ligado ao rascunho da meta “{draftGoal.title.trim()}”.</p>
        : <Field label="Meta (opcional)">{(c) => (
        <Select {...c} value={goal ?? ''} onChange={(e) => setGoal(e.target.value ? Number(e.target.value) : null)}>
          <option value="">Nenhuma meta</option>
          {goals.map((g) => <option key={g.id} value={g.id}>{g.title}</option>)}
        </Select>
      )}</Field>}
    </Modal>
  )
}
