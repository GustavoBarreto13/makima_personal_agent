// @vitest-environment jsdom
// As telas da Nami (cartões, recorrentes, resumo, contas, orçamentos, parcelamentos, empréstimos, lista de compras)
// pelo shell de verdade, com a API simulada: o que o usuário vê e o que cada ação manda para o servidor.

import type { BankLoan } from './types'
import { ApiError } from '../../lib/api'
import { todayISO } from '../../design/core/format'
import { ShellRouter } from '../../design/test-router'
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, configure, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { mockLayoutApis, mockMatchMedia, setMockWidth } from '../../design/test-utils'
import { __resetToasts } from '../../design/headless/toast'

vi.mock('./namiApi', async () => ({ namiApi: (await import('./testApi')).makeApi() }))
vi.mock('../komi/komiApi', () => ({ komiApi: { search: vi.fn(async () => ({ matches: [] })), create: vi.fn() } }))

import { NamiShell } from './NamiShell'
import { namiApi } from './namiApi'
import { resetApi, type TestApi } from './testApi'

const api = namiApi as unknown as TestApi
// Montar o shell inteiro passa de 1 s numa máquina ocupada: a espera padrão falharia sem haver defeito.
configure({ asyncUtilTimeout: 5000 })
vi.setConfig({ testTimeout: 30_000 })

beforeAll(() => { mockMatchMedia(false); mockLayoutApis() })
beforeEach(() => resetApi(api))
afterEach(() => { cleanup(); __resetToasts(); localStorage.clear(); sessionStorage.clear(); setMockWidth(1200); document.documentElement.removeAttribute('data-ds-theme') })

const open = (hash: string) => {
  window.location.hash = hash
  const user = userEvent.setup()
  render(<ShellRouter base="/nami"><NamiShell /></ShellRouter>)
  return user
}
const dialog = (name: string | RegExp) => screen.findByRole('dialog', { name })
const DATE = expect.stringMatching(/^\d{4}-\d{2}-\d{2}$/)

describe('Cartões', () => {
  it('mostra a dívida e o limite usado, e abre uma aba por fatura (a atual selecionada)', async () => {
    const user = open('#cartoes')
    await user.click(await screen.findByRole('button', { name: 'Abrir faturas do Nubank' }))
    expect(await screen.findByRole('tab', { name: 'Set/26' })).toBeTruthy()
    expect(screen.getByRole('tab', { name: 'Out/26 · atual' }).getAttribute('aria-selected')).toBe('true')
    expect(screen.getByText('iFood')).toBeTruthy()
    expect(screen.getByText(/· parcela$/)).toBeTruthy()            // a compra parcelada vem marcada
  })

  it('"Pagar fatura" sugere o valor da fatura mais antiga em aberto e sai da conta vinculada', async () => {
    const user = open('#cartoes')
    await user.click(await screen.findByRole('button', { name: 'Abrir faturas do Nubank' }))
    await user.click(await screen.findByRole('button', { name: 'Pagar fatura' }))
    const d = await dialog('Pagar fatura do Nubank')
    expect((within(d).getByLabelText('Valor pago') as HTMLInputElement).value).toBe('640,00')   // a atrasada de setembro
    await user.click(within(d).getByRole('button', { name: 'Pagar' }))
    await waitFor(() => expect(api.payCardBill).toHaveBeenCalledWith('c1', 640, { data: DATE, fromAccount: 'Itaú' }))
  })

  it('novo cartão: valida o limite e cadastra com os 5 campos', async () => {
    const user = open('#cartoes')
    await user.click(await screen.findByRole('button', { name: 'Novo cartão' }))
    const d = await dialog('Novo cartão')
    await user.type(within(d).getByLabelText('Nome'), 'Inter')
    await user.click(within(d).getByRole('button', { name: 'Salvar' }))
    expect(await within(d).findByText('Informe o limite do cartão.')).toBeTruthy()
    expect(api.createCard).not.toHaveBeenCalled()
    await user.type(within(d).getByLabelText('Limite'), '2000')
    await user.click(within(d).getByRole('button', { name: 'Salvar' }))
    await waitFor(() => expect(api.createCard).toHaveBeenCalledWith({ name: 'Inter', account_name: 'Itaú', limite: 2000, closing_day: 6, due_day: 13 }))
  })
})

describe('Recorrentes', () => {
  it('agrupa em Entradas → Contas fixas → Assinaturas', async () => {
    open('#recorrentes')
    await screen.findByText('Freela')
    const headings = screen.getAllByRole('heading', { level: 3 }).map((h) => h.textContent?.replace(/\d+$/, '').trim())
    expect(headings).toEqual(['Entradas', 'Contas fixas', 'Assinaturas'])
    expect(screen.getByText('Recebida')).toBeTruthy()              // salário já entrou
    expect(screen.getByText('Atrasada')).toBeTruthy()              // internet
  })

  it('"Recebi" confirma a entrada com o valor real', async () => {
    const user = open('#recorrentes')
    await user.click(await screen.findByRole('button', { name: 'Recebi' }))
    const d = await dialog('Receber Freela')
    await user.click(within(d).getByRole('button', { name: 'Recebi' }))
    await waitFor(() => expect(api.paySubscription).toHaveBeenCalledWith('r2', { valor: 800, data: DATE, conta: undefined }))
  })

  it('novo recorrente: conta fixa com vencimento calculado e sem lançar sozinho', async () => {
    const user = open('#recorrentes')
    await user.click(await screen.findByRole('button', { name: 'Novo recorrente' }))
    const d = await dialog('Novo recorrente')
    await user.type(within(d).getByLabelText('Nome'), 'Condomínio')
    await user.type(within(d).getByLabelText('Valor esperado'), '450')
    const day = within(d).getByLabelText('Dia do mês')
    await user.clear(day)
    await user.type(day, '10')
    await user.click(within(d).getByRole('button', { name: 'Salvar' }))
    await waitFor(() => expect(api.createSubscription).toHaveBeenCalledTimes(1))
    expect(api.createSubscription.mock.calls[0][0]).toMatchObject({
      name: 'Condomínio', valor: 450, ciclo: 'mensal', conta: 'Itaú', kind: 'conta_fixa', categoria: 'Moradia', auto_lancar: false,
      next_billing_day: 10, next_billing: expect.stringMatching(/^\d{4}-\d{2}-10$/),
    })
  })

  it('salário passa ao quinto dia útil: a data fica com o servidor e o Desfazer volta ao dia fixo', async () => {
    const user = open('#recorrentes')
    await user.click(await screen.findByRole('button', { name: 'Editar Salário' }))
    const d = await dialog('Editar Salário')
    await user.click(within(d).getByRole('button', { name: 'Dia útil' }))
    expect(await within(d).findByText(/quinta-feira, 7 de janeiro/)).toBeTruthy()
    await user.click(within(d).getByRole('button', { name: 'Salvar' }))
    await waitFor(() => expect(api.updateSubscription).toHaveBeenCalledTimes(1))
    expect(api.updateSubscription.mock.calls[0][1]).toMatchObject({ dia_util: 5 })
    expect(api.updateSubscription.mock.calls[0][1]).not.toHaveProperty('next_billing')
    await user.click(await screen.findByRole('button', { name: /Desfazer/ }))
    await waitFor(() => expect(api.updateSubscription).toHaveBeenCalledTimes(2))
    expect(api.updateSubscription.mock.calls[1][1]).toMatchObject({ dia_util: 0, next_billing_day: 5 })
  })

  it('entrada recorrente só aceita conta (não cartão) e vira kind "renda"', async () => {
    const user = open('#recorrentes')
    await user.click(await screen.findByRole('button', { name: 'Novo recorrente' }))
    const d = await dialog('Novo recorrente')
    await user.click(within(d).getByRole('button', { name: /Entrada/ }))
    const options = within(within(d).getByLabelText('Cai em')).getAllByRole('option').map((o) => o.textContent)
    expect(options).toEqual(['Escolha…', 'Itaú', 'NuConta'])      // sem o Nubank
  })
})

describe('Resumo', () => {
  it('mostra a retrospectiva com o patrimônio real e alterna despesas × entradas', async () => {
    const user = open('#resumo')
    expect(await screen.findByText('Seu dinheiro no ano')).toBeTruthy()
    expect(screen.getByText(/Patrimônio líquido hoje/)).toBeTruthy()
    expect(api.getStats).toHaveBeenCalledWith(expect.any(Number))
    expect(screen.getByText('Gastos por mês')).toBeTruthy()
    await user.click(screen.getByRole('button', { name: 'Entradas' }))
    expect(screen.getByText('Entradas por mês')).toBeTruthy()
  })
})

describe('Contas', () => {
  it('mostra o saldo real, a dívida dos cartões e o patrimônio líquido', async () => {
    open('#contas')
    expect(await screen.findAllByText(/4\.120,35/)).not.toHaveLength(0)
    expect(screen.getByText(/2\.279,45/)).toBeTruthy()             // 4.120,35 − 1.840,90
  })

  it('nova conta exige nome e cadastra com saldo inicial', async () => {
    const user = open('#contas')
    await user.click(await screen.findByRole('button', { name: 'Nova conta' }))
    const d = await dialog('Nova conta')
    await user.click(within(d).getByRole('button', { name: 'Salvar' }))
    expect(await within(d).findByText(/Dê um nome à conta/)).toBeTruthy()
    await user.type(within(d).getByLabelText('Nome'), 'Carteira')
    await user.type(within(d).getByLabelText('Saldo inicial'), '150')
    await user.click(within(d).getByRole('button', { name: 'Salvar' }))
    await waitFor(() => expect(api.createAccount).toHaveBeenCalledWith({ name: 'Carteira', type: 'corrente', balance_inicial: 150 }))
  })
})

describe('Orçamentos', () => {
  it('lê os envelopes do servidor e destaca quem estourou (a tela antiga ficava sempre vazia)', async () => {
    open('#orcamentos')
    expect(await screen.findByText('Estourou')).toBeTruthy()
    expect(screen.getByText(/restam .*187,60/)).toBeTruthy()
    expect(screen.getByText(/estourou .*62,00/)).toBeTruthy()
  })

  it('novo limite não oferece categorias que já têm limite', async () => {
    const user = open('#orcamentos')
    await screen.findByText('Estourou')                              // espera carregar: o botão do carregamento é trocado
    await user.click(screen.getByRole('button', { name: 'Novo limite' }))
    const d = await dialog('Novo limite')
    expect(within(within(d).getByLabelText('Categoria')).getAllByRole('option').map((o) => o.textContent)).toEqual(['Moradia', 'Educação'])
    await user.type(within(d).getByLabelText('Limite do mês'), '300')
    await user.click(within(d).getByRole('button', { name: 'Salvar' }))
    await waitFor(() => expect(api.createBudget).toHaveBeenCalledWith({ month: expect.stringMatching(/^\d{4}-\d{2}$/), categoria: 'Moradia', limite: 300 }))
  })

  it('remover pede confirmação e o Desfazer recria o limite', async () => {
    // Como no servidor: depois de removido, o limite some da lista (o Desfazer confere isso antes de recriar).
    api.deleteBudget.mockImplementationOnce(async () => { api.getBudgets.mockResolvedValue({ month: '2026-10', envelopes: [] }); return { status: 'ok' } })
    const user = open('#orcamentos')
    await user.click(await screen.findByRole('button', { name: 'Remover limite de Lazer' }))
    await user.click(await screen.findByRole('button', { name: 'Remover' }))
    await waitFor(() => expect(api.deleteBudget).toHaveBeenCalledWith(expect.any(String), 'Lazer'))
    await user.click(await screen.findByRole('button', { name: /Desfazer/ }))
    await waitFor(() => expect(api.createBudget).toHaveBeenCalledWith({ month: expect.any(String), categoria: 'Lazer', limite: 400 }))
  })
})

describe('Parcelamentos', () => {
  it('lista a compra, mostra a linha do tempo e cancela só o que falta (com confirmação)', async () => {
    const user = open('#parcelamentos')
    await user.click(await screen.findByText('TV 55"'))
    const d = await dialog('TV 55"')
    expect(await within(d).findByText(/Parcela 1 de 10/)).toBeTruthy()
    await user.click(within(d).getByRole('button', { name: 'Cancelar o que falta' }))
    await user.click(await screen.findByRole('button', { name: 'Cancelar parcelas' }))
    await waitFor(() => expect(api.cancelInstallment).toHaveBeenCalledWith('g1'))
  })
})

describe('Empréstimos', () => {
  it('registra a parcela e simula a quitação', async () => {
    const user = open('#emprestimos')
    await user.click(await screen.findByRole('button', { name: 'Simular' }))
    const d = await dialog('Simular: Carro Onix')
    await user.click(within(d).getByRole('button', { name: 'Simular' }))
    expect(await within(d).findByText(/economiza R\$ 9\.100,00/)).toBeTruthy()
    expect(api.simulatePayoff).toHaveBeenCalledWith('l1')
    const fechar = within(d).getAllByRole('button', { name: 'Fechar' })
    await user.click(fechar[fechar.length - 1])                    // o do rodapé (o X do cabeçalho tem o mesmo nome)
    await user.click(screen.getByRole('button', { name: 'Paguei a parcela' }))
    await waitFor(() => expect(api.payDebt).toHaveBeenCalledWith({ tipo: 'emprestimo', debt_id: 'l1', valor: 1150 }))
  })

  it('aba "Entre pessoas": quem me deve e registrar parcela recebida', async () => {
    const user = open('#emprestimos')
    await user.click(await screen.findByRole('tab', { name: 'Entre pessoas' }))
    expect(await screen.findByText('Ana')).toBeTruthy()
    expect(screen.getByText('Me devem')).toBeTruthy()
    await user.click(screen.getByRole('button', { name: 'Recebi parcela' }))
    await waitFor(() => expect(api.payPersonalLoanInstallment).toHaveBeenCalledWith('pl1'))
  })
})

describe('Lista de compras', () => {
  it('adiciona itens numa frase, marca no carrinho na hora e finaliza no cartão', async () => {
    const user = open('#lista-compras')
    expect(await screen.findByText('Arroz')).toBeTruthy()
    await user.type(screen.getByLabelText('Adicionar itens à lista'), 'pão, ovos')
    await user.click(screen.getByRole('button', { name: 'Adicionar' }))
    await waitFor(() => expect(api.addShoppingItems).toHaveBeenCalledWith('sl1', 'pão, ovos'))

    await user.click(screen.getByRole('button', { name: 'Colocar Arroz no carrinho' }))
    expect(await screen.findByText(/2 de 2 no carrinho/)).toBeTruthy()        // otimista: sem esperar o servidor
    expect(api.updateShoppingItem).toHaveBeenCalledWith('it1', { checked: true })

    await user.click(screen.getByRole('button', { name: 'Finalizar compra' }))
    const d = await dialog('Finalizar compra')
    await user.selectOptions(within(d).getByLabelText('Pago com'), 'card:c1')
    await user.click(within(d).getByRole('button', { name: 'Lançar gasto' }))
    await waitFor(() => expect(api.finishShopping).toHaveBeenCalledWith('sl1', { valor_total: 64, card_id: 'c1' }))
  })

  it('se o servidor recusar o item marcado, a tela volta ao que era', async () => {
    api.updateShoppingItem.mockRejectedValue(new Error('offline'))
    const user = open('#lista-compras')
    await user.click(await screen.findByRole('button', { name: 'Colocar Arroz no carrinho' }))
    expect(await screen.findByText('Não foi possível marcar o item.')).toBeTruthy()
    await waitFor(() => expect(screen.getByText(/1 de 2 no carrinho/)).toBeTruthy())
  })
})

describe('Minhas dívidas (US 10)', () => {
  // Dados inventados: um empréstimo com parcela neste mês e quatro dívidas no total.
  const month = todayISO().slice(0, 7)
  const base = { tipo: 'emprestimo', saldo: 1000, valor_por_mes: 100, taxa_juros_mensal: 0.02, taxa_estimada: false, situacao: 'em_dia', atrasada: false, dias_atraso: 0 }
  const names = ['Moto', 'Curso', 'Sofá', 'Notebook']
  const debts = names.map((name, i) => ({ ...base, id: `d${i}`, name, proximo_vencimento: i === 0 ? `${month}-28` : '2099-01-10' }))
  const overview = { total_devido: 4000, total_por_mes: 400, data_termino_ritmo_atual: '2028-06', cobre_juros_ritmo_atual: true, tem_atrasada: false, proximo_marco: null, plano_ativo: null, dividas: debts }
  const pace = (id: string, nome: string, marcado: boolean) => ({ id, nome, marcado, valor_por_mes: 500, sobra_com_folga: 900, juros_total: 100, data_termino: '2027-11' })
  const plan = { capacidade: { renda: 5000 }, precisa_gasto_dia_a_dia: false, valor_possivel_oferecer: 0, comparacao_ordens: { economia_juros_mais_cara: 50 }, ritmos: [pace('leve', 'Leve', false), pace('equilibrado', 'Equilibrado', true), pace('rapido', 'Rápido', false)] }
  const start = () => {
    vi.mocked(api.getDebts).mockResolvedValue(overview as never)
    vi.mocked(api.getDebtPlan).mockResolvedValue(plan as never)
    vi.mocked(api.saveDebtPlan).mockResolvedValue({ undo_token: 'tok-plan' } as never)
    return open('#dividas')
  }

  it('mostra um passo só, três dívidas à vista e o resto recolhido', async () => {
    const user = start()
    expect(await screen.findByRole('heading', { name: 'O passo de agora' })).toBeTruthy()
    expect(screen.getAllByRole('button', { name: 'Paguei' })).toHaveLength(1)
    expect(screen.queryByText('Notebook')).toBeNull()
    await user.click(screen.getByRole('button', { name: 'Ver todas (4)' }))
    expect(screen.getByText('Notebook')).toBeTruthy()
  })

  it('começa no ritmo já marcado e desfaz', async () => {
    const user = start()
    await user.click(await screen.findByRole('button', { name: 'Começar no Equilibrado' }))
    await waitFor(() => expect(api.saveDebtPlan).toHaveBeenCalledWith({ ritmo: 'equilibrado', ordem: 'mais_cara' }))
    await user.click(await screen.findByRole('button', { name: /^Desfazer · Plano Equilibrado/ }))   // a linha da tela, não o aviso
    await waitFor(() => expect(api.undoDebt).toHaveBeenCalledWith('tok-plan'))
  })

  it('um destaque por vez: com passo de agora, "Começar" fica discreto', async () => {
    start()
    const begin = await screen.findByRole('button', { name: 'Começar no Equilibrado' })
    expect(begin.className).not.toContain('ds-primary')
    expect(screen.getByRole('button', { name: 'Paguei' }).className).toContain('ds-primary')
  })

  it('sem ritmo que caiba, diz o mínimo que faz a dívida cair e leva à proposta (FR-068)', async () => {
    vi.mocked(api.getDebts).mockResolvedValue(overview as never)
    vi.mocked(api.getDebtPlan).mockResolvedValue({ ...plan, ritmos: [], nao_cabe_no_orcamento: true, minimo_total_mes: 1275, valor_possivel_oferecer: 750 } as never)
    const user = open('#dividas')
    expect(await screen.findByText(/pelo menos R\$ 1\.275,00/)).toBeTruthy()
    await user.click(screen.getByRole('button', { name: 'Comparar uma proposta' }))
    expect(await dialog('Comparar uma proposta')).toBeTruthy()
  })

  it('dívida cara com ritmos também convida a renegociar (FR-070)', async () => {
    vi.mocked(api.getDebts).mockResolvedValue(overview as never)
    vi.mocked(api.getDebtPlan).mockResolvedValue({ ...plan, renegociar_recomendado: true, valor_possivel_oferecer: 1320 } as never)
    open('#dividas')
    expect(await screen.findByText(/até R\$ 1\.320,00 por mês/)).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Comparar uma proposta' })).toBeTruthy()
  })

  const payoff = async (user: ReturnType<typeof start>) => {
    vi.mocked(api.payDebt).mockResolvedValue({ undo_token: 'tok-q', quitou: true, valor_liberado_mensal: 100, proxima_divida: { id: 'd1', tipo: 'emprestimo', name: 'Curso' } } as never)
    await user.click(await screen.findByRole('button', { name: 'Paguei' }))
    await user.click(within(await dialog('Pagar Moto')).getByRole('button', { name: 'Paguei' }))
    return screen.findByRole('button', { name: 'Passar para ela' })
  }

  it('"Passar para ela" sem plano cria um com o valor liberado, com Desfazer', async () => {
    const user = start()
    await user.click(await payoff(user))
    await waitFor(() => expect(api.saveDebtPlan).toHaveBeenCalledWith({ ritmo: 'personalizado', ordem: 'mais_cara', extra_mensal: 100 }))
    expect((await screen.findAllByRole('button', { name: /^Desfazer · .*passam para Curso/ })).length).toBeGreaterThan(0)
  })

  it('se o valor sozinho não cobre os juros, explica e oferece os ritmos', async () => {
    const user = start()
    const pass = await payoff(user)
    vi.mocked(api.saveDebtPlan).mockRejectedValueOnce(new ApiError('não cobre', 400))
    await user.click(pass)
    expect(await screen.findByRole('button', { name: 'Ver os ritmos' })).toBeTruthy()
  })
})

describe('Desconto em folha (FR-050)', () => {
  it('na lista diz que já sai do salário e não pede "Paguei a parcela"', async () => {
    const { loans } = (await (api.getLoans as unknown as () => Promise<unknown>)()) as { loans: BankLoan[] }
    vi.mocked(api.getLoans).mockResolvedValue({ loans: loans.slice(0, 1).map((l) => ({ ...l, desconto_folha: true })) } as never)
    open('#emprestimos')
    expect(await screen.findByText(/já sai do salário/)).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Paguei a parcela' })).toBeNull()
  })

  it('no cadastro, "Já sai do salário" esconde a conta', async () => {
    const user = open('#emprestimos')
    await user.click(await screen.findByRole('button', { name: 'Novo empréstimo' }))
    const d = await dialog('Novo empréstimo')
    expect(within(d).getByLabelText(/Conta que paga/)).toBeTruthy()
    await user.click(within(d).getByRole('button', { name: 'Já sai do salário' }))
    expect(within(d).queryByLabelText(/Conta que paga/)).toBeNull()
  })

  it('na edição, sai da folha escolhendo a conta e o Desfazer usa o recibo do servidor', async () => {
    const { loans } = (await (api.getLoans as unknown as () => Promise<unknown>)()) as { loans: BankLoan[] }
    vi.mocked(api.getLoans).mockResolvedValue({ loans: [{ ...loans[0], desconto_folha: true, conta: 'Folha de pagamento' }] } as never)
    vi.mocked(api.updateLoan).mockResolvedValue({ status: 'ok', undo_token: 'tok-l' } as never)
    const user = open('#emprestimos')
    await user.click(await screen.findByRole('button', { name: 'Editar Carro Onix' }))
    const d = await dialog('Editar empréstimo')
    expect(within(d).queryByLabelText(/Conta que paga/)).toBeNull()
    await user.click(within(d).getByRole('button', { name: 'Sai da conta' }))
    expect(within(d).getByText('As parcelas que já saíram do salário contam como pagas.')).toBeTruthy()
    // Contrato sem conta: precisa escolher de qual conta a parcela sai.
    await user.click(within(d).getByRole('button', { name: 'Salvar' }))
    expect(await within(d).findByText('Escolha a conta que paga.')).toBeTruthy()
    expect(api.updateLoan).not.toHaveBeenCalled()
    await user.selectOptions(within(d).getByLabelText(/Conta que paga/), 'Itaú')
    await user.click(within(d).getByRole('button', { name: 'Salvar' }))
    await waitFor(() => expect(api.updateLoan).toHaveBeenCalledWith('l1', expect.objectContaining({ desconto_folha: false, conta: 'Itaú' })))
    await user.click(await screen.findByRole('button', { name: /Desfazer/ }))
    await waitFor(() => expect(api.undoDebt).toHaveBeenCalledWith('tok-l'))
    expect(api.updateLoan).toHaveBeenCalledTimes(1)
  })
})
