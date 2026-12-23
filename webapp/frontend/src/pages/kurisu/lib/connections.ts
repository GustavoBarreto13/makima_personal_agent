// Partes puras do painel direito: links que saem da nota, notas relacionadas e o título que está na tela.

import { linkKey, stripCode, stripFrontmatter, type OutlineItem } from '../../../design/core/notes'
import type { ExplorerFile, GraphPayload } from '../types'
import { fileLabel } from './explorer'

const LINK = /!?\[\[([^\]\n|#]*)(?:#[^\]\n|]*)?(?:\|[^\]\n]*)?\]\]/g
const ATTACHMENT = /\.(png|jpe?g|gif|webp|svg|avif|pdf|mp[34])$/i

/** Alvos de `[[links]]` do texto, sem repetir e na ordem em que aparecem. Código, YAML e anexos ficam de fora. */
export function outgoingTargets(md: string): string[] {
  const seen = new Map<string, string>()
  for (const m of stripCode(stripFrontmatter(md)).matchAll(LINK)) {
    const target = m[1].trim()
    if (target && !ATTACHMENT.test(target) && !seen.has(target.toLowerCase())) seen.set(target.toLowerCase(), target)
  }
  return [...seen.values()]
}

/**
 * Nota do alvo entre os arquivos do explorador. `undefined` = só o servidor sabe dizer: nenhum candidato (pode ser de
 * outro espaço), nome repetido ou caminho escrito que não bate.
 */
export function localTarget(byKey: ReadonlyMap<string, ExplorerFile[]>, target: string): ExplorerFile | undefined {
  const rows = byKey.get(linkKey(target) ?? '') ?? []
  return rows.length === 1 && !target.includes('/') ? rows[0] : undefined
}

export interface RelatedGroup { key: string; label: string; notes: { id: string; title: string }[] }

/** Vizinhas de pasta e de tag. Cada nota aparece uma vez só, e nunca a própria nem as que já estão ligadas (`taken`). */
export function relatedGroups(note: { id: string; folder: string; tags: string[] }, siblings: ExplorerFile[], graph: GraphPayload | null, taken: ReadonlySet<string>): RelatedGroup[] {
  const used = new Set([note.id, ...taken])
  const pick = (list: { id: string; title: string }[]) => list.filter((n) => !used.has(n.id) && used.add(n.id))
  const groups: RelatedGroup[] = []
  // A raiz não é um assunto: estar nela não aproxima duas notas.
  if (note.folder) groups.push({ key: 'folder', label: `Em ${note.folder.split('/').at(-1)}`, notes: pick(siblings.map((f) => ({ id: f.id, title: fileLabel(f) }))) })
  const titles = new Map(graph?.nodes.map((n) => [n.id, n.title]))
  for (const tag of note.tags) {
    const ids = graph?.edges.filter((e) => e.target === `tag:${tag}`).map((e) => e.source) ?? []
    groups.push({ key: `tag:${tag}`, label: `Com #${tag}`, notes: pick(ids.map((id) => ({ id, title: titles.get(id) ?? 'Nota' }))) })
  }
  return groups.filter((g) => g.notes.length)
}

/** Título "na tela": o último cujo topo já passou da linha de leitura. Antes do primeiro, vale o primeiro. */
export function activeIndex(tops: Array<number | null>, readLine: number): number {
  let active = 0
  tops.forEach((t, i) => { if (t !== null && t <= readLine) active = i })
  return active
}

/** Acha no sumário novo o título clicado no antigo: mesma ocorrência entre os de mesmo nome e nível. */
export function sameHeading(old: OutlineItem[], index: number, fresh: OutlineItem[]): OutlineItem | undefined {
  const it = old[index]
  const same = (o: OutlineItem) => o.level === it.level && o.text === it.text
  const nth = old.slice(0, index).filter(same).length
  return fresh.filter(same)[nth]
}
