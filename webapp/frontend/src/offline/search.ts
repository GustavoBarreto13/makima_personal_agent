// Busca por palavra sem internet (spec 102, FR-004).
//
// O servidor já manda a lista pronta, com as mesmas exclusões da busca de sempre: aqui ninguém decide o que pode aparecer.
// O texto das notas não vem nela, porque o app já tem cada nota guardada; ele procura nelas por último, da mais nova para a mais velha.

import { looksHealth } from '../incoming/incoming'
import type { SearchAnswer, SearchHit } from '../search/searchApi'
import { vault } from './vault'

/** Onde a lista fica no cofre. */
export const INDEX = 'local:search'
export type IndexItem = Omit<SearchHit, 'id'> & { text: string; personal: boolean }

/** Sem acento e em minúsculas: "café" acha "Cafe". */
const fold = (s: string) => s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase()
/** Quanto tempo vale a pena procurar dentro das notas. */
const NOTES_MS = 2500

/** As palavras aparecem, nesta ordem, com qualquer coisa no meio (a regra do servidor). */
function has(text: string, words: string[]): boolean {
  let from = 0
  return words.every((w) => { const at = text.indexOf(w, from); from = at + w.length; return at >= 0 })
}

let latest = 0

/**
 * Responde a `/api/hub/search` com o que está no aparelho.
 *
 * @param path - O endereço que a tela pediu, com os filtros.
 * @returns A resposta no formato do servidor, ou `null` se a lista ainda não foi copiada.
 */
export async function searchLocal(path: string): Promise<SearchAnswer | null> {
  const index = (await vault.read<IndexItem[]>(INDEX))?.data
  if (!index) return null
  const mine = ++latest
  const ask = new URLSearchParams(path.split('?')[1])
  const q = (ask.get('q') ?? '').trim().slice(0, 80)
  const words = fold(q).split(/\s+/).filter(Boolean)
  if (q.length < 2) return { q, results: [], errors: [], private: false }
  const secret = looksHealth(q)
  const set = (name: string) => { const v = ask.get(name); return v ? new Set(v.split(',')) : null }
  const agents = set('agent') ?? set('agents'), kinds = set('kind') ?? set('kinds'), hidden = set('hide')
  const since = ask.get('since'), limit = Number(ask.get('limit') ?? 5)
  const pool = index.filter((i) => !hidden?.has(i.agent) && (!agents || agents.has(i.agent)) && (!kinds || kinds.has(i.kind))
    && !(secret && i.personal) && (!since || (i.date ?? '') >= since))

  const groups = new Map<string, IndexItem[]>()
  for (const item of pool) {
    const list = groups.get(item.kind) ?? []
    groups.set(item.kind, list)
    if (has(fold(`${item.label} ${item.text}`), words)) list.push(item)
  }
  // Primeiro o que começa com o texto, depois o que o tem no nome. O resto já vem do mais novo para o mais velho.
  const rank = (i: IndexItem) => { const l = fold(i.label); return l.startsWith(words[0]) && has(l, words) ? 0 : has(l, words) ? 1 : 2 }
  for (const [kind, list] of groups) groups.set(kind, list.sort((a, b) => rank(a) - rank(b)).slice(0, limit))

  const notes = groups.get('note')
  if (notes && notes.length < limit) {
    const found = new Set(notes.map((n) => n.ref_id))
    const end = Date.now() + NOTES_MS
    const left = pool.filter((i) => i.kind === 'note' && !found.has(i.ref_id))
    for (let at = 0; at < left.length && notes.length < limit && Date.now() < end && mine === latest; at += 40) {
      const lot = left.slice(at, at + 40)
      const texts = await Promise.all(lot.map((i) => vault.read<{ note?: { body_md?: string }; body_md?: string }>(`/api/kurisu/notes/${i.ref_id}`)))
      lot.forEach((item, i) => {
        const d = texts[i]?.data
        if (notes.length < limit && has(fold(d?.note?.body_md ?? d?.body_md ?? ''), words)) notes.push(item)
      })
    }
  }
  const results = [...groups.values()].flat().map(({ text: _t, personal: _p, ...item }) => ({ ...item, id: `${item.kind}:${item.ref_id}` }))
  return { q, results, errors: [], private: secret }
}
