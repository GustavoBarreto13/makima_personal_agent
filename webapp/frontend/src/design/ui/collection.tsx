// UI das coleções: `CollectionLayout` (barra Buscar/Agrupar/Ordenar, linha dos filtros ligados e o painel de filtros ao
// lado) e `CollectionBody` (4 estados + grupos + "mostrar mais"). Toda lista filtrável da Makima é montada com os dois.
// A lógica vive em core/collection + headless/useCollection; aqui só se desenha.

import { useState, type ReactNode } from 'react'
import type { CollectionSchema } from '../core/collection'
import { pluralize } from '../core/format'
import { useListExporter } from '../headless/exporter'
import type { UseCollection } from '../headless/useCollection'
import { EmptyState, ErrorState, LoadingState } from './feedback'
import { Icon } from './Icon'
import { CollectionFilters, FilterBar, FilterSplit, useFilterPanel, type FilterChip } from './filterPanel'
import { Menu } from './overlay'
import { Button, Chip, SegmentedControl } from './primitives'

// Modo de visualização da coleção: grade de cartões ou lista em linhas.
export type CollectionView = 'grid' | 'list'

// ── barra ────────────────────────────────────────────────────────────────────

// Propriedades da barra de ferramentas da coleção (busca, agrupar, ordenar e visualização).
interface ToolbarProps<T> {
  schema: CollectionSchema<T>
  c: UseCollection<T>
  view?: CollectionView
  onView?: (v: CollectionView) => void
  searchPlaceholder?: string
  /** Ações extras (ex.: botão de importar). */
  extra?: ReactNode
}

// Barra superior da coleção com campo de busca e menus de agrupamento/ordenação.
function Toolbar<T>({ schema, c, view, onView, searchPlaceholder = 'Buscar…', extra }: ToolbarProps<T>) {
  const [menu, setMenu] = useState<'group' | 'sort' | null>(null)
  const exporter = useListExporter()
  const groupLabel = c.state.groupBy === 'none' ? 'Nenhum' : schema.groups.find((g) => g.id === c.state.groupBy)?.label ?? 'Nenhum'
  const sortLabel = schema.sorts.find((s) => s.id === c.state.sortBy)?.label ?? ''
  return (
    <div className="ds-toolbar">
      <label className="ds-search">
        <Icon name="search" size={16} />
        <input type="search" value={c.state.q} placeholder={searchPlaceholder} aria-label={searchPlaceholder} autoComplete="off" onChange={(e) => c.setQ(e.target.value)} />
      </label>
      {schema.groups.length > 0 && (
        <div className="ds-anchor">
          <Chip on={c.state.groupBy !== 'none'} icon="group" aria-haspopup="menu" aria-expanded={menu === 'group'} onClick={() => setMenu(menu === 'group' ? null : 'group')}>
            Agrupar: {groupLabel}
          </Chip>
          {menu === 'group' && (
            <Menu
              label="Agrupar por"
              onClose={() => setMenu(null)}
              items={[{ id: 'none', label: 'Nenhum', checked: c.state.groupBy === 'none', onSelect: () => c.setGroup('none') }, ...schema.groups.map((g) => ({ id: g.id, label: g.label, checked: c.state.groupBy === g.id, onSelect: () => c.setGroup(g.id) }))]}
            />
          )}
        </div>
      )}
      <div className="ds-anchor">
        <Chip icon="sort" aria-haspopup="menu" aria-expanded={menu === 'sort'} onClick={() => setMenu(menu === 'sort' ? null : 'sort')}>
          Ordenar: {sortLabel}
        </Chip>
        {menu === 'sort' && (
          <Menu label="Ordenar por" onClose={() => setMenu(null)} items={schema.sorts.map((s) => ({ id: s.id, label: s.label, checked: c.state.sortBy === s.id, onSelect: () => c.setSort(s.id) }))} />
        )}
      </div>
      <Chip aria-label={`Ordem ${c.state.dir === 'asc' ? 'crescente' : 'decrescente'}. Clique para inverter`} title="Inverter a ordem" onClick={c.toggleDir}>
        {c.state.dir === 'asc' ? '↑' : '↓'}
      </Chip>
      {exporter && c.result.count > 0 && <Chip icon="download" aria-label="Exportar esta lista" title="Exportar esta lista" onClick={() => exporter(schema, c.result.items)} />}
      {extra}
      <span className="ds-tb-sp" />
      {view && onView && (
        <SegmentedControl
          label="Visualização"
          value={view}
          onChange={onView}
          options={[{ value: 'grid', icon: 'grid', ariaLabel: 'Grade' }, { value: 'list', icon: 'list', ariaLabel: 'Lista' }]}
        />
      )}
    </div>
  )
}

// ── a tela da coleção: barra, filtros ligados e painel ao lado ───────────────

/** "12 de 92 tarefas"; sem filtro, só "92 tarefas"; lista vazia não conta nada. */
export function countLabel(count: number, total: number, noun: [string, string]): string {
  if (total === 0) return ''
  return count === total ? pluralize(total, noun[0], noun[1]) : `${count} de ${pluralize(total, noun[0], noun[1])}`
}

/** Os filtros ligados de uma coleção, prontos para a `FilterBar`. A busca fica de fora: ela já está à vista no campo. */
export function collectionChips<T>(c: UseCollection<T>): FilterChip[] {
  return c.chips.filter((chip) => chip.facetId !== 'q').map((chip) => ({ key: `${chip.facetId}:${chip.value ?? ''}`, label: chip.label, onRemove: () => c.removeChip(chip) }))
}

export interface CollectionLayoutProps<T> extends ToolbarProps<T> {
  /** A lista inteira, sem filtro (a mesma dada ao `useCollection`): dela saem as opções e as contagens. */
  items: T[]
  noun?: [string, string]
  /** Filtros ligados que não vêm do esquema (ex.: a categoria escolhida no menu). Aparecem antes dos outros. */
  chips?: FilterChip[]
  /** Limpar próprio, quando há `chips` além dos do esquema. Precisa oferecer Desfazer. */
  onClear?: () => void
  /** Outras ações na linha dos filtros (ex.: Salvar filtro). */
  links?: ReactNode
  /** Fim do painel (ex.: regras avançadas). */
  footer?: ReactNode
  /** Conta da tela, quando a do esquema não serve. */
  count?: string
  children: ReactNode
}

/** A tela padrão de uma lista: barra, linha dos filtros ligados e a lista com o painel de filtros ao lado. */
export function CollectionLayout<T>({ schema, c, items, noun = ['item', 'itens'], chips = [], onClear = c.clearAll, links, footer, count = countLabel(c.result.count, c.result.total, noun), children, ...bar }: CollectionLayoutProps<T>) {
  const panel = useFilterPanel(schema.scope)
  const all = [...chips, ...collectionChips(c)]
  return (
    <div className="ds-coll">
      <Toolbar schema={schema} c={c} {...bar} />
      {/* Sem faceta nenhuma não há o que filtrar: fica só a contagem. */}
      {schema.facets.length > 0 || footer || all.length > 0
        ? <FilterBar panel={panel} chips={all} count={count} onClear={onClear}>{links}</FilterBar>
        : count && <p className="ds-fcount" aria-live="polite">{count}</p>}
      <FilterSplit panel={panel} action={`Ver ${pluralize(c.result.count, noun[0], noun[1])}`} filters={<CollectionFilters schema={schema} c={c} items={items} startOpen={panel.narrow ? 1 : 2}>{footer}</CollectionFilters>}>
        {children}
      </FilterSplit>
    </div>
  )
}

// ── corpo: 4 estados, grupos e paginação ─────────────────────────────────────

// Propriedades do corpo da coleção (estados de carregamento/erro/vazio, grupos e paginação).
export interface CollectionBodyProps<T> {
  c: UseCollection<T>
  view: CollectionView
  renderCard: (item: T, index: number) => ReactNode
  renderRow: (item: T, index: number) => ReactNode
  loading?: boolean
  error?: boolean
  onRetry?: () => void
  /** Texto do estado vazio por filtros. */
  emptyTitle?: string
  /** Estado vazio quando NÃO há nenhum item (convida ao primeiro registro). */
  firstRun?: ReactNode
  pageSize?: number
  /** Classe da grade (ex.: `ds-grid-poster` para pôsteres 2:3). Padrão: `ds-grid`. */
  gridClass?: string
  /** Cabeçalho de cada grupo. Padrão: o título do grupo e a contagem. */
  renderGroupHeader?: (key: string, count: number) => ReactNode
}

// Corpo da coleção que renderiza estados de feedback, grupos em grade/lista e paginação incremental.
export function CollectionBody<T>({ c, view, renderCard, renderRow, loading, error, onRetry, emptyTitle = 'Os filtros esconderam tudo', firstRun, pageSize = 40, gridClass = 'ds-grid', renderGroupHeader }: CollectionBodyProps<T>) {
  const [limit, setLimit] = useState(pageSize)
  if (loading) return <LoadingState variant={view === 'grid' ? 'card' : 'row'} count={view === 'grid' ? 8 : 5} />
  if (error) return <ErrorState onRetry={onRetry} />
  if (c.result.total === 0 && firstRun) return <>{firstRun}</>
  if (c.result.count === 0) {
    return (
      <EmptyState
        icon="filter"
        title={emptyTitle}
        hint="Tire um deles ou limpe para ver a lista de novo."
        action={<Button onClick={c.clearAll}>Limpar filtros</Button>}
      />
    )
  }
  let n = 0
  let shown = 0
  const groups = c.result.groups.map((g) => {
    const room = Math.max(0, limit - shown)
    const slice = g.items.slice(0, room)
    shown += slice.length
    return { ...g, slice }
  }).filter((g) => g.slice.length)
  const remaining = c.result.count - shown
  return (
    <>
      {groups.map((g) => (
        <div key={g.key || 'all'}>
          {g.key && (renderGroupHeader ? renderGroupHeader(g.key, g.items.length) : <div className="ds-grp-h"><h3>{g.key}</h3><span className="ds-mono">{g.items.length}</span></div>)}
          {view === 'grid'
            ? <div className={gridClass}>{g.slice.map((it) => renderCard(it, n++))}</div>
            : <div className="ds-list">{g.slice.map((it) => renderRow(it, n++))}</div>}
        </div>
      ))}
      {remaining > 0 && (
        <div style={{ display: 'flex', justifyContent: 'center', marginTop: 20 }}>
          <Button onClick={() => setLimit((l) => l + pageSize)}>Mostrar mais {remaining}</Button>
        </div>
      )}
    </>
  )
}
