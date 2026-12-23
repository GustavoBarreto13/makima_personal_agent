import { Menu, type MenuItem } from '../../../design'
import type { Pane, TabAction } from '../lib/tabLayout'
import type { useTabActions } from '../lib/useTabActions'
import { useId, useLayoutEffect, useRef, useState, type KeyboardEvent } from 'react'
import { Icon, IconButton, type IconName } from '../../../design/ui'
import { adjacentTab } from '../lib/tabs'
import './tabs.css'

export interface DocumentTab {
  id: string
  title: string
  kind: 'text' | 'code' | 'drawing'
  locked?: boolean
  edited?: boolean
  pending?: boolean
  attention?: 'error' | 'conflict'
}

interface Props {
  actions?: ReturnType<typeof useTabActions>
  pane?: Pane
  canSplit?: boolean
  onReveal?: () => void
  allTabs?: readonly DocumentTab[]
  tabs: readonly DocumentTab[]
  active: string | null
  /** Usar o mesmo prefixo em todo o workspace, inclusive no rótulo do tabpanel. */
  idPrefix?: string
  panelId?: string
  onActivate: (id: string) => void
  onClose: (id: string) => void
  onReopen?: () => void
  onMove?: (id: string, index: number) => void
}

const icons: Record<DocumentTab['kind'], IconName> = { text: 'page', code: 'code', drawing: 'pen' }
const kinds = { text: 'texto', code: 'código', drawing: 'desenho' }
const warning = { error: 'Erro ao salvar', conflict: 'Conflito de edição' }

export function documentTabId(prefix: string, id: string): string {
  return `${prefix}-${encodeURIComponent(id)}`
}

export function TabStrip({ actions, pane, canSplit, onReveal, allTabs, tabs, active, idPrefix, panelId, onActivate, onClose, onReopen, onMove }: Props) {
  const id = useId()
  const viewport = useRef<HTMLDivElement>(null)
  const elements = useRef(new Map<string, HTMLButtonElement>())
  const reopen = useRef<HTMLSpanElement>(null)
  const closeRequested = useRef<{ id: string; next: string | null } | null>(null)
  const reopenRequested = useRef(false)
  const [focused, setFocused] = useState<string | null>(null)
  const [menu, setMenu] = useState<string | null>(null)
  const press = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  const cancel = () => clearTimeout(press.current)
  useLayoutEffect(() => cancel, [])
  const anchor = useRef<HTMLSpanElement>(null)
  useLayoutEffect(() => {
    if (menu !== null) anchor.current?.querySelector<HTMLButtonElement>('[role=menuitem]:not(:disabled)')?.focus()
  }, [menu])
  const split = !!actions?.state.layout?.split
  const target = tabs.find(t => t.id === (menu || active))
  const items: MenuItem[] = []
  function add(key: TabAction, label: string, disabled = false) {
    items.push({ id: key, label, disabled, onSelect: () => {
      actions?.action(key, target?.id ?? '')
      if (key === 'reveal') onReveal?.()
    } })
  }
  if (target) {
    add('lock', target.locked ? 'Destravar aba' : 'Travar aba')
    if (target.edited) add('release', 'Liberar para substituição')
    if (canSplit && (!split || pane)) add('beside', split ? 'Mover para o outro painel' : 'Abrir ao lado')
    add('reveal', 'Revelar nos arquivos')
    add('close', 'Fechar aba', target.locked)
    add('others', 'Fechar outras abas')
    add('after', 'Fechar abas à direita')
  }
  if (actions?.state.ids.length) add('all', 'Fechar todas')
  if (actions?.state.layout?.batch) add('undo', 'Desfazer fechamento em lote')
  if (menu === '') for (const tab of allTabs ?? tabs) {
    items.push({ id: 'go-' + tab.id, label: tab.title, checked: tab.id === actions?.state.active, onSelect: () => onActivate(tab.id) })
  }
  const activeIndex = tabs.findIndex(tab => tab.id === active)
  const tabStop = tabs.some(tab => tab.id === focused) ? focused : tabs[activeIndex >= 0 ? activeIndex : 0]?.id

  function reveal(id: string) {
    const scroller = viewport.current
    const tab = elements.current.get(id)?.parentElement
    if (!scroller || !tab) return
    const frame = scroller.getBoundingClientRect()
    const rect = tab.getBoundingClientRect()
    if (rect.left < frame.left) scroller.scrollLeft += rect.left - frame.left
    else if (rect.right > frame.right) scroller.scrollLeft += rect.right - frame.right
  }

  useLayoutEffect(() => {
    if (!active) return
    reveal(active)
    if (reopenRequested.current) {
      reopenRequested.current = false
      const focus = document.activeElement
      if (focus === document.body || reopen.current?.contains(focus)) elements.current.get(active)?.focus({ preventScroll: true })
    }
  }, [active, activeIndex])

  useLayoutEffect(() => {
    const pending = closeRequested.current
    if (!pending || tabs.some(tab => tab.id === pending.id)) return
    closeRequested.current = null
    // Uma resposta assíncrona não tira o foco de quem já passou para outro controle.
    const focus = document.activeElement
    if (focus && focus !== document.body && !viewport.current?.contains(focus)) return
    const next = pending.next ? elements.current.get(pending.next) : undefined
    const target = next ?? (active ? elements.current.get(active) : undefined) ?? reopen.current?.querySelector('button')
    target?.focus({ preventScroll: true })
  }, [tabs, active])

  function close(tab: DocumentTab) {
    closeRequested.current = { id: tab.id, next: adjacentTab(tabs.map(item => item.id), tab.id) }
    onClose(tab.id)
  }

  function keyboard(event: KeyboardEvent, index: number) {
    if (actions && (event.key === 'ContextMenu' || (event.key === 'F10' && event.shiftKey))) {
      event.preventDefault()
      setMenu(tabs[index].id)
      return
    }
    if (event.ctrlKey || event.metaKey || event.shiftKey) return
    if (event.altKey) {
      const direction = event.key === 'ArrowLeft' ? -1 : event.key === 'ArrowRight' ? 1 : 0
      if (!direction || !onMove) return
      event.preventDefault()
      const target = index + direction
      if (target >= 0 && target < tabs.length) onMove(tabs[index].id, target)
      return
    }
    const next = event.key === 'ArrowLeft' ? (index + tabs.length - 1) % tabs.length
      : event.key === 'ArrowRight' ? (index + 1) % tabs.length
      : event.key === 'Home' ? 0
      : event.key === 'End' ? tabs.length - 1 : -1
    if (next >= 0) {
      event.preventDefault()
      elements.current.get(tabs[next].id)?.focus({ preventScroll: true })
    } else if (event.key === 'Delete') {
      event.preventDefault()
      close(tabs[index])
    }
  }

  if (!tabs.length && !onReopen && !split) return null
  return (
    <div className="kr-tabs" data-kurisu-caderno=""
      onDragOver={e => { if (pane && e.dataTransfer.types.includes('application/x-kurisu-tab')) e.preventDefault() }}
      onDrop={e => {
        const source = e.dataTransfer.getData('application/x-kurisu-tab')
        if (!pane || !source || tabs.some(t => t.id === source)) return
        e.preventDefault()
        actions?.moveTo(source, pane)
      }}>
      <div ref={viewport} className="kr-tabs-scroll"
        onBlur={event => {
          if (!event.currentTarget.contains(event.relatedTarget)) setFocused(null)
        }}>
        {/* Uma lista de abas só pode conter abas. Os botões de fechar ficam ao lado delas na tela e fora da lista para o leitor
            de tela: por isso ela aponta para as abas em vez de envolvê-las. */}
        {tabs.length > 0 && <div className="ds-sr-only" role="tablist" aria-label={pane ? 'Abas do Caderno · ' + (pane === 'right' ? 'direita' : 'esquerda') : 'Abas do Caderno'} aria-owns={tabs.map(tab => documentTabId(idPrefix ?? id, tab.id)).join(' ')} />}
        {tabs.map((tab, index) => {
          const selected = tab.id === active
          const status = [tab.attention && warning[tab.attention], tab.locked && 'Travada', tab.edited && 'Editada nesta sessão', tab.pending && 'Pendente'].filter(Boolean).join(', ')
          return <div className="kr-tab" key={tab.id} data-active={selected || undefined}>
            <button type="button" className="kr-tab-select" role="tab" id={documentTabId(idPrefix ?? id, tab.id)}
              ref={element => { if (element) elements.current.set(tab.id, element); else elements.current.delete(tab.id) }}
              aria-selected={selected} aria-controls={selected ? panelId : undefined} tabIndex={tab.id === tabStop ? 0 : -1}
              aria-label={[tab.title, kinds[tab.kind], status].filter(Boolean).join(', ')}
              title={status ? `${tab.title} · ${status}` : tab.title}
              aria-keyshortcuts={onMove ? 'Delete Alt+ArrowLeft Alt+ArrowRight' : 'Delete'}
              onFocus={() => { setFocused(tab.id); reveal(tab.id) }} onKeyDown={event => keyboard(event, index)}
              draggable={!!pane} onDragStart={e => e.dataTransfer.setData('application/x-kurisu-tab', tab.id)}
              onContextMenu={e => { if (actions) { e.preventDefault(); setMenu(tab.id) } }}
              onPointerDown={e => { if (actions && e.pointerType === 'touch') press.current = setTimeout(() => setMenu(tab.id), 520) }}
              onPointerUp={cancel} onPointerCancel={cancel} onPointerLeave={cancel}
              onDoubleClick={() => { if (!tab.locked) actions?.action('lock', tab.id) }}
              onClick={() => { if (!menu) onActivate(tab.id) }}>
              <Icon name={icons[tab.kind]} size={14} />
              <span className="kr-tab-title">{tab.title}</span>
              {tab.edited && <span className="kr-edited" aria-hidden="true" />}
              {tab.pending && !tab.attention && <Icon name="waiting" size={13} />}
              {tab.attention && <Icon name="warning" size={13} className="kr-tab-warning" />}
            </button>
            {tab.locked ? <IconButton icon="blocked" size={14} className="kr-tab-close" label={'Destravar ' + tab.title}
              onClick={() => actions?.action('lock', tab.id)} /> : <IconButton icon="close" size={14} className="kr-tab-close" label={`Fechar ${tab.title}`} tabIndex={-1}
              onClick={() => close(tab)} />}
          </div>
        })}
      </div>
      {onReopen && <span className="kr-tabs-reopen" ref={reopen}>
        <IconButton icon="undo" size={16} label="Reabrir aba fechada" onClick={() => {
          reopenRequested.current = true
          onReopen()
        }} />
      </span>}
      {actions && (split || (canSplit && active)) && <IconButton icon={split ? 'detail-close' : 'detail-panel'} size={16}
        label={split ? 'Unir painéis' : 'Dividir tela'} onClick={actions.toggle} />}
      {actions && <span className="kr-menu" ref={anchor}>
        <IconButton icon="more" label="Gerenciar abas" aria-expanded={menu !== null} onClick={() => setMenu(menu === null ? '' : null)} />
        {menu !== null && <Menu className="ds-menu-r" label={target ? 'Abas · ' + target.title : 'Abas'} items={items} onClose={() => setMenu(null)} />}
      </span>}
    </div>
  )
}
