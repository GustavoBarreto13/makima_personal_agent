// @vitest-environment jsdom
// Faixa do item e editor de seção (spec 080, fatia 3), com a API da Kurisu simulada.

import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { mockLayoutApis, mockMatchMedia } from '../../../design/test-utils'
import type { Note } from '../types'

const api = vi.hoisted(() => ({
  entity: vi.fn(), linkEntity: vi.fn(), itemMentions: vi.fn(),
  itemText: vi.fn(), putSection: vi.fn(), people: vi.fn(), refProviders: vi.fn(), refSearch: vi.fn(),
}))
vi.mock('../kurisuApi', () => ({ kurisuApi: api }))

import { EntityBar, entityHref } from './EntityBar'
import { ItemMentions } from './ItemMentions'
import { LinkEntityDialog } from './LinkEntityDialog'
import { SectionEditor } from './SectionEditor'

beforeAll(() => { mockMatchMedia(false); mockLayoutApis() })
afterEach(() => { cleanup(); Object.values(api).forEach((m) => m.mockReset()) })

const note = (frontmatter: Record<string, unknown>) => ({ id: 'n1', frontmatter } as unknown as Note)

describe('EntityBar', () => {
  it('nota comum não mostra faixa e nem consulta o servidor', () => {
    render(<MemoryRouter><EntityBar note={note({})} reloadKey={0} onOpenHref={() => undefined} /></MemoryRouter>)
    expect(api.entity).not.toHaveBeenCalled()
    expect(screen.queryByText('Livro')).toBeNull()
  })

  it('nota de livro mostra o item, abre a página dele e avisa da falha de sincronização', async () => {
    api.entity.mockResolvedValue({ status: 'ok', entity: {
      agent: 'frieren', type: 'book', id: 'b1', title: 'Duna', exists: true,
      last_sync: { direction: 'note_to_agent', ok: false, message: 'agente fora do ar', at: '2026-12-02T10:00:00Z' },
    } })
    const open = vi.fn()
    const user = userEvent.setup()
    render(<MemoryRouter><EntityBar note={note({ agente: 'frieren' })} reloadKey={0} onOpenHref={open} /></MemoryRouter>)
    expect(await screen.findByText('Duna')).toBeTruthy()
    expect(screen.getByText(/não foi possível atualizar a Frieren: agente fora do ar/)).toBeTruthy()
    await user.click(screen.getByRole('button', { name: 'Abrir o livro' }))
    expect(open).toHaveBeenCalledWith('/frieren/livro/b1')
  })

  it('item que sumiu do agente: a nota fica e não há botão de abrir', async () => {
    api.entity.mockResolvedValue({ status: 'ok', entity: { agent: 'frieren', type: 'book', id: 'b1', title: null, exists: false, last_sync: null } })
    render(<MemoryRouter><EntityBar note={note({ agente: 'frieren' })} reloadKey={0} onOpenHref={() => undefined} /></MemoryRouter>)
    expect(await screen.findByText(/não existe mais na Frieren/)).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Abrir o livro' })).toBeNull()
  })

  it('links por agente', () => {
    expect(entityHref({ agent: 'komi', type: 'person', id: '7' })).toBe('/komi/pessoa/7')
    expect(entityHref({ agent: 'akane', type: 'movie', id: '3' })).toBe('/akane/filme/3')
  })
})

describe('SectionEditor', () => {
  it('carrega o texto da seção e avisa qual é a nota', async () => {
    api.itemText.mockResolvedValue({ status: 'ok', note_id: 'n9', text: 'Gostei muito.', hash: 'h' })
    const onNote = vi.fn()
    render(<MemoryRouter><SectionEditor agent="frieren" type="book" id="b1" section="resenha" label="Resenha" onNote={onNote} /></MemoryRouter>)
    expect(await screen.findByText('Gostei muito.')).toBeTruthy()
    expect(api.itemText).toHaveBeenCalledWith('frieren', 'book', 'b1', 'resenha', undefined)
    await waitFor(() => expect(onNote).toHaveBeenCalledWith('n9'))
    expect(screen.getByRole('status').textContent).toBe('Salvo no Caderno')
  })

  it('falha ao carregar mostra erro com "Tentar de novo"', async () => {
    api.itemText.mockRejectedValueOnce(new Error('x')).mockResolvedValue({ status: 'ok', note_id: null, text: '', hash: 'h' })
    const user = userEvent.setup()
    render(<MemoryRouter><SectionEditor agent="frieren" type="book" id="b1" section="resenha" label="Resenha" placeholder="O que deixou em você?" /></MemoryRouter>)
    await user.click(await screen.findByRole('button', { name: 'Tentar de novo' }))
    expect(await screen.findByText('O que deixou em você?')).toBeTruthy()
    expect(api.itemText).toHaveBeenCalledTimes(2)
  })
})

describe('ItemMentions', () => {
  it('fica oculto sem citações e lista as notas quando há', async () => {
    api.itemMentions.mockResolvedValueOnce({ status: 'ok', items: [] })
    const { unmount } = render(<MemoryRouter><ItemMentions agent="frieren" type="book" id="b1" /></MemoryRouter>)
    await waitFor(() => expect(api.itemMentions).toHaveBeenCalledWith('frieren', 'book', 'b1'))
    expect(screen.queryByText('Citado em')).toBeNull()
    unmount()

    api.itemMentions.mockResolvedValueOnce({
      status: 'ok',
      items: [{ id: 'n2', path: 'Estudos/Ficção.md', folder: 'Estudos', title: 'Ficção', preview: '', context: 'Duna', updated_at: '2026-12-06T12:00:00Z' }],
    })
    render(<MemoryRouter><ItemMentions agent="frieren" type="book" id="b1" /></MemoryRouter>)
    expect(await screen.findByText('Citado em')).toBeTruthy()
    expect(screen.getByText('Ficção')).toBeTruthy()
  })
})

describe('LinkEntityDialog', () => {
  it('busca um livro e liga a nota a ele', async () => {
    api.refSearch.mockResolvedValue({
      results: [{ agent: 'frieren', entity_type: 'book', entity_id: 'b1', label: 'Duna', sublabel: 'Frank Herbert', cover_url: null, deep_link: null, token: '' }],
    })
    const linkedNote = { id: 'n1', title: 'Duna', frontmatter: { agente: 'frieren' } } as unknown as Note
    api.linkEntity.mockResolvedValue({ status: 'ok', note: linkedNote, entity: { agent: 'frieren', type: 'book', id: 'b1', title: 'Duna', exists: true, last_sync: null } })
    const onLinked = vi.fn()
    const onClose = vi.fn()
    const user = userEvent.setup()
    render(<MemoryRouter><LinkEntityDialog note={{ id: 'n1', title: 'Duna' } as unknown as Note} onLinked={onLinked} onClose={onClose} /></MemoryRouter>)
    await user.click(await screen.findByRole('button', { name: /Duna/ }))
    await waitFor(() => expect(api.linkEntity).toHaveBeenCalledWith('n1', { agent: 'frieren', entity_type: 'book', entity_id: 'b1' }))
    expect(onLinked).toHaveBeenCalledWith(linkedNote, expect.stringContaining('Duna'), undefined)
    expect(onClose).toHaveBeenCalled()
  })
})
