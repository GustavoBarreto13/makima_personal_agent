// @vitest-environment jsdom
// As telas da segunda metade da Akane nova no jsdom, com a API simulada: detalhe do filme (ações, sessões, notas,
// Cofre), listas, etiquetas e estatísticas.

import { ShellRouter } from '../../design/test-router'
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { todayISO } from '../../design/core/format'
import { mockLayoutApis, mockMatchMedia, setMockWidth } from '../../design/test-utils'
import { __resetToasts } from '../../design/headless/toast'
import { ApiError } from '../../lib/api'

const api = vi.hoisted(() => ({
  home: vi.fn(), heatmap: vi.fn(), watchLocations: vi.fn(), tmdbSearch: vi.fn(), add: vi.fn(), logWatch: vi.fn(), like: vi.fn(),
  deleteDiary: vi.fn(), restoreDiary: vi.fn(), delete: vi.fn(), list: vi.fn(), watchlist: vi.fn(), diary: vi.fn(), detail: vi.fn(), updateStatus: vi.fn(),
  setNotes: vi.fn(), refreshMetadata: vi.fn(), updateCatalog: vi.fn(), lists: vi.fn(), listDetail: vi.fn(), createList: vi.fn(),
  updateList: vi.fn(), deleteList: vi.fn(), addToList: vi.fn(), removeFromList: vi.fn(), tags: vi.fn(), statsPayload: vi.fn(),
  addVault: vi.fn(), deleteVault: vi.fn(), updateDiaryEntry: vi.fn(), createWatchLocation: vi.fn(),
  undoChange: vi.fn(), undoDiaryEdit: vi.fn(), restore: vi.fn(), restoreList: vi.fn(), restoreVault: vi.fn(), deleteWatchLocation: vi.fn(),
}))
vi.mock('./akaneApi', () => ({ akaneApi: api }))
// As anotações moram na nota do filme no Caderno (spec 080, fatia 3b): a página lê e grava pela API da Kurisu.
const kurisu = vi.hoisted(() => ({ itemText: vi.fn(), putSection: vi.fn(), openItemNote: vi.fn(), itemMentions: vi.fn() }))
vi.mock('../kurisu/kurisuApi', () => ({ kurisuApi: kurisu }))
vi.mock('../komi/komiApi', () => ({ komiApi: { search: vi.fn(async () => ({ matches: [] })), create: vi.fn() } }))

import { AkaneShell } from './AkaneShell'

const MOVIE = (id: string, title: string, over: object = {}) => ({
  id, tmdb_id: 11, imdb_id: null, letterboxd_uri: null, title, year: 1997, director: ['Satoshi Kon'], genres: ['Animação', 'Mistério'], runtime: 81,
  overview: 'Uma ex-idol enfrenta a própria imagem.', poster_url: null, backdrop_url: null, poster_palette: 'noir', status: 'watched', rating: 4.5,
  rating_source: 'own', liked: false, tags: ['anime'], notes: null, last_watched_date: '2026-10-02', times_watched: 1, original_language: 'ja',
  countries: ['JP'], watchlist_added_at: null, created_at: '2026-01-01T12:00:00-03:00', ...over,
})
const DETAIL = {
  status: 'ok',
  movie: MOVIE('m1', 'Perfect Blue'),
  people: [{ id: 'p1', name: 'Satoshi Kon', role: 'Direção' }],
  vault: [{ id: 'v1', type: 'video', title: 'Análise da cena do espelho', url: 'https://www.youtube.com/watch?v=x', source: 'youtube.com' }],
  diary: [{ id: 'dd1', watched_date: '2026-10-02', rating: 5, rewatch: false, review: 'Obra-prima', tags: [], companions: [], watch_location: { id: 'l1', name: 'Cinemark', kind: 'cinema' } }],
}
const LISTS = [{ id: 'l1', name: 'Cinema japonês', description: 'Do anime ao drama', accent: null, ranked: false, count: 2, created_at: '2026-09-01T12:00:00-03:00' }]
const LIST_DETAIL = {
  status: 'ok',
  list: { id: 'l1', name: 'Cinema japonês', description: 'Do anime ao drama', accent: null, ranked: false },
  films: [
    { id: 'm1', title: 'Perfect Blue', year: 1997, poster_url: null, poster_palette: 'noir', rating: 4.5, liked: true, position: 1 },
    { id: 'm2', title: 'Paprika', year: 2006, poster_url: null, poster_palette: 'noir', rating: null, liked: false, position: 2 },
  ],
}
const STATS = (year: number) => ({
  status: 'ok', first_year: 2024, period: { year, month: null, label: String(year) }, previous: { label: String(year - 1) },
  kpis: [
    { key: 'films', label: 'Filmes', value: 12, prev: 8, decimals: 0 }, { key: 'sessions', label: 'Sessões', value: 15, prev: 9, decimals: 0 },
    { key: 'hours', label: 'Horas', value: 20, prev: 10, unit: 'h', decimals: 0 }, { key: 'avg_rating', label: 'Nota média', value: 4.1, prev: 3.9, unit: '/5', decimals: 1, absoluteDelta: true },
  ],
  daily: [], monthly: [], monthlyUnit: 'sessões', distribution: [], records: [],
  rankings: { genres: { title: 'Gêneros', items: [{ label: 'Animação', count: 5 }] } },
  moments: [{ id: 'm1', title: 'Perfect Blue', subtitle: '1997', image: null, rating: 5 }],
})

beforeAll(() => { mockMatchMedia(false); mockLayoutApis() })

beforeEach(() => {
  Object.values(api).forEach((m) => m.mockReset())
  Object.values(kurisu).forEach((m) => m.mockReset())
  kurisu.itemText.mockResolvedValue({ status: 'ok', note_id: 'n1', text: 'Rever com calma', hash: 'h1' })
  kurisu.putSection.mockResolvedValue({ status: 'ok', note_id: 'n1', text: '', hash: 'h2', warnings: [] })
  kurisu.openItemNote.mockResolvedValue({ status: 'ok', note: { id: 'n1' } })
  // "Mencionado em" (ItemMentions) consulta a Kurisu ao abrir o detalhe; sem menções o bloco some.
  kurisu.itemMentions.mockResolvedValue({ items: [] })
  api.watchLocations.mockResolvedValue({ status: 'ok', locations: [] })
  api.detail.mockResolvedValue(DETAIL)
  api.like.mockResolvedValue({ status: 'ok' })
  api.updateStatus.mockResolvedValue({ status: 'ok', previous: { before: { status: 'watched' } } })
  api.undoChange.mockResolvedValue({ status: 'ok' })
  api.undoDiaryEdit.mockResolvedValue({ status: 'ok' })
  api.restore.mockResolvedValue({ status: 'ok' })
  api.restoreList.mockResolvedValue({ status: 'ok' })
  api.setNotes.mockResolvedValue({ status: 'ok' })
  api.logWatch.mockResolvedValue({ status: 'ok', diary_id: 'd-new' })
  api.deleteDiary.mockResolvedValue({ status: 'ok' })
  api.restoreDiary.mockResolvedValue({ status: 'ok' })
  api.delete.mockResolvedValue({ status: 'ok' })
  api.addVault.mockResolvedValue({ status: 'ok', id: 'v-new' })
  api.updateDiaryEntry.mockResolvedValue({ status: 'ok' })
  api.createWatchLocation.mockImplementation(async (name: string, kind: string) => ({ status: 'ok', created: true, location: { id: 'l-new', name, kind } }))
  api.deleteVault.mockResolvedValue({ status: 'ok' })
  api.lists.mockResolvedValue({ status: 'ok', lists: LISTS })
  api.listDetail.mockResolvedValue(LIST_DETAIL)
  api.createList.mockResolvedValue({ status: 'ok', id: 'l-new' })
  api.updateList.mockResolvedValue({ status: 'ok' })
  api.deleteList.mockResolvedValue({ status: 'ok', kept: { list: {}, items: [] } })
  api.addToList.mockResolvedValue({ status: 'ok' })
  api.removeFromList.mockResolvedValue({ status: 'ok' })
  api.tags.mockResolvedValue({ status: 'ok', tags: [{ name: 'anime', count: 2, person: false }, { name: 'Ana', count: 1, person: true }] })
  api.list.mockResolvedValue({ status: 'ok', movies: [MOVIE('m1', 'Perfect Blue'), MOVIE('m3', 'Duna', { tags: ['ficção'] })] })
  api.statsPayload.mockImplementation(async (year: number) => STATS(year))
})
afterEach(() => { cleanup(); __resetToasts(); localStorage.clear(); setMockWidth(1200); document.documentElement.removeAttribute('data-ds-theme') })

const openAt = async (hash: string, ready: string | RegExp) => {
  window.location.hash = hash
  const user = userEvent.setup()
  render(<ShellRouter base="/akane"><AkaneShell /></ShellRouter>)
  await screen.findAllByText(ready)
  return user
}
const detail = () => openAt('#filme/m1', 'Uma ex-idol enfrenta a própria imagem.')

describe('detalhe do filme', () => {
  it('mostra a ficha: sinopse, direção, duração, idioma e país em português', async () => {
    await detail()
    expect(screen.getByRole('heading', { level: 2, name: 'Perfect Blue' })).toBeTruthy()
    expect(screen.getByText('1h 21min')).toBeTruthy()
    expect(screen.getByText('japonês')).toBeTruthy()
    expect(screen.getByText('Japão')).toBeTruthy()
  })

  it('"Logar sessão" abre o formulário com o filme já escolhido e salva sem recriá-lo', async () => {
    const user = await detail()
    await user.click(screen.getByRole('button', { name: 'Logar sessão' }))
    const dialog = await screen.findByRole('dialog', { name: 'Logar filme' })
    expect(within(dialog).getByText(/já no catálogo/)).toBeTruthy()
    await user.click(within(dialog).getByRole('button', { name: /Salvar/ }))
    await waitFor(() => expect(api.logWatch).toHaveBeenCalledTimes(1))
    expect(api.add).not.toHaveBeenCalled()
    expect(api.logWatch.mock.calls[0][0]).toBe('m1')
  })

  it('"Curti" liga o coração', async () => {
    const user = await detail()
    await user.click(screen.getByRole('button', { name: 'Curti' }))
    await waitFor(() => expect(api.like).toHaveBeenCalledWith('m1', true))
  })

  it('"Voltar ao Quero ver" muda a situação e o aviso desfaz', async () => {
    const user = await detail()
    await user.click(screen.getByRole('button', { name: 'Voltar ao Quero ver' }))
    await waitFor(() => expect(api.updateStatus).toHaveBeenCalledWith('m1', 'watchlist'))
    await user.click(await screen.findByRole('button', { name: /Desfazer/ }))
    await waitFor(() => expect(api.undoChange).toHaveBeenCalledWith('m1', { before: { status: 'watched' } }))
  })

  it('Sessões e Notas já aparecem na primeira página, sem clicar em aba nenhuma', async () => {
    await detail()
    expect(screen.getByRole('heading', { name: 'Sessões' })).toBeTruthy()
    expect(screen.getByText('Obra-prima')).toBeTruthy()                                   // a resenha da sessão
    expect(screen.getByRole('button', { name: /Editar sessão de/ })).toBeTruthy()
    expect(screen.getByRole('heading', { name: 'Notas' })).toBeTruthy()
    expect(await screen.findByLabelText('Anotações sobre o filme', {}, { timeout: 5000 })).toBeTruthy()   // seção da nota do Caderno
    // só sobram duas abas: a página do filme e o Cofre
    expect(screen.getAllByRole('tab').map((t) => t.textContent)).toEqual(['Visão geral', 'Cofre (1)'])
  })

  it('filme sem sessões mostra o convite a logar dentro da página, ao lado das notas', async () => {
    api.detail.mockResolvedValue({ ...DETAIL, diary: [] })
    await detail()
    expect(screen.getByText('Nenhuma sessão ainda')).toBeTruthy()
    expect(await screen.findByLabelText('Anotações sobre o filme', {}, { timeout: 5000 })).toBeTruthy()
  })

  it('as anotações são a seção Anotações da nota do filme no Caderno, e "Abrir no Caderno" abre a nota', async () => {
    const user = await detail()
    expect(await screen.findByText('Rever com calma', {}, { timeout: 5000 })).toBeTruthy()
    expect(kurisu.itemText).toHaveBeenCalledWith('akane', 'movie', 'm1', 'anotacoes', undefined)
    await user.click(screen.getByRole('button', { name: 'Abrir no Caderno' }))
    await waitFor(() => expect(kurisu.openItemNote).toHaveBeenCalledWith('akane', 'movie', 'm1'))
  })

  it('sessões: excluir pede confirmação e o Desfazer devolve a mesma sessão', async () => {
    const user = await detail()
    await user.click(screen.getByRole('button', { name: /Excluir sessão de/ }))
    await user.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Excluir' }))
    await waitFor(() => expect(api.deleteDiary).toHaveBeenCalledWith('dd1'))
    await user.click(await screen.findByRole('button', { name: /Desfazer/ }))
    await waitFor(() => expect(api.restoreDiary).toHaveBeenCalledWith('dd1'))
  })

  it('na página do filme dá para cadastrar um cinema ao editar a sessão', async () => {
    const user = await detail()
    await user.click(screen.getByRole('button', { name: /Editar sessão de/ }))
    const dialog = await screen.findByRole('dialog', { name: /Editar sessão/ })
    expect(within(dialog).getByRole('button', { name: 'Remover Cinemark' })).toBeTruthy()          // o local atual da sessão
    await user.click(within(dialog).getByRole('button', { name: 'Remover Cinemark' }))
    await user.type(within(dialog).getByLabelText('Buscar ou cadastrar local'), 'Kinoplex')
    await user.click(within(dialog).getByRole('button', { name: 'Cinema' }))
    await waitFor(() => expect(api.createWatchLocation).toHaveBeenCalledWith('Kinoplex', 'cinema'))
    await user.click(within(dialog).getByRole('button', { name: 'Salvar' }))
    await waitFor(() => expect(api.updateDiaryEntry).toHaveBeenCalledTimes(1))
    expect(api.updateDiaryEntry.mock.calls[0]).toEqual(['dd1', expect.objectContaining({ watch_location_id: 'l-new' })])
  })

  it('tirar o local da sessão manda null', async () => {
    const user = await detail()
    await user.click(screen.getByRole('button', { name: /Editar sessão de/ }))
    const dialog = await screen.findByRole('dialog', { name: /Editar sessão/ })
    await user.click(within(dialog).getByRole('button', { name: 'Remover Cinemark' }))
    await user.click(within(dialog).getByRole('button', { name: 'Salvar' }))
    await waitFor(() => expect(api.updateDiaryEntry).toHaveBeenCalledTimes(1))
    expect(api.updateDiaryEntry.mock.calls[0][1]).toMatchObject({ watch_location_id: null })
  })

  it('desfazer a edição da sessão: conexão que cai deixa tentar de novo; recusa do servidor mostra o motivo', async () => {
    const previous = { before: { session: { rating: 5 } } }
    api.updateDiaryEntry.mockResolvedValue({ status: 'ok', previous })
    api.undoDiaryEdit.mockRejectedValueOnce(new Error('sem rede')).mockRejectedValueOnce(new ApiError('A sessão mudou depois disso.', 409))
    const user = await detail()
    await user.click(screen.getByRole('button', { name: /Editar sessão de/ }))
    await user.click(within(await screen.findByRole('dialog', { name: /Editar sessão/ })).getByRole('button', { name: 'Salvar' }))
    await user.click(await screen.findByRole('button', { name: /Desfazer/ }))
    await screen.findByText('Não foi possível desfazer.')
    await user.click(screen.getByRole('button', { name: /Desfazer/ }))
    expect(await screen.findByText('A sessão mudou depois disso.')).toBeTruthy()
    expect(api.undoDiaryEdit.mock.calls).toEqual([['dd1', previous], ['dd1', previous]])
  })

  it('Cofre: título é obrigatório, link precisa ser http(s) e o item guardado vai com o domínio', async () => {
    const user = await detail()
    await user.click(screen.getByRole('tab', { name: /Cofre/ }))
    await user.click(screen.getByRole('button', { name: 'Guardar conteúdo' }))
    const dialog = await screen.findByRole('dialog', { name: 'Guardar no Cofre' })
    await user.click(within(dialog).getByRole('button', { name: 'Guardar' }))
    expect(await within(dialog).findByText('Dê um título ao conteúdo.')).toBeTruthy()
    await user.type(within(dialog).getByLabelText('Título'), 'Ensaio sobre identidade')
    await user.type(within(dialog).getByLabelText('Link (opcional)'), 'youtube.com/x')
    await user.click(within(dialog).getByRole('button', { name: 'Guardar' }))
    expect(await within(dialog).findByText('O link precisa começar com http:// ou https://.')).toBeTruthy()
    await user.clear(within(dialog).getByLabelText('Link (opcional)'))
    await user.type(within(dialog).getByLabelText('Link (opcional)'), 'https://www.youtube.com/x')
    await user.click(within(dialog).getByRole('button', { name: 'Guardar' }))
    await waitFor(() => expect(api.addVault).toHaveBeenCalledWith('m1', { type: 'video', title: 'Ensaio sobre identidade', url: 'https://www.youtube.com/x', source: 'youtube.com' }))
  })

  it('"Adicionar à lista" coloca o filme na lista escolhida', async () => {
    const user = await detail()
    await user.click(screen.getByRole('button', { name: 'Adicionar à lista' }))
    await user.click(await screen.findByRole('button', { name: /Cinema japonês/ }))
    await waitFor(() => expect(api.addToList).toHaveBeenCalledWith('l1', 'm1'))
  })

  it('excluir o filme pede confirmação, volta para Filmes e o Desfazer o devolve', async () => {
    const user = await detail()
    await user.click(screen.getByRole('button', { name: 'Mais ações do filme' }))
    await user.click(await screen.findByRole('menuitem', { name: 'Excluir filme' }))
    const confirmDialog = await screen.findByRole('alertdialog')
    await user.click(within(confirmDialog).getByRole('button', { name: 'Excluir' }))
    await waitFor(() => expect(api.delete).toHaveBeenCalledWith('m1'))
    await waitFor(() => expect(window.location.hash).toBe('#filmes'))
    await user.click(await screen.findByRole('button', { name: /Desfazer/ }))
    await waitFor(() => expect(api.restore).toHaveBeenCalledWith('m1'))
  })

  it('filme que não abre mostra o erro com "Tentar de novo" e um jeito de voltar', async () => {
    api.detail.mockRejectedValue(new Error('404'))
    window.location.hash = '#filme/zzz'
    render(<ShellRouter base="/akane"><AkaneShell /></ShellRouter>)
    expect(await screen.findByRole('button', { name: 'Tentar de novo' })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Voltar para Filmes' })).toBeTruthy()
  })
})

describe('listas', () => {
  it('mostra as listas com a contagem e abre uma', async () => {
    const user = await openAt('#listas', 'Cinema japonês')
    expect(screen.getByText('2 filmes')).toBeTruthy()
    await user.click(screen.getByRole('button', { name: /Cinema japonês/ }))
    expect(await screen.findByRole('tab', { name: 'Filmes (2)' })).toBeTruthy()
    expect(window.location.hash).toBe('#lista/l1')
  })

  it('"Nova lista" exige nome, cria e abre a lista nova', async () => {
    const user = await openAt('#listas', 'Cinema japonês')
    await user.click(screen.getAllByRole('button', { name: 'Nova lista' })[0])
    const dialog = await screen.findByRole('dialog', { name: 'Nova lista' })
    await user.click(within(dialog).getByRole('button', { name: /Salvar/ }))
    expect(await within(dialog).findByText('Dê um nome à lista.')).toBeTruthy()
    await user.type(within(dialog).getByLabelText('Nome'), 'Terror')
    await user.click(within(dialog).getByRole('button', { name: 'É um ranking' }))
    await user.click(within(dialog).getByRole('button', { name: /Salvar/ }))
    await waitFor(() => expect(api.createList).toHaveBeenCalledWith({ name: 'Terror', description: '', ranked: true }))
    await waitFor(() => expect(window.location.hash).toBe('#lista/l-new'))
  })

  it('tirar um filme da lista tem Desfazer que o devolve na mesma posição', async () => {
    const user = await openAt('#lista/l1', 'Paprika')
    await user.click(screen.getByRole('button', { name: 'Tirar Paprika da lista' }))
    await waitFor(() => expect(api.removeFromList).toHaveBeenCalledWith('l1', 'm2'))
    await user.click(await screen.findByRole('button', { name: /Desfazer/ }))
    await waitFor(() => expect(api.addToList).toHaveBeenCalledWith('l1', 'm2', 2))
  })

  it('excluir a lista confirma, apaga só a lista e o Desfazer devolve a mesma lista', async () => {
    const user = await openAt('#lista/l1', 'Paprika')
    await user.click(screen.getByRole('button', { name: 'Excluir lista' }))
    await user.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Excluir' }))
    await waitFor(() => expect(api.deleteList).toHaveBeenCalledWith('l1'))
    await user.click(await screen.findByRole('button', { name: /Desfazer/ }))
    await waitFor(() => expect(api.restoreList).toHaveBeenCalledWith('l1', { list: {}, items: [] }))
  })

  it('sem listas convida a criar a primeira', async () => {
    api.lists.mockResolvedValue({ status: 'ok', lists: [] })
    await openAt('#listas', 'Nenhuma lista ainda')
    expect(screen.getAllByRole('button', { name: 'Nova lista' }).length).toBeGreaterThan(0)
  })
})

describe('etiquetas', () => {
  it('escolher uma etiqueta mostra os filmes dela; escolher de novo fecha', async () => {
    const user = await openAt('#etiquetas', /anime · 2/)
    expect(screen.queryByText('Duna')).toBeNull()
    await user.click(screen.getByRole('button', { name: /anime · 2/ }))
    expect(await screen.findByText(/Filmes com “anime”/)).toBeTruthy()
    expect(screen.getAllByText('Perfect Blue').length).toBeGreaterThan(0)
    expect(screen.queryByText('Duna')).toBeNull()                       // sem a etiqueta "anime"
    await user.click(screen.getByRole('button', { name: /anime · 2/ }))
    expect(screen.queryByText(/Filmes com “anime”/)).toBeNull()
  })

  it('sem etiquetas explica de onde elas vêm', async () => {
    api.tags.mockResolvedValue({ status: 'ok', tags: [] })
    await openAt('#etiquetas', 'Nenhuma etiqueta ainda')
  })
})

describe('estatísticas', () => {
  it('mostra o ano, os números e os rankings; o seletor de ano refaz a consulta', async () => {
    const user = await openAt('#estatisticas', 'Seu ano em filmes')
    const year = Number(todayISO().slice(0, 4))
    expect(screen.getByText('Gêneros')).toBeTruthy()
    expect(screen.getByText('12 filmes')).toBeTruthy()
    expect(screen.getByText('20 h de tela')).toBeTruthy()
    await user.click(screen.getByRole('button', { name: 'Ano anterior' }))
    await waitFor(() => expect(api.statsPayload).toHaveBeenCalledWith(year - 1))
  })

  it('o ano da primeira sessão limita o seletor', async () => {
    api.statsPayload.mockImplementation(async (year: number) => ({ ...STATS(year), first_year: year }))
    await openAt('#estatisticas', 'Seu ano em filmes')
    expect((screen.getByRole('button', { name: 'Ano anterior' }) as HTMLButtonElement).disabled).toBe(true)
  })

  it('o Rewind antigo (#rewind) cai nesta mesma tela', async () => {
    await openAt('#rewind', 'Seu ano em filmes')
  })

  it('erro mostra "Tentar de novo"', async () => {
    api.statsPayload.mockRejectedValue(new Error('offline'))
    window.location.hash = '#estatisticas'
    render(<ShellRouter base="/akane"><AkaneShell /></ShellRouter>)
    expect(await screen.findByRole('button', { name: 'Tentar de novo' })).toBeTruthy()
  })
})
