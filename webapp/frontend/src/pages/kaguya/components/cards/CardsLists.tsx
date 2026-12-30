// As duas abas em lista da visão Cartões: "Sem data" (dar um dia ao que está solto, com um toque) e "Todas" (o mês exibido em lista,
// dia por dia, sem os dias vazios).

import { useEffect, useRef, useState } from 'react'
import { Button, ErrorState, LoadingState } from '../../../../design'
import { addDaysISO, fmtDateLong } from '../../../../design/core/format'
import type { CardItem, CardPrefs } from '../../lib/cards'
import type { Loaded } from '../../lib/useLoad'
import type { Task } from '../../types'
import { EventCard, type CardActions } from './EventCard'

// Quantas tarefas aparecem por vez: poucas escolhas de cada vez, e o resto fica atrás de "Mostrar mais".
const STEP = 8

interface UndatedProps {
  /** As tarefas sem data, já com os Filtros aplicados, e o estado da busca. */
  items: Task[]
  status: Loaded<Task[]>['status']
  onRetry: () => void
  today: string
  filtered: boolean
  onClearFilters: () => void
  onOpen: (id: number) => void
  /** Dá um dia à tarefa. */
  onDay: (task: Task, day: string) => void
  /** Abre o calendário para escolher outro dia. */
  onPick: (task: Task) => void
}

/** Aba "Sem data". */
export function UndatedList({ items, status, onRetry, today, filtered, onClearFilters, onOpen, onDay, onPick }: UndatedProps) {
  const [limit, setLimit] = useState(STEP)
  const box = useRef<HTMLDivElement>(null)
  // Posição da tarefa que acabou de ganhar um dia e saiu da lista: o foco vai para a que ocupou o lugar dela.
  const next = useRef<number | null>(null)
  useEffect(() => {
    if (next.current === null) return
    const rows = box.current?.querySelectorAll<HTMLElement>('.kc-loose-t') ?? []
    ;(rows[Math.min(next.current, rows.length - 1)] ?? box.current)?.focus()
    next.current = null
  }, [items.length])

  if (status === 'loading') return <LoadingState variant="card" count={2} />
  if (status === 'error') return <ErrorState onRetry={onRetry} />
  const shown = items.slice(0, limit)
  const give = (t: Task, day: string, at: number) => { next.current = at; onDay(t, day) }
  return (
    <div ref={box} className="kc-loose" tabIndex={-1}>
      {items.length === 0 && (
        <p className="kc-empty" role="status">
          {filtered ? 'Nada aparece com esses filtros.' : 'Tudo já tem um dia.'}
          {filtered && <Button size="sm" onClick={onClearFilters}>Limpar</Button>}
        </p>
      )}
      <ul className="kc-loose-g">
        {shown.map((t, i) => (
          <li key={t.id} className="kc-loose-i">
            <button type="button" className="kc-loose-t" onClick={() => onOpen(t.id!)}>{t.title}</button>
            {t.project_name && <span className="kc-loose-l">{t.project_name}</span>}
            {/* O nome da tarefa entra no rótulo falado: sozinho, "Hoje" não diz de qual tarefa é. */}
            <span className="kc-loose-b">
              <Button size="sm" aria-label={`Hoje: “${t.title}”`} onClick={() => give(t, today, i)}>Hoje</Button>
              <Button size="sm" aria-label={`Amanhã: “${t.title}”`} onClick={() => give(t, addDaysISO(today, 1), i)}>Amanhã</Button>
              <Button size="sm" aria-label={`Escolher dia: “${t.title}”`} onClick={() => { next.current = null; onPick(t) }}>Escolher dia</Button>
            </span>
          </li>
        ))}
      </ul>
      {items.length > limit && <Button className="kc-loose-more" onClick={() => setLimit((n) => n + STEP)}>Mostrar mais {Math.min(STEP, items.length - limit)}</Button>}
    </div>
  )
}

interface AllProps {
  /** Os dias do mês exibido, em ordem. */
  days: string[]
  today: string
  byDay: Record<string, CardItem[]>
  prefs: CardPrefs
  actions: CardActions
}

/** Aba "Todas": o mês em lista. O limite de cartões por dia não vale aqui, porque a ideia é ver tudo. */
export function MonthList({ days, today, byDay, prefs, actions }: AllProps) {
  return (
    <div className="kc-all">
      {days.filter((d) => byDay[d]?.length).map((day) => (
        <section key={day} className="kc-all-d" aria-labelledby={`kc-d-${day}`}>
          <h2 id={`kc-d-${day}`} className="kc-day-title" tabIndex={-1}>{fmtDateLong(day)}{day === today && <small>hoje</small>}</h2>
          <div className="kc-all-g">
            {byDay[day].map((c, i) => <EventCard key={`${c.ev.id}-${i}`} card={c} fields={prefs.fields} actions={actions} />)}
          </div>
        </section>
      ))}
    </div>
  )
}
