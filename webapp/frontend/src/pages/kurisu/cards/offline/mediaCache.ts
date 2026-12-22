// Áudios, imagens e fontes dos cards guardados no aparelho, para estudar sem internet.
// Os arquivos ficam no Cache Storage (o depósito de arquivos do navegador); o tamanho de cada um e
// quais baralhos foram baixados ficam anotados na gaveta `meta` do banco local.

import { cardsApi } from '../api/cardsApi'
import type { CardRow, CardsDb, MetaRow } from './cardsDb'

export const MEDIA_CACHE = 'kurisu-cards-media'
const PREFETCH = 30
const PARALLEL = 4 // downloads ao mesmo tempo, para não afogar a conexão do celular

export interface Progress { total: number; done: number; bytes: number; failed: string[] }

const key = (name: string) => '/__kurisu_media/' + encodeURIComponent(name)
// Só nomes simples: nada de caminho, endereço externo ou campo {{...}} ainda não preenchido.
const simple = (name: string) => !!name && name.length <= 512 && !/[\\/:\0]|\{\{/.test(name) && !/^\.+$/.test(name)

/** Arquivos citados pelo próprio modelo do card (fontes `_fontes`, logotipos, sons fixos). */
function fromTemplate(text: string): string[] {
  const patterns = [/url\(\s*['"]?([^'")]+)['"]?\s*\)/gi, /\bsrc\s*=\s*["']([^"']+)["']/gi, /\[sound:([^\]]+)\]/gi]
  return patterns.flatMap(p => Array.from(text.matchAll(p), m => m[1])).filter(simple)
}

export function createMediaCache({ db, fetchMedia = cardsApi.media, caches: storage = caches }: {
  db: CardsDb
  fetchMedia?: (name: string) => Promise<Blob>
  caches?: Pick<CacheStorage, 'open' | 'delete'>
}) {
  const open = () => storage.open(MEDIA_CACHE)
  const meta = async (prefix: string) => (await db.getAll('meta')).filter(r => r.key.startsWith(prefix))
  type Pin = MetaRow & { deckId: number; names: string[]; complete: boolean }
  const pins = () => meta('pin:') as Promise<Pin[]>

  async function namesFor(cards: CardRow[]) {
    const names = new Set<string>()
    for (const card of cards) {
      const note = card.note_id === undefined ? undefined : await db.get('notes', card.note_id)
      if (!note) continue
      note.media?.filter(simple).forEach(n => names.add(n))
      const type = note.notetype_id === undefined ? undefined : await db.get('notetypes', note.notetype_id)
      if (!type) continue
      const text = [type.css, ...(type.templates ?? []).flatMap(t => [t.qfmt, t.afmt])].join('\n')
      fromTemplate(text).forEach(n => names.add(n))
    }
    return [...names]
  }

  async function download(names: string[], onProgress?: (p: Progress) => void): Promise<Progress> {
    const cache = await open()
    const state: Progress = { total: names.length, done: 0, bytes: 0, failed: [] }
    let next = 0
    async function worker() {
      while (next < names.length) {
        const name = names[next++]
        try {
          const saved = await db.get('meta', 'media:' + name)
          let size = Number(saved?.size ?? 0)
          if (!saved || !await cache.match(key(name))) {
            const blob = await fetchMedia(name)
            size = blob.size
            await cache.put(key(name), new Response(blob, { headers: { 'Content-Type': blob.type || 'application/octet-stream' } }))
            await db.write([{ store: 'meta', put: { key: 'media:' + name, name, size } }])
          }
          state.bytes += size
        } catch {
          state.failed.push(name) // sem rede, arquivo ausente ou aparelho cheio: a tela mostra a lista
        }
        state.done++
        onProgress?.({ ...state, failed: [...state.failed] })
      }
    }
    await Promise.all(Array.from({ length: PARALLEL }, worker))
    return state
  }

  /** O baralho e todos os filhos dele (e netos...). */
  async function family(deckId: number) {
    const decks = await db.getAll('decks')
    const ids = new Set([deckId])
    for (let grew = true; grew;) {
      grew = false
      for (const deck of decks) {
        if (deck.parent_id != null && ids.has(deck.parent_id) && !ids.has(deck.id)) {
          ids.add(deck.id)
          grew = true
        }
      }
    }
    return ids
  }

  return {
    /** Adianta a mídia dos próximos 30 cards, na ordem em que vão aparecer. */
    async prefetch(cardIds: number[]) {
      const cards = await Promise.all(cardIds.slice(0, PREFETCH).map(id => db.get('cards', id)))
      return download(await namesFor(cards.filter((c): c is CardRow => !!c)))
    },
    /** Botão "Disponível offline": baixa tudo do baralho. Chamar de novo completa o que faltou. */
    async downloadDeck(deckId: number, onProgress?: (p: Progress) => void) {
      const ids = await family(deckId)
      // orig_deck_id: card emprestado a um baralho filtrado continua sendo do baralho de origem.
      const cards = (await db.getAll('cards')).filter(c => ids.has(c.deck_id ?? -1) || ids.has(c.orig_deck_id ?? -1))
      const names = await namesFor(cards)
      const pin = { key: 'pin:' + deckId, deckId, names, complete: false }
      await db.write([{ store: 'meta', put: pin }]) // anotado antes, para dar para apagar um download parcial
      const result = await download(names, onProgress)
      await db.write([{ store: 'meta', put: { ...pin, complete: !result.failed.length } }])
      return result
    },
    deckDownloads: pins,
    /** Baralhos com tudo baixado. */
    async offlineDecks() {
      return (await pins()).filter(p => p.complete).map(p => p.deckId)
    },
    async usage() {
      const files = await meta('media:')
      return { files: files.length, bytes: files.reduce((sum, f) => sum + Number(f.size), 0) }
    },
    async get(name: string): Promise<Blob | undefined> {
      return (await (await open()).match(key(name)))?.blob()
    },
    /**
     * Apaga do aparelho (o servidor não muda; baixar de novo desfaz). Sem `deckId`, apaga toda a mídia.
     * Com `deckId`, mantém o que outro baralho baixado também usa.
     */
    async remove(deckId?: number) {
      if (deckId === undefined) {
        // Apaga o depósito inteiro: leva junto qualquer arquivo que tenha ficado sem anotação.
        await storage.delete(MEDIA_CACHE)
        const notes = [...await meta('media:'), ...await pins()]
        await db.write(notes.map(n => ({ store: 'meta', del: n.key })))
        return
      }
      const all = await pins()
      const gone = all.filter(p => p.deckId === deckId)
      const keep = new Set(all.filter(p => !gone.includes(p)).flatMap(p => p.names))
      const names = gone.flatMap(p => p.names).filter(n => !keep.has(n))
      const cache = await open()
      for (const name of names) await cache.delete(key(name))
      await db.write([
        ...names.map(n => ({ store: 'meta' as const, del: 'media:' + n })),
        ...gone.map(p => ({ store: 'meta' as const, del: p.key })),
      ])
    },
  }
}
export type MediaCache = ReturnType<typeof createMediaCache>
