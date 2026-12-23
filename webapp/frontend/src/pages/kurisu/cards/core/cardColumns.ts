// Colunas da tabela de cards, como no navegador do Anki: o que cada uma mostra, se ordena e quanto espaço pede.
import { fmtDate, fmtNumber, fmtPercent, isoDate, pluralize } from '../../../../design/core/format'
import type { BrowserMode, BrowserQuery, BrowserSort, CardRow, NoteRow, Row } from '../api/cardsApi'

export type ColumnId = 'sort_field' | 'front' | 'back' | 'card_type' | 'notetype' | 'deck' | 'tags' | 'due' | 'interval' | 'stability' | 'difficulty'
  | 'retrievability' | 'reps' | 'lapses' | 'created' | 'updated'

export interface Column {
  id: ColumnId
  label: string
  /** Nome da ordenação no servidor. Sem ele, o cabeçalho não ordena. */
  sort?: BrowserSort
  /** Largura mínima em px e quanto do espaço que sobra ela recebe. */
  min: number
  grow: number
  /** Número: alinhado à direita, para comparar de relance. */
  numeric?: boolean
  text: (card: CardRow) => string
}

const NONE = '—' // o card ainda não tem esse dado
const day = (iso: string) => fmtDate(isoDate(new Date(iso)))
const days = (n: number) => n < 1 ? 'menos de 1 dia' : pluralize(Math.round(n), 'dia', 'dias')
export const deckLabel = (name: string) => name.split('::').join(' / ')

/** Quando o card volta. Um card novo ainda não tem data: mostra a posição dele na fila, como no Anki. */
export function whenText(card: CardRow): string {
  if (card.queue.endsWith('_buried')) return 'Escondido até amanhã'
  if (card.kind === 'new') return card.due_order ? 'Novo #' + fmtNumber(card.due_order) : 'Novo'
  if (card.kind === 'learn' || card.kind === 'day_learn') return 'Aprendendo'
  return card.due_at ? day(card.due_at) : NONE
}

export const COLUMNS: readonly Column[] = [
  { id: 'sort_field', label: 'Campo de ordenação', sort: 'sort_field', min: 120, grow: 1, text: c => c.sort_field },
  { id: 'front', label: 'Frente', min: 84, grow: 1.4, text: c => c.front },
  { id: 'back', label: 'Verso', min: 92, grow: 1.6, text: c => c.back },
  { id: 'card_type', label: 'Tipo de card', sort: 'card_type', min: 106, grow: 0.8, text: c => c.card_type },
  { id: 'notetype', label: 'Tipo de nota', sort: 'notetype', min: 140, grow: 1, text: c => c.notetype_name },
  { id: 'deck', label: 'Baralho', sort: 'deck', min: 140, grow: 1, text: c => deckLabel(c.deck_name) },
  { id: 'tags', label: 'Etiquetas', min: 120, grow: 1, text: c => c.tags.join(', ') },
  { id: 'due', label: 'Próxima revisão', sort: 'due', min: 126, grow: 0.8, text: whenText },
  { id: 'interval', label: 'Intervalo', sort: 'interval', min: 104, grow: 0.4, numeric: true, text: c => c.interval_days ? days(c.interval_days) : NONE },
  { id: 'stability', label: 'Estabilidade', sort: 'stability', min: 116, grow: 0.4, numeric: true, text: c => c.stability == null ? NONE : days(c.stability) },
  { id: 'difficulty', label: 'Dificuldade', sort: 'difficulty', min: 112, grow: 0.3, numeric: true, text: c => c.difficulty == null ? NONE : fmtNumber(c.difficulty, 1) },
  { id: 'retrievability', label: 'Chance de lembrar', sort: 'retrievability', min: 156, grow: 0.3, numeric: true, text: c => c.retrievability == null ? NONE : fmtPercent(c.retrievability) },
  { id: 'reps', label: 'Revisões', sort: 'reps', min: 98, grow: 0.3, numeric: true, text: c => fmtNumber(c.reps) },
  { id: 'lapses', label: 'Esquecimentos', sort: 'lapses', min: 132, grow: 0.3, numeric: true, text: c => fmtNumber(c.lapses) },
  { id: 'created', label: 'Criado', sort: 'created', min: 104, grow: 0.4, text: c => day(c.created_at) },
  { id: 'updated', label: 'Modificado', sort: 'updated', min: 112, grow: 0.4, text: c => day(c.updated_at) },
]

/** O que aparece antes de a pessoa escolher. Etiquetas só entram quando há alguma. */
export const defaultColumns = (tagged: boolean): ColumnId[] => ['front', 'back', 'card_type', 'due', ...tagged ? ['tags' as const] : []]

// O modo Notas junta os cards de cada nota: o servidor não tem um só tipo ou uma só chance de lembrar para dar.
const CARD_ONLY: readonly string[] = ['card_type', 'notetype', 'retrievability']
/** Ordenações que valem no modo. Também servem de lista na tela estreita, que não tem cabeçalho para clicar. */
export const sortsFor = (mode: BrowserMode) => COLUMNS.filter(c => c.sort && (mode === 'cards' || !CARD_ONLY.includes(c.sort)))
/** Uma ordenação guardada que o modo não aceita volta à do Anki. */
export function sortFor(mode: BrowserMode, sort: string, order: string): Pick<BrowserQuery, 'sort' | 'order'> {
  const known = sortsFor(mode).find(c => c.sort === sort)?.sort
  return known ? { sort: known, order: order === 'desc' ? 'desc' : 'asc' } : { sort: 'sort_field', order: 'asc' }
}

export const isCard = (row: Row): row is CardRow => 'card_id' in row
export const idOf = (row: Row) => isCard(row) ? row.card_id : row.note_id
/** Nome da linha, para o título e para leitores de tela. */
export const titleOf = (row: Row) => (isCard(row) ? row.front.trim() || row.sort_field.trim() : row.sort_field.trim()) || 'Sem texto'
export const noteText = (row: NoteRow) => [pluralize(row.card_count, 'card', 'cards'), row.notetype_name, row.deck_names.map(deckLabel).join(', '), ...row.tags.map(t => '#' + t)].join(' · ')
