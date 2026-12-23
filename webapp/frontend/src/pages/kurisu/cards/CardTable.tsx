// Tabela de cards da tela larga: cabeçalho que ordena, colunas à escolha e só as linhas à vista desenhadas.
import type { MouseEvent, ReactNode, Ref } from 'react'
import { Icon } from '../../../design'
import type { BrowserQuery, CardRow } from './api/cardsApi'
import { titleOf, type Column } from './core/cardColumns'
import { TABLE_ROW } from './useBrowser'

const EDGE = 44 // px: coluna da caixa de marcar
const SWITCH = 64 // px: coluna do interruptor Ativo

interface Props {
  columns: readonly Column[]
  sort: Pick<BrowserQuery, 'sort' | 'order'>
  onSort: (sort: NonNullable<Column['sort']>) => void
  body: Ref<HTMLDivElement>
  total: number
  first: number
  last: number
  at: (index: number) => CardRow | undefined
  openId?: number
  isOn: (card: CardRow) => boolean
  picked: ReadonlySet<number>
  locked: boolean
  onPickAll: () => void
  onPick: (index: number, shift: boolean) => void
  /** Vem antes do clique na linha: Shift e Ctrl marcam em vez de abrir. */
  onRowClick: (e: MouseEvent, index: number) => void
  onOpen: (card: CardRow, index: number) => void
  toggle: (card: CardRow) => ReactNode
}

export function CardTable({ columns, sort, onSort, body, total, first, last, at, openId, isOn, picked, locked, onPickAll, onPick, onRowClick, onOpen, toggle }: Props) {
  // Cabeçalho e linhas usam a mesma grade; abaixo da soma dos mínimos, a tabela rola para o lado.
  const grid = { gridTemplateColumns: [EDGE + 'px', ...columns.map(c => `minmax(${c.min}px,${c.grow}fr)`), SWITCH + 'px'].join(' ') }
  const every = total > 0 && picked.size >= total
  return <div role="table" className="kc-table" aria-label="Cards" aria-rowcount={total + 1} style={{ minWidth: EDGE + SWITCH + columns.reduce((sum, c) => sum + c.min, 0) }}>
    <div role="rowgroup" className="kc-thead"><div role="row" className="kc-tr" aria-rowindex={1} style={grid}>
      <span role="columnheader"><label className="kc-tick"><input type="checkbox" aria-label="Selecionar todos" checked={every} disabled={locked}
        ref={el => { if (el) el.indeterminate = picked.size > 0 && !every }} onChange={onPickAll} /></label></span>
      {columns.map(({ id, label, sort: by, numeric }) => {
        const on = !!by && by === sort.sort
        return <span key={id} role="columnheader" data-numeric={numeric} aria-sort={on ? sort.order === 'asc' ? 'ascending' : 'descending' : undefined}>
          {by ? <button type="button" onClick={() => onSort(by)}>{label}{on && <Icon name={sort.order === 'asc' ? 'up' : 'down'} size={14} />}</button> : label}</span>
      })}
      <span role="columnheader">Ativo</span>
    </div></div>
    <div role="rowgroup" className="kc-tbody" ref={body} style={{ height: total * TABLE_ROW }}>{Array.from({ length: Math.max(0, last - first + 1) }, (_, i) => {
      const index = first + i
      const card = at(index)
      const place = { ...grid, top: index * TABLE_ROW }
      if (!card) return <div key={index} role="row" className="kc-tr" aria-rowindex={index + 2} style={{ top: place.top }}><span role="cell"><span className="ds-sk" aria-hidden="true" /></span></div>
      const title = titleOf(card)
      return <div key={index} role="row" className="kc-tr" aria-rowindex={index + 2} data-index={index} data-on={picked.has(card.card_id)} data-open={card.card_id === openId} data-off={!isOn(card)} style={place}
        onClickCapture={e => onRowClick(e, index)} onClick={() => onOpen(card, index)}>
        <span role="cell" onClick={e => e.stopPropagation()}><label className="kc-tick"><input type="checkbox" aria-label={'Selecionar ' + title} checked={picked.has(card.card_id)} disabled={locked}
          onChange={e => onPick(index, (e.nativeEvent as globalThis.MouseEvent).shiftKey)} /></label></span>
        {columns.map((column, c) => {
          const text = column.text(card)
          const jp = column.id === 'front' || column.id === 'back' || column.id === 'sort_field'
          // A primeira coluna é o botão da linha: quem usa teclado ou leitor de tela abre o card por ele.
          return <span key={column.id} role="cell" title={text} data-jp={jp} data-main={column.id === 'front'} data-numeric={column.numeric}>
            {c === 0 ? <button type="button" className="kc-cellopen" aria-label={'Abrir ' + title}>{text || title}</button> : <span>{text}</span>}
            {c === 0 && card.flag > 0 && <span className="kc-flag" role="img" aria-label={'Bandeira ' + card.flag}><Icon name="flag" size={14} />{card.flag}</span>}</span>
        })}
        <span role="cell" onClick={e => e.stopPropagation()}>{toggle(card)}</span>
      </div>
    })}</div>
  </div>
}
