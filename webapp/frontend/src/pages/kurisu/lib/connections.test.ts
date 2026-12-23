import { describe, expect, it } from 'vitest'
import type { ExplorerFile, GraphPayload } from '../types'
import { activeIndex, localTarget, outgoingTargets, relatedGroups, sameHeading } from './connections'

const file = (id: string, path: string): ExplorerFile => ({ id, path, title: id, folder: path.split('/').slice(0, -1).join('/'), pinned: false })

describe('conexões puras', () => {
  it('links de saída: sem repetir, sem código, YAML nem anexos', () => {
    const md = '---\nver: "[[Yaml]]"\n---\n[[Beta]] e [[beta#Seção|apelido]] `[[Código]]`\n```\n[[Bloco]]\n```\n![[foto.png]] ![[Gama]] [[#Aqui]]'
    expect(outgoingTargets(md)).toEqual(['Beta', 'Gama'])
  })
  it('nome repetido ou com caminho fica para o servidor decidir', () => {
    const a = file('a', 'x/Nota.md'); const b = file('b', 'y/Nota.md')
    expect(localTarget(new Map([['nota', [a]]]), 'Nota')).toBe(a)
    expect(localTarget(new Map([['nota', [a, b]]]), 'Nota')).toBeUndefined()
    expect(localTarget(new Map([['nota', [a]]]), 'z/Nota')).toBeUndefined()
  })
  it('relacionadas: cada nota uma vez, sem a própria nem as já ligadas', () => {
    const graph = { nodes: [{ id: 'c', title: 'C' }, { id: 'd', title: 'D' }], edges: ['n', 'b', 'c', 'd'].map((source) => ({ source, target: 'tag:foco' })) } as unknown as GraphPayload
    const groups = relatedGroups({ id: 'n', folder: 'x', tags: ['foco'] }, [file('n', 'x/N.md'), file('b', 'x/B.md')], graph, new Set(['d']))
    expect(groups.map((g) => [g.label, g.notes.map((n) => n.title)])).toEqual([['Em x', ['B']], ['Com #foco', ['C']]])
  })
  it('título ativo é o último que passou da linha de leitura', () => {
    expect(activeIndex([10, 90, 300], 100)).toBe(1)
    expect(activeIndex([200, 300], 100)).toBe(0)
  })
  it('título repetido: vale a mesma ocorrência, mesmo com o texto deslocado', () => {
    const h = (from: number) => ({ level: 2 as const, text: 'Passo', from })
    expect(sameHeading([h(0), h(50)], 1, [h(9), h(70)])?.from).toBe(70)
  })
})
