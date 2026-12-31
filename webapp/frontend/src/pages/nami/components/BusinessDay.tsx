// "Dia fixo" ou "Dia útil": a escolha usada no começo e em Recorrentes. Quem calcula a data é o servidor (ele sabe os
// feriados); a tela só mostra em que dia cai, para a pessoa conferir antes de salvar.

import { useEffect, useState } from 'react'
import { SegmentedControl } from '../../../design'
import { fmtDateLong } from '../../../design/core/format'
import { MAX_BUSINESS_DAY } from '../lib/recurring'
import { namiApi } from '../namiApi'

/** Escolha entre o mesmo dia todo mês e um dia útil, que muda de data. */
export function DayRule({ util, onChange }: { util: boolean; onChange: (util: boolean) => void }) {
  return (
    <SegmentedControl
      label="Como o dia é contado"
      value={util ? 'util' : 'fixo'}
      onChange={(v) => onChange(v === 'util')}
      options={[{ value: 'fixo', label: 'Dia fixo' }, { value: 'util', label: 'Dia útil' }]}
    />
  )
}

/** Dica embaixo do campo: a próxima data. Sem internet, sobra só a explicação. */
export function BusinessDayHint({ n }: { n: number }) {
  const [next, setNext] = useState<{ n: number; date: string } | null>(null)
  useEffect(() => {
    if (!Number.isInteger(n) || n < 1 || n > MAX_BUSINESS_DAY) return
    let live = true      // resposta atrasada de um número que já mudou não aparece
    namiApi.getBusinessDay(n).then((r) => { if (live) setNext({ n, date: r.data }) }).catch(() => {})
    return () => { live = false }
  }, [n])
  return <>{next?.n === n && `Próximo: ${fmtDateLong(next.date)}. `}Conta o sábado; pula domingo e feriado nacional.</>
}
