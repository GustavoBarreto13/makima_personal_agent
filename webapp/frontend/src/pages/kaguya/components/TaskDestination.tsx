import { useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react'
import { Button, Icon, Input, ListPicker } from '../../../design'
import { useDismissable } from '../../../design/headless/overlay'
import { useKaguya, type NewTaskTarget } from '../context'
import { kaguyaApi } from '../api'
import { listOptions } from '../lib/listOptions'
import { lastColumn, type TaskValues } from '../lib/taskForm'
import { useLoad } from '../lib/useLoad'

const norm = (t: string) =>
  t
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()

export function TaskDestination({
  value,
  targets,
  creating,
  onChange,
}: {
  value: TaskValues
  targets?: NewTaskTarget[]
  creating: boolean
  onChange: (v: TaskValues) => void
}) {
  const k = useKaguya()
  const lists = useMemo(() => listOptions(k.projects, k.groups), [k.projects, k.groups])
  const id = value.project_id
  const [active, activate] = useState<number | null>(null)
  const [q, search] = useState('')
  const [step, show] = useState(false)
  const root = useRef<HTMLDivElement>(null),
    panel = useRef<HTMLDivElement>(null)
  const open = active !== null,
    preview = active ?? id
  const project = k.projects.find((p) => p.id === id),
    board = k.projects.find((p) => p.id === preview)
  const { state, retry } = useLoad(
    async () => ({ id: preview, rows: !targets && preview && board?.has_board ? await kaguyaApi.listColumns(preview) : [] }),
    [preview, board?.has_board, targets],
  )
  const columns = state.status === 'ok' && state.data.id === preview ? (state.data.rows ?? []) : []
  useLayoutEffect(() => {
    if (
      creating &&
      !targets &&
      preview === id &&
      state.status === 'ok' &&
      state.data.id === id &&
      value.column_id != null &&
      !columns.some((c) => c.id === value.column_id)
    )
      onChange({ column_id: null })
  }, [creating, targets, preview, id, state, columns, value.column_id, onChange])
  const column = columns.find((c) => c.id === value.column_id)
  const chosen = preview === id ? value.column_id : lastColumn(preview!)
  const visible = lists.filter((v) => norm(v.label + ' ' + (v.group ?? '')).includes(norm(q.trim())))
  function close() {
    activate(null)
    search('')
    show(false)
  }
  useDismissable(root, close, open)
  useLayoutEffect(() => {
    if (!open) return
    const p = panel.current
    p?.querySelector<HTMLElement>(step ? '.cols .sel, .cols .entry:first-of-type' : '.find input')?.focus({
      preventScroll: true,
    })
    p?.scrollIntoView?.({ block: 'nearest' })
  }, [open, step, preview, columns.length])
  function choose(i: number) {
    if (!k.projects.find((p) => p.id === i)?.has_board) {
      onChange({ project_id: i, column_id: null })
      close()
      return
    }
    activate(i)
    show(true)
  }
  function commit(c: number | null) {
    if (preview == null) return
    onChange(preview === id ? { column_id: c } : { project_id: preview, column_id: c })
    close()
  }
  function keys(e: KeyboardEvent<HTMLDivElement>) {
    const el = e.target as HTMLElement
    if (e.key === 'Escape') {
      e.stopPropagation()
      close()
      root.current?.querySelector('button')?.focus()
      return
    }
    if (!['ArrowDown', 'ArrowUp', 'ArrowLeft', 'ArrowRight'].includes(e.key)) return
    const side = el.closest('.cols') ? 'cols' : 'lists'
    if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
      if (el.tagName === 'INPUT') return
      e.preventDefault()
      panel.current?.querySelector<HTMLElement>(side === 'cols' ? '.lists .sel' : '.cols .sel')?.focus()
      return
    }
    const buttons = Array.from(panel.current?.querySelectorAll<HTMLElement>('.' + side + ' .entry') ?? [])
    if (!buttons.length) return
    e.preventDefault()
    buttons[(buttons.indexOf(el) + (e.key === 'ArrowDown' ? 1 : -1) + buttons.length) % buttons.length].focus()
  }
  // No quadro de grupo, a coluna já foi definida pelo ponto de entrada.
  if (targets)
    return (
      <ListPicker
        value={id ? String(id) : null}
        options={targets.map((t) => ({ id: String(t.projectId), label: t.listName }))}
        onChange={(v) =>
          onChange({ project_id: Number(v), column_id: targets.find((t) => t.projectId === Number(v))?.columnId })
        }
      />
    )
  const empty = creating ? 'Primeira coluna' : 'Sem coluna'
  const options = [{ id: null, name: empty, is_done_column: false }, ...columns]
  return (
    <div className="dest" ref={root} onKeyDown={keys}>
      <div className="route">
        <button
          type="button"
          aria-label="Lista"
          aria-haspopup="dialog"
          aria-expanded={open}
          onClick={() => {
            if (open && !step) close()
            else {
              activate(id ?? 0)
              show(false)
            }
          }}
        >
          <Icon name="list" size={18} />
          <span>
            <small>Lista</small>
            {project?.name ?? 'Escolher lista'}
          </span>
          <Icon name="down" size={15} />
        </button>
        {project?.has_board && (
          <>
            <Icon name="right" size={17} />
            <button
              type="button"
              aria-label="Coluna do Kanban"
              aria-haspopup="dialog"
              aria-expanded={open}
              onClick={() => {
                if (open && step) close()
                else {
                  activate(project.id)
                  show(true)
                }
              }}
            >
              <Icon name="kanban" size={18} />
              <span>
                <small>Coluna do Kanban</small>
                {preview === id ? (column?.name ?? empty) : 'Escolher coluna'}
              </span>
              <Icon name="down" size={15} />
            </button>
          </>
        )}
      </div>
      {open && (
        <div ref={panel} className={'pick ' + (step ? 'second' : '')}>
          <div className="lists">
            <div className="find">
              <Icon name="search" size={16} />
              <Input
                aria-label="Buscar lista"
                placeholder="Buscar lista ou grupo"
                value={q}
                onChange={(e) => search(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') {
                    e.preventDefault()
                    e.stopPropagation()
                    if (visible.length) choose(Number(visible[0].id))
                  }
                }}
              />
            </div>
            <div className="items" role="listbox" aria-label="Lista">
              {visible.map((v, i) => (
                <div key={v.id}>
                  {v.group && v.group !== visible[i - 1]?.group && <small>{v.group}</small>}
                  <button
                    type="button"
                    role="option"
                    aria-selected={Number(v.id) === preview}
                    aria-label={v.label}
                    className={'entry ' + (Number(v.id) === preview ? 'sel' : '')}
                    onClick={() => choose(Number(v.id))}
                  >
                    {v.glyph ??
                      (v.color ? <span className="dot" style={{ background: v.color }} /> : <Icon name="list" size={16} />)}
                    {v.label}
                    {v.hint && <small>{v.hint}</small>}
                    {k.projects.some((p) => p.id === Number(v.id) && p.has_board) && <Icon name="right" size={15} />}
                  </button>
                </div>
              ))}
              {!visible.length && <small>Nenhuma lista encontrada.</small>}
            </div>
          </div>
          <div className="cols">
            <button className="backList" type="button" onClick={() => show(false)}>
              <Icon name="left" size={16} />
              Listas
            </button>
            <strong>{board?.name}</strong>
            {!board?.has_board ? (
              <small>Esta lista não usa Kanban.</small>
            ) : state.status === 'error' ? (
              <Button onClick={retry}>Tentar novamente</Button>
            ) : state.status !== 'ok' || state.data.id !== preview ? (
              <small>Buscando colunas…</small>
            ) : (
              options.map((c) => {
                const selected = (columns.some((col) => col.id === chosen) ? chosen : null) === c.id
                return (
                  <button
                    type="button"
                    key={c.id ?? 'none'}
                    className={'entry ' + (selected ? 'sel' : '')}
                    aria-pressed={selected}
                    onClick={() => commit(c.id)}
                  >
                    <span
                      className="dot"
                      style={{
                        background: c.is_done_column ? 'var(--ds-success)' : c.id ? 'var(--ds-accent)' : 'var(--ds-ink-4)',
                      }}
                    />
                    {c.name}
                    {c.is_done_column ? ' (concluídas)' : ''}
                    {selected && <Icon name="check" size={16} />}
                  </button>
                )
              })
            )}
          </div>
        </div>
      )}
    </div>
  )
}
