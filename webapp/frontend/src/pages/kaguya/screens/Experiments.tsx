// Experimentos (Tiny Experiments): testes com prazo. A aderência mede o esforço e perdoa uma falha isolada.
// Check-in = ocorrência: o experimento pode ter UMA tarefa recorrente, e cada ocorrência é o check-in do seu período
// (concluir = fiz; o período passar sem concluir = não fiz). Sem tarefa, o check-in é manual ("Fiz hoje").
// A lista traz ativos/pausados e concluídos; o detalhe (DetailPage do DS) tem a aba Check-ins — a tarefa no topo e a
// linha do tempo dos períodos, editável — e a revisão de encerramento.

import { useCallback, useState } from 'react'
import { Button, Chip, DetailPage, EmptyState, ErrorState, Field, Icon, Input, LoadingState, Page, ProgressBar, SectionHeader, Textarea, confirm, toast } from '../../../design'
import type { IconName } from '../../../design'
import { getAgent } from '../../../design/core/agents'
import { fmtDate } from '../../../design/core/format'
import { kaguyaApi } from '../api'
import { ExperimentModal } from '../components/GoalModals'
import { useKaguya } from '../context'
import { useLoad } from '../lib/useLoad'
import type { Experiment, ExperimentPeriod, ExperimentPeriodState, ExperimentTask, ExperimentVerdict, Task } from '../types'

// Cor de destaque do agente Kaguya.
const HUE = getAgent('kaguya').hue
// Veredictos possíveis ao encerrar um experimento.
const VERDICTS: { value: ExperimentVerdict; label: string }[] = [{ value: 'persist', label: 'Persistir' }, { value: 'pause', label: 'Pausar' }, { value: 'pivot', label: 'Pivotar' }]
const VERDICT_LABEL = Object.fromEntries(VERDICTS.map((v) => [v.value, v.label])) as Record<ExperimentVerdict, string>
// Usa a mensagem do erro quando é útil; esconde o genérico "HTTP 500".
const reason = (e: unknown, fallback: string) => (e instanceof Error && e.message && !/^HTTP \d+$/.test(e.message) ? e.message : fallback)

// Rótulo da cadência para a tela.
const cadenceLabel = (c: string) => (c === 'weekly' ? 'Semanal' : 'Diária')
/** Texto curto do prazo do experimento (atrasado, termina hoje, faltam N dias). */
export function expDeadline(e: Pick<Experiment, 'is_overdue' | 'days_remaining'>): string {
  if (e.is_overdue) return `atrasado ${Math.abs(e.days_remaining)}d`
  if (e.days_remaining === 0) return 'termina hoje'
  if (e.days_remaining < 0) return 'encerrado'
  return `faltam ${e.days_remaining}d`
}

// Rótulo e ícone de cada estado de um período do experimento (feito, perdido, hoje, futuro, pausado…).
const STATE: Record<ExperimentPeriodState, { label: string; icon: IconName }> = {
  done: { label: 'Fiz', icon: 'check' },
  missed: { label: 'Não fiz', icon: 'close' },
  today: { label: 'Hoje', icon: 'clock' },
  future: { label: 'Ainda não', icon: 'calendar' },
  paused: { label: 'Pausado', icon: 'pause' },
  empty: { label: 'Sem registro', icon: 'minus' },
}

/** "Fiz hoje": com tarefa, conclui a ocorrência aberta (que vira o check-in); sem tarefa, registra à mão. */
async function doneToday(exp: Experiment, today: string): Promise<void> {
  const live = exp.task && 'id' in exp.task ? exp.task : null
  if (exp.has_task && live && live.due_date && live.due_date <= today) {
    const res = await kaguyaApi.complete(live.id, true)
    if (res.status === 'error') throw new Error(res.message ?? 'Não foi possível concluir a tarefa.')
    return
  }
  await kaguyaApi.experiments.log(exp.id, { period_date: today, done: true })
}

/** Cartão de um experimento na lista: aderência, prazo e check-in rápido de hoje. */
function Card({ exp, onOpen, onCheckin }: { exp: Experiment; onOpen: (id: number) => void; onCheckin: (e: Experiment) => void }) {
  const done = exp.status === 'completed'
  return (
    <article className={`kn-goal${done ? ' kn-goal-closed' : ''}`} aria-label={exp.title}>
      <div className="kn-goal-h">
        <button type="button" className="kn-goal-title" onClick={() => onOpen(exp.id)}>{exp.title}</button>
        {exp.status === 'paused' && <Chip on icon="pause">Pausado</Chip>}
        {exp.is_overdue && <Chip on icon="warning">Atrasado</Chip>}
        {done && exp.verdict && <Chip on>{VERDICT_LABEL[exp.verdict]}</Chip>}
      </div>
      {exp.why && <p className="ds-hint">{exp.why}</p>}
      <p className="ds-mono kn-goal-meta">{[cadenceLabel(exp.cadence), done ? `aderência final ${exp.adherence_pct}%` : expDeadline(exp), exp.has_task ? 'com tarefa' : 'check-in manual', exp.goal_title ? `meta: ${exp.goal_title}` : ''].filter(Boolean).join(' · ')}</p>
      <ProgressBar value={exp.adherence_pct} label={`Aderência de ${exp.title}: ${exp.adherence_pct}% (${exp.periods_done} de ${exp.periods_expected})`} />
      <p className="ds-hint">Aderência {exp.adherence_pct}% · {exp.periods_done}/{exp.periods_expected}</p>
      {done && exp.review && <p>“{exp.review}”</p>}
      {exp.status === 'active' && (
        <div className="kn-quick-i">
          {exp.logged_current
            ? <Chip on icon="check">Registrado no período</Chip>
            : <Button icon="check" onClick={() => onCheckin(exp)}>Fiz hoje</Button>}
          <Button variant="ghost" onClick={() => onOpen(exp.id)}>Detalhe</Button>
        </div>
      )}
    </article>
  )
}

/** Tela de Experimentos: lista ativos e concluídos e abre o modal de criação. */
export function Experiments() {
  const k = useKaguya()
  const { state, retry } = useLoad(() => kaguyaApi.experiments.list(true), [k.rev])
  const [modal, setModal] = useState(false) // modal de novo experimento aberto?
  // Abre o detalhe de um experimento.
  const open = (id: number) => k.goto({ view: 'experiments', id })
  // Check-in rápido de hoje direto do cartão.
  const checkin = async (e: Experiment) => {
    try { await doneToday(e, k.today); toast('Check-in de hoje registrado.', { tone: 'success' }); k.reload() }
    catch (err) { toast(reason(err, 'Não foi possível registrar o check-in.'), { tone: 'error' }) }
  }
  return (
    <Page wide className="kn-page">
      <div className="kn-quick">
        <p className="ds-hint">Testes com prazo — a aderência mede o esforço e perdoa uma falha isolada.</p>
        <Button variant="primary" icon="add" onClick={() => setModal(true)}>Novo experimento</Button>
      </div>
      {state.status === 'loading' && <LoadingState variant="card" count={3} />}
      {state.status === 'error' && <ErrorState onRetry={retry} />}
      {state.status === 'ok' && (state.data.length === 0
        ? <EmptyState icon="experiment" title="Nenhum experimento ainda" hint="Crie o primeiro para testar uma mudança por um tempo definido." action={<Button variant="primary" icon="add" onClick={() => setModal(true)}>Novo experimento</Button>} />
        : (
          <>
            <div className="kn-goals" aria-label="Ativos e pausados">
              {state.data.filter((e) => e.status !== 'completed').map((e) => <Card key={e.id} exp={e} onOpen={open} onCheckin={(x) => void checkin(x)} />)}
            </div>
            {state.data.some((e) => e.status === 'completed') && (
              <section aria-label="Concluídos">
                <SectionHeader title="Concluídos" />
                <div className="kn-goals">{state.data.filter((e) => e.status === 'completed').map((e) => <Card key={e.id} exp={e} onOpen={open} onCheckin={() => {}} />)}</div>
              </section>
            )}
          </>
        ))}
      {modal && <ExperimentModal onClose={() => setModal(false)} onSaved={k.reload} />}
    </Page>
  )
}

/** Faixa da tarefa do check-in: a tarefa, ou como ligar uma (criar agora / usar uma existente). */
/** Faixa da tarefa recorrente que faz o check-in do experimento: criar, vincular ou desvincular. */
function TaskStrip({ exp, task, onChanged }: { exp: Experiment; task: ExperimentTask | null; onChanged: () => void }) {
  const k = useKaguya()
  const [picking, setPicking] = useState(false) // buscando tarefa para vincular?
  const [query, setQuery] = useState('') // texto da busca
  const [found, setFound] = useState<Task[]>([]) // resultados da busca
  const completed = exp.status === 'completed'

  // Executa a ação (vincular/desvincular…), avisa o resultado e pede recarga ao pai.
  const run = async (fn: () => Promise<unknown>, fallback: string, ok: string) => {
    try { await fn(); toast(ok, { tone: 'success' }); onChanged() } catch (e) { toast(reason(e, fallback), { tone: 'error' }) }
  }
  // Busca tarefas abertas (só raízes, não subtarefas) para vincular; menos de 2 letras limpa a lista.
  const search = async (q: string) => {
    setQuery(q)
    if (q.trim().length < 2) { setFound([]); return }
    try { setFound((await kaguyaApi.search(q.trim())).filter((t) => !t.parent_id && !t.completed_at).slice(0, 8)) } catch { setFound([]) }
  }
  // Cria a tarefa do check-in já vinculada, começando hoje ou na data de início (a que for mais tarde).
  const createNow = () => run(async () => {
    const res = await kaguyaApi.createTask({ title: exp.title, due_date: exp.start_date > k.today ? exp.start_date : k.today })
    if (res.id == null) throw new Error('Não foi possível criar a tarefa.')
    await kaguyaApi.experiments.attachTask(exp.id, res.id)
  }, 'Não foi possível criar a tarefa do check-in.', 'Tarefa do check-in criada.')
  // Desvincular mantém a tarefa e a repetição; só o check-in volta a ser manual.
  const detach = async () => {
    const ok = await confirm({ title: 'Desvincular a tarefa?', body: 'A tarefa continua na lista com a repetição dela; daqui em diante o check-in do experimento é manual.', confirmLabel: 'Desvincular' })
    if (ok) await run(() => kaguyaApi.experiments.detachTask(exp.id), 'Não foi possível desvincular.', 'Tarefa desvinculada.')
  }

  if (task) {
    const meta = [task.recurrence_text, task.completed ? 'série encerrada' : task.due_date ? `próxima ${fmtDate(task.due_date)}${task.due_time ? ` ${task.due_time}` : ''}` : '', task.project_name].filter(Boolean).join(' · ')
    return (
      <div className="kn-exp-task" aria-label="Tarefa do check-in">
        <Icon name="recurring" size={16} />
        <div className="kn-exp-task-b">
          <button type="button" className="kn-goal-title" onClick={() => k.openTask(task.id)}>{task.title}</button>
          {meta && <span className="ds-mono kn-goal-meta">{meta}</span>}
        </div>
        <Button variant="ghost" onClick={() => k.openTask(task.id)}>Abrir tarefa</Button>
        {!completed && <Button variant="ghost" icon="close" onClick={() => void detach()}>Desvincular</Button>}
      </div>
    )
  }
  if (completed) return <p className="ds-hint">Check-in manual.</p>
  return (
    <div className="kn-exp-task kn-exp-task-empty" aria-label="Tarefa do check-in">
      <p className="ds-hint">Sem tarefa, o check-in é manual. Com uma, cada ocorrência vira o check-in do período e o dia que passar sem ela fica como “não fiz”.</p>
      <div className="kn-quick-i">
        <Button icon="add" onClick={() => void createNow()}>Criar tarefa do check-in</Button>
        <Button variant="ghost" icon="link" onClick={() => setPicking((p) => !p)}>Usar tarefa existente</Button>
      </div>
      {picking && (
        <>
          <Input aria-label="Buscar tarefa" placeholder="Buscar tarefa…" value={query} onChange={(e) => void search(e.target.value)} />
          <p className="ds-hint">A repetição da tarefa passa a ser a do experimento.</p>
          {found.length > 0 && (
            <ul className="kn-sublist kn-found">
              {found.map((t) => (
                <li key={t.id}>
                  <Icon name="checklist" size={14} />
                  <button type="button" className="kn-main" onClick={() => void run(() => kaguyaApi.experiments.attachTask(exp.id, t.id), 'Não foi possível usar esta tarefa.', 'A tarefa agora é o check-in do experimento.')}>
                    <span className="kn-title">{t.title}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </div>
  )
}

/** Uma linha da linha do tempo; clicar abre a edição (fiz/não fiz, sensação, nota). */
/** Linha de um período (dia ou semana) da linha do tempo, editável quando já passou ou é hoje. */
function PeriodRow({ exp, p, open, onToggle, onSaved }: { exp: Experiment; p: ExperimentPeriod; open: boolean; onToggle: () => void; onSaved: () => void }) {
  const [done, setDone] = useState(p.done ?? true) // fez ou não fez
  const [feeling, setFeeling] = useState<number | null>(p.feeling ?? null) // sensação (null = sem resposta)
  const [note, setNote] = useState(p.note ?? '') // nota do período
  const [saving, setSaving] = useState(false) // salvando
  const st = STATE[p.state]
  const editable = exp.status !== 'completed' && p.state !== 'future'
  // Na semanal o período é a segunda-feira, que pode ser antes do início: o backend recusa datas fora do intervalo.
  const day = p.period_date < exp.start_date ? exp.start_date : p.period_date
  const label = exp.cadence === 'weekly' ? `semana de ${fmtDate(p.period_date)}` : fmtDate(p.period_date)

  // Grava o check-in do período (feito/não feito, sensação e nota).
  const save = async () => {
    setSaving(true)
    try { await kaguyaApi.experiments.log(exp.id, { period_date: day, done, feeling, note: note.trim() || null }); toast('Check-in salvo.', { tone: 'success' }); onSaved() }
    catch (e) { toast(reason(e, 'Não foi possível salvar o check-in.'), { tone: 'error' }) } finally { setSaving(false) }
  }
  // Apaga o registro do período.
  const remove = async () => {
    try { await kaguyaApi.experiments.removeLog(exp.id, day); toast('Registro removido.', { tone: 'success' }); onSaved() }
    catch (e) { toast(reason(e, 'Não foi possível remover o registro.'), { tone: 'error' }) }
  }

  return (
    <li className={`kn-period kn-period-${p.state}${open ? ' kn-period-open' : ''}`}>
      <button type="button" className="kn-period-h" disabled={!editable} aria-expanded={editable ? open : undefined} aria-label={`${label}: ${st.label}`} onClick={onToggle}>
        <span className="kn-period-dot"><Icon name={st.icon} size={12} strokeWidth={3} /></span>
        <span className="kn-period-d">{label}</span>
        <span className="kn-period-s">{st.label}</span>
        {p.feeling != null && <span className="ds-mono">{p.feeling}/5</span>}
        {p.note && <span className="kn-period-n">{p.note}</span>}
      </button>
      {open && editable && (
        <div className="kn-period-edit">
          <div className="kn-chips" role="group" aria-label="Fez?">
            <Chip on={done} aria-pressed={done} icon="check" onClick={() => setDone(true)}>Fiz</Chip>
            <Chip on={!done} aria-pressed={!done} icon="close" onClick={() => setDone(false)}>Não fiz</Chip>
          </div>
          <div className="kn-chips" role="group" aria-label="Sensação de 1 a 5">
            {[1, 2, 3, 4, 5].map((n) => <Chip key={n} on={feeling === n} aria-pressed={feeling === n} aria-label={`Sensação ${n}`} onClick={() => setFeeling(feeling === n ? null : n)}>{n}</Chip>)}
          </div>
          <Field label="Nota (opcional)">{(c) => <Input {...c} value={note} placeholder="Como foi?" onChange={(e) => setNote(e.target.value)} />}</Field>
          <div className="kn-quick-i">
            <Button variant="primary" disabled={saving} onClick={() => void save()}>{saving ? 'Salvando…' : 'Salvar'}</Button>
            {p.done !== undefined && <Button variant="ghost" icon="delete" onClick={() => void remove()}>Remover registro</Button>}
          </div>
        </div>
      )}
    </li>
  )
}

/** Detalhe do experimento: check-ins por período, tarefa vinculada e revisão que o encerra. */
export function ExperimentDetail({ id }: { id: number }) {
  const k = useKaguya()
  const { state, retry } = useLoad(() => kaguyaApi.experiments.get(id), [id, k.rev])
  const [tab, setTab] = useState('checkins') // aba aberta
  const [editing, setEditing] = useState(false) // modal de edição aberto?
  const [openPeriod, setOpenPeriod] = useState<string | null>(null) // período expandido na linha do tempo
  const [verdict, setVerdict] = useState<ExperimentVerdict | null>(null) // veredito escolhido ao concluir (null = revisão fechada)
  const [review, setReview] = useState('') // texto da revisão final
  const [concluding, setConcluding] = useState(false) // concluindo (trava o botão)
  // Volta para a lista de experimentos.
  const back = useCallback(() => k.goto({ view: 'experiments' }), [k])

  // Executa uma ação e recarrega; devolve se deu certo, para o chamador decidir o que fazer depois.
  const run = async (fn: () => Promise<unknown>, fallback: string, ok?: string) => {
    try { await fn(); if (ok) toast(ok, { tone: 'success' }); k.reload(); return true } catch (e) { toast(reason(e, fallback), { tone: 'error' }); return false }
  }

  if (state.status === 'loading') return <Page wide><LoadingState variant="card" count={2} /></Page>
  if (state.status === 'error') return <Page wide><ErrorState onRetry={retry} /></Page>
  const exp = state.data
  const completed = exp.status === 'completed'
  const periods = exp.periods ?? []
  const task = exp.task && 'title' in exp.task ? exp.task : null
  const counts = periods.reduce((acc, p) => ({ ...acc, [p.state]: (acc[p.state] ?? 0) + 1 }), {} as Partial<Record<ExperimentPeriodState, number>>)

  // Encerrar exige veredicto e aprendizado escritos (a revisão final).
  const conclude = async () => {
    if (!verdict) { toast('Escolha um veredicto.', { tone: 'error' }); return }
    if (!review.trim()) { toast('Escreva o aprendizado.', { tone: 'error' }); return }
    setConcluding(true)
    await run(() => kaguyaApi.experiments.review(id, { verdict, review: review.trim() }), 'Não foi possível concluir o experimento.', 'Experimento concluído.')
    setConcluding(false)
  }

  // Conteúdo da aba Check-ins: aderência e linha do tempo.
  const checkins = (
    <>
      <ProgressBar value={exp.adherence_pct} label={`Aderência: ${exp.adherence_pct}%`} />
      <p className="ds-hint">Aderência {exp.adherence_pct}% · {exp.periods_done}/{exp.periods_expected} períodos{counts.missed ? ` · ${counts.missed} não ${counts.missed === 1 ? 'feito' : 'feitos'}` : ''}</p>
      {(exp.why || exp.hypothesis) && (
        <div>{exp.why && <p><b>Por quê:</b> {exp.why}</p>}{exp.hypothesis && <p><b>Hipótese:</b> {exp.hypothesis}</p>}</div>
      )}
      <TaskStrip exp={exp} task={task} onChanged={k.reload} />
      <section aria-label="Linha do tempo">
        <SectionHeader title="Check-ins" mono={`${counts.done ?? 0}/${periods.length}`} />
        {periods.length === 0 ? <p className="ds-hint">Nenhum período no intervalo.</p> : (
          <ul className="kn-periods">
            {periods.map((p) => (
              <PeriodRow
                key={`${p.period_date}-${p.state}-${p.done ?? ''}-${p.feeling ?? ''}-${p.note ?? ''}`}
                exp={exp}
                p={p}
                open={openPeriod === p.period_date}
                onToggle={() => setOpenPeriod(openPeriod === p.period_date ? null : p.period_date)}
                onSaved={() => { setOpenPeriod(null); k.reload() }}
              />
            ))}
          </ul>
        )}
      </section>
    </>
  )

  const revisao = completed ? (
    <>
      {exp.verdict && <Chip on>{VERDICT_LABEL[exp.verdict]}</Chip>}
      {exp.review ? <p>“{exp.review}”</p> : <p className="ds-hint">Sem texto de revisão.</p>}
    </>
  ) : (
    <>
      <p className="ds-hint">Encerrar com um veredicto e o que você aprendeu.{task ? ' A ocorrência que ainda estiver aberta vai para a lixeira.' : ''}</p>
      <div className="kn-chips" role="group" aria-label="Veredicto">
        {VERDICTS.map((v) => <Chip key={v.value} on={verdict === v.value} aria-pressed={verdict === v.value} onClick={() => setVerdict(v.value)}>{v.label}</Chip>)}
      </div>
      <Textarea aria-label="O que você aprendeu com este experimento?" rows={3} placeholder="O que você aprendeu com este experimento?" value={review} onChange={(e) => setReview(e.target.value)} />
      <div><Button variant="primary" disabled={concluding} onClick={() => void conclude()}>{concluding ? 'Concluindo…' : 'Concluir experimento'}</Button></div>
    </>
  )

  return (
    <Page wide className="kn-page">
      <DetailPage
        backLabel="Experimentos"
        onBack={back}
        title={exp.title}
        subtitle={`${cadenceLabel(exp.cadence)} · ${fmtDate(exp.start_date)} → ${fmtDate(exp.end_date)}${!completed ? ` · ${expDeadline(exp)}` : ''}`}
        chips={<>{exp.status === 'paused' && <Chip on icon="pause">Pausado</Chip>}{exp.is_overdue && <Chip on icon="warning">Atrasado</Chip>}{completed && <Chip on>Concluído</Chip>}{exp.goal_title && <Chip on icon="goal">{exp.goal_title}</Chip>}</>}
        icon="experiment"
        hue={HUE}
        actions={(
          <>
            {!completed && (exp.status === 'paused'
              ? <Button icon="play" onClick={() => void run(() => kaguyaApi.experiments.resume(id), 'Não foi possível retomar.', 'Experimento retomado.')}>Retomar</Button>
              : <Button icon="pause" onClick={() => void run(() => kaguyaApi.experiments.pause(id), 'Não foi possível pausar.', 'Experimento pausado.')}>Pausar</Button>)}
            <Button icon="edit" onClick={() => setEditing(true)}>Editar</Button>
          </>
        )}
        tabs={[
          { id: 'checkins', label: 'Check-ins', content: checkins },
          { id: 'revisao', label: 'Revisão', content: revisao },
        ]}
        tab={tab}
        onTab={setTab}
      />
      {editing && <ExperimentModal experiment={exp} onClose={() => setEditing(false)} onSaved={k.reload} onDeleted={back} />}
    </Page>
  )
}
