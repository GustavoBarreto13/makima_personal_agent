// Cartões dos agentes dentro da nota (spec 080, fatia 7). TS puro, sem DOM: o editor usa para achar, resumir e mover.
// Espelho de `agents/kurisu/notes/sections.py` (find_cards / render_card / card_inner): mudou lá, mude aqui.
//
// Um cartão é um bloco de callout do Markdown:
//
//     > [!marcacoes] Marcações
//     > > [!QUOTE|rosa] Pág. 27
//     > > trecho
//
// O conteúdo de dentro (sem o `> ` externo) é igual ao corpo das seções antigas (`## Marcações`).

// Identificadores válidos dos cartões de agentes suportados dentro de uma nota.
export type CardKey = 'marcacoes' | 'sessoes' | 'anotacoes' | 'interacoes' | 'cofre' | 'estantes'

// Lista ordenada de todas as chaves de cartão suportadas.
export const CARD_KEYS: readonly CardKey[] = ['marcacoes', 'sessoes', 'anotacoes', 'interacoes', 'cofre', 'estantes']
// Títulos padrão exibidos no cabeçalho de cada tipo de cartão.
export const CARD_TITLES: Record<CardKey, string> = {
  marcacoes: 'Marcações',
  sessoes: 'Sessões',
  anotacoes: 'Anotações',
  interacoes: 'Interações',
  cofre: 'Cofre',
  estantes: 'Estantes',
}

// Expressão que identifica o cabeçalho de um callout de cartão (> [!chave]).
const CARD_RE = /^>[ \t]*\[!([^\]\s|]+)\][+-]?(?:[ \t].*)?$/
// Expressão que identifica abertura ou fechamento de bloco de código cercado.
const FENCE_RE = /^\s{0,3}(```|~~~)/

// Localização de um cartão no Markdown em offsets de caractere e índices de linha.
export interface CardSpan {
  key: CardKey
  /** Offset do começo da linha do cabeçalho. */
  from: number
  /** Offset do fim da última linha do cartão (sem a quebra de linha). */
  to: number
  /** Primeira linha (0-based) e linha seguinte à última. */
  startLine: number
  endLine: number
}

// Remove acentos e converte a chave do callout para minúsculas.
function normalizeKey(s: string): string {
  return s.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase()
}

// Type guard que verifica se uma string normalizada é uma chave de cartão válida.
function isCardKey(s: string): s is CardKey {
  return (CARD_KEYS as readonly string[]).includes(s)
}

// Mapa auxiliar de linhas, offsets iniciais e linhas mascaradas (frontmatter/código).
interface Layout { lines: string[]; starts: number[]; masked: boolean[]; firstTextLine: number }

/** Linhas, offsets e quais linhas são código/frontmatter (cartão ali não vale). `firstTextLine`: depois do `# Título`. */
function layout(md: string): Layout {
  const lines = md.split('\n')
  const starts: number[] = []
  let at = 0
  for (const l of lines) { starts.push(at); at += l.length + 1 }
  const masked = lines.map(() => false)
  let i = 0
  if (lines[0]?.trim() === '---') {
    const close = lines.findIndex((l, n) => n > 0 && l.trim() === '---')
    if (close > 0) { for (let n = 0; n <= close; n++) masked[n] = true; i = close + 1 }
  }
  const body = i
  let fence: string | null = null
  for (let n = body; n < lines.length; n++) {
    const m = FENCE_RE.exec(lines[n])
    if (m) {
      masked[n] = true
      fence = fence === null ? m[1] : fence === m[1] ? null : fence
    } else if (fence !== null) masked[n] = true
  }
  let first = body
  const h1 = lines.findIndex((l, n) => n >= body && !masked[n] && /^#\s+\S/.test(l))
  if (h1 >= 0 && h1 < body + 8) first = h1 + 1
  return { lines, starts, masked, firstTextLine: first }
}

/** Cartões da nota, na ordem em que aparecem: só o PRIMEIRO de cada tipo vale; em código não conta. */
export function findCards(md: string): CardSpan[] {
  const { lines, starts, masked } = layout(md)
  const out: CardSpan[] = []
  const seen = new Set<string>()
  let i = 0
  while (i < lines.length) {
    const m = masked[i] ? null : CARD_RE.exec(lines[i].replace(/\r$/, ''))
    const key = m ? normalizeKey(m[1]) : ''
    if (isCardKey(key)) {
      let j = i + 1
      while (j < lines.length && lines[j].startsWith('>')) j++
      if (!seen.has(key)) {
        seen.add(key)
        out.push({ key, from: starts[i], to: starts[j - 1] + lines[j - 1].length, startLine: i, endLine: j })
      }
      i = j
    } else i++
  }
  return out
}

/** Conteúdo do cartão sem o `> ` externo (o corpo da seção antiga). */
export function cardInner(md: string, card: CardSpan): string {
  return md
    .slice(card.from, card.to)
    .split('\n')
    .slice(1)
    .map((l) => l.replace(/^>[ \t]?/, ''))
    .join('\n')
    .replace(/^\s*\n/, '')
    .replace(/\s+$/, '')
}

/** Texto do cartão `key` com `content` dentro (vazio = só o cabeçalho). */
export function renderCard(key: CardKey, content: string): string {
  const body = content.replace(/^\n+|\n+$/g, '')
  const lines = body ? body.split('\n').map((l) => (l.trim() ? `> ${l}` : '>')) : []
  return [`> [!${key}] ${CARD_TITLES[key]}`, ...lines].join('\n')
}

// ── resumo (o que o cartão mostra fechado) ────────────────────────────────────────────────────────────────────

// Resumo exibido quando um cartão está recolhido (contagem, substantivo e prévias).
export interface CardSummary { count: number; noun: [string, string]; items: string[] }

// Par singular/plural usado na contagem resumida de cada tipo de cartão.
const NOUN: Record<CardKey, [string, string]> = {
  marcacoes: ['marcação', 'marcações'],
  sessoes: ['sessão', 'sessões'],
  anotacoes: ['anotação', 'anotações'],
  interacoes: ['interação', 'interações'],
  cofre: ['item', 'itens'],
  estantes: ['estante', 'estantes'],
}

/** Quantos itens o cartão tem e as primeiras linhas, para a versão fechada. Só leitura: nada daqui volta ao texto. */
export function cardSummary(key: CardKey, inner: string): CardSummary {
  const lines = inner.split('\n')
  const items: string[] = []
  if (key === 'marcacoes') {
    let i = 0
    while (i < lines.length) {
      const m = /^>[ \t]*\[!QUOTE(?:\|[^\]\s]+)?\][ \t]*(.*)$/i.exec(lines[i])
      if (!m) { i++; continue }
      const page = /(\d{1,5})/.exec(m[1].replace(/<!--.*?-->/g, ''))
      const text: string[] = []
      i++
      while (i < lines.length && lines[i].startsWith('>') && !/^>[ \t]*\[!QUOTE/i.test(lines[i])) { text.push(lines[i].replace(/^>[ \t]?/, '')); i++ }
      items.push(`${page ? `p. ${page[1]} · ` : ''}${text.join(' ').trim()}`)
    }
  } else if (key === 'sessoes') {
    for (let i = 0; i < lines.length; i++) {
      const m = /^###[ \t]+(.+?)[ \t]*#*$/.exec(lines[i])
      if (!m) continue
      const next = lines.slice(i + 1).find((l) => l.trim() && !l.startsWith('###')) ?? ''
      items.push(next ? `${m[1]} · ${next.trim()}` : m[1])
    }
  } else {
    for (const l of lines) {
      const m = /^[-*+][ \t]+(?!\[[ xX]\])(.+)$/.exec(l)
      if (m) items.push(m[1].replace(/<!--.*?-->/g, '').replace(/\[([^\]]+)\]\([^)]+\)/g, '$1').trim())
    }
  }
  return { count: items.length, noun: NOUN[key], items }
}

// ── mover ─────────────────────────────────────────────────────────────────────────────────────────────────────

// Operação atômica de substituição de intervalo no texto usada para mover cartões.
export interface TextChange { from: number; to: number; insert: string }

/**
 * Linhas onde um cartão pode entrar: fora de código, de frontmatter, do interior de outros cartões e antes do título
 * (o `# Título` continua sendo o começo da nota). O índice é o da linha; `lines.length` é o fim da nota.
 */
export function dropLines(md: string): number[] {
  const { lines, masked, firstTextLine } = layout(md)
  const cards = findCards(md)
  const out: number[] = []
  for (let i = firstTextLine; i <= lines.length; i++) {
    if (i < lines.length && masked[i]) continue
    if (cards.some((c) => i > c.startLine && i < c.endLine)) continue
    out.push(i)
  }
  return out
}

/** A linha de `dropLines` mais perto de `line` (arrastar). `null` se não há onde soltar. */
export function nearestDropLine(md: string, line: number): number | null {
  const slots = dropLines(md)
  if (!slots.length) return null
  return slots.reduce((best, s) => (Math.abs(s - line) < Math.abs(best - line) ? s : best), slots[0])
}

/** Começos de bloco (parágrafo, lista, cartão…) válidos como destino: para os botões ↑/↓, que andam de bloco em bloco. */
function blockStarts(md: string): number[] {
  const { lines } = layout(md)
  const ok = new Set(dropLines(md))
  const out: number[] = []
  for (let i = 0; i < lines.length; i++) {
    if (ok.has(i) && lines[i].trim() && (i === 0 || !lines[i - 1].trim())) out.push(i)
  }
  return out
}

/** Linha de destino de ↑ (`-1`) ou ↓ (`1`): antes do bloco anterior, ou depois do seguinte. `null` = já está na ponta. */
export function stepDropLine(md: string, card: CardSpan, dir: -1 | 1): number | null {
  const starts = blockStarts(md)
  const k = starts.indexOf(card.startLine)
  if (k < 0) return null
  if (dir < 0) return k > 0 ? starts[k - 1] : null
  const after = starts[k + 2]
  if (after !== undefined) return after
  return starts[k + 1] !== undefined ? layout(md).lines.length : null
}

/**
 * Mudanças (no texto ORIGINAL, prontas para um único `dispatch`: um desfazer) que levam o cartão para antes da linha
 * `line`. `null` se não muda nada. Sempre deixa uma linha em branco entre o cartão e o que fica ao redor.
 */
export function planMove(md: string, card: CardSpan, line: number): TextChange[] | null {
  const { lines, starts } = layout(md)
  if (line >= card.startLine && line <= card.endLine) return null
  const text = md.slice(card.from, card.to)
  // sai: o cartão, a quebra de linha depois dele e uma linha em branco colada (senão sobrariam duas)
  let delTo = Math.min(md.length, card.to + 1)
  if (md[delTo] === '\n') delTo += 1
  // cartão no fim da nota: leva junto a linha em branco que vinha antes dele (senão sobra uma linha em branco no fim)
  let delFrom = card.from
  if (delTo >= md.length && md[delFrom - 1] === '\n' && md[delFrom - 2] === '\n') delFrom -= 1
  const del: TextChange = { from: delFrom, to: delTo, insert: '' }
  let at: number
  let insert: string
  if (line >= lines.length) {
    at = md.length
    insert = (md.endsWith('\n\n') ? '' : md.endsWith('\n') ? '\n' : '\n\n') + text + '\n'
  } else {
    at = starts[line]
    const prevBlank = line === 0 || !lines[line - 1].trim()
    const nextBlank = !lines[line].trim()
    insert = (prevBlank ? '' : '\n') + text + '\n' + (nextBlank ? '' : '\n')
  }
  const changes = [del, { from: at, to: at, insert }].sort((a, b) => a.from - b.from)
  return changes
}

/** Aplica `planMove` a um texto (usado em testes e para conferir o resultado). */
export function applyChanges(md: string, changes: TextChange[]): string {
  let out = ''
  let pos = 0
  for (const c of [...changes].sort((a, b) => a.from - b.from)) {
    out += md.slice(pos, c.from) + c.insert
    pos = c.to
  }
  return out + md.slice(pos)
}
