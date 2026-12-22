/** Dados de uma nota. cloze é o número de cN, começando em 1. */
export interface CardTemplate {
  front: string
  back: string
  fields: Readonly<Record<string, string>>
  cloze?: number
  typed?: string
  css?: string
  mediaFonts?: Readonly<Record<string, string>>
  lang?: string
}

const entities: Record<string, string> = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'" }
/** Nome do áudio como está em [sound:...] → nome de verdade. O Anki escreve & e aspas como entidades. */
export const soundName = (raw: string) => raw.replace(/&(?:#(\d{1,6})|(amp|lt|gt|quot|apos));/gi,
  (_, code, name) => code ? String.fromCodePoint(+code) : entities[name.toLowerCase()])
/** Nome da imagem em um src → nome de verdade. O src é um endereço, então %XX também é decodificado. */
export const fileName = (raw: string) => soundName(raw).replace(/(?:%[\da-f]{2})+/gi, code => {
  try { return decodeURIComponent(code) } catch { return code } // um % solto faz parte do nome
})

export const escapeHtml = (s: string) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
export const plain = (s: string) => reading(s, 'kanji')
  .replace(/<(script|style)\b[^>]*>[\s\S]*?<\/\1>/gi, '')
  .replace(/\[sound:[^\]]+\]/gi, '').replace(/<\/?(?:br|div|p|li)\b[^>]*>/gi, ' ')
  .replace(/<\/?[a-z][^>]*>/gi, '').replace(/&nbsp;/gi, ' ')
  .replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&amp;/g, '&')
  .replace(/\s+/g, ' ').trim()
const filled = (s: string) => Boolean(plain(s)) || /<(img|audio|video)\b|\[sound:/i.test(s)

/** Alinha por subsequência comum para não deslocar o restante após uma omissão. */
export function typeDiff(typed: string, expected: string): string {
  const a = Array.from(typed.normalize())
  const b = Array.from(expected.normalize())
  const parts: { kind: string; text: string }[] = []
  function span(kind: string, char: string) {
    const last = parts[parts.length - 1]
    if (last?.kind === kind) last.text += char
    else parts.push({ kind, text: char })
  }
  let i = 0
  let j = 0
  while (i < a.length && a[i] === b[j]) {
    span('Good', a[i++])
    j++
  }
  // Limita a matriz em campos importados muito longos.
  const rows = a.length - i
  const cols = b.length - j
  if (rows && cols && rows * cols <= 1_000_000) {
    const stride = cols + 1
    const scores = new Uint32Array((rows + 1) * stride)
    const pos = (x: number, y: number) => (a.length - x) * stride + b.length - y
    for (let x = a.length - 1; x >= i; x--) {
      for (let y = b.length - 1; y >= j; y--) {
        scores[pos(x, y)] = a[x] === b[y] ? 1 + scores[pos(x + 1, y + 1)]
          : Math.max(scores[pos(x + 1, y)], scores[pos(x, y + 1)])
      }
    }
    while (i < a.length && j < b.length) {
      if (a[i] === b[j]) {
        span('Good', a[i++])
        j++
      } else if (scores[pos(i + 1, j)] >= scores[pos(i, j + 1)]) span('Bad', a[i++])
      else span('Missed', b[j++])
    }
  }
  while (i < a.length) span('Bad', a[i++])
  while (j < b.length) span('Missed', b[j++])
  const line = (omit: string) => parts.filter(p => p.kind !== omit)
    .map(p => `<span class="type${p.kind}">${escapeHtml(p.text)}</span>`).join('')
  const got = typed && typed.normalize() !== expected.normalize()
    ? line('Missed') + '<br><span class="typearrow">&darr;</span><br>' : ''
  return `<code class="typeans">${got}${line('Bad')}</code>`
}

function deletion(value: string, number: number, back: boolean, only: boolean) {
  const selected: string[] = []
  let html = value
  const inner = /\{\{c(\d+)::((?:(?!\{\{c\d+::|\}\})[\s\S])*)\}\}/gi
  while (true) {
    const next = html.replace(inner, (_, n, body: string) => {
      const [answer, ...hint] = body.split('::')
      if (+n !== number) return answer
      const span = `<span class="cloze">${back ? answer : '[' + (hint.join('::') || '...') + ']'}</span>`
      selected.push(span)
      return span
    })
    if (html === next) break
    html = next
  }
  return only ? selected.join(', ') : html
}

function reading(value: string, filter: string) {
  const ruby = /<ruby\b[^>]*>([\s\S]*?)<\/ruby>/gi
  const converted = filter === 'furigana' ? value : value.replace(ruby, (_, body: string) => {
    const text = body.replace(/<rp\b[^>]*>[\s\S]*?<\/rp>/gi, '')
    const rt = /<rt\b[^>]*>([\s\S]*?)<\/rt>/gi
    return filter === 'kana' ? Array.from(text.matchAll(rt), m => m[1]).join('') : text.replace(rt, '')
  })
  return converted.replace(/ ?([\p{Script=Han}々〆ヶ]+)\[(?!sound:)([^\][\n]+)\]/gu, (_, base, kana) => {
    if (filter === 'kana') return kana
    if (filter === 'kanji') return base
    return `<ruby>${base}<rt>${kana}</rt></ruby>`
  })
}

function expand(template: string, card: CardTemplate, back: boolean, front = '') {
  const stack: { name: string; visible: boolean }[] = []
  const visible = () => !stack.length || stack[stack.length - 1].visible
  const field = (name: string) => name === 'FrontSide' ? front
    : Object.prototype.hasOwnProperty.call(card.fields, name) ? card.fields[name] : ''
  const html = template.split(/(\{\{[^{}]+\}\})/).map((token, index) => {
    if (index % 2 === 0) return visible() ? token : ''
    const tag = token.slice(2, -2).trim()
    const name = tag.slice(1).trim()
    if (tag.startsWith('#') || tag.startsWith('^')) {
      stack.push({ name, visible: visible() && filled(field(name)) === tag.startsWith('#') })
      return ''
    }
    if (tag.startsWith('/')) {
      if (stack.pop()?.name !== name) throw new Error(`Fechamento inesperado: ${name}`)
      return ''
    }
    if (!visible()) return ''
    const filters = tag.split(':').map(s => s.trim())
    const key = filters.pop()!
    let value = field(key)
    for (const filter of filters.reverse()) {
      switch (filter) {
        case 'text': value = escapeHtml(plain(value)); break
        case 'type':
          value = back ? typeDiff(plain(card.typed ?? ''), plain(value))
            : `<input type="text" class="typeans" autocomplete="off" data-anki-type="${escapeHtml(key).replace(/"/g, '&quot;')}">`
          break
        case 'cloze':
        case 'cloze-only':
          value = deletion(value, card.cloze ?? 1, back, filter === 'cloze-only' || filters.includes('type'))
          break
        case 'hint':
          value = filled(value) ? `<details class="hint"><summary>${escapeHtml(key)}</summary><div class="hint-body">${value}</div></details>` : ''
          break
        case 'kanji':
        case 'kana':
        case 'furigana': value = reading(value, filter); break
      }
    }
    return value
  }).join('')
  if (stack.length) throw new Error(`Seção sem fechamento: ${stack.pop()?.name}`)
  const sounds: string[] = []
  const clean = html.replace(/\[sound:([^\]]+)\]/gi, (_, file) => {
    sounds.push(soundName(file))
    return ''
  })
  return { html: clean, sounds: [...new Set(sounds)] }
}

/** Usa as declarações locais da nota e completa as fontes sem declaração. */
export function fontFaces(files: Readonly<Record<string, string>>, css = '') {
  const formats = { woff: 'woff', woff2: 'woff2', otf: 'opentype', ttf: 'truetype' }
  const local = /^_?([\p{L}\p{M}\d ._-]+)\.(woff2?|ttf|otf)$/iu
  const used = new Set<string>()
  function url(name: string) {
    used.add(name)
    const src = files[name] || '/api/kurisu/cards/media/' + encodeURIComponent(name)
    return `url("${src.replace(/["\\\r\n]/g, encodeURIComponent)}")`
  }
  const rules: string[] = []
  for (const [rule] of css.matchAll(/@font-face\s*\{[^{}]*\}/gi)) {
    const urls = Array.from(rule.matchAll(/url\(\s*["']?([^"')]+)["']?\s*\)/gi))
    if (!urls.length || urls.some(m => !local.test(m[1]))) continue
    let resolved = rule
    for (const [token, name] of urls) resolved = resolved.replace(token, () => url(name))
    rules.push(resolved)
  }
  for (const name of Object.keys(files)) {
    const match = local.exec(name)
    if (!match || used.has(name)) continue
    const format = formats[match[2].toLowerCase() as keyof typeof formats]
    rules.push(`@font-face{font-family:"${match[1]}";src:${url(name)} format("${format}");}`)
  }
  return rules.join('\n')
}

/** Expande HTML de Anki antes da sanitização pelo consumidor. FrontSide não repete áudio. */
export function renderCard(card: CardTemplate) {
  const front = expand(card.front, card, false)
  const back = expand(card.back, card, true, front.html.replace(/<input type="text" class="typeans"[^>]*>/g, ''))
  const content = front.html + back.html
  const explicit = content.match(/\blang\s*=\s*["'](ja(?:-JP)?)["']/i)
  const images = Array.from(content.matchAll(/<img\b[^>]*?\ssrc\s*=\s*(?:"([^"]+)"|'([^']+)'|([^\s>]+))/gi),
    m => fileName(m[1] ?? m[2] ?? m[3]))
  const japanese = explicit || /[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}]/u.test(Object.values(card.fields).join('') + content)
  return {
    images: [...new Set(images)],
    sounds: [...new Set([...front.sounds, ...back.sounds])],
    htmlFront: front.html, htmlBack: back.html,
    soundsFront: front.sounds, soundsBack: back.sounds,
    lang: japanese ? 'ja' : card.lang ?? null,
    fontFaceCss: fontFaces(card.mediaFonts ?? {}, card.css),
  }
}
