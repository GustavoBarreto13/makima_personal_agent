// Regras puras da mídia de um campo: sem React, sem DOM e sem rede.
// No campo a mídia é uma etiqueta do Anki: [sound:arquivo] ou <img src="arquivo">.
import { fileName, plain, soundName } from './templates'

export interface FieldMedia { kind: 'image' | 'audio'; name: string; tag: string; at: number }
/** Uma mídia que entrou ou saiu de um campo, com o texto de antes e o de depois. */
export interface MediaChange { tag: string; before: string; after: string; added: boolean }
export type SpeechLang = 'ja' | 'en' | 'pt'

const TAG = String.raw`\[sound:[^\]\n]+\]|<img\b[^>]*>`
const tailPattern = new RegExp(String.raw`\n?(?:(?:${TAG})\s*)+$`, 'i')

/** Mídias do campo, na ordem em que aparecem. */
export function mediaIn(text: string): FieldMedia[] {
  return Array.from(text.matchAll(new RegExp(TAG, 'gi'))).flatMap(({ 0: tag, index: at }): FieldMedia[] => {
    if (tag.startsWith('[')) return [{ kind: 'audio', name: soundName(tag.slice(7, -1)), tag, at }]
    const src = /\ssrc\s*=\s*(?:"([^"]+)"|'([^']+)'|([^\s>]+))/i.exec(tag)
    return src ? [{ kind: 'image', name: fileName(src[1] ?? src[2] ?? src[3]), tag, at }] : []
  })
}

/** Separa o que a pessoa escreve da mídia do fim, que a tela mostra como itens e não como código. */
export function splitMedia(text: string) {
  const at = tailPattern.exec(text)?.index ?? text.length
  return { body: text.slice(0, at), tail: text.slice(at) }
}
// A separação engole uma quebra de linha; repetir a quebra preserva a que a pessoa digitou.
const join = (body: string, tail: string) => body + (tail && body.endsWith('\n') && !tail.startsWith('\n') ? '\n' : '') + tail

/** Troca só o texto digitado e mantém a mídia do fim. */
export const withBody = (old: string, body: string) => join(body, splitMedia(old).tail)

/** Coloca a mídia no fim do campo. A imagem vai para uma linha própria. */
export function addTag(text: string, tag: string) {
  const { body, tail } = splitMedia(text)
  const line = body && tag.startsWith('<') ? '\n' : ''
  return tail ? text + line + tag : join(body, line + tag)
}

export function removeAt(text: string, { at, tag }: Pick<FieldMedia, 'at' | 'tag'>) {
  const { body } = splitMedia(text)
  // No fim do campo, a quebra que deixava a mídia em linha própria sai junto.
  const from = at > body.length && text[at - 1] === '\n' ? at - 1 : at
  const next = text.slice(0, from) + text.slice(at + tag.length)
  return at >= body.length && !mediaIn(next.slice(body.length)).length ? body : next
}

/** Reverte só a mídia: o que foi digitado depois continua no campo. */
export function undoMedia(text: string, { tag, before, after, added }: MediaChange) {
  if (text === after) return before
  const found = mediaIn(text).filter(m => m.tag === tag).at(-1)
  if (added) return found ? removeAt(text, found) : text
  return found ? text : addTag(text, tag)
}

/** Etiqueta do Anki para um arquivo guardado no servidor. Os sinais que a fechariam antes da hora viram entidades. */
export function mediaTag({ kind, filename }: { kind: string; filename: string }) {
  const name = filename.replace(/[&<>"[\]]/g, char => `&#${char.charCodeAt(0)};`)
  // Quem lê o src decodifica %XX: um % que pareceria um código vai como %25.
  if (kind === 'image') return `<img src="${name.replace(/%(?=[\da-f]{2})/gi, '%25')}">`
  if (kind === 'audio') return `[sound:${name}]`
  throw new Error('Esse arquivo não é imagem nem áudio.')
}

const extensions: Record<string, string> = { jpeg: 'jpg', mpeg: 'mp3', 'svg+xml': 'svg', mp4: 'm4a', 'x-m4a': 'm4a', 'x-wav': 'wav' }
/** Nome que cabe na etiqueta (sem colchetes ou aspas) e que o servidor aceita (sem barras ou "..") . */
export function safeName(name: string, mime: string) {
  const clean = name.normalize('NFC').replace(/[^\p{L}\p{M}\p{N}._-]+/gu, '_').replace(/_*\.{2,}/g, '.').replace(/^[._]+/, '')
  const dot = clean.lastIndexOf('.')
  const sub = mime.split('/')[1] ?? ''
  const stem = (dot > 0 ? clean.slice(0, dot) : clean).slice(0, 100)
  return (stem || 'midia') + '.' + (dot > 0 ? clean.slice(dot + 1).slice(0, 10) : extensions[sub] ?? sub)
}

/** O que a voz deve ler: a resposta da lacuna, sem dica, leitura entre colchetes ou HTML. */
export function spoken(text: string) {
  const cloze = /\{\{c\d+::((?:(?!\{\{c\d+::|\}\})[\s\S])*)\}\}/gi
  let open = text
  for (let last = ''; last !== open;) {
    last = open
    open = open.replace(cloze, (_, body: string) => body.split('::')[0])
  }
  return plain(open)
}

/** Texto japonês só faz sentido em japonês. Nos demais não há como ter certeza: a pessoa escolhe. */
export function speechLangs(text: string, typeLang: string | null): SpeechLang[] {
  if (/[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}]/u.test(text)) return ['ja']
  return typeLang?.toLowerCase().startsWith('pt') ? ['pt', 'en'] : ['en', 'pt']
}
