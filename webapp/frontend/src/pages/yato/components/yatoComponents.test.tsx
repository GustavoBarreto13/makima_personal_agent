// @vitest-environment jsdom
// Testes dos componentes de apresentação do Yato: carimbo de veredito, medidor de prontidão e barra de
// orçamento. Regra de acessibilidade do projeto: o veredito NUNCA é só cor — sempre símbolo + texto.

import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { VerdictChip, VERDICT_META } from './VerdictChip'
import { ReadinessLine, ReadinessMeter, checkedCount, checksOrDefault, pendingCount } from './ReadinessMeter'
import { BudgetBar } from './BudgetBar'
import type { BudgetItem, MobilityCheck } from '../types'

afterEach(cleanup)

const check = (check_key: string, verdict: MobilityCheck['verdict']): MobilityCheck =>
  ({ check_key, verdict, source: null, evidence: null, checked_at: null }) as MobilityCheck

describe('VerdictChip', () => {
  it.each(Object.keys(VERDICT_META) as Array<keyof typeof VERDICT_META>)('mostra símbolo e rótulo de "%s"', (v) => {
    render(<VerdictChip v={v} />)
    expect(screen.getByText(VERDICT_META[v].label, { exact: false })).toBeTruthy()
    expect(screen.getByText(VERDICT_META[v].sym)).toBeTruthy()
  })

  it('um veredito desconhecido cai em "pendente" em vez de quebrar', () => {
    render(<VerdictChip v={'xyz' as never} />)
    expect(screen.getByText('pendente', { exact: false })).toBeTruthy()
  })

  it('aplica a classe de tamanho médio', () => {
    const { container } = render(<VerdictChip v="confirmado" md />)
    expect(container.querySelector('.vchip.md')).not.toBeNull()
  })
})

describe('ReadinessMeter', () => {
  it('sem dossiê vira 7 passos pendentes', () => {
    expect(checksOrDefault(null)).toHaveLength(7)
    expect(checksOrDefault([])).toHaveLength(7)
    expect(pendingCount(undefined)).toBe(7)
    expect(checkedCount(null)).toBe(0)
  })

  it('conta só os checados (tudo que não é pendente)', () => {
    const checks = [check('uber', 'confirmado'), check('99', 'ausente'), check('indrive', 'pendente')]
    expect(checkedCount(checks)).toBe(2)
    expect(pendingCount(checks)).toBe(1)
  })

  it('desenha um segmento por passo, com o nome e o veredito no title', () => {
    const { container } = render(<ReadinessMeter checks={[check('uber', 'confirmado')]} />)
    const segmentos = container.querySelectorAll('i')
    expect(segmentos).toHaveLength(1)
    expect(segmentos[0].getAttribute('title')).toBe('Uber · confirmado')
  })

  it('ReadinessLine mostra "n/7 checados" e vira botão quando tem onClick', () => {
    const aoClicar = vi.fn()
    render(<ReadinessLine checks={[check('uber', 'confirmado')]} onClick={aoClicar} />)
    expect(screen.getByText('1/7 checados')).toBeTruthy()
    fireEvent.click(screen.getByRole('button'))
    expect(aoClicar).toHaveBeenCalledTimes(1)
  })

  it('ReadinessLine sem onClick não é botão', () => {
    render(<ReadinessLine checks={null} />)
    expect(screen.queryByRole('button')).toBeNull()
    expect(screen.getByText('0/7 checados')).toBeTruthy()
  })
})

describe('BudgetBar', () => {
  const item = (estimated: number, actual: number): BudgetItem =>
    ({ category: 'hospedagem', estimated, actual }) as BudgetItem

  it('mostra a categoria em português e os valores', () => {
    render(<BudgetBar item={item(1000, 500)} />)
    expect(screen.getByText('Hospedagem')).toBeTruthy()
    expect(screen.getByText(/R\$ 500 \/ R\$ 1\.000/)).toBeTruthy()
  })

  it('abaixo de 80% usa a cor "ok"; de 80% a 100% usa "warn"; acima usa "over" e mostra o excedente', () => {
    const cor = (c: HTMLElement) => (c.querySelector('.bud-fill') as HTMLElement).style.background
    expect(cor(render(<BudgetBar item={item(1000, 500)} />).container)).toContain('budget-ok')
    cleanup()
    expect(cor(render(<BudgetBar item={item(1000, 900)} />).container)).toContain('budget-warn')
    cleanup()
    const estourado = render(<BudgetBar item={item(1000, 1300)} />).container
    expect(cor(estourado)).toContain('budget-over')
    expect(estourado.querySelector('.bud-over')).not.toBeNull()
  })

  it('sem estimativa não divide por zero e a barra fica vazia', () => {
    const { container } = render(<BudgetBar item={item(0, 50)} />)
    expect((container.querySelector('.bud-fill') as HTMLElement).style.width).toBe('0%')
  })

  it('categoria desconhecida aparece com o próprio código', () => {
    render(<BudgetBar item={{ category: 'nova', estimated: 10, actual: 1 } as unknown as BudgetItem} />)
    expect(screen.getByText('nova')).toBeTruthy()
  })
})
