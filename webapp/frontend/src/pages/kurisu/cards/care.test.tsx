// @vitest-environment jsdom
// Exportar (T045), manutenção (T046) e estatísticas (T055) dos flashcards, spec 089.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeAll, beforeEach, expect, it, vi } from 'vitest'
import { MemoryRouter } from 'react-router-dom'
import { ConfirmHost, ToastHost } from '../../../design'
import { __resetToasts } from '../../../design/headless/toast'
import { mockLayoutApis, mockMatchMedia } from '../../../design/test-utils'
import { api, ApiError } from '../../../lib/api'
import { cardsApi, type CardsStats, type Deck } from './api/cardsApi'
import { calendarPayload, dueRows } from './core/stats'
import { attachmentName } from './core/download'
import CardsStatsScreen from './CardsStatsScreen'
import DecksScreen from './DecksScreen'
import MaintenanceScreen from './MaintenanceScreen'
import { __resetUndo, offerUndo, undo } from './undo'
import { choose } from './menu.testkit'

const root = '/api/kurisu/cards'
const deck = (id: number, name: string, more: Partial<Deck> = {}): Deck => ({ id, name, card_count: 10, new_count: 1, learning_count: 0, review_due_count: 2, ...more })
const rate = (total: number, passed: number) => ({ total, passed, rate: total ? passed / total : null })
const period = (n: number) => ({ young: rate(n / 2, n / 4), mature: rate(0, 0), all: rate(n, n / 2) })
const stats = (more: Partial<CardsStats> = {}): CardsStats => ({
  true_retention: { today: period(0), week: period(10), month: period(40), year: period(400) }, desired_retention: 0.9,
  future_due: { daily: Array.from({ length: 90 }, (_, i) => i < 7 ? 2 : 1), next_7: 14, next_30: 37, next_90: 97 },
  maturity: { new: 5, learning: 1, young: 20, mature: 12, suspended: 0 },
  distributions: { stability: [{ label: '< 1 dia', count: 3 }], difficulty: [{ label: '5', count: 4 }] },
  hours: { by_hour: Array.from({ length: 24 }, (_, hour) => ({ hour, ...rate(hour === 9 ? 30 : 0, 27) })), best_hour: 9 },
  calendar: [{ date: '2025-12-30', count: 3 }, { date: '2026-02-01', count: 4 }, { date: '2026-02-02', count: 6 }], ...more,
})
const orphans = [1, 2, 3, 4].map(n => ({ filename: `audio-${n}.mp3`, size_bytes: 1024 * 1024, kind: 'audio' }))

let issues: { code: string; message: string; count: number; ids: number[] }[]
let media: { orphans: typeof orphans; missing: { filename: string }[] }
let data: CardsStats
let get: ReturnType<typeof vi.fn>
let post: ReturnType<typeof vi.fn>
const sent = (path: string) => post.mock.calls.filter(c => c[0] === root + path).map(c => c[1])

beforeAll(() => { mockLayoutApis(); mockMatchMedia(false) })
beforeEach(() => {
  issues = [{ code: 'stale_search', message: 'Notas com o texto de busca desatualizado.', count: 7, ids: [1] }]
  media = { orphans, missing: [{ filename: 'sumiu.png' }] }
  data = stats()
  vi.spyOn(cardsApi, 'decks').mockResolvedValue({ decks: [deck(1, 'Japonês'), deck(2, 'Japonês::N5'), deck(9, 'Foco', { is_filtered: true })] })
  vi.spyOn(cardsApi, 'recovery').mockResolvedValue({ options: [], has_backlog: false })
  vi.spyOn(cardsApi, 'proposals').mockResolvedValue({ proposals: [] })
  get = vi.spyOn(api, 'get').mockImplementation(async (path: string) => {
    if (path === root + '/maintenance/database') return { issues }
    if (path === root + '/maintenance/media') return media
    if (path.startsWith(root + '/stats')) return data
    throw new Error(path)
  }) as never
  post = vi.spyOn(api, 'post').mockImplementation(async (path: string) => {
    if (path.endsWith('/database/fix')) { const found = issues; issues = []; return { fixed: 7, issues: found, revision_id: 80 } }
    if (path.endsWith('/media/cleanup')) { media = { ...media, orphans: [] }; return { removed: 4, orphans, revision_id: 81 } }
    if (path.endsWith('/undo')) return { duplicate: false, kept: 0 }
    return {}
  }) as never
})
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); sessionStorage.clear(); localStorage.clear(); __resetToasts(); __resetUndo() })

const show = (ui: React.ReactElement) => render(<MemoryRouter><ToastHost /><ConfirmHost />{ui}</MemoryRouter>)
const button = (name: string | RegExp) => screen.findByRole('button', { name })
const approval = async () => within(await screen.findByRole('alertdialog'))
const dialog = async () => within(await screen.findByRole('dialog'))

// ── exportar ─────────────────────────────────────────────────────────────────

/** Simula a resposta do servidor e guarda o nome com que o arquivo foi salvo. */
function server(respond: () => Response | Promise<Response>) {
  const fetcher = vi.fn((_path: string, _init?: RequestInit) => Promise.resolve(respond()))
  vi.stubGlobal('fetch', fetcher)
  const saved: string[] = []
  Object.assign(URL, { createObjectURL: vi.fn(() => 'blob:x'), revokeObjectURL: vi.fn() })
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) { saved.push(this.download) })
  return { fetcher, saved, paths: () => fetcher.mock.calls.map(c => c[0]) }
}
const file = (name: string, warnings = '0') => new Response('x', { headers: { 'Content-Disposition': name, 'X-Export-Warnings': warnings } })
const openExport = async () => { show(<DecksScreen />); await choose('Mais', 'Exportar'); return dialog() }

it('lê o nome do anexo, com e sem acento', () => {
  expect(attachmentName('attachment; filename="colecao.colpkg"')).toBe('colecao.colpkg')
  expect(attachmentName("attachment; filename*=utf-8''Japon%C3%AAs.apkg")).toBe('Japonês.apkg')
  expect(attachmentName("attachment; filename*=utf-8''%E0%A4%A")).toBeUndefined()
  expect(attachmentName(null)).toBeUndefined()
})

it('exporta a coleção inteira em dois passos', async () => {
  const { saved, paths } = server(() => file('attachment; filename="colecao.colpkg"'))
  const d = await openExport()
  fireEvent.click(d.getByRole('button', { name: 'Baixar' }))
  await waitFor(() => expect(saved).toEqual(['colecao.colpkg']))
  expect(paths()).toEqual([root + '/export/collection.colpkg?scheduling=true'])
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
})

it.each([['Anki', '.apkg?scheduling=false'], ['CSV', '.csv'], ['JSON', '.json']])('exporta um baralho em %s', async (format, end) => {
  const { paths } = server(() => file('attachment; filename="x"'))
  const d = await openExport()
  fireEvent.change(d.getByLabelText('O que exportar'), { target: { value: '2' } })
  fireEvent.click(d.getByRole('button', { name: format }))
  const schedule = d.queryByRole('switch', { name: 'Levar o agendamento' })
  expect(!!schedule).toBe(format === 'Anki')
  if (schedule) fireEvent.click(schedule)
  fireEvent.click(d.getByRole('button', { name: 'Baixar' }))
  await waitFor(() => expect(paths()).toEqual([root + '/export/2' + end]))
})

it('mídias que faltaram aparecem na janela, com o arquivo já salvo', async () => {
  const { saved } = server(() => file('attachment; filename="colecao.colpkg"', '3'))
  const d = await openExport()
  fireEvent.click(d.getByRole('button', { name: 'Baixar' }))
  await d.findByText(/3 mídias citadas nos cards não foram encontradas/)
  expect(saved).toHaveLength(1)
})

it('recusa do servidor e queda da rede: a explicação fica na janela', async () => {
  let reply: () => Response = () => new Response(JSON.stringify({ detail: 'As mídias passam do limite do pacote.' }), { status: 400 })
  server(() => reply())
  const d = await openExport()
  fireEvent.click(d.getByRole('button', { name: 'Baixar' }))
  await d.findByText('As mídias passam do limite do pacote.')
  reply = () => { throw new TypeError('rede') }
  fireEvent.click(d.getByRole('button', { name: 'Baixar' }))
  await d.findByText(/Não foi possível baixar/)
})

it('fechar a janela cancela o arquivo que ainda não chegou', async () => {
  const { fetcher, saved } = server(() => new Promise<Response>(() => {}))
  const d = await openExport()
  fireEvent.click(d.getByRole('button', { name: 'Baixar' }))
  await waitFor(() => expect(fetcher).toHaveBeenCalled())
  fireEvent.click(d.getByRole('button', { name: 'Cancelar' }))
  await waitFor(() => expect(fetcher.mock.calls[0][1]!.signal!.aborted).toBe(true))
  expect(saved).toEqual([])
})

// ── manutenção ───────────────────────────────────────────────────────────────

it('só corrige depois da aprovação, e o Desfazer devolve', async () => {
  show(<MaintenanceScreen />)
  fireEvent.click(await button('Corrigir 7 itens'))
  const d = await approval()
  expect(post).not.toHaveBeenCalled()
  fireEvent.click(d.getByRole('button', { name: 'Corrigir' }))
  await screen.findByText('7 itens corrigidos.')
  expect(sent('/maintenance/database/fix')).toEqual([{ approved: true, client_op_id: expect.any(String) }])
  await screen.findByText('Tudo certo com os cards')
  post.mockResolvedValueOnce({ duplicate: false, kept: 2 })
  await act(() => undo())
  expect(sent('/maintenance/undo')).toEqual([{ revision_id: 80 }])
  await screen.findByText('Desfeito. 2 itens mudaram depois e ficaram como estão.')
})

it('cancelar a aprovação não grava nada', async () => {
  show(<MaintenanceScreen />)
  fireEvent.click(await button('Limpar 4 arquivos'))
  fireEvent.click((await approval()).getByRole('button', { name: 'Cancelar' }))
  await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull())
  expect(post).not.toHaveBeenCalled()
})

it('a limpeza leva só os arquivos que a pessoa viu, e tem Desfazer', async () => {
  show(<MaintenanceScreen />)
  await screen.findByText('sumiu.png')
  expect(screen.getByText('audio-4.mp3').closest('details')).toBeTruthy()
  expect(screen.getByText('audio-3.mp3').closest('details')).toBeNull()
  fireEvent.click(await button('Limpar 4 arquivos'))
  fireEvent.click((await approval()).getByRole('button', { name: 'Limpar' }))
  await screen.findByText('4 arquivos saíram da coleção.')
  expect(sent('/maintenance/media/cleanup')).toEqual([{ approved: true, filenames: orphans.map(o => o.filename), client_op_id: expect.any(String) }])
  await act(() => undo())
  expect(sent('/maintenance/undo')).toEqual([{ revision_id: 81 }])
})

it('recusa e resposta perdida: explica e verifica de novo', async () => {
  show(<MaintenanceScreen />)
  const clean = async () => { fireEvent.click(await button('Limpar 4 arquivos')); fireEvent.click((await approval()).getByRole('button', { name: 'Limpar' })) }
  const checks = () => get.mock.calls.filter(c => c[0] === root + '/maintenance/media').length
  await button('Limpar 4 arquivos')
  const before = checks()
  post.mockRejectedValueOnce(new ApiError('Só dá para remover mídias que não estão em uso.', 400))
  await clean()
  await screen.findByText('Só dá para remover mídias que não estão em uso.')
  await waitFor(() => expect(checks()).toBe(before + 1))
  post.mockRejectedValueOnce(new TypeError('rede'))
  await clean()
  await screen.findByText(/A resposta não chegou/)
  await waitFor(() => expect(checks()).toBe(before + 2))
})

/** Servidor que lembra os pedidos por client_op_id. `lose`: quantas respostas somem, com o pedido já gravado ou não. */
function careServer(lose: number, applied: boolean) {
  const done = new Map<string, object>()
  let revision = 90
  post.mockImplementation(async (path: string, body: { client_op_id: string }) => {
    if (path.endsWith('/undo')) return { duplicate: false, kept: 0 }
    const lost = lose-- > 0
    if (lost && !applied) throw new TypeError('rede')
    const before = done.get(body.client_op_id)
    if (before) return { ...before, duplicate: true }
    const fixing = path.endsWith('/fix')
    const count = fixing ? issues.reduce((sum, i) => sum + i.count, 0) : media.orphans.length
    if (fixing) issues = []
    else media = { ...media, orphans: [] }
    const reply = { fixed: count, removed: count, revision_id: count ? revision++ : null, duplicate: false }
    done.set(body.client_op_id, reply)
    if (lost) throw new ApiError('HTTP 502', 502)
    return reply
  })
}
const approve = async (open: string, name: string) => { fireEvent.click(await button(open)); fireEvent.click((await approval()).getByRole('button', { name })) }

it.each([
  ['Corrigir 7 itens', 'Corrigir', '/maintenance/database/fix', 'Tudo certo com os cards'],
  ['Limpar 4 arquivos', 'Limpar', '/maintenance/media/cleanup', 'Mídias não encontradas'],
])('resposta perdida em "%s": o Desfazer é desta ação, não da anterior', async (open, name, path, after) => {
  careServer(1, true)
  offerUndo({ kind: 'care_fix', text: 'Anterior', care: 12 })
  show(<MaintenanceScreen />)
  await approve(open, name)
  await screen.findByText(/A resposta não chegou/)
  await screen.findByText(after)
  await waitFor(() => expect(screen.queryByRole('button', { name: open })).toBeNull())
  await act(() => undo())
  const [first, again] = sent(path)
  expect(again).toEqual(first)
  expect(sent('/maintenance/undo')).toEqual([{ revision_id: 90 }])
  await act(() => undo())
  expect(sent('/maintenance/undo')).toEqual([{ revision_id: 90 }, { revision_id: 12 }])
})

it('pedido que não chegou: aprovar de novo repete o mesmo e deixa um só Desfazer', async () => {
  careServer(1, false)
  show(<MaintenanceScreen />)
  await approve('Corrigir 7 itens', 'Corrigir')
  await screen.findByText(/A resposta não chegou/)
  await waitFor(() => expect((screen.getByRole('button', { name: 'Corrigir 7 itens' }) as HTMLButtonElement).disabled).toBe(false))
  await approve('Corrigir 7 itens', 'Corrigir')
  await screen.findByText('7 itens corrigidos.')
  const [first, again] = sent('/maintenance/database/fix')
  expect(again).toEqual(first)
  await act(() => undo())
  await act(() => undo())
  expect(sent('/maintenance/undo')).toEqual([{ revision_id: 90 }])
})

it('itens novos depois de uma resposta perdida também são corrigidos, cada correção com seu Desfazer', async () => {
  careServer(1, true)
  const view = show(<MaintenanceScreen />)
  await approve('Corrigir 7 itens', 'Corrigir')
  await screen.findByText('Tudo certo com os cards')
  view.unmount()
  issues = [{ code: 'card_without_due', message: 'Cards sem data.', count: 2, ids: [5] }]
  show(<MaintenanceScreen />)
  await approve('Corrigir 2 itens', 'Corrigir')
  await screen.findByText('2 itens corrigidos.')
  await act(() => undo())
  await act(() => undo())
  expect(sent('/maintenance/undo')).toEqual([{ revision_id: 91 }, { revision_id: 90 }])
})

it('uma verificação que falha não esconde a outra', async () => {
  const real = get.getMockImplementation() as (path: string) => Promise<unknown>
  get.mockImplementation(async (path: string) => { if (path.endsWith('/database')) throw new Error(); return real(path) })
  show(<MaintenanceScreen />)
  await screen.findByText('Não foi possível verificar os cards')
  await button('Limpar 4 arquivos')
})

// ── estatísticas ─────────────────────────────────────────────────────────────

it('monta o ano pelo calendário, sem recordes nem comparação', () => {
  const p = calendarPayload(stats(), 2026)
  expect(p.daily).toEqual([{ date: '2026-02-01', value: 4 }, { date: '2026-02-02', value: 6 }])
  expect(p.monthly).toEqual([{ month: 2, value: 10 }])
  expect(p.kpis.map(k => [k.key, k.value])).toEqual([['answers', 10], ['retention', 50], ['next_7', 14], ['mature', 12]])
  expect(p.records).toEqual([])
  expect(p.previous).toBeNull()
  const none = calendarPayload(stats({ true_retention: { ...stats().true_retention, month: period(0) } }), 2026)
  expect(none.kpis.some(k => k.key === 'retention')).toBe(false)
})

it('agrupa as próximas revisões: dias, semanas e blocos de 30 dias', () => {
  const { daily } = stats().future_due
  const days = dueRows(daily, 7, '2026-12-30')
  expect(days.map(r => r.label)).toEqual(['Hoje', 'Amanhã', 'sex 01/01', 'sáb 02/01', 'dom 03/01', 'seg 04/01', 'ter 05/01'])
  expect(dueRows(daily, 30, '2026-12-30').map(r => r.count)).toEqual([14, 7, 7, 7, 2])
  expect(dueRows(daily, 90, '2026-12-30').map(r => r.count)).toEqual([37, 30, 30])
})

it('mostra a retenção contra a meta, troca o período e recolhe o resto', async () => {
  const { container } = show(<CardsStatsScreen />)
  await screen.findByText('Quanto você lembra')
  expect(screen.getByText(/Meta: 90%/)).toBeTruthy()
  expect(screen.getByText('50% de 40')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Ano' }))
  expect(screen.getByText('50% de 400')).toBeTruthy()
  expect(screen.getByText('Próximas revisões').closest('details')!.open).toBe(false)
  expect(screen.getByText(/por volta das 9h/)).toBeTruthy()
  expect(container.querySelector('.ds-delta')).toBeNull()
  expect(container.textContent).not.toMatch(/sequência|recorde|seguidos|sem base|Compara com/i)
})

it('não oferece outro ano: o calendário só cobre os últimos 365 dias', async () => {
  const year = new Date().getFullYear()
  data = stats({ calendar: [{ date: `${year - 1}-12-30`, count: 3 }, { date: `${year}-01-02`, count: 4 }] })
  show(<CardsStatsScreen />)
  await screen.findByText(`Dias com estudo em ${year}`)
  for (const name of ['Ano anterior', 'Próximo ano']) expect((screen.getByRole('button', { name }) as HTMLButtonElement).disabled).toBe(true)
})

it('filtra por baralho', async () => {
  show(<CardsStatsScreen />)
  await screen.findByText('Quanto você lembra')
  await screen.findByRole('option', { name: 'Japonês / N5' })
  fireEvent.change(screen.getByLabelText('Baralho'), { target: { value: '2' } })
  await waitFor(() => expect(get).toHaveBeenCalledWith(root + '/stats?deck_id=2'))
})

it('sem cards nem estudo: convida, e a escolha do baralho continua', async () => {
  data = stats({ maturity: { new: 0, learning: 0, young: 0, mature: 0, suspended: 0 }, calendar: [] })
  show(<CardsStatsScreen />)
  await screen.findByText('Ainda não há o que mostrar')
  expect(screen.getByLabelText('Baralho')).toBeTruthy()
})

it('falha ao carregar oferece tentar de novo', async () => {
  get.mockRejectedValueOnce(new Error())
  show(<CardsStatsScreen />)
  await screen.findByText('Não foi possível abrir as estatísticas')
  fireEvent.click(screen.getByRole('button', { name: /Tentar/ }))
  await screen.findByText('Quanto você lembra')
})

it('tudo se abre a partir de Baralhos', async () => {
  show(<DecksScreen />)
  fireEvent.click(await button('Mais'))
  for (const name of ['Exportar', 'Estatísticas', 'Verificar coleção']) expect(screen.getByRole('menuitem', { name })).toBeTruthy()
})
