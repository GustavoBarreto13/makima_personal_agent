// Matriz de Eisenhower: 2×2 derivada de prioridade × urgência. Não cria campo: arrastar para outro quadrante ajusta a
// prioridade e/ou o vencimento (com “Desfazer”). Vale para todas as listas, para uma lista ou para um grupo (a terceira visão, ao
// lado de Lista e Quadro), com a mesma busca, filtros e ordenação da Lista. Melhorias sobre o shell antigo: concluir pelo
// checkbox e respeitar o espaço Trabalho/Pessoal. O card pula de quadrante antes da resposta (otimista) e volta se a rede falhar.

import { DndContext, DragOverlay, closestCorners, useDraggable, useDroppable, type DragEndEvent, type DragStartEvent } from '@dnd-kit/core'
import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode } from 'react'
import { Button, CollectionMeta, CollectionToolbar, EmptyState, ErrorState, Icon, LoadingState, Page, toast } from '../../../design'
import { kaguyaApi } from '../api'
import { useKaguya } from '../context'
import { RulesChip } from '../components/RulesChip'
import { buildDragPatch, getQuadrant, QUADS, undoPatch, type Quad, type QuadId } from '../lib/eisenhower'
import { useDndSensors } from '../lib/dnd'
import { useTaskFilter } from '../lib/useTaskFilter'
import { dueInfo } from '../lib/taskView'
import type { Task } from '../types'

// Classe de cor por prioridade (índice = prioridade 0–3).
const PRIO_CLASS = ['', 'kn-p1', 'kn-p2', 'kn-p3']
// Texto de erro amigável (esconde o genérico “HTTP 400”).
const reason = (e: unknown, fallback: string) => (e instanceof Error && e.message && !/^HTTP \d+$/.test(e.message) ? e.message : fallback)

/** Cartão de tarefa da matriz (título, lista de origem e vencimento). */
function Card({ task, projectName, dragging, onOpen, onToggle }: { task: Task; projectName: string; dragging?: boolean; onOpen: (t: Task) => void; onToggle: (t: Task) => void }) {
  const k = useKaguya()
  const due = task.due_date ? dueInfo(task, k.today) : null
  return (
    <div className="kn-kcard kn-ecard" data-prio={task.priority} style={{ '--kn-pr': ['transparent', 'var(--ds-info)', 'var(--ds-warn)', 'var(--ds-danger)'][task.priority] ?? 'transparent', opacity: dragging ? 0.35 : 1 } as CSSProperties}>
      <button
        type="button"
        className={`kn-check ${PRIO_CLASS[task.priority] ?? ''}`}
        role="checkbox"
        aria-checked={false}
        aria-label={`Concluir “${task.title}”`}
        onPointerDown={(e) => e.stopPropagation()}
        onClick={(e) => { e.stopPropagation(); onToggle(task) }}
      />
      <button type="button" className="kn-ebody" onClick={() => onOpen(task)}>
        <span className="kn-ktitle">{task.title}</span>
        <span className="kn-kmeta">
          {due && <span className={`kn-kdate kn-due kn-due-${due.tone}`}><Icon name="calendar" size={11} />{due.label}</span>}
          {projectName && <span className="kn-kproj"><i /><span>{projectName}</span></span>}
        </span>
      </button>
    </div>
  )
}

/** Cartão que pode ser arrastado entre quadrantes. */
function Draggable({ task, activeId, ...rest }: { task: Task; activeId: number | null; projectName: string; onOpen: (t: Task) => void; onToggle: (t: Task) => void }) {
  const { attributes, listeners, setNodeRef } = useDraggable({ id: task.id })
  return <div ref={setNodeRef} {...attributes} {...listeners}><Card task={task} dragging={activeId === task.id} {...rest} /></div>
}

/** Um dos quatro quadrantes: alvo de soltura com os cartões dentro. */
function Quadrant({ quad, items, activeId, projectName, onOpen, onToggle }: { quad: Quad; items: Task[]; activeId: number | null; projectName: (t: Task) => string; onOpen: (t: Task) => void; onToggle: (t: Task) => void }) {
  // O quadrante inteiro é o alvo: `isOver` realça enquanto um card passa por cima.
  const { setNodeRef, isOver } = useDroppable({ id: `quad:${quad.id}` })
  return (
    <section ref={setNodeRef} className={`kn-quad${isOver ? ' kn-over' : ''}`} aria-label={quad.label}>
      <header className="kn-quad-h">
        <i className="kn-quad-mark" style={{ background: quad.color }} />
        <b>{quad.label}</b>
        <span className="ds-num kn-quad-n">{items.length}</span>
      </header>
      <p className="ds-hint">{quad.sub}</p>
      <div className="kn-quad-b">
        {items.length === 0
          ? <p className="ds-hint kn-quad-empty">Vazio</p>
          : items.map((t) => <Draggable key={t.id} task={t} activeId={activeId} projectName={projectName(t)} onOpen={onOpen} onToggle={onToggle} />)}
      </div>
    </section>
  )
}

// Propriedades: escopo opcional por lista/grupo.
interface Props {
  /** Só as tarefas destas listas (uma lista ou as de um grupo). Ausente = todas as listas. */
  projectIds?: number[]
  /** Escopo dos controles guardados (`list:12`, `group:3`); ausente = a matriz geral. */
  scope?: string
  /** Mostra a lista de origem nos cartões e oferece o filtro por lista. Padrão: só na matriz geral. */
  showProject?: boolean
  /** Alternar Lista ↔ Quadro ↔ Matriz: sempre o primeiro item do topo da página. */
  viewSwitch?: ReactNode
}

/** Matriz de Eisenhower (prioridade × urgência) com arrastar para reclassificar. */
export function Eisenhower({ projectIds, scope = 'all', showProject = !projectIds, viewSwitch }: Props = {}) {
  const k = useKaguya()
  const [tasks, setTasks] = useState<Task[]>([]) // tarefas abertas da matriz
  const [status, setStatus] = useState<'loading' | 'error' | 'ok'>('loading') // estado da carga
  const [activeId, setActiveId] = useState<number | null>(null) // cartão em arrasto
  const sensors = useDndSensors()
  const loadedRev = useRef(-1)
  const revRef = useRef(k.rev)
  revRef.current = k.rev

  // Carrega a matriz; `silent` evita o “Carregando…” (recargas depois de arrastar).
  const load = useCallback(async (silent: boolean) => {
    if (!silent) setStatus('loading')
    loadedRev.current = revRef.current
    try { setTasks(await kaguyaApi.eisenhower(k.space)); setStatus('ok') } catch { if (!silent) setStatus('error') }
  }, [k.space])
  // Primeira carga (e quando o espaço muda).
  useEffect(() => { void load(false) }, [load])
  useEffect(() => { if (status === 'ok' && loadedRev.current !== k.rev) void load(true) }, [status, k.rev]) // eslint-disable-line react-hooks/exhaustive-deps

  // Chave estável para memorizar a lista de IDs de projetos do escopo.
  const idsKey = projectIds?.join(',')
  // Filtra as tarefas para as listas do escopo atual.
  const inScope = useMemo(() => (projectIds ? tasks.filter((t) => projectIds.includes(t.project_id)) : tasks), [tasks, idsKey]) // eslint-disable-line react-hooks/exhaustive-deps
  // O mesmo modal de Filtros da Lista, do Quadro e do Calendário. Os quadrantes já agrupam, então a barra não oferece “Agrupar”.
  const f = useTaskFilter({ scope: `matrix:${scope}`, tasks: inScope, showProject, showGroup: !projectIds, sortBy: 'priority' })
  const { c, schema } = f
  // Barra de filtros sem “Agrupar” (os quadrantes já agrupam).
  const barSchema = useMemo(() => ({ ...schema, groups: [] }), [schema])
  // Nome da lista de origem do cartão (vazio quando a tela já é de uma lista).
  const projectName = (t: Task) => (showProject ? k.projectNames[t.project_id] ?? '' : '')
  // Tarefa atualmente sendo arrastada, se houver.
  const activeTask = tasks.find((t) => t.id === activeId)
  // Barra superior opcional para alternar entre visualizações.
  const bar = viewSwitch ? <div className="kn-viewbar">{viewSwitch}</div> : null

  // Soltar num quadrante reclassifica a tarefa no servidor (muda prioridade e/ou data de vencimento) e desfaz se falhar.
  const onDragEnd = async (e: DragEndEvent) => {
    const { active, over } = e
    setActiveId(null)
    if (!over) return
    const task = tasks.find((t) => t.id === active.id)
    const target = String(over.id).replace('quad:', '') as QuadId
    const quad = QUADS.find((q) => q.id === target)
    if (!task || !quad) return
    const patch = buildDragPatch(task, target, k.today)
    if (!patch) { toast('A tarefa já estava neste quadrante.'); return }
    const snapshot = tasks
    const original = { priority: task.priority, due_date: task.due_date }
    // Mudar a data leva o horário reservado junto (regra do servidor). Desfazer devolve também o horário exato de antes.
    const undo = async () => {
      await kaguyaApi.updateTask(task.id, undoPatch(original, patch))
      if (patch.due_date !== undefined && task.start_at) await kaguyaApi.setTimeBlock(task.id, { start_at: task.start_at, end_at: task.end_at ?? undefined })
    }
    setTasks((prev) => prev.map((t) => (t.id === task.id ? { ...t, ...patch } : t)))
    try {
      await kaguyaApi.updateTask(task.id, patch)
      toast(`“${task.title}” foi para “${quad.label}”.`, {
        tone: 'success',
        undo: () => { void undo().then(k.reload).catch(() => toast('Não foi possível desfazer.', { tone: 'error' })) },
      })
      k.reload()
    } catch (err) {
      setTasks(snapshot)
      toast(reason(err, 'Não foi possível mover a tarefa.'), { tone: 'error' })
    }
  }

  if (status === 'loading') return <Page wide>{bar}<LoadingState variant="card" count={4} /></Page>
  if (status === 'error') return <Page wide>{bar}<ErrorState onRetry={() => void load(false)} /></Page>

  return (
    <Page wide className="kn-page">
      {bar}
      <CollectionToolbar schema={barSchema} c={c} onOpenFilters={f.open} searchPlaceholder="Buscar na matriz" extra={<RulesChip rules={f.rules} onOpen={f.open} onClear={f.clearRules} />} />
      <CollectionMeta c={{ ...c, clearAll: f.clearAll }} noun={['tarefa', 'tarefas']} />
      <p className="ds-hint">Derivada de prioridade × urgência (vence em até 2 dias). Arraste para ajustar.</p>
      {inScope.length === 0 && (
        <EmptyState icon="grid" title="Nada para priorizar" hint="Quando houver tarefas abertas com prioridade ou data, elas aparecem distribuídas nos quatro quadrantes." />
      )}
      {inScope.length > 0 && c.result.count === 0 && (
        <EmptyState icon="filter" title="Nenhuma tarefa com esses filtros" hint="Tire algum filtro ou limpe a busca para ver tudo de novo." action={<Button onClick={f.clearAll}>Limpar filtros</Button>} />
      )}
      {c.result.count > 0 && (
        <DndContext sensors={sensors} collisionDetection={closestCorners} onDragStart={(e: DragStartEvent) => setActiveId(e.active.id as number)} onDragEnd={(e) => void onDragEnd(e)}>
          <div className="kn-quads">
            {QUADS.map((q) => (
              <Quadrant
                key={q.id}
                quad={q}
                items={c.result.items.filter((t) => getQuadrant(t, k.today) === q.id)}
                activeId={activeId}
                projectName={projectName}
                onOpen={(t) => k.openTask(t.id)}
                onToggle={(t) => void k.toggleComplete(t)}
              />
            ))}
          </div>
          <DragOverlay dropAnimation={null}>
            {activeTask ? <div className="kn-koverlay"><Card task={activeTask} projectName={projectName(activeTask)} onOpen={() => {}} onToggle={() => {}} /></div> : null}
          </DragOverlay>
        </DndContext>
      )}
      {f.modal}
    </Page>
  )
}
