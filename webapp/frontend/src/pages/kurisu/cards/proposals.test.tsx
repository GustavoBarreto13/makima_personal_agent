// @vitest-environment jsdom
// Propostas de melhoria da Kurisu (spec 089, T036): ver o antes e o depois, decidir e desfazer.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeAll, beforeEach, expect, it, vi } from 'vitest'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { ToastHost } from '../../../design'
import { __resetToasts } from '../../../design/headless/toast'
import { mockLayoutApis, mockMatchMedia } from '../../../design/test-utils'
import { ApiError } from '../../../lib/api'
import { cardsApi, type Proposal, type ProposalAction, type ProposalItem } from './api/cardsApi'
import DecksScreen from './DecksScreen'
import ProposalsScreen from './ProposalsScreen'
import { __resetUndo } from './undo'
import { choose } from './menu.testkit'

const A = 'aaaaaaaa-0000-4000-8000-000000000001'
const item = (id: number, titulo: string, mudancas: ProposalItem['mudancas']): ProposalItem => ({ revision_id: id, note_id: id, notetype_id: null, titulo, mudancas })
const proposal = (more: Partial<Proposal> = {}): Proposal => ({
  batch_id: A, tipo: 'deck', status: 'proposed', motivo: 'Exemplos para os verbos', deck_id: 1, criada_em: new Date().toISOString(),
  aplicada_em: null, desfeita_em: null, total_itens: 1, avisos: [],
  itens: [item(1, '猫', [{ campo: 'Exemplo', tipo: 'campo', antes: 'o gato dorme', depois: 'o gato corre' }])], ...more,
})

// Servidor de mentira com as mesmas transições do verdadeiro.
let server: Proposal[]
let calls: string[]
const next: Record<ProposalAction, [Proposal['status'], Proposal['status'][]]> = {
  apply: ['applied', ['proposed']], undo: ['reverted', ['applied']], reject: ['rejected', ['proposed']], reopen: ['proposed', ['rejected', 'reverted']],
}
let before: (action: ProposalAction) => void // roda antes de gravar
let after: (action: ProposalAction) => void // roda depois de gravar e antes da resposta
const status = () => server[0].status

beforeAll(() => { mockLayoutApis(); mockMatchMedia(false) })
beforeEach(() => {
  server = [proposal()]
  calls = []
  before = after = () => {}
  vi.spyOn(cardsApi, 'decks').mockResolvedValue({ decks: [{ id: 1, name: 'Japonês::N5', card_count: 9, new_count: 1, learning_count: 0, review_due_count: 0 }] })
  vi.spyOn(cardsApi, 'recovery').mockResolvedValue({ has_backlog: false, options: [] })
  vi.spyOn(cardsApi, 'proposals').mockImplementation(async only => ({ proposals: structuredClone(server.filter(p => !only || p.status === only)).map(p => ({ ...p, itens: undefined })) }))
  vi.spyOn(cardsApi, 'proposal').mockImplementation(async id => {
    const found = server.find(p => p.batch_id === id)
    if (!found) throw new ApiError('Proposta não encontrada.', 404)
    return { proposal: structuredClone(found) }
  })
  vi.spyOn(cardsApi, 'decide').mockImplementation(async (id, action) => {
    calls.push(action)
    before(action)
    const found = server.find(p => p.batch_id === id)!
    const [to, from] = next[action]
    const duplicate = found.status === to
    if (!duplicate && !from.includes(found.status)) throw new ApiError('Essa proposta mudou de estado.', 409)
    found.status = to
    after(action)
    return { duplicate, proposal: structuredClone(found) }
  })
})
afterEach(() => { cleanup(); vi.restoreAllMocks(); sessionStorage.clear(); localStorage.clear(); __resetToasts(); __resetUndo() })

function open(path = '/kurisu/cards/propostas') {
  return render(<MemoryRouter initialEntries={[path]}><ToastHost /><Routes>
    <Route path="/kurisu/cards" element={<DecksScreen />} />
    <Route path="/kurisu/cards/propostas" element={<ProposalsScreen />} />
  </Routes></MemoryRouter>)
}
const button = (name: string | RegExp) => screen.findByRole<HTMLButtonElement>('button', { name })
const press = async (name: string | RegExp) => { const b = await button(name); await waitFor(() => expect(b.disabled).toBe(false)); fireEvent.click(b) }
const view = async (name: RegExp = /Exemplos para os verbos/) => { await press(name); return screen.findByRole('dialog') }
const closed = () => waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
const toastUndo = () => fireEvent.click(document.querySelector<HTMLButtonElement>('.ds-toast button[title^=Desfazer]')!)
const ctrlZ = () => fireEvent.keyDown(document.body, { key: 'z', ctrlKey: true })

it('mostra o antes e o depois, com o que mudou marcado', async () => {
  open()
  const dialog = within(await view())
  expect(await dialog.findByText('猫')).toBeTruthy()
  expect(dialog.getByText('Exemplo')).toBeTruthy()
  expect(document.querySelector('del')!.textContent).toBe('dorme')
  expect(document.querySelector('ins')!.textContent).toBe('corre')
  expect(dialog.getByText('Exemplos para os verbos')).toBeTruthy()
})

it('HTML vindo do baralho aparece como texto e nunca vira elemento', async () => {
  const evil = '<img src=x onerror="alert(1)"><script>alert(2)</script>'
  server = [proposal({ motivo: evil, avisos: [evil], itens: [item(1, evil, [{ campo: evil, tipo: 'template', antes: null, depois: evil }])] })]
  open()
  const dialog = await view(/onerror/)
  await waitFor(() => expect(dialog.querySelector('ins')?.textContent).toBe(evil))
  expect(document.querySelector('img,script,iframe')).toBeNull()
})

it('Aprovar aplica, avisa e oferece Desfazer, que devolve a proposta para decidir', async () => {
  open()
  await view()
  await press('Aprovar')
  await screen.findByText(/Melhoria aplicada/)
  await closed()
  expect(status()).toBe('applied')
  toastUndo()
  await waitFor(() => expect(status()).toBe('proposed'))
  expect(calls).toEqual(['apply', 'undo', 'reopen'])
  await button(/Exemplos para os verbos/)
})

it('Rejeitar tem Desfazer com Ctrl+Z, mesmo depois de recarregar a página', async () => {
  open()
  await view()
  await press('Rejeitar')
  await screen.findByText(/Proposta rejeitada/)
  await closed()
  cleanup(); __resetToasts(); __resetUndo()
  open()
  const undo = await button('Desfazer rejeição')
  await waitFor(() => expect(undo.disabled).toBe(false))
  ctrlZ()
  await waitFor(() => expect(status()).toBe('proposed'))
})

it('Desfazer lote também pode ser desfeito', async () => {
  server = [proposal({ status: 'applied' })]
  open()
  await view()
  await press('Desfazer lote')
  await closed()
  expect(status()).toBe('reverted')
  await press('Desfazer volta do lote')
  await waitFor(() => expect(status()).toBe('applied'))
  expect(calls).toEqual(['undo', 'reopen', 'apply'])
})

it('Reabrir deixa a proposta aberta para decidir, e o Desfazer a devolve às decididas', async () => {
  server = [proposal({ status: 'rejected' })]
  open()
  await view()
  await press('Reabrir')
  await button('Aprovar')
  expect(status()).toBe('proposed')
  toastUndo()
  await waitFor(() => expect(status()).toBe('rejected'))
  await button('Reabrir') // a janela aberta acompanha
})

it('avisos que só surgem ao aplicar ficam à vista antes de fechar', async () => {
  const aviso = 'Um card apagado continua apagado.'
  after = () => { server[0].avisos = [aviso] }
  open()
  const dialog = await view()
  await press('Aprovar')
  expect(await within(dialog).findByText(aviso)).toBeTruthy()
  await button('Desfazer lote')
  // Quem leu até o fim é levado aos avisos, e o toast também conta.
  expect(document.activeElement!.textContent).toContain(aviso)
  expect(screen.getByText('Melhoria aplicada em 1 nota. Há 1 aviso na proposta.')).toBeTruthy()
})

it('avisos da proposta aparecem antes de aprovar', async () => {
  server = [proposal({ avisos: ['O áudio de 猫 falhou.', 'Outro aviso.'] })]
  open()
  const dialog = within(await view())
  expect((await dialog.findByText('O áudio de 猫 falhou.')).lang).toBe('ja')
  expect(dialog.getByText('Outro aviso.')).toBeTruthy()
})

it('409 explica, mostra o estado atual e não cria um Desfazer', async () => {
  before = () => { throw new ApiError('Uma nota mudou depois da proposta; nada foi aplicado. Peça uma proposta nova.', 409) }
  open()
  await view()
  await press('Aprovar')
  expect((await screen.findByRole('alert')).textContent).toContain('Uma nota mudou depois da proposta')
  expect(cardsApi.proposal).toHaveBeenCalledTimes(2)
  expect(document.querySelector('del')).toBeTruthy() // recarrega sem piscar nem perder o lugar da leitura
  expect(document.querySelector('.ds-toast')).toBeNull()
})

it('sem rede, a proposta continua aberta e tentar de novo não aplica duas vezes', async () => {
  let lost = true
  after = () => { if (lost) { lost = false; throw new TypeError('rede') } } // aplicou, mas a resposta não chegou
  open()
  await view()
  await press('Aprovar')
  expect((await screen.findByRole('alert')).textContent).toMatch(/tente de novo/i)
  await press('Aprovar')
  await screen.findByText(/Melhoria aplicada/)
  expect(status()).toBe('applied')
  await closed()
})

it('Desfazer que perdeu a resposta no meio continua de onde parou', async () => {
  open()
  await view()
  await press('Aprovar')
  await closed()
  after = action => { if (action === 'reopen') { after = () => {}; throw new TypeError('rede') } }
  toastUndo()
  await screen.findByText('Não foi possível desfazer. Tente novamente.')
  expect(status()).toBe('proposed')
  toastUndo()
  await screen.findByText('Desfeito.')
  expect(calls).toEqual(['apply', 'undo', 'reopen'])
})

it('desfazer uma rejeição não mexe no lote que foi aplicado em outro lugar', async () => {
  open()
  await view()
  await press('Rejeitar')
  await closed()
  server[0].status = 'applied'
  await press('Desfazer rejeição')
  await screen.findByText(/mudou em outro lugar/)
  expect(status()).toBe('applied')
  expect(calls).toEqual(['reject'])
})

it('fechar durante a aplicação não perde o Desfazer', async () => {
  let done = () => {}
  const real = vi.mocked(cardsApi.decide).getMockImplementation()!
  vi.mocked(cardsApi.decide).mockImplementationOnce(async (id, action) => { await new Promise<void>(r => { done = r }); return real(id, action) })
  open()
  await view()
  await press('Aprovar')
  fireEvent.click(screen.getByRole('button', { name: 'Fechar' }))
  await closed()
  await act(async () => done())
  await screen.findByText(/Melhoria aplicada/)
  await press('Desfazer aprovação')
  await waitFor(() => expect(status()).toBe('proposed'))
})

it('no máximo três para decidir; o resto e as já decididas ficam recolhidos', async () => {
  server = [1, 2, 3, 4, 5].map(n => proposal({ batch_id: A.slice(0, -1) + n, motivo: 'Pedido ' + n }))
  server.push(proposal({ batch_id: A.slice(0, -1) + 9, motivo: 'Antiga', status: 'applied' }))
  open()
  await button(/Pedido 1/)
  const folded = (name: string) => screen.getByText(name).closest('details')
  expect([folded('Pedido 3'), folded('Pedido 4')?.open, folded('Antiga')?.open]).toEqual([null, false, false])
  expect(screen.getByText('Mais 2')).toBeTruthy()
  expect(screen.getByText('Aplicada')).toBeTruthy()
})

it('um lote grande mostra as primeiras notas e recolhe o resto', async () => {
  server = [proposal({ total_itens: 5, itens: [1, 2, 3, 4, 5].map(n => item(n, 'Nota ' + n, [{ campo: 'Verso', tipo: 'campo', antes: '', depois: 'v' + n }])) })]
  open()
  const dialog = within(await view())
  expect((await dialog.findByText('Nota 3')).closest('details')).toBeNull()
  expect(dialog.queryByText('Nota 4')).toBeNull() // só é comparada ao abrir
  expect(dialog.getAllByText('Vazio')).toHaveLength(3)
  fireEvent.click(dialog.getByText('Mais 2 notas'))
  expect(await dialog.findByText('Nota 5')).toBeTruthy()
  expect(dialog.getAllByText('Vazio')).toHaveLength(5)
})

it.each([[new ApiError('HTTP 500', 500), /Não foi possível concluir/], [new ApiError('Uma nota mudou depois da proposta.', 409), /Uma nota mudou/]])(
  'o erro aparece junto dos botões, fora da área que rola: %s', async (failure, text) => {
    before = () => { throw failure }
    open()
    await view()
    await press('Aprovar')
    const alert = await screen.findByRole('alert')
    expect(alert.textContent).toMatch(text)
    expect(alert.closest('.ds-m-f')).toBeTruthy()
    expect(within(alert.closest<HTMLElement>('.ds-m-f')!).getByRole('button', { name: 'Aprovar' })).toBeTruthy()
  })

it('japonês é marcado como japonês no antes, no depois e no título', async () => {
  server = [proposal({ itens: [item(1, '猫', [{ campo: 'Exemplo', tipo: 'campo', antes: '猫がいる', depois: 'o gato' }])] })]
  open()
  const dialog = within(await view())
  expect((await dialog.findByText('猫', { selector: 'h3' })).lang).toBe('ja')
  expect(document.querySelector('del')!.closest('p')!.lang).toBe('ja')
  expect(document.querySelector('ins')!.closest('p')!.lang).toBe('')
})

it('formatação aparece legível, com o HTML original recolhido e só como texto', async () => {
  server = [proposal({ itens: [item(1, '<b>casa</b>', [{ campo: 'Verso', tipo: 'campo', antes: '', depois: '<b>lar</b>' }])] })]
  open()
  const dialog = await view()
  expect(await within(dialog).findByText('casa', { selector: 'h3' })).toBeTruthy()
  expect([...dialog.querySelectorAll('ins')].map(e => e.textContent)).toEqual(['lar'])
  fireEvent.click(within(dialog).getByText('Ver o HTML'))
  await waitFor(() => expect([...dialog.querySelectorAll('ins')].map(e => e.textContent)).toEqual(['lar', '<b>lar</b>']))
  expect(dialog.querySelector('b')).toBeNull()
})

it('vazio, erro e proposta que sumiu têm explicação e saída', async () => {
  server = []
  const { unmount } = open()
  expect(await screen.findByText('Nada para decidir agora')).toBeTruthy()
  unmount()
  vi.mocked(cardsApi.proposals).mockRejectedValueOnce(new Error())
  server = [proposal()]
  open()
  await press('Tentar de novo')
  await button(/Exemplos para os verbos/)
  server = []
  await view()
  expect(await screen.findByText('Esta proposta não está mais aqui')).toBeTruthy()
})

it('em Baralhos, a entrada mostra quantas esperam e uma falha nela não derruba a tela', async () => {
  const { unmount } = open('/kurisu/cards')
  await choose('Mais', 'Propostas da Kurisu (1)')
  await screen.findByRole('heading', { name: 'Propostas da Kurisu' })
  unmount()
  vi.mocked(cardsApi.proposals).mockRejectedValue(new Error())
  open('/kurisu/cards')
  await choose('Mais', 'Propostas da Kurisu')
})
