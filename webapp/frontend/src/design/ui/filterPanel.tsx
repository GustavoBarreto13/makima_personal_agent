// Filtros ao lado da lista: o padrão de TODA lista filtrável da Makima (spec 110).
//   useFilterPanel     aberto ou fechado (lembrado por agente) e se cabe a coluna ou vira folha
//   FilterBar          a linha: chip Filtros · N, cada filtro ligado com x, quantos itens aparecem, Limpar
//   FilterSplit        a lista e, à direita, o painel; em área estreita, uma folha
//   FilterGroup        um grupo que abre e fecha, com as opções e quantos itens cada uma traria
//   CollectionFilters  os grupos prontos a partir do esquema da coleção
// Tela com barra comum usa `CollectionLayout` (collection.tsx), que já junta tudo. As peças soltas são para telas com barra própria.

import { useCallback, useId, useMemo, useRef, useState, type ReactNode, type RefObject } from 'react'
import { BUCKET_LABEL, facetOptions, type CollectionSchema, type DateBucket } from '../core/collection'
import type { UseCollection } from '../headless/useCollection'
import { usePrefs } from '../headless/usePrefs'
import { Icon } from './Icon'
import { Collapse } from './motion'
import { Sheet } from './overlay'
import { Button, Chip, IconButton, Toggle } from './primitives'
import { RateInput } from './rating'

// Abaixo desta largura (px) a coluna espremeria a lista: o painel vira folha. Mede a ÁREA DA LISTA, não a janela.
const NARROW = 720
// Quantas opções um grupo mostra antes do "Mais N", e a partir de quantas aparece a busca.
const FIRST = 5
const SEARCH_FROM = 8

// ── estado ───────────────────────────────────────────────────────────────────

export interface FilterPanel {
  open: boolean
  /** A área da lista é estreita: o painel abre como folha. */
  narrow: boolean
  toggle: () => void
  close: () => void
  /** Vai no elemento medido (o `FilterSplit` já liga). */
  measure: (el: HTMLElement | null) => (() => void) | undefined
  /** O chip que abre o painel: recebe o foco de volta ao fechar. */
  trigger: RefObject<HTMLButtonElement | null>
}

/**
 * Abre e fecha o painel de filtros. Começa fechado (menos coisa na tela) e lembra a escolha por agente.
 *
 * @param scope escopo da coleção (`kaguya:list:12`): o que vem antes dos dois-pontos é o agente.
 * @param narrowAt largura (px) em que a coluna vira folha; maior em tela que já tem duas colunas (ex.: lista + leitura).
 */
export function useFilterPanel(scope: string, narrowAt = NARROW): FilterPanel {
  const [prefs, setPrefs] = usePrefs(`filters.${scope.split(':')[0]}`, { open: false })
  const [narrow, setNarrow] = useState(false)
  // A folha cobre a tela, então nunca é lembrada: abrir a página já coberta atrapalharia.
  const [sheet, setSheet] = useState(false)
  const trigger = useRef<HTMLButtonElement>(null)
  // Mede assim que o elemento entra na página, mesmo que ele só apareça depois do "Carregando…".
  const measure = useCallback((el: HTMLElement | null) => {
    if (!el) return
    const read = (width: number) => { if (width > 0) setNarrow(width < narrowAt) }
    read(el.clientWidth)
    if (typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver((entries) => read(entries[0]?.contentRect.width ?? 0))
    ro.observe(el)
    return () => ro.disconnect()
  }, [narrowAt])
  const open = narrow ? sheet : prefs.open
  const set = (next: boolean) => (narrow ? setSheet(next) : setPrefs({ open: next }))
  return {
    open, narrow, measure, trigger,
    toggle: () => set(!open),
    // A folha devolve o foco sozinha; na coluna, sem isto o foco se perderia junto com o botão de fechar.
    close: () => { set(false); if (!narrow) trigger.current?.focus() },
  }
}

// ── a linha do que está ligado ───────────────────────────────────────────────

/** Um filtro ligado, pronto para tirar. */
export interface FilterChip { key: string; label: string; onRemove: () => void }

export interface FilterBarProps {
  panel: FilterPanel
  chips: FilterChip[]
  /** "12 de 92 tarefas". */
  count?: string
  onClear: () => void
  /** Outras ações da linha (ex.: Salvar filtro). */
  children?: ReactNode
}

/** A linha dos filtros: abrir o painel, ver e tirar cada um, quantos itens aparecem e limpar. */
export function FilterBar({ panel, chips, count, onClear, children }: FilterBarProps) {
  return (
    <div className="ds-fbar" role="group" aria-label="Filtros ligados">
      <Chip ref={panel.trigger} icon="filter" on={panel.open || chips.length > 0} aria-pressed={undefined} aria-expanded={panel.open} onClick={panel.toggle}>
        Filtros{chips.length > 0 ? ` · ${chips.length}` : ''}
      </Chip>
      {chips.map((chip) => (
        <span key={chip.key} className="ds-fchip">
          <span className="ds-fchip-l">{chip.label}</span>
          <button type="button" aria-label={`Remover filtro ${chip.label}`} onClick={chip.onRemove}><Icon name="close" size={10} /></button>
        </span>
      ))}
      {count && <span className="ds-fcount" aria-live="polite">{count}</span>}
      {chips.length > 0 && <button type="button" className="ds-flink" onClick={onClear}>Limpar</button>}
      {children}
    </div>
  )
}

/** Um botão de texto para a linha dos filtros. */
export function FilterLink({ onClick, children }: { onClick: () => void; children: ReactNode }) {
  return <button type="button" className="ds-flink" onClick={onClick}>{children}</button>
}

// ── a lista com o painel ao lado ─────────────────────────────────────────────

export interface FilterSplitProps {
  panel: FilterPanel
  /** Os grupos (`CollectionFilters` ou `FilterGroup`). */
  filters: ReactNode
  /** Botão da folha: "Ver 12 tarefas". */
  action: string
  className?: string
  children: ReactNode
}

/** A lista e, à direita, o painel aberto. Em área estreita, o painel é uma folha com o botão "Ver N". */
export function FilterSplit({ panel, filters, action, className, children }: FilterSplitProps) {
  const side = panel.open && !panel.narrow
  return (
    <div ref={panel.measure} className={`ds-filters${className ? ` ${className}` : ''}`} data-open={side}>
      {/* Vem antes da lista no código para o Tab ir do chip direto ao painel; na tela, o CSS põe à direita. */}
      {side && (
        <aside className="ds-filters-side ds-panel ds-glass" aria-label="Filtros" onKeyDown={(e) => { if (e.key === 'Escape') { e.stopPropagation(); panel.close() } }}>
          <header><h3>Filtros</h3><IconButton icon="close" size={14} label="Fechar os filtros" onClick={panel.close} /></header>
          {filters}
        </aside>
      )}
      <div className="ds-filters-main">{children}</div>
      {panel.open && panel.narrow && (
        <Sheet title="Filtros" onClose={panel.close} footer={<Button variant="primary" onClick={panel.close}>{action}</Button>}>
          <div className="ds-filters-sheet">{filters}</div>
        </Sheet>
      )}
    </div>
  )
}

// ── um grupo ─────────────────────────────────────────────────────────────────

export interface FilterOption {
  value: string
  label: string
  /** Quantos itens a opção traria agora. Sem número, a tela não sabe contar. Zero esconde a opção, a não ser que esteja marcada. */
  count?: number
}

export interface FilterGroupProps {
  label: string
  options?: FilterOption[]
  selected?: string[]
  onToggle?: (value: string) => void
  /** Uma escolha por vez (bolinha no lugar da caixa). */
  single?: boolean
  /** "Todas, menos as marcadas": aparece só depois de marcar algo. */
  minus?: { on: boolean; onChange: (on: boolean) => void }
  /** Texto com o grupo fechado. Padrão: o que está marcado. */
  summary?: string
  startOpen?: boolean
  /** Controle próprio, depois das opções (ex.: estrelas). */
  children?: ReactNode
}

/** Um grupo do painel: abre e fecha; fechado, mostra o que está marcado. */
export function FilterGroup({ label, options = [], selected = [], onToggle, single, minus, summary, startOpen = false, children }: FilterGroupProps) {
  const [open, setOpen] = useState(startOpen)
  const [all, setAll] = useState(false) // "Mais N" já tocado?
  const [q, setQ] = useState('')
  const id = useId()
  const on = (value: string) => selected.includes(value)
  // Opção que não traria nada só ocupa espaço. Marcada, ela fica: é por ela que se volta atrás.
  const useful = options.filter((o) => o.count !== 0 || on(o.value))
  const needle = q.trim().toLowerCase()
  const shown = needle ? useful.filter((o) => o.label.toLowerCase().includes(needle)) : useful.filter((o, i) => all || i < FIRST || on(o.value))
  const hidden = needle ? 0 : useful.length - shown.length
  const chosen = options.filter((o) => on(o.value)).map((o) => o.label).join(', ')
  const closed = summary ?? (minus?.on && chosen ? `menos ${chosen}` : chosen)
  return (
    <section className="ds-fsec">
      <button type="button" className="ds-fsec-h" aria-expanded={open} aria-controls={id} onClick={() => setOpen((v) => !v)}>
        <b>{label}</b>
        {!open && closed && <span className="ds-fsec-v">{closed}</span>}
        <Icon name="down" size={14} className="ds-fsec-i" />
      </button>
      <Collapse open={open} id={id}>
        <div className="ds-fopts" role={single ? 'radiogroup' : 'group'} aria-label={label}>
          {useful.length > SEARCH_FROM && (
            <label className="ds-search"><Icon name="search" size={14} /><input type="search" value={q} placeholder="Buscar opção" aria-label={`Buscar em ${label}`} autoComplete="off" onChange={(e) => setQ(e.target.value)} /></label>
          )}
          {shown.map((o) => (
            <button key={o.value} type="button" role={single ? 'radio' : 'checkbox'} aria-checked={on(o.value)} className="ds-fopt" onClick={() => onToggle?.(o.value)}>
              <span className="ds-fopt-b" aria-hidden="true">{on(o.value) && !single && <Icon name="check" size={12} />}</span>
              <span className="ds-fopt-l">{o.label}</span>{' '}
              {o.count !== undefined && <span className="ds-fopt-n">{o.count}</span>}
            </button>
          ))}
          {hidden > 0 && <button type="button" className="ds-flink" onClick={() => setAll(true)}>Mais {hidden}</button>}
          {needle && shown.length === 0 && <p className="ds-hint">Nenhuma opção com esse nome.</p>}
          {/* Grupo aberto sem nenhuma opção útil: diz o porquê, em vez de ficar em branco. */}
          {!needle && options.length > 0 && useful.length === 0 && <p className="ds-hint">Nada aqui com os outros filtros.</p>}
          {minus && chosen && (
            <div className="ds-fminus"><span>Todas, menos {selected.length === 1 ? 'a marcada' : 'as marcadas'}</span><Toggle label={`${label}: todas, menos as marcadas`} checked={minus.on} onChange={minus.onChange} /></div>
          )}
          {children}
        </div>
      </Collapse>
    </section>
  )
}

// ── os grupos de uma coleção ─────────────────────────────────────────────────

export interface CollectionFiltersProps<T> {
  schema: CollectionSchema<T>
  c: UseCollection<T>
  /** A lista inteira, sem filtro: é dela que saem as opções e as contagens. */
  items: T[]
  /** Quantos grupos já vêm abertos. */
  startOpen?: number
  /** O que mais couber no fim do painel (ex.: regras avançadas). */
  children?: ReactNode
}

/** Os grupos do painel, na ordem do esquema. Os de liga e desliga ficam juntos no fim, em "Mais". */
export function CollectionFilters<T>({ schema, c, items, startOpen = 2, children }: CollectionFiltersProps<T>) {
  const options = useMemo(() => facetOptions(schema, c.state, items), [schema, c.state, items])
  const picked = (id: string) => Object.entries(c.state.facets[id]?.values ?? {}).filter(([, on]) => on).map(([v]) => v)
  // Opção que todos os itens têm, ou nenhum, não separa nada: o grupo só aparece se alguma opção separa, ou se já está em uso.
  const splits = (id: string) => options[id].some((o) => o.total > 0 && o.total < items.length)
  const groups = schema.facets.filter((f) => {
    if (f.kind === 'flag') return false
    if (f.kind === 'range') return !!c.state.facets[f.id]?.min || items.some((i) => f.get(i) !== null)
    if (f.kind === 'dateRange') return f.counts === false || c.state.facets[f.id]?.bucket !== f.defaultBucket || splits(f.id)
    return picked(f.id).length > 0 || splits(f.id)
  })
  const flags = schema.facets.filter((f) => f.kind === 'flag' && (c.state.facets[f.id]?.flag || splits(f.id)))
  if (!groups.length && !flags.length && !children) return <p className="ds-hint">Nada para filtrar aqui ainda.</p>
  return (
    <>
      {groups.map((f, i) => {
        const base = { label: f.label, startOpen: i < startOpen }
        const v = c.state.facets[f.id] ?? {}
        switch (f.kind) {
          case 'dateRange': {
            const bucket = v.bucket ?? f.defaultBucket
            // "Tudo" e o período padrão ficam sempre à vista: são o caminho de volta.
            const list = options[f.id].map((o) => ({ value: o.value, label: o.label, count: f.counts === false ? undefined : o.value === 'all' || o.value === f.defaultBucket ? o.count || undefined : o.count }))
            return <FilterGroup key={f.id} {...base} single options={list} selected={[bucket]} summary={bucket === f.defaultBucket ? '' : BUCKET_LABEL[bucket]} onToggle={(b) => c.setBucket(f.id, b as DateBucket)} />
          }
          case 'range':
            return (
              <FilterGroup key={f.id} {...base} summary={v.min ? `a partir de ${v.min.toLocaleString('pt-BR')}` : ''}>
                <div className="ds-frange">
                  {f.display === 'stars'
                    ? <RateInput value={v.min ?? 0} onChange={(m) => c.setMin(f.id, m)} label={`${f.label} mínima`} />
                    : <><input type="range" min={f.min} max={f.max} step={f.step} value={v.min ?? f.min} aria-label={`${f.label} mínima`} onChange={(e) => c.setMin(f.id, Number(e.target.value))} /><output>{(v.min ?? f.min).toLocaleString('pt-BR')}</output></>}
                </div>
              </FilterGroup>
            )
          default: {
            const minus = f.kind === 'tags' || (f.kind === 'enum' && f.excludable) ? { on: v.mode === 'nothas', onChange: (on: boolean) => c.setTagMode(f.id, on ? 'nothas' : 'has') } : undefined
            return <FilterGroup key={f.id} {...base} options={options[f.id]} selected={picked(f.id)} onToggle={(o) => c.toggleValue(f.id, o)} minus={minus} />
          }
        }
      })}
      {flags.length > 0 && (
        <FilterGroup
          label={groups.length ? 'Mais' : 'Mostrar'} startOpen={groups.length < startOpen}
          options={flags.map((f) => ({ value: f.id, label: f.label, count: options[f.id][0].count }))}
          selected={flags.filter((f) => c.state.facets[f.id]?.flag).map((f) => f.id)}
          onToggle={(id) => c.setFlag(id, !c.state.facets[id]?.flag)}
        />
      )}
      {children}
    </>
  )
}
