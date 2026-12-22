// Compara dois textos e diz o que saiu e o que entrou: sem React, sem DOM e sem rede.
import { fileName } from './templates'

/** Trecho da comparação. `gap` é um trecho igual que ficou de fora por ser longo. */
export interface Part { kind: 'same' | 'out' | 'in' | 'gap'; text: string }
/** Mudança como o servidor manda: etiquetas são listas, o resto é texto. */
export interface Change { campo: string; tipo: string; antes: string | string[] | null; depois: string | string[] | null }

// Uma palavra por vez. Japonês não separa palavras com espaço, então ali vale cada letra.
const TOKEN = /[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}]|[\p{L}\p{M}\p{N}_]+|\s+|\p{Extended_Pictographic}[\p{M}\p{Emoji_Modifier}\p{Extended_Pictographic}\u200d]*|./gsu
const MAX_CELLS = 1_000_000 // acima disso a tabela pesaria no celular: o miolo inteiro conta como trocado
const KEEP = 80 // letras iguais que ficam à vista de cada lado de uma mudança

/** Pedaços iguais (true) ou trocados, na ordem. É a maior sequência em comum entre as duas listas. */
function align(a: string[], b: string[]): Part[] {
  if (a.length * b.length > MAX_CELLS) return [{ kind: 'out', text: a.join('') }, { kind: 'in', text: b.join('') }]
  const wide = b.length + 1
  const best = new Uint32Array((a.length + 1) * wide)
  for (let i = a.length - 1; i >= 0; i--) for (let j = b.length - 1; j >= 0; j--) {
    best[i * wide + j] = a[i] === b[j] ? best[(i + 1) * wide + j + 1] + 1 : Math.max(best[(i + 1) * wide + j], best[i * wide + j + 1])
  }
  const parts: Part[] = []
  let i = 0
  let j = 0
  while (i < a.length || j < b.length) {
    if (i < a.length && j < b.length && a[i] === b[j]) { parts.push({ kind: 'same', text: a[i++] }); j++ }
    else if (j === b.length || (i < a.length && best[(i + 1) * wide + j] >= best[i * wide + j + 1])) parts.push({ kind: 'out', text: a[i++] })
    else parts.push({ kind: 'in', text: b[j++] })
  }
  return parts
}

/** Junta vizinhos do mesmo tipo. Um espaço sozinho entre duas mudanças entra nelas, para não picotar a leitura. */
function tidy(parts: Part[]) {
  const out: Part[] = []
  let removed = ''
  let added = ''
  const flush = () => {
    if (removed) out.push({ kind: 'out', text: removed })
    if (added) out.push({ kind: 'in', text: added })
    removed = added = ''
  }
  parts.forEach(({ kind, text }, i) => {
    if (kind === 'out') removed += text
    else if (kind === 'in') added += text
    else if (removed && added && !text.trim() && parts[i + 1] && parts[i + 1].kind !== 'same') { removed += text; added += text }
    else {
      flush()
      const last = out.at(-1)
      if (last?.kind === 'same') last.text += text
      else out.push({ kind, text })
    }
  })
  flush()
  return out
}

/** O antes é a soma dos trechos `same` e `out`; o depois, dos `same` e `in`. */
export function compare(before: string, after: string): Part[] {
  const a = before.match(TOKEN) ?? []
  const b = after.match(TOKEN) ?? []
  let start = 0
  while (start < a.length && start < b.length && a[start] === b[start]) start++
  let end = 0
  while (end < a.length - start && end < b.length - start && a[a.length - 1 - end] === b[b.length - 1 - end]) end++
  const same = (tokens: string[]): Part[] => tokens.length ? [{ kind: 'same', text: tokens.join('') }] : []
  return tidy([...same(a.slice(0, start)), ...align(a.slice(start, a.length - end), b.slice(start, b.length - end)), ...same(a.slice(a.length - end))])
}

/** Esconde só o miolo dos trechos iguais e longos. O que mudou aparece sempre inteiro. */
export function shorten(parts: Part[]): Part[] {
  return parts.flatMap((part, i): Part[] => {
    if (part.kind !== 'same' || part.text.length <= KEEP * 3) return [part]
    const letters = [...part.text] // por letra, para não cortar um emoji ao meio
    const head: Part[] = i > 0 ? [{ kind: 'same', text: letters.slice(0, KEEP).join('') }] : []
    const tail: Part[] = i < parts.length - 1 ? [{ kind: 'same', text: letters.slice(-KEEP).join('') }] : []
    return [...head, { kind: 'gap', text: '' }, ...tail]
  })
}

// Só formatação conhecida some da leitura. Script, moldura, evento `on*` ou link estranho deixam o texto todo como está:
// quem aprova precisa ver o que vai entrar.
const FORMAT = 'b|i|u|s|strong|em|small|sub|sup|mark|span|font|div|p|br|hr|ul|ol|li|h[1-6]|ruby|rb|rt|rp|img|table|tbody|thead|tr|td|th'
const unusual = new RegExp(String.raw`<(?!/?(?:${FORMAT})\b|/a>|a\s+href=["']?https?:)[a-z/!]|\son\w+\s*=|javascript:|url\(`, 'i')

/** HTML de um campo → texto fácil de ler. O resultado é sempre mostrado como texto. */
export function legible(html: string) {
  if (unusual.test(html)) return html
  return html.replace(/\s*\r?\n\s*/g, ' ')
    .replace(/<rp>.*?<\/rp>/gi, '').replace(/<rt\b[^>]*>/gi, '[').replace(/<\/rt>/gi, ']')
    .replace(/<img\b[^>]*?\ssrc\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))[^>]*>/gi, (_, a, b, c) => ` [imagem: ${a ?? b ?? c}] `)
    .replace(/\[sound:([^\]]+)\]/gi, ' [áudio: $1] ')
    .replace(/<br\s*\/?>/gi, '\n').replace(/<\/?(?:div|p|li|ul|ol|tr|table|hr|h[1-6])\b[^>]*>/gi, '\u0000') // um bloco começa em outra linha
    .replace(/<\/t[dh]>/gi, ' ').replace(/<\/?[a-z][^>]*>/gi, '')
    .replace(/&nbsp;/gi, ' ').replace(/&(?:lt|gt|quot|apos|#\d{1,6});/gi, fileName).replace(/&amp;/gi, '&')
    .replace(/ {2,}/g, ' ').replace(/ ?\u0000[ \u0000]*/g, '\u0000').replace(/^\u0000|\u0000$/g, '').replace(/\u0000/g, '\n').trim()
}

interface Sides { before: string; after: string }
/** Os dois lados como texto. Se a leitura fácil esconder a mudança, vale o original; se esconder só formatação, ele vai em `source`. */
export function readable({ tipo, antes, depois }: Omit<Change, 'campo'>): Sides & { source?: Sides } {
  const raw = (value: Change['antes']) => Array.isArray(value) ? value.join(' ') : value ?? ''
  const source = { before: raw(antes), after: raw(depois) }
  if (tipo !== 'campo') return source
  const easy = { before: legible(source.before), after: legible(source.after) }
  if (easy.before === easy.after) return source
  const tags = /<(?!br\s*\/?>)[a-z]/i
  const hidden = (['before', 'after'] as const).some(side => easy[side] !== source[side] && tags.test(source[side]))
  return hidden ? { ...easy, source } : easy
}
