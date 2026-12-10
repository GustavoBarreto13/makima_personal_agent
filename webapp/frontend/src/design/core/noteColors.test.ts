// Cores do texto/fundo das notas (estilo Notion): formato do arquivo, paleta e leitura dos trechos.
import { describe, expect, it } from 'vitest'
import { closeTag, colorFromHex, findColorSpans, NOTE_COLORS, openTag, stripColors } from './noteColors'
import { extractOutline, extractTags, previewOf, titleOf, wordCount } from './notes'

describe('noteColors', () => {
  it('ida e volta: cada cor da paleta vira etiqueta e a etiqueta volta à mesma cor', () => {
    for (const c of NOTE_COLORS) {
      for (const kind of ['text', 'bg'] as const) {
        const md = `${openTag(kind, c)}x${closeTag(kind)}`
        const [sp] = findColorSpans(md)
        expect(sp).toMatchObject({ kind, color: c })
      }
    }
    expect(openTag('text', 'red')).toBe('<span style="color:#D44C47">')
    expect(openTag('bg', 'red')).toBe('<mark style="background:#FDEBEC">')
  })

  it('hex fora da paleta é reconhecido como trecho, mas sem cor (o editor não pinta)', () => {
    expect(colorFromHex('#123456', 'text')).toBeNull()
    expect(colorFromHex('d44c47', 'text')).toBe('red')
    expect(findColorSpans('<span style="color:#123456">x</span>')[0].color).toBeNull()
  })

  it('posições do texto de dentro, inclusive um span dentro de um mark', () => {
    const md = `a ${openTag('bg', 'yellow')}${openTag('text', 'blue')}oi${closeTag('text')}${closeTag('bg')} b`
    const spans = findColorSpans(md)
    expect(spans.map((s) => s.kind)).toEqual(['bg', 'text'])
    const inner = spans[1]
    expect(md.slice(inner.innerFrom, inner.innerTo)).toBe('oi')
    expect(md.slice(spans[0].from, spans[0].to)).toBe(md.slice(2, -2))
  })

  it('etiqueta com a propriedade trocada (span com background) não é do nosso formato', () => {
    expect(findColorSpans('<span style="background:#FDEBEC">x</span>')).toEqual([])
  })

  it('stripColors tira as etiquetas e deixa o texto', () => {
    expect(stripColors(`um ${openTag('text', 'red')}aviso${closeTag('text')} aqui`)).toBe('um aviso aqui')
  })

  it('o #hex do estilo não vira tag; título, prévia, sumário e palavras ignoram as etiquetas (paridade com mdparse.py)', () => {
    const md = '# Plano <span style="color:#D44C47">urgente</span>\n\nHoje <mark style="background:#FDEBEC"><span style="color:#D44C47">nada</span></mark> mais #real'
    expect(extractTags(md)).toEqual(['real'])
    expect(titleOf(md)).toBe('Plano urgente')
    expect(previewOf(md)).toBe('Hoje nada mais')
    expect(wordCount(md)).toBe(6)
    expect(extractOutline(md)[0].text).toBe('Plano urgente')
  })
})
