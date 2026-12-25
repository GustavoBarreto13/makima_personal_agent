// Regras de "Minhas dívidas": qual é o passo de agora e o que as frases dizem. Dados inventados.
import { describe, expect, it } from 'vitest'
import { debtDetail, lateText, nextStep } from './debts'
import type { Debt, DebtsOverview } from '../types'

const debt = (p: Partial<Debt>): Debt => ({ id: 'x', tipo: 'emprestimo', name: 'Moto', saldo: 1000, valor_por_mes: 500, taxa_juros_mensal: 0.02, taxa_estimada: false, situacao: 'em_dia', atrasada: false, dias_atraso: 0, ...p })
const card = debt({ id: 'c', tipo: 'cartao', name: 'Azul', saldo: 1800, valor_por_mes: 1800, situacao: 'atrasada', atrasada: true, dias_atraso: 11, faturas_atrasadas: [{ invoice_id: '2026-12', due: '2026-12-13', restante: 1800, dias_atraso: 11 }] })
const view = (dividas: Debt[], plano = false) => ({ dividas, plano_ativo: plano ? { proxima_divida: { id: 'c', tipo: 'cartao', name: 'Azul', valor_mes: 480, extra_mes: 480 } } : null }) as unknown as DebtsOverview
const money = (v: number) => `R$ ${v}`
const TODAY = '2026-12-24'

describe('nextStep', () => {
  it('põe o cartão atrasado antes da parcela, com a fatura inteira quando não há plano', () => {
    expect(nextStep(view([debt({ proximo_vencimento: '2026-12-28' }), card]), TODAY)).toMatchObject({ why: 'late', pay: { id: 'c', valor: 1800 } })
  })
  it('com plano, sugere só a parte combinada e, depois de paga, segue para a parcela', () => {
    const loan = debt({ proximo_vencimento: '2026-12-28' })
    expect(nextStep(view([{ ...card, parte_mes_restante: 480 }, loan], true), TODAY)?.pay.valor).toBe(480)
    // paga por qualquer tela (inclusive Cartões): o servidor zera a parte que falta
    expect(nextStep(view([{ ...card, parte_mes_restante: 0 }, loan], true), TODAY)).toMatchObject({ why: 'installment', pay: { id: 'x', valor: 500 } })
  })
  it('não inventa passo quando a parcela do mês já foi paga', () => {
    expect(nextStep(view([debt({ proximo_vencimento: '2027-01-28' })]), TODAY)).toBeNull()
  })
})
describe('frases', () => {
  it('chama o custo do atraso de estimativa e não mostra a fatura inteira como mensal', () => {
    expect(lateText(1, { dias_atraso: 1, taxa_usada_mensal: 0.145, taxa_estimada: true, custo_acumulado: 1, custo_por_dia: 8, custo_por_mes: 240 }, money)).toBe('Atrasada há 1 dia. Estimativa: cerca de R$ 8 por dia, pela taxa média do mercado.')
    expect(debtDetail(card, TODAY, money)).toBe('atrasada há 11 dias')
  })
  it('com plano, mostra a parte do mês e diz quando ela já foi paga', () => {
    expect(debtDetail({ ...card, parte_mes_plano: 480, mes_quitado: true }, TODAY, money, true)).toBe('R$ 480 por mês · a parte deste mês já foi paga · atrasada há 11 dias')
  })
  it('desconto em folha mostra a parcela, mas nunca vira um passo', () => {
    const payroll = debt({ situacao: 'desconto_folha', desconto_folha: true, parte_mes_plano: 0, atrasada: true, proximo_vencimento: '2026-12-15' })
    expect(debtDetail(payroll, TODAY, money, true)).toContain('R$ 500 por mês')
    expect(nextStep(view([payroll]), TODAY)).toBeNull()
  })
})
