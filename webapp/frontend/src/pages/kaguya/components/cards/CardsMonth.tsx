// O mês em cartões: só as semanas necessárias, de domingo a sábado. Cada dia mostra alguns cartões; "+N mais" abre o dia ali
// mesmo, sem trocar de tela, e "Mostrar menos" fecha. Dá para soltar uma tarefa noutro dia e criar pelo "+" de cada dia.

import { useRef, useState, type CSSProperties } from 'react'
import { Icon } from '../../../../design'
import { MONTHS_LONG, MONTHS_SHORT, WEEKDAYS_LONG, WEEKDAYS_SHORT, parseISODate, pluralize } from '../../../../design/core/format'
import { isWeekend, limitDay, type CardItem, type CardPrefs } from '../../lib/cards'
import { EventCard, type CardActions } from './EventCard'
import { NewInDay } from './NewInDay'

interface Props {
  weeks: string[][]
  refDate: string
  today: string
  byDay: Record<string, CardItem[]>
  prefs: CardPrefs
  actions: CardActions
  /** Uma tarefa foi solta num dia. */
  onMove: (taskId: number, day: string) => void
  /** Cria no dia; devolve false se não criou. */
  onCreate: (day: string, text: string) => Promise<boolean>
}

// Desenha a grade. Usa papéis de tabela (`role`) para o leitor de tela dizer em que dia cada cartão está.
export function CardsMonth({ weeks, refDate, today, byDay, prefs, actions, onMove, onCreate }: Props) {
  // Dias que a pessoa abriu com "+N mais".
  const [open, setOpen] = useState<string[]>([])
  // Dia em que o campo de nova tarefa está aberto, e o dia que está embaixo do cartão arrastado.
  const [adding, setAdding] = useState<string | null>(null)
  const [over, setOver] = useState<string | null>(null)
  // O botão "+" usado por último: ao fechar o campo, o foco do teclado volta para ele.
  const plus = useRef<HTMLButtonElement | null>(null)
  const month = parseISODate(refDate).getMonth()
  // Abre o dia se estava fechado; fecha se estava aberto.
  const toggle = (day: string) => setOpen((cur) => (cur.includes(day) ? cur.filter((d) => d !== day) : [...cur, day]))

  // Dia já cheio que vai receber mais um: abre inteiro, para o cartão não sumir dentro do "+N mais".
  const openIfFull = (day: string) => { if (!open.includes(day) && limitDay(byDay[day] ?? [], prefs.perDay).shown.length === prefs.perDay) toggle(day) }

  return (
    // `--kc-cols` = quantas colunas: 7, ou 5 com o fim de semana escondido.
    <div className="kc-month" role="table" aria-label="Mês em cartões" style={{ '--kc-cols': weeks[0]?.length ?? 7 } as CSSProperties}>
      <div className="kc-week kc-dow" role="row">
        {(weeks[0] ?? []).map((d) => { const i = parseISODate(d).getDay(); return <div key={i} role="columnheader" aria-label={WEEKDAYS_LONG[i]}>{WEEKDAYS_SHORT[i]}</div> })}
      </div>
      {weeks.map((week) => (
        <div key={week[0]} className="kc-week" role="row">
          {week.map((day) => {
            const d = parseISODate(day)
            const items = byDay[day] ?? []
            const isOpen = open.includes(day)
            const { shown, hidden } = limitDay(items, isOpen ? 'all' : prefs.perDay)
            // Classes do dia: fim de semana, dia do mês vizinho, hoje e "vai soltar aqui".
            const cls = `kc-day${isWeekend(day) ? ' weekend' : ''}${d.getMonth() !== month ? ' out' : ''}${day === today ? ' today' : ''}${day === over ? ' over' : ''}`
            const name = `${d.getDate()} de ${MONTHS_LONG[d.getMonth()].toLowerCase()}`
            return (
              <div
                key={day} className={cls} role="cell" aria-current={day === today ? 'date' : undefined} aria-label={`${name}${day === today ? ', hoje' : ''}, ${pluralize(items.length, 'item', 'itens')}`}
                // Só aceita soltar tarefas: arquivo ou texto arrastado de fora não faz nada.
                onDragOver={(e) => { if (e.dataTransfer.types.includes('text/task-id')) { e.preventDefault(); e.dataTransfer.dropEffect = 'move'; setOver(day) } }}
                // Passar por cima de um cartão do mesmo dia não conta como sair do dia.
                onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setOver((cur) => (cur === day ? null : cur)) }}
                onDrop={(e) => { e.preventDefault(); setOver(null); const id = Number(e.dataTransfer.getData('text/task-id')); if (!id) return; if (!items.some((c) => c.ev.taskId === id)) openIfFull(day); onMove(id, day) }}
              >
                <div className="kc-head">
                  <button type="button" className="kc-plus" aria-label={`Criar tarefa em ${name}`} title="Criar tarefa" onClick={(e) => { plus.current = e.currentTarget; setAdding(day) }}><Icon name="add" size={16} /></button>
                  {/* No dia 1 aparece também o mês, para saber onde um termina e o outro começa. */}
                  <span className="kc-num" aria-hidden="true">{d.getDate()}{d.getDate() === 1 && ` ${MONTHS_SHORT[d.getMonth()]}`}</span>
                </div>
                {adding === day && (
                  <NewInDay
                    dayName={name} onClose={() => { setAdding(null); plus.current?.focus() }}
                    onCreate={async (text) => {
                      const ok = await onCreate(day, text)
                      if (ok) openIfFull(day)
                      return ok
                    }}
                  />
                )}
                {/* A posição entra na chave porque o Google pode repetir o mesmo id no dia. */}
                {shown.map((c, i) => <EventCard key={`${c.ev.id}-${i}`} card={c} fields={prefs.fields} actions={actions} drag />)}
                {(hidden > 0 || isOpen) && (
                  <button type="button" className="kc-more" aria-expanded={isOpen} aria-label={isOpen ? `Mostrar menos em ${name}` : `Mostrar mais ${hidden} em ${name}`} onClick={() => toggle(day)}>
                    {isOpen ? 'Mostrar menos' : `+${hidden} mais`}
                  </button>
                )}
              </div>
            )
          })}
        </div>
      ))}
    </div>
  )
}
