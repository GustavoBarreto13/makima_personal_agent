// Motor PURO do caderno (sem React, sem CodeMirror, sem DOM): tags aninhadas, árvore de tags, sumário (H1–H3),
// título, prévia e contagem de palavras. Roda sobre o Markdown cru, que é a única fonte da verdade da nota.
// Espelho em TypeScript de agents/kurisu/notes/mdparse.py (paridade testada com specs/080-kurisu-caderno/fixtures).

import { stripColors } from './noteColors'

// Nó da árvore hierárquica de tags ou pastas com contagem agregada de notas.
export interface TagNode {
  name: string
  path: string
  /** Notas que têm esta tag OU alguma subtag (cada nota conta uma vez por nó). */
  count: number
  children: TagNode[]
}

// Item do sumário (H1–H3) com nível, texto limpo e posição no Markdown.
export interface OutlineItem {
  level: 1 | 2 | 3
  text: string
  /** Posição (offset de caractere) do início da linha do título, para rolar até ele. */
  from: number
}

// Expressão para blocos de código cercados por crases ou tis.
const FENCE_RE = /^(```|~~~)[^\n]*\n[\s\S]*?\n\1[^\n]*$/gm
// Expressão para trechos de código inline.
const INLINE_CODE_RE = /`[^`\n]*`/g
// Expressão para wikilinks e embeds ([[...]] e ![[...]]).
const WIKILINK_RE = /!?\[\[[^\]\n]*\]\]/g
/** `#tag` ou `#tag/sub/sub`. Não casa dentro de palavra, de URL (`…/#x`) nem com `# Título` (espaço depois). */
export const TAG_RE = /(?<![\p{L}\p{N}_/#&])#([\p{L}\p{N}_-]*[\p{L}_-][\p{L}\p{N}_-]*(?:\/[\p{L}\p{N}_-]+)*)/gu

// Expressão para o bloco YAML de frontmatter no início da nota.
const FRONTMATTER_RE = /^---[ \t]*\r?\n([\s\S]*?)\r?\n---[ \t]*(?:\r?\n|$)/

/** Texto sem o bloco `---` do topo (as propriedades da nota). Se não há bloco, devolve o texto como veio. */
export function stripFrontmatter(md: string): string {
  const m = FRONTMATTER_RE.exec(md)
  return m ? md.slice(m[0].length) : md
}

/** Tira blocos e trechos de código, que nunca contam como texto da nota. */
export function stripCode(md: string): string {
  return md.replace(FENCE_RE, '').replace(INLINE_CODE_RE, '')
}

/** Tags da nota, minúsculas e sem repetição, na ordem em que aparecem. */
export function extractTags(md: string): string[] {
  // As etiquetas de cor saem antes: o `#D44C47` de dentro do estilo não é uma #tag.
  const text = stripCode(stripColors(stripFrontmatter(md))).replace(WIKILINK_RE, ' ')
  const seen = new Set<string>()
  for (const m of text.matchAll(TAG_RE)) seen.add(m[1].toLowerCase())
  return [...seen]
}

/** A nota pertence ao filtro `path` se tem a tag ou uma subtag dela (`projetos` inclui `projetos/editor`). */
export function matchesTag(tags: readonly string[], path: string): boolean {
  return tags.some((t) => t === path || t.startsWith(`${path}/`))
}

// Constrói a árvore hierárquica de tags a partir das notas, somando subtags nos nós pais.
export function buildTagTree(notes: ReadonlyArray<{ tags: readonly string[] }>): TagNode[] {
  const byPath = new Map<string, TagNode>()
  const roots: TagNode[] = []
  const ensure = (path: string): TagNode => {
    let node = byPath.get(path)
    if (node) return node
    const i = path.lastIndexOf('/')
    node = { name: i < 0 ? path : path.slice(i + 1), path, count: 0, children: [] }
    byPath.set(path, node)
    if (i < 0) roots.push(node)
    else ensure(path.slice(0, i)).children.push(node)
    return node
  }
  for (const note of notes) {
    const prefixes = new Set<string>()
    for (const tag of note.tags) {
      const parts = tag.split('/')
      for (let n = 1; n <= parts.length; n++) prefixes.add(parts.slice(0, n).join('/'))
    }
    for (const p of prefixes) ensure(p).count += 1
  }
  const sort = (list: TagNode[]) => {
    list.sort((a, b) => a.name.localeCompare(b.name, 'pt-BR'))
    list.forEach((n) => sort(n.children))
  }
  sort(roots)
  return roots
}

/** Árvore de pastas a partir dos caminhos (`Faculdade/Cálculo/Limites.md`); o arquivo não vira nó. `count` inclui subpastas. */
export function buildFolderTree(notes: ReadonlyArray<{ path: string }>): TagNode[] {
  const byPath = new Map<string, TagNode>()
  const roots: TagNode[] = []
  const ensure = (path: string): TagNode => {
    let node = byPath.get(path)
    if (node) return node
    const i = path.lastIndexOf('/')
    node = { name: i < 0 ? path : path.slice(i + 1), path, count: 0, children: [] }
    byPath.set(path, node)
    if (i < 0) roots.push(node)
    else ensure(path.slice(0, i)).children.push(node)
    return node
  }
  for (const note of notes) {
    const parts = note.path.split('/').slice(0, -1)
    for (let n = 1; n <= parts.length; n++) ensure(parts.slice(0, n).join('/')).count += 1
  }
  const sort = (list: TagNode[]) => {
    list.sort((a, b) => a.name.localeCompare(b.name, 'pt-BR'))
    list.forEach((n) => sort(n.children))
  }
  sort(roots)
  return roots
}

/** Pasta onde a nota mora (`Faculdade/Cálculo`), ou `''` se está na raiz. */
export function folderOf(path: string): string {
  const i = path.lastIndexOf('/')
  return i < 0 ? '' : path.slice(0, i)
}

/** Sumário clicável: só H1–H3, ignorando o que está dentro de bloco de código. */
export function extractOutline(md: string): OutlineItem[] {
  const out: OutlineItem[] = []
  let inFence: string | null = null
  const body = stripFrontmatter(md)
  let offset = md.length - body.length
  for (const line of body.split('\n')) {
    const fence = /^(```|~~~)/.exec(line)
    if (fence) inFence = inFence === null ? fence[1] : inFence === fence[1] ? null : inFence
    else if (inFence === null) {
      const m = /^(#{1,3})\s+(.+?)\s*#*\s*$/.exec(line)
      if (m) out.push({ level: m[1].length as 1 | 2 | 3, text: stripColors(m[2]), from: offset })
    }
    offset += line.length + 1
  }
  return out
}

/** Texto "de ler": sem sintaxe de link, wikilink, token de agente nem marcadores. */
export function plainText(md: string): string {
  return stripCode(stripColors(md))
    .replace(/!\[\[[^\]\n]*\]\]/g, ' ')
    .replace(/\[\[(?:[^\]|\n]*\|)?([^\]\n]*)\]\]/g, '$1')
    .replace(/@?\[([^\]\n]*)\]\([^)\n]*\)/g, '$1')
    .replace(/^\s*(?:>\s*)+\[![a-z]+(?:\|[^\]\n]*)?\][+-]?\s*/gim, '')
    .replace(/[#>*_~=|`]/g, ' ')
    .replace(/^\s*[-+]\s+(\[[ xX]\]\s+)?/gm, '')
}

// Conta o número de palavras do texto útil da nota (sem frontmatter, código ou sintaxe).
export function wordCount(md: string): number {
  return (plainText(stripFrontmatter(md)).match(/[\p{L}\p{N}][\p{L}\p{N}'’-]*/gu) ?? []).length
}

/** ~200 palavras por minuto; nunca menos de 1 minuto. */
export function readingMinutes(words: number): number {
  return Math.max(1, Math.round(words / 200))
}

/** Título da nota: o primeiro `# Título`; senão a primeira linha com texto; senão "Sem título". */
export function titleOf(source: string): string {
  const md = stripColors(stripFrontmatter(source))
  const h1 = /^#\s+(.+?)\s*#*\s*$/m.exec(md)
  if (h1) return h1[1]
  const first = md.split('\n').map((l) => l.trim()).find((l) => l.length > 0)
  return first ? plainText(first).replace(/\s+/g, ' ').trim().slice(0, 80) || 'Sem título' : 'Sem título'
}

/** Prévia curta para a lista: primeira linha de texto depois do título. */
export function previewOf(source: string, max = 110): string {
  const lines = stripCode(stripColors(stripFrontmatter(source))).split('\n').map((l) => l.trim())
  const i = lines.findIndex((l) => /^#\s+/.test(l))
  const rest = lines.slice(i + 1).filter((l) => l.length > 0 && !/^#{1,6}\s/.test(l) && !/^[|:-]+$/.test(l))
  // linha a linha (como no Python): o `^` da limpeza de callouts vale por linha, não pelo texto todo
  const text = rest.map((l) => plainText(l.replace(TAG_RE, '')).replace(/\s+/g, ' ').trim()).filter(Boolean).join(' ')
  return text.length > max ? `${text.slice(0, max - 1).trimEnd()}…` : text
}

// ── links (fatia 2) ──────────────────────────────────────────────────────────────────────────────────────────

/** `[[Alvo#Título|apelido]]` e `![[embed]]`: alvo sem `|`/`#`, título e apelido opcionais. */
const LINK_RE = /(!?)\[\[([^\]\n|#]*)(?:#([^\]\n|]*))?(?:\|([^\]\n]*))?\]\]/g

// Representação de um wikilink ou embed extraído do Markdown com seus offsets.
export interface NoteLink {
  /** Como foi escrito, sem `#título` nem `|apelido` (pode ser `Pasta/Nota`). Vazio em `[[#Título]]`. */
  target: string
  heading: string | null
  alias: string | null
  embed: boolean
  /** Offsets no texto inteiro (com o frontmatter), para rolar ou reescrever. */
  start: number
  end: number
}

/** Troca por espaços o que não conta (código, frontmatter), mantendo o tamanho: os offsets seguem valendo. */
function maskedText(md: string): string {
  const blank = (s: string) => s.replace(/[^\n]/g, ' ')
  let text = md.replace(FENCE_RE, blank).replace(INLINE_CODE_RE, blank)
  const fm = FRONTMATTER_RE.exec(md)
  if (fm) text = blank(text.slice(0, fm[0].length)) + text.slice(fm[0].length)
  return text
}

/** `[[links]]` e `![[embeds]]` fora de código e do frontmatter, na ordem em que aparecem. */
export function extractLinks(md: string): NoteLink[] {
  const out: NoteLink[] = []
  for (const m of maskedText(md).matchAll(LINK_RE)) {
    const start = m.index ?? 0
    out.push({
      target: m[2].trim(),
      heading: (m[3] ?? '').trim() || null,
      alias: (m[4] ?? '').trim() || null,
      embed: m[1] === '!',
      start,
      end: start + m[0].length,
    })
  }
  return out
}

/** Chave de um link: nome do arquivo sem `.md`, em minúsculas e NFC (o acento é mantido). */
export function linkKey(target: string): string {
  let name = (target ?? '').trim().replace(/\\/g, '/').split('/').pop()?.trim() ?? ''
  if (name.toLowerCase().endsWith('.md')) name = name.slice(0, -3)
  return name.normalize('NFC').toLowerCase().trim()
}
