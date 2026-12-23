import { createContext, useContext, useEffect, useId, useMemo, useRef, useState, type KeyboardEvent } from 'react'
import { Button, IconButton, Input, Textarea, type IconName } from '../../../design/ui'
import { editFrontmatter, readFrontmatter, type PropertyOperation, type TextEdit } from '../lib/frontmatter'
import type { FieldDrafts } from '../lib/propertyDrafts'
import './properties.css'

export interface PropertiesProps {
  markdown: string
  collapsed: boolean
  source: boolean
  adding: boolean
  onCollapsedChange: (collapsed: boolean) => void
  /** Sem ela não há YAML à mostra (desenho não tem texto na tela). */
  onSourceChange?: (source: boolean) => void
  onAddingChange: (adding: boolean) => void
  onEdit: (expected: string, edits: readonly TextEdit[]) => void
  sourceError?: string
  /** Onde o que ainda não foi salvo espera quando a pessoa troca de aba ou recarrega a página. `changed` avisa cada mudança. */
  draft?: { key: string; value: string; fields?: FieldDrafts; changed?: () => void }
}

const kindIcons: Record<string, IconName> = {
  text: 'text-lines', number: 'hash', boolean: 'check', date: 'days', datetime: 'clock', link: 'link', list: 'list', source: 'code',
}

interface InlineProps {
  label: string
  value: string
  onSave: (value: string) => void
  readOnly?: boolean
  multiline?: boolean
}

/** Valores digitados e ainda não aceitos (por campo). */
const Drafts = createContext<PropertiesProps['draft']>(undefined)

function InlineProperty({ label, value, onSave, readOnly, multiline }: InlineProps) {
  const kept = useContext(Drafts)
  const [draft, paintDraft] = useState(() => kept?.fields?.get(label))
  const setDraft = (next?: { base: string; value: string }) => {
    if (next) kept?.fields?.set(label, next)
    else kept?.fields?.delete(label)
    kept?.changed?.()
    paintDraft(next)
  }
  const [error, setError] = useState(draft ? 'Este valor ainda não foi salvo. Enter salva, Esc descarta.' : '')
  const id = useId()
  const text = draft?.value ?? value
  function commit() {
    if (!draft || draft.value === value) {
      setDraft(undefined)
      setError('')
      return
    }
    try {
      if (draft.base !== value) throw new Error('O campo mudou. Use Esc para abrir o valor atual.')
      onSave(draft.value)
      setDraft(undefined)
      setError('')
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Revise o campo e tente novamente.')
    }
  }

  function keyboard(event: KeyboardEvent) {
    if (event.nativeEvent.isComposing) return
    if (event.key === 'Escape' && draft) {
      event.stopPropagation()
      setDraft(undefined)
      setError('')
    }
    if (event.key === 'Enter' && !(multiline && event.shiftKey)) {
      event.preventDefault()
      commit()
    }
  }

  const props = {
    className: 'kr-properties-field',
    value: text,
    readOnly,
    'aria-label': label,
    'aria-invalid': Boolean(error),
    'aria-describedby': error ? id : undefined,
    onChange: (event: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => {
      setDraft({ base: draft?.base ?? value, value: event.target.value })
      setError('')
    },
    onBlur: commit,
    onKeyDown: keyboard,
  }
  return <div className="kr-properties-cell">
    {multiline
      ? <Textarea {...props} rows={Math.max(1, Math.min(6, text.split('\n').length))} title="Enter salva. Shift+Enter adiciona uma linha." />
      : <Input {...props} title={text} />}
    {error && <span id={id} className="ds-errmsg" role="alert">{error}</span>}
  </div>
}

export function Properties(props: PropertiesProps) {
  const { markdown, collapsed, source, adding, onCollapsedChange, onSourceChange, onAddingChange, onEdit, sourceError, draft } = props
  const meta = useMemo(() => readFrontmatter(markdown), [markdown])
  const [key, setKey] = useState(draft?.key ?? '')
  const [value, setValue] = useState(draft?.value ?? '')
  useEffect(() => { if (draft) { Object.assign(draft, { key, value }); draft.changed?.() } }, [draft, key, value])
  const [addError, setAddError] = useState('')
  const [rowMessage, setRowMessage] = useState<{ text: string; error?: boolean }>()
  const [dropTarget, setDropTarget] = useState<string>()
  const dragKey = useRef<string>(null)
  const rowKeys = useRef(new Map<string, number>())
  const sequence = useRef(0)
  const newKey = useRef<HTMLInputElement>(null)
  const fieldsId = useId()
  const errorId = useId()

  useEffect(() => {
    if (adding && !collapsed && !source) newKey.current?.focus()
  }, [adding, collapsed, source])

  if (meta.status === 'absent' && !adding && !source) return null

  function apply(operation: PropertyOperation) {
    const edits = editFrontmatter(markdown, operation)
    if (!edits.length) return
    if (operation.type === 'rename') {
      // A mesma linha continua montada durante o Tab que confirma o novo nome.
      rowKeys.current.set(operation.value, rowKey(operation.key))
      try {
        onEdit(markdown, edits)
      } catch (failure) {
        rowKeys.current.delete(operation.value)
        throw failure
      }
      rowKeys.current.delete(operation.key)
    } else {
      onEdit(markdown, edits)
      if (operation.type === 'remove') rowKeys.current.delete(operation.key)
    }
  }
  function rowKey(name: string) {
    if (!rowKeys.current.has(name)) rowKeys.current.set(name, sequence.current++)
    return rowKeys.current.get(name)!
  }
  function move(from: string, target: string) {
    try {
      apply({ type: 'move', key: from, target })
      if (from !== target) setRowMessage({ text: `Posição de ${from} atualizada.` })
    } catch (failure) {
      setRowMessage({ text: (failure as Error).message, error: true })
    }
  }
  function remove(name: string) {
    try {
      apply({ type: 'remove', key: name })
      setRowMessage({ text: `Propriedade ${name} removida.` })
    } catch (failure) {
      setRowMessage({ text: (failure as Error).message, error: true })
    }
  }
  function closeAdd() {
    setKey('')
    setValue('')
    setAddError('')
    onAddingChange(false)
  }
  function saveNew() {
    try {
      apply({ type: 'add', key, value })
      closeAdd()
    } catch (failure) {
      setAddError((failure as Error).message)
    }
  }
  function startAdd() {
    onCollapsedChange(false)
    onAddingChange(true)
  }

  return <Drafts value={draft}><section className="kr-properties" aria-label="Propriedades da nota">
    <div className="kr-properties-header">
      <Button size="sm" variant="ghost" className="kr-properties-toggle" icon={collapsed ? 'right' : 'down'} aria-expanded={!collapsed}
        aria-controls={fieldsId} onClick={() => onCollapsedChange(!collapsed)}>Propriedades</Button>
      {onSourceChange && <IconButton icon="code" size={16} label="Alternar fonte YAML" aria-pressed={source}
        onClick={() => {
          onCollapsedChange(false)
          if (!source || (!sourceError && meta.status !== 'invalid')) onSourceChange(!source)
        }} />}
    </div>
    {(sourceError || meta.error) && <p className={`kr-properties-error ${!sourceError && meta.status === 'source' ? '' : 'ds-errmsg'}`}
      role={!sourceError && meta.status === 'source' ? 'status' : 'alert'}>{sourceError ?? meta.error}</p>}
    <div id={fieldsId} hidden={collapsed}>
      {!source && (meta.status === 'ready' || meta.status === 'absent') && <>
        {meta.entries.map((entry, index) => {
          const fixed = entry.protected || entry.kind === 'source'
          const icon = entry.protected ? 'blocked' : /^tags?$/i.test(entry.key) ? 'tag' : kindIcons[entry.kind]
          return <div className="kr-properties-row" key={rowKey(entry.key)} data-drop-target={dropTarget === entry.key || undefined}
            onDragOver={event => { if (dragKey.current !== null) event.preventDefault() }}
            onDragEnter={() => { if (dragKey.current && dragKey.current !== entry.key) setDropTarget(entry.key) }}
            onDragLeave={event => {
              if (!(event.relatedTarget instanceof Node) || !event.currentTarget.contains(event.relatedTarget)) {
                setDropTarget(target => target === entry.key ? undefined : target)
              }
            }}
            onDrop={event => {
              if (dragKey.current === null) return
              event.preventDefault()
              move(dragKey.current, entry.key)
              dragKey.current = null
              setDropTarget(undefined)
            }}>
            <IconButton icon={icon} size={14} className="kr-properties-reorder"
              label={fixed ? `${entry.key}: ${entry.protected ? 'campo protegido' : 'edite na fonte'}` : `Reordenar ${entry.key} com as setas`}
              disabled={fixed} draggable={!fixed}
              onDragStart={event => {
                dragKey.current = entry.key
                event.dataTransfer.effectAllowed = 'move'
                event.dataTransfer.setData('text/plain', entry.key)
              }}
              onDragEnd={() => { dragKey.current = null; setDropTarget(undefined) }}
              onKeyDown={event => {
                if (event.key !== 'ArrowUp' && event.key !== 'ArrowDown') return
                event.preventDefault()
                const target = meta.entries[index + (event.key === 'ArrowUp' ? -1 : 1)]
                if (target) move(entry.key, target.key)
              }} />
            <InlineProperty label={`Nome de ${entry.key}`} value={entry.key} readOnly={fixed}
              onSave={value => apply({ type: 'rename', key: entry.key, value })} />
            <InlineProperty label={`Valor de ${entry.key}`} value={entry.text} readOnly={fixed}
              multiline={['text', 'list', 'source', 'link'].includes(entry.kind) || entry.text.includes('\n')}
              onSave={value => apply({ type: 'value', key: entry.key, value })} />
            {!fixed && <IconButton icon="close" size={14} label={`Remover ${entry.key}`} className="kr-properties-remove"
              onClick={() => remove(entry.key)} />}
          </div>
        })}
        {adding ? <div className="kr-properties-new" onKeyDown={event => {
          if (event.nativeEvent.isComposing) return
          if (event.key === 'Escape') {
            event.stopPropagation()
            closeAdd()
          }
          if (event.key === 'Enter' && event.target instanceof HTMLInputElement) {
            event.preventDefault()
            if (event.target === newKey.current && !value) {
              event.currentTarget.querySelector<HTMLInputElement>('input:nth-of-type(2)')?.focus()
            } else saveNew()
          }
        }}>
          <Input ref={newKey} aria-label="Nome da nova propriedade" placeholder="Nome" value={key}
            aria-invalid={!!addError} aria-describedby={addError ? errorId : undefined}
            onChange={event => { setKey(event.target.value); setAddError('') }} />
          <Input aria-label="Valor da nova propriedade" placeholder="Valor" value={value} onChange={event => setValue(event.target.value)} />
          <Button variant="ghost" size="sm" icon="check" aria-label="Salvar propriedade" onClick={saveNew} />
          <IconButton icon="close" size={14} label="Cancelar nova propriedade" onClick={closeAdd} />
          {addError && <span className="ds-errmsg" id={errorId} role="alert">{addError}</span>}
        </div> : <Button variant="ghost" size="sm" className="kr-properties-add" icon="add" onClick={startAdd}>Adicionar propriedade</Button>}
        {rowMessage && <span className={rowMessage.error ? 'ds-errmsg' : 'kr-properties-announcement'}
          role={rowMessage.error ? 'alert' : 'status'}>{rowMessage.text}</span>}
      </>}
    </div>
  </section></Drafts>
}
