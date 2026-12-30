// Visão Cartões no celular. Sete colunas de cartões não cabem numa tela estreita, então o mês vira só números com até 3 pontinhos
// por dia e, embaixo, a lista do dia tocado aparece em cartões inteiros, com letra grande.

import { useEffect, useRef, useState } from 'react'
import { Button } from '../../../../design'
import { MONTHS_LONG, WEEKDAYS_LONG, WEEKDAYS_SHORT, fmtDateLong, parseISODate, pluralize } from '../../../../design/core/format'
import type { CardItem, CardPrefs } from '../../lib/cards'
import { EventCard, type CardActions } from './EventCard'
import { NewInDay } from './NewInDay'

interface Props {
  weeks: string[][]
  /** O dia escolhido. É a mesma data de referência do Calendário: por isso "Hoje" e as setas do topo também mudam a lista. */
  refDate: string
  today: string
  byDay: Record<string, CardItem[]>
  prefs: CardPrefs
  actions: CardActions
  onPick: (day: string) => void
  /** Cria no dia; devolve false se não criou. */
  onCreate: (day: string, text: string) => Promise<boolean>
}

// Desenha o mês pequeno e a lista do dia.
export function CardsPhone({ weeks, refDate, today, byDay, prefs, actions, onPick, onCreate }: Props) {
  // O campo de nova tarefa está aberto?
  const [adding, setAdding] = useState(false)
  // O botão "Tarefa": ao fechar o campo, o foco volta para ele.
  const add = useRef<HTMLButtonElement | null>(null)
  // Trocar de dia fecha o campo, para a tarefa não nascer no dia errado.
  useEffect(() => setAdding(false), [refDate])
  const month = parseISODate(refDate).getMonth()
  const items = byDay[refDate] ?? []
  const cols = weeks[0]?.length ?? 7

  return (
    <div className="kc-phone">
      <div className="kc-mini" style={{ gridTemplateColumns: `repeat(${cols}, minmax(0, 1fr))` }} role="group" aria-label="Escolher o dia">
        {/* Letra do dia da semana só para os olhos: cada botão já diz o dia por extenso. */}
        {(weeks[0] ?? []).map((d) => <span key={d} className="kc-mini-dow" aria-hidden="true">{WEEKDAYS_SHORT[parseISODate(d).getDay()]}</span>)}
        {weeks.flat().map((day) => {
          const d = parseISODate(day)
          const list = byDay[day] ?? []
          // Classes do dia: escolhido, hoje e dia do mês vizinho.
          const cls = `kc-pip${day === refDate ? ' on' : ''}${day === today ? ' today' : ''}${d.getMonth() !== month ? ' out' : ''}`
          return (
            <button
              key={day} type="button" className={cls} aria-pressed={day === refDate} onClick={() => onPick(day)}
              aria-label={`${WEEKDAYS_LONG[d.getDay()]}, ${d.getDate()} de ${MONTHS_LONG[d.getMonth()].toLowerCase()}${day === today ? ', hoje' : ''}, ${pluralize(list.length, 'item', 'itens')}`}
            >
              <span className="kc-pip-n">{d.getDate()}</span>
              {/* Até 3 pontinhos, cada um na cor do cartão. A quantidade exata está no nome do botão e na lista. */}
              <span className="kc-dots3" aria-hidden="true">
                {list.slice(0, 3).map((c, i) => <i key={i} style={c.color ? { background: c.color } : undefined} />)}
              </span>
            </button>
          )
        })}
      </div>

      <section className="kc-agenda" aria-labelledby="kc-agenda-t">
        <div className="kc-agenda-h">
          {/* `tabIndex -1`: recebe o foco quando uma tarefa sai deste dia, para o teclado não se perder. */}
          <h2 id="kc-agenda-t" className="kc-day-title" tabIndex={-1}>{fmtDateLong(refDate)}{refDate === today && <small>hoje</small>}</h2>
          <Button icon="add" onClick={(e) => { add.current = e.currentTarget; setAdding(true) }}>Tarefa</Button>
        </div>
        {adding && <NewInDay dayName={fmtDateLong(refDate)} onCreate={(text) => onCreate(refDate, text)} onClose={() => { setAdding(false); add.current?.focus() }} />}
        {items.length === 0 && !adding && <p className="kc-none">Nada neste dia.</p>}
        {items.map((c, i) => <EventCard key={`${c.ev.id}-${i}`} card={c} fields={prefs.fields} actions={actions} />)}
      </section>
    </div>
  )
}
