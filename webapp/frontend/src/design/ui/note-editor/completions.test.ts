// @vitest-environment jsdom
import { CompletionContext, type CompletionResult } from '@codemirror/autocomplete'
import { EditorState } from '@codemirror/state'
import { EditorView } from '@codemirror/view'
import { afterEach, describe, expect, it } from 'vitest'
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

describe('/ blocos', () => {
  const sectionOf = (r: CompletionResult | null, label: string) => {
    const o = r?.options.find((x) => (x.displayLabel ?? x.label) === label)
    const sec = o?.section
    return typeof sec === 'string' ? sec : sec?.name
  }

  it('a barra mostra o grupo Blocos primeiro, depois Inserir e os agentes', async () => {
    const r = await complete('/')
    const l = labels(r)
    expect(l.slice(0, 3)).toEqual(['Título 1', 'Título 2', 'Título 3'])
    for (const b of ['Lista', 'Lista numerada', 'Tarefa', 'Citação', 'Destaque', 'Tabela', 'Divisor', 'Bloco de código']) expect(l).toContain(b)
    expect(sectionOf(r, 'Tabela')).toBe('Blocos')
    expect(sectionOf(r, 'Data de hoje')).toBe('Inserir')
    expect(sectionOf(r, '/akane')).toBe('Itens dos agentes')
  })

  it('filtra pelo que se digita, sem acento (/tab → Tabela, /cit → Citação)', async () => {
    expect(labels(await complete('/tab'))[0]).toBe('Tabela')
    expect(labels(await complete('/cit'))[0]).toBe('Citação')
  })

  let view: EditorView | null = null
  afterEach(() => { view?.destroy(); view = null })
  /** Escolhe o bloco `label` com o texto `doc` (o cursor no fim) e devolve o texto e o cursor. */
  async function choose(doc: string, label: string) {
    const r = await complete(doc)
    const opt = r?.options.find((x) => (x.displayLabel ?? x.label) === label)
    if (!r || !opt || typeof opt.apply !== 'function') throw new Error(`sem ${label}`)
    view = new EditorView({ state: EditorState.create({ doc, selection: { anchor: doc.length } }), parent: document.body })
    opt.apply(view, opt, r.from, doc.length)
    return { text: view.state.doc.toString(), cursor: view.state.selection.main.head }
  }

  it('linha vazia vira o bloco, com o cursor onde se escreve', async () => {
    expect(await choose('/titulo2', 'Título 2')).toEqual({ text: '## ', cursor: 3 })
    const code = await choose('/codigo', 'Bloco de código')
    expect(code.text).toBe('```\n\n```')
    expect(code.cursor).toBe(4)
  })

  it('linha com texto: título/lista/citação transformam a linha (trocando o marcador antigo)', async () => {
    expect((await choose('Meu plano /titulo1', 'Título 1')).text).toBe('# Meu plano')
    expect((await choose('- comprar pão /tarefas', 'Tarefa')).text).toBe('- [ ] comprar pão')
    expect((await choose('## ideia solta /cit', 'Citação')).text).toBe('> ideia solta')
  })

  it('linha com texto: tabela e divisor entram na linha de baixo; a data entra no lugar da barra', async () => {
    const t = await choose('Resumo /tabela', 'Tabela')
    expect(t.text.startsWith('Resumo\n| Coluna 1 | Coluna 2 |')).toBe(true)
    expect(t.text.slice(t.cursor - 'Coluna 1'.length, t.cursor)).toBe('Coluna 1')
    expect((await choose('Fim /separador', 'Divisor')).text).toBe('Fim\n---\n')
    expect((await choose('hoje é /hoje', 'Data de hoje')).text.startsWith('hoje é ')).toBe(true)
  })
})
