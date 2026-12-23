import { describe, expect, it } from 'vitest'
import { applyTextEdits, editFrontmatter, readFrontmatter, validateFrontmatterSource, withoutFrontmatter, type PropertyOperation } from './frontmatter'

const change = (md: string, operation: PropertyOperation) => applyTextEdits(md, editFrontmatter(md, operation))
const value = (md: string, key: string, value: string) => change(md, { type: 'value', key, value })

describe('frontmatter da Kurisu', () => {
  it.each(['# Título\n\n---\ntexto\n---', '```yaml\n---\na: 1\n---\n```', '\n---\na: 1\n---'])('preserva régua ou exemplo fora do topo', md => {
    expect(readFrontmatter(md).status).toBe('absent')
    expect(withoutFrontmatter(md)).toBe(md)
  })
  it('cria o bloco só com uma chave confirmada e herda CRLF do texto', () => {
    const md = '# Nota\r\n\r\nConteúdo'
    expect(() => change(md, { type: 'add', key: '', value: 'x' })).toThrow('nome')
    expect(change(md, { type: 'add', key: 'ordem', value: '4' })).toBe('---\r\nordem: 4\r\n---\r\n' + md)
  })
  it('troca apenas o token selecionado com emoji, caracteres combinantes, CRLF e comentários', () => {
    const md = '---  \r\n# 📝\r\nseção:  "café 🌱"  # keep\r\nordem:   4  \r\n--- \t\r\n\r\n# 🧭\r\n'
    const from = md.indexOf('4')
    expect(editFrontmatter(md, { type: 'value', key: 'ordem', value: '5' })).toEqual([{ from, to: from + 1, insert: '5' }])
    expect(value(md, 'seção', '東京 "雨"')).toBe(md.replace('"café 🌱"', '"東京 \\"雨\\""'))
    expect(withoutFrontmatter(md)).toBe('\r\n# 🧭\r\n')
  })
  it('preserva aspas simples, aspas duplas, identificadores e inteiros grandes', () => {
    const md = "---\na: '123'\nb: \"2026-12-19\"\nc: 0007\nd: 9007199254740993\n---"
    expect(readFrontmatter(md).entries.map(item => [item.kind, item.text])).toEqual([
      ['text', '123'], ['text', '2026-12-19'], ['text', '0007'], ['number', '9007199254740993'],
    ])
    expect(value(md, 'a', "d'água")).toBe(md.replace("'123'", "'d''água'"))
    expect(value(md, 'c', '0008')).toBe(md.replace('0007', '0008'))
    expect(value(md, 'c', '42')).toBe(md.replace('0007', '"42"'))
    expect(editFrontmatter(md, { type: 'value', key: 'd', value: '9007199254740993' })).toEqual([])
  })
  it('exibe datas civis e conserva o fuso e precisão na edição de timestamps', () => {
    const md = '---\ndia: 2024-02-29\ninstante: 2026-12-19T18:22:03.004-03:00\nativo: true\n---\n'
    expect(readFrontmatter(md).entries.map(item => [item.kind, item.text])).toEqual([
      ['date', '29/02/2024'], ['datetime', '2026-12-19T18:22:03.004-03:00'], ['boolean', 'true'],
    ])
    expect(value(md, 'dia', '28/02/2026')).toBe(md.replace('2024-02-29', '2026-02-28'))
    expect(value(md, 'instante', '2026-12-19T19:22:03.004-03:00')).toBe(md.replace('T18:', 'T19:'))
    expect(() => value(md, 'dia', '29/02/2026')).toThrow('data')
    expect(() => value(md, 'ativo', 'sim')).toThrow('true ou false')
  })
  it('preserva listas inline, espaçamento, aspas e wikilinks', () => {
    const md = '---\ntags: [ alfa , "beta",  \'[[Nota]]\' ] # ok\nref: [[Outra]]\n---'
    expect(readFrontmatter(md).entries.map(item => item.kind)).toEqual(['list', 'link'])
    expect(value(md, 'tags', 'alfa\ngama\n[[Nota]]')).toBe(md.replace('"beta"', '"gama"'))
    expect(value(md, 'tags', 'alfa\nbeta\n[[Nota]]\nnova')).toBe(md.replace("'[[Nota]]'", "'[[Nota]]', nova"))
    expect(value(md, 'ref', '[[Nova#Parte|Alias]]')).toBe(md.replace('[[Outra]]', '"[[Nova#Parte|Alias]]"'))
  })
  it('edita listas de bloco por item e preserva comentários ao adicionar', () => {
    const md = '---\ntags:\n  - a # primeiro\n  - \'b\'\nordem: 1\n---\n'
    expect(value(md, 'tags', 'a\nc\nd')).toBe(md.replace("  - 'b'\n", "  - 'c'\n  - d\n"))
    expect(() => value(md, 'tags', 'a')).toThrow('comentários')
    expect(value(md.replace(' # primeiro', ''), 'tags', '')).toBe('---\ntags: []\nordem: 1\n---\n')
  })

  it('preserva o comentário dentro de uma lista inline vazia', () => {
    const md = '---\ntags: [ # manter dentro\n  ]\nordem: 1\n---'
    expect(() => value(md, 'tags', 'a')).toThrow('comentários')
    expect(() => change(md, { type: 'remove', key: 'tags' })).toThrow('comentários')
    expect(value(md, 'ordem', '2')).toBe(md.replace('ordem: 1', 'ordem: 2'))
  })
  it('mantém campos complexos e âncoras intactos enquanto edita um vizinho seguro', () => {
    const md = '---\nbase: &p 7\nalias: *p\nobj: {a: [1, 2]}\na: |\n  alto\nz: 1\n---'
    expect(readFrontmatter(md).entries.map(item => item.kind)).toEqual(['source', 'source', 'source', 'source', 'number'])
    expect(value(md, 'z', '2')).toBe(md.replace('z: 1', 'z: 2'))
    expect(() => value(md, 'base', '9')).toThrow('protegida')
  })
  it.each(['---\na: 1\na: 2\n---', '---\na: 1\n', '---\na: [1\n---', '---\na: !custom valor\n---'])('rejeita alterações estruturadas inseguras', md => {
    expect(readFrontmatter(md).status).toBe('invalid')
    expect(() => value(md, 'a', '4')).toThrow()
  })
  it('preserva comentários soltos e remove delimitadores apenas quando o bloco fica vazio', () => {
    const remove = { type: 'remove', key: 'a' } as const
    expect(change('---\na: 1\n---\ncorpo', remove)).toBe('corpo')
    expect(change('---\na: 1 # texto\n---\ncorpo', remove)).toBe('---\n# texto\n---\ncorpo')
    expect(change('---\n# texto\na: 1\n---\ncorpo', remove)).toBe('---\n# texto\n---\ncorpo')
  })
  it('mantém comentário inline com seu campo ao mover e resguarda comentário ambíguo', () => {
    const md = '---\na: 1 # a\r\nb: \'dois\' # b\nc: 3\n---'
    expect(change(md, { type: 'move', key: 'b', target: 'a' })).toBe('---\nb: \'dois\' # b\na: 1 # a\r\nc: 3\n---')
    expect(change(md, { type: 'move', key: 'a', target: 'b' })).toBe('---\nb: \'dois\' # b\na: 1 # a\r\nc: 3\n---')
    expect(() => change(md.replace('b:', '# talvez\nb:'), { type: 'move', key: 'b', target: 'a' })).toThrow('comentários')
  })
  it('rejeita chave vazia e duplicada e preserva estilo da chave existente', () => {
    const md = '---\n"a": 1\nb: 2\n---'
    expect(() => change(md, { type: 'rename', key: 'a', value: 'b' })).toThrow('Já existe')
    expect(change(md, { type: 'rename', key: 'a', value: 'seção' })).toBe(md.replace('"a"', '"seção"'))
  })
  it('mantém campos técnicos protegidos na tabela e ao salvar da fonte', () => {
    const md = '---\nagente: frieren\ntipo: livro\nid: 004\nordem: 1\n---\n# Corpo'
    expect(readFrontmatter(md).entries.map(item => item.protected)).toEqual([true, true, true, false])
    expect(() => value(md, 'tipo', 'anime')).toThrow('protegida')
    expect(validateFrontmatterSource(md, md.replace('004', '005'))).toContain('vínculo')
    expect(validateFrontmatterSource(md, md.replace('ordem: 1', 'ordem: 2'))).toBeUndefined()
    expect(validateFrontmatterSource(md, '# Corpo')).toContain('vínculo')
    expect(validateFrontmatterSource('# Corpo', '---\ntipo: desenho\n---\n# Corpo')).toContain('formato')
  })
  it('edita valores vazios sem consumir comentários nem colar texto ao separador', () => {
    expect(value('---\na: # salvar\n---', 'a', 'novo')).toBe('---\na: novo # salvar\n---')
    expect(value('---\na:\n---', 'a', 'novo')).toBe('---\na: novo\n---')
  })

  it('permite corrigir YAML legado na fonte e mantém estruturas válidas sem formulário', () => {
    const invalid = '---\na: [\n---\n# Corpo'
    const fixed = invalid.replace('a: [', 'a: [b]')
    expect(validateFrontmatterSource(invalid, fixed)).toBeUndefined()
    const flow = '---\n{a: 1, id: 123}\n---\n# Corpo'
    expect(readFrontmatter(flow).status).toBe('source')
    expect(validateFrontmatterSource(flow, flow.replace('a: 1', 'a: 2'))).toBeUndefined()
    expect(validateFrontmatterSource(flow, flow.replace('123', '456'))).toContain('vínculo')
    expect(validateFrontmatterSource(invalid, invalid.replace('# Corpo', '# Novo'))).toBeUndefined()
  })

  it('cria lista simples, mantém zeros novos como texto e impede campos técnicos entre aspas', () => {
    const md = '---\na: 1\n---\n'
    expect(change(md, { type: 'add', key: 'tags', value: '[uma, "duas"]' })).toContain('tags: [uma, "duas"]\n')
    expect(change(md, { type: 'add', key: 'sequencia', value: '009' })).toContain('sequencia: "009"\n')
    expect(() => change(md, { type: 'add', key: 'tipo', value: '"desenho"' })).toThrow('formato')
  })
})
