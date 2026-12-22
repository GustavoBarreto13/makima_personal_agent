// Regras puras da oclusão de imagem: sem React, sem DOM e sem rede.
// Coordenadas são frações da imagem (0 = esquerda/topo, 1 = direita/base), com 4 casas, como no Anki.
import { escapeHtml, fileName } from './templates'

export type OcclusionMode = 'hide_all' | 'hide_one'
export type Shape = 'rect' | 'ellipse'
/** Máscara como o servidor a lê e grava. Máscaras com o mesmo `ord` são um card só; sem `ord`, o servidor numera. */
export interface Mask {
  shape: Shape | 'polygon' | 'text'
  ord?: number
  left?: number; top?: number; width?: number; height?: number; rx?: number; ry?: number
  points?: [number, number][]
  text?: string
  extra?: Record<string, string> // propriedades do Anki: voltam como vieram
}
export interface Occlusion { mode: OcclusionMode; image: string | null; field: string; image_field: string | null; masks: Mask[] }
/** Máscara na tela. `key` a identifica entre versões; `group` junta máscaras que ainda não têm número. */
export interface Drawn extends Mask { key: string; group?: string }
export interface Drawing { mode: OcclusionMode; image: string | null; masks: Drawn[] }
export interface Box { left: number; top: number; width: number; height: number }

const MIN = 0.01 // menor lado de uma máscara
const round = (n: number) => Math.round(n * 1e4) / 1e4
const clamp = (n: number, min: number, max: number) => Math.min(max, Math.max(min, n))

/** Dá a cada máscara do servidor uma identidade que se repete na próxima leitura. */
export function numbered(masks: readonly Mask[]): Drawn[] {
  const seen = new Map<number, number>()
  return masks.map(mask => {
    const ord = mask.ord ?? 0
    const n = seen.get(ord) ?? 0
    seen.set(ord, n + 1)
    return { ...mask, key: ord + ':' + n }
  })
}

// ── cards e grupos ──
const cardOf = (m: Drawn) => String(m.ord ?? m.group ?? m.key)
const asks = (m: Mask) => m.shape !== 'text' // rótulo de texto não vira card
/** Número mostrado em cada máscara: 1, 2, 3… na ordem em que os cards aparecem. */
export function cardNumbers(masks: readonly Drawn[]) {
  const cards = new Map<string, number>()
  const numbers = new Map<string, number>()
  for (const m of masks.filter(asks)) {
    if (!cards.has(cardOf(m))) cards.set(cardOf(m), cards.size + 1)
    numbers.set(m.key, cards.get(cardOf(m))!)
  }
  return numbers
}
export const cardCount = (masks: readonly Drawn[]) => new Set(cardNumbers(masks).values()).size
const cardsOf = (masks: readonly Drawn[], keys: readonly string[]) => new Set(masks.filter(m => asks(m) && keys.includes(m.key)).map(cardOf))
export const canGroup = (masks: readonly Drawn[], keys: readonly string[]) => cardsOf(masks, keys).size > 1
export function canSplit(masks: readonly Drawn[], keys: readonly string[]) {
  const cards = cardsOf(masks, keys)
  return [...cards].some(card => masks.filter(m => asks(m) && cardOf(m) === card).length > 1)
}
/** Junta os cards das máscaras escolhidas. Fica o menor número existente, para manter o histórico dele. */
export function grouped(masks: readonly Drawn[], keys: readonly string[], group: string): Drawn[] {
  const cards = cardsOf(masks, keys)
  const inside = (m: Drawn) => asks(m) && cards.has(cardOf(m))
  const ords = masks.filter(inside).flatMap(m => m.ord ?? [])
  const card = ords.length ? { ord: Math.min(...ords), group: undefined } : { ord: undefined, group }
  return masks.map(m => inside(m) ? { ...m, ...card } : m)
}
/** Cada máscara volta a ser um card. A primeira de cada grupo fica com o número, e o histórico, do grupo. */
export function ungrouped(masks: readonly Drawn[], keys: readonly string[]): Drawn[] {
  const cards = cardsOf(masks, keys)
  const first = new Set<string>()
  return masks.map(m => {
    const card = cardOf(m)
    if (!asks(m) || !cards.has(card)) return m
    if (first.has(card)) return { ...m, ord: undefined, group: undefined }
    first.add(card)
    return { ...m, group: undefined }
  })
}

// ── geometria ──
export function boxOf(m: Mask): Box {
  if (m.shape === 'polygon') {
    const xs = (m.points ?? []).map(p => p[0])
    const ys = (m.points ?? []).map(p => p[1])
    const left = Math.min(...xs)
    const top = Math.min(...ys)
    return { left, top, width: round(Math.max(...xs) - left), height: round(Math.max(...ys) - top) }
  }
  const { left = 0, top = 0 } = m
  if (m.shape === 'text') return { left, top, width: 0, height: 0 }
  return m.shape === 'ellipse' ? { left, top, width: round((m.rx ?? 0) * 2), height: round((m.ry ?? 0) * 2) } : { left, top, width: m.width ?? 0, height: m.height ?? 0 }
}
/** Máscara nova entre dois cantos quaisquer. */
export function shaped(shape: Shape, a: readonly [number, number], b: readonly [number, number]): Mask {
  const [x1, y1, x2, y2] = [a[0], a[1], b[0], b[1]].map(n => clamp(n, 0, 1))
  const width = Math.max(MIN, Math.abs(x2 - x1))
  const height = Math.max(MIN, Math.abs(y2 - y1))
  const at = { left: round(Math.min(x1, x2, 1 - width)), top: round(Math.min(y1, y2, 1 - height)) }
  return shape === 'rect' ? { shape, ...at, width: round(width), height: round(height) } : { shape, ...at, rx: round(width / 2), ry: round(height / 2) }
}
/** Move sem deixar sair da imagem. O que já veio passando da borda não é empurrado. */
export function moved<T extends Mask>(mask: T, dx: number, dy: number): T {
  const box = boxOf(mask)
  const x = clamp(dx, Math.min(0, -box.left), Math.max(0, 1 - box.left - box.width))
  const y = clamp(dy, Math.min(0, -box.top), Math.max(0, 1 - box.top - box.height))
  if (mask.shape === 'polygon') return { ...mask, points: mask.points?.map(([px, py]) => [round(px + x), round(py + y)]) }
  return { ...mask, left: round(box.left + x), top: round(box.top + y) }
}
const angleOf = (m: Mask) => Number(m.extra?.angle) || 0
/** Polígono, rótulo e máscara girada vêm do Anki: aqui eles se movem, mas não mudam de tamanho. */
export const canResize = (m: Mask) => (m.shape === 'rect' || m.shape === 'ellipse') && !angleOf(m)
/** Puxa o canto de baixo, à direita. */
export function resized<T extends Mask>(mask: T, dx: number, dy: number): T {
  if (!canResize(mask)) return mask
  const { left, top, width, height } = boxOf(mask)
  const w = clamp(width + dx, MIN, Math.max(MIN, 1 - left))
  const h = clamp(height + dy, MIN, Math.max(MIN, 1 - top))
  return mask.shape === 'rect' ? { ...mask, width: round(w), height: round(h) } : { ...mask, rx: round(w / 2), ry: round(h / 2) }
}
const percent = (n: number) => round(n * 100) + '%'
/** Posição em CSS, igual no editor e no estudo. O Anki gira em torno do canto de cima, à esquerda. */
export function placement(m: Mask): Record<string, string> {
  const box = boxOf(m)
  const style: Record<string, string> = { left: percent(box.left), top: percent(box.top) }
  if (m.shape !== 'text') Object.assign(style, { width: percent(box.width), height: percent(box.height) })
  if (m.shape !== 'polygon' && angleOf(m)) style.transform = `rotate(${angleOf(m)}deg)`
  return style
}
/** Tamanho da letra de um rótulo, relativo à altura da imagem. */
export const labelSize = (m: Mask) => round((Number(m.extra?.fs) || 0.05) * (Number(m.extra?.scale) || 1) * 100) + 'cqh'
/** Largura que sobra à direita do rótulo. Girado, ele cresce em outra direção. */
export const labelRoom = (m: Mask) => angleOf(m) ? undefined : percent(clamp(1 - (m.left ?? 0), 0, 1))

// ── juntar versões ──
const plainMask = ({ shape, ord, left, top, width, height, rx, ry, points, text, extra }: Mask) => {
  const n = (v?: number) => v === undefined ? undefined : round(v)
  return { shape, ord, left: n(left), top: n(top), width: n(width), height: n(height), rx: n(rx), ry: n(ry),
    points: points?.map(p => p.map(round)), text, extra: Object.entries(extra ?? {}).sort(([a], [b]) => a < b ? -1 : 1) }
}
const drawnKey = (m: Drawn) => JSON.stringify([plainMask(m), m.ord === undefined ? m.group : undefined])
const shapeKey = (m: Mask) => JSON.stringify({ ...plainMask(m), ord: undefined })
export const sameMasks = (a: readonly Drawn[], b: readonly Drawn[]) => a.length === b.length && a.every((m, i) => drawnKey(m) === drawnKey(b[i]))
export const sameDrawing = (a: Drawing, b: Drawing) => a.mode === b.mode && a.image === b.image && sameMasks(a.masks, b.masks)
/** O mesmo desenho, sem olhar os números que o servidor deu. */
export const sameShapes = (a: readonly Mask[], b: readonly Mask[]) => a.length === b.length && a.every((m, i) => shapeKey(m) === shapeKey(b[i]))

/** O que `mine` mudou em relação a `base` vale; o resto acompanha `theirs`. */
export function mergeDrawing(theirs: Drawing, base: Drawing, mine: Drawing): Drawing {
  const pick = <K extends 'mode' | 'image'>(name: K): Drawing[K] => mine[name] !== base[name] ? mine[name] : theirs[name]
  return { mode: pick('mode'), image: pick('image'), masks: mergeMasks(theirs.masks, base.masks, mine.masks) }
}
function mergeMasks(theirs: Drawn[], base: Drawn[], mine: Drawn[]): Drawn[] {
  if (sameMasks(theirs, base)) return mine
  if (sameMasks(mine, base)) return theirs
  const [t, b, m] = [theirs, base, mine].map(list => new Map(list.map(x => [x.key, x])))
  const changed = (x: Drawn) => !b.has(x.key) || drawnKey(b.get(x.key)!) !== drawnKey(x)
  const kept = theirs.flatMap(x => {
    const own = m.get(x.key)
    return own ? changed(own) ? own : x : b.has(x.key) ? [] : x
  })
  // Um número que sumiu do servidor é de um card apagado: a máscara mexida aqui segue como card novo.
  const gone = (x: Drawn) => x.ord !== undefined && base.some(y => y.ord === x.ord) && !theirs.some(y => y.ord === x.ord)
  const revive = (x: Drawn): Drawn => gone(x) ? { ...x, ord: undefined, group: 'g' + x.ord } : x
  const added = mine.filter(x => !t.has(x.key) && changed(x) && (b.has(x.key) || !theirs.some(y => !b.has(y.key) && shapeKey(y) === shapeKey(x))))
  return [...kept, ...added].map(revive)
}
/** O que mudou nos dois lados, para a pessoa saber antes de salvar. */
export function clashesOf(theirs: Drawing, base: Drawing, mine: Drawing): string[] {
  const three = (name: 'mode' | 'image') => new Set([theirs[name], base[name], mine[name]]).size === 3
  const at = (d: Drawing, key: string) => { const x = d.masks.find(y => y.key === key); return x ? drawnKey(x) : '' }
  const found = base.masks.some(({ key }) => new Set([at(theirs, key), at(base, key), at(mine, key)]).size === 3) ? ['Máscaras'] : []
  if (three('image')) found.push('Imagem')
  return found
}

// ── envio ──
/**
 * Máscaras no formato do servidor. `held` avisa que ficaram para um segundo envio: em uma nota existente, um grupo só
 * de máscaras novas ainda não tem número. A primeira vai sozinha, e as outras seguem com o número que ela ganhar.
 */
export function wire(masks: readonly Drawn[], creating: boolean) {
  const numbers = cardNumbers(masks)
  const explicit = creating && new Set(numbers.values()).size < numbers.size // há grupo: a nota nova numera todas
  const groups = new Set<string>()
  const sent = masks.filter(m => {
    if (creating || m.ord !== undefined || !m.group) return true
    if (groups.has(m.group)) return false
    groups.add(m.group)
    return true
  })
  return {
    keys: sent.map(m => m.key), held: sent.length < masks.length,
    masks: sent.map(({ key, group: _, ord, ...mask }): Mask => {
      const n = explicit ? numbers.get(key) : ord
      return asks(mask) && n !== undefined ? { ...mask, ord: n } : mask
    }),
  }
}
/** Passa para a tela os números que o servidor deu, na mesma ordem do envio. */
export function adopt(masks: readonly Drawn[], keys: readonly string[], reply: readonly Mask[]): Drawn[] {
  const ords = new Map(keys.map((key, i) => [key, reply[i]?.ord]))
  const next = masks.map(m => ords.get(m.key) === undefined ? m : { ...m, ord: ords.get(m.key) })
  const groups = new Map(next.flatMap(m => m.group && m.ord !== undefined ? [[m.group, m.ord] as const] : []))
  return next.map(m => m.group && groups.has(m.group) ? { ...m, ord: groups.get(m.group), group: undefined } : m)
}

// ── estudo ──
/** Tira do campo o código das máscaras. O comentário no lugar mantém o campo preenchido para as seções do modelo. */
export const hideMasks = (html: string) => html.replace(/\{\{c\d+::image-occlusion:(?:(?!\}\})[\s\S])*\}\}(?:<br\s*\/?>)?/gi, '<!--io-->')

const css = (style: Record<string, string>) => Object.entries(style).map(([k, v]) => k + ':' + v).join(';')
function layer(m: Mask, state: 'asked' | 'answer' | 'covered') {
  const sign = state === 'asked' ? '<b>?</b>' : ''
  if (m.shape !== 'polygon') return `<div data-mask="${state}" data-shape="${m.shape}" style="${css(placement(m))}">${sign}</div>`
  return `<svg data-mask="${state}" viewBox="0 0 1 1" preserveAspectRatio="none"><polygon points="${(m.points ?? []).map(p => p.join(',')).join(' ')}"/></svg>`
    + (sign && `<div data-shape="sign" style="${css(placement(m))}">${sign}</div>`)
}
/** Põe as máscaras sobre a imagem do card já montado, no lugar do script que só existe dentro do Anki. */
export function drawOcclusion(html: string, { mode, image, masks }: Occlusion, templateOrd: number, back: boolean) {
  const mine = masks.filter(m => asks(m) && m.ord === templateOrd + 1)
  const others = mode === 'hide_all' ? masks.filter(m => asks(m) && !mine.includes(m)) : []
  const layers = others.map(m => layer(m, 'covered')).join('')
    + masks.filter(m => !asks(m)).map(m => `<span data-shape="text" style="${css({ ...placement(m), 'font-size': labelSize(m) })}">${escapeHtml(m.text ?? '')}</span>`).join('')
    + mine.map(m => layer(m, back ? 'answer' : 'asked')).join('')
  let drawn = false
  const out = html
    .replace(/<script\b[^>]*>(?:(?!<\/script)[\s\S])*imageOcclusion[\s\S]*?<\/script\s*>/gi, '')
    .replace(/<canvas\b[^>]*\bid\s*=\s*["']?image-occlusion-canvas\b[^>]*>(?:\s*<\/canvas>)?/gi, '')
    .replace(/<button\b[^>]*\bid\s*=\s*["']?toggle\b[\s\S]*?<\/button>/gi, '')
    .replace(/<img\b[^>]*?\ssrc\s*=\s*(?:"([^"]+)"|'([^']+)'|([^\s>]+))[^>]*>/gi, (tag, a, b, c) => {
      if (fileName(a ?? b ?? c) !== image) return tag
      drawn = true
      return `<div class="kc-io">${tag}<div>${layers}</div></div>`
    })
  return drawn && mine.length ? out : out + '<p>A máscara deste card não pôde ser desenhada. Você pode seguir ou abrir Editar.</p>'
}
