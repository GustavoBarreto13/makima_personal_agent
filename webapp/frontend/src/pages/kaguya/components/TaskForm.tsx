import { useEffect, useMemo, useState, type ReactNode } from 'react'
import {
  Button,
  DatePicker,
  TimePicker,
  IconButton,
  Input,
  Select,
  SegmentedControl,
  TagInput,
  Toggle,
  Field,
  toast,
  confirm,
  MarkdownEditor,
  PersonPicker,
  Icon,
  type MentionSource,
  type PersonOption,
} from '../../../design'
import type { IconName } from '../../../design/ui/icons'
import { addDaysISO, diffDays } from '../../../design/core/format'
import { captureChips } from '../../../design/core/capture'
import { kaguyaApi } from '../api'
import { useKaguya, type NewTaskTarget } from '../context'
import { taskParser, captureToTask } from '../lib/quickAdd'
import { deadlineInfo, dueInfo, PRIORITY_LABEL } from '../lib/taskView'
import { parseEnd, presetLabels, presetOf, ruleFor, withEnd, type RecurrencePreset } from '../lib/recurrence'
import { DURATIONS, durationBetween } from '../lib/durations'
import { timeToMin, minToLabel } from '../lib/calendar'
import { EFFORT_OPTIONS, EXECUTOR_OPTIONS, effortFromSelect } from '../lib/taskFields'
import type { TaskValues } from '../lib/taskForm'
import type { Task, GtdStatus } from '../types'
import { TaskDestination } from './TaskDestination'
import { TaskLocation, TaskReminders } from './TaskOptions'
import { usePeople } from './TaskPanelExtras'
import { RecurrenceEndField } from './RecurrenceEnd'
import './task-form.css'

export function FormSection({
  title,
  icon,
  open,
  children,
  count,
}: {
  title: string
  icon: IconName
  open?: boolean
  children: ReactNode
  count?: string
}) {
  return (
    <details open={!!open}>
      <summary>
        <Icon name={icon} size={17} />
        {title}
        {count && <small>{count}</small>}
        <Icon name="down" size={16} />
      </summary>
      <div className="stack">{children}</div>
    </details>
  )
}
interface Props {
  value: TaskValues
  task?: Task
  wide?: boolean
  targets?: NewTaskTarget[]
  change: (patch: TaskValues) => void
  create?: () => void
  parent?: ReactNode
  subtasks: ReactNode
  extras?: ReactNode
}
export function TaskForm({ value: v, task, wide = true, targets, change, create, parent, subtasks, extras }: Props) {
  const k = useKaguya()
  const [title, setTitle] = useState(v.title ?? '')
  const [notes, setNotes] = useState(v.description ?? '')
  const [wait, setWait] = useState(v.waiting_note ?? '')
  const [delegating, setDelegating] = useState(false)
  useEffect(() => setTitle(v.title ?? ''), [v.title])
  useEffect(() => setNotes(v.description ?? ''), [v.description])
  useEffect(() => setWait(v.waiting_note ?? ''), [v.waiting_note])
  const people = usePeople(k.projects.find((p) => p.id === v.project_id)?.context)
  const mentions = useMemo<MentionSource[]>(
    () => [
      {
        trigger: '@',
        search: (q) => people.search(q).map((p) => ({ id: p.id, label: p.name })),
        format: (i) => '@[' + i.label + '](komi:' + i.id + ') ',
      },
      {
        trigger: '[[',
        search: async (q) =>
          q.trim().length < 2
            ? []
            : (await kaguyaApi.search(q.trim()))
                .filter((t) => t.id !== task?.id)
                .slice(0, 6)
                .map((t) => ({ id: String(t.id), label: t.title, hint: t.project_name ?? undefined })),
        format: (i) => '[[' + i.id + '|' + i.label + ']] ',
      },
    ],
    [people.search, task?.id],
  )
  const parsed = useMemo(() => taskParser(title), [title])
  const chips = captureChips(parsed, k.today)
  function commitTitle() {
    if (!task || title === v.title) return
    const result = captureToTask(parsed, { projects: k.projects, defaultDue: v.due_date ?? undefined })
    if (!result) {
      setTitle(task.title)
      return
    }
    const { body, unknownList } = result
    if (!parsed.fields.dueDate) delete body.due_date
    if (parent && (body.project_id != null || body.recurrence)) {
      toast('A subtarefa segue a lista e a repetição da tarefa principal.')
      setTitle(v.title ?? '')
      return
    }
    if (unknownList) toast('Lista não encontrada: ' + unknownList)
    if (body.tags) body.tags = Array.from(new Set([...(v.tags ?? []), ...body.tags]))
    setTitle(body.title)
    change(body)
  }
  const day = v.due_date ?? '',
    start = v.due_time ?? '',
    duration = v.duration_min ?? 0
  const due = dueInfo({ due_date: day || null, due_time: start || null }, k.today)
  const deadline = deadlineInfo(v.deadline, k.today)
  const preset = presetOf(v.recurrence?.rrule, day || null)
  const end = parseEnd(v.recurrence?.rrule)
  function repeat(p: RecurrencePreset) {
    if (p === 'none') {
      change({ clear_recurrence: true, recurrence: undefined })
      return
    }
    if (p === 'custom' || !day) return
    change({ clear_recurrence: false, recurrence: { rrule: withEnd(ruleFor(p, day), end), mode: 'fixed' } })
  }
  function date(label: string, key: 'due_date' | 'deadline', time: 'due_time' | 'deadline_time') {
    const d = v[key],
      t = v[time],
      initial = key === 'due_date'
    const info = initial ? due : deadline
    return (
      <Field label={label}>
        {(c) => (
          <>
            <div className="dates">
              <div className="clearable">
                <DatePicker {...c} value={d ?? ''} onChange={(iso) => change({ [key]: iso })} />
                {d && (
                  <IconButton
                    icon="close"
                    size={14}
                    label={initial ? 'Remover data' : 'Remover prazo'}
                    onClick={() => change({ [key]: null, [time]: null })}
                  />
                )}
              </div>
              {d && (
                <div className="clearable">
                  <TimePicker label={'Hora de ' + label} value={t ?? ''} onChange={(hh) => change({ [time]: hh })} />
                  {t && (
                    <IconButton
                      icon="close"
                      size={14}
                      label={initial ? 'Tirar o horário' : 'Limpar hora de Data fim'}
                      onClick={() => change({ [time]: null })}
                    />
                  )}
                </div>
              )}
            </div>
            {task && info?.label && <span className={'kn-due kn-due-' + info.tone}>{info.label}</span>}
          </>
        )}
      </Field>
    )
  }
  const ends = timeToMin(start) + (duration || 30)
  const endDay = day ? addDaysISO(day, Math.floor(ends / 1440)) : ''
  const changeEnd = (d: string, t: number) =>
    change({ duration_min: durationBetween(timeToMin(start), t, diffDays(day, d)) })
  function person(id: string): PersonOption {
    const p = people.all.find((p) => p.id === id) ?? task?.assignees?.find((p) => p.id === id)
    return { id, name: p?.name ?? 'Pessoa da Komi', avatar: p?.avatar_url }
  }
  const delegate = delegating || v.delegate || !!(v.gtd_status === 'waiting' && v.waiting_person_id)
  async function assign(list: PersonOption[]) {
    const p = list[list.length - 1]
    if (
      p &&
      !(await confirm({
        title: 'Delegar para ' + p.name + '?',
        body: 'A tarefa ficará aguardando o retorno dessa pessoa.',
        confirmLabel: 'Delegar',
      }))
    )
      return
    setDelegating(false)
    change({ gtd_status: 'waiting', waiting_person_id: p?.id ?? null, ...(!task ? { delegate: !!p } : {}) })
  }
  return (
    <div
      className={'kn-tf ' + (wide ? 'kn-tf-wide' : 'kn-tf-narrow')}
      onKeyDown={(e) => {
        if (create && e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
          e.preventDefault()
          create()
        }
      }}
    >
      <section className="kn-tf-fields stack">
        {parent}
        <Field
          label="Título"
          hint={
            chips.length ? (
              <span className="recognized" aria-live="polite">
                <span>Entendi:</span>
                {chips.map((c) => (
                  <span key={c.id}>{c.label}</span>
                ))}
              </span>
            ) : (
              '@lista #etiqueta !alta amanhã 17h toda sexta 45min'
            )
          }
        >
          {(c) => (
            <Input
              {...c}
              autoFocus={!task}
              value={title}
              placeholder={task ? 'Título da tarefa' : 'O que precisa ser feito?'}
              onChange={(e) => {
                setTitle(e.target.value)
                if (!task) change({ title: e.target.value })
              }}
              onBlur={commitTitle}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.nativeEvent.isComposing) {
                  e.preventDefault()
                  e.stopPropagation()
                  if (create) create()
                  else e.currentTarget.blur()
                }
              }}
            />
          )}
        </Field>
        <Field label="Descrição">
          {() => (
            <MarkdownEditor
              compactDescription
              label="Descrição"
              placeholder="Adicionar descrição…"
              value={notes}
              onChange={(text) => {
                setNotes(text)
                if (!task) change({ description: text })
              }}
              onCommit={(text) => {
                if (task && text !== (task.description ?? '')) change({ description: text.trim() ? text : null })
              }}
              mentions={mentions}
              renderLink={(href, children) => {
                if (href.startsWith('task:'))
                  return (
                    <button type="button" className="kn-mention" onClick={() => k.openTask(Number(href.slice(5)))}>
                      {children}
                    </button>
                  )
                if (href.startsWith('komi:'))
                  return (
                    <a className="kn-mention" href={'/people#pessoa/' + href.slice(5)}>
                      {children}
                    </a>
                  )
              }}
            />
          )}
        </Field>
        {parent ? (
          <small className="ds-hint">A lista e a repetição seguem a tarefa principal.</small>
        ) : (
          <TaskDestination value={v} creating={!task} targets={targets} onChange={change} />
        )}
        <div className="pair kind">
          <Field label="Tipo">
            {() => (
              <SegmentedControl
                label="Tipo"
                value={v.type ?? 'task'}
                options={[
                  { value: 'task', label: 'Tarefa' },
                  { value: 'event', label: 'Evento' },
                  ...(v.type === 'birthday' ? [{ value: 'birthday', label: 'Aniversário' }] : []),
                ]}
                onChange={(type) => change({ type })}
              />
            )}
          </Field>
          <Field label="Prioridade">
            {() => (
              <SegmentedControl
                className="strip priority"
                label="Prioridade"
                value={String(v.priority ?? 0)}
                options={[0, 1, 2, 3].map((p) => ({ value: String(p), label: p ? PRIORITY_LABEL[p] : 'Nenhuma' }))}
                onChange={(p) => change({ priority: Number(p) })}
              />
            )}
          </Field>
        </div>
        <div className="pair datesRow">
          {date('Data inicial', 'due_date', 'due_time')}
          {date('Data fim', 'deadline', 'deadline_time')}
        </div>
        <FormSection
          title={v.type === 'event' ? 'Horário e duração' : 'Bloco no calendário'}
          icon="clock"
          open={v.type === 'event' || !!start}
        >
          <Field label="Duração">
            {(c) => (
              <Select {...c} value={duration} onChange={(e) => change({ duration_min: Number(e.target.value) || null })}>
                {duration > 0 && !DURATIONS.some((d) => d.v === duration) && (
                  <option value={duration}>{duration} min</option>
                )}
                {DURATIONS.map((d) => (
                  <option key={d.v} value={d.v}>
                    {d.label}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          {!day ? (
            <small>Defina a data de vencimento para marcar um horário.</small>
          ) : !start ? (
            <Button size="sm" icon="clock" onClick={() => change({ due_time: '09:00', duration_min: duration || 30 })}>
              Marcar horário
            </Button>
          ) : (
            <>
              <Field label="Fim do bloco" hint="Vira um bloco no calendário e entra na conta do tempo livre.">
                {(c) => (
                  <div className="dates">
                    <DatePicker {...c} value={endDay} onChange={(d) => changeEnd(d, ends % 1440)} />
                    <TimePicker
                      label="Hora final do bloco"
                      value={minToLabel(ends % 1440)}
                      onChange={(t) => changeEnd(endDay, timeToMin(t))}
                    />
                  </div>
                )}
              </Field>
            </>
          )}
        </FormSection>
        <h3>GTD</h3>
        <Field label="Esforço">
          {() => (
            <SegmentedControl
              className="strip effort"
              label="Esforço"
              options={EFFORT_OPTIONS}
              value={v.effort ? String(v.effort) : ''}
              onChange={(val) => change({ effort: effortFromSelect(val) })}
            />
          )}
        </Field>
        <Field label="Quem faz">
          {() => (
            <SegmentedControl
              label="Quem faz"
              options={EXECUTOR_OPTIONS}
              value={v.executor ?? 'me'}
              onChange={(executor) => change({ executor })}
            />
          )}
        </Field>
        <div className="classify">
          <Field label="Classificação">
            {() => (
              <SegmentedControl
                label="Classificação"
                options={[
                  { value: '', label: 'Nenhuma' },
                  { value: 'next_action', label: 'Próxima ação' },
                  { value: 'waiting', label: 'Aguardando' },
                  { value: 'delegate', label: 'Delegar' },
                  { value: 'someday', label: 'Algum dia' },
                ]}
                value={delegate ? 'delegate' : (v.gtd_status ?? '')}
                onChange={(val) => {
                  if (val === 'someday' && day) {
                    toast('Remova a data inicial para escolher “Algum dia”.')
                    return
                  }
                  setDelegating(val === 'delegate')
                  if (val === 'delegate') {
                    if (!task) change({ delegate: true, gtd_status: 'waiting' })
                    return
                  }
                  change({
                    gtd_status: (val || null) as GtdStatus | null,
                    ...(v.waiting_person_id ? { waiting_person_id: null } : {}),
                    ...(!task ? { delegate: false } : {}),
                  })
                }}
              />
            )}
          </Field>
        </div>
        {(delegate || v.gtd_status === 'waiting') && (
          <>
            {delegate && (
              <Field label="Para quem?">
                {(c) => (
                  <PersonPicker
                    id={c.id}
                    search={people.search}
                    onCreate={people.create}
                    value={v.waiting_person_id ? [person(v.waiting_person_id)] : []}
                    onChange={(list) => void assign(list)}
                  />
                )}
              </Field>
            )}
            <Field label="Aguardando quem/o quê">
              {(c) => (
                <Input
                  {...c}
                  value={wait}
                  onChange={(e) => {
                    setWait(e.target.value)
                    if (!task) change({ waiting_note: e.target.value })
                  }}
                  onBlur={() => {
                    if (task && wait !== (task.waiting_note ?? '')) change({ waiting_note: wait.trim() || null })
                  }}
                />
              )}
            </Field>
            <Field label="Cobrar em">
              {(c) => (
                <div className="clearable">
                  <DatePicker {...c} value={v.follow_up_date ?? ''} onChange={(d) => change({ follow_up_date: d })} />
                  {v.follow_up_date && (
                    <IconButton icon="close" label="Remover cobrança" onClick={() => change({ follow_up_date: null })} />
                  )}
                </div>
              )}
            </Field>
          </>
        )}
        <TaskLocation value={v} change={change} />
      </section>
      <aside className="kn-tf-side">
        {subtasks}
        <h3 className="detailsTitle">Detalhes</h3>
        {!parent && (
          <FormSection title="Repetir" icon="recurring" open={!!v.recurrence}>
            <Field label="Repete">
              {(c) => (
                <Select
                  {...c}
                  value={preset}
                  disabled={!day && !v.recurrence}
                  onChange={(e) => repeat(e.target.value as RecurrencePreset)}
                >
                  {presetLabels(day).map((o) => (
                    <option key={o.value} value={o.value}>
                      {o.label}
                    </option>
                  ))}
                  {preset === 'custom' && <option value="custom">{task?.recurrence_text ?? 'Personalizada'}</option>}
                </Select>
              )}
            </Field>
            {!day && <small>Escolha a data inicial para repetir.</small>}
            {v.recurrence && (
              <RecurrenceEndField
                end={end}
                anchor={day}
                onChange={(e) => change({ recurrence: { rrule: withEnd(v.recurrence!.rrule, e), mode: 'fixed' } })}
              />
            )}
          </FormSection>
        )}
        <FormSection title="Adiar até" icon="defer" open={!!v.start_date}>
          <Field label="Adiar até" hint="Oculta até esse dia, sem mudar a data nem o prazo.">
            {(c) => (
              <div className="clearable">
                <DatePicker {...c} value={v.start_date ?? ''} onChange={(d) => change({ start_date: d })} />
                {v.start_date && (
                  <IconButton icon="close" label="Remover adiamento" onClick={() => change({ start_date: null })} />
                )}
              </div>
            )}
          </Field>
        </FormSection>
        <FormSection title="Etiquetas" icon="tag" open={!!v.tags?.length}>
          <Field label="Etiquetas">
            {(c) => <TagInput id={c.id} value={v.tags ?? []} onChange={(tags) => change({ tags })} />}
          </Field>
        </FormSection>
        <FormSection title="Pessoas" icon="people" open={!!v.person_ids?.length}>
          <Field label="Pessoas">
            {(c) => (
              <PersonPicker
                id={c.id}
                search={people.search}
                onCreate={people.create}
                value={(v.person_ids ?? []).map(person)}
                onChange={(list) => change({ person_ids: list.map((p) => p.id) })}
              />
            )}
          </Field>
        </FormSection>
        {day && start && (
          <FormSection title="Lembretes" icon="bell" open>
            <TaskReminders creating={!task} value={v} change={change} />
          </FormSection>
        )}
        <div className="day">
          Colocar no Meu Dia
          <Toggle label="Colocar no Meu Dia" checked={!!v.myDay} onChange={(myDay) => change({ myDay })} />
        </div>
        {extras}
      </aside>
    </div>
  )
}
