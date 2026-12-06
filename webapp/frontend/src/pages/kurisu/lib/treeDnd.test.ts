import { describe, expect, it } from 'vitest'
import type { TreeNode } from '../types'
import { applyOrder, findNode, isSelfOrDescendant, moveDrop, moveTargets, nameOf, parentOf, remapPath, resolveDrop, shiftDrop, zoneAt } from './treeDnd'

const n = (path: string, children: TreeNode[] = [], extra: Partial<TreeNode> = {}): TreeNode => ({
  name: nameOf(path), path, count: 3, direct: 1, children, effective_space: 'personal', ...extra,
})

// Alfa(Alfa/x, Alfa/y) · Beta · Gama(Gama/z)
const TREE: TreeNode[] = [
  n('Alfa', [n('Alfa/x'), n('Alfa/y')]),
  n('Beta'),
  n('Gama', [n('Gama/z')]),
]

describe('caminhos', () => {
  it('pai e nome', () => {
    expect(parentOf('A/b/c')).toBe('A/b')
    expect(parentOf('A')).toBe('')
    expect(nameOf('A/b/c')).toBe('c')
  })
  it('um caminho não é "dentro" de outro só porque começa com as mesmas letras', () => {
    expect(isSelfOrDescendant('Alfa', 'Alfa')).toBe(true)
    expect(isSelfOrDescendant('Alfa', 'Alfa/x/y')).toBe(true)
    expect(isSelfOrDescendant('Alfa', 'Alfabeto')).toBe(false)
  })
  it('acha nó em qualquer nível', () => {
    expect(findNode(TREE, 'Gama/z')?.name).toBe('z')
    expect(findNode(TREE, 'Gama/nada')).toBeUndefined()
  })
  it('zonas: 28% de cima antes, 28% de baixo depois, meio dentro', () => {
    expect(zoneAt(0.1)).toBe('before')
    expect(zoneAt(0.5)).toBe('child')
    expect(zoneAt(0.9)).toBe('after')
    expect(zoneAt(0.5, false)).toBe('after')
  })
  it('remapPath leva o próprio e o que está dentro', () => {
    expect(remapPath('Alfa', 'Alfa', 'Beta/Alfa')).toBe('Beta/Alfa')
    expect(remapPath('Alfa/x', 'Alfa', 'Beta/Alfa')).toBe('Beta/Alfa/x')
    expect(remapPath('Alfabeto', 'Alfa', 'Beta/Alfa')).toBe('Alfabeto')
  })
})

describe('reordenar entre irmãs', () => {
  it('soltar depois de outra irmã', () => {
    expect(resolveDrop('folder', TREE, 'Alfa', 'Beta', 'after')).toEqual({ type: 'reorder', kind: 'folder', parent: '', ordered: ['Beta', 'Alfa', 'Gama'] })
  })
  it('soltar antes de outra irmã', () => {
    expect(resolveDrop('folder', TREE, 'Gama', 'Alfa', 'before')).toEqual({ type: 'reorder', kind: 'folder', parent: '', ordered: ['Gama', 'Alfa', 'Beta'] })
  })
  it('subpastas só se reordenam dentro da mesma mãe', () => {
    expect(resolveDrop('folder', TREE, 'Alfa/y', 'Alfa/x', 'before')).toMatchObject({ type: 'reorder', parent: 'Alfa', ordered: ['Alfa/y', 'Alfa/x'] })
  })
  it('ficar onde já estava não é movimento', () => {
    expect(resolveDrop('folder', TREE, 'Alfa', 'Beta', 'before')).toBeNull()
    expect(resolveDrop('folder', TREE, 'Beta', 'Alfa', 'after')).toBeNull()
  })
  it('soltar em si mesma ou em quem está dentro dela não faz nada', () => {
    expect(resolveDrop('folder', TREE, 'Alfa', 'Alfa', 'before')).toBeNull()
    expect(resolveDrop('folder', TREE, 'Alfa', 'Alfa/x', 'after')).toBeNull()
    expect(resolveDrop('folder', TREE, 'Alfa', 'Alfa/x', 'child')).toBeNull()
  })
  it('soltar "dentro" da própria mãe é no-op', () => {
    expect(resolveDrop('folder', TREE, 'Alfa/x', 'Alfa', 'child')).toBeNull()
  })
  it('caminho que não está na árvore é inválido', () => {
    expect(resolveDrop('folder', TREE, 'Fantasma', 'Beta', 'after')).toBeNull()
  })
})

describe('mudar de pasta-mãe', () => {
  it('para dentro de outra: renomeia o caminho e conta as notas', () => {
    expect(resolveDrop('folder', TREE, 'Beta', 'Gama', 'child')).toEqual({
      type: 'move', from: 'Beta', to: 'Gama/Beta', into: 'Gama', ordered: null, merge: false, notes: 3,
    })
  })
  it('antes/depois de uma subpasta: muda de mãe e já escolhe a posição entre as novas irmãs', () => {
    expect(resolveDrop('folder', TREE, 'Beta', 'Alfa/x', 'after')).toEqual({
      type: 'move', from: 'Beta', to: 'Alfa/Beta', into: 'Alfa', ordered: ['Alfa/x', 'Alfa/Beta', 'Alfa/y'], merge: false, notes: 3,
    })
    expect(resolveDrop('folder', TREE, 'Beta', 'Alfa/x', 'before')).toMatchObject({ ordered: ['Alfa/Beta', 'Alfa/x', 'Alfa/y'] })
  })
  it('subir uma subpasta para a raiz (soltar antes/depois de uma pasta da raiz)', () => {
    expect(resolveDrop('folder', TREE, 'Alfa/x', 'Gama', 'after')).toMatchObject({
      type: 'move', from: 'Alfa/x', to: 'x', into: '', ordered: ['Alfa', 'Beta', 'Gama', 'x'],
    })
  })
  it('pasta com o mesmo nome no destino avisa que vai mesclar e não escolhe posição', () => {
    const tree = [n('A', [n('A/x')]), n('B', [n('B/x')])]
    expect(resolveDrop('folder', tree, 'A/x', 'B', 'child')).toMatchObject({ type: 'move', to: 'B/x', merge: true, ordered: null })
  })
  it('pasta não vai para dentro de si nem de uma descendente', () => {
    expect(resolveDrop('folder', TREE, 'Alfa', 'Alfa/y', 'child')).toBeNull()
  })
})

describe('moveDrop ("Mover para…")', () => {
  it('leva a pasta para dentro da escolhida, sem posição', () => {
    expect(moveDrop(TREE, 'Beta', 'Gama')).toEqual({ type: 'move', from: 'Beta', to: 'Gama/Beta', into: 'Gama', ordered: null, merge: false, notes: 3 })
  })
  it('"" é a raiz; já estar lá, ir para si mesma ou para dentro de si é nulo', () => {
    expect(moveDrop(TREE, 'Alfa/x', '')).toMatchObject({ to: 'x', into: '' })
    expect(moveDrop(TREE, 'Beta', '')).toBeNull()
    expect(moveDrop(TREE, 'Alfa', 'Alfa')).toBeNull()
    expect(moveDrop(TREE, 'Alfa', 'Alfa/x')).toBeNull()
    expect(moveDrop(TREE, 'Fantasma', 'Gama')).toBeNull()
  })
  it('avisa que vai mesclar quando o destino já tem uma pasta com o mesmo nome', () => {
    const tree = [n('A', [n('A/x')]), n('B', [n('B/x')])]
    expect(moveDrop(tree, 'A/x', 'B')).toMatchObject({ merge: true })
  })
})

describe('tags só reordenam entre irmãs', () => {
  const tags: TreeNode[] = [n('a'), n('b', [n('b/x'), n('b/y')]), n('c')]
  it('reordena irmãs', () => {
    expect(resolveDrop('tag', tags, 'c', 'a', 'before')).toEqual({ type: 'reorder', kind: 'tag', parent: '', ordered: ['c', 'a', 'b'] })
  })
  it('não aninha uma tag em outra nem troca de mãe', () => {
    expect(resolveDrop('tag', tags, 'a', 'c', 'child')).toBeNull()
    expect(resolveDrop('tag', tags, 'a', 'b/x', 'after')).toBeNull()
    expect(resolveDrop('tag', tags, 'b/x', 'a', 'before')).toBeNull()
  })
})

describe('Subir e Descer', () => {
  it('troca com a vizinha', () => {
    expect(shiftDrop('folder', TREE, 'Beta', -1)).toMatchObject({ ordered: ['Beta', 'Alfa', 'Gama'] })
    expect(shiftDrop('folder', TREE, 'Beta', 1)).toMatchObject({ ordered: ['Alfa', 'Gama', 'Beta'] })
    expect(shiftDrop('folder', TREE, 'Alfa/x', 1)).toMatchObject({ parent: 'Alfa', ordered: ['Alfa/y', 'Alfa/x'] })
  })
  it('no limite não faz nada', () => {
    expect(shiftDrop('folder', TREE, 'Alfa', -1)).toBeNull()
    expect(shiftDrop('folder', TREE, 'Gama', 1)).toBeNull()
  })
})

describe('"Mover para…"', () => {
  it('lista a raiz e as outras pastas, sem a própria nem o que está dentro dela', () => {
    const paths = moveTargets(TREE, 'Alfa').map((t) => t.path)
    expect(paths).toEqual(['', 'Beta', 'Gama', 'Gama/z'])
  })
  it('a mãe atual aparece desabilitada (já está lá)', () => {
    const t = moveTargets(TREE, 'Alfa/x')
    expect(t.find((x) => x.path === 'Alfa')?.disabled).toBe(true)
    expect(t.find((x) => x.path === '')?.disabled).toBe(false)
    expect(moveTargets(TREE, 'Beta').find((x) => x.path === '')?.disabled).toBe(true)
  })
  it('com um espaço ativo só as pastas daquele espaço servem de destino', () => {
    const tree = [n('Trabalho', [n('Trabalho/Reuniões', [], { effective_space: 'work' })], { effective_space: 'work' }), n('Vida')]
    expect(moveTargets(tree, 'Solta', 'work').map((t) => t.path)).toEqual(['', 'Trabalho', 'Trabalho/Reuniões'])
  })
})

describe('applyOrder (atualização otimista)', () => {
  it('reordena só as irmãs daquela mãe', () => {
    const out = applyOrder(TREE, 'Alfa', ['Alfa/y', 'Alfa/x'])
    expect(out.map((x) => x.path)).toEqual(['Alfa', 'Beta', 'Gama'])
    expect(out[0].children.map((x) => x.path)).toEqual(['Alfa/y', 'Alfa/x'])
  })
  it('na raiz', () => {
    expect(applyOrder(TREE, '', ['Gama', 'Alfa', 'Beta']).map((x) => x.path)).toEqual(['Gama', 'Alfa', 'Beta'])
  })
  it('não muda a árvore original', () => {
    applyOrder(TREE, '', ['Gama', 'Alfa', 'Beta'])
    expect(TREE.map((x) => x.path)).toEqual(['Alfa', 'Beta', 'Gama'])
  })
})
