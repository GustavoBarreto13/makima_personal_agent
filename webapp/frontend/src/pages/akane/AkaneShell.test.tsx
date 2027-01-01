// @vitest-environment jsdom
// A Akane nova de ponta a ponta no jsdom: o shell de verdade, com a API simulada.
// Cobre o que mais importa para o uso: logar pela linha rápida (e desfazer), dúvida/pessoa/local abrem o
// formulário, Diário (excluir com desfazer, reordenar o dia), Filmes e os estados da tela.

import { ShellRouter } from '../../design/test-router'
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { mockLayoutApis, mockMatchMedia, setMockWidth } from '../../design/test-utils'
import { __resetToasts } from '../../design/headless/toast'

const api = vi.hoisted(() => ({
  home: vi.fn(), heatmap: vi.fn(), watchLocations: vi.fn(), tmdbSearch: vi.fn(), add: vi.fn(), logWatch: vi.fn(), like: vi.fn(),
  createWatchLocation: vi.fn(), deleteDiary: vi.fn(), restoreDiary: vi.fn(), delete: vi.fn(), list: vi.fn(), watchlist: vi.fn(), diary: vi.fn(),
  reorderDiary: vi.fn(), setFavorites: vi.fn(), updateDiaryEntry: vi.fn(), syncLetterboxd: vi.fn(), statsPayload: vi.fn(), detail: vi.fn(),
}))
vi.mock('./akaneApi', () => ({ akaneApi: api }))
vi.mock('../komi/komiApi', () => ({ komiApi: { search: vi.fn(async () => ({ matches: [] })), create: vi.fn() } }))

import { AkaneShell } from './AkaneShell'

const HOME = {
  status: 'ok',
  favorites: [{ id: 'm1', title: 'Perfect Blue', poster_url: null, poster_palette: 'noir', position: 0 }],
  recent_activity: [{
    id: 'd1', movie_id: 'm1', movie_title: 'Perfect Blue', poster_url: null, poster_palette: 'noir', watched_date: '2026-10-02', rating: 5,
    rewatch: false, review: null, tags: [], companions: [], watch_location: null, liked: true,
  }],
  watchlist_highlight: [{ id: 'm2', title: 'Paprika', year: 2006, poster_url: null, poster_palette: 'x', director: ['Satoshi Kon'], runtime: 90 }],
  rating_histogram: { '5.0': 1 },
  sessions_7d: 3, sessions_7d_prev: 1,
  last_session: { title: 'Perfect Blue', rating: 5, watched_date: '2026-10-02' },
  counts: { films_watched: 12, diary: 20, watchlist: 3 },
}
const EMPTY_HOME = { ...HOME, favorites: [], recent_activity: [], watchlist_highlight: [], last_session: null, counts: { films_watched: 0, diary: 0, watchlist: 0 } }

const MOVIE = (id: string, title: string, over: object = {}) => ({
  id, tmdb_id: 1, imdb_id: null, letterboxd_uri: null, title, year: 1997, director: ['Satoshi Kon'], genres: ['Animação'], runtime: 81, overview: null,
  poster_url: null, backdrop_url: null, poster_palette: 'noir', status: 'watched', rating: 4.5, rating_source: 'own', liked: false, tags: [], notes: null,
  last_watched_date: '2026-09-01', times_watched: 1, original_language: 'ja', countries: ['JP'], watchlist_added_at: null, created_at: '2026-01-01T12:00:00-03:00', ...over,
})
const ENTRY = (id: string, title: string, over: object = {}) => ({
  id, movie_id: `m-${id}`, movie_title: title, poster_url: null, poster_palette: 'noir', watched_date: '2026-10-02', rating: 4, rewatch: false,
  review: null, tags: [], companions: [], watch_location: null, ...over,
})
const RESULT = (over: object = {}) => ({ tmdb_id: 1, title: 'Perfect Blue', year: 1997, poster_url: null, director: ['Satoshi Kon'], local_id: null, in_catalog: false, ...over })

beforeAll(() => { mockMatchMedia(false); mockLayoutApis() })

beforeEach(() => {
  Object.values(api).forEach((m) => m.mockReset())
  api.home.mockResolvedValue(HOME)
  api.heatmap.mockResolvedValue({ status: 'ok', year: 2026, days: [] })
  api.watchLocations.mockResolvedValue({ status: 'ok', locations: [{ id: 'l1', name: 'Cinemark', kind: 'cinema' }] })
  api.tmdbSearch.mockResolvedValue({ status: 'ok', results: [RESULT()] })
  api.add.mockResolvedValue({ status: 'ok', id: 'm-new' })
  api.logWatch.mockResolvedValue({ status: 'ok', diary_id: 'd-new' })
  api.like.mockResolvedValue({ status: 'ok' })
  api.createWatchLocation.mockImplementation(async (name: string, kind: string) => ({ status: 'ok', created: true, location: { id: 'l-new', name, kind } }))
  api.deleteDiary.mockResolvedValue({ status: 'ok' })
  api.restoreDiary.mockResolvedValue({ status: 'ok' })
  api.delete.mockResolvedValue({ status: 'ok' })
  api.list.mockResolvedValue({ status: 'ok', movies: [MOVIE('m1', 'Perfect Blue'), MOVIE('m3', 'Duna', { year: 2021, genres: ['Ficção científica'], director: [] })] })
  api.watchlist.mockResolvedValue({ status: 'ok', movies: [MOVIE('m2', 'Paprika', { status: 'watchlist', rating: null })] })
  api.diary.mockResolvedValue({ status: 'ok', entries: [ENTRY('dRec', 'Perfect Blue', { rating: 5 })] })
  api.reorderDiary.mockResolvedValue({ status: 'ok' })
  api.statsPayload.mockResolvedValue({ status: 'ok', kpis: [{ key: 'films', value: 12 }, { key: 'sessions', value: 345 }, { key: 'rewatches', value: 7 }] })
  window.location.hash = ''
})
afterEach(() => { cleanup(); __resetToasts(); localStorage.clear(); setMockWidth(1200); document.documentElement.removeAttribute('data-ds-theme') })

const open = async () => {
  const user = userEvent.setup()
  render(<ShellRouter base="/akane"><AkaneShell /></ShellRouter>)
  await screen.findByText('Cinemateca de Akane')
  return user
}
const captureInput = () => screen.getByLabelText('Logar um filme em uma linha')

describe('Início', () => {
  it('hero: saudação, última sessão, citação e os dois botões', async () => {
    await open()
    expect(screen.getByRole('heading', { level: 2, name: /^(Bom dia|Boa tarde|Boa noite|Boa madrugada)\.$/ })).toBeTruthy()
    expect(screen.getByText(/Última sessão/)).toBeTruthy()
    expect(screen.getByText(/O cinema é onde eu treino o olhar/)).toBeTruthy()
    expect(screen.getAllByRole('button', { name: 'Logar filme' }).length).toBeGreaterThan(0)
    expect(screen.getByRole('button', { name: 'Abrir diário' })).toBeTruthy()
  })

  it('cartões de número: sessões e filmes novos do ano, meta (60) e sessões da semana contra a anterior', async () => {
    await open()
    expect(screen.getByText('345')).toBeTruthy()                    // sessões do ano
    expect(screen.getByText('338')).toBeTruthy()                    // filmes novos: 345 sessões − 7 revistos
    expect(screen.getByText(/meta de 60/)).toBeTruthy()
    expect(screen.getByText('48')).toBeTruthy()                     // faltam 60 − 12
    expect(screen.getByText('↑ 200%')).toBeTruthy()                 // 3 sessões vs 1 na semana anterior
  })

  it('a meta anual vem da preferência', async () => {
    localStorage.setItem('ds:prefs:akane', JSON.stringify({ art: 'noir', layout: 'grid', yearlyGoal: 100 }))
    await open()
    expect(screen.getByText(/meta de 100/)).toBeTruthy()
    expect(screen.getByText('88')).toBeTruthy()
  })

  it('preferência salva antes da meta existir cai no padrão de 60 (sem NaN)', async () => {
    localStorage.setItem('ds:prefs:akane', JSON.stringify({ art: 'noir', layout: 'grid' }))
    await open()
    expect(screen.getByText(/meta de 60/)).toBeTruthy()
  })

  it('blocos de sempre: favoritos e atividade recente em pôsteres, painel Diário/Notas e Quero ver em destaque', async () => {
    await open()
    expect(screen.getByText('Filmes favoritos')).toBeTruthy()
    expect(screen.getByText('Atividade recente')).toBeTruthy()
    expect(screen.getByRole('complementary', { name: 'Diário e notas' })).toBeTruthy()
    expect(screen.getByText('Esperando no Quero ver')).toBeTruthy()
    expect(screen.getByText('Paprika')).toBeTruthy()
    // pôsteres retangulares: cada capa usa a capa 2:3 do DS (sem imagem, mostra o título na capa)
    expect(document.querySelectorAll('.ds-cover-poster').length).toBeGreaterThanOrEqual(3)
  })

  it('o painel agrupa as últimas sessões por mês', async () => {
    await open()
    const panel = screen.getByRole('complementary', { name: 'Diário e notas' })
    expect(within(panel).getByLabelText(/de 2026$/)).toBeTruthy()
    expect(within(panel).getByText('Perfect Blue')).toBeTruthy()
  })

  it('primeiro uso: convida a logar o primeiro filme', async () => {
    api.home.mockResolvedValue(EMPTY_HOME)
    render(<ShellRouter base="/akane"><AkaneShell /></ShellRouter>)
    expect(await screen.findByText('Sua cinemateca começa aqui')).toBeTruthy()
  })

  it('erro ao carregar mostra o estado de erro com "Tentar de novo"', async () => {
    api.home.mockRejectedValue(new Error('offline'))
    render(<ShellRouter base="/akane"><AkaneShell /></ShellRouter>)
    expect(await screen.findByRole('button', { name: 'Tentar de novo' })).toBeTruthy()
  })
})

describe('linha rápida', () => {
  it('"Perfect Blue ★4.5" reconhece o filme, cria no catálogo e loga com a nota; o Desfazer apaga sessão e filme', async () => {
    const user = await open()
    await user.type(captureInput(), 'Perfect Blue ★4.5{Enter}')
    await waitFor(() => expect(api.logWatch).toHaveBeenCalledTimes(1))
    expect(api.add).toHaveBeenCalledWith({ tmdb_id: 1, title: 'Perfect Blue', status: 'watched', year: 1997 })
    expect(api.logWatch.mock.calls[0][0]).toBe('m-new')
    expect(api.logWatch.mock.calls[0][1]).toMatchObject({ rating: 4.5, review: null, companion_ids: [] })

    await user.click(await screen.findByRole('button', { name: /Desfazer/ }))
    await waitFor(() => expect(api.deleteDiary).toHaveBeenCalledWith('d-new'))
    expect(api.delete).toHaveBeenCalledWith('m-new')
  })

  it('filme que já está no catálogo não é criado de novo', async () => {
    api.tmdbSearch.mockResolvedValue({ status: 'ok', results: [RESULT({ local_id: 'm1', in_catalog: true })] })
    const user = await open()
    await user.type(captureInput(), 'Perfect Blue{Enter}')
    await waitFor(() => expect(api.logWatch).toHaveBeenCalledTimes(1))
    expect(api.add).not.toHaveBeenCalled()
    expect(api.logWatch.mock.calls[0][0]).toBe('m1')
  })

  it('o local cadastrado ("@cinemark") é reconhecido e vai na sessão', async () => {
    const user = await open()
    await user.type(captureInput(), 'Perfect Blue @cinemark{Enter}')
    await waitFor(() => expect(api.logWatch).toHaveBeenCalled())
    expect(api.logWatch.mock.calls[0][1]).toMatchObject({ watch_location_id: 'l1' })
  })

  it('dois resultados com o mesmo título: não chuta, abre o formulário com a lista', async () => {
    api.tmdbSearch.mockResolvedValue({ status: 'ok', results: [RESULT(), RESULT({ tmdb_id: 2, year: 2020 })] })
    const user = await open()
    await user.type(captureInput(), 'Perfect Blue{Enter}')
    const dialog = await screen.findByRole('dialog', { name: 'Logar filme' })
    expect(within(dialog).getAllByText('Perfect Blue').length).toBeGreaterThan(0)
    expect(within(dialog).getByText(/2020/)).toBeTruthy()
    expect(api.logWatch).not.toHaveBeenCalled()
  })

  it('"+Ana" NUNCA salva direto: abre o formulário para confirmar a pessoa', async () => {
    const user = await open()
    await user.type(captureInput(), 'Perfect Blue +Ana{Enter}')
    const dialog = await screen.findByRole('dialog', { name: 'Logar filme' })
    expect(within(dialog).getByText(/Você escreveu \+Ana/)).toBeTruthy()
    expect(api.logWatch).not.toHaveBeenCalled()
  })

  it('local desconhecido avisa e abre o formulário', async () => {
    const user = await open()
    await user.type(captureInput(), 'Perfect Blue @kinoplex{Enter}')
    const dialog = await screen.findByRole('dialog', { name: 'Logar filme' })
    expect(await screen.findAllByText(/Não achei o local/)).not.toHaveLength(0)
    expect((within(dialog).getByLabelText('Buscar ou cadastrar local') as HTMLInputElement).value).toBe('kinoplex')   // já digitado
    expect(within(dialog).getByRole('button', { name: 'Streaming' })).toBeTruthy()                                     // e pronto para cadastrar
    expect(api.logWatch).not.toHaveBeenCalled()
  })

  it('Shift+Enter sempre abre o formulário, mesmo com tudo certo', async () => {
    const user = await open()
    await user.type(captureInput(), 'Perfect Blue{Shift>}{Enter}{/Shift}')
    expect(await screen.findByRole('dialog', { name: 'Logar filme' })).toBeTruthy()
    expect(api.logWatch).not.toHaveBeenCalled()
  })
})

describe('formulário de logar', () => {
  const openForm = async () => {
    const user = await open()
    await user.click(screen.getAllByRole('button', { name: /^Logar filme/ })[0])
    return { user, dialog: await screen.findByRole('dialog', { name: 'Logar filme' }) }
  }

  it('sem escolher o filme não salva e diz o que fazer', async () => {
    const { user, dialog } = await openForm()
    await user.click(within(dialog).getByRole('button', { name: /Salvar/ }))
    expect(await within(dialog).findByText('Escolha o filme na lista de resultados.')).toBeTruthy()
    expect(api.logWatch).not.toHaveBeenCalled()
  })

  it('cadastra um local novo como streaming direto no formulário e a sessão sai com ele', async () => {
    const { user, dialog } = await openForm()
    await user.type(within(dialog).getByLabelText('Filme'), 'perfect')
    await user.click(await within(dialog).findByRole('button', { name: /Perfect Blue/ }))
    await user.click(within(dialog).getByRole('button', { name: 'Mais detalhes' }))
    await user.type(within(dialog).getByLabelText('Buscar ou cadastrar local'), 'Kinoplex')
    await user.click(within(dialog).getByRole('button', { name: 'Streaming' }))
    await waitFor(() => expect(api.createWatchLocation).toHaveBeenCalledWith('Kinoplex', 'streaming'))
    expect(within(dialog).getByRole('button', { name: 'Remover Kinoplex' })).toBeTruthy()
    await user.click(within(dialog).getByRole('button', { name: /Salvar/ }))
    await waitFor(() => expect(api.logWatch).toHaveBeenCalledTimes(1))
    expect(api.logWatch.mock.calls[0][1]).toMatchObject({ watch_location_id: 'l-new' })
  })

  it('escolhe um local já cadastrado pela lista', async () => {
    const { user, dialog } = await openForm()
    await user.type(within(dialog).getByLabelText('Filme'), 'perfect')
    await user.click(await within(dialog).findByRole('button', { name: /Perfect Blue/ }))
    await user.click(within(dialog).getByRole('button', { name: 'Mais detalhes' }))
    await user.click(within(dialog).getByLabelText('Buscar ou cadastrar local'))
    await user.click(within(dialog).getByRole('option', { name: /Cinemark/ }))
    await user.click(within(dialog).getByRole('button', { name: /Salvar/ }))
    await waitFor(() => expect(api.logWatch).toHaveBeenCalledTimes(1))
    expect(api.logWatch.mock.calls[0][1]).toMatchObject({ watch_location_id: 'l1' })
    expect(api.createWatchLocation).not.toHaveBeenCalled()
  })

  it('busca no TMDB enquanto digita, escolhe o resultado e salva', async () => {
    const { user, dialog } = await openForm()
    await user.type(within(dialog).getByLabelText('Filme'), 'perfect')
    await user.click(await within(dialog).findByRole('button', { name: /Perfect Blue/ }))
    await user.click(within(dialog).getByRole('button', { name: /Salvar/ }))
    await waitFor(() => expect(api.logWatch).toHaveBeenCalledTimes(1))
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Logar filme' })).toBeNull())
  })
})

describe('Diário', () => {
  it('lista as sessões e exclui com confirmação; o aviso devolve a mesma sessão', async () => {
    window.location.hash = '#diario'
    api.diary.mockResolvedValue({ status: 'ok', entries: [ENTRY('dA', 'Duna', { rating: 5 })] })
    const user = userEvent.setup()
    render(<ShellRouter base="/akane"><AkaneShell /></ShellRouter>)
    await screen.findByText('Duna')
    await user.click(screen.getByRole('button', { name: 'Excluir sessão de Duna' }))
    await user.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Excluir' }))
    await waitFor(() => expect(api.deleteDiary).toHaveBeenCalledWith('dA'))
    await user.click(await screen.findByRole('button', { name: /Desfazer/ }))
    await waitFor(() => expect(api.restoreDiary).toHaveBeenCalledWith('dA'))
  })

  it('duas sessões no mesmo dia: "Descer" manda a ordem para o servidor (mais antiga primeiro)', async () => {
    window.location.hash = '#diario'
    api.diary.mockResolvedValue({ status: 'ok', entries: [ENTRY('dA', 'Duna'), ENTRY('dB', 'Her')] })
    const user = userEvent.setup()
    render(<ShellRouter base="/akane"><AkaneShell /></ShellRouter>)
    await screen.findByText('Duna')
    await user.click(screen.getByRole('button', { name: 'Descer Duna na ordem do dia' }))
    await waitFor(() => expect(api.reorderDiary).toHaveBeenCalledWith('2026-10-02', ['dA', 'dB']))
  })

  it('uma sessão sozinha no dia não mostra subir/descer', async () => {
    window.location.hash = '#diario'
    api.diary.mockResolvedValue({ status: 'ok', entries: [ENTRY('dA', 'Duna')] })
    render(<ShellRouter base="/akane"><AkaneShell /></ShellRouter>)
    await screen.findByText('Duna')
    expect(screen.queryByRole('button', { name: /na ordem do dia/ })).toBeNull()
  })

  it('agrupa por mês com dia grande e dia da semana, e mostra a resenha em itálico', async () => {
    window.location.hash = '#diario'
    api.diary.mockResolvedValue({ status: 'ok', entries: [ENTRY('dA', 'Duna', { review: 'Visualmente deslumbrante', watched_date: '2026-10-02' }), ENTRY('dB', 'Her', { watched_date: '2026-09-12' })] })
    render(<ShellRouter base="/akane"><AkaneShell /></ShellRouter>)
    await screen.findByText('Duna')
    expect(screen.getByText('Outubro')).toBeTruthy()
    expect(screen.getByText('Setembro')).toBeTruthy()
    expect(screen.getAllByText('1 sessão')).toHaveLength(2)
    expect(screen.getByText('sex')).toBeTruthy()                   // 02/10/2026 é sexta
    expect(screen.getByText('“Visualmente deslumbrante”')).toBeTruthy()
  })

  it('local e companhia aparecem como chips na linha', async () => {
    window.location.hash = '#diario'
    api.diary.mockResolvedValue({ status: 'ok', entries: [ENTRY('dA', 'Duna', { watch_location: { id: 'l1', name: 'Cinemark', kind: 'cinema' }, companions: [{ id: 'p1', name: 'Ana' }], rewatch: true })] })
    render(<ShellRouter base="/akane"><AkaneShell /></ShellRouter>)
    await screen.findByText('Duna')
    expect(screen.getByText('Cinemark')).toBeTruthy()
    expect(screen.getByText('Ana')).toBeTruthy()
    expect(screen.getByLabelText('Revisão')).toBeTruthy()
  })

  it('diário vazio convida a logar', async () => {
    window.location.hash = '#diario'
    api.diary.mockResolvedValue({ status: 'ok', entries: [] })
    render(<ShellRouter base="/akane"><AkaneShell /></ShellRouter>)
    expect(await screen.findByText('O diário está vazio')).toBeTruthy()
  })
})

describe('Filmes e Quero ver', () => {
  it('Filmes mostra o catálogo; o hash #quero-ver abre só a watchlist', async () => {
    window.location.hash = '#filmes'
    render(<ShellRouter base="/akane"><AkaneShell /></ShellRouter>)
    expect(await screen.findByText('Duna')).toBeTruthy()
    expect(document.querySelector('.ds-grid-poster')).toBeTruthy()          // capas retangulares, não faixas
    expect(document.querySelectorAll('.ds-cover-poster').length).toBe(2)
    cleanup()
    window.location.hash = '#quero-ver'
    render(<ShellRouter base="/akane"><AkaneShell /></ShellRouter>)
    expect(await screen.findByText('Paprika')).toBeTruthy()
    expect(screen.queryByText('Duna')).toBeNull()
  })

  // Abre o Quero ver, clica em "Adicionar filme", busca e escolhe o resultado.
  const addFilm = async () => {
    window.location.hash = '#quero-ver'
    const user = userEvent.setup()
    render(<ShellRouter base="/akane"><AkaneShell /></ShellRouter>)
    await user.click(await screen.findByRole('button', { name: 'Adicionar filme' }))
    const dialog = await screen.findByRole('dialog', { name: 'Adicionar ao Quero ver' })
    await user.type(within(dialog).getByLabelText('Filme'), 'perfect')
    await user.click(await within(dialog).findByRole('button', { name: /Perfect Blue/ }))
    return user
  }

  it('com a lista vazia, guarda o filme no Quero ver; o Desfazer tira só ele, e continua valendo se falhar', async () => {
    api.watchlist.mockResolvedValue({ status: 'ok', movies: [] })
    api.delete.mockRejectedValueOnce(new Error('offline'))
    const user = await addFilm()
    await waitFor(() => expect(api.add).toHaveBeenCalledWith({ tmdb_id: 1, title: 'Perfect Blue', status: 'watchlist', year: 1997 }))
    await user.click(await screen.findByRole('button', { name: /Desfazer/ }))
    await screen.findByText('Não foi possível desfazer.')
    await user.click(screen.getByRole('button', { name: /Desfazer/ }))
    await waitFor(() => expect(api.delete.mock.calls).toEqual([['m-new'], ['m-new']]))
  })

  it('filme que já existe não é criado nem pode ser apagado pelo Desfazer: abre a ficha', async () => {
    api.detail.mockResolvedValue({ status: 'ok', movie: MOVIE('m1', 'Perfect Blue'), diary: [], people: [], vault: [] })
    // 1) a busca já sabe que ele está no catálogo
    api.tmdbSearch.mockResolvedValue({ status: 'ok', results: [RESULT({ local_id: 'm1', in_catalog: true, local_status: 'watched' })] })
    await addFilm()
    await waitFor(() => expect(api.detail).toHaveBeenCalledWith('m1'))
    expect(api.add).not.toHaveBeenCalled()
    cleanup(); api.detail.mockClear()
    // 2) só o servidor reconhece (filme antigo, sem ligação com o TMDB): responde "merged"
    api.tmdbSearch.mockResolvedValue({ status: 'ok', results: [RESULT()] })
    api.add.mockResolvedValue({ status: 'merged', id: 'm1' })
    await addFilm()
    await waitFor(() => expect(api.detail).toHaveBeenCalledWith('m1'))
    expect(screen.queryByRole('button', { name: /Desfazer/ })).toBeNull()
  })

  it('abre direto na tela pedida pelo hash', async () => {
    window.location.hash = '#diario'
    render(<ShellRouter base="/akane"><AkaneShell /></ShellRouter>)
    expect(await screen.findByRole('heading', { level: 1, name: 'Diário' })).toBeTruthy()
  })
})
