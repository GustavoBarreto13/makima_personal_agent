// Widget Agenda, parecido com o do Google Calendar: o dia em UMA linha acima dos blocos, que usam a largura toda.

import { Fragment, useState } from 'react'
import { hue } from '../shared'
import { Box, Card, Foot, Head, special, Tool, useLast, type Situation } from './base'

type Kind = 'allday' | 'event' | 'task' | 'private'
/** `h` é o tom da cor do calendário (0 a 360). `past` já acabou; `now` põe a linha do agora logo depois do item. */
interface Item { id: string; title: string; kind: Kind; h?: number; time?: string; end?: string; place?: string; past?: boolean; now?: boolean }
interface Day { date: number; name: string; items: Item[] }

// Dias inventados. 26/12/2026 cai mesmo num sábado, então a grade do mês também está certa.
const TODAY = 26
const DAYS: Day[] = [
  { date: 26, name: 'sábado', items: [
    { id: 'a', title: 'Aniversário da Bia', kind: 'allday', h: 340 },
    { id: 'b', title: 'Feira', kind: 'event', h: 150, time: '8:00', end: '9:00', past: true },
    { id: 'c', title: 'Reunião da equipe', kind: 'event', h: 252, time: '14:00', end: '15:00', place: 'Sala 2', now: true },
    { id: 'd', title: 'Revisar a proposta', kind: 'task', h: 252, time: '16:30' },
    { id: 'e', title: 'Item privado', kind: 'private', time: '18:00' },
  ] },
  { date: 27, name: 'domingo', items: [{ id: 'f', title: 'Almoço em família', kind: 'event', h: 150, time: '12:30', end: '15:00', place: 'Casa da tia' }] },
  { date: 28, name: 'segunda-feira', items: [
    { id: 'g', title: 'Conta de luz', kind: 'allday', h: 52 },
    { id: 'h', title: 'Conversa com o time', kind: 'event', h: 252, time: '9:00', end: '9:30' },
  ] },
  { date: 29, name: 'terça-feira', items: [{ id: 'i', title: 'Praia, dia 1 de 3', kind: 'allday', h: 200 }] },
]
/** Faixas do mês: o dia e o que cai nele (título e cor). */
const MONTH: Record<number, [string, number][]> = {
  2: [['Reunião', 252]], 4: [['Cinema', 285]], 8: [['Feriado', 150]], 10: [['Conta', 52], ['Reunião', 252]], 12: [['Festa', 340]], 16: [['Reunião', 252], ['Jantar', 150], ['Aula', 285]],
  19: [['Feira', 150]], 24: [['Véspera', 150]], 25: [['Natal', 150]], 26: [['Bia', 340], ['Reunião', 252], ['Feira', 150], ['Revisar', 252]], 27: [['Almoço', 150]], 28: [['Conta', 52], ['Time', 252]], 29: [['Praia', 200]], 30: [['Praia', 200]], 31: [['Praia', 200]],
}
const FIRST_WEEKDAY = 2 // 1º de dezembro de 2026 é uma terça (domingo = 0)
const NAMES = ['D', 'S', 'T', 'Q', 'Q', 'S', 'S']

/** "14:00 – 15:00 · Sala 2". */
const when = (i: Item) => [i.time && (i.end ? `${i.time} – ${i.end}` : i.time), i.place].filter(Boolean).join(' · ')

function DayLine({ day }: { day: Day }) {
  return <h5 className="w4-day" data-today={day.date === TODAY || undefined}><b>{day.date}</b> {day.name}</h5>
}

export function AgendaWidget({ cols, rows, situation, note, start = 'list' }: { cols: number; rows: number; situation: Situation; note?: string; start?: 'list' | 'month' }) {
  const [view, setView] = useState(start)
  const [done, setDone] = useState(false)
  const last = useLast()
  const small = cols <= 2
  const hide = situation === 'private'
  const toggle = () => {
    setDone(!done)
    if (done) last.say(null)
    else last.say({ text: 'Concluída', undo: () => setDone(false) })
  }

  const block = (i: Item) => {
    // Modo privado: ficam o horário e a cor; o título e o local viram "Ocupado".
    const title = hide ? 'Ocupado' : i.title
    // No pequeno o local não cabe inteiro, então sai em vez de aparecer cortado.
    const meta = when(hide || small ? { ...i, place: undefined } : i)
    if (i.kind === 'task') {
      return (
        <div className="w4-block w4-hue" data-kind="task" data-done={done || undefined} style={hue(i.h!)}>
          {!hide && <Box round on={done} label={done ? `${i.title}, concluída. Toque para desfazer` : `Concluir ${i.title}`} onToggle={toggle} />}
          <div><b>{title}</b><span>{meta}</span></div>
        </div>
      )
    }
    return <div className="w4-block w4-hue" data-kind={i.kind} data-past={i.past || undefined} style={i.h === undefined ? undefined : hue(i.h)}><b>{title}</b>{meta && <span>{meta}</span>}</div>
  }

  const body = special(situation, small)
  if (body) return <Card cols={cols} rows={rows} name="Agenda" note={note}><Head title="Dezembro" big={!small} />{body}</Card>

  if (small) {
    return (
      <Card cols={cols} rows={rows} name="Agenda" note={note}>
        <DayLine day={DAYS[0]} />
        {situation === 'empty' ? <p className="w4-none">Nada marcado hoje</p> : block(DAYS[0].items[2])}
      </Card>
    )
  }

  if (view === 'month') {
    return (
      <Card cols={cols} rows={rows} name="Agenda, mês" note={note}>
        <Head title="Dezembro" big><Tool icon="left" label="Mês anterior" /><Tool icon="right" label="Próximo mês" /><Tool icon="list" label="Ver em lista" onClick={() => setView('list')} /></Head>
        <div className="w4-month">
          {NAMES.map((n, i) => <span key={i} className="w4-dow" aria-hidden="true">{n}</span>)}
          {Array.from({ length: 35 }, (_, i) => {
            const date = i - FIRST_WEEKDAY + 1
            if (date < 1 || date > 31) return <span key={i} />
            const items = situation === 'empty' ? [] : MONTH[date] ?? []
            return (
              <button key={i} type="button" data-today={date === TODAY || undefined} aria-label={`${date} de dezembro, ${items.length || 'nenhum'} ${items.length === 1 ? 'item' : 'itens'}`}>
                <b>{date}</b>
                {items.slice(0, items.length > 2 ? 1 : 2).map(([t, h], k) => <i key={k} className="w4-hue" style={hue(h)}>{hide ? '' : t}</i>)}
                {items.length > 2 && <small>+{items.length - 1}</small>}
              </button>
            )
          })}
        </div>
      </Card>
    )
  }

  const days = situation === 'empty' ? [{ ...DAYS[0], items: [] }] : DAYS
  return (
    <Card cols={cols} rows={rows} name="Agenda" note={note}>
      <Head title="Dezembro" big><Tool icon="days" label="Ver o mês" onClick={() => setView('month')} /><Tool icon="add" label="Adicionar" /></Head>
      <div className="w4-list w4-agenda">
        {days.map((d) => (
          <section key={d.date}>
            <DayLine day={d} />
            {d.items.length === 0 && <p className="w4-none">Nada marcado hoje</p>}
            {d.items.map((i) => <Fragment key={i.id}>{block(i)}{i.now && <hr className="w4-now" aria-label="Agora" />}</Fragment>)}
          </section>
        ))}
      </div>
      <Foot state={last} situation={situation} />
    </Card>
  )
}
