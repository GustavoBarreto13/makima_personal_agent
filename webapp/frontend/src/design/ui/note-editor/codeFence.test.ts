// Testes do motor puro dos blocos de código: info-string, apelidos de linguagem e detecção de código colado.
import { describe, expect, it } from 'vitest'
import { canonicalLang, detectCode, formatFenceInfo, isHighlighted, languageLabel, parseFenceInfo } from './codeFence'

describe('parseFenceInfo', () => {
  it('lê só a linguagem', () => {
    expect(parseFenceInfo('sql')).toEqual({ lang: 'sql', title: '', highlight: [], fold: false })
  })

  it('lê linguagem, título, linhas destacadas e fold juntos', () => {
    const info = parseFenceInfo('python title="tools.py" {2,4-6} fold')
    expect(info.lang).toBe('python')
    expect(info.title).toBe('tools.py')
    expect(info.highlight).toEqual([2, 4, 5, 6])
    expect(info.fold).toBe(true)
  })

  it('título com espaços e chaves não confunde o destaque', () => {
    const info = parseFenceInfo('json title="config {prod}.json" {1}')
    expect(info.title).toBe('config {prod}.json')
    expect(info.highlight).toEqual([1])
  })

  it('info vazia e lixo não quebram', () => {
    expect(parseFenceInfo('')).toEqual({ lang: '', title: '', highlight: [], fold: false })
    expect(parseFenceInfo('{abc,,-}').highlight).toEqual([])
  })

  it('limita intervalos absurdos', () => {
    expect(parseFenceInfo('{1-999999}').highlight.length).toBeLessThanOrEqual(5000)
  })
})

describe('formatFenceInfo', () => {
  it('é o inverso do parse e junta linhas vizinhas em intervalo', () => {
    const text = 'python title="tools.py" {2,4-6} fold'
    expect(formatFenceInfo(parseFenceInfo(text))).toBe(text)
  })

  it('só escreve o que existe', () => {
    expect(formatFenceInfo({ lang: 'sql', title: '', highlight: [], fold: false })).toBe('sql')
    expect(formatFenceInfo({ lang: '', title: '', highlight: [], fold: false })).toBe('')
  })

  it('troca aspas do título para não quebrar o formato', () => {
    expect(formatFenceInfo({ lang: 'sql', title: 'a"b', highlight: [], fold: false })).toBe(`sql title="a'b"`)
  })
})

describe('linguagens', () => {
  it('resolve apelidos', () => {
    expect(canonicalLang('py')).toBe('python')
    expect(canonicalLang('TS')).toBe('typescript')
    expect(canonicalLang('sh')).toBe('bash')
    expect(canonicalLang('klingon')).toBeNull()
    expect(canonicalLang('')).toBeNull()
  })

  it('mostra um nome legível', () => {
    expect(languageLabel('py')).toBe('Python')
    expect(languageLabel('klingon')).toBe('klingon')
    expect(languageLabel('')).toBe('Código')
  })

  it('destaca a linha certa', () => {
    expect(isHighlighted(parseFenceInfo('sql {3}'), 3)).toBe(true)
    expect(isHighlighted(parseFenceInfo('sql {3}'), 2)).toBe(false)
  })
})

describe('detectCode', () => {
  it('reconhece SQL', () => {
    expect(detectCode('SELECT id, nome\nFROM pessoas\nWHERE ativo = true')?.lang).toBe('sql')
  })

  it('reconhece Python', () => {
    expect(detectCode('import os\n\ndef soma(a, b):\n    return a + b')?.lang).toBe('python')
  })

  it('não oferece nada para prosa nem para uma linha só', () => {
    expect(detectCode('Hoje eu fui ao mercado.\nComprei pão e leite e voltei para casa.')).toBeNull()
    expect(detectCode('SELECT * FROM pessoas')).toBeNull()
    expect(detectCode('')).toBeNull()
  })
})
