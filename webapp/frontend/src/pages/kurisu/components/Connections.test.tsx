// @vitest-environment jsdom
// Painel Conexões: os quatro estados do padrão (carregando, erro, vazio, dados) e o "Linkar" das menções.

import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { __resetToasts } from '../../../design/headless/toast'
import { mockLayoutApis, mockMatchMedia } from '../../../design/test-utils'
import type { Note } from '../types'

const api = vi.hoisted(() => ({ backlinks: vi.fn(), unlinked: vi.fn(), linkMention: vi.fn() }))
vi.mock('../kurisuApi', () => ({ kurisuApi: api }))

import { Connections } from './Connections'

const NOTE = {
  id: 'n1', path: 'Cálculo.md', folder: '', title: 'Cálculo', preview: '', tags: [], pinned: false, words: 3, created_at: null, updated_at: '2026-12-04T10:00:00Z',
  body_md: '# Cálculo', content_hash: 'h', frontmatter: {}, outline: [], follow_title: true, people: [], refs: [],
} as Note

const brief = (id: string, title: string) => ({ id, title, path: `${title}.md`, folder: 'Faculdade', updated_at: '2026-12-04T10:00:00Z' })

beforeAll(() => { mockMatchMedia(false); mockLayoutApis() })
afterEach(() => { cleanup(); __resetToasts(); vi.clearAllMocks() })

const renderIt = (note: Note = NOTE) => render(<Connections note={note} reloadKey={0} onOpenNote={vi.fn()} onOpenHref={vi.fn()} />)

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
    expect(await screen.findByText(/citada em 1 nota/i)).toBeTruthy()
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
    expect(await screen.findByRole('button', { name: /linkar todas/i })).toBeTruthy()
  })
})
