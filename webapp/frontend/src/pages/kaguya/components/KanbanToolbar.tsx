// Os dois botões do topo do Quadro: a ordem dos cartões e a View (aparência dos cartões). Filtro não fica aqui.

import { useState } from 'react'
import { Chip, Menu } from '../../../design'
import { KANBAN_SORTS, type KanbanSort } from '../lib/kanbanSort'
import type { KanbanView } from '../types'

/** Escolhe a ordem dos cartões nas colunas. */
export function SortMenu({ sort, onSort }: { sort: KanbanSort; onSort: (next: KanbanSort) => void }) {
  const [open, setOpen] = useState(false)
  return (
    <div className="ds-anchor">
      <Chip icon="sort" on={sort !== 'manual'} aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((v) => !v)}>Ordenar: {KANBAN_SORTS.find((s) => s.id === sort)?.label}</Chip>
      {open && <Menu label="Ordenar os cartões por" onClose={() => setOpen(false)} items={KANBAN_SORTS.map((s) => ({ ...s, checked: s.id === sort, onSelect: () => onSort(s.id) }))} />}
    </div>
  )
}

/** Escolhe a View e guarda o que é raro (editar, criar, colunas) num menu só. */
export function ViewMenu({ views, active, onPick, onEdit, onNew, onColumns }: { views: KanbanView[]; active: KanbanView | null; onPick: (id: number) => void; onEdit: (view: KanbanView) => void; onNew: () => void; onColumns: () => void }) {
  const [open, setOpen] = useState(false)
  return (
    <div className="ds-anchor">
      <Chip icon="kanban" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((v) => !v)}>{active ? `View: ${active.name}` : 'View'}</Chip>
      {open && (
        <Menu
          label="View do quadro" onClose={() => setOpen(false)}
          items={[
            ...views.map((v) => ({ id: `v${v.id}`, label: v.name, checked: v.id === active?.id, onSelect: () => onPick(v.id) })),
            ...(active ? [{ id: 'edit', label: 'Editar esta view', icon: 'edit' as const, onSelect: () => onEdit(active) }] : []),
            { id: 'new', label: 'Nova view', icon: 'add', onSelect: onNew },
            { id: 'columns', label: 'Colunas do quadro', icon: 'prefs', onSelect: onColumns },
          ]}
        />
      )}
    </div>
  )
}
