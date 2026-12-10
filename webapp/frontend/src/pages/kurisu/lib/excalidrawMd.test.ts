// Testes do formato da nota de desenho (puro): escrever, ler de volta e o que NÃO entra no arquivo.
import { describe, expect, it } from 'vitest'
import { buildDrawing, drawingTitle, emptyDrawing, isDrawingNote, parseDrawing, textElements } from './excalidrawMd'

const draw = () => ({
  ...emptyDrawing(),
  elements: [
    { id: 'a1', type: 'rectangle', x: 0, y: 0 },
    { id: 'b2', type: 'text', text: 'Servidor\nWeb', x: 5, y: 5 },
    { id: 'c3', type: 'text', text: 'apagado', isDeleted: true },
    { id: 'd4', type: 'image', fileId: 'f' },
  ],
})

describe('nota de desenho', () => {
  it('escreve no formato do plugin e lê de volta', () => {
    const md = buildDrawing(draw(), 'Arquitetura')
    expect(isDrawingNote(md)).toBe(true)
    expect(md).toContain('excalidraw-plugin: parsed')
    expect(md).toContain('## Text Elements\nServidor Web ^b2')
    expect(drawingTitle(md)).toBe('Arquitetura')
    const back = parseDrawing(md)!
    expect(back.elements.map((e) => e.id)).toEqual(['a1', 'b2'])
  })

  it('o JSON fica numa linha só (merge por linha do Git trata como bloco)', () => {
    const md = buildDrawing(draw())
    const json = md.split('\n').filter((l) => l.startsWith('{"type":"excalidraw"'))
    expect(json).toHaveLength(1)
  })

  it('deixa de fora elementos apagados e imagens', () => {
    const ids = parseDrawing(buildDrawing(draw()))!.elements.map((e) => e.id)
    expect(ids).not.toContain('c3')
    expect(ids).not.toContain('d4')
  })

  it('nota nova e formato comprimido não quebram', () => {
    expect(parseDrawing(DRAWING_EMPTY)).toBeNull()
    expect(parseDrawing('```compressed-json\nN4Ig...\n```')).toBeNull()
    expect(parseDrawing('```json\n{quebrado\n```')).toBeNull()
    expect(isDrawingNote('# só texto')).toBe(false)
  })

  it('lista os textos em texto puro', () => {
    expect(textElements(draw().elements)).toEqual(['Servidor Web ^b2'])
  })
})

const DRAWING_EMPTY = '---\nexcalidraw-plugin: parsed\ntipo: desenho\n---\n'
