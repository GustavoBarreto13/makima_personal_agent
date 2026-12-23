import { describe, expect, it } from 'vitest'
import type { ExplorerFile, TreeNode } from '../types'
import { fileRows, indexExplorer, tagRows, toneOf, withAncestors } from './explorer'

const file = (path: string, over: Partial<ExplorerFile> = {}): ExplorerFile => ({ id: path, path, folder: path.split('/').slice(0, -1).join('/'), title: 'título diferente', pinned: false, ...over })
const node = (path: string, children: TreeNode[] = []): TreeNode => ({ name: path.split('/').pop()!, path, count: 0, children })

describe('fileRows', () => {
  const folders = [node('B'), node('A', [node('A/Sub')])]
  const files = [file('A/10 Aula.md'), file('A/2 Aula.md'), file('Solta.md'), file('A/Sub/Fixa.md', { pinned: true }), file('B/2 Aula.md')]
  const ix = indexExplorer(folders, files)

  it('fechada: favoritos, pastas na ordem do servidor e, por último, os arquivos da raiz', () => {
    expect(fileRows(ix, new Set(), true).map((r) => r.key)).toEqual(['favorites', 'fav:A/Sub/Fixa.md', 'folder:B', 'folder:A', 'file:Solta.md'])
    expect(fileRows(ix, new Set(), false).map((r) => r.key)).toEqual(['favorites', 'folder:B', 'folder:A', 'file:Solta.md'])
  })
  it('aberta: subpastas antes dos arquivos, em ordem numérica, com o nome do arquivo e não o título', () => {
    const rows = fileRows(ix, new Set(['A']), false).filter((r) => r.parentKey === 'folder:A')
    expect(rows.map((r) => r.label)).toEqual(['Sub', '2 Aula', '10 Aula'])
    expect(rows.map((r) => [r.pos, r.size, r.depth])).toEqual([[1, 3, 1], [2, 3, 1], [3, 3, 1]])
  })
  it('subpastas e arquivos herdam o tom da raiz', () => {
    const tones = fileRows(ix, new Set(['A', 'A/Sub']), false).filter((r) => r.path.startsWith('A')).map((r) => r.tone)
    expect(new Set(tones)).toEqual(new Set([toneOf('A')]))
  })
  it('10.000 arquivos: nenhum se perde e a conta cabe em uma piscada', () => {
    const many = Array.from({ length: 10_000 }, (_, i) => file(`P${i % 100}/Nota ${i}.md`))
    const dirs = Array.from({ length: 100 }, (_, i) => node(`P${i}`))
    const t0 = performance.now()
    const rows = fileRows(indexExplorer(dirs, many), new Set(dirs.map((d) => d.path)), true)
    expect(performance.now() - t0).toBeLessThan(1500)
    expect(new Set(rows.filter((r) => r.kind === 'file').map((r) => r.file!.id)).size).toBe(10_000)
  })
})

it('toneOf segue as pastas de referência, sem depender de acento', () => {
  expect(['00 Inbox', '10 Diário/2026', '20 Notas', '30 Temas', '40 Biblioteca', '50 Mídia', '70 Documentação', '90 Sistema', 'Modelos'].map(toneOf))
    .toEqual(['coral', 'lavender', 'peach', 'aqua', 'cyan', 'coral', 'cyan', 'lavender', 'peach'])
})
it('withAncestors e tagRows', () => {
  expect(withAncestors('a/b/c')).toEqual(['a', 'a/b', 'a/b/c'])
  expect(withAncestors('')).toEqual([])
  expect(tagRows([node('x', [node('x/y')])], new Set(['tag:x'])).map((r) => r.key)).toEqual(['tag:x'])
})
