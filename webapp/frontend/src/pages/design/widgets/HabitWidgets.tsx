// Widgets de hábitos da Kaguya: grade da semana, anel de um hábito e semana em bolinhas. Um toque marca hoje.

import type { ReactNode } from 'react'
import { Icon } from '../../../design'
import { Foot, Frame, Stale, hue, stateBody, type CommonProps } from './shared'
import { DOW_LETTER, HABITS, weekCells, type CellState, type WHabit } from './widgetData'

// `checked` = ids de hábitos marcados hoje; `toggle` alterna um deles. É estado só da vitrine (dados de exemplo), não grava nada.
interface HabitProps extends CommonProps { checked: ReadonlySet<string>; toggle: (id: string) => void }
// Propriedades dos widgets focados em um único hábito, com identificador opcional.
interface OneHabitProps extends HabitProps { habitId?: string }

// Acha o hábito pelo id; se não existir (ou não vier id), usa o de posição `fallback` para o widget nunca ficar vazio.
const habitById = (id: string | undefined, fallback: number) => HABITS.find((h) => h.id === id) ?? HABITS[fallback]

// Dia da semana de hoje (0 = domingo … 6 = sábado), igual ao `Date.getDay()`; as colunas das grades seguem essa ordem.
const todayDow = () => new Date().getDay()

// Uma bolinha da semana. Só vira botão quando dá para marcar (hoje pendente, ou feito e desmarcável); nos outros dias é só imagem com legenda.
function Cell({ s, on, label, onToggle, letter }: { s: CellState; on?: boolean; label: string; onToggle?: () => void; letter?: string }) {
  // Conteúdo interno da célula: ícone de check, inicial do dia ou vazio.
  const inner = s === 'done' ? <Icon name="check" size={13} strokeWidth={3} /> : letter ? <em>{letter}</em> : null
  if (s === 'pending' || (s === 'done' && onToggle)) {
    return <button type="button" className="wg-cell" data-s={s} aria-pressed={on ?? s === 'done'} aria-label={label} onClick={onToggle}>{inner}</button>
  }
  return <span className="wg-cell" data-s={s} role="img" aria-label={label}>{inner}</span>
}

// Texto para leitor de tela: "Academia, S: feito" — a cor sozinha não pode ser a única informação.
function cellLabel(h: WHabit, i: number, s: CellState) {
  // Descrição textual do estado da célula para leitores de tela.
  const word = s === 'done' ? 'feito' : s === 'miss' ? 'não feito' : s === 'off' ? 'fora da agenda' : s === 'pending' ? 'aberto' : 'ainda não chegou'
  return `${h.name}, ${DOW_LETTER[i]}: ${word}`
}

// Grade da semana: uma linha por hábito (3 ou 5, conforme a altura) e as 7 bolinhas; só a de hoje é clicável.
export function HabitGridWidget({ rows, state, discreet, checked, toggle, time }: HabitProps & { rows: number }) {
  // Corpo alternativo para estados vazio/carregando/erro do widget.
  const body = stateBody(state, { icon: 'habit', text: 'Nenhum hábito para hoje' })
  // Índice do dia da semana atual.
  const t = todayDow()
  // Subconjunto de hábitos que cabe na altura configurada do widget.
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

// Anel de progresso em SVG. Círculo de raio 34: `strokeDasharray` = parte preenchida + resto, e o `rotate(-90)` faz começar no topo.
function Ring({ value, children }: { value: number; children: ReactNode }) {
  // Raio do círculo de progresso em unidades do viewBox.
  const r = 34
  // Circunferência total do anel para o cálculo de strokeDasharray.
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

// Anel de um hábito: o toque marca hoje; mostra consistência (%) e quantos dias foram feitos nas últimas semanas.
export function HabitRingWidget({ state, discreet, checked, toggle, time, habitId }: OneHabitProps) {
  // Hábito exibido no widget (com fallback caso o id não seja encontrado).
  const h = habitById(habitId, 4)
  // Corpo alternativo para estados especiais do widget.
  const body = stateBody(state, { icon: 'habit', text: 'Sem hábito' })
  // Índice do dia da semana atual.
  const t = todayDow()
  // Estados das 7 células da semana para este hábito.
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

// Semana de um hábito em uma linha de bolinhas com a inicial do dia; só a de hoje é clicável.
export function HabitWeekWidget({ state, discreet, checked, toggle, time, habitId }: OneHabitProps) {
  // Hábito exibido na faixa semanal.
  const h = habitById(habitId, 0)
  // Corpo alternativo para estados especiais em layout compacto.
  const body = stateBody(state, { icon: 'habit', text: 'Sem hábito' }, true)
  // Índice do dia da semana atual.
  const t = todayDow()
  // Estados das 7 células da semana para este hábito.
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
