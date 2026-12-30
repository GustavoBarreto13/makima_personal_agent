// @vitest-environment jsdom
// Estatísticas e grafo do Caderno (spec 080, fechamento): estados da tela e o que o clique em uma nota faz.

import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { mockLayoutApis, mockMatchMedia } from '../../../design/test-utils'
import { DEFAULT_PREFS, KurisuContext, type KurisuCtx } from '../context'

const api = vi.hoisted(() => ({ stats: vi.fn(), graph: vi.fn() }))
vi.mock('../kurisuApi', () => ({ kurisuApi: api }))

import Graph from './Graph'
import { Stats } from './Stats'

beforeAll(() => { mockMatchMedia(false); mockLayoutApis() })
afterEach(() => { cleanup(); localStorage.clear(); api.stats.mockReset(); api.graph.mockReset() })

function ctx(over: Partial<KurisuCtx> = {}): KurisuCtx {
  return { rev: 0, listRev: 0, today: '2026-12-05', prefs: DEFAULT_PREFS, route: { view: 'graph', filter: { kind: 'all' } }, goto: vi.fn(), openNote: vi.fn(), ...over } as unknown as KurisuCtx
}
const wrap = (c: KurisuCtx, ui: React.ReactElement) => render(<KurisuContext.Provider value={c}>{ui}</KurisuContext.Provider>)

const node = (id: string, degree = 1, center = false) => ({ id, title: id.toUpperCase(), folder: 'Estudo', degree, center })

describe('Grafo', () => {
  it('sem nenhuma ligação, explica como criar', async () => {
    api.graph.mockResolvedValue({ status: 'ok', scope: 'global', nodes: [], edges: [], truncated: false })
    wrap(ctx(), <Graph />)
    expect(await screen.findByText('Nenhuma nota ligada ainda')).toBeTruthy()
  })

  it('desenha as notas, abre a nota escolhida e permite ver em volta dela', async () => {
    api.graph.mockResolvedValue({ status: 'ok', scope: 'global', nodes: [node('a', 2), node('b'), node('c')], edges: [{ source: 'a', target: 'b' }, { source: 'a', target: 'c' }], truncated: false })
    const c = ctx()
    const user = userEvent.setup()
    wrap(c, <Graph />)
    await user.click(await screen.findByRole('button', { name: /^A, 2 ligações/ }))
    await user.click(screen.getByRole('button', { name: 'Abrir nota' }))
    expect(c.openNote).toHaveBeenCalledWith('a')
    await user.click(screen.getByRole('button', { name: 'Ver em volta' }))
    expect(c.goto).toHaveBeenCalledWith({ view: 'graph', filter: { kind: 'all' }, graphFrom: 'a' })
  })

  it('no grafo local pede só a nota e os saltos, e avisa quando o recorte foi cortado', async () => {
    api.graph.mockResolvedValue({ status: 'ok', scope: 'local', nodes: [node('a', 1, true), node('b')], edges: [{ source: 'a', target: 'b' }], truncated: true })
    wrap(ctx({ route: { view: 'graph', filter: { kind: 'all' }, graphFrom: 'a' } }), <Graph />)
    expect(await screen.findByText(/Mostrando só as 2 notas mais ligadas/)).toBeTruthy()
    expect(api.graph).toHaveBeenCalledWith('a', 1, 'all', 'all', undefined, undefined)
    expect(screen.getByText('Em volta de “A”')).toBeTruthy()
  })

  it('explora uma tag, encontra notas relacionadas e alterna os modos', async () => {
    const topic = { ...node('tag:ia', 2), title: '#ia', kind: 'tag', folder: '' }
    api.graph.mockResolvedValue({ status: 'ok', scope: 'global', nodes: [node('a'), node('b'), topic],
      edges: ['a', 'b'].map(source => ({ source, target: topic.id, kind: 'tag' })), truncated: false })
    const c = ctx()
    const user = userEvent.setup()
    wrap(c, <Graph />)
    await user.click(await screen.findByRole('button', { name: /^A, 1 ligação/ }))
    expect(screen.getByText('Notas com tags em comum')).toBeTruthy()
    await user.click(screen.getByRole('button', { name: /^#ia, 2 ligações/ }))
    await user.click(screen.getByRole('button', { name: 'Explorar constelação' }))
    expect(c.goto).toHaveBeenCalledWith({ view: 'graph', filter: { kind: 'all' }, graphTag: 'ia' })
    await user.click(screen.getByRole('button', { name: 'Ver notas da tag' }))
    expect(c.goto).toHaveBeenCalledWith({ view: 'notes', filter: { kind: 'tag', path: 'ia' } })
    await user.type(screen.getByLabelText('Buscar no mapa'), 'B{Enter}')
    expect(screen.getByRole('button', { name: /^B, 1 ligação/ }).getAttribute('aria-pressed')).toBe('true')
    await user.click(screen.getByRole('button', { name: 'Notas' }))
    expect(api.graph).toHaveBeenLastCalledWith(undefined, 1, 'all', 'notes', undefined, undefined)
  })

  it('salva os ajustes, filtra por tag e sai da tela cheia com Escape', async () => {
    const topic = { ...node('tag:ia', 1), title: '#ia', kind: 'tag', folder: '' }
    api.graph.mockResolvedValue({ nodes: [node('a'), node('b'), topic], edges: [
      { source: 'a', target: topic.id, kind: 'tag' }, { source: 'a', target: 'b', kind: 'link' },
    ] })
    const user = userEvent.setup()
    wrap(ctx(), <Graph />)
    await user.click(await screen.findByRole('button', { name: 'Filtros' }))
    await user.click(screen.getByRole('button', { name: 'Aparência do mapa' }))
    fireEvent.change(screen.getByRole('slider', { name: 'Brilho' }), { target: { value: '55' } })
    await user.click(screen.getByRole('radio', { name: '#ia' }))
    expect(screen.queryByRole('button', { name: /^B, 1 ligação/ })).toBeNull()
    // Sair e voltar: o painel, o filtro e o ajuste continuam como estavam.
    cleanup()
    wrap(ctx(), <Graph />)
    expect((await screen.findByRole('radio', { name: '#ia' })).getAttribute('aria-checked')).toBe('true')
    await user.click(screen.getByRole('button', { name: 'Aparência do mapa' }))
    expect((screen.getByRole('slider', { name: 'Brilho' }) as HTMLInputElement).value).toBe('55')
    await user.click(screen.getByText('Restaurar padrão'))
    expect(await screen.findByRole('button', { name: /^B, 1 ligação/ })).toBeTruthy()
    await user.click(screen.getByText('Tela cheia'))
    await user.keyboard('{Escape}')
    expect(screen.getByText('Tela cheia')).toBeTruthy()
  })

  it('consulta a pasta da árvore mesmo ausente do grafo global e desenha notas isoladas', async () => {
    const tree = { folders: [{ name: '40 Videos', path: '40 Videos', count: 109, children: [] }], tags: [],
      counts: { root: 0, all: 550, trash: 0, untagged: 0 } }
    api.graph.mockResolvedValueOnce({ nodes: [], edges: [] }).mockResolvedValue({
      nodes: [{ ...node('vídeo', 0), folder: '40 Videos/Aulas' }], edges: [],
    })
    const user = userEvent.setup()
    wrap(ctx({ tree }), <Graph />)
    await user.click(await screen.findByRole('button', { name: 'Filtros' }))
    await user.click(screen.getByRole('radio', { name: '40 Videos' }))
    expect(await screen.findByRole('button', { name: /VÍDEO, 0 ligações/ })).toBeTruthy()
    expect(api.graph).toHaveBeenLastCalledWith(undefined, 1, 'all', 'all', undefined, '40 Videos')
    await user.click(screen.getByRole('button', { name: 'Limpar' }))
  })

  it('erro de rede mostra "tentar de novo"', async () => {
    api.graph.mockRejectedValue(new Error('x'))
    wrap(ctx(), <Graph />)
    expect(await screen.findByRole('button', { name: /tentar/i })).toBeTruthy()
  })
})

describe('Estatísticas', () => {
  it('resume o ano em notas, palavras e órfãs', async () => {
    api.stats.mockResolvedValue({
      period: { year: 2026, month: null, label: '2026' }, previous: null, first_year: 2026, daily: [], monthly: Array.from({ length: 12 }, (_, i) => ({ month: i + 1, value: 0 })),
      monthlyUnit: 'notas', distribution: [], rankings: {}, records: [], moments: [],
      kpis: [
        { key: 'notes_created', label: 'Notas escritas', value: 12, prev: null, decimals: 0 },
        { key: 'words', label: 'Palavras escritas', value: 3400, prev: null, decimals: 0 },
        { key: 'notes_total', label: 'Notas no Caderno', value: 40, prev: null, decimals: 0 },
        { key: 'orphans', label: 'Notas órfãs', value: 5, prev: null, decimals: 0 },
      ],
    })
    wrap(ctx({ route: { view: 'stats', filter: { kind: 'all' } } }), <Stats />)
    expect(await screen.findByText('12 notas escritas')).toBeTruthy()
    expect(screen.getByText('5 notas órfãs')).toBeTruthy()
    expect(api.stats).toHaveBeenCalledWith(2026, 'all')
  })
})
