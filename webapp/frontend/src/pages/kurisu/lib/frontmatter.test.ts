import { describe, expect, it } from 'vitest'
import { stripFrontmatter } from '../../../design/core/notes'
import { applyTextEdits, editFrontmatter, frontmatterRange, readFrontmatter, validateFrontmatterSource, withoutFrontmatter, type PropertyOperation } from './frontmatter'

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

// Cada bloco abaixo reproduz uma falha do ataque de integridade (reviews/090-yaml-integridade.md).
describe('integridade do frontmatter', () => {
  const add = (md: string, key: string, value: string) => change(md, { type: 'add', key, value })
  const remove = (md: string, key: string) => change(md, { type: 'remove', key })

  // stripFrontmatter já tem paridade testada com o mdparse.py do backend, então serve de referência aqui.
  it.each([
    '---\na: 1\n---\nCorpo', '---\na: 1\n---', '---\n---\nCorpo\n---\nFim', '---\n---', '---\n\n---\nCorpo',
    '---\na: 1\n...\n# Título\n', '---\na: 1\n...\n# Título\n\n---\nTexto\n', '\uFEFF---\na: 1\n---\nCorpo',
    '---\na: 1\n---\n---\nb: 2\n---\nTexto', '---\r\na: 1\r\n---\r\nCorpo', '---\na: x\r---\nb: 1\n---\nCorpo',
    '---\na: x\u2028---\nb: 1\n---\nCorpo', '--- \t\na: 1\n--- \t\nCorpo', '---\na: 1\n----\nCorpo',
  ])('usa o mesmo limite de bloco do backend: %j', md => {
    expect(withoutFrontmatter(md)).toBe(stripFrontmatter(md))
  })

  it('ALTA-1: não transforma nem esconde o texto quando há o marcador "..."', () => {
    const md = '---\na: 1\n...\n# Título\n\n---\nTexto\n'
    expect(readFrontmatter(md).status).toBe('source')
    expect(frontmatterRange(md)).toBeUndefined()
    expect(() => remove(md, 'a')).toThrow('fonte')
    expect(() => add(md, 'b', '2')).toThrow('fonte')
    // Sem um `---` de fechamento, o backend não vê bloco nenhum: tudo é corpo.
    const open = '---\na: 1\n...\n# Título\n'
    expect(readFrontmatter(open).block).toBeUndefined()
    expect(withoutFrontmatter(open)).toBe(open)
    expect(() => add(open, 'b', '2')).toThrow('fechamento')
  })

  it.each([
    '---\ntitulo_do_corpo: valor\n---\nTexto\n', '---\nParágrafo entre réguas\n---\n', '---\nParágrafo\n', '---', '--- \r\nTexto',
  ])('ALTA-2: remover a última propriedade não transforma a régua do corpo em propriedades: %j', body => {
    const after = remove('---\na: 1\n---\n' + body, 'a')
    expect(after).toBe('---\n\n---\n' + body)
    expect(stripFrontmatter(after)).toBe(body)
    expect(readFrontmatter(after)).toMatchObject({ status: 'ready', entries: [] })
    expect(stripFrontmatter(add(after, 'b', '2'))).toBe(body)
  })

  it('ALTA-3: com BOM, mantém só a fonte e protege os campos técnicos', () => {
    const md = '\uFEFF---\nagente: frieren\nid: 004\ntipo: livro\n---\n# Corpo\n'
    expect(readFrontmatter(md)).toMatchObject({ status: 'source', entries: [] })
    expect(frontmatterRange(md)).toBeUndefined()
    expect(() => add(md, 'nova', 'x')).toThrow('BOM')
    expect(readFrontmatter('\uFEFF# Título\n').status).toBe('absent')
    expect(() => add('\uFEFF# Título\n', 'x', '1')).toThrow('BOM')
    expect(validateFrontmatterSource(md, md.replace('004', '999'))).toContain('vínculo')
    // Tirar o BOM na fonte é o conserto; colocar um faria o backend perder o vínculo.
    expect(validateFrontmatterSource(md, md.slice(1))).toBeUndefined()
    expect(validateFrontmatterSource(md.slice(1), md)).toContain('vínculo')
  })

  it('ALTA-4: acrescenta itens após tab ou item vazio e recusa valor na linha seguinte', () => {
    const tab = '---\ntags:\n  -\ta\n  -\tb\n---\n'
    expect(value(tab, 'tags', 'a\nb\nc')).toBe(tab.replace('  -\tb\n', '  -\tb\n  -\tc\n'))
    const empty = '---\ntags:\n  - a\n  -\n---\n'
    expect(value(empty, 'tags', 'a\n\nc')).toBe('---\ntags:\n  - a\n  -\n  - c\n---\n')
    const below = '---\ntags:\n  - a\n  -\n    b\nordem: 1\n---\n'
    expect(() => value(below, 'tags', 'a\nb\nc')).toThrow('fonte')
    expect(() => value(below, 'tags', 'a')).toThrow('fonte')
    const middle = '---\ntags:\n  - a\n  -\n  - b\n---\n'
    expect(value(middle, 'tags', 'a\nx\nb')).toBe(middle.replace('  -\n', '  - x\n'))
  })

  it('trata como texto literal um item novo que parece lista ou texto entre aspas', () => {
    const md = '---\ntags:\n  - a\n---\n'
    for (const item of ['[x, y]', '"x"', '# x']) {
      expect(readFrontmatter(value(md, 'tags', 'a\n' + item)).entries[0]).toMatchObject({ kind: 'list', text: 'a\n' + item })
    }
  })

  it.each(['# inj\n  1', '&anc 1', '!!int 1', ' 1', '1 ', '1 # x', '-.inf', '+.inf', '.inf', '.nan', '007', ''])('MÉDIA-5: recusa %j em campo numérico', text => {
    expect(() => value('---\nn: 42\n---\n', 'n', text)).toThrow('número')
  })
  it.each(['0', '-1', '+2.50', '.5', '1e3', '0x1F', '0o17', '9007199254740993'])('aceita o número %s como digitado', text => {
    expect(value('---\nn: 42\n---\n', 'n', text)).toBe(`---\nn: ${text}\n---\n`)
  })

  it.each(['|', '>', '|+', '>+', '|-'])('MÉDIA-6: protege tipo em bloco escalar %s', style => {
    for (const kind of ['desenho', 'codigo']) {
      const plain = '---\na: 1\n---\n'
      const md = `---\na: 1\ntipo: ${style}\n  ${kind}\n---\n`
      expect(validateFrontmatterSource(plain, md)).toContain('formato')
      expect(validateFrontmatterSource(md, plain)).toContain('formato')
      expect(readFrontmatter(md).entries[1].protected).toBe(true)
    }
  })
  it('MÉDIA-6: protege tipo que chega por um alias', () => {
    const md = '---\na: &x desenho\n---\n'
    expect(validateFrontmatterSource(md, '---\na: &x desenho\ntipo: *x\n---\n')).toContain('formato')
  })

  it.each(['0008 ', '0008\t'])('MÉDIA-7: conserva o espaço final de %j', text => {
    expect(readFrontmatter(value('---\na: texto\n---\n', 'a', text)).entries[0].text).toBe(text)
    expect(readFrontmatter(value('---\na: [x, y]\n---\n', 'a', 'x\n' + text)).entries[0].text).toBe('x\n' + text)
    expect(readFrontmatter(value('---\na:\n  - x\n---\n', 'a', text)).entries[0].text).toBe(text)
  })

  it.each(['"linha 1\n  linha 2"', "'linha 1\n  linha 2'", '[a, # com\n  b]', '[a,\n  b]'])('BAIXA-8: não cria campo travado com %j', text => {
    expect(() => add('---\na: 1\n---\n', 'novo', text)).toThrow('uma linha')
  })

  it.each(['\u0000', '\t', '\u007f', '\u0085', '\u2028', '\u2029', '\uFEFF'])('BAIXA-9: recusa o caractere de controle %j no nome', char => {
    const md = '---\na: 1\n---\n'
    expect(() => add(md, `a${char}b`, '1')).toThrow('nome')
    expect(() => change(md, { type: 'rename', key: 'a', value: `a${char}b` })).toThrow('nome')
  })
  it('escapa caracteres de controle no valor e aceita emoji composto no nome', () => {
    const md = '---\na: x\n---\n'
    const after = value(md, 'a', 'x\u0000\u0085\u2028y')
    expect(after).toBe('---\na: "x\\u0000\\u0085\\u2028y"\n---\n')
    expect(readFrontmatter(after).entries[0].text).toBe('x\u0000\u0085\u2028y')
    expect(add(md, '👨‍👩‍👧', '1')).toContain('👨‍👩‍👧: 1\n')
  })

  it('deixa salvar o corpo de uma nota antiga que começa com régua', () => {
    for (const md of ['---\nParágrafo\n', '---\n---\nParágrafo\n']) {
      expect(validateFrontmatterSource(md, md + 'mais')).toBeUndefined()
      expect(validateFrontmatterSource('# Nota\n', md)).toContain('fechamento')
    }
  })
})
