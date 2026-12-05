import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'
import { buildFolderTree, buildTagTree, folderOf, extractLinks, extractOutline, extractTags, linkKey, matchesTag, previewOf, readingMinutes, stripFrontmatter, titleOf, wordCount } from './notes'

describe('extractTags', () => {
  it('acha tags simples e aninhadas, em minúsculas e sem repetição', () => {
    expect(extractTags('Oi #Projetos/Editor e #ideias, de novo #projetos/editor')).toEqual(['projetos/editor', 'ideias'])
  })
  it('não confunde título, URL, wikilink nem código com tag', () => {
    const md = '# Título\n\nVeja https://x.com/#ancora e [[Nota#Seção]] e `#nada`\n\n```\n#bloco\n```\n\nok #certa'
    expect(extractTags(md)).toEqual(['certa'])
  })
  it('aceita acentos e ignora número puro', () => {
    expect(extractTags('#faculdade/cálculo #2026 #ação')).toEqual(['faculdade/cálculo', 'ação'])
  })
})

describe('buildTagTree', () => {
  const notes = [{ tags: ['projetos/editor', 'ideias'] }, { tags: ['projetos/caderno'] }, { tags: ['projetos'] }]
  it('conta cada nota uma vez por nó, somando as subtags', () => {
    const tree = buildTagTree(notes)
    const projetos = tree.find((n) => n.path === 'projetos')!
    expect(projetos.count).toBe(3)
    expect(projetos.children.map((c) => [c.path, c.count])).toEqual([['projetos/caderno', 1], ['projetos/editor', 1]])
    expect(tree.map((n) => n.name)).toEqual(['ideias', 'projetos'])
  })
  it('filtro por tag inclui as subtags', () => {
    expect(matchesTag(['projetos/editor'], 'projetos')).toBe(true)
    expect(matchesTag(['projetos2'], 'projetos')).toBe(false)
  })
})

describe('buildFolderTree', () => {
  const notes = [{ path: 'Faculdade/Cálculo/Limites.md' }, { path: 'Faculdade/Cálculo/Derivadas.md' }, { path: 'Faculdade/Resumo.md' }, { path: 'Inbox/Ideias.md' }, { path: 'Solta.md' }]
  it('monta a árvore pelas pastas, somando as subpastas e ignorando arquivo na raiz', () => {
    const tree = buildFolderTree(notes)
    expect(tree.map((n) => [n.name, n.count])).toEqual([['Faculdade', 3], ['Inbox', 1]])
    expect(tree[0].children.map((c) => [c.path, c.count])).toEqual([['Faculdade/Cálculo', 2]])
  })
  it('folderOf devolve a pasta da nota', () => {
    expect(folderOf('Faculdade/Cálculo/Limites.md')).toBe('Faculdade/Cálculo')
    expect(folderOf('Solta.md')).toBe('')
  })
})

describe('outline, título e prévia', () => {
  const md = '# Plano\n\nTexto **forte** com [[Outra|apelido]].\n\n## Parte 1\n```\n# não é título\n```\n### Detalhe\n#### H4 fica fora'
  it('sumário só tem H1–H3 fora de código, com posição', () => {
    const o = extractOutline(md)
    expect(o.map((i) => [i.level, i.text])).toEqual([[1, 'Plano'], [2, 'Parte 1'], [3, 'Detalhe']])
    expect(md.slice(o[1].from, o[1].from + 10)).toBe('## Parte 1')
  })
  it('título e prévia', () => {
    expect(titleOf(md)).toBe('Plano')
    expect(titleOf('só uma linha')).toBe('só uma linha')
    expect(titleOf('')).toBe('Sem título')
    expect(previewOf(md)).toBe('Texto forte com apelido.')
    expect(previewOf('# T\n\n#a/b #c\n\nDepois do texto #d continua')).toBe('Depois do texto continua')
  })
})

describe('palavras', () => {
  it('conta só texto, sem sintaxe nem código', () => {
    expect(wordCount('# Oi\n\n**dois** [[três|quatro]] `cinco`\n- [ ] seis')).toBe(4)
  })
  it('tempo de leitura mínimo de 1 minuto', () => {
    expect(readingMinutes(10)).toBe(1)
    expect(readingMinutes(1000)).toBe(5)
  })
})

// Paridade com agents/kurisu/notes/mdparse.py: os dois lados leem os mesmos casos. Mudou um, mude o outro.
interface Cases {
  tags: Array<{ input: string; expected: string[] }>
  title: Array<{ input: string; expected: string }>
  preview: Array<{ input: string; expected: string }>
  word_count: Array<{ input: string; expected: number }>
  outline: Array<{ input: string; expected: Array<[number, string]> }>
  links: Array<{ input: string; expected: Array<[string, string | null, string | null, boolean, number]> }>
  link_key: Array<{ input: string; expected: string }>
}
const CASES: Cases = JSON.parse(readFileSync(resolve(process.cwd(), '../../specs/080-kurisu-caderno/fixtures/mdparse_cases.json'), 'utf-8'))

describe('paridade com o mdparse.py', () => {
  it.each(CASES.tags)('tags: $input', ({ input, expected }) => expect(extractTags(input)).toEqual(expected))
  it.each(CASES.title)('título: $input', ({ input, expected }) => expect(titleOf(input)).toBe(expected))
  it.each(CASES.preview)('prévia: $input', ({ input, expected }) => expect(previewOf(input)).toBe(expected))
  it.each(CASES.word_count)('palavras: $input', ({ input, expected }) => expect(wordCount(input)).toBe(expected))
  it.each(CASES.outline)('sumário: $input', ({ input, expected }) => {
    expect(extractOutline(input).map((o) => [o.level, o.text])).toEqual(expected)
  })
})

describe('links', () => {
  it.each(CASES.links)('links: $input', ({ input, expected }) => {
    expect(extractLinks(input).map((l) => [l.target, l.heading, l.alias, l.embed, l.start])).toEqual(expected)
  })
  it.each(CASES.link_key)('chave: $input', ({ input, expected }) => expect(linkKey(input)).toBe(expected))
})

describe('stripFrontmatter', () => {
  it('tira o bloco do topo e deixa o resto', () => {
    expect(stripFrontmatter('---\na: 1\n---\n# Oi')).toBe('# Oi')
  })
  it('sem bloco devolve igual; bloco não fechado não conta', () => {
    expect(stripFrontmatter('# Oi')).toBe('# Oi')
    expect(stripFrontmatter('---\na: 1\n# Oi')).toBe('---\na: 1\n# Oi')
  })
  it('o sumário aponta para o texto original (com o bloco)', () => {
    const md = '---\na: 1\n---\n# Oi'
    expect(extractOutline(md)[0].from).toBe(md.indexOf('# Oi'))
  })
})
