import { CompletionContext, type CompletionResult } from '@codemirror/autocomplete'
import { EditorState } from '@codemirror/state'
import { describe, expect, it } from 'vitest'
import { completionSources, type CompletionData } from './completions'

const DATA: CompletionData = {
  notes: async (q) => (q ? [{ id: '1', title: 'Cálculo II', path: 'Faculdade/Cálculo II.md', insert: 'Faculdade/Cálculo II' }, { id: '2', title: 'Nota B', path: 'Nota B.md' }] : []),
  headings: async (t) => (t === 'Nota B' ? ['Limites', 'Derivadas'] : []),
  tags: () => [{ path: 'estudo', count: 3 }],
  people: async (q) => (q ? [{ id: '42', name: 'Bia Almeida', hint: 'Amiga' }] : []),
  agents: async () => [{ key: 'akane', aliases: [], label: 'Akane', hint: 'filmes' }, { key: 'kaguya', aliases: ['k'], label: 'Kaguya', hint: 'tarefas' }],
  refs: async (agent, q) => (agent === 'akane' && q ? [{ agent: 'akane', type: 'movie', id: '9', label: 'Past Lives', hint: 'filme · 2023' }] : []),
  templates: async () => [{ id: 't1', title: 'Reunião' }],
  applyTemplate: async () => '# Reunião\n- ',
}

/** Roda todas as fontes com o cursor no fim do texto e devolve o primeiro resultado. */
async function complete(text: string, data: CompletionData = DATA): Promise<CompletionResult | null> {
  const state = EditorState.create({ doc: text })
  for (const source of completionSources(data)) {
    const r = await source(new CompletionContext(state, text.length, true))
    if (r) return r
  }
  return null
}
const labels = (r: CompletionResult | null) => (r?.options ?? []).map((o) => o.displayLabel ?? o.label)

describe('[[ notas e seções', () => {
  it('busca no servidor e marca o caminho completo quando o nome é repetido', async () => {
    const r = await complete('veja [[calc')
    expect(labels(r)).toEqual(['Cálculo II', 'Nota B', 'Criar “calc”'])
    expect(r?.from).toBe(5)
  })

  it('não oferece “Criar” quando a nota já existe', async () => {
    const r = await complete('[[Nota B')
    expect(labels(r)).not.toContain('Criar “Nota B”')
  })

  it('depois de # sugere as seções da nota escolhida', async () => {
    expect(labels(await complete('[[Nota B#'))).toEqual(['Limites', 'Derivadas'])
    expect(labels(await complete('[[Nota B#der'))).toEqual(['Derivadas'])
    expect(await complete('[[Nada#')).toBeNull()
  })

  it('depois de | é o apelido: nada a sugerir', async () => {
    expect(await complete('[[Nota B|meu ap')).toBeNull()
  })
})

describe('@ pessoas', () => {
  it('busca na Komi e só dispara no começo de uma palavra', async () => {
    expect(labels(await complete('falei com @bi'))).toEqual(['@Bia Almeida'])
    expect(await complete('contato@bi')).toBeNull()
  })

  it('uma falha de rede deixa o menu vazio, sem estourar', async () => {
    const quebrado: CompletionData = { ...DATA, people: async () => { throw new Error('rede') } }
    expect(await complete('@bi', quebrado)).toBeNull()
  })
})

describe('/ em dois níveis', () => {
  it('só a barra mostra comandos, o modelo e os agentes', async () => {
    const l = labels(await complete('/'))
    expect(l).toContain('Título 1')
    expect(l).toContain('Modelo…')
    expect(l).toContain('/akane')
    expect(l).toContain('/kaguya')
  })

  it('/akane escolhe o agente; /akane Past busca nele', async () => {
    expect(labels(await complete('/aka'))).toContain('/akane')
    const r = await complete('/akane Past')
    expect(labels(r)).toEqual(['Past Lives'])
    expect(r?.from).toBe(0)
  })

  it('alias do agente funciona (/k)', async () => {
    const data: CompletionData = { ...DATA, refs: async (a, q) => (a === 'kaguya' && q ? [{ agent: 'kaguya', type: 'task', id: '5', label: 'Pagar luz' }] : []) }
    expect(labels(await complete('/k luz', data))).toEqual(['Pagar luz'])
  })

  it('/modelo lista os modelos; sem a fonte de modelos o comando some', async () => {
    expect(labels(await complete('/modelo '))).toEqual(['Reunião'])
    const semModelos: CompletionData = { ...DATA, templates: undefined }
    expect(labels(await complete('/', semModelos))).not.toContain('Modelo…')
  })

  it('URL e data não disparam o menu', async () => {
    expect(await complete('https://site.com/akane')).toBeNull()
    expect(await complete('em 12/10')).toBeNull()
  })
})
