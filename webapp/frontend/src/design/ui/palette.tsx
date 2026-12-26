// CommandPalette (Ctrl+K) — comandos de todos os provedores registrados + busca de itens do domínio.
// Padrão ARIA combobox: o foco fica no campo; ↑/↓ movem a seleção; Enter executa; Esc fecha.

import { useEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { filterCommands, useProviders, type Command, type SearchResult } from '../headless/commands'
import { usePresence } from '../headless/motion'
import { readJSON, writeJSON } from '../core/ports'
import { shortcutLabel, webStorage } from '../headless/web'
import { Icon } from './Icon'
import type { IconName } from './icons'
import { usePortalRoot } from './overlay'

// Uma linha da paleta, seja comando (de um provedor) ou resultado de busca (item do domínio).
interface Row {
  id: string
  group: string
  label: string
  icon?: string
  shortcut?: string
  run: () => void
}

// Últimos comandos usados neste aparelho, para repetir sem procurar. Só comandos: resultado de busca pode ser dado privado.
const RECENT_KEY = 'ds:palette:recent'
const RECENT_MAX = 4
const readRecent = (): string[] => readJSON<{ ids: string[] }>(webStorage, RECENT_KEY, { ids: [] }).ids
/** Teto de itens achados: a lista rola, mas não pode virar um catálogo. */
const MAX_FOUND = 40

// Provedores informam o ícone como texto; aqui vira o tipo do catálogo (padrão: ícone de comando).
const asIcon = (n?: string): IconName => (n as IconName | undefined) ?? 'command'

/** Paleta Ctrl+K: junta comandos e buscas de todos os provedores registrados (cada shell registra os seus). */
export function CommandPalette({ open, onClose }: { open: boolean; onClose: () => void }) {
  const providers = useProviders()
  const root = usePortalRoot()
  const [q, setQ] = useState('')
  // Índice da linha selecionada (o foco fica no campo de busca; a seleção é só visual + `aria-activedescendant`).
  const [active, setActive] = useState(0)
  const inputRef = useRef<HTMLInputElement>(null)
  const listRef = useRef<HTMLDivElement>(null)
  // A caixa some do DOM no mesmo render em que `open` vira false; o portal fica, então ele serve para ler a duração.
  const rootRef = useRef<Element | null>(null)
  rootRef.current = root
  const pres = usePresence(open, rootRef)

  // Ao abrir: limpa a busca e foca o campo (o `setTimeout` espera o elemento existir no DOM).
  useEffect(() => {
    if (open) { setQ(''); setActive(0); setTimeout(() => inputRef.current?.focus(), 0) }
  }, [open])

  const rows: Row[] = useMemo(() => {
    const all: Command[] = providers.flatMap((p) => p.commands ?? [])
    // Um comando que não existe nesta tela simplesmente não aparece entre os recentes.
    const recent: Row[] = !open || q.trim() ? [] : readRecent()
      .map((id) => all.find((c) => c.id === id)).filter((c): c is Command => !!c)
      .map((c) => ({ id: `h-${c.id}`, group: 'Recentes', label: c.label, icon: c.icon, shortcut: c.shortcut, run: c.run }))
    const cmds: Row[] = filterCommands(all, q).map((c) => ({ id: `c-${c.id}`, group: c.group ?? 'Comandos', label: c.label, icon: c.icon, shortcut: c.shortcut, run: c.run }))
    const items: SearchResult[] = q.trim() ? providers.flatMap((p) => (p.search ? p.search(q.trim()) : [])) : []
    // O agente aberto e a busca de todos os agentes podem achar o mesmo item: ele aparece uma vez, no primeiro grupo que o trouxe.
    const groups = [...new Set(items.map((r) => r.group))]
    const found: Row[] = [...new Map([...items].reverse().map((r) => [r.id, r])).values()].reverse()
      .sort((a, b) => groups.indexOf(a.group) - groups.indexOf(b.group)).slice(0, MAX_FOUND)
      .map((r) => ({ id: `r-${r.id}`, group: r.group, label: r.label, icon: r.icon, run: r.run }))
    // Resultados do domínio primeiro, comandos depois; agentes por último (são navegação).
    const order = (g: string) => (g === 'Comandos' ? 1 : g === 'Agentes' ? 2 : 0)
    return [...recent, ...[...found, ...cmds].sort((a, b) => order(a.group) - order(b.group))]
  }, [providers, q, open])

  // Se a lista encolher (digitou mais), a seleção não pode ficar além do fim.
  useEffect(() => { setActive((a) => Math.min(a, Math.max(0, rows.length - 1))) }, [rows.length])
  // Mantém a linha selecionada visível ao navegar com as setas numa lista longa.
  useEffect(() => { listRef.current?.querySelector('[aria-selected="true"]')?.scrollIntoView?.({ block: 'nearest' }) }, [active])

  // Só some do DOM depois da animação de saída (`pres.show`); sem raiz de portal não há onde desenhar.
  if (!pres.show || !root) return null

  // Fecha antes de executar: o comando pode abrir outro modal e não deve competir com a paleta.
  const run = (r?: Row) => {
    if (!r) return
    if (!r.id.startsWith('r-')) {
      const id = r.id.slice(2) // tira o prefixo da linha (`c-` ou `h-`)
      writeJSON(webStorage, RECENT_KEY, { ids: [id, ...readRecent().filter((x) => x !== id)].slice(0, RECENT_MAX) })
    }
    onClose()
    r.run()
  }
  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === 'ArrowDown') { e.preventDefault(); setActive((a) => Math.min(rows.length - 1, a + 1)) }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setActive((a) => Math.max(0, a - 1)) }
    else if (e.key === 'Enter') { e.preventDefault(); run(rows[active]) }
    else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); onClose() }
  }

  // Mostra o título do grupo só na primeira linha de cada grupo.
  let lastGroup = ''
  return createPortal(
    <div className={`ds-ov ds-pal${pres.closing ? ' ds-closing' : ''}`} onKeyDown={onKey}>
      <div className="ds-ov-s" onClick={onClose} />
      <div className="ds-pal-box" role="dialog" aria-modal="true" aria-label="Paleta de comandos">
        <div className="ds-pal-in">
          <Icon name="search" size={18} />
          <input
            ref={inputRef}
            value={q}
            onChange={(e) => { setQ(e.target.value); setActive(0) }}
            placeholder="Digite um comando ou busque um item…"
            autoComplete="off"
            role="combobox"
            aria-expanded="true"
            aria-controls="ds-pal-list"
            aria-activedescendant={rows[active] ? `ds-pal-${rows[active].id}` : undefined}
            aria-label="Buscar comandos e itens"
          />
        </div>
        <div className="ds-pal-l" id="ds-pal-list" role="listbox" ref={listRef}>
          {rows.length === 0 && <div className="ds-empty" style={{ border: 0, padding: 28 }}><p>Nada encontrado para “{q}”.</p></div>}
          {rows.map((r, i) => {
            const head = r.group !== lastGroup ? <div className="ds-pal-g ds-mono" role="presentation">{r.group}</div> : null
            lastGroup = r.group
            return (
              <div key={r.id} role="presentation">
                {head}
                <button
                  type="button"
                  id={`ds-pal-${r.id}`}
                  role="option"
                  tabIndex={-1}
                  aria-selected={i === active}
                  className="ds-pal-i"
                  onMouseMove={() => setActive(i)}
                  onClick={() => run(r)}
                >
                  <Icon name={asIcon(r.icon)} size={16} />
                  <span>{r.label}</span>
                  {r.shortcut && <kbd className="ds-kbd">{r.shortcut.includes(' ') ? r.shortcut.toUpperCase().replace(' ', ' + ') : shortcutLabel(r.shortcut)}</kbd>}
                </button>
              </div>
            )
          })}
        </div>
      </div>
    </div>,
    root,
  )
}
