// Regras de arrastar e soltar das pastas e tags da barra lateral (puras, sem React).
// Molde: `pages/kaguya/lib/reorder.ts` (três zonas: ANTES, DEPOIS e DENTRO). Aqui:
//   · pasta: reordena entre irmãs, ou muda de pasta-mãe (isso renomeia o caminho: reescreve links e versões das notas);
//   · tag: SÓ reordena entre irmãs (levar uma tag para dentro de outra exigiria reescrever o `#tag` no texto das notas).
// O servidor guarda a ordem como lista inteira das irmãs (`PUT /tree/order`); quem decide a lista é este arquivo.

import type { NoteSpace, TreeNode } from '../types'

// Tipo de nó manipulável na árvore lateral (pasta ou tag).
export type TreeKind = 'folder' | 'tag'
// Zona de soltura relativa ao item alvo (antes, depois ou dentro).
export type DropZone = 'before' | 'after' | 'child'

// Resultado resolvido de um arraste na árvore (reordenação ou movimentação).
export type TreeDrop =
  /** Mesma pasta-mãe: só a ordem muda. `ordered` = caminhos das irmãs na nova ordem. */
  | { type: 'reorder'; kind: TreeKind; parent: string; ordered: string[] }
  /** Pasta para outra pasta-mãe: renomear `from` → `to`. `ordered` = a ordem das irmãs de destino (`null` = alfabética). */
  | { type: 'move'; from: string; to: string; into: string; ordered: string[] | null; merge: boolean; notes: number }

// Retorna o caminho da pasta-mãe de `path` (ou `''` se estiver na raiz).
export const parentOf = (path: string): string => { const i = path.lastIndexOf('/'); return i < 0 ? '' : path.slice(0, i) }
// Retorna apenas o segmento final (nome) de um caminho hierárquico.
export const nameOf = (path: string): string => { const i = path.lastIndexOf('/'); return i < 0 ? path : path.slice(i + 1) }
// Junta pasta-mãe e nome em um caminho hierárquico normalizado.
export const joinPath = (parent: string, name: string): string => (parent ? `${parent}/${name}` : name)

/** `path` é o próprio `ancestor` ou está dentro dele? (Não dá para soltar uma pasta dentro de si mesma.) */
// Verifica se `path` é igual a `ancestor` ou descendente direto/indireto dele.
export const isSelfOrDescendant = (ancestor: string, path: string): boolean => path === ancestor || path.startsWith(`${ancestor}/`)

// Localiza recursivamente um nó na árvore pelo caminho exato.
export function findNode(nodes: TreeNode[], path: string): TreeNode | undefined {
  for (const n of nodes) {
    if (n.path === path) return n
    if (path.startsWith(`${n.path}/`)) { const hit = findNode(n.children, path); if (hit) return hit }
  }
  return undefined
}

/** As irmãs de um caminho (ele inclusive), na ordem em que aparecem; a mãe `''` é a raiz da árvore. */
// Retorna os nós filhos diretos de `parent` (ou a raiz quando `parent` é vazio).
export function siblingsOf(tree: TreeNode[], parent: string): TreeNode[] {
  return parent ? findNode(tree, parent)?.children ?? [] : tree
}

/** A zona sob o ponteiro: 28% de cima = antes, 28% de baixo = depois, o meio = dentro (se puder aninhar). */
// Determina a zona de soltura a partir da posição vertical relativa do ponteiro.
export function zoneAt(relativeY: number, canNest = true): DropZone {
  if (relativeY < 0.28) return 'before'
  if (relativeY > 0.72 || !canNest) return 'after'
  return 'child'
}

// Retorna uma cópia da lista com `item` inserido na posição `index`.
const insertAt = (list: string[], item: string, index: number): string[] => { const out = [...list]; out.splice(index, 0, item); return out }
// Compara se duas listas de strings têm os mesmos elementos na mesma ordem.
const same = (a: string[], b: string[]) => a.length === b.length && a.every((x, i) => x === b[i])

/**
 * O que acontece ao soltar `dragPath` na zona `zone` da linha `targetPath`. `null` = movimento inválido ou sem efeito
 * (soltar em si mesma ou em quem está dentro dela, tag fora das irmãs, ficar onde já estava).
 */
// Resolve a operação de reordenação ou movimentação ao soltar um nó sobre outro.
export function resolveDrop(kind: TreeKind, tree: TreeNode[], dragPath: string, targetPath: string, zone: DropZone): TreeDrop | null {
  if (isSelfOrDescendant(dragPath, targetPath)) return null
  const dragged = findNode(tree, dragPath)
  const target = findNode(tree, targetPath)
  if (!dragged || !target) return null

  const parent = parentOf(dragPath)
  const into = zone === 'child' ? targetPath : parentOf(targetPath)

  if (into === parent) {
    if (zone === 'child') return null // já está dentro dela
    const sibs = siblingsOf(tree, parent).map((n) => n.path)
    const rest = sibs.filter((p) => p !== dragPath)
    const at = rest.indexOf(targetPath) + (zone === 'after' ? 1 : 0)
    const ordered = insertAt(rest, dragPath, at)
    return same(ordered, sibs) ? null : { type: 'reorder', kind, parent, ordered }
  }

  if (kind === 'tag') return null // tag só reordena entre irmãs

  const move = moveDrop(tree, dragPath, into)
  if (!move) return null
  let ordered: string[] | null = null
  if (zone !== 'child' && !move.merge) {
    const destSibs = siblingsOf(tree, into).map((n) => n.path)
    ordered = insertAt(destSibs, move.to, destSibs.indexOf(targetPath) + (zone === 'after' ? 1 : 0))
  }
  return { ...move, ordered }
}

/** Levar a pasta `from` para dentro de `into` (`''` = raiz), sem posição escolhida. `null` = já está lá ou é inválido. */
// Calcula o movimento de uma pasta para dentro de outra pasta ou raiz.
export function moveDrop(tree: TreeNode[], from: string, into: string): Extract<TreeDrop, { type: 'move' }> | null {
  const dragged = findNode(tree, from)
  if (!dragged || parentOf(from) === into || isSelfOrDescendant(from, into)) return null
  const to = joinPath(into, nameOf(from))
  const merge = siblingsOf(tree, into).some((n) => n.path === to)
  return { type: 'move', from, to, into, ordered: null, merge, notes: dragged.count }
}

/** Subir (`-1`) ou descer (`1`) uma posição entre as irmãs: a alternativa ao arrasto (teclado, celular). `null` = já está no limite. */
// Move um nó uma posição para cima ou para baixo entre suas irmãs.
export function shiftDrop(kind: TreeKind, tree: TreeNode[], path: string, dir: -1 | 1): TreeDrop | null {
  const parent = parentOf(path)
  const sibs = siblingsOf(tree, parent).map((n) => n.path)
  const i = sibs.indexOf(path)
  const j = i + dir
  if (i < 0 || j < 0 || j >= sibs.length) return null
  const ordered = [...sibs]
  ;[ordered[i], ordered[j]] = [ordered[j], ordered[i]]
  return { type: 'reorder', kind, parent, ordered }
}

/** Pastas para onde `path` pode ir ("Mover para…"): a raiz e as demais, sem ela mesma nem o que está dentro dela. */
// Opção de destino exibida no seletor de movimentação de pastas.
export interface MoveTarget { path: string; label: string; depth: number; disabled: boolean }
// Lista destinos válidos para mover `path`, respeitando o espaço ativo e evitando ciclos.
export function moveTargets(tree: TreeNode[], path: string, space?: NoteSpace): MoveTarget[] {
  const out: MoveTarget[] = [{ path: '', label: 'Raiz', depth: 0, disabled: parentOf(path) === '' }]
  // Percorre a árvore acumulando destinos válidos em pré-ordem.
  const walk = (nodes: TreeNode[], depth: number) => {
    for (const n of nodes) {
      if (isSelfOrDescendant(path, n.path)) continue
      // Com um espaço ativo, só as pastas daquele espaço servem de destino (a mãe de outro espaço aparece só como caminho).
      const fits = !space || n.effective_space === space
      if (fits) out.push({ path: n.path, label: n.name, depth, disabled: parentOf(path) === n.path })
      walk(n.children, depth + 1)
    }
  }
  walk(tree, 1)
  return out
}

/** Aplica a ordem nova na árvore que está na tela (atualização otimista, antes de o servidor responder). */
// Reordena otimisticamente os nós filhos de `parent` conforme a lista `ordered`.
export function applyOrder(tree: TreeNode[], parent: string, ordered: string[]): TreeNode[] {
  const rank = new Map(ordered.map((p, i) => [p, i]))
  // Ordena um nível de nós usando o mapa de posições desejadas.
  const sort = (nodes: TreeNode[]): TreeNode[] =>
    [...nodes].sort((a, b) => (rank.get(a.path) ?? Infinity) - (rank.get(b.path) ?? Infinity) || 0)
  // Percorre a árvore aplicando a nova ordenação apenas no nível alvo.
  const walk = (nodes: TreeNode[], at: string): TreeNode[] => {
    const here = at === parent ? sort(nodes) : nodes
    return here.map((n) => ({ ...n, children: walk(n.children, n.path) }))
  }
  return walk(tree, '')
}

/** Caminho depois de `from` virar `to`: o próprio e o que está dentro dele acompanham; o resto fica igual. */
// Remapeia um caminho afetado pela renomeação ou movimentação de uma pasta ancestral.
export function remapPath(path: string, from: string, to: string): string {
  if (path === from) return to
  return path.startsWith(`${from}/`) ? to + path.slice(from.length) : path
}
