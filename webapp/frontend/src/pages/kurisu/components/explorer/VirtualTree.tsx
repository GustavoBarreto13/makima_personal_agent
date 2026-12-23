import { clickIntent, type OpenIntent } from '../../lib/tabLayout'
// Árvore virtualizada e acessível: com 10.000 arquivos, só as linhas à vista (e algumas de folga) existem na página.
//
// Teclado: o foco fica no contêiner e `aria-activedescendant` aponta a linha atual. Assim o foco nunca se perde quando
// uma linha sai da tela e é removida. Setas, Home/End, Enter/Espaço, letras (pula para o nome) e Shift+F10 (menu).
// Arrastar: feito aqui, e não com o dnd-kit, porque a linha arrastada some da página ao rolar para longe.

import { useCallback, useEffect, useImperativeHandle, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type KeyboardEvent, type PointerEvent as RPointerEvent, type ReactNode, type Ref } from 'react'
import { createPortal } from 'react-dom'
import { usePortalRoot } from '../../../../design'
import type { TreeRow } from '../../lib/explorer'
import type { DropZone } from '../../lib/treeDnd'

/** Linhas a mais desenhadas acima e abaixo da área visível, para a rolagem rápida não mostrar vazio. */
const OVERSCAN = 10
/** Respiro entre Favoritos e a árvore, onde fica o divisor. */
const GAP = 16
/** Distância da borda (px) em que arrastar faz a lista rolar sozinha. */
const EDGE = 36

export interface TreeHandle { focus: () => void; reveal: (keys: string[]) => void }
export interface DropHint { key: string; zone: DropZone }

interface Props {
  ref?: Ref<TreeHandle>
  label: string
  rows: TreeRow[]
  /** Altura de cada linha: 28 px com mouse, 44 px com toque. */
  rowHeight: number
  /** Nota, pasta ou tag aberta: linha destacada. */
  isSelected: (row: TreeRow) => boolean
  onActivate: (row: TreeRow, intent?: OpenIntent) => void
  onToggle: (row: TreeRow) => void
  /** Abre o menu da linha no ponto dado (coordenadas da janela). */
  onMenu: (row: TreeRow, at: { x: number; y: number }) => void
  /** Alt+↑ / Alt+↓: reordena sem arrastar. */
  onShift?: (row: TreeRow, dir: -1 | 1) => void
  canDrag?: (row: TreeRow) => boolean
  /** Onde cairia (`rel` = 0 no topo da linha, 1 no fundo). `null` = não pode soltar aqui. */
  dropAt?: (drag: TreeRow, over: TreeRow | null, rel: number) => DropHint | null
  onDrop?: (drag: TreeRow, over: TreeRow | null, rel: number) => void
  children: (row: TreeRow) => ReactNode
}

export function VirtualTree({ ref, label, rows, rowHeight, isSelected, onActivate, onToggle, onMenu, onShift, canDrag, dropAt, onDrop, children }: Props) {
  const box = useRef<HTMLDivElement>(null)
  // O vidro da lateral prende elementos `fixed` dentro dela; o rótulo que segue o ponteiro vai para a raiz do app.
  const portal = usePortalRoot()
  const [view, setView] = useState({ top: 0, height: 600 })
  const [activeKey, setActiveKey] = useState<string | null>(null)
  const [drag, setDrag] = useState<{ row: TreeRow; x: number; y: number; hint: DropHint | null } | null>(null)

  // Favoritos vem sempre no começo; dali para baixo as linhas descem GAP px para caber o divisor.
  const favs = useMemo(() => { const i = rows.findIndex((r) => r.kind !== 'favorites' && r.kind !== 'favorite'); return i < 0 ? rows.length : i }, [rows])
  const topOf = useCallback((i: number) => i * rowHeight + (favs > 0 && i >= favs ? GAP : 0), [rowHeight, favs])
  const indexAt = useCallback((y: number) => Math.floor((favs > 0 && y >= favs * rowHeight ? Math.max(favs * rowHeight, y - GAP) : y) / rowHeight), [favs, rowHeight])
  const total = topOf(rows.length)
  const indexOf = useMemo(() => new Map(rows.map((r, i) => [r.key, i])), [rows])
  const active = activeKey !== null ? indexOf.get(activeKey) : undefined

  useLayoutEffect(() => {
    const el = box.current
    if (!el) return
    const measure = () => setView((v) => (el.clientHeight && el.clientHeight !== v.height ? { ...v, height: el.clientHeight } : v))
    measure()
    const ro = new ResizeObserver(measure)
    ro.observe(el)
    return () => ro.disconnect()
  }, [])

  // Marca por um instante que a lista mudou (abriu pasta, chegou nota): só aí as linhas novas surgem com fade.
  useLayoutEffect(() => {
    const el = box.current
    if (!el) return
    el.dataset.changed = ''
    const t = setTimeout(() => delete el.dataset.changed, 300)
    return () => clearTimeout(t)
  }, [rows])

  /** Rola o mínimo para a linha ficar inteira à vista. */
  const scrollTo = useCallback((i: number) => {
    const el = box.current
    if (!el) return
    const top = topOf(i)
    if (top < el.scrollTop) el.scrollTop = top
    else if (top + rowHeight > el.scrollTop + el.clientHeight) el.scrollTop = top + rowHeight - el.clientHeight
  }, [topOf, rowHeight])

  useImperativeHandle(ref, () => ({
    focus: () => box.current?.focus({ preventScroll: true }),
    // A nota pode estar em dois lugares (Favoritos e árvore): se um deles já está à vista, a lista não se mexe.
    reveal: (keys) => {
      const el = box.current
      const at = keys.map((key) => indexOf.get(key)).filter((i): i is number => i !== undefined)
      if (!el || !at.length) return
      setActiveKey(rows[at[0]].key)
      if (!at.some((i) => topOf(i) >= el.scrollTop && topOf(i) + rowHeight <= el.scrollTop + el.clientHeight)) scrollTo(at[0])
    },
  }), [indexOf, rows, topOf, rowHeight, scrollTo])

  const go = (i: number) => { const n = Math.max(0, Math.min(rows.length - 1, i)); if (rows[n]) { setActiveKey(rows[n].key); scrollTo(n) } }

  // ── teclado (padrão ARIA "tree") ──
  const typed = useRef({ text: '', at: 0 })
  const onKeyDown = (e: KeyboardEvent) => {
    if (e.target !== e.currentTarget) return
    const i = active ?? Math.max(0, rows.findIndex(isSelected))
    const row = rows[i]
    if (!row) return
    const { key } = e
    if (e.altKey && (key === 'ArrowUp' || key === 'ArrowDown')) onShift?.(row, key === 'ArrowUp' ? -1 : 1)
    else if (e.ctrlKey || e.metaKey || e.altKey) return
    else if (key === 'ArrowDown') go(active === undefined ? i : i + 1)
    else if (key === 'ArrowUp') go(i - 1)
    else if (key === 'Home') go(0)
    else if (key === 'End') go(rows.length - 1)
    else if (key === 'PageDown') go(i + Math.floor(view.height / rowHeight))
    else if (key === 'PageUp') go(i - Math.floor(view.height / rowHeight))
    else if (key === 'ArrowRight') { if (row.expanded === false) onToggle(row); else if (row.expanded && rows[i + 1]?.parentKey === row.key) go(i + 1) }
    else if (key === 'ArrowLeft') { if (row.expanded) onToggle(row); else if (row.parentKey) go(indexOf.get(row.parentKey) ?? i) }
    else if (key === 'Enter' || key === ' ') { setActiveKey(row.key); onActivate(row) }
    else if (key === 'ContextMenu' || (key === 'F10' && e.shiftKey)) {
      const r = box.current!.getBoundingClientRect()
      onMenu(row, { x: r.left + 40, y: r.top + topOf(i) - box.current!.scrollTop + rowHeight })
    } else if (key.length === 1) {
      // Letras digitadas em sequência formam o começo do nome procurado.
      typed.current = { text: (e.timeStamp - typed.current.at < 700 ? typed.current.text : '') + key.toLowerCase(), at: e.timeStamp }
      const { text } = typed.current
      const from = text.length === 1 ? i + 1 : i
      const hit = rows.findIndex((_, n) => rows[(from + n) % rows.length].label.toLowerCase().startsWith(text))
      if (hit >= 0) go((from + hit) % rows.length)
    } else return
    // Letra tratada aqui não pode disparar também um atalho global (N = nova nota, "g h" = Início).
    e.preventDefault(); e.stopPropagation(); e.nativeEvent.stopImmediatePropagation()
  }

  // ── arrastar ──
  const dragRef = useRef(drag)
  dragRef.current = drag
  // Os ouvintes ficam no documento durante o gesto; esta referência entrega a eles a versão mais nova destas funções.
  const live = useRef({ rows, indexAt, topOf, rowHeight, dropAt, onDrop })
  live.current = { rows, indexAt, topOf, rowHeight, dropAt, onDrop }
  const stop = useRef<(() => void) | null>(null)
  const suppressClick = useRef(false)
  useEffect(() => () => stop.current?.(), [])

  const under = (y: number): { over: TreeRow | null; rel: number } => {
    const l = live.current
    const py = y - box.current!.getBoundingClientRect().top + box.current!.scrollTop
    const i = l.indexAt(py)
    return { over: l.rows[i] ?? null, rel: (py - l.topOf(i)) / l.rowHeight }
  }

  const onPointerDown = (e: RPointerEvent, row: TreeRow) => {
    suppressClick.current = false
    if (e.button !== 0 || !canDrag?.(row) || (e.target as Element).closest('button')) return
    const start = { x: e.clientX, y: e.clientY }
    const touch = e.pointerType === 'touch'
    let on = false
    let last = start
    let frame = 0
    const update = () => {
      const { over, rel } = under(last.y)
      setDrag({ row, ...last, hint: live.current.dropAt?.(row, over, rel) ?? null })
    }
    // Perto da borda a lista rola sozinha, para alcançar pastas fora da tela.
    const tick = () => {
      const el = box.current
      if (!el) return
      const r = el.getBoundingClientRect()
      const dy = last.y < r.top + EDGE ? -1 : last.y > r.bottom - EDGE ? 1 : 0
      if (dy) { el.scrollTop += dy * 9; update() }
      frame = requestAnimationFrame(tick)
    }
    const begin = () => { on = true; suppressClick.current = true; update(); frame = requestAnimationFrame(tick) }
    // Toque: segurar 250 ms começa a arrastar; mexer antes disso é rolar a lista.
    const hold = touch ? setTimeout(begin, 250) : undefined
    const end = () => {
      clearTimeout(hold); cancelAnimationFrame(frame)
      document.removeEventListener('pointermove', move); document.removeEventListener('pointerup', up)
      document.removeEventListener('pointercancel', end); document.removeEventListener('touchmove', noScroll)
      document.removeEventListener('keydown', esc, true)
      stop.current = null
      setDrag(null)
    }
    const move = (ev: PointerEvent) => {
      last = { x: ev.clientX, y: ev.clientY }
      if (on) { update(); return }
      const far = Math.hypot(last.x - start.x, last.y - start.y) > 5
      if (far && touch) end(); else if (far) begin()
    }
    const up = () => {
      const hint = on && dragRef.current?.hint
      const { over, rel } = under(last.y)
      end()
      if (hint) live.current.onDrop?.(row, over, rel)
    }
    const noScroll = (ev: TouchEvent) => { if (on) ev.preventDefault() }
    const esc = (ev: globalThis.KeyboardEvent) => { if (ev.key === 'Escape' && on) { ev.stopPropagation(); end() } }
    document.addEventListener('pointermove', move); document.addEventListener('pointerup', up)
    document.addEventListener('pointercancel', end); document.addEventListener('touchmove', noScroll, { passive: false })
    document.addEventListener('keydown', esc, true)
    stop.current = end
  }

  const first = Math.max(0, indexAt(view.top) - OVERSCAN)
  const last = Math.min(rows.length, indexAt(view.top + view.height) + OVERSCAN)
  const shown = rows.slice(first, last).map((row, i) => [row, first + i] as const)
  // A linha atual existe sempre na página, mesmo fora da vista: `aria-activedescendant` precisa apontar para algo real.
  if (active !== undefined && (active < first || active >= last)) shown.push([rows[active], active])
  const idOf = (key: string) => `kr-x-${key}`

  return (
    <div ref={box} className="kr-x-scroll" role="tree" aria-label={label} tabIndex={0} data-dragging={drag ? '' : undefined}
      aria-activedescendant={active !== undefined ? idOf(rows[active].key) : undefined}
      onKeyDown={onKeyDown} onScroll={(e) => { const top = e.currentTarget.scrollTop; setView((v) => ({ ...v, top })) }}
      onFocus={(e) => { if (e.target === e.currentTarget && active === undefined) setActiveKey((rows.find(isSelected) ?? rows[0])?.key ?? null) }}>
      <div className="kr-x-canvas" role="presentation" style={{ height: total }}>
        {favs > 0 && <span className="kr-x-rule" style={{ top: favs * rowHeight + GAP / 2 }} />}
        {shown.map(([row, i]) => (
          <div key={row.key} id={idOf(row.key)} role="treeitem" className="kr-x-row" aria-label={row.label} title={row.path || undefined}
            aria-level={row.depth + 1} aria-posinset={row.pos} aria-setsize={row.size} aria-expanded={row.expanded} aria-selected={isSelected(row)}
            data-kind={row.kind} data-tone={row.tone} data-active={row.key === activeKey ? '' : undefined}
            data-drop={drag?.hint?.key === row.key ? drag.hint.zone : undefined} data-moving={drag?.row.key === row.key ? '' : undefined}
            style={{ height: rowHeight, transform: `translateY(${topOf(i)}px)`, '--d': row.depth } as CSSProperties}
            onPointerDown={(e) => onPointerDown(e, row)}
            onAuxClick={e => { if (e.button === 1 && row.file) onActivate(row, clickIntent(e)) }}
            onClick={e => { if (suppressClick.current) { suppressClick.current = false; return } setActiveKey(row.key); onActivate(row, clickIntent(e)) }}
            onContextMenu={(e) => { e.preventDefault(); if (!dragRef.current) { setActiveKey(row.key); onMenu(row, { x: e.clientX, y: e.clientY }) } }}>
            {children(row)}
          </div>
        ))}
      </div>
      {drag && portal && createPortal(<div className="kr-x-ghost" data-ok={drag.hint ? '' : undefined} aria-hidden="true" style={{ left: drag.x + 12, top: drag.y + 8 }}>{drag.row.label}</div>, portal)}
    </div>
  )
}
