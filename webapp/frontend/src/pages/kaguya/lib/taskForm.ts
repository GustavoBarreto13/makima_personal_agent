import { addDaysISO, diffDays } from '../../../design/core/format'
import { kaguyaApi } from '../api'
import type { NewTaskDefaults } from '../context'
import type { Task, Project } from '../types'
import { localISO, localDayOf, timeToMin, minToLabel } from './calendar'
import { taskParser, resolveProject } from './quickAdd'
import { ruleFor } from './recurrence'

export type TaskPatch = Parameters<typeof kaguyaApi.updateTask>[1]
export type TaskValues = TaskPatch & { myDay?: boolean; reminderError?: boolean; delegate?: boolean }
export interface Draft {
  id: number
  fields: TaskValues
  defaults?: NewTaskDefaults
  children: Draft[]
  pending: string
  done?: boolean
}
let nextDraft = 0
export function draft(defaults?: NewTaskDefaults): Draft {
  return { id: --nextDraft, defaults, fields: { title: defaults?.title ?? '' }, children: [], pending: '' }
}

/** Rascunho que voltou do aparelho: as próximas subtarefas não podem repetir os números que ele já usa. */
export function reviveDrafts(items: Draft[]): Draft[] {
  for (const d of items) {
    nextDraft = Math.min(nextDraft, d.id)
    reviveDrafts(d.children)
  }
  return items
}

export function editValues(task: Task, today: string): TaskValues {
  const start = task.start_at
  return {
    title: task.title,
    description: task.description,
    type: task.type,
    priority: task.priority,
    project_id: task.project_id,
    column_id: task.column_id,
    due_date: task.due_date ?? (start ? localDayOf(start) : null),
    due_time: start ? minToLabel(timeToMin(start)) : task.due_time,
    deadline: task.deadline,
    deadline_time: task.deadline_time,
    duration_min: task.duration_min,
    reminder_leads_min: task.reminder_leads_min,
    reminder_lead_min: task.reminder_lead_min,
    recurrence: task.recurrence?.active ? task.recurrence : undefined,
    tags: task.tags?.map((t) => t.name),
    person_ids: task.assignees?.map((p) => p.id),
    gtd_status: task.gtd_status,
    context_id: task.context_id,
    waiting_note: task.waiting_note,
    waiting_person_id: task.waiting_person_id,
    follow_up_date: task.follow_up_date,
    start_date: task.start_date,
    effort: task.effort,
    executor: task.executor,
    myDay: task.my_day_date === today,
  }
}
const colKey = (id: number) => 'kaguya-next:newtask:col:' + id
export function lastColumn(id: number) {
  try {
    return Number(localStorage.getItem(colKey(id))) || null
  } catch {
    return null
  }
}
export function rememberColumn(id: number, column: number | null) {
  try {
    if (column) localStorage.setItem(colKey(id), String(column))
    else localStorage.removeItem(colKey(id))
  } catch {
    /* armazenamento desativado */
  }
}

// A captura só completa campos intocados. Um null explícito também vence os tokens.
export function draftValues(d: Draft, projects: Project[], fallback?: number): TaskValues {
  const { fields, defaults: b } = d
  const f = taskParser(fields.title ?? '').fields
  const token = resolveProject(f.place, projects)
  const target = b?.targets?.find((t) => t.projectId === (fields.project_id ?? token)) ?? b?.targets?.[0]
  const project = target?.projectId ?? fields.project_id ?? token ?? b?.projectId ?? fallback
  const due = fields.due_date === undefined ? (b?.due ?? f.dueDate) : fields.due_date
  const preset = b?.repeat
  const recurrence =
    preset && preset !== 'none' && preset !== 'custom' && due
      ? { rrule: ruleFor(preset, due), mode: 'fixed' as const }
      : f.recur
        ? { rrule: f.recur.rule, mode: f.recur.mode }
        : undefined
  return {
    type: 'task',
    priority: f.priority ?? 0,
    due_date: due,
    due_time: b?.time ?? f.dueTime,
    duration_min: b?.duration ?? f.duration,
    myDay: b?.myDay,
    recurrence: fields.clear_recurrence ? undefined : recurrence,
    ...fields,
    project_id: project,
    column_id:
      target?.columnId ??
      (fields.column_id !== undefined
        ? fields.column_id
        : project === b?.projectId && b?.columnId != null
          ? b.columnId
          : project && projects.find((p) => p.id === project)?.has_board
            ? lastColumn(project)
            : null),
    tags: [...new Set([...(fields.tags ?? []), ...f.tags])],
  }
}
export function blockTimes(day: string, time: string, minutes: number) {
  const start = timeToMin(time),
    end = start + (minutes || 30)
  return { start_at: localISO(day, start), end_at: localISO(addDaysISO(day, Math.floor(end / 1440)), end % 1440) }
}
export function blockDuration(task: Task) {
  if (!task.start_at || !task.end_at) return task.duration_min || 30
  return Math.max(
    15,
    timeToMin(task.end_at) - timeToMin(task.start_at) + 1440 * diffDays(localDayOf(task.start_at), localDayOf(task.end_at)),
  )
}
export function draftError(v: TaskValues) {
  if (!taskParser(v.title ?? '').fields.title.trim()) return 'Escreva o título da tarefa.'
  if (v.due_date && v.due_time && v.reminderError) return 'Revise os horários dos lembretes.'
  if (v.delegate && !v.waiting_person_id) return 'Escolha para quem delegar.'
  if (v.due_date && v.gtd_status === 'someday') return 'Remova a data inicial ou a classificação “Algum dia”.'
  if (v.recurrence && !v.due_date) return 'Escolha a data inicial para repetir.'
  if (v.deadline && v.due_date && v.deadline < v.due_date) return 'O prazo não pode ser antes da data inicial.'
  if (v.start_date && (v.deadline || v.due_date) && v.start_date > (v.deadline || v.due_date || ''))
    return 'O adiamento não pode passar do prazo ou da data.'
  return ''
}

// Cada etapa concluída sai da fila. Uma nova tentativa depois de falha parcial
// continua no mesmo id, inclusive se a falha ocorreu numa subtarefa.
export function creationPlan(root: Draft, projects: Project[], fallback?: number) {
  const steps: Array<() => Promise<void>> = []
  const enqueue = (d: Draft, parent?: () => number, project?: number) => {
    const v = draftValues(d, projects, project ?? fallback)
    const error = draftError(v)
    if (error) throw Error(parent ? `Subtarefa “${v.title}”. ${error}` : error)
    if (parent && (v.recurrence || taskParser(v.title ?? '').fields.place))
      throw Error(
        `“${v.title}” segue a lista e a repetição da tarefa principal. Retire esses atalhos do título ou promova a subtarefa.`,
      )
    const {
      due_date,
      due_time,
      deadline,
      deadline_time,
      project_id,
      column_id,
      description,
      priority,
      type,
      tags,
      person_ids,
      effort,
      executor,
      recurrence,
      duration_min,
      reminder_leads_min,
    } = v
    const body: Parameters<typeof kaguyaApi.createTask>[0] = {
      title: taskParser(v.title ?? '').fields.title.trim(),
      type,
      project_id,
    }
    if (priority) body.priority = priority
    if (!parent && column_id != null) body.column_id = column_id
    if (due_date) body.due_date = due_date
    if (due_date && due_time) {
      body.due_time = due_time
      if (reminder_leads_min) body.reminder_leads_min = reminder_leads_min
      else if (v.reminder_lead_min != null) body.reminder_lead_min = v.reminder_lead_min
    }
    if (deadline) {
      body.deadline = deadline
      if (deadline_time) body.deadline_time = deadline_time
    }
    if (tags?.length) body.tags = tags
    if (person_ids?.length) body.person_ids = person_ids
    if (description?.trim()) body.description = description
    if (effort) body.effort = effort
    if (executor && executor !== 'me') body.executor = executor
    if (recurrence) body.recurrence = recurrence
    let id: number
    steps.push(async () => {
      if (parent) body.parent_id = parent()
      const r = await kaguyaApi.createTask(body)
      if (!r.id) throw Error('Não foi possível identificar a tarefa criada.')
      id = r.id
      if (!parent && project_id && !d.defaults?.targets) rememberColumn(project_id, column_id ?? null)
    })
    const patch: TaskPatch = {}
    for (const key of ['duration_min', 'gtd_status', 'context_id', 'start_date'] as const)
      if (v[key]) Object.assign(patch, { [key]: v[key] })
    if (v.gtd_status === 'waiting')
      for (const key of ['waiting_note', 'waiting_person_id', 'follow_up_date'] as const)
        if (v[key]) Object.assign(patch, { [key]: v[key] })
    if (Object.keys(patch).length)
      steps.push(async () => {
        await kaguyaApi.updateTask(id, patch)
      })
    if (due_date && due_time)
      steps.push(async () => {
        await kaguyaApi.setTimeBlock(id, blockTimes(due_date, due_time, duration_min || 30))
      })
    for (const sub of d.children) enqueue(sub, () => id, project_id)
    if (d.pending.trim()) enqueue(draft({ title: d.pending.trim() }), () => id, project_id)
    if (v.myDay)
      steps.push(async () => {
        await kaguyaApi.addToMyDay(id)
      })
    if (d.done)
      steps.push(async () => {
        await kaguyaApi.complete(id, true)
      })
    return () => id
  }
  const result = enqueue(root)
  return {
    get partial() {
      return !!result()
    },
    async run() {
      while (steps.length) {
        await steps[0]()
        steps.shift()
      }
      return result()
    },
  }
}
