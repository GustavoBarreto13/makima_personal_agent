// Testes do formato da nota de desenho (puro): escrever, ler de volta e o que NÃO entra no arquivo.
import { compressToBase64 } from 'lz-string'
import { describe, expect, it } from 'vitest'
import { buildDrawing, drawingText, drawingTitle, drawingWords, embeddedFiles, emptyDrawing, isDrawingNote, isUnreadableDrawing, parseDrawing, textElements } from './excalidrawMd'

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

  it.each([
    ['excalidraw-plugin: parsed', true], ['tags: [a]\nexcalidraw-plugin: raw  # do plugin', true], ['"excalidraw-plugin": parsed', true], ['tipo: desenho', true],
    ['excalidraw-plugin:', false], ['excalidraw-plugin: false', false], ['excalidraw-plugin: # vazio', false], ['excalidraw-plugin: ""', false],
    ['outro-excalidraw-plugin: parsed', false], ['nota: excalidraw-plugin', false],
  ])('segue a detecção do plugin: %j → %s', (header, want) => {
    for (const eol of ['\n', '\r\n']) expect(isDrawingNote(`---\n${header}\n---\ntexto`.replaceAll('\n', eol))).toBe(want)
    expect(isDrawingNote(`texto\n---\n${header}\n---\n`)).toBe(false)
  })

  it('arquivo antigo do plugin (títulos com um # só) abre e troca só o desenho e os textos', () => {
    const base = '---\nexcalidraw-plugin: parsed\n---\n\n# Text Elements\nVelho ^b2\n\n# Embedded files\nf: [[foto.png]]\n\n%%\n# Drawing\n```json\n{"type":"excalidraw","version":2,"source":"plugin","elements":[],"appState":{},"files":{}}\n```\n%%'
    expect(embeddedFiles(base)).toEqual({ f: 'foto.png' })
    const out = buildDrawing({ ...parseDrawing(base)!, elements: [{ id: 'b2', type: 'text', text: 'Novo' }] }, '', base, embeddedFiles(base))
    expect(out).toContain('# Text Elements\nNovo ^b2\n\n# Embedded files\nf: [[foto.png]]')
    expect(out).not.toContain('Velho')
    expect(parseDrawing(out)!.elements).toHaveLength(1)
  })

  it('títulos escritos pela pessoa com o nome das seções do plugin não são tocados', () => {
    const above = '---\ntipo: desenho\n---\n# Drawing\n\n## Text Elements\nmeu texto\n\n## Embedded Files\nx: [[meu.png]]\n'
    const base = buildDrawing(emptyDrawing(), '', above)
    const out = buildDrawing({ ...emptyDrawing(), elements: [{ id: 'i', type: 'image', fileId: 'abc' }, { id: 't', type: 'text', text: 'Novo' }] }, '', base, { abc: 'a.png' })
    expect(out.startsWith(above)).toBe(true)
    expect(embeddedFiles(out)).toEqual({ abc: 'a.png' })
    expect(parseDrawing(out)!.elements).toHaveLength(2)
  })

  it('texto acima dos dados: aparece inteiro, sem o aviso do plugin nem o título que repete o nome', () => {
    const warn = '==⚠  Switch to EXCALIDRAW VIEW in the MORE OPTIONS menu of this document. ⚠== You can decompress Drawing data.'
    const note = (body: string) => buildDrawing(emptyDrawing(), '', `---\ntipo: desenho\n---\n${body}`)
    expect(drawingText(note('# Meu\n\nver [[Alvo]]\n- item'), 'Meu')).toBe('ver [[Alvo]]\n- item')
    expect(drawingText(note('# Outro\n\ntexto'), 'Meu')).toBe('# Outro\n\ntexto')
    expect(drawingText(buildDrawing(emptyDrawing(), 'Sem título'), 'Renomeado')).toBe('')
    expect(drawingText(note(`${warn}\n\nverso\n\n%%`))).toBe('verso')
    expect(drawingText(note(warn))).toBe('')
    expect(drawingWords(note(`${warn}\n\ndois termos`))).toBe(2)
    const old = '---\nexcalidraw-plugin: parsed\n---\nverso\n\n# Text Elements\nOi ^a\n\n%%\n# Drawing\n```json\n{"elements":[{"id":"a","type":"text","text":"Oi"}]}\n```\n%%'
    expect([drawingText(old), drawingText(old.replaceAll('\n', '\r\n'))]).toEqual(['verso', 'verso'])
    expect(drawingWords(old)).toBe(2)
  })

  it('arquivo antigo sem lista de imagens ganha a imagem nova', () => {
    const base = '---\nexcalidraw-plugin: parsed\n---\n# Text Elements\n%%\n# Drawing\n```json\n{"type":"excalidraw","elements":[]}\n```\n%%'
    const out = buildDrawing({ ...emptyDrawing(), elements: [{ id: 'i', type: 'image', fileId: 'abc' }] }, '', base, { abc: 'a.png' })
    expect(embeddedFiles(out)).toEqual({ abc: 'a.png' })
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

  it('nota CRLF que ainda não tinha desenho continua toda em CRLF', () => {
    const base = '---\ntipo: desenho\n---\n# Meu\n\nanotação\n'
    const scene = { ...emptyDrawing(), elements: [{ id: 't', type: 'text', text: 'Oi' }, { id: 'i', type: 'image', fileId: 'f' }] }
    const images = { f: 'anexos/x.png' }
    const out = buildDrawing(scene, '', base.replaceAll('\n', '\r\n'), images)
    expect(out).toBe(buildDrawing(scene, '', base, images).replaceAll('\n', '\r\n'))
    expect(parseDrawing(out)!.elements).toHaveLength(2)
  })

  describe('desenho compactado pelo plugin', () => {
    const scene = { type: 'excalidraw', version: 2, source: 'https://github.com/zsviczian/obsidian-excalidraw-plugin', extra: { a: 1 },
      elements: Array.from({ length: 40 }, (_, i) => ({ id: `e${i}`, type: i ? 'rectangle' : 'text', text: 'Olá, ação 🎨', x: i * 1.5, customData: { nivel: i } })), appState: { theme: 'light', gridSize: 20 }, files: {} }
    const packed = compressToBase64(JSON.stringify(scene, null, '\t')).match(/.{1,256}/g)!

    it.each(['\n', '\r\n'])('abre, regrava no mesmo formato e devolve a mesma cena (quebra %j)', (eol) => {
      const base = plugin.replaceAll('\n', eol).replace(/```json[\s\S]*?```/, () => ['```compressed-json', packed.join(eol + eol), '```'].join(eol))
      expect(isUnreadableDrawing(base)).toBe(false)
      expect(parseDrawing(base)).toEqual(scene)
      const out = buildDrawing(parseDrawing(base)!, '', base, embeddedFiles(base))
      expect(parseDrawing(out)).toEqual({ ...scene, appState: { ...scene.appState, viewBackgroundColor: 'transparent' } })
      const body = /```compressed-json\r?\n([\s\S]*?)\r?\n```/.exec(out)![1].split(eol + eol)
      expect(body.length).toBeGreaterThan(1)
      expect(body.slice(0, -1).every((part) => part.length === 256)).toBe(true)
      // fora do bloco e da lista de textos, nada muda
      const strip = (t: string) => t.replace(/```compressed-json[\s\S]*?```/, 'BLOCO').replace(/(## Text Elements\r?\n)[\s\S]*?(?=^(?:%%|## ))/m, '$1')
      expect(strip(out)).toBe(strip(base))
      expect(buildDrawing(parseDrawing(out)!, '', out, embeddedFiles(out))).toBe(out)
    })

    it('exemplo de JSON escrito antes do desenho não é tocado', () => {
      const base = `---\ntipo: desenho\n---\n\`\`\`json\n{"a":1}\n\`\`\`\n\n# Excalidraw Data\n\n%%\n## Drawing\n\`\`\`compressed-json\n${packed.join('\n\n')}\n\`\`\`\n%%\n`
      const out = buildDrawing(parseDrawing(base)!, '', base)
      expect(out).toContain('```json\n{"a":1}\n```')
      expect(parseDrawing(out)!.elements).toHaveLength(40)
    })
  })

  it('reconhece o desenho que não sabe ler', () => {
    expect(isUnreadableDrawing('## Drawing\n```compressed-json\nN4Ig\n```')).toBe(true)
    expect(isUnreadableDrawing('```json\n{quebrado\n```')).toBe(true)
    expect(isUnreadableDrawing(DRAWING_EMPTY)).toBe(false)
    expect(isUnreadableDrawing(plugin)).toBe(false)
  })
})
