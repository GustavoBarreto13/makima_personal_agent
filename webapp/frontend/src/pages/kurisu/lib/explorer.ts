// Lógica pura do explorador de arquivos (spec 090, fase 2): junta pastas e arquivos numa árvore só e a "achata" nas
// linhas que a tela desenha. Sem React e sem rede, para dar para testar com 10.000 arquivos em milissegundos.

import type { ExplorerFile, TreeNode } from '../types'
import { nameOf, parentOf } from './treeDnd'

/** Tons das pastas (tokens `--ds-note-*`). */
export const TONES = ['coral', 'lavender', 'peach', 'aqua', 'cyan'] as const
export type Tone = (typeof TONES)[number]

/** Uma linha da árvore. A lista é plana: a hierarquia aparece no recuo (`depth`) e nos atributos ARIA. */
export interface TreeRow {
  /** Única na lista: a mesma nota pode aparecer em Favoritos (`fav:`) e na árvore (`file:`). */
  key: string
  kind: 'favorites' | 'favorite' | 'folder' | 'file' | 'tag'
  /** Pasta ou tag: o caminho. Arquivo: o caminho completo, mostrado ao passar o mouse. */
  path: string
  label: string
  depth: number
  tone?: Tone
  /** Só em linhas que abrem e fecham. */
  expanded?: boolean
  file?: ExplorerFile
  node?: TreeNode
  parentKey?: string
  /** Posição entre as irmãs e quantas são: o leitor de tela diz "3 de 12" mesmo com a lista virtualizada. */
  pos: number
  size: number
}

// `numeric` faz "2 Aula" vir antes de "10 Aula", como uma pessoa ordenaria.
const collator = new Intl.Collator('pt-BR', { numeric: true, sensitivity: 'base' })

/** Nome do arquivo como a árvore mostra: o último trecho do caminho, sem `.md`. */
export const fileLabel = (f: Pick<ExplorerFile, 'path'>): string => nameOf(f.path).replace(/\.md$/i, '')

/** Todas as pastas acima de um caminho, da raiz para dentro, com a própria (`a/b` → `a`, `a/b`). */
export function withAncestors(folder: string): string[] {
  const parts = folder ? folder.split('/') : []
  return parts.map((_, i) => parts.slice(0, i + 1).join('/'))
}

// Tons das pastas do cofre de referência; o número do começo é o que identifica cada uma.
const KNOWN: Record<string, Tone> = {
  '00 inbox': 'coral', '10 diario': 'lavender', '20 notas': 'peach', '30 temas': 'aqua', '40 biblioteca': 'cyan',
  '50 midia': 'coral', '70 documentacao': 'cyan', '90 sistema': 'lavender', modelos: 'peach',
}

/** Tom da pasta: vem só do NOME da raiz, então não muda ao filtrar, reordenar ou criar outras pastas. */
export function toneOf(path: string): Tone {
  const root = path.split('/', 1)[0].normalize('NFD').replace(/\p{M}/gu, '').toLowerCase().trim()
  if (KNOWN[root]) return KNOWN[root]
  let h = 0
  for (const c of root) h = (h * 31 + c.codePointAt(0)!) >>> 0
  return TONES[h % TONES.length]
}

/** O que se calcula uma vez por resposta do servidor (abrir e fechar pastas não refaz isto). */
export interface ExplorerIndex {
  folders: TreeNode[]
  /** Arquivos de cada pasta, já em ordem natural. */
  byFolder: Map<string, ExplorerFile[]>
  byId: Map<string, ExplorerFile>
  favorites: ExplorerFile[]
}

export function indexExplorer(folders: TreeNode[], files: ExplorerFile[]): ExplorerIndex {
  const byFolder = new Map<string, ExplorerFile[]>()
  const byId = new Map<string, ExplorerFile>()
  for (const f of files) {
    byId.set(f.id, f)
    const list = byFolder.get(f.folder)
    if (list) list.push(f); else byFolder.set(f.folder, [f])
  }
  const sort = (list: ExplorerFile[]) => {
    const names = new Map(list.map((f) => [f, fileLabel(f)]))
    return list.sort((a, b) => collator.compare(names.get(a)!, names.get(b)!))
  }
  byFolder.forEach(sort)
  return { folders, byFolder, byId, favorites: sort(files.filter((f) => f.pinned)) }
}

/** Linhas visíveis do modo Arquivos: Favoritos e, abaixo, cada ramo aberto (subpastas antes dos arquivos). */
export function fileRows(ix: ExplorerIndex, expanded: ReadonlySet<string>, favoritesOpen: boolean): TreeRow[] {
  const top = 1 + ix.folders.length + (ix.byFolder.get('')?.length ?? 0)
  const rows: TreeRow[] = [{ key: 'favorites', kind: 'favorites', path: '', label: 'Favoritos', depth: 0, expanded: favoritesOpen, pos: 1, size: top }]
  if (favoritesOpen) {
    ix.favorites.forEach((file, i) => rows.push({
      key: `fav:${file.id}`, kind: 'favorite', path: file.path, label: fileLabel(file), depth: 1, file, parentKey: 'favorites', pos: i + 1, size: ix.favorites.length,
    }))
  }
  const walk = (nodes: TreeNode[], folder: string, depth: number, tone: Tone | undefined, offset: number) => {
    const files = ix.byFolder.get(folder) ?? []
    const size = offset + nodes.length + files.length
    const parentKey = folder ? `folder:${folder}` : undefined
    nodes.forEach((node, i) => {
      const t = tone ?? toneOf(node.path)
      const open = expanded.has(node.path)
      rows.push({ key: `folder:${node.path}`, kind: 'folder', path: node.path, label: node.name, depth, tone: t, expanded: open, node, parentKey, pos: offset + i + 1, size })
      if (open) walk(node.children, node.path, depth + 1, t, 0)
    })
    files.forEach((file, i) => rows.push({
      key: `file:${file.id}`, kind: 'file', path: file.path, label: fileLabel(file), depth, tone, file, parentKey, pos: offset + nodes.length + i + 1, size,
    }))
  }
  walk(ix.folders, '', 0, undefined, 1)
  return rows
}

/** Linhas do modo Tags. `collapsed` guarda as fechadas (`tag:<caminho>`), como nas preferências de antes. */
export function tagRows(tags: TreeNode[], collapsed: ReadonlySet<string>): TreeRow[] {
  const rows: TreeRow[] = []
  const walk = (nodes: TreeNode[], depth: number, parentKey?: string) => nodes.forEach((node, i) => {
    const key = `tag:${node.path}`
    const open = node.children.length > 0 ? !collapsed.has(key) : undefined
    rows.push({ key, kind: 'tag', path: node.path, label: node.name, depth, expanded: open, node, parentKey, pos: i + 1, size: nodes.length })
    if (open) walk(node.children, depth + 1, key)
  })
  walk(tags, 0)
  return rows
}

/** Pasta de uma linha: a própria, se for pasta; a que contém o arquivo, se for arquivo. É onde algo solto nela cai. */
export const folderOfRow = (r: TreeRow): string => (r.kind === 'folder' ? r.path : parentOf(r.path))
