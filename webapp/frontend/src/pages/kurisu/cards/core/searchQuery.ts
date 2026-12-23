// Busca no estilo do Anki: conferir antes de enviar, sugerir e juntar aos filtros da tela. Quem interpreta é o servidor
// (agents/kurisu/cards/browser.py); aqui só espelhamos a divisão em pedaços.

const MAX = 1000
type Kind = 'term' | '(' | ')' | 'or' | 'and' | '-'
interface Piece { kind: Kind; from: number; to: number; depth: number; negated: boolean }

function scan(query: string) {
  const pieces: Piece[] = []
  let depth = 0
  let start = -1 // começo do termo em andamento
  let quoted = false // o termo teve aspas: "or" entre aspas é texto
  let inside = false
  const add = (kind: Kind, from: number, to: number) => pieces.push({ kind, from, to, depth, negated: pieces.at(-1)?.kind === '-' })
  function flush(to: number) {
    if (start < 0) return
    const word = query.slice(start, to).toLowerCase()
    add(!quoted && (word === 'or' || word === 'and') ? word : 'term', start, to)
    start = -1
    quoted = false
  }
  for (let i = 0; i < query.length; i++) {
    const char = query[i]
    if (char === '\\' && i + 1 < query.length) {
      if (start < 0) start = i
      i++
    } else if (char === '"') {
      if (start < 0) start = i
      inside = !inside
      quoted = true
    } else if (inside) continue
    else if (/\s/.test(char)) flush(i)
    else if (char === '(') { flush(i); add('(', i, i + 1); depth++ }
    else if (char === ')') { flush(i); depth--; add(')', i, i + 1) }
    else if (char === '-' && start < 0) add('-', i, i + 1)
    else if (start < 0) start = i
  }
  flush(query.length)
  return { pieces, open: inside, depth }
}

/** Por que a busca ainda não pode ir ao servidor. Vazio quando pode. */
export function problem(query: string): string | undefined {
  if (query.length > MAX) return 'A busca está longa demais.'
  const { pieces, open, depth } = scan(query)
  if (open) return 'Faltou fechar as aspas.'
  if (pieces.some(p => p.depth < 0)) return 'Há um parêntese fechando sem ter aberto.'
  if (depth > 0) return 'Faltou fechar um parêntese.'
  const starts = (kind?: Kind) => kind === 'term' || kind === '(' || kind === '-'
  const cut = pieces.some(({ kind, from, to }, i) => {
    if (kind === ')') return false
    if (kind === 'term') return /^(deck|tag|is|flag|note|card|prop|added|rated):$|^prop:[a-z]*[<>=!]*$/i.test(query.slice(from, to))
    const joins = kind === 'or' || kind === 'and'
    return !starts(pieces[i + 1]?.kind) || (joins && !(i && (pieces[i - 1].kind === 'term' || pieces[i - 1].kind === ')')))
  })
  return cut ? 'A busca está incompleta.' : undefined
}

/** Um filtro com o valor protegido: espaço, aspas e coringas valem como texto. */
export function term(key: string, value: string) {
  const safe = value.replace(/[\\*_"]/g, '\\$&')
  return key + ':' + (/[\s()"]/.test(value) ? `"${safe}"` : safe)
}
/** Um baralho exato, com os filhos. Vai pelo id: o servidor não diferencia maiúsculas nos nomes, e "Inglês" pegaria "inglês". */
export const deckTerm = (id: number) => 'did:' + id
const plain = (raw: string) => raw.replace(/\\(.)|"/g, '$1')

/** Junta o baralho, os filtros da árvore e o que a pessoa escreveu. Um OR escrito fica entre parênteses, para não escapar dos filtros. */
export function combine(parts: readonly string[], typed: string): string {
  const fixed = parts.filter(Boolean)
  const text = typed.trim()
  const either = scan(text).pieces.some(p => p.kind === 'or' && !p.depth)
  return [...fixed, fixed.length && either ? `(${text})` : text].filter(Boolean).join(' ')
}

export const STATES: [value: string, label: string][] = [['due', 'Para hoje'], ['new', 'Novos'], ['learn', 'Aprendendo'], ['review', 'Em revisão'], ['suspended', 'Suspensos'], ['buried', 'Enterrados']]
const KEYS: [insert: string, label: string][] = [['deck:', 'Baralho'], ['tag:', 'Etiqueta'], ['is:', 'Estado'], ['card:', 'Tipo de card'], ['note:', 'Tipo de nota'], ['flag:', 'Bandeira'],
  ['prop:lapses>=', 'Esquecidos ao menos N vezes'], ['added:', 'Criados nos últimos N dias'], ['rated:', 'Respondidos nos últimos N dias']]
const SHOWN = 8

export interface Suggestions { from: number; to: number; options: { insert: string; label: string }[] }
/** O que pode completar o termo onde está o cursor, e o trecho que ele substitui. */
export function suggest(query: string, caret: number, known: { decks: readonly string[]; tags: readonly string[]; types?: readonly string[]; cards?: readonly string[] }): Suggestions {
  const piece = scan(query).pieces.find(p => p.kind === 'term' && p.from < caret && caret <= p.to)
  if (!piece) {
    const free = !caret || /[\s(-]/.test(query[caret - 1])
    return { from: caret, to: caret, options: free ? KEYS.slice(0, SHOWN).map(([insert, label]) => ({ insert, label })) : [] }
  }
  const { from, to } = piece
  const typed = plain(query.slice(from, caret)).toLowerCase()
  const cut = typed.indexOf(':')
  if (cut < 0) return { from, to, options: KEYS.filter(([key]) => key.startsWith(typed)).map(([insert, label]) => ({ insert, label })) }
  const [key, value] = [typed.slice(0, cut), typed.slice(cut + 1)]
  const names = (list: readonly string[]) => list.map(name => [name, name.split('::').join(' / ')] as const)
  const values = key === 'deck' ? names(known.decks) : key === 'tag' ? names(known.tags) : key === 'is' ? STATES : key === 'note' ? names(known.types ?? []) : key === 'card' ? names(known.cards ?? [])
    : key === 'flag' ? Array.from({ length: 7 }, (_, i) => [String(i + 1), 'Bandeira ' + (i + 1)] as const) : []
  return { from, to, options: values.filter(([name, label]) => name.toLowerCase().includes(value) || (key === 'is' && label.toLowerCase().startsWith(value)))
    .slice(0, SHOWN).map(([name, label]) => ({ insert: term(key, name) + ' ', label })) }
}
