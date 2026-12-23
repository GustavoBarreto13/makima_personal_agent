// Testes do formato da nota de desenho (puro): escrever, ler de volta e o que NÃO entra no arquivo.
import { describe, expect, it } from 'vitest'
import { buildDrawing, drawingTitle, embeddedFiles, emptyDrawing, isDrawingNote, isUnreadableDrawing, parseDrawing, textElements } from './excalidrawMd'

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

describe('gravar por cima do que já existia', () => {
  const plugin = ['---', 'excalidraw-plugin: parsed', 'tipo: desenho', 'tags: [excalidraw]', '---', '==aviso do plugin==', '', '# Excalidraw Data', '', '## Text Elements', 'Velho ^b2', '', '## Embedded Files',
    'f: [[anexos/foto.png]]', '', '%%', '## Drawing', '```json', '{"type":"excalidraw","version":2,"source":"plugin","elements":[],"appState":{"theme":"light"},"files":{}}', '```', '%%', 'rodapé', ''].join('\n')

  it.each(['\n', '\r\n'])('troca só o desenho e os textos (quebra %j)', (eol) => {
    const base = plugin.replaceAll('\n', eol)
    const data = { ...parseDrawing(base)!, elements: [{ id: 'b2', type: 'text', text: 'Novo $& texto' }, { id: 'i', type: 'image', fileId: 'f' }] }
    const out = buildDrawing(data, '', base, embeddedFiles(base))
    const strip = (t: string) => t.replace(/^\{"type".*$/m, 'JSON').replace(/^.* \^b2\r?$/m, 'TEXTO')
    expect(strip(out)).toBe(strip(base))
    expect(out).toContain('Novo $& texto ^b2')
    const back = parseDrawing(out)!
    expect([back.source, back.appState.theme, back.elements.map((e) => e.id)]).toEqual(['plugin', 'light', ['b2', 'i']])
    expect(buildDrawing(back, '', out, embeddedFiles(out))).toBe(out)
  })

  it('imagem nova entra com o caminho do anexo, e sem anexo fica de fora', () => {
    const base = buildDrawing(emptyDrawing(), 'T')
    const data = { ...emptyDrawing(), elements: [{ id: 'i', type: 'image', fileId: 'abc' }] }
    const out = buildDrawing(data, 'T', base, { abc: 'anexos/x.png' })
    expect(embeddedFiles(out)).toEqual({ abc: 'anexos/x.png' })
    expect(parseDrawing(out)!.elements).toHaveLength(1)
    expect(parseDrawing(buildDrawing(data, 'T', base))!.elements).toHaveLength(0)
  })

  it('texto de uma nota que ainda não tinha desenho é preservado', () => {
    const out = buildDrawing(emptyDrawing(), '', '---\ntipo: desenho\n---\n# Meu\n\nanotação\n')
    expect(out.startsWith('---\ntipo: desenho\n---\n# Meu\n\nanotação\n\n# Excalidraw Data')).toBe(true)
  })

  it('reconhece o desenho que não sabe ler', () => {
    expect(isUnreadableDrawing('## Drawing\n```compressed-json\nN4Ig\n```')).toBe(true)
    expect(isUnreadableDrawing('```json\n{quebrado\n```')).toBe(true)
    expect(isUnreadableDrawing(DRAWING_EMPTY)).toBe(false)
    expect(isUnreadableDrawing(plugin)).toBe(false)
  })
})
