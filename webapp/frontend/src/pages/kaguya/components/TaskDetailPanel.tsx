// Painel de detalhe da tarefa (estilo TickTick): abre ao lado da lista, salva POR CAMPO (sem botão Salvar) e nada se
// perde ao fechar. Cabeçalho (concluir, data, prioridade, Meu Dia), título, propriedades (lista, repetição, estimativa,
// adiar), notas em Markdown editadas no lugar, subtarefas, etiquetas, GTD/aguardando, dependências e histórico.

import { useEffect, useRef, useState, type ReactNode } from 'react'
import {
  Button,
  EmptyState,
  ErrorState,
  Icon,
  IconButton,
  Input,
  LoadingState,
  Menu,
  Modal,
  Field,
  toast,
  confirm,
} from '../../../design'
import { fmtDate } from '../../../design/core/format'
import { kaguyaApi } from '../api'
import { useKaguya } from '../context'
import * as act from '../lib/actions'
import { activityTime, describeActivity } from '../lib/activity'
import { useLoad } from '../lib/useLoad'
import type { Task } from '../types'
import { blockDuration, blockTimes, editValues, rememberColumn, type TaskValues } from '../lib/taskForm'
import { TaskForm } from './TaskForm'
import { TaskSubtasks } from './TaskSubtasks'

/** Edita o texto da mensagem de erro do servidor sem expor "HTTP 400". */
// Extrai uma mensagem de erro amigável sem expor códigos HTTP crus.
const reason = (e: unknown) =>
  e instanceof Error && e.message && !/^HTTP \d+$/.test(e.message) ? e.message : 'Não foi possível salvar.'

/** Painel de detalhe da tarefa: lateral (`side`) ou em modal (`center`), com abas Detalhes e Histórico. */
// Painel completo de visualização e edição instantânea de uma tarefa.
export function TaskDetailPanel({
  taskId,
  onClose,
  mode = 'side',
}: {
  taskId: number
  onClose: () => void
  mode?: 'side' | 'center'
}) {
  // Contexto global da Kaguya.
  const k = useKaguya()
  // Carrega os detalhes completos da tarefa selecionada.
  const { state, retry } = useLoad(() => kaguyaApi.getTask(taskId), [taskId, k.rev])
  // Aba ativa do painel (detalhes ou histórico).
  const [tab, setTab] = useState<'detalhes' | 'historico'>('detalhes') // aba aberta
  // Controla a abertura do menu de ações extras da tarefa.
  const [menu, setMenu] = useState(false) // menu “mais ações” aberto?
  // Nome do template em edição (null quando o modal está fechado).
  const [templateName, setTemplateName] = useState<string | null>(null) // nome do modelo ao salvar como template (null = diálogo fechado)

  // Voltar para "Detalhes" ao trocar de tarefa.
  useEffect(() => setTab('detalhes'), [taskId])

  const center = mode === 'center'
  // Moldura conforme o modo: modal no centro ou painel colado na lateral.
  const frame = (children: ReactNode) =>
    center ? (
      <Modal title="Tarefa" size="xl" onClose={onClose}>
        {children}
      </Modal>
    ) : (
      <aside className="kn-panel">{children}</aside>
    )
  if (state.status === 'loading') return frame(<LoadingState variant="row" count={4} />)
  if (state.status === 'error') return frame(<ErrorState onRetry={retry} />)
  const task = state.data

  // Controles do cabeçalho (concluir, abas, menu "mais", alternar lateral/centro); no modo centro vão para o cabeçalho do modal.
  const controls = (
    <>
      <button
        type="button"
        className={`kn-check kn-big kn-p${task.priority}${task.completed_at ? ' kn-checked' : ''}`}
        role="checkbox"
        aria-checked={!!task.completed_at}
        aria-label={task.completed_at ? 'Reabrir tarefa' : 'Concluir tarefa'}
        onClick={() => void act.toggleComplete({ reload: k.reload }, task)}
      >
        {task.completed_at && <Icon name="check" size={14} strokeWidth={3} />}
      </button>
      <div className="kn-panel-tabs" role="tablist" aria-label="Seções do detalhe">
        {(['detalhes', 'historico'] as const).map((t) => (
          <button
            key={t}
            type="button"
            role="tab"
            aria-selected={tab === t}
            className={tab === t ? 'kn-on' : ''}
            onClick={() => setTab(t)}
          >
            {t === 'detalhes' ? 'Detalhes' : 'Histórico'}
          </button>
        ))}
      </div>
      <span className="kn-menu">
        <IconButton icon="more" label="Mais ações" onClick={() => setMenu((o) => !o)} />
        {menu && (
          <Menu
            label="Ações da tarefa"
            onClose={() => setMenu(false)}
            items={[
              { id: 'focus', label: 'Focar nesta tarefa', onSelect: () => k.startFocus({ task }) },
              {
                id: 'dup',
                label: 'Duplicar',
                onSelect: () => void act.duplicate({ reload: k.reload }, task).then((id) => id && k.openTask(id)),
              },
              { id: 'tpl', label: 'Salvar como template…', onSelect: () => setTemplateName(task.title) },
              {
                id: 'del',
                label: 'Excluir',
                onSelect: () => void act.deleteTasks({ reload: k.reload }, [task]).then((ok) => ok && onClose()),
              },
            ]}
          />
        )}
      </span>
      <IconButton
        icon="detail-panel"
        label={k.prefs.detailMode === 'center' ? 'Abrir ao lado da lista' : 'Abrir no centro da tela'}
        onClick={() => k.setPrefs({ detailMode: k.prefs.detailMode === 'center' ? 'side' : 'center' })}
      />
    </>
  )

  // Modal de "Salvar como template"; `templateName === null` significa fechado (por isso o `!== null`).
  const templateModal = templateName !== null && (
    <Modal
      title="Salvar como template"
      size="sm"
      onClose={() => setTemplateName(null)}
      dirty={templateName !== task.title}
      footer={
        <>
          <Button variant="ghost" onClick={() => setTemplateName(null)}>
            Cancelar
          </Button>
          <Button
            variant="primary"
            disabled={!templateName.trim()}
            onClick={() =>
              kaguyaApi
                .saveTaskTemplate(task.id, templateName.trim())
                .then(() => {
                  toast('Template salvo.', { tone: 'success' })
                  setTemplateName(null)
                })
                .catch((e) => toast(reason(e), { tone: 'error' }))
            }
          >
            Salvar
          </Button>
        </>
      }
    >
      <Field
        label="Nome do template"
        hint="A tarefa, as subtarefas, as etiquetas e a estimativa entram; as datas viram deslocamentos em dias."
      >
        {(c) => <Input {...c} value={templateName} onChange={(e) => setTemplateName(e.target.value)} autoFocus />}
      </Field>
    </Modal>
  )

  // Conteúdo da aba escolhida (igual nos dois modos de moldura).
  const body = tab === 'historico' ? <History taskId={task.id} /> : <Details key={task.id} task={task} wide={center} />

  if (center) {
    return (
      <>
        <Modal
          title="Tarefa"
          size="xl"
          onClose={onClose}
          footer={
            <Button variant="primary" onClick={onClose}>
              Fechar
            </Button>
          }
          headerExtra={<div className="kn-modal-extra">{controls}</div>}
        >
          {body}
        </Modal>
        {templateModal}
      </>
    )
  }
  return (
    <aside className="kn-panel" aria-label="Detalhe da tarefa">
      <header className="kn-panel-h">
        {controls}
        <IconButton icon="close" label="Fechar painel" onClick={onClose} />
      </header>
      {body}
      {templateModal}
    </aside>
  )
}

/** Aba Detalhes: cada campo grava assim que muda (sem botão salvar). */
// Formulário de campos editáveis da tarefa na aba Detalhes.
function Details({ task, wide }: { task: Task; wide: boolean }) {
  const k = useKaguya()
  const [pending, write] = useState('')
  const adding = useRef(false)
  const [status, setStatus] = useState<'saving' | 'saved' | 'error' | null>(null)
  const [local, setLocal] = useState<TaskValues>({})
  const queue = useRef(Promise.resolve())
  const value = { ...editValues(task, k.today), ...local }
  if (task.start_at && task.end_at && local.duration_min === undefined) value.duration_min = blockDuration(task)
  function run(work: () => Promise<unknown>) {
    return work()
      .then(() => k.reload())
      .catch((e) => toast(reason(e), { tone: 'error' }))
  }
  function change(patch: TaskValues) {
    if (patch.myDay !== undefined) {
      void (patch.myDay ? act.addToMyDay : act.removeFromMyDay)({ reload: k.reload }, [task.id])
      return
    }
    if (patch.due_date && value.gtd_status === 'someday') patch.gtd_status = null
    const next = { ...value, ...patch }
    const day = next.due_date,
      time = next.due_time
    const hasBlock = !!task.start_at || !!local.due_time
    const reschedule =
      patch.due_time !== undefined ||
      (patch.due_date !== undefined && hasBlock) ||
      (patch.duration_min !== undefined && hasBlock)
    if (patch.due_date === null) patch.due_time = null
    if (patch.column_id !== undefined) rememberColumn(next.project_id ?? task.project_id, patch.column_id)
    if (patch.waiting_person_id === null && task.gtd_status === 'waiting' && patch.gtd_status === 'waiting')
      delete patch.gtd_status
    if (patch.clear_recurrence) patch.recurrence = undefined
    setLocal((prev) => ({ ...prev, ...patch }))
    setStatus('saving')
    const job = queue.current
      .then(async () => {
        const block = reschedule && day && time
        const data = { ...patch }
        if (block) delete data.duration_min
        if (Object.keys(data).length) {
          const { moved_column: moved } = await kaguyaApi.updateTask(task.id, data)
          if (moved) {
            // O servidor tirou a tarefa do Backlog: solta os valores locais destes dois campos, para o painel
            // mostrar o que está gravado (agora e também depois do Desfazer).
            setLocal(({ gtd_status: _status, column_id: _column, ...rest }) => rest)
            act.toastMovedColumn({ reload: k.reload }, task.id, moved, value.gtd_status)
          }
        }
        if (block && day && time)
          await kaguyaApi.setTimeBlock(task.id, {
            ...blockTimes(day, time, next.duration_min || 30),
            duration_min: next.duration_min || 30,
          })
        else if (reschedule && hasBlock && (!day || !time)) await kaguyaApi.clearTimeBlock(task.id)
      })
      .then(() => {
        if (queue.current === job) {
          k.reload()
          setStatus('saved')
        }
      })
      .catch((e) => {
        setLocal((prev) => {
          const result = { ...prev }
          for (const key of Object.keys(patch) as (keyof TaskValues)[]) if (result[key] === patch[key]) delete result[key]
          return result
        })
        setStatus('error')
        k.reload()
        toast(reason(e), { tone: 'error' })
      })
    queue.current = job
  }
  const children = task.subtasks ?? []
  function find(id: number) {
    return children.find((t) => t.id === id)!
  }
  async function add() {
    if (!pending.trim() || adding.current) return
    adding.current = true
    try {
      await kaguyaApi.createTask({ title: pending.trim(), parent_id: task.id, project_id: task.project_id })
      write((s) => (s === pending ? '' : s))
      k.reload()
    } catch (e) {
      toast(reason(e), { tone: 'error' })
    } finally {
      adding.current = false
    }
  }
  async function promote(t: Task) {
    try {
      const siblings = t.id === task.id && t.parent_id ? ((await kaguyaApi.getTask(t.parent_id)).subtasks ?? []) : children
      const pos = siblings.findIndex((c) => c.id === t.id)
      const before_id = pos >= 0 ? siblings[pos + 1]?.id : undefined
      await kaguyaApi.moveTask(t.id, { new_parent_id: null })
      toast('“' + t.title + '” virou tarefa.', {
        tone: 'success',
        undo: () => {
          void run(() => kaguyaApi.moveTask(t.id, { new_parent_id: t.parent_id ?? task.id, before_id }))
        },
      })
      k.reload()
      if (t.id === task.id && t.parent_id) k.openTask(t.parent_id)
    } catch (e) {
      toast(reason(e), { tone: 'error' })
    }
  }
  return (
    <div className="kn-panel-b">
      {status && (
        <span role="status" className="ds-hint">
          {status === 'saving' ? 'Salvando…' : status === 'saved' ? 'Salvo' : 'Não foi possível salvar.'}
        </span>
      )}
      <TaskForm
        value={value}
        task={task}
        change={change}
        wide={wide}
        parent={
          task.parent_id != null && (
            <div className="kn-parent">
              <Button variant="ghost" icon="back" onClick={() => k.openTask(task.parent_id!)}>
                {task.parent_title ?? 'Tarefa principal'}
              </Button>
              <Button size="sm" icon="up" onClick={() => void promote(task)}>
                Promover a tarefa
              </Button>
            </div>
          )
        }
        subtasks={
          <TaskSubtasks
            items={children.map((t) => ({ ...t, done: !!t.completed_at }))}
            pending={pending}
            write={write}
            add={() => void add()}
            commands={{
              open: k.openTask,
              toggle: (id) => void act.toggleComplete({ reload: k.reload }, find(id)),
              promote: (id) => void promote(find(id)),
              remove: (id) => void act.deleteTasks({ reload: k.reload }, [find(id)]),
              rename: (id, title) => void run(() => kaguyaApi.updateTask(id, { title })),
            }}
            reorder={(a, b) => {
              const down = children.indexOf(find(a)) < children.indexOf(find(b))
              void run(() =>
                kaguyaApi.moveTask(a, { new_parent_id: task.id, ...(down ? { after_id: b } : { before_id: b }) }),
              )
            }}
          />
        }
        extras={
          <>
            <Dependencies task={task} />
            <TaskExperiments task={task} />
            <p className="kn-foot">Criada em {fmtDate(task.created_at.slice(0, 10))}</p>
          </>
        }
      />
    </div>
  )
}

/** "Depende de…": lista os bloqueadores e permite adicionar (busca por título) ou remover. */
/** Seção "só começa depois de…": lista dependências e busca tarefas para adicionar (o backend barra ciclos). */
// Seção de gerenciamento de dependências (bloqueadores) da tarefa.
function Dependencies({ task }: { task: Task }) {
  // Contexto global da Kaguya.
  const k = useKaguya()
  // Carrega as dependências atuais da tarefa.
  const { state } = useLoad(() => kaguyaApi.dependencies(task.id), [task.id, k.rev])
  // Termo de busca para encontrar tarefas bloqueadoras.
  const [q, setQ] = useState('') // texto da busca de tarefa
  // Resultados da busca de tarefas para vincular como dependência.
  const [found, setFound] = useState<Task[]>([]) // resultados da busca

  // Busca com debounce de 250ms e ignora respostas atrasadas (`live`); exclui a própria tarefa.
  useEffect(() => {
    if (q.trim().length < 2) {
      setFound([])
      return
    }
    // `live` vira false se a busca mudar antes da resposta chegar, para não mostrar resultado velho.
    let live = true
    const t = window.setTimeout(() => {
      kaguyaApi
        .search(q.trim())
        .then((r) => {
          if (live) setFound(r.filter((x) => x.id !== task.id).slice(0, 5))
        })
        .catch(() => {})
    }, 250)
    return () => {
      live = false
      window.clearTimeout(t)
    }
  }, [q, task.id])

  // Dependências já carregadas (null enquanto carrega).
  const deps = state.status === 'ok' ? state.data : null
  // Cria a dependência (o servidor recusa ciclos) e recarrega.
  const add = (id: number) =>
    kaguyaApi
      .addDependency(task.id, id)
      .then(() => {
        setQ('')
        k.reload()
      })
      .catch((e) => toast(reason(e), { tone: 'error' }))

  return (
    <section aria-label="Dependências" className="kn-subs">
      <h3 className="kn-h3">
        <Icon name="dependency" size={14} /> Depende de
      </h3>
      {deps?.blocked_by.length ? (
        <ul className="kn-sublist">
          {deps.blocked_by.map((d) => (
            <li key={d.id} className={d.completed ? 'kn-done' : ''}>
              <Icon name={d.completed ? 'unblocked' : 'blocked'} size={14} />
              <button type="button" className="kn-main" onClick={() => k.openTask(d.id)}>
                <span className="kn-title">{d.title}</span>
              </button>
              <IconButton
                icon="close"
                label={`Remover dependência de ${d.title}`}
                onClick={() => void kaguyaApi.removeDependency(task.id, d.id).then(k.reload)}
              />
            </li>
          ))}
        </ul>
      ) : (
        <p className="ds-hint">Nenhuma. Use para encadear tarefas: esta só libera quando a outra terminar.</p>
      )}
      {deps?.blocking.length ? <p className="ds-hint">Bloqueia: {deps.blocking.map((b) => b.title).join(', ')}</p> : null}
      <Input
        aria-label="Buscar tarefa bloqueadora"
        placeholder="Buscar tarefa para depender…"
        value={q}
        onChange={(e) => setQ(e.target.value)}
      />
      {found.length > 0 && (
        <ul className="kn-sublist kn-found">
          {found.map((f) => (
            <li key={f.id}>
              <button type="button" className="kn-main" onClick={() => void add(f.id)}>
                <span className="kn-title">{f.title}</span>
                <span className="kn-snippet">{f.project_name}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

/** Experimento de que esta tarefa é o check-in (cada ocorrência = um período), ou usá-la como check-in de um. */
/** Vínculo da tarefa recorrente com um Tiny Experiment (check-in automático). Subtarefas não mostram. */
// Seção de vínculo da tarefa com um experimento de acompanhamento.
function TaskExperiments({ task }: { task: Task }) {
  // Contexto global da Kaguya.
  const k = useKaguya()
  // Carrega o experimento vinculado e os disponíveis para esta tarefa.
  const { state } = useLoad(() => kaguyaApi.experiments.forTask(task.id), [task.id, k.rev])
  // Filtro de busca para experimentos disponíveis.
  const [q, setQ] = useState('') // texto do filtro de experimentos
  const info = state.status === 'ok' ? state.data : null
  const exp = info?.experiment ?? null
  const needle = q.trim().toLowerCase()
  // Até 5 experimentos disponíveis que casam com o texto digitado.
  const options = (info?.available ?? []).filter((e) => !needle || e.title.toLowerCase().includes(needle)).slice(0, 5)
  // Executa vínculo/desvínculo, limpa a busca e avisa o resultado.
  // (ver acima) a função abaixo evita repetir o mesmo then/catch em vincular e desvincular.
  const run = (fn: () => Promise<unknown>, ok: string) =>
    fn()
      .then(() => {
        setQ('')
        toast(ok, { tone: 'success' })
        k.reload()
      })
      .catch((e) => toast(reason(e), { tone: 'error' }))
  // Desvincula o experimento, após confirmar.
  const detach = async (id: number) => {
    const ok = await confirm({
      title: 'Desvincular do experimento?',
      body: 'A tarefa continua com a repetição dela; o check-in do experimento volta a ser manual.',
      confirmLabel: 'Desvincular',
    })
    if (ok) void run(() => kaguyaApi.experiments.detachTask(id), 'Tarefa desvinculada do experimento.')
  }
  // Hooks já rodaram acima (regra do React); só agora escondemos a seção nas subtarefas.
  if (task.parent_id) return null

  return (
    <section aria-label="Experimento" className="kn-subs">
      <h3 className="kn-h3">
        <Icon name="experiment" size={14} /> Experimento
      </h3>
      {exp ? (
        <ul className="kn-sublist">
          <li>
            <Icon name="experiment" size={14} />
            <button type="button" className="kn-main" onClick={() => k.goto({ view: 'experiments', id: exp.id })}>
              <span className="kn-title">Check-in de “{exp.title}”</span>
              <span className="kn-snippet">
                {exp.cadence === 'weekly' ? 'semanal' : 'diário'} · {fmtDate(exp.start_date)} → {fmtDate(exp.end_date)}
                {exp.status === 'paused' ? ' · pausado' : ''}
              </span>
            </button>
            {exp.status !== 'completed' && (
              <IconButton
                icon="close"
                label={`Desvincular do experimento ${exp.title}`}
                onClick={() => void detach(exp.id)}
              />
            )}
          </li>
        </ul>
      ) : (
        <>
          <p className="ds-hint">
            Usada como check-in de um experimento, cada ocorrência vira um período: concluir marca “fiz”; o dia passar sem
            ela, “não fiz”.
          </p>
          {(info?.available?.length ?? 0) > 0 && (
            <>
              <Input
                aria-label="Usar como check-in de um experimento"
                placeholder="Usar como check-in de um experimento…"
                value={q}
                onChange={(e) => setQ(e.target.value)}
              />
              {(needle || options.length > 0) && (
                <ul className="kn-sublist kn-found">
                  {options.map((e) => (
                    <li key={e.id}>
                      <button
                        type="button"
                        className="kn-main"
                        onClick={() =>
                          void run(
                            () => kaguyaApi.experiments.attachTask(e.id, task.id),
                            'A repetição da tarefa agora é a do experimento.',
                          )
                        }
                      >
                        <span className="kn-title">{e.title}</span>
                        <span className="kn-snippet">a repetição da tarefa vira a do experimento</span>
                      </button>
                    </li>
                  ))}
                  {options.length === 0 && (
                    <li>
                      <span className="ds-hint">Nenhum experimento com esse nome.</span>
                    </li>
                  )}
                </ul>
              )}
            </>
          )}
        </>
      )}
    </section>
  )
}

/** Aba Histórico: linha do tempo de tudo que aconteceu com a tarefa. */
// Lista cronológica de eventos e alterações registradas para a tarefa.
function History({ taskId }: { taskId: number }) {
  // Contexto global da Kaguya.
  const k = useKaguya()
  // Carrega a linha do tempo de atividades da tarefa.
  const { state, retry } = useLoad(() => kaguyaApi.activity(taskId), [taskId, k.rev])
  if (state.status === 'loading')
    return (
      <div className="kn-panel-b">
        <LoadingState variant="row" count={3} />
      </div>
    )
  if (state.status === 'error')
    return (
      <div className="kn-panel-b">
        <ErrorState onRetry={retry} />
      </div>
    )
  if (!state.data.length) {
    return (
      <div className="kn-panel-b">
        <EmptyState
          icon="history"
          title="Sem histórico ainda"
          hint="O que acontecer com esta tarefa a partir de agora aparece aqui."
        />
      </div>
    )
  }
  return (
    <ol className="kn-history kn-panel-b" aria-label="Histórico">
      {state.data.map((e, i) => (
        <li key={i}>
          <span className="ds-mono">
            {fmtDate(e.at.slice(0, 10))} · {activityTime(e.at)}
          </span>
          <span>{describeActivity(e, k.projectNames)}</span>
        </li>
      ))}
    </ol>
  )
}
