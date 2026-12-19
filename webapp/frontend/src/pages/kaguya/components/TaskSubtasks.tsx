import { useState } from 'react'
import { DndContext, PointerSensor, KeyboardSensor, closestCenter, useSensors, useSensor } from '@dnd-kit/core'
import { SortableContext, sortableKeyboardCoordinates, verticalListSortingStrategy } from '@dnd-kit/sortable'
import { useSortable } from '@dnd-kit/sortable'
import { CSS } from '@dnd-kit/utilities'
import { Icon, IconButton, Menu, Input } from '../../../design'
import { fmtDate } from '../../../design/core/format'
import { EFFORT_OPTIONS } from '../lib/taskFields'
import { PRIORITY_LABEL } from '../lib/taskView'
import { FormSection } from './TaskForm'

export interface Child {
  id: number
  title: string
  priority?: number
  due_date?: string | null
  deadline?: string | null
  effort?: number | null
  done?: boolean
}
type Commands = {
  open: (id: number) => void
  toggle: (id: number) => void
  promote: (id: number) => void
  remove: (id: number) => void
  rename: (id: number, title: string) => void
}
function Row({ item, commands }: { item: Child; commands: Commands }) {
  const { id, title, priority, effort, done } = item
  const date = item.due_date || item.deadline
  const [menu, show] = useState(false)
  const [editing, edit] = useState(false)
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id, disabled: done })
  const label = priority ? PRIORITY_LABEL[priority] : ''
  const commit = (v: string) => {
    if (v.trim() && v.trim() !== title) commands.rename(id, v.trim())
    edit(false)
  }
  return (
    <div
      className={'kid' + (isDragging ? ' moving' : '')}
      ref={setNodeRef}
      style={{ transform: CSS.Transform.toString(transform), transition }}
    >
      {!done && (
        <button type="button" className="handle" {...attributes} {...listeners} aria-label={'Mover ' + title}>
          <Icon name="drag" size={16} />
        </button>
      )}
      <label className="tick" data-p={label}>
        <input
          type="checkbox"
          checked={!!done}
          aria-label={(done ? 'Reabrir ' : 'Concluir ') + title}
          onChange={() => commands.toggle(id)}
        />
        <span>
          <Icon name="check" size={14} />
        </span>
      </label>
      {editing ? (
        <Input
          autoFocus
          aria-label="Renomear subtarefa"
          defaultValue={title}
          onBlur={(e) => commit(e.target.value)}
          onKeyDown={(e) => {
            e.stopPropagation()
            if (e.key === 'Enter') e.currentTarget.blur()
            if (e.key === 'Escape') {
              e.currentTarget.value = title
              e.currentTarget.blur()
            }
          }}
        />
      ) : (
        <button type="button" className="openKid" aria-label={'Abrir ' + title} onClick={() => commands.open(id)}>
          {title}
          {!done && (
            <span className="meta">
              {label && (
                <span className={'kn-flag-' + priority}>
                  <Icon name="flag" size={13} />
                  {label}
                </span>
              )}
              {date && (
                <span>
                  <Icon name="calendar" size={13} />
                  {fmtDate(date)}
                </span>
              )}
              {effort != null && (
                <span data-effort={effort} title="Esforço">
                  {EFFORT_OPTIONS.find((o) => o.value === String(effort))?.label}
                </span>
              )}
            </span>
          )}
        </button>
      )}
      <span className="kn-menu">
        <IconButton icon="more" label={'Opções de ' + title} onClick={() => show(!menu)} />
        {menu && (
          <Menu
            label={'Opções de ' + title}
            onClose={() => show(false)}
            items={[
              { id: 'rename', label: 'Renomear', onSelect: () => edit(true) },
              { id: 'up', label: 'Promover a tarefa', onSelect: () => commands.promote(id) },
              { id: 'remove', label: 'Remover', onSelect: () => commands.remove(id) },
            ]}
          />
        )}
      </span>
    </div>
  )
}

export function TaskSubtasks({
  items,
  commands,
  pending,
  write,
  add,
  reorder,
}: {
  items: Child[]
  commands: Commands
  pending: string
  write: (v: string) => void
  add: () => void
  reorder: (from: number, to: number) => void
}) {
  const open = items.filter((i) => !i.done),
    done = items.filter((i) => i.done)
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 4 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  )
  const row = (item: Child) => <Row key={item.id} item={item} commands={commands} />
  return (
    <FormSection
      title="Subtarefas"
      icon="subtasks"
      open={!!items.length || !!pending}
      count={items.length ? done.length + '/' + items.length : undefined}
    >
      <DndContext
        sensors={sensors}
        collisionDetection={closestCenter}
        onDragEnd={({ active, over }) => {
          if (over && over.id !== active.id) reorder(Number(active.id), Number(over.id))
        }}
      >
        <SortableContext items={open} strategy={verticalListSortingStrategy}>
          <div>{open.map(row)}</div>
        </SortableContext>
        {!!done.length && (
          <details className="completed">
            <summary>
              <Icon name="success" size={15} />
              Concluídas ({done.length})<Icon name="down" size={14} />
            </summary>
            {done.map(row)}
          </details>
        )}
      </DndContext>
      <div className="sub">
        <Input
          aria-label="Nova subtarefa"
          value={pending}
          onChange={(e) => write(e.target.value)}
          placeholder="Nova subtarefa"
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.ctrlKey && !e.metaKey && !e.nativeEvent.isComposing) {
              e.preventDefault()
              e.stopPropagation()
              add()
            }
          }}
        />
        <IconButton icon="add" label="Adicionar subtarefa" disabled={!pending.trim()} onClick={add} />
      </div>
    </FormSection>
  )
}
