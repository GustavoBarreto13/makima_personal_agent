// @vitest-environment jsdom
// O Caderno de ponta a ponta no jsdom: o shell de verdade, com a API simulada (spec 080, T039).
// Cobre os 4 estados do Início, o filtro por pasta e por tag (rota por hash) e criar nota (com falha de rede).
// Conflito de gravação e fila offline moram no motor da gravação e são testados a fundo em lib/saver.test.ts.

import { ShellRouter } from '../../design/test-router'
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { mockLayoutApis, mockMatchMedia, setMockWidth } from '../../design/test-utils'
import { __resetToasts } from '../../design/headless/toast'
import type { ExplorerTree, HomePayload, NoteSummary } from './types'

const api = vi.hoisted(() => ({
  home: vi.fn(), explorerTree: vi.fn(), move: vi.fn(), pin: vi.fn(), undo: vi.fn(), undoList: vi.fn(), list: vi.fn(), create: vi.fn(), get: vi.fn(), syncStatus: vi.fn(), search: vi.fn(),
  daily: vi.fn(), createFolder: vi.fn(), templates: vi.fn(), today: vi.fn(),
}))
vi.mock('./kurisuApi', async () => {
  const real = await vi.importActual<typeof import('./kurisuApi')>('./kurisuApi')
  return { ...real, kurisuApi: api }
})

import { filterParams } from './kurisuApi'
import { KurisuShell } from './KurisuShell'
import './shell.testkit'

const note = (over: Partial<NoteSummary> & Pick<NoteSummary, 'id' | 'title'>): NoteSummary => ({
  path: `${over.title}.md`, folder: '', preview: 'texto da nota', tags: [], pinned: false, words: 12,
  created_at: '2026-12-01T10:00:00-03:00', updated_at: '2026-12-04T10:00:00-03:00', sync: null, ...over,
})
const NOTES: NoteSummary[] = [
  note({ id: 'n1', title: 'Cálculo — limites', folder: 'Faculdade/Cálculo', tags: ['estudo'], pinned: true }),
  note({ id: 'n2', title: 'Ideias de viagem', folder: 'Pessoal', tags: ['viagem'] }),
  note({ id: 'n3', title: 'Sem pasta' }),
]
const HOME: HomePayload = { recent: NOTES, pinned: [NOTES[0]], counts: { notes: 3, trash: 1 } }
const TREE: ExplorerTree = {
  files: NOTES.map(({ id, folder, title, pinned }) => ({ id, folder, title, pinned, path: `${folder ? `${folder}/` : ''}${title}.md` })),
  folders: [
    { name: 'Faculdade', path: 'Faculdade', count: 1, direct: 0, children: [{ name: 'Cálculo', path: 'Faculdade/Cálculo', count: 1, direct: 1, children: [] }] },
    { name: 'Pessoal', path: 'Pessoal', count: 1, direct: 1, children: [] },
  ],
  tags: [{ name: 'estudo', path: 'estudo', count: 1, children: [] }, { name: 'viagem', path: 'viagem', count: 1, children: [] }],
  counts: { all: 3, root: 1, untagged: 1, trash: 1 },
}

beforeAll(() => { mockMatchMedia(false); mockLayoutApis(); window.scrollTo = vi.fn() })

beforeEach(() => {
  Object.values(api).forEach((m) => m.mockReset())
  api.home.mockResolvedValue(HOME)
  api.explorerTree.mockResolvedValue(TREE)
  api.list.mockResolvedValue({ items: NOTES, has_more: false })
  api.search.mockResolvedValue({ items: [] })
  api.templates.mockResolvedValue({ items: [] })
  api.undoList.mockResolvedValue({ status: 'ok', items: [] })
  api.today.mockResolvedValue({ status: 'ok', day: '2026-12-10', words: 0 })
  api.syncStatus.mockResolvedValue({ configured: false, enabled: false })
  api.create.mockResolvedValue({ status: 'ok', note: note({ id: 'novo', title: 'Sem título' }) })
  api.get.mockRejectedValue(new Error('sem editor neste teste'))
  window.location.hash = ''
})
afterEach(() => { cleanup(); __resetToasts(); localStorage.clear(); sessionStorage.clear(); setMockWidth(1200); document.documentElement.removeAttribute('data-ds-theme') })

const open = (hash = '') => {
  window.location.hash = hash
  const user = userEvent.setup()
  render(<ShellRouter base="/kurisu"><KurisuShell /></ShellRouter>)
  return user
}

describe('Início — os 4 estados', () => {
  it('carregando: mostra o esqueleto antes dos dados chegarem', async () => {
    api.home.mockReturnValue(new Promise(() => undefined))
    open()
    await waitFor(() => expect(api.home).toHaveBeenCalled())
    expect(screen.queryByText('Seu caderno começa aqui')).toBeNull()
    expect(screen.queryByText('Recentes')).toBeNull()
  })

  it('com dados: fixadas e recentes, e o total de notas', async () => {
    open()
    expect(await screen.findByRole('region', { name: 'Fixadas' })).toBeTruthy()
    expect(screen.getByRole('region', { name: 'Recentes' })).toBeTruthy()
    expect(screen.getByText(/3 notas · 1 na lixeira/)).toBeTruthy()
    expect(screen.getAllByText('Ideias de viagem').length).toBeGreaterThan(0)
  })

  it('a nota mais recente vira "Continuar de onde parou" e abre a nota; as outras ficam em Recentes', async () => {
    const user = open()
    const cont = await screen.findByRole('region', { name: 'Continuar de onde parou' })
    expect(cont.textContent).toContain('Cálculo — limites')
    expect(screen.getByRole('region', { name: 'Recentes' }).textContent).not.toContain('Cálculo — limites')
    await user.click(screen.getByRole('button', { name: /Continuar escrevendo/ }))
    await waitFor(() => expect(window.location.hash).toBe('#nota/n1'))
  })

  it('vazio: convida a escrever a primeira nota e cria ao clicar', async () => {
    api.home.mockResolvedValue({ recent: [], pinned: [], counts: { notes: 0, trash: 0 } })
    const user = open()
    await user.click(await screen.findByRole('button', { name: /Primeira nota/ }))
    await waitFor(() => expect(api.create).toHaveBeenCalledTimes(1))
  })

  it('erro: oferece tentar de novo e se recupera', async () => {
    api.home.mockRejectedValueOnce(new Error('rede'))
    const user = open()
    await user.click(await screen.findByRole('button', { name: /tentar/i }))
    expect(await screen.findByRole('region', { name: 'Recentes' })).toBeTruthy()
    expect(api.home).toHaveBeenCalledTimes(2)
  })
})

describe('Notas — pastas, tags e criação', () => {
  it('o hash da pasta revela a pasta na árvore e a deixa como destino da nota nova', async () => {
    open('#notas/pasta/Faculdade/C%C3%A1lculo')
    const row = await screen.findByRole('treeitem', { name: 'Cálculo' })
    expect(row.getAttribute('aria-selected')).toBe('true')
    expect(screen.getByRole('button', { name: 'Nova nota em Faculdade/Cálculo' })).toBeTruthy()
  })

  it('o hash da tag filtra pela tag; o das fixadas, pelas fixadas', async () => {
    open('#notas/tag/viagem')
    await waitFor(() => expect(api.list).toHaveBeenCalledWith({ kind: 'tag', path: 'viagem' }, 300, 'all'))
    cleanup()
    api.list.mockClear()
    open('#notas/fixadas')
    await waitFor(() => expect(api.list).toHaveBeenCalledWith({ kind: 'pinned' }, 300, 'all'))
  })

  it('"Nova nota" cria na pasta aberta e abre a nota criada', async () => {
    const user = open('#notas/pasta/Pessoal')
    await user.click(await screen.findByRole('button', { name: 'Nova nota em Pessoal' }))
    await waitFor(() => expect(api.create).toHaveBeenCalledWith(expect.objectContaining({ folder: 'Pessoal' })))
    await waitFor(() => expect(window.location.hash).toBe('#nota/novo'))
  })

  it('o hash #notas/raiz e o item Raiz do menu Kurisu filtram só notas fora de pastas e criam na raiz', async () => {
    expect(filterParams({ kind: 'root' })).toEqual({ root: true })
    const user = open('#notas')
    await user.click(await screen.findByRole('button', { name: /^Kurisu/ }))
    await user.click(await screen.findByRole('button', { name: /Raiz/ }))
    await waitFor(() => expect(api.list).toHaveBeenCalledWith({ kind: 'root' }, 300, 'all'))
    expect(window.location.hash).toBe('#notas/raiz')
    expect(await screen.findByText(/Raiz · \d+ notas?/)).toBeTruthy()
    await user.click(screen.getAllByRole('button', { name: /Nova nota/ })[0])
    await waitFor(() => expect(api.create).toHaveBeenCalledWith(expect.objectContaining({ folder: '' })))
  })

  it('no espaço Trabalho, Raiz some da barra e o filtro volta para todas as notas', async () => {
    const user = open('#notas/raiz')
    await waitFor(() => expect(api.list).toHaveBeenCalledWith({ kind: 'root' }, 300, 'all'))
    await user.click(await screen.findByRole('button', { name: /^Kurisu/ })) // o espaço mora no menu Kurisu
    await user.click(screen.getByRole('button', { name: 'Trabalho' }))
    await waitFor(() => expect(api.list).toHaveBeenCalledWith({ kind: 'all' }, 300, 'work'))
    expect(screen.queryByRole('button', { name: /^Raiz/ })).toBeNull()
  })

  it('falha ao criar não perde o lugar: avisa e continua na lista', async () => {
    api.create.mockRejectedValue(new Error('Sem conexão com o servidor.'))
    const user = open('#notas')
    await screen.findByRole('tree', { name: 'Arquivos' })
    await user.click(screen.getAllByRole('button', { name: /Nova nota/ })[0])
    expect(await screen.findByText('Sem conexão com o servidor.')).toBeTruthy()
    expect(window.location.hash).toBe('#notas')
  })
})

describe('Lista de notas — só títulos', () => {
  it('o botão alterna para só títulos (sem prévia) e volta; a escolha fica guardada', async () => {
    const user = open('#notas')
    await user.click(await screen.findByRole('tab', { name: 'Busca' }))
    const list = await screen.findByRole('region', { name: 'Notas' })
    await screen.findAllByText('texto da nota')
    await user.click(screen.getByRole('button', { name: 'Mostrar só os títulos' }))
    expect(list.getAttribute('data-view')).toBe('titles')
    expect(screen.queryByText('texto da nota')).toBeNull()
    expect(screen.getByRole('option', { name: /Ideias de viagem/ })).toBeTruthy()
    expect(Object.keys(localStorage).some((key) => localStorage.getItem(key)?.includes('"listView":"titles"'))).toBe(true)
    await user.click(screen.getByRole('button', { name: 'Mostrar a prévia das notas' }))
    expect(list.getAttribute('data-view')).toBe('preview')
    expect((await screen.findAllByText('texto da nota')).length).toBeGreaterThan(0)
  })

  it('na busca, mesmo em só títulos, o trecho encontrado aparece', async () => {
    api.search.mockResolvedValue({ items: [{ note: NOTES[1], snippet: 'praia em janeiro' }] })
    const user = open('#notas')
    await user.click(await screen.findByRole('tab', { name: 'Busca' }))
    await user.click(await screen.findByRole('button', { name: 'Mostrar só os títulos' }))
    await user.type(screen.getByRole('textbox', { name: 'Buscar nas notas' }), 'praia')
    expect(await screen.findByText('praia em janeiro')).toBeTruthy()
  })
})

describe('Espaço Trabalho/Pessoal', () => {
  it('escolher Trabalho recarrega o Início, a árvore e a lista com o espaço', async () => {
    const user = open('#notas')
    await user.click(await screen.findByRole('tab', { name: 'Busca' }))
    await waitFor(() => expect(api.list).toHaveBeenCalledWith({ kind: 'all' }, 300, 'all'))
    await user.click(await screen.findByRole('button', { name: /^Kurisu/ })) // o espaço mora no menu Kurisu
    await user.click(screen.getByRole('button', { name: 'Trabalho' }))
    await waitFor(() => expect(api.list).toHaveBeenCalledWith({ kind: 'all' }, 300, 'work'))
    expect(api.explorerTree).toHaveBeenLastCalledWith('work')
    expect(screen.getByRole('button', { name: 'Trabalho' }).getAttribute('aria-pressed')).toBe('true')
  })

  it('a escolha fica lembrada', async () => {
    const user = open('#notas')
    await user.click(await screen.findByRole('button', { name: /^Kurisu/ })) // o espaço mora no menu Kurisu
    await user.click(await screen.findByRole('button', { name: 'Pessoal' }))
    cleanup()
    api.list.mockClear()
    open('#notas')
    await waitFor(() => expect(api.explorerTree).toHaveBeenLastCalledWith('personal'))
  })
})

describe('Modo zen', () => {
  it('Ctrl+\\ numa nota esconde o menu e o topo do app; Esc volta', async () => {
    const user = open('#nota/n1')
    // Sem editor neste teste (a leitura falha): o "tentar de novo" serve de ponto de foco dentro da tela de notas.
    const retry = await screen.findByRole('button', { name: /tentar de novo/i })
    retry.focus()
    const app = document.querySelector('.ds-app') as HTMLElement
    expect(app.hasAttribute('data-ds-immersive')).toBe(false)
    await user.keyboard('{Control>}\\{/Control}')
    expect(app.getAttribute('data-ds-immersive')).toBe('true')
    expect(document.querySelector('.kr-notes')!.getAttribute('data-focus')).toBe('true')
    await user.keyboard('{Escape}')
    expect(app.hasAttribute('data-ds-immersive')).toBe(false)
    expect(document.querySelector('.kr-notes')!.getAttribute('data-focus')).toBe('false')
  })

  it('sem nota aberta o zen não liga (não há folha para ficar sozinha)', async () => {
    const user = open('#notas')
    await screen.findByRole('button', { name: 'Abrir nota' })
    screen.getByRole('button', { name: 'Abrir nota' }).focus()
    await user.keyboard('{Control>}\\{/Control}')
    expect(document.querySelector('.ds-app')!.hasAttribute('data-ds-immersive')).toBe(false)
  })
})

describe('Flashcards no shell do Caderno', () => {
  it('abre a lista e volta às notas', async () => {
    const { cardsApi } = await import('./cards/api/cardsApi')
    const decks = vi.spyOn(cardsApi, 'decks').mockResolvedValue({ decks: [] })
    const recovery = vi.spyOn(cardsApi, 'recovery').mockResolvedValue({ has_backlog: false, options: [] })
    try {
      const user = open('#notas')
      const explorer = await screen.findByRole('complementary', { name: 'Explorador do Caderno' })
      const cards = within(explorer).getByRole('button', { name: 'Flashcards' })
      await user.click(cards)
      await screen.findByText('Seu primeiro baralho', {}, { timeout: 5000 })
      expect(window.location.hash).toBe('#cards')
      expect(cards.getAttribute('aria-current')).toBe('page')
      await user.click(screen.getByRole('button', { name: /^Kurisu/ }))
      await user.click(await screen.findByRole('button', { name: /Todas as notas/ }))
      await waitFor(() => expect(window.location.hash).toBe('#notas'))
    } finally { decks.mockRestore(); recovery.mockRestore() }
  })
  it.each([['leve', 'low_energy', undefined], ['revisar', 'normal', undefined], ['revisar/42', 'normal', 42]])(
    'carrega /kurisu/cards/%s', async (path, mode, id) => {
      const { cardsApi } = await import('./cards/api/cardsApi')
      const queue = vi.spyOn(cardsApi, 'queue').mockRejectedValue(new Error())
      try {
        open('#cards/' + path)
        await waitFor(() => expect(queue).toHaveBeenCalledWith(mode, id, 10), { timeout: 5000 })
      } finally { queue.mockRestore() }
    })
})

describe('Explorador de arquivos (spec 090)', () => {
  const tree = () => screen.findByRole('tree', { name: 'Arquivos' })
  const keys = () => [...document.querySelectorAll('#kr-x-files [role="treeitem"]')].map((e) => e.id.replace('kr-x-', ''))

  it('pastas e arquivos numa árvore só; a nota fixada também aparece em Favoritos', async () => {
    const user = open('#notas')
    await tree()
    expect(keys()).toEqual(['favorites', 'fav:n1', 'folder:Faculdade', 'folder:Pessoal', 'file:n3'])
    await user.click(screen.getByRole('treeitem', { name: /^Pessoal/ }))
    expect(keys()).toContain('file:n2')
    await user.click(screen.getByRole('treeitem', { name: /Ideias de viagem/ }))
    await waitFor(() => expect(window.location.hash).toBe('#nota/n2'))
  })

  it('abrir por URL expande só as pastas acima da nota', async () => {
    open('#nota/n1')
    await waitFor(() => expect(keys()).toContain('file:n1'))
    expect(keys()).not.toContain('file:n2')
  })

  it('teclado: setas andam, direita abre, Enter abre a nota; N dentro da árvore não cria nota', async () => {
    const user = open('#notas')
    ;(await tree()).focus()
    await user.keyboard('{Home}{ArrowDown}{ArrowDown}{ArrowDown}{ArrowRight}{ArrowDown}')
    expect((await tree()).getAttribute('aria-activedescendant')).toBe('kr-x-file:n2')
    await user.keyboard('n')
    expect(api.create).not.toHaveBeenCalled()
    await user.keyboard('{End}{Enter}')
    await waitFor(() => expect(window.location.hash).toBe('#nota/n3'))
  })

  it('10.000 arquivos abertos: só as linhas à vista existem na página', async () => {
    const files = Array.from({ length: 10_000 }, (_, i) => ({ id: `x${i}`, folder: 'Pessoal', path: `Pessoal/Nota ${i}.md`, title: `Nota ${i}`, pinned: false }))
    api.explorerTree.mockResolvedValue({ ...TREE, files, counts: { ...TREE.counts, all: 10_000 } })
    open('#notas/pasta/Pessoal')
    await screen.findByText('10.000 notas')
    await waitFor(() => expect(keys()).toContain('file:x0'))
    expect(keys().length).toBeLessThan(80)
  })

  it('fixar pelo menu oferece Desfazer, que usa o registro do servidor', async () => {
    api.pin.mockResolvedValue({ status: 'ok', note: NOTES[2], undo_id: 7 })
    api.undo.mockResolvedValue({ status: 'ok', message: 'Desfeito', duplicate: false, redo_ids: [8], notes: [], adjusted: [], skipped: 0 })
    const user = open('#notas')
    await tree()
    await user.click(screen.getByRole('button', { name: 'Ações de Sem pasta' }))
    await user.click(await screen.findByRole('menuitem', { name: 'Fixar nos Favoritos' }))
    await waitFor(() => expect(api.pin).toHaveBeenCalledWith('n3', true))
    await user.click(await screen.findByRole('button', { name: /Desfazer/ }))
    await waitFor(() => expect(api.undo).toHaveBeenCalledWith([7]))
  })

  it('falha ao recarregar mantém a última árvore e oferece tentar de novo', async () => {
    api.pin.mockResolvedValue({ status: 'ok', note: NOTES[2], undo_id: null })
    const user = open('#notas')
    await tree()
    api.explorerTree.mockRejectedValue(new Error('rede'))
    await user.click(screen.getByRole('button', { name: 'Ações de Sem pasta' }))
    await user.click(await screen.findByRole('menuitem', { name: 'Fixar nos Favoritos' }))
    expect(await screen.findByText(/mostrando a última lista/)).toBeTruthy()
    expect(keys()).toContain('file:n3')
  })

  it('servidor antigo, sem a lista de arquivos: continua a navegação de antes', async () => {
    api.explorerTree.mockResolvedValue({ ...TREE, files: undefined })
    open('#notas')
    expect(await screen.findByRole('region', { name: 'Notas' })).toBeTruthy()
    expect(screen.queryByRole('tree')).toBeNull()
    expect(screen.getByRole('button', { name: 'Nova pasta' })).toBeTruthy()
  })
})
