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
vi.mock('./rulesApi', () => ({ rulesApi: { list: vi.fn(), save: vi.fn(), remove: vi.fn(), undo: vi.fn() } }))
vi.mock('../komi/komiApi', () => ({ komiApi: { search: vi.fn(async () => ({ matches: [] })), create: vi.fn() } }))

import { NamiShell } from './NamiShell'
import { namiApi } from './namiApi'
import { rulesApi, type Rules } from './rulesApi'
import { resetApi, type TestApi } from './testApi'

const api = vi.mocked(rulesApi)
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

beforeAll(() => { mockMatchMedia(false); mockLayoutApis() })
beforeEach(() => {
  resetApi(namiApi as unknown as TestApi)
  api.list.mockReset().mockResolvedValue(RULES)
  api.save.mockReset().mockResolvedValue({ changed: true, undo_token: 'tok-1' })
  api.remove.mockReset().mockResolvedValue({ changed: true, undo_token: 'tok-2' })
  api.undo.mockReset().mockResolvedValue({ changed: true })
})
afterEach(() => { cleanup(); __resetToasts(); localStorage.clear(); sessionStorage.clear() })

const start = () => {
  window.location.hash = '#minhas-regras'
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

  it('tira uma instrução e oferece desfazer; só regra mudada volta ao padrão', async () => {
    const user = start()
    await user.click(await screen.findByRole('button', { name: 'Tirar: Academia' }))
    await waitFor(() => expect(api.remove).toHaveBeenCalledWith('p1'))
    expect(await screen.findByRole('button', { name: 'Desfazer' })).toBeTruthy()
    expect(screen.getAllByRole('button', { name: /para a escolha da Nami$/ })).toHaveLength(1)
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
})
