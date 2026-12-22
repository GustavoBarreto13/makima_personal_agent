import { useEffect, useState } from 'react'
import { cardsApi, type Item } from './api/cardsApi'
import { drawOcclusion, hideMasks } from './core/occlusion'
import { renderCard } from './core/templates'

import { disconnected, offlineCards } from './offline/runtime'
import { useConnection } from './offline/useConnection'

export type Assets = ReadonlyMap<string, string>
const empty: Assets = new Map()

export function template(item: Item, typed = '') {
  const t = item.notetype
  const io = item.occlusion
  const card = renderCard({
    front: t.qfmt, back: t.afmt, css: t.css, lang: t.lang ?? undefined,
    fields: io ? { ...item.fields, [io.field]: hideMasks(item.fields[io.field] ?? '') } : item.fields, cloze: item.template_ord + 1, typed,
  })
  if (!io) return card
  const draw = (html: string, back: boolean) => drawOcclusion(html, io, item.template_ord, back)
  return { ...card, htmlFront: draw(card.htmlFront, false), htmlBack: draw(card.htmlBack, true) }
}

export function filenames(item: Item) {
  const rendered = template(item)
  const css = item.notetype.css + rendered.htmlFront + rendered.htmlBack
  const urls = Array.from(css.matchAll(/url\(\s*['"]?([^'")]+)['"]?\s*\)/gi), m => m[1])
  return [...new Set([...rendered.images, ...rendered.sounds, ...urls])]
    .filter(name => name && !/[\\/:]/.test(name) && name.length <= 512)
}

export async function load(name: string) {
  return readBlob(await cardsApi.media(name))
}

function readBlob(blob: Blob) {
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result))
    reader.onerror = reject
    reader.readAsDataURL(blob)
  })
}

/** Cache da sessão restrito à janela atual de até dez cards. */
export function useMedia(items: Item[]) {
  const online = useConnection()
  const [cache] = useState(() => new Map<string, Promise<string>>())
  const [state, setState] = useState<{ item: Item; assets: Assets; missing: boolean }>()
  const [attempt, retry] = useState(0)
  useEffect(() => {
    let active = true
    const names = items.slice(0, 10).map(item => {
      try { return filenames(item) } catch { return [] }
    })
    const keep = new Set(names.flat())
    for (const key of cache.keys()) if (!keep.has(key)) cache.delete(key)
    async function preload() {
      for (const group of names) {
        const assets = new Map<string, string>()
        for (let i = 0; active && i < group.length; i += 4) {
          await Promise.all(group.slice(i, i + 4).map(async name => {
            const promise = cache.get(name) ?? (async () => {
              const saved = globalThis.caches && await offlineCards().then(r => r.media?.get(name)).catch(() => undefined)
              if (saved) return readBlob(saved)
              if (disconnected()) throw new TypeError('Mídia fora do aparelho.')
              return load(name)
            })()
            cache.set(name, promise)
            try { assets.set(name, await promise) } catch { cache.delete(name) }
          }))
        }
        if (!active) return
        if (group === names[0]) setState({ item: items[0], assets, missing: assets.size !== group.length })
      }
    }
    void preload()
    return () => { active = false }
  }, [items, cache, attempt, online])
  const current = state?.item === items[0] ? state : undefined
  return { assets: current?.assets ?? empty, ready: !!current, missing: current?.missing, retry: () => retry(n => n + 1) }
}
