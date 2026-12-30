// Planilha de uma lista (spec 099, FR-032): as colunas saem do próprio esquema da coleção, então toda lista do app exporta
// do mesmo jeito, com o filtro e a ordem que estão na tela.

import type { CollectionSchema, Facet } from '../design/core/collection'

type Cell = string | number | null | undefined

/** Uma célula. Texto que começa com `=`, `+`, `-` ou `@` viraria fórmula na planilha: o apóstrofo impede. */
function cell(v: Cell): string {
  if (typeof v === 'number') return Number.isFinite(v) ? String(v).replace('.', ',') : ''
  const text = (v ?? '').replace(/\r?\n/g, ' ')
  const safe = /^[=+\-@\t]/.test(text) ? `'${text}` : text
  return /[;"]/.test(safe) ? `"${safe.replaceAll('"', '""')}"` : safe
}

/** Ponto e vírgula e marca de UTF-8: é o que o Excel em português abre sem perguntar. */
export const toCsv = (rows: Cell[][]): string => `\uFEFF${rows.map((r) => r.map(cell).join(';')).join('\r\n')}\r\n`

const DATE = /^\d{4}-\d{2}-\d{2}/
const day = (iso: string) => (DATE.test(iso) ? iso.slice(0, 10).split('-').reverse().join('/') : iso)

function read<T>(f: Facet<T>, item: T): Cell {
  if (f.kind === 'enum') return [f.get(item)].flat().map((v) => f.options.find((o) => o.value === v)?.label ?? v).join(', ')
  if (f.kind === 'tags' || f.kind === 'people') return f.get(item).join(', ')
  if (f.kind === 'flag') return f.get(item) ? 'Sim' : 'Não'
  if (f.kind === 'dateRange') return day(f.get(item) ?? '')
  return f.get(item)
}

/**
 * Monta a planilha dos itens da tela.
 *
 * @example
 *   listCsv(esquema, itens).split('\r\n')[0] // '\uFEFFNome;Status;Nota'
 */
export function listCsv<T>(schema: CollectionSchema<T>, items: T[]): string {
  const used = new Set(schema.facets.map((f) => f.label.toLowerCase()))
  // Ordenações trazem o que não é filtro (valor, páginas). As de data já estão na coluna de data.
  const extra = schema.sorts.filter((s) => !used.has(s.label.toLowerCase()) && items.some((i) => typeof s.value(i) === 'number') && !/data|recente|dia|quando|vencimento|adicionad|atualizad/i.test(s.label))
  const head = ['Nome', ...schema.facets.map((f) => f.label), ...extra.map((s) => s.label)]
  return toCsv([head, ...items.map((i) => [schema.search(i).find(Boolean) ?? '', ...schema.facets.map((f) => read(f, i)), ...extra.map((s) => s.value(i))])])
}
