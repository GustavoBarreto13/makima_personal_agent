// Widgets de hábitos da Kaguya: grade da semana, anel de um hábito e semana em bolinhas. Um toque marca hoje.

import type { ReactNode } from 'react'
import { Icon } from '../../../design'
import { Foot, Frame, Stale, hue, stateBody, type CommonProps } from './shared'
import { DOW_LETTER, HABITS, weekCells, type CellState, type WHabit } from './widgetData'

interface HabitProps extends CommonProps { checked: ReadonlySet<string>; toggle: (id: string) => void }
interface OneHabitProps extends HabitProps { habitId?: string }

const habitById = (id: string | undefined, fallback: number) => HABITS.find((h) => h.id === id) ?? HABITS[fallback]

const todayDow = () => new Date().getDay()

function Cell({ s, on, label, onToggle, letter }: { s: CellState; on?: boolean; label: string; onToggle?: () => void; letter?: string }) {
  const inner = s === 'done' ? <Icon name="check" size={13} strokeWidth={3} /> : letter ? <em>{letter}</em> : null
  if (s === 'pending' || (s === 'done' && onToggle)) {
    return <button type="button" className="wg-cell" data-s={s} aria-pressed={on ?? s === 'done'} aria-label={label} onClick={onToggle}>{inner}</button>
  }
  return <span className="wg-cell" data-s={s} role="img" aria-label={label}>{inner}</span>
}

function cellLabel(h: WHabit, i: number, s: CellState) {
  const word = s === 'done' ? 'feito' : s === 'miss' ? 'não feito' : s === 'off' ? 'fora da agenda' : s === 'pending' ? 'aberto' : 'ainda não chegou'
  return `${h.name}, ${DOW_LETTER[i]}: ${word}`
}

export function HabitGridWidget({ rows, state, discreet, checked, toggle, time }: HabitProps & { rows: number }) {
  const body = stateBody(state, { icon: 'habit', text: 'Nenhum hábito para hoje' })
  const t = todayDow()
  const list = HABITS.slice(0, rows >= 3 ? 5 : 3)
  return (
    <Frame cols={4} rows={rows} name="Hábitos · grade">
      {body ?? (
        <div className="wg-hg">
          <div className="wg-hg-h">
            <span className="wg-hg-t">Hábitos</span>
            {DOW_LETTER.map((l, i) => <span key={i} className="wg-dow" data-today={i === t}>{l}</span>)}
          </div>
          {list.map((h) => {
            const cells = weekCells(h, t, checked.has(h.id))
            return (
              <div key={h.id} className="wg-hr wg-hue" style={hue(h.hue)}>
                <span className="wg-hb" title={h.name}><Icon name={h.icon} size={14} /></span>
                <span className="wg-hn" data-hide={discreet}>{h.name}</span>
                {cells.map((s, i) => <Cell key={i} s={s} on={checked.has(h.id)} label={cellLabel(h, i, s)} onToggle={i === t ? () => toggle(h.id) : undefined} />)}
              </div>
            )
          })}
        </div>
      )}
      {rows >= 3 && <Foot state={state} time={time} />}
      <Stale state={state} time={time} />
    </Frame>
  )
}

function Ring({ value, children }: { value: number; children: ReactNode }) {
  const r = 34
  const c = 2 * Math.PI * r
  return (
    <div className="wg-ring" role="img" aria-label={`Consistência ${value}%`}>
      <svg viewBox="0 0 80 80" width="84" height="84" aria-hidden="true">
        <circle cx="40" cy="40" r={r} className="wg-ring-bg" />
        <circle cx="40" cy="40" r={r} className="wg-ring-fg" strokeDasharray={`${(value / 100) * c} ${c}`} transform="rotate(-90 40 40)" />
      </svg>
      <span>{children}</span>
    </div>
  )
}

export function HabitRingWidget({ state, discreet, checked, toggle, time, habitId }: OneHabitProps) {
  const h = habitById(habitId, 4)
  const body = stateBody(state, { icon: 'habit', text: 'Sem hábito' })
  const t = todayDow()
  const cells = weekCells(h, t, checked.has(h.id))
  return (
    <Frame cols={2} rows={2} name="Hábito · anel">
      {body ?? (
        <button type="button" className="wg-hring wg-hue" style={hue(h.hue)} aria-pressed={cells[t] === 'done'} aria-label={`${h.name}: marcar hoje`} onClick={() => toggle(h.id)}>
          <Ring value={h.consistency}><Icon name={cells[t] === 'done' ? 'check' : h.icon} size={22} strokeWidth={cells[t] === 'done' ? 3 : undefined} /></Ring>
          <b>{discreet ? 'Hábito' : h.name}</b>
          <small>{h.consistency}% · {h.recentDone}/{h.recentTotal} dias</small>
          <span className="wg-dots" aria-hidden="true">{cells.map((s, i) => <i key={i} data-s={s} />)}</span>
        </button>
      )}
      <Stale state={state} time={time} />
    </Frame>
  )
}

export function HabitWeekWidget({ state, discreet, checked, toggle, time, habitId }: OneHabitProps) {
  const h = habitById(habitId, 0)
  const body = stateBody(state, { icon: 'habit', text: 'Sem hábito' }, true)
  const t = todayDow()
  const cells = weekCells(h, t, checked.has(h.id))
  return (
    <Frame cols={4} rows={1} name="Hábito · semana">
      {body ?? (
        <div className="wg-hw wg-hue" style={hue(h.hue)}>
          <div className="wg-hw-h">
            <span className="wg-hb"><Icon name={h.icon} size={14} /></span>
            <b>{discreet ? 'Hábito' : h.name}</b>
            <small>{h.consistency}% · {h.recentDone}/{h.recentTotal} dias</small>
          </div>
          <div className="wg-hw-d">
            {cells.map((s, i) => (
              <Cell key={i} s={s} letter={DOW_LETTER[i]} on={checked.has(h.id)} label={cellLabel(h, i, s)} onToggle={i === t ? () => toggle(h.id) : undefined} />
            ))}
          </div>
        </div>
      )}
      <Stale state={state} time={time} />
    </Frame>
  )
}
