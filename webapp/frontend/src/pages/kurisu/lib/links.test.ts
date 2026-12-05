import { describe, expect, it } from 'vitest'
import { findLinked, type Linkable } from './links'

const n = (id: string, path: string, created: string | null = '2026-01-01T00:00:00Z'): Linkable => ({
  id, path, folder: path.includes('/') ? path.slice(0, path.lastIndexOf('/')) : '', created_at: created,
})

describe('findLinked', () => {
  const notes = [n('a', 'Nota B.md'), n('b', 'Faculdade/Cálculo.md'), n('c', 'Casa/Cálculo.md', '2026-02-01T00:00:00Z'), n('d', 'Faculdade/Sub/Plano.md')]

  it('casa pelo nome do arquivo, sem caixa e mantendo o acento', () => {
    expect(findLinked(notes, 'nota b', '')?.id).toBe('a')
    expect(findLinked(notes, 'Calculo', '')).toBeNull()
  })

  it('nomes repetidos: vence a pasta da origem, depois a mais antiga', () => {
    expect(findLinked(notes, 'Cálculo', 'Casa')?.id).toBe('c')
    expect(findLinked(notes, 'Cálculo', '')?.id).toBe('b')
  })

  it('caminho casa inteiro ou pelo final, e aceita .md', () => {
    expect(findLinked(notes, 'Casa/Cálculo', 'Faculdade')?.id).toBe('c')
    expect(findLinked(notes, 'Sub/Plano', '')?.id).toBe('d')
    expect(findLinked(notes, 'Faculdade/Sub/Plano.md', '')?.id).toBe('d')
    expect(findLinked(notes, 'Outra/Plano', '')).toBeNull()
  })

  it('alvo vazio não casa com nada', () => {
    expect(findLinked(notes, '', '')).toBeNull()
  })
})
