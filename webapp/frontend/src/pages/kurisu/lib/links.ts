// Resolução de `[[links]]` no navegador, com as MESMAS regras do servidor (agents/kurisu/notes/links.py::resolve_target):
// `[[Pasta/Nota]]` casa pelo caminho (inteiro ou pelo final); `[[Nota]]` casa pelo nome do arquivo e, com nomes
// repetidos, vence a nota da mesma pasta da origem e depois a mais antiga. Serve para pintar o link (tracejado se não
// existe) e abrir a nota sem ir ao servidor; quando a nota não está no índice, quem chama pergunta a `/resolve`.

import { linkKey } from '../../../design/core/notes'

export interface Linkable { id: string; path: string; folder: string; created_at: string | null }

const nfcLower = (s: string) => s.normalize('NFC').toLowerCase()

// Mais antiga primeiro; sem data vai para o fim; empate pelo id (ordem estável, igual ao ORDER BY do servidor).
const byAge = (a: Linkable, b: Linkable) => {
  if (a.created_at !== b.created_at) {
    if (a.created_at === null) return 1
    if (b.created_at === null) return -1
    return a.created_at < b.created_at ? -1 : 1
  }
  return a.id < b.id ? -1 : a.id > b.id ? 1 : 0
}

/** A nota a que `[[target]]` aponta, entre as conhecidas; `null` se nenhuma casa. */
export function findLinked<T extends Linkable>(notes: T[], target: string, fromFolder: string): T | null {
  const key = linkKey(target)
  if (!key) return null
  const rows = notes.filter((n) => linkKey(n.path) === key).sort(byAge)
  if (!rows.length) return null
  const wanted = target.trim().replace(/\\/g, '/')
  if (wanted.includes('/')) {
    let want = nfcLower(wanted)
    if (!want.endsWith('.md')) want += '.md'
    return rows.find((n) => { const p = nfcLower(n.path); return p === want || p.endsWith(`/${want}`) }) ?? null
  }
  return rows.find((n) => n.folder === fromFolder) ?? rows[0]
}
