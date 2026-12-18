// Modal “Nova tarefa”: o formulário completo (o que o shell antigo oferecia) com o texto do título lido ao vivo — digitar
// `@lista #etiqueta !alta amanhã 17h toda sexta 45min` preenche os campos que ficaram vazios, e os chips mostram o que
// foi entendido. À esquerda os campos; à direita as notas em Markdown e as subtarefas. O que a API de criação não aceita
// (estimativa, GTD, local e o bloco de horário) vai numa gravação logo depois da criação, como no shell antigo.

import { useEffect, useMemo, useState } from 'react'
import {
  Button, DatePicker, Field, IconButton, Input, ListPicker, MarkdownEditor, PersonPicker, SegmentedControl, Select, TagInput, TimePicker, toast, Modal, Toggle,
  type PersonOption,
} from '../../../design'
import { captureChips } from '../../../design/core/capture'
import { kaguyaApi } from '../api'
import { useKaguya, type NewTaskDefaults } from '../context'
import { localISO, minToLabel, timeToMin } from '../lib/calendar'
import { DURATIONS, durationBetween, endFromDuration } from '../lib/durations'
import { listOptions } from '../lib/listOptions'
import { EFFORT_OPTIONS, EXECUTOR_OPTIONS, effortFromSelect } from '../lib/taskFields'
import { resolveProject, taskParser } from '../lib/quickAdd'
import { presetLabels, ruleFor, withEnd, type RecurrenceEnd, type RecurrencePreset } from '../lib/recurrence'
import { RecurrenceEndField } from './RecurrenceEnd'
import { DEFAULT_LEAD_VALUE, LEAD_OPTIONS, selectToLead } from '../lib/reminder'
import { PRIORITY_LABEL } from '../lib/taskView'
import { safe, useLoad } from '../lib/useLoad'
import type { Column, GtdStatus, RecurrenceMode, TaskContext, TaskExecutor, TaskType } from '../types'
import { TaskFormLayout } from './TaskFormLayout'
import { usePeople } from './TaskPanelExtras'

// Aniversário NÃO é mais tarefa (spec 077): é um campo da pessoa na Komi, que o põe no calendário com lembrete.
// Tipos que o modal cria: tarefa comum ou evento (com horário e duração).
const TYPES: { value: TaskType; label: string }[] = [{ value: 'task', label: 'Tarefa' }, { value: 'event', label: 'Evento' }]
// Classificações GTD; valor vazio = sem classificação.
const GTD: { value: GtdStatus | ''; label: string }[] = [
  { value: '', label: 'Sem classificação' }, { value: 'next_action', label: 'Próxima ação' }, { value: 'waiting', label: 'Aguardando' }, { value: 'someday', label: 'Algum dia' },
]
// Texto de erro amigável (esconde o genérico "HTTP 400").
const reason = (e: unknown, fallback: string) => (e instanceof Error && e.message && !/^HTTP \d+$/.test(e.message) ? e.message : fallback)
// A última coluna escolhida em cada lista é lembrada no navegador (chave por lista).
const colKey = (projectId: number) => `kaguya-next:newtask:col:${projectId}`
// Lê a coluna lembrada da lista (null se não houver ou se o armazenamento estiver bloqueado).
const readCol = (projectId: number): number | null => { try { const v = localStorage.getItem(colKey(projectId)); return v ? Number(v) : null } catch { return null } }

// Modal "Nova tarefa": título com linguagem natural (@lista, amanhã, !alta…) + campos completos. O que está nos campos vence o que foi digitado no título.
export function NewTaskModal({ defaults, onClose }: { defaults?: NewTaskDefaults; onClose: () => void }) {
  const k = useKaguya()
  const targets = defaults?.targets

  const [title, setTitle] = useState(defaults?.title ?? '') // título digitado (aceita linguagem natural)
  const [projectId, setProjectId] = useState<number | undefined>(targets?.[0]?.projectId ?? defaults?.projectId ?? k.inboxId)
  // A busca de pessoas segue o espaço (trabalho/pessoal) da lista escolhida (spec 077).
  const people = usePeople(k.projects.find((p) => p.id === projectId)?.context)
  const [projectTouched, setProjectTouched] = useState(false) // true quando o usuário escolheu a lista à mão (vence o @lista do título)
  const [columnId, setColumnId] = useState<number | null>(defaults?.columnId ?? null) // coluna do quadro (null = padrão da lista)
  const [type, setType] = useState<TaskType>('task') // tarefa ou evento
  const [priority, setPriority] = useState(0) // prioridade 0–3
  const [due, setDue] = useState(defaults?.due ?? '') // data de vencimento (AAAA-MM-DD, vazio = sem)
  const [start, setStart] = useState(defaults?.time ?? '') // hora de início (HH:MM)
  const [end, setEnd] = useState('') // hora de fim (HH:MM)
  const [lead, setLead] = useState(DEFAULT_LEAD_VALUE) // antecedência do aviso por push (só com horário)
  const [duration, setDuration] = useState(defaults?.duration ?? 0) // duração em minutos (0 = sem estimativa)
  const [tags, setTags] = useState<string[]>([]) // etiquetas
  const [assignees, setAssignees] = useState<PersonOption[]>([]) // pessoas vinculadas (Komi)
  const [repeat, setRepeat] = useState<RecurrencePreset>(defaults?.repeat ?? 'none') // recorrência escolhida
  // Toda série criada pelo app conta pela data da regra ("Data fixa"); o modo "após concluir" saiu da tela.
  const mode: RecurrenceMode = 'fixed'
  const [seriesEnd, setSeriesEnd] = useState<RecurrenceEnd>({ kind: 'never' }) // quando a série termina
  const [deadline, setDeadline] = useState('') // prazo final (separado da data de execução)
  const [gtd, setGtd] = useState<GtdStatus | ''>('') // classificação GTD
  const [waitNote, setWaitNote] = useState('') // de quem se espera (quando “aguardando”)
  const [effort, setEffort] = useState('') // esforço: '' = ainda não sei, senão '1' | '2' | '3'
  const [executor, setExecutor] = useState<TaskExecutor>('me') // quem faz (padrão: eu)
  const [contextId, setContextId] = useState<number | ''>('') // local (@) da tarefa
  const [myDay, setMyDay] = useState(!!defaults?.myDay) // já entra no Meu Dia?
  const [subs, setSubs] = useState<string[]>([]) // títulos das subtarefas a criar
  const [subDraft, setSubDraft] = useState('') // subtarefa em digitação
  const [notes, setNotes] = useState('') // notas em Markdown
  // `saving` trava o botão Criar durante a gravação.
  const [saving, setSaving] = useState(false)

  const project = k.projects.find((p) => p.id === projectId)
  const columns = useLoad<Column[]>(() => (project?.has_board && projectId ? safe(() => kaguyaApi.listColumns(projectId), []) : Promise.resolve([])), [projectId, project?.has_board])
  const cols = columns.state.status === 'ok' ? columns.state.data : []
  const contexts = useLoad<TaskContext[]>(() => safe(() => kaguyaApi.listContexts(), []), [])
  const ctxs = contexts.state.status === 'ok' ? contexts.state.data : []

  // No quadro do grupo cada lista tem a SUA coluna; senão vale a coluna de onde se clicou, ou a última escolhida na lista.
  const targetCol = targets?.find((t) => t.projectId === projectId)?.columnId
  useEffect(() => {
    if (targets) { setColumnId(targetCol ?? null); return }
    if (defaults?.columnId !== undefined && projectId === defaults.projectId) { setColumnId(defaults.columnId); return }
    setColumnId(projectId ? readCol(projectId) : null)
  }, [projectId, targetCol]) // eslint-disable-line react-hooks/exhaustive-deps

  // O título é interpretado a cada digitação; `chips` mostra ao usuário o que foi entendido (data, lista, etiquetas…).
  const parsed = useMemo(() => taskParser(title), [title])
  const chips = useMemo(() => captureChips(parsed, k.today), [parsed, k.today])

  // Opções do seletor de lista: só os destinos do quadro de grupo, quando existem; senão todas as listas agrupadas.
  const options = useMemo(() => {
    if (targets) return targets.map((t) => ({ id: String(t.projectId), label: t.listName }))
    return listOptions(k.projects, k.groups)
  }, [targets, k.projects, k.groups])

  // Algo foi preenchido? Se sim, fechar o modal pede confirmação.
  const dirty = !!(title.trim() || notes.trim() || subs.length || tags.length || assignees.length || due !== (defaults?.due ?? ''))
  const f = parsed.fields
  const effDue = due || f.dueDate || ''

  // Duração e horário andam juntos (como no Google Calendar): com horário marcado, mexer em um ajusta o outro.
  // O bloco não atravessa a meia-noite aqui — o fim é limitado a 23:59 do mesmo dia.
  const DAY_END = 23 * 60 + 59
  const changeDuration = (minutes: number) => {
    setDuration(minutes)
    if (start) setEnd(minToLabel(Math.min(endFromDuration(timeToMin(start), minutes), DAY_END)))
  }
  const changeStart = (value: string) => {
    // Mantém a duração: o fim acompanha o novo início.
    const dur = duration || (end ? durationBetween(timeToMin(start), timeToMin(end)) : 30)
    setStart(value)
    setEnd(minToLabel(Math.min(endFromDuration(timeToMin(value), dur), DAY_END)))
    if (!duration) setDuration(dur)
  }
  const changeEnd = (value: string) => {
    // Fim antes (ou igual) ao início não existe: vale o mínimo de 15 min.
    const dur = durationBetween(timeToMin(start), timeToMin(value))
    setEnd(minToLabel(Math.min(timeToMin(start) + dur, DAY_END)))
    setDuration(dur)
  }
  // Primeiro clique em "marcar horário": começa às 09:00 com a duração atual (ou 30 min).
  const startBlock = () => {
    const dur = duration || 30
    setStart('09:00')
    setEnd(minToLabel(endFromDuration(9 * 60, dur)))
    setDuration(dur)
  }

  // Valida, resolve conflitos entre título e campos, cria a tarefa (e subtarefas) e fecha o modal.
  const create = async () => {
    const cleanTitle = f.title.trim()
    if (!cleanTitle) { toast('Escreva o título da tarefa.', { tone: 'error' }); return }
    // Regra geral abaixo: o que o usuário preencheu nos campos vence; o que foi digitado
    // no título (`@lista`, `amanhã`, `!alta`…) só preenche o que ficou vazio.
    const tokenProject = resolveProject(f.place, k.projects)
    const finalProject = projectTouched ? projectId : (tokenProject ?? projectId)
    const finalDue = effDue
    const finalStart = start || (due ? '' : f.dueTime ?? '')
    const finalDuration = duration || (f.duration && f.duration > 0 ? Math.round(f.duration) : 0)
    const finalTags = [...new Set([...tags, ...f.tags])]
    // Recorrência: o seletor tem prioridade; senão vale a regra falada no título ("toda sexta")
    const recurrence = repeat !== 'none' && repeat !== 'custom' && finalDue ? { rrule: withEnd(ruleFor(repeat, finalDue), seriesEnd), mode } : f.recur ? { rrule: f.recur.rule, mode: f.recur.mode } : undefined
    if (repeat !== 'none' && !finalDue) { toast('Defina uma data de vencimento antes de repetir.', { tone: 'error' }); return }
    if (f.place && tokenProject === undefined && !projectTouched) toast(`Não achei a lista “${f.place}”. A tarefa foi para a lista escolhida.`)

    // A criação acontece em etapas porque a API de criação não aceita todos os campos:
    // 1) cria a tarefa; 2) PATCH com duração/GTD/contexto; 3) bloco de horário; 4) subtarefas e Meu Dia.
    setSaving(true)
    try {
      const body: Parameters<typeof kaguyaApi.createTask>[0] = { title: cleanTitle, type }
      if (finalProject !== undefined) body.project_id = finalProject
      const pr = priority || f.priority || 0
      if (pr) body.priority = pr
      if (finalDue) body.due_date = finalDue
      if (deadline && finalDue) body.deadline = deadline
      if (finalStart && finalDue) body.due_time = finalStart
      if (finalStart && finalDue && lead !== DEFAULT_LEAD_VALUE) body.reminder_lead_min = selectToLead(lead)
      if (finalTags.length) body.tags = finalTags
      if (assignees.length) body.person_ids = assignees.map((p) => p.id)
      if (notes.trim()) body.description = notes
      // Esforço e "quem faz" a API de criação já aceita (spec 088): só manda o que foge do padrão.
      if (effort) body.effort = effortFromSelect(effort)
      if (executor !== 'me') body.executor = executor
      if (recurrence) body.recurrence = recurrence
      if (columnId !== null && finalProject === projectId && (project?.has_board || targets)) body.column_id = columnId
      const r = await kaguyaApi.createTask(body)
      const id = r.id as number

      const patch: Parameters<typeof kaguyaApi.updateTask>[1] = {}
      if (finalDuration) patch.duration_min = finalDuration
      if (gtd) patch.gtd_status = gtd
      if (gtd === 'waiting' && waitNote.trim()) patch.waiting_note = waitNote.trim()
      if (contextId !== '') patch.context_id = contextId
      if (Object.keys(patch).length) await kaguyaApi.updateTask(id, patch)

      if (finalStart && finalDue) {
        const s = timeToMin(finalStart)
        const e = end ? Math.max(timeToMin(end), s + 15) : s + (finalDuration || 30)
        await kaguyaApi.setTimeBlock(id, { start_at: localISO(finalDue, s), end_at: localISO(finalDue, e) })
      }
      // Subtarefas são tarefas filhas criadas uma a uma, na mesma lista da mãe
      for (const s of subs) await kaguyaApi.createTask({ title: s, parent_id: id, project_id: finalProject })
      if (myDay) await kaguyaApi.addToMyDay(id)
      // Lembra a última coluna escolhida naquela lista para a próxima tarefa
      if (finalProject && columnId !== null && !targets) { try { localStorage.setItem(colKey(finalProject), String(columnId)) } catch { /* sem armazenamento */ } }

      k.reload()
      toast('Tarefa criada.', { tone: 'success' })
      onClose()
      k.openTask(id)
    } catch (e) {
      toast(reason(e, 'Não foi possível criar a tarefa.'), { tone: 'error' })
    } finally { setSaving(false) }
  }

  // Adiciona o rascunho à lista de subtarefas (vazio é ignorado).
  const addSub = () => { const t = subDraft.trim(); if (t) { setSubs((s) => [...s, t]); setSubDraft('') } }
  // Ctrl/Cmd+Enter cria sem sair do teclado.
  const onKey = (e: React.KeyboardEvent) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); void create() } }

  return (
    <Modal
      title="Nova tarefa"
      size="xl"
      dirty={dirty}
      onClose={onClose}
      footer={<>
        <span className="kn-nt-hint ds-hint">Ctrl+Enter para criar</span>
        <Button variant="ghost" onClick={onClose}>Cancelar</Button>
        <Button variant="primary" icon="add" disabled={saving || !f.title.trim()} onClick={() => void create()}>{saving ? 'Criando…' : 'Criar tarefa'}</Button>
      </>}
    >
      <div onKeyDown={onKey}>
       <TaskFormLayout
        fields={(
         <>
          <Field label="Título" hint={chips.length ? undefined : 'Dica: @lista #etiqueta !alta amanhã 17h toda sexta 45min'}>{(c) => (
            <Input {...c} autoFocus value={title} placeholder="O que precisa ser feito?" onChange={(e) => setTitle(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter' && !e.ctrlKey && !e.metaKey) { e.preventDefault(); void create() } }} />
          )}</Field>
          {chips.length > 0 && (
            <p className="kn-nt-chips" aria-live="polite"><span className="ds-hint">Entendi:</span>{chips.map((c) => <span key={c.id} className="kn-tag">{c.label}</span>)}</p>
          )}

          <div className="kn-props">
            <Field label="Lista">{(c) => (
              <ListPicker id={c.id} value={projectId !== undefined ? String(projectId) : null} options={options} onChange={(v) => { setProjectId(Number(v)); setProjectTouched(true) }} />
            )}</Field>
            {(project?.has_board || targets) && (
              targets
                ? null
                : cols.length > 0 && (
                  <Field label="Coluna do quadro">{(c) => (
                    <Select {...c} value={columnId ?? ''} onChange={(e) => setColumnId(e.target.value ? Number(e.target.value) : null)}>
                      <option value="">Primeira coluna</option>
                      {cols.map((col) => <option key={col.id} value={col.id}>{col.name}</option>)}
                    </Select>
                  )}</Field>
                )
            )}
          </div>

          <Field label="Tipo">{() => <SegmentedControl<TaskType> label="Tipo" value={type} options={TYPES} onChange={setType} />}</Field>
          <Field label="Prioridade">{() => (
            <SegmentedControl label="Prioridade" value={String(priority)} options={[0, 1, 2, 3].map((p) => ({ value: String(p), label: PRIORITY_LABEL[p] }))} onChange={(v) => setPriority(Number(v))} />
          )}</Field>

          <div className="kn-props">
            <Field label="Data">{(c) => (
              <span className="kn-quick-i">
                <DatePicker id={c.id} value={due} onChange={setDue} />
                {due && <IconButton icon="close" label="Remover data" onClick={() => { setDue(''); setStart(''); setEnd(''); setRepeat('none'); setDeadline('') }} />}
              </span>
            )}</Field>
            <Field label="Data fim" hint="Prazo: até quando preciso terminar.">{(c) => (
              <span className="kn-quick-i">
                <DatePicker id={c.id} value={deadline} onChange={setDeadline} />
                {deadline && <IconButton icon="close" label="Remover prazo" onClick={() => setDeadline('')} />}
              </span>
            )}</Field>
            <Field label="Duração">{(c) => (
              <Select {...c} value={duration} onChange={(e) => changeDuration(Number(e.target.value))}>
                {duration > 0 && !DURATIONS.some((d) => d.v === duration) && <option value={duration}>{duration} min</option>}
                {DURATIONS.map((d) => <option key={d.v} value={d.v}>{d.label}</option>)}
              </Select>
            )}</Field>
          </div>

          <Field label="Horário" hint={effDue ? 'Com horário, vira um bloco no calendário.' : 'Escolha a data para marcar um horário.'}>{() => (
            <div className="kn-quick">
              {start ? (
                <>
                  <TimePicker value={start} onChange={changeStart} />
                  <span>até</span>
                  <TimePicker value={end || start} onChange={changeEnd} />
                  <IconButton icon="close" label="Tirar o horário" onClick={() => { setStart(''); setEnd('') }} />
                </>
              ) : <Button size="sm" icon="clock" disabled={!effDue} onClick={startBlock}>Marcar horário</Button>}
            </div>
          )}</Field>
          {start && (
            <Field label="Avisar" hint="Chega como notificação no celular.">{(c) => (
              <Select {...c} value={lead} onChange={(e) => setLead(e.target.value)}>
                {LEAD_OPTIONS.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
              </Select>
            )}</Field>
          )}

          <div className="kn-props">
            <Field label="Repete">{(c) => (
              <Select {...c} value={repeat} disabled={!effDue} onChange={(e) => setRepeat(e.target.value as RecurrencePreset)}>
                {presetLabels(effDue || null).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
              </Select>
            )}</Field>
            {repeat !== 'none' && <RecurrenceEndField end={seriesEnd} onChange={setSeriesEnd} anchor={effDue} />}
          </div>

          <Field label="Etiquetas">{(c) => <TagInput id={c.id} value={tags} onChange={setTags} />}</Field>
          <Field label="Pessoas" hint="Quem participa ou responde por esta tarefa (cadastro da Komi).">{(c) => (
            <PersonPicker id={c.id} value={assignees} onChange={setAssignees} search={people.search} onCreate={people.create} />
          )}</Field>

          <Field label="Esforço" hint="Quanta energia pede, não quanto tempo.">{() => (
            <SegmentedControl label="Esforço" value={effort} options={EFFORT_OPTIONS} onChange={setEffort} />
          )}</Field>
          <Field label="Quem faz">{() => (
            <SegmentedControl<TaskExecutor> label="Quem faz" value={executor} options={EXECUTOR_OPTIONS} onChange={setExecutor} />
          )}</Field>

          <div className="kn-props">
            <Field label="Classificação GTD">{(c) => (
              <Select {...c} value={gtd} onChange={(e) => setGtd(e.target.value as GtdStatus | '')}>
                {GTD.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
              </Select>
            )}</Field>
            <Field label="Onde (@)" hint="Onde a tarefa pode ser feita.">{(c) => (
              <Select {...c} value={contextId} onChange={(e) => setContextId(e.target.value ? Number(e.target.value) : '')}>
                <option value="">Sem local</option>
                {ctxs.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
              </Select>
            )}</Field>
          </div>
          {gtd === 'waiting' && (
            <Field label="Aguardando quem/o quê">{(c) => <Input {...c} value={waitNote} placeholder="Ex.: resposta do cliente" onChange={(e) => setWaitNote(e.target.value)} />}</Field>
          )}
          <div className="kn-nt-myday">
            <span>Colocar no Meu Dia</span>
            <Toggle label="Colocar no Meu Dia" checked={myDay} onChange={setMyDay} />
          </div>
         </>
        )}
        side={(
         <>
          <Field label="Notas">{() => <MarkdownEditor value={notes} onChange={setNotes} label="Notas" placeholder="Notas, links e checklists em Markdown…" />}</Field>
          <section aria-label="Subtarefas" className="kn-subs">
            <h3 className="kn-h3">Subtarefas</h3>
            {subs.length > 0 && (
              <ul className="kn-sublist">
                {subs.map((s, i) => (
                  <li key={`${s}-${i}`}>
                    <span className="kn-title">{s}</span>
                    <IconButton icon="close" label={`Remover a subtarefa ${s}`} onClick={() => setSubs((cur) => cur.filter((_, j) => j !== i))} />
                  </li>
                ))}
              </ul>
            )}
            <Input aria-label="Nova subtarefa" placeholder="Adicionar subtarefa e Enter" value={subDraft} onChange={(e) => setSubDraft(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter' && !e.ctrlKey && !e.metaKey) { e.preventDefault(); e.stopPropagation(); addSub() } }} />
          </section>
         </>
        )}
       />
      </div>
    </Modal>
  )
}
