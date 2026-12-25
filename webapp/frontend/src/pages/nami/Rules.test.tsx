// @vitest-environment jsdom
// "Minhas regras" pelo shell de verdade, com a API simulada (spec 092, US 12): o que a pessoa vê, o que vai para o
// servidor e o Desfazer.

import { cleanup, configure, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { __resetToasts } from '../../design/headless/toast'
import { ShellRouter } from '../../design/test-router'
import { mockLayoutApis, mockMatchMedia } from '../../design/test-utils'
import { ApiError } from '../../lib/api'

vi.mock('./namiApi', async () => ({ namiApi: (await import('./testApi')).makeApi() }))
vi.mock('./rulesApi', () => ({ rulesApi: { list: vi.fn(), save: vi.fn(), remove: vi.fn(), undo: vi.fn() }, tipsApi: { list: vi.fn(), pause: vi.fn(), remove: vi.fn(), answer: vi.fn() } }))
vi.mock('../komi/komiApi', () => ({ komiApi: { search: vi.fn(async () => ({ matches: [] })), create: vi.fn() } }))

import { NamiShell } from './NamiShell'
import { namiApi } from './namiApi'
import { rulesApi, tipsApi, type Rules, type Tips } from './rulesApi'
import { resetApi, type TestApi } from './testApi'

const api = vi.mocked(rulesApi)
const tips = vi.mocked(tipsApi)
configure({ asyncUtilTimeout: 5000 })
vi.setConfig({ testTimeout: 30_000 })

const RULES: Rules = {
  regras: [
    { id: 'folga', nome: 'Folga por mês', valor: 300, texto: 'R$ 300,00 por mês', padrao: false },
    { id: 'gasto_dia_a_dia', nome: 'Gasto do dia a dia', valor: null, texto: 'pela média dos últimos meses', padrao: true },
    { id: 'ritmo', nome: 'Ritmo das dívidas', valor: 'equilibrado', texto: 'Equilibrado', padrao: true },
    { id: 'ordem', nome: 'Ordem das dívidas', valor: 'mais_cara', texto: 'Mais cara primeiro', padrao: true },
  ],
  protegidos: [{ id: 'p1', tipo: 'gasto_protegido', texto: 'Academia', valor: 120 }],
  conversa: [{ id: 'c1', tipo: 'conversa', texto: 'Uma ação por vez', valor: null }],
  historico: [{ undo_token: 'tok-velho', nome: 'Folga por mês', antes: '10% da renda', depois: 'R$ 300,00 por mês', quando: '2026-12-20T10:00:00-03:00' }],
}

const TIPS: Tips = {
  pausado: false,
  dicas: [1, 2, 3, 4].map((n) => ({ id: `d${n}`, texto: `Dica ${n}`, situacao: 'mês apertado', fonte: `Aula ${n}`, data: '2026-12-18T17:00:00-03:00' })),
  sugestao: { id: 's1', texto: 'Ritmo: Leve', motivo: 'Comece com um valor que cabe.', fonte: 'Aula 1', efeito: ['Extra para as dívidas: de R$ 480,00 para R$ 300,00 por mês'] },
}

beforeAll(() => { mockMatchMedia(false); mockLayoutApis() })
beforeEach(() => {
  resetApi(namiApi as unknown as TestApi)
  api.list.mockReset().mockResolvedValue(RULES)
  api.save.mockReset().mockResolvedValue({ changed: true, undo_token: 'tok-1' })
  api.remove.mockReset().mockResolvedValue({ changed: true, undo_token: 'tok-2' })
  tips.list.mockReset().mockResolvedValue(TIPS)
  for (const f of [tips.pause, tips.remove, tips.answer]) f.mockReset().mockResolvedValue({ changed: true, undo_token: 'tok-3' })
  api.undo.mockReset().mockResolvedValue({ changed: true })
})
afterEach(() => { cleanup(); __resetToasts(); localStorage.clear(); sessionStorage.clear() })

const start = (hash = '#minhas-regras') => {
  window.location.hash = hash
  const user = userEvent.setup()
  render(<ShellRouter base="/nami"><NamiShell /></ShellRouter>)
  return user
}

describe('Minhas regras', () => {
  it('muda a folga e desfaz', async () => {
    const user = start()
    await user.click(await screen.findByRole('button', { name: 'Mudar Folga por mês' }))
    const field = screen.getByLabelText('Por mês')
    await user.clear(field)
    await user.type(field, '450,50')
    await user.click(screen.getByRole('button', { name: 'Salvar' }))
    await waitFor(() => expect(api.save).toHaveBeenCalledWith({ tipo: 'folga', valor: 450.5 }))
    await user.click(await screen.findByRole('button', { name: 'Desfazer' }))
    await waitFor(() => expect(api.undo).toHaveBeenCalledWith('tok-1'))
  })

  it('troca o ritmo por escolha, sem digitar', async () => {
    const user = start()
    await user.click(await screen.findByRole('button', { name: 'Mudar Ritmo das dívidas' }))
    await user.click(screen.getByRole('button', { name: 'Leve' }))
    await user.click(screen.getByRole('button', { name: 'Salvar' }))
    await waitFor(() => expect(api.save).toHaveBeenCalledWith({ tipo: 'ritmo', texto: 'leve' }))
  })

  it('cria uma instrução de conversa; o erro do servidor fica no formulário e o texto não se perde', async () => {
    api.save.mockRejectedValueOnce(new ApiError('São no máximo 10. Tire uma antes de criar outra.', 400))
    const user = start()
    await user.click(await screen.findByRole('button', { name: 'Nova instrução' }))
    await user.click(screen.getByRole('button', { name: 'Na conversa' }))
    await user.type(screen.getByLabelText('Como você prefere?'), 'Fale curto')
    await user.click(screen.getByRole('button', { name: 'Salvar' }))
    expect(await screen.findByText(/São no máximo 10/)).toBeTruthy()
    await user.click(screen.getByRole('button', { name: 'Salvar' }))
    await waitFor(() => expect(api.save).toHaveBeenLastCalledWith({ tipo: 'conversa', texto: 'Fale curto', id: '' }))
    expect(api.save).toHaveBeenCalledTimes(2)
  })

  it('tira uma instrução e oferece desfazer', async () => {
    const user = start()
    await user.click(await screen.findByRole('button', { name: 'Tirar: Academia' }))
    await waitFor(() => expect(api.remove).toHaveBeenCalledWith('p1'))
    expect(await screen.findByRole('button', { name: 'Desfazer' })).toBeTruthy()
  })

  it('o histórico começa recolhido e desfaz uma mudança antiga', async () => {
    const user = start()
    await user.click(await screen.findByRole('button', { name: 'Últimas mudanças' }))
    await user.click(await screen.findByRole('button', { name: /^Desfazer: Folga por mês/ }))
    await waitFor(() => expect(api.undo).toHaveBeenCalledWith('tok-velho'))
  })

  it('sem rede, mostra o erro com "tentar de novo"', async () => {
    api.list.mockRejectedValueOnce(new Error('x'))
    const user = start()
    await user.click(await screen.findByRole('button', { name: /tentar/i }))
    expect(await screen.findByRole('button', { name: 'Mudar Folga por mês' })).toBeTruthy()
  })

  it('volta uma regra à escolha da Nami pelo formulário, só quando a pessoa tinha escolhido', async () => {
    const user = start()
    await user.click(await screen.findByRole('button', { name: 'Mudar Ordem das dívidas' }))
    expect(screen.queryByRole('button', { name: 'Deixar a Nami escolher' })).toBeNull()
    await user.click(screen.getByRole('button', { name: 'Cancelar' }))
    await user.click(await screen.findByRole('button', { name: 'Mudar Folga por mês' }))
    await user.click(screen.getByRole('button', { name: 'Deixar a Nami escolher' }))
    await waitFor(() => expect(api.remove).toHaveBeenCalledWith('folga'))
  })
})

describe('Revisão 1', () => {
  it('cada regra tem a explicação à vista, sem abrir nada', async () => {
    start()
    for (const hint of ['Quanto fica livre todo mês, fora das dívidas.', 'Mercado, transporte e o resto que varia.', 'Quanto da sobra vai para as dívidas.', 'Qual dívida recebe o extra antes.'])
      expect(await screen.findByText(hint)).toBeTruthy()
  })

  it('ritmo personalizado: explica, pede a escolha e não manda "personalizado" para o servidor', async () => {
    api.list.mockResolvedValue({ ...RULES, regras: RULES.regras.map((r) => (r.id === 'ritmo' ? { ...r, valor: 'personalizado', texto: 'Personalizado', padrao: false } : r)) })
    const user = start()
    await user.click(await screen.findByRole('button', { name: 'Mudar Ritmo das dívidas' }))
    expect(screen.getByText(/Hoje vale o valor que você escolheu/)).toBeTruthy()
    await user.click(screen.getByRole('button', { name: 'Salvar' }))
    expect(await screen.findByText('Escolha uma opção para trocar.')).toBeTruthy()
    expect(api.save).not.toHaveBeenCalled()
    await user.click(screen.getByRole('button', { name: 'Leve' }))
    await user.click(screen.getByRole('button', { name: 'Salvar' }))
    await waitFor(() => expect(api.save).toHaveBeenCalledWith({ tipo: 'ritmo', texto: 'leve' }))
  })

  it('desfazer pelo histórico recolhe o aviso anterior, e a mesma ação não é oferecida de novo', async () => {
    api.list.mockResolvedValue({ ...RULES, historico: [{ ...RULES.historico[0], undo_token: 'tok-2' }] })
    const user = start()
    await user.click(await screen.findByRole('button', { name: 'Tirar: Academia' }))
    expect(await screen.findByRole('button', { name: 'Desfazer' })).toBeTruthy()
    await user.click(screen.getByRole('button', { name: 'Últimas mudanças' }))
    await user.click(await screen.findByRole('button', { name: /^Desfazer: Folga por mês/ }))
    await screen.findByText('Mudança desfeita')
    expect(screen.queryByRole('button', { name: 'Desfazer' })).toBeNull()
    expect(sessionStorage.length ? JSON.stringify({ ...sessionStorage }) : '').not.toContain('tok-2')
  })

  it('no Início, a ideia da semana vem depois de pagar e de lançar', async () => {
    start('#inicio')
    const idea = await screen.findByText('Uma ideia para esta semana')
    const before = (el: Element) => !!(el.compareDocumentPosition(idea) & Node.DOCUMENT_POSITION_FOLLOWING)
    expect(before(screen.getByRole('heading', { name: 'Lançar' }))).toBe(true)
    for (const pay of screen.queryAllByRole('button', { name: 'Paguei' })) expect(before(pay)).toBe(true)
  })
})

describe('Dicas e sugestão da semana', () => {
  it('mostra três dicas com a fonte, tira uma com Desfazer e pausa a leitura', async () => {
    const user = start()
    expect(await screen.findByText('Dica 3')).toBeTruthy()
    expect(screen.queryByText('Dica 4')).toBeNull()
    expect(screen.getByText(/da nota “Aula 1”/)).toBeTruthy()
    await user.click(screen.getByRole('button', { name: 'Tirar dica: Dica 1' }))
    await waitFor(() => expect(tips.remove).toHaveBeenCalledWith('d1'))
    await user.click(await screen.findByRole('button', { name: 'Desfazer' }))
    await waitFor(() => expect(api.undo).toHaveBeenCalledWith('tok-3'))
    await user.click(screen.getByRole('switch', { name: 'Procurar dicas toda semana' }))
    await waitFor(() => expect(tips.pause).toHaveBeenCalledWith(true))
  })

  it('no Início, um cartão com o efeito; só "Aplicar" aplica', async () => {
    const user = start('#inicio')
    expect(await screen.findByText(/de R\$ 480,00 para R\$ 300,00/)).toBeTruthy()
    expect(tips.answer).not.toHaveBeenCalled()
    await user.click(screen.getByRole('button', { name: 'Aplicar' }))
    await waitFor(() => expect(tips.answer).toHaveBeenCalledWith('s1', true))
  })

  it('sem sugestão, ou com erro ao buscar, o Início não mostra o cartão', async () => {
    tips.list.mockRejectedValue(new Error('x'))
    start('#inicio')
    expect(await screen.findByRole('heading', { name: 'Lançar' })).toBeTruthy()
    expect(screen.queryByText('Uma ideia para esta semana')).toBeNull()
  })
})
