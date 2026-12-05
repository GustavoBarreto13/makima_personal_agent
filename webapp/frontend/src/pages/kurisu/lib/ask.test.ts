// Citações da resposta da Kurisu: só vira link o que tem fonte (spec 080, fatia 6).

import { describe, expect, it } from 'vitest'
import { splitAnswer } from './ask'
import type { AskSource } from '../types'

const src = (n: number): AskSource => ({ n, note_id: `id${n}`, title: `Nota ${n}`, path: `Pasta/Nota ${n}.md` })

describe('splitAnswer', () => {
  it('troca [1] e [1, 2] por citações com a fonte certa', () => {
    const parts = splitAnswer('Foco é treino [1]. Também [1, 2] diz isso.', [src(1), src(2)])
    const cites = parts.filter((p) => p.kind === 'cite')
    expect(cites.map((p) => (p.kind === 'cite' ? p.n : 0))).toEqual([1, 1, 2])
    expect(parts.map((p) => (p.kind === 'text' ? p.text : `[${p.n}]`)).join('')).toBe('Foco é treino [1]. Também [1] [2] diz isso.')
  })

  it('deixa como texto o número sem fonte — nunca cria link falso', () => {
    const parts = splitAnswer('Veja [3] e [1].', [src(1)])
    expect(parts.filter((p) => p.kind === 'cite')).toHaveLength(1)
    expect(parts.some((p) => p.kind === 'text' && p.text.includes('[3]'))).toBe(true)
  })

  it('sem citação devolve um único texto', () => {
    expect(splitAnswer('Nada a citar.', [])).toEqual([{ kind: 'text', text: 'Nada a citar.' }])
  })
})
