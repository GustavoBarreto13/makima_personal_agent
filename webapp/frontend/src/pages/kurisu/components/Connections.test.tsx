// @vitest-environment jsdom
// Painel Conexões: os quatro estados do padrão (carregando, erro, vazio, dados) e o "Linkar" das menções.

import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { __resetToasts } from '../../../design/headless/toast'
import { mockLayoutApis, mockMatchMedia } from '../../../design/test-utils'
import type { Note } from '../types'

const api = vi.hoisted(() => ({ backlinks: vi.fn(), unlinked: vi.fn(), linkMention: vi.fn(), resolve: vi.fn(), graph: vi.fn(), entity: vi.fn() }))
vi.mock('../kurisuApi', () => ({ kurisuApi: api }))

import { KurisuContext, type KurisuCtx } from '../context'
import { indexExplorer } from '../lib/explorer'
import { Connections } from './Connections'

const NOTE = {
  id: 'n1', path: 'Cálculo.md', folder: '', title: 'Cálculo', preview: '', tags: [], pinned: false, words: 3, created_at: null, updated_at: '2026-12-04T10:00:00Z',
  body_md: '# Cálculo', content_hash: 'h', frontmatter: {}, outline: [], follow_title: true, people: [], refs: [],
} as Note

const brief = (id: string, title: string) => ({ id, title, path: `${title}.md`, folder: 'Faculdade', updated_at: '2026-12-04T10:00:00Z' })

beforeAll(() => { mockMatchMedia(false); mockLayoutApis() })
afterEach(() => { cleanup(); __resetToasts(); vi.clearAllMocks() })

const ctx = { explorer: indexExplorer([], []), prefs: { space: 'all' }, saver: { status: () => 'saved' }, restructure: (op: () => Promise<unknown>) => op() } as unknown as KurisuCtx
const renderIt = (note: Note = NOTE, over: Partial<KurisuCtx> = {}) => render(<KurisuContext.Provider value={{ ...ctx, ...over }}>
  <Connections note={note} markdown={note.body_md} reloadKey={0} onOpenNote={vi.fn()} onOpenTarget={vi.fn()} onOpenHref={vi.fn()} onGraph={vi.fn()} />
</KurisuContext.Provider>)

describe('Connections', () => {
  it('carregando: mostra o esqueleto', () => {
    api.backlinks.mockReturnValue(new Promise(() => {}))
    api.unlinked.mockReturnValue(new Promise(() => {}))
    renderIt()
    expect(screen.getByRole('status', { name: /carregando conexões/i })).toBeTruthy()
  })

  it('erro: avisa que o texto está salvo e oferece tentar de novo', async () => {
    api.backlinks.mockRejectedValue(new Error('falhou'))
    api.unlinked.mockResolvedValue({ items: [] })
    renderIt()
    expect(await screen.findByText(/não carregou as conexões/i)).toBeTruthy()
    expect(screen.getByRole('button', { name: /tentar de novo/i })).toBeTruthy()
  })

  it('vazio: ensina como criar uma conexão', async () => {
    api.backlinks.mockResolvedValue({ items: [] })
    api.unlinked.mockResolvedValue({ items: [] })
    renderIt()
    expect(await screen.findByText(/nenhuma conexão ainda/i)).toBeTruthy()
  })

  it('dados: backlinks com o trecho e pessoas citadas', async () => {
    api.backlinks.mockResolvedValue({ items: [{ note: brief('a', 'Física'), links: [{ kind: 'wikilink', heading: 'Limites', context: 'Veja [[Cálculo#Limites]] antes' }] }] })
    api.unlinked.mockResolvedValue({ items: [] })
    renderIt({ ...NOTE, people: [{ id: '42', name: 'Bia' }] })
    expect(await screen.findByText('Apontam para esta nota')).toBeTruthy()
    expect(screen.getByRole('button', { name: /física/i })).toBeTruthy()
    expect(screen.getByText('#Limites')).toBeTruthy()
    expect(screen.getByRole('button', { name: /bia/i })).toBeTruthy()
  })

  it('"Linkar" manda o trecho certo e o hash da nota de origem, e recarrega', async () => {
    api.backlinks.mockResolvedValue({ items: [] })
    api.unlinked.mockResolvedValue({ items: [{ note: { ...brief('c', 'Resumo'), content_hash: 'hc' }, mentions: [{ start: 10, end: 16, text: 'Cálculo', context: 'Estudei Cálculo hoje' }] }] })
    api.linkMention.mockResolvedValue({ status: 'ok', linked: 1, note: {} })
    renderIt()
    await userEvent.click(await screen.findByRole('button', { name: 'Linkar' }))
    await waitFor(() => expect(api.linkMention).toHaveBeenCalledWith('n1', { source_id: 'c', base_hash: 'hc', start: 10, end: 16 }))
    await waitFor(() => expect(api.unlinked).toHaveBeenCalledTimes(2))
  })

  it('"Linkar todas" só aparece com mais de uma menção na mesma nota', async () => {
    const m = (start: number) => ({ start, end: start + 7, text: 'Cálculo', context: 'Cálculo aqui' })
    api.backlinks.mockResolvedValue({ items: [] })
    api.unlinked.mockResolvedValue({ items: [{ note: { ...brief('c', 'Resumo'), content_hash: 'hc' }, mentions: [m(0), m(30)] }] })
    renderIt()
    await userEvent.click(await screen.findByRole('button', { name: /linkar todas/i }))
    // Só a prévia abriu: nada é linkado antes de confirmar.
    expect(api.linkMention).not.toHaveBeenCalled()
    api.linkMention.mockResolvedValue({ status: 'ok', linked: 2, note: {}, undo_id: 7 })
    await userEvent.click(screen.getByRole('button', { name: 'Linkar 2 trechos' }))
    await waitFor(() => expect(api.linkMention).toHaveBeenCalledWith('n1', { source_id: 'c', base_hash: 'hc', all: true }))
  })

  it('nota com texto preso no aparelho não é linkada', async () => {
    api.backlinks.mockResolvedValue({ items: [] })
    api.unlinked.mockResolvedValue({ items: [{ note: { ...brief('c', 'Resumo'), content_hash: 'hc' }, mentions: [{ start: 0, end: 7, text: 'Cálculo', context: 'Cálculo' }] }] })
    renderIt(NOTE, { saver: { status: () => 'error' } as unknown as KurisuCtx['saver'] })
    await userEvent.click(await screen.findByRole('button', { name: 'Linkar' }))
    await waitFor(() => expect(api.unlinked).toHaveBeenCalledTimes(2))
    expect(api.linkMention).not.toHaveBeenCalled()
  })

  it('falhou ao recarregar: a lista antiga fica só para consulta', async () => {
    api.backlinks.mockResolvedValue({ items: [] })
    api.unlinked.mockResolvedValueOnce({ items: [{ note: { ...brief('c', 'Resumo'), content_hash: 'hc' }, mentions: [{ start: 0, end: 7, text: 'Cálculo', context: 'Cálculo' }] }] }).mockRejectedValue(new Error('rede'))
    renderIt()
    await screen.findByRole('button', { name: 'Linkar' })
    window.dispatchEvent(new Event('focus'))
    expect(await screen.findByText(/só para consulta/)).toBeTruthy()
    expect((screen.getByRole('button', { name: 'Linkar' }) as HTMLButtonElement).disabled).toBe(true)
  })

  it('links de saída: resolvidos no servidor e o que ainda não existe', async () => {
    api.backlinks.mockResolvedValue({ items: [] })
    api.unlinked.mockResolvedValue({ items: [] })
    api.resolve.mockImplementation(async (t: string) => ({ note: t === 'Física' ? brief('f', 'Física') : null }))
    renderIt({ ...NOTE, body_md: '[[Física]] [[Nova]]' })
    expect(await screen.findByRole('button', { name: 'Física' })).toBeTruthy()
    expect(screen.getByText(/abrir cria a nota/i)).toBeTruthy()
  })
})
