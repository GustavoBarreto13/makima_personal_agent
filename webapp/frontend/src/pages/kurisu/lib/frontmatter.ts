import { CST, isAlias, isMap, isScalar, isSeq, parseDocument, visit, type Scalar } from 'yaml'

export type TextEdit = { from: number; to: number; insert: string }
type Span = { from: number; to: number }
type Kind = 'text' | 'number' | 'boolean' | 'date' | 'datetime' | 'link' | 'list' | 'source'
type Atom = Span & { kind: Exclude<Kind, 'list' | 'source'>; text: string; raw: string; style?: Scalar['type'] }
type Entry = {
  key: string
  keySpan: Span
  row: Span
  valueSpan: Span
  text: string
  kind: Kind
  protected: boolean
  atoms: Atom[]
  flow: boolean
  commentsInside: boolean
}
type Result = { status: 'absent' | 'invalid' | 'source' | 'ready'; block?: Span; entries: Entry[]; error?: string }
export type PropertyOperation =
  | { type: 'add'; key: string; value: string }
  | { type: 'rename' | 'value'; key: string; value: string }
  | { type: 'remove'; key: string }
  | { type: 'move'; key: string; target: string }

const opening = /^---[ \t]*\r?\n/
const closing = /^---[ \t]*(?:\r?\n|$)/gm
const date = /^(\d{4})-(\d\d)-(\d\d)$/
const timestamp = /^\d{4}-\d\d-\d\d[Tt ]\d\d:\d\d:\d\d(?:\.\d+)?(?:[Zz]|[+-]\d\d(?::?\d\d)?)?$/
const wiki = /^\[\[[^\]\r\n]+\]\]$/
const leadingZero = /^[+-]?0\d/
const invalidYaml = 'Revise o YAML na fonte antes de editar as propriedades.'

function bounds(text: string) {
  const open = opening.exec(text)
  if (!open) return null
  const start = open[0].length
  closing.lastIndex = start
  const end = closing.exec(text)
  return { start, end: end?.index, after: end && end.index + end[0].length, eol: open[0].endsWith('\r\n') ? '\r\n' : '\n' }
}

export function frontmatterRange(text: string): Span | undefined {
  const block = bounds(text)
  return block?.after == null ? undefined : { from: 0, to: block.after }
}

export function withoutFrontmatter(text: string): string {
  return text.slice(frontmatterRange(text)?.to ?? 0)
}

function dateText(raw: string) {
  return raw.replace(date, '$3/$2/$1')
}

function civilDate(text: string) {
  const raw = text.replace(/^(\d\d)\/(\d\d)\/(\d{4})$/, '$3-$2-$1')
  const parts = date.exec(raw)
  if (!parts) return null
  const [, y, m, d] = parts
  const year = Number(y), month = Number(m), day = Number(d)
  const leap = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0)
  const days = [31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
  return day > 0 && day <= days[month - 1] ? raw : null
}

function atom(node: Scalar, raw: string, offset: number): Atom | undefined {
  if (!node.range || !['PLAIN', 'QUOTE_SINGLE', 'QUOTE_DOUBLE'].includes(node.type ?? '')) return undefined
  const [start, end] = node.range
  const token = raw.slice(start, end)
  if (/[\r\n]/.test(token)) return undefined
  const span = { from: start + offset, to: end + offset }
  const value = String(node.value ?? '')
  const plain = node.type === 'PLAIN'
  const kind = wiki.test(value) ? 'link'
    : !plain || leadingZero.test(token) ? 'text'
    : civilDate(token) ? 'date'
    : timestamp.test(token) ? 'datetime'
    : ['number', 'bigint'].includes(typeof node.value) ? 'number'
    : typeof node.value === 'boolean' ? 'boolean' : 'text'
  const text = kind === 'date' ? dateText(token) : plain && token ? token : value
  return { ...span, kind, text, style: node.type, raw: token }
}

function parseYaml(raw: string) {
  // Sem tipos customizados e sem conversão para JS, que expandiria aliases.
  return parseDocument(raw, { schema: 'core', version: '1.2', uniqueKeys: true, keepSourceTokens: true, intAsBigInt: true })
}

function lineStart(text: string, position: number) {
  return position === 0 ? 0 : text.lastIndexOf('\n', position - 1) + 1
}

function lineEnd(text: string, position: number) {
  const next = text.indexOf('\n', position)
  return next === -1 ? text.length : next + 1
}

function technical(key: string, value?: string) {
  return /^(agente|id|excalidraw-plugin)$/i.test(key) || (key.toLowerCase() === 'tipo' && /^(codigo|desenho)$/i.test(value ?? ''))
}

export function readFrontmatter(md: string): Result {
  const header = bounds(md)
  if (!header) return { status: 'absent', entries: [] }
  if (header.end == null || header.after == null) return { status: 'invalid', entries: [], error: 'O YAML inicial está sem delimitador de fechamento.' }
  const { start, end, after } = header
  const block = { from: 0, to: after }
  const raw = md.slice(start, end)
  const doc = parseYaml(raw)
  const invalid = { status: 'invalid', block, entries: [], error: invalidYaml } as const
  if (doc.errors.length || doc.warnings.length) return { ...invalid, entries: [] }
  const source = { status: 'source', block, entries: [], error: 'Esta estrutura pode ser editada na fonte.' } as const
  if (!doc.contents) return { status: 'ready', block, entries: [] }
  if (!isMap(doc.contents) || doc.contents.flow || /^%/m.test(raw)) return { ...source, entries: [] }

  const entries: Entry[] = []
  const names = new Set<string>()
  const linked = doc.contents.items.some(({ key }) => isScalar(key) && String(key.value).toLowerCase() === 'agente')
  for (const { key, value } of doc.contents.items) {
    if (!isScalar(key) || typeof key.value !== 'string' || !key.range || key.anchor || key.tag ||
        key.range[0] !== lineStart(raw, key.range[0]) || names.has(key.value)) return { ...source, entries: [] }
    names.add(key.value)
    const keySpan = { from: start + key.range[0], to: start + key.range[1] }
    const nodeRange = value?.range
    const colon = raw.indexOf(':', key.range[1])
    const valueSpan = nodeRange ? { from: start + nodeRange[0], to: start + nodeRange[1] }
      : { from: start + colon + 1, to: start + colon + 1 }
    const token = md.slice(valueSpan.from, valueSpan.to)
    const nextLine = token.endsWith('\n') ? valueSpan.to : lineEnd(md, valueSpan.to)
    let special = false
    let commentsInside = false
    if (value) visit(value, { Node: (_, node) => {
      if (isAlias(node) || node.anchor || node.tag) special = true
      if (node.commentBefore || (node !== value && node.comment)) commentsInside = true
    } })
    if (isSeq(value) && value.srcToken?.type === 'flow-collection') {
      // Uma lista vazia pode guardar o comentário num item do CST sem nó YAML.
      CST.visit({ start: [], value: value.srcToken }, item => {
        const tail = item.value && 'end' in item.value ? item.value.end : undefined
        if ([...item.start, ...(item.sep ?? []), ...(tail ?? [])].some(token =>
          token.type === 'comment' && token.offset + start < valueSpan.to)) commentsInside = true
      })
    }
    const scalar = isScalar(value) ? atom(value, raw, start) : undefined
    const list = isSeq(value) ? value.items.map(item => isScalar(item) ? atom(item, raw, start) : undefined) : undefined
    const atoms = scalar ? [scalar] : list?.every((item): item is Atom => !!item) ? list : []
    const kind = special ? 'source' : scalar ? scalar.kind : wiki.test(token) ? 'link' : list && atoms === list ? 'list'
      : value == null ? 'text' : 'source'
    const text = kind === 'list' ? atoms.map(item => item.text).join('\n') : scalar?.text ?? token
    // Comentário em linha pertence ao campo. Comentários entre linhas ficam no lugar.
    entries.push({
      key: key.value, keySpan, row: { from: keySpan.from, to: nextLine }, valueSpan, kind, text, atoms,
      flow: isSeq(value) && Boolean(value.flow),
      protected: technical(key.value, text) || (linked && key.value.toLowerCase() === 'tipo'),
      commentsInside,
    })
  }
  return { status: 'ready', block, entries }
}

export function applyTextEdits(md: string, edits: readonly TextEdit[]): string {
  return edits.reduceRight((text, { from, to, insert }) => text.slice(0, from) + insert + text.slice(to), md)
}

function quote(text: string, style?: Scalar['type']) {
  return style === 'QUOTE_SINGLE' && !/[\r\n]/.test(text) ? "'" + text.replaceAll("'", "''") + "'" : JSON.stringify(text)
}

function scalarText(text: string, existing?: Atom, flow = false): string {
  const kind = existing?.kind
  if (!existing && leadingZero.test(text)) return quote(text)
  if (!existing && !flow && !wiki.test(text) && /^[\["']/.test(text)) {
    const doc = parseYaml(text)
    const node = doc.contents
    if (!doc.errors.length && !doc.warnings.length && node?.range?.[1] === text.length &&
        (isScalar(node) && (node.type === 'QUOTE_SINGLE' || node.type === 'QUOTE_DOUBLE') && !node.tag && !node.anchor ||
          isSeq(node) && node.flow && !node.tag && !node.anchor &&
          node.items.every(item => isScalar(item) && !item.tag && !item.anchor && !!atom(item, text, 0)))) return text
  }
  if (kind === 'date') {
    const normalized = civilDate(text)
    if (!normalized) throw new Error('Informe uma data válida em DD/MM/AAAA.')
    return normalized
  }
  if (kind === 'datetime' && !timestamp.test(text)) throw new Error('Use data e hora no formato ISO, com o fuso original se houver.')
  if (kind === 'boolean' && !/^(true|false)$/i.test(text)) throw new Error('Informe true ou false.')
  if (kind === 'number') {
    const candidate = parseYaml(text).contents
    if (!isScalar(candidate) || !['number', 'bigint'].includes(typeof candidate.value) || candidate.range?.[1] !== text.length ||
        candidate.type !== 'PLAIN' || leadingZero.test(text) || /^\./.test(text) && !Number.isFinite(Number(text))) {
      throw new Error('Informe um número válido.')
    }
  }
  if (kind === 'link' && !wiki.test(text)) throw new Error('Use o formato [[Nota]].')
  if (existing?.style === 'QUOTE_SINGLE' || existing?.style === 'QUOTE_DOUBLE') return quote(text, existing.style)
  if (kind && kind !== 'text' || !kind && (civilDate(text) || timestamp.test(text) || /^(?:true|false|[+-]?(?:0|[1-9]\d*)(?:\.\d+)?(?:e[+-]?\d+)?)$/i.test(text))) {
    return wiki.test(text) ? quote(text) : text
  }
  const candidate = parseYaml(flow ? '[x, ' + text + ']' : text)
  const node = flow && isSeq(candidate.contents) && candidate.contents.items.length === 2 ? candidate.contents.items[1] : candidate.contents
  if (text && !candidate.errors.length && !candidate.warnings.length && isScalar(node) && !node.tag && !node.anchor &&
      node.type === 'PLAIN' && !/[\r\n]/.test(text) && (node.value === text || leadingZero.test(text)) &&
      !civilDate(text) && !timestamp.test(text) && !/(^|\s)#/.test(text)) return text
  return quote(text)
}

function listEdits(md: string, entry: Entry, text: string, eol: string): TextEdit[] {
  const values = text === '' ? [] : text.split('\n')
  const { atoms, valueSpan, flow } = entry
  if (values.length === atoms.length) {
    return atoms.flatMap((part, i) => part.text === values[i] ? [] : [{ from: part.from, to: part.to, insert: scalarText(values[i], part, flow) }])
  }
  const shared = atoms.slice(0, values.length).map((part, i) => part.text === values[i] ? part.raw : scalarText(values[i], part, flow))
  const added = values.slice(atoms.length).map(value => scalarText(value, undefined, flow))
  if (flow && atoms.length && values.length) {
    const last = atoms.at(-1)!
    if (values.length > atoms.length && !/(^|\s)#/.test(md.slice(last.to, valueSpan.to))) {
      return [
        ...listEdits(md, entry, values.slice(0, atoms.length).join('\n'), eol),
        { from: last.to, to: last.to, insert: ', ' + added.join(', ') },
      ]
    }
    if (!entry.commentsInside) return [
      ...atoms.slice(0, values.length).flatMap((part, i) => part.text === values[i] ? [] : [{ from: part.from, to: part.to, insert: shared[i] }]),
      { from: atoms[values.length - 1].to, to: last.to, insert: '' },
    ]
  }
  if (flow && !entry.commentsInside) return [{ ...valueSpan, insert: '[' + [...shared, ...added].join(', ') + ']' }]
  if (!flow && atoms.length && values.length > atoms.length) {
    const last = atoms.at(-1)!
    const prefix = md.slice(lineStart(md, last.from), last.from)
    if (/^ *- +$/.test(prefix)) {
      const to = entry.row.to
      return [
        ...listEdits(md, entry, values.slice(0, atoms.length).join('\n'), eol),
        { from: to, to, insert: added.map(token => prefix + token + eol).join('') },
      ]
    }
  }
  if (!flow && values.length && !entry.commentsInside) {
    return [
      ...atoms.slice(0, values.length).flatMap((part, i) => part.text === values[i] ? [] : [{ from: part.from, to: part.to, insert: shared[i] }]),
      { from: lineStart(md, atoms[values.length].from), to: entry.row.to, insert: '' },
    ]
  }
  if (!flow && !entry.commentsInside && !values.length) {
    const from = entry.keySpan.to + md.slice(entry.keySpan.to).indexOf(':') + 1
    if (/#[^\r\n]*/.test(md.slice(from, atoms[0]?.from ?? entry.row.to))) {
      throw new Error('Edite a estrutura desta lista na fonte para preservar os comentários.')
    }
    return [{ from, to: entry.row.to, insert: ' []' + eol }]
  }
  throw new Error('Edite a estrutura desta lista na fonte para preservar os comentários.')
}

function validateKey(key: string, entries: Entry[]) {
  const parsed = parseYaml(key)
  if (!key || key !== key.trim() || /[:\r\n]/.test(key) || parsed.errors.length || !isScalar(parsed.contents) ||
      parsed.contents.type !== 'PLAIN' || parsed.contents.value !== key || parsed.contents.tag || parsed.contents.anchor) {
    throw new Error('Informe um nome simples para a propriedade.')
  }
  if (entries.some(entry => entry.key === key)) throw new Error('Já existe uma propriedade com esse nome.')
  if (technical(key) || (key.toLowerCase() === 'tipo' && entries.some(entry => entry.key.toLowerCase() === 'agente'))) {
    throw new Error('Essa propriedade pertence ao vínculo ou ao formato da nota.')
  }
}

export function editFrontmatter(md: string, operation: PropertyOperation): TextEdit[] {
  const meta = readFrontmatter(md)
  if (meta.status === 'invalid' || meta.status === 'source') throw new Error(meta.error)
  const header = bounds(md)
  const eol = header?.eol ?? (md.match(/\r?\n/)?.[0] ?? '\n')
  const entry = meta.entries.find(item => item.key === operation.key)
  let edits: TextEdit[]
  if (operation.type === 'add') {
    validateKey(operation.key, meta.entries)
    if (technical(operation.key, operation.value)) throw new Error('Essa propriedade pertence ao formato da nota.')
    const field = operation.key + ': ' + scalarText(operation.value) + eol
    const from = header?.end ?? 0
    edits = [{ from, to: from, insert: header ? field : '---' + eol + field + '---' + eol }]
  } else {
    if (!entry || entry.protected || entry.kind === 'source') throw new Error('Essa propriedade está protegida no formulário.')
    if (operation.type === 'rename') {
      if (operation.value === entry.key) return []
      validateKey(operation.value, meta.entries)
      if (technical(operation.value, entry.text)) throw new Error('Essa propriedade pertence ao formato da nota.')
      const original = md.slice(entry.keySpan.from, entry.keySpan.to)
      const insert = original.startsWith("'") ? quote(operation.value, 'QUOTE_SINGLE') :
        original.startsWith('"') ? quote(operation.value) : operation.value
      edits = [{ ...entry.keySpan, insert }]
    } else if (operation.type === 'value') {
      if (operation.value === entry.text) return []
      if (technical(entry.key, operation.value)) throw new Error('Essa propriedade pertence ao formato da nota.')
      edits = entry.kind === 'list' ? listEdits(md, entry, operation.value, eol) : [{
        ...entry.valueSpan, insert: (entry.valueSpan.from === entry.valueSpan.to && !/\s/.test(md[entry.valueSpan.from - 1]) ? ' ' : '') +
          scalarText(operation.value, entry.atoms[0] ?? (entry.kind === 'link' ? { ...entry.valueSpan, kind: 'link', text: entry.text, raw: entry.text } : undefined)) +
          (md[entry.valueSpan.to] === '#' ? ' ' : ''),
      }]
    } else if (operation.type === 'remove') {
      const remaining = md.slice(header!.start, entry.row.from) + md.slice(entry.row.to, header!.end)
      const removeBlock = !remaining.trim()
      const tail = md.slice(entry.valueSpan.to, entry.row.to)
      const comment = /^([ \t]*#[^\r\n]*)(\r?\n)?$/.exec(tail)
      if (entry.commentsInside || (!comment && /#[^\r\n]*/.test(md.slice(entry.keySpan.to, entry.valueSpan.from)))) {
        throw new Error('Remova este campo na fonte para decidir o destino dos comentários.')
      }
      edits = [{ ...(removeBlock && !comment ? meta.block! : entry.row), insert: comment ? comment[1].trimStart() + (comment[2] ?? '') : '' }]
    } else if (operation.type === 'move') {
      const target = meta.entries.find(item => item.key === operation.target)
      if (!target || target === entry) return []
      const first = Math.min(meta.entries.indexOf(entry), meta.entries.indexOf(target))
      const last = Math.max(meta.entries.indexOf(entry), meta.entries.indexOf(target))
      const rows = meta.entries.slice(first, last + 1)
      const preceding = meta.entries[first - 1]?.row.to ?? header!.start
      if (rows.some((item, i) => item.kind === 'source' || md.slice(i ? rows[i - 1].row.to : preceding, item.row.from).trim())) {
        throw new Error('Reordene na fonte para decidir a quais campos pertencem os comentários.')
      }
      const destination = target.row.from < entry.row.from ? target.row.from : target.row.to
      edits = [{ ...entry.row, insert: '' }, { from: destination, to: destination, insert: md.slice(entry.row.from, entry.row.to) }]
        .sort((a, b) => a.from - b.from || a.to - b.to)
    } else {
      return []
    }
  }
  const error = validateFrontmatterSource(md, applyTextEdits(md, edits))
  if (error) throw new Error(error)
  return edits
}

function protectedSignature(md: string, meta: Result) {
  const raw = meta.block ? md.slice(0, meta.block.to) : ''
  if (!raw) return '[[],[]]'
  const header = bounds(raw)!
  const content = raw.slice(header.start, header.end)
  const mapping = parseYaml(content).contents
  const fields = isMap(mapping) ? mapping.items.flatMap(({ key, value }) => {
    if (!isScalar(key) || !key.range) return []
    return [{ name: String(key.value), text: isScalar(value) ? String(value.value) : '',
      raw: content.slice(key.range[0], value?.range?.[1] ?? key.range[1]) }]
  }) : []
  const lines = [...content.matchAll(/^(agente|tipo|id|excalidraw-plugin)[ \t]*:[ \t]*([^\r\n]*)/gim)]
  const linked = fields.some(field => field.name.toLowerCase() === 'agente') || lines.some(([, key]) => key.toLowerCase() === 'agente')
  const protectedKey = (name: string, text: string) => technical(name, text) || (linked && name.toLowerCase() === 'tipo')
  return JSON.stringify([
    fields.filter(({ name, text }) => protectedKey(name, text)).map(field => field.raw).sort(),
    lines.filter(([, name, text]) => protectedKey(name, text.replace(/[ \t]+#.*$/, '').trim().replace(/^(['"])(.*)\1$/, '$2')))
      .map(([line]) => line.replace(/[ \t]+#.*$/, '').trimEnd()).sort(),
  ])
}

/** Compara o último texto aceito com o candidato antes de enviar ao NoteSaver. */
export function validateFrontmatterSource(before: string, after: string): string | undefined {
  if (before === after) return undefined
  const previous = readFrontmatter(before)
  const next = readFrontmatter(after)
  if (previous.block && next.block && before.slice(0, previous.block.to) === after.slice(0, next.block.to)) return undefined
  if (next.status === 'invalid') return next.error
  if (previous.status === 'invalid') {
    const header = before.slice(0, previous.block?.to ?? before.length)
    if (/^['"]?(?:agente|tipo|id|excalidraw-plugin)['"]?\s*:/im.test(header)) {
      return 'Valide os campos técnicos no fluxo de vínculo antes de salvar este YAML.'
    }
  }
  if (protectedSignature(before, previous) !== protectedSignature(after, next)) {
    return 'Use a ação de vínculo ou de formato da nota para mudar os campos técnicos.'
  }
}
