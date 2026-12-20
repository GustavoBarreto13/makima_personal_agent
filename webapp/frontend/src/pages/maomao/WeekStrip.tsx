// Faixa da semana da Maomao (spec 084): 7 dias (seg a dom) para escolher o dia ativo e planejar a semana toda.
// Cada dia mostra, sem cobrança, quantos dos 4 blocos já têm cuidado ou plano e a fase do intestino.
import { useEffect, useRef, useState } from 'react'
import { Button, IconButton } from '../../design'
import { addDays, getRange, gutLabels, mainBlocks, mondayOf, pluralize, weekdayShort, type RangeDay } from './maomao'

type Props = {
  /** Dia ativo (AAAA-MM-DD). */
  day: string
  /** Hoje no fuso de São Paulo (AAAA-MM-DD). */
  todayIso: string
  /** Troca o dia ativo da tela. */
  onPick: (day: string) => void
  /** Sobe a cada gravação para recarregar a faixa sem piscar. */
  rev: number
}

/** Quantos blocos principais têm cuidado (consumido/resgate) e quantos só planejados. */
function counts(d: RangeDay | undefined): { cared: number; planned: number } {
  if (!d) return { cared: 0, planned: 0 }
  const cared = new Set(d.meals.filter((m) => (m.status === 'consumido' || m.status === 'resgate') && m.block !== 'pequena_dose').map((m) => m.block))
  const planned = new Set(d.meals.filter((m) => m.status === 'planejado' && m.block !== 'pequena_dose' && !cared.has(m.block)).map((m) => m.block))
  return { cared: cared.size, planned: planned.size }
}

/** Navegador de semana: setas, botão "Hoje" e um botão por dia com o indicador gentil. */
export function WeekStrip({ day, todayIso, onPick, rev }: Props) {
  const weekStart = mondayOf(day)
  const [days, setDays] = useState<RangeDay[]>([])
  const [failed, setFailed] = useState(false)
  const lastStart = useRef(weekStart)

  // Carrega a semana mostrada; ao trocar de semana limpa a anterior para nunca mostrar números de outra semana.
  useEffect(() => {
    let live = true
    if (lastStart.current !== weekStart) {
      lastStart.current = weekStart
      setDays([])
    }
    setFailed(false)
    getRange(weekStart, 7)
      .then((r) => live && setDays(r.days ?? []))
      .catch(() => live && setFailed(true))
    return () => {
      live = false
    }
  }, [weekStart, rev])

  const dates = Array.from({ length: 7 }, (_, i) => addDays(weekStart, i))
  const first = dates[0]
  const last = dates[6]
  const range = `${first.slice(8)}/${first.slice(5, 7)} a ${last.slice(8)}/${last.slice(5, 7)}`
  const onToday = day === todayIso

  return (
    <nav className="mm-week" aria-label="Semana">
      <strong>Escolha um dia para ver ou planejar</strong>
      <div className="mm-week-bar">
        <IconButton icon="left" label="Semana anterior" onClick={() => onPick(addDays(day, -7))} />
        <span className="mm-week-range">{range}</span>
        <IconButton icon="right" label="Próxima semana" onClick={() => onPick(addDays(day, 7))} />
        <Button size="sm" variant={onToday ? 'ghost' : 'default'} icon="calendar" disabled={onToday} onClick={() => onPick(todayIso)}>
          Hoje
        </Button>
      </div>
      {failed && <p className="mm-soft">Não consegui ver os indicadores da semana agora, mas dá para escolher o dia.</p>}
      <div className="mm-week-days">
        {dates.map((iso, i) => {
          const data = days.find((d) => d.day === iso)
          const { cared, planned } = counts(data)
          const gut = data?.gut_state
          const label = [
            `${weekdayShort[i]}, ${iso.slice(8)}/${iso.slice(5, 7)}`,
            iso === todayIso ? 'hoje' : '',
            cared ? `${cared} de 4 blocos com cuidado` : '',
            planned ? `${planned} ${pluralize(planned, 'planejado', 'planejados')}` : '',
            gut ? gutLabels[gut] : '',
          ]
            .filter(Boolean)
            .join(', ')
          return (
            <button
              key={iso}
              type="button"
              className="mm-wday"
              data-active={iso === day}
              data-today={iso === todayIso}
              data-gut={gut ?? ''}
              aria-pressed={iso === day}
              aria-label={label}
              onClick={() => onPick(iso)}
            >
              <span className="mm-wday-name">{weekdayShort[i]}</span>
              <span className="mm-wday-num">{iso.slice(8)}</span>
              <span className="mm-dots" aria-hidden="true">
                {mainBlocks.map((b, n) => (
                  <i key={b} data-kind={n < cared ? 'cared' : n < cared + planned ? 'planned' : 'open'} />
                ))}
              </span>
              <span className="mm-wday-phase" aria-hidden="true" />
            </button>
          )
        })}
      </div>
    </nav>
  )
}
