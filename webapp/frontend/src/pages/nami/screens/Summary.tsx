// Resumo: a retrospectiva do ano (ou de um mês) no StatsPage do Design System — receitas, despesas, taxa de
// poupança, patrimônio real, gasto por mês, mapa de calor, categorias e recordes. O período muda a consulta.

import { useMemo, useState } from 'react'
import { fmtMoney, fmtPercent, todayISO } from '../../../design/core/format'
import type { StatsPayload } from '../../../design/core/stats'
import { Button, ErrorState, LoadingState, Page, StatsPage } from '../../../design'
import { useNami } from '../context'
import { useLoad } from '../lib/useLoad'
import { namiApi } from '../namiApi'

// Qual série o gráfico mensal mostra: despesas ou entradas.
type Metric = 'expense' | 'income'

// Tela Resumo: busca a retrospectiva do ano e delega o desenho ao StatsPage do Design System.
export function Summary() {
  const nami = useNami()
  // "Hoje" pelo fuso local do navegador; `maxYear` limita o seletor de ano (até 5 anos para trás).
  const today = useMemo(() => todayISO(), [])
  const maxYear = Number(today.slice(0, 4))
  const [year, setYear] = useState(maxYear)
  const [metric, setMetric] = useState<Metric>('expense')
  const { state, retry } = useLoad(() => namiApi.getStats(year), [year, nami.rev])

  if (state.status === 'loading') return <Page><LoadingState variant="stat" count={4} /></Page>
  if (state.status === 'error') return <Page><ErrorState onRetry={retry} /></Page>

  const stats = state.data
  // A série mensal do StatsPage é uma só: despesas por padrão, receitas na outra métrica (já vêm juntas do servidor).
  const payload: StatsPayload = metric === 'income' ? { ...stats, monthly: stats.monthly_income } : stats
  // Valores dos indicadores usados na frase do topo; ausentes viram 0.
  const income = stats.kpis.find((k) => k.key === 'income')?.value ?? 0
  const expense = stats.kpis.find((k) => k.key === 'expense')?.value ?? 0
  const rate = stats.kpis.find((k) => k.key === 'savings_rate')?.value ?? 0
  const net = stats.net_worth

  return (
    <StatsPage
      payload={payload}
      hero={{
        eyebrow: 'Seu dinheiro no ano',
        summary: (
          <>
            <span>Entrou {fmtMoney(income, { mask: nami.hide })} e saiu {fmtMoney(expense, { mask: nami.hide })}.</span>
            <span>{income > 0 ? `Sobrou ${fmtPercent(Math.max(0, rate) / 100)} da renda.` : 'Sem entradas lançadas neste período.'}</span>
            <span>Patrimônio líquido hoje: {fmtMoney(net.patrimonio_liquido, { mask: nami.hide })} (contas {fmtMoney(net.saldo_contas, { mask: nami.hide })} − cartões {fmtMoney(net.divida_cartoes, { mask: nami.hide })}).</span>
          </>
        ),
      }}
      minYear={maxYear - 5}
      maxYear={maxYear}
      onYear={setYear}
      today={today}
      // Faixas de R$ por dia que mudam a cor do mapa de calor (mais gasto = mais escuro).
      heatThresholds={[1, 50, 150, 400]}
      formatDaily={(v) => fmtMoney(v, { mask: nami.hide })}
      heatmapTitle="Dias com gasto"
      monthlyTitle={metric === 'income' ? 'Entradas por mês' : 'Gastos por mês'}
      metrics={[{ value: 'expense', label: 'Despesas' }, { value: 'income', label: 'Entradas' }]}
      metric={metric}
      onMetric={(m) => setMetric(m as Metric)}
      emptyHint="Aqui aparece como foi o ano: o que entrou, o que saiu e para onde foi."
      emptyAction={<Button variant="primary" icon="add" onClick={() => nami.openEntry()}>Lançar</Button>}
    />
  )
}
