import { describe, expect, it } from 'vitest'
import type { Plan } from '../types'
import { freeView, monthEnd } from './free'

// Os mesmos campos (e nomes) que GET /api/finances/plan devolve; valores inventados.
const PLAN: Plan = {
  month: '2026-12', is_current: true, renda_recebida: 3000, renda_pendente: 0, renda_total: 3000, gasto: 1000, agendado: 0, pendente: 400,
  a_sair: 400, livre: 1600, livre_por_dia: 200, semanas_restantes: 2, reservado_metas_semana: 0, livre_semana: 800,
  dias_restantes: 8, estourou: false, barra: { gasto: 1000, a_sair: 400, livre: 1600 }, saldo_contas: null, a_pagar: [], top_categorias: [],
  inbox_pendente: 0, inbox_count: 0, base: 'mes', tracking_since: null, needs_setup: false, loans_fora_do_livre: false,
}
const money = (v: number) => `R$ ${v}`
const view = (patch: Partial<Plan> = {}, span: 'week' | 'month' = 'week') => freeView({ ...PLAN, ...patch }, span, '2026-12-24', money)

describe('destaque do Início', () => {
  it('abre na semana, com o valor por dia, e alterna para o mês', () => {
    expect(view()).toEqual({ label: 'Livre esta semana', value: 800, canSwitch: true, lines: ['≈ R$ 200 por dia até 31 de dez.'] })
    expect(view({}, 'month')).toMatchObject({ label: 'Livre em dezembro', value: 1600, canSwitch: true })
  })

  it('no último dia do mês não fala em valor por dia', () => {
    expect(view({ dias_restantes: 1 }).lines).toEqual(['Hoje é o último dia do mês.'])
  })

  it('mês estourado: mostra o excesso do mês (não o da semana) e um passo pequeno', () => {
    expect(view({ livre: -160, livre_semana: -80, estourou: true }))
      .toEqual({ label: 'Passou do que entra em dezembro', value: 160, canSwitch: false, lines: ['Até 31 de dez., só o que já está previsto. Em janeiro a conta começa de novo.'] })
  })

  it('mês estourado no último dia: o passo é só para hoje', () => {
    expect(view({ livre: -160, livre_semana: -160, estourou: true, dias_restantes: 1 }).lines).toEqual(['Por hoje, só o que já está previsto. Em janeiro a conta começa de novo.'])
  })

  it('mês estourado nunca promete recuperação, seja pouco ou muito', () => {
    for (const livre of [-1, -9000]) expect(view({ livre, livre_semana: livre / 2, estourou: true }).lines.join(' ')).not.toMatch(/azul|recuper|segur/i)
  })

  it('sem renda cadastrada não diz que passou', () => {
    expect(view({ livre: -50, livre_semana: -25, renda_total: 0, estourou: true }).label).toBe('Já saiu ou vai sair em dezembro')
  })

  it('sem o número da semana, vale o do mês e não há o que alternar', () => {
    expect(view({ livre_semana: null })).toMatchObject({ label: 'Livre em dezembro', value: 1600, canSwitch: false })
  })

  it('a estimativa é avisada nos dois casos', () => {
    expect(view({ base: 'estimativa', tracking_since: '2026-12-10' }).lines[1]).toBe('É uma estimativa, contando desde 10 de dez.')
    expect(view({ base: 'estimativa', tracking_since: '2026-12-24' }).lines[1]).toMatch(/a partir de hoje\.$/)
  })

  it('último dia do mês, inclusive em fevereiro', () => {
    expect([monthEnd('2026-12'), monthEnd('2027-02'), monthEnd('2028-02')]).toEqual(['2026-12-31', '2027-02-28', '2028-02-29'])
  })
})
