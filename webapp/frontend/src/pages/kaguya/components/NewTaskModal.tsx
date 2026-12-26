import { useRef, useState } from 'react'
import { arrayMove } from '@dnd-kit/sortable'
import { Button, DraftNotice, Modal, toast } from '../../../design'
import { useFormDraft } from '../../../lib/useFormDraft'
import { useKaguya, type NewTaskDefaults } from '../context'
import { creationPlan, draft, draftError, draftValues, reviveDrafts, type Draft } from '../lib/taskForm'
import { resolveProject, taskParser } from '../lib/quickAdd'
import { TaskForm } from './TaskForm'
import { TaskSubtasks } from './TaskSubtasks'

/** O que fica guardado: a tarefa com as subtarefas e as que foram promovidas a independentes. */
interface Stored { tree: Draft; independent: Draft[] }

export function NewTaskModal({ defaults, onClose }: { defaults?: NewTaskDefaults; onClose: () => void }) {
  const k = useKaguya()
  const [tree, setTree] = useState(() => draft(defaults))
  const [path, go] = useState<number[]>([])
  const [independent, setIndependent] = useState<Draft[]>([])
  const [saving, setSaving] = useState(false)
  const [partial, setPartial] = useState(false)
  const [dirty, mark] = useState(false)
  const busy = useRef(false)
  const plans = useRef<ReturnType<typeof creationPlan>[]>([])
  const created = useRef<number | undefined>(undefined)
  const trail = [tree]
  for (const id of path) trail.push(trail[trail.length - 1].children.find((t) => t.id === id)!)
  const current = trail[trail.length - 1],
    parent = trail[trail.length - 2]
  const value = draftValues(current, k.projects, k.inboxId)
  // Há algo escrito? Depois que a tarefa foi criada em parte, o rascunho sai: reabri-lo criaria outra igual.
  const written = !partial && (dirty || !!defaults?.title?.trim())
  const kept = useFormDraft<Stored>('tarefa', written ? { tree, independent } : null, (d) => {
    reviveDrafts([d.tree, ...d.independent])
    setTree(d.tree)
    setIndependent(d.independent)
    go([])
    mark(true)
  })
  const back = () => go((p) => p.slice(0, -1))
  function modify(id: number, update: (d: Draft) => Draft) {
    mark(true)
    function visit(t: Draft): Draft {
      return t.id === id ? update(t) : { ...t, children: t.children.map(visit) }
    }
    setTree(visit)
  }
  function children(update: (items: Draft[]) => Draft[]) {
    modify(current.id, (d) => ({ ...d, children: update(d.children) }))
  }
  function add() {
    if (!current.pending.trim()) return
    const sub = draft({ title: current.pending.trim(), projectId: value.project_id })
    modify(current.id, (d) => ({ ...d, pending: '', children: [...d.children, sub] }))
  }
  function detach(d: Draft, p: Draft, promote: boolean) {
    const pos = p.children.findIndex((c) => c.id === d.id)
    modify(p.id, (t) => ({ ...t, children: t.children.filter((c) => c.id !== d.id) }))
    if (promote) setIndependent((a) => [...a, d])
    if (current.id === d.id) back()
    toast(promote ? 'Será criada como tarefa independente.' : 'Subtarefa removida.', {
      undo: () => {
        setIndependent((a) => a.filter((c) => c.id !== d.id))
        modify(p.id, (t) => {
          const items = t.children.slice()
          items.splice(pos, 0, d)
          return { ...t, children: items }
        })
      },
    })
  }
  async function create() {
    if (busy.current) return
    if (parent) {
      const error = draftError(value)
      if (error) toast(error, { tone: 'error' })
      else back()
      return
    }
    busy.current = true
    setSaving(true)
    try {
      if (!partial) {
        const token = taskParser(value.title ?? '').fields.place
        if (token && resolveProject(token, k.projects) === undefined && tree.fields.project_id === undefined)
          toast('Lista não encontrada. Usando a lista selecionada.')
        plans.current = [tree, ...independent].map((t) => creationPlan(t, k.projects, k.inboxId))
      }
      for (const plan of plans.current) {
        const id = await plan.run()
        created.current ??= id
      }
      kept.done()
      k.reload()
      toast('Tarefa criada.', { tone: 'success' })
      onClose()
      k.openTask(created.current)
    } catch (e) {
      const started = !!plans.current[0]?.partial
      setPartial(started)
      if (started) k.reload()
      toast(e instanceof Error ? e.message : 'Não foi possível criar a tarefa.', { tone: 'error' })
    } finally {
      busy.current = false
      setSaving(false)
    }
  }
  return (
    <Modal
      title={parent ? 'Editar subtarefa' : 'Nova tarefa'}
      size="xl"
      dirty={!parent && dirty && !partial && !kept.stored}
      onClose={saving ? () => {} : parent ? back : onClose}
      footer={
        <>
          {!parent && !partial && <span className="kn-nt-hint ds-hint">Ctrl+Enter para criar</span>}
          {parent ? (
            <Button icon="up" onClick={() => detach(current, parent, true)}>
              Promover a tarefa
            </Button>
          ) : (
            <Button variant="ghost" disabled={saving} onClick={() => { if (written) kept.discard(); onClose() }}>
              {partial ? 'Fechar' : written ? 'Descartar' : 'Cancelar'}
            </Button>
          )}
          <Button
            variant="primary"
            icon={parent ? 'back' : 'add'}
            disabled={saving || !taskParser(value.title ?? '').fields.title.trim()}
            onClick={() => void create()}
          >
            {saving ? 'Criando…' : partial ? 'Continuar' : parent ? 'Voltar' : 'Criar tarefa'}
          </Button>
        </>
      }
    >
      {kept.offer && !parent && !partial && !saving && (
        <DraftNotice title={kept.offer.tree.fields.title?.trim() || 'uma tarefa sem título'} onResume={kept.resume} onDiscard={kept.discardOffer} />
      )}
      {partial ? (
        <p role="alert">A tarefa foi criada. Continue para salvar os detalhes pendentes sem duplicar a tarefa.</p>
      ) : (
        <div inert={saving}>
          <TaskForm
            key={current.id}
            value={value}
            change={(patch) => modify(current.id, (d) => ({ ...d, fields: { ...d.fields, ...patch } }))}
            create={() => void create()}
            targets={current.defaults?.targets}
            parent={
              parent && (
                <Button icon="back" variant="ghost" onClick={back}>
                  {parent.fields.title || 'Tarefa principal'}
                </Button>
              )
            }
            subtasks={
              <TaskSubtasks
                items={current.children.map((t) => {
                  const v = draftValues(t, k.projects, value.project_id)
                  return {
                    id: t.id,
                    title: v.title ?? '',
                    priority: v.priority,
                    effort: v.effort,
                    due_date: v.due_date,
                    deadline: v.deadline,
                    done: t.done,
                  }
                })}
                pending={current.pending}
                write={(pending) => modify(current.id, (d) => ({ ...d, pending }))}
                add={add}
                reorder={(a, b) =>
                  children((c) =>
                    arrayMove(
                      c,
                      c.findIndex((t) => t.id === a),
                      c.findIndex((t) => t.id === b),
                    ),
                  )
                }
                commands={{
                  open: (id) => go([...path, id]),
                  toggle: (id) => modify(id, (d) => ({ ...d, done: !d.done })),
                  rename: (id, title) => modify(id, (d) => ({ ...d, fields: { ...d.fields, title } })),
                  promote: (id) =>
                    detach(
                      current.children.find((t) => t.id === id)!,
                      current,
                      true,
                    ),
                  remove: (id) =>
                    detach(
                      current.children.find((t) => t.id === id)!,
                      current,
                      false,
                    ),
                }}
              />
            }
            extras={
              !parent &&
              independent.length > 0 && (
                <div>
                  <strong>Tarefas independentes</strong>
                  {independent.map((d) => (
                    <p key={d.id}>{d.fields.title}</p>
                  ))}
                </div>
              )
            }
          />
        </div>
      )}
    </Modal>
  )
}
