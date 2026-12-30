// Visão Cartões do Calendário. Recebe da tela os mesmos itens das outras visões (já com Filtros, calendários ligados e espaço
// Trabalho/Pessoal aplicados), monta os cartões e mostra uma das três abas: Calendário, Sem data ou Todas. Carregando e erro do
// mês são da própria tela do Calendário, iguais aos das outras visões. O que grava (mover, concluir, criar) mora em `useCardActions`.

import { useEffect, useMemo, useRef, useState } from 'react'
import { Button, Icon, MiniCalendar, Modal, Tabs, useBreakpoint, usePrefs, type MenuItem } from '../../../../design'
import { addDaysISO, pluralize } from '../../../../design/core/format'
import { useKaguya } from '../../context'
import { DEFAULT_CARD_PREFS, buildCards, cardsByDay, isWeekend, readCardPrefs, visibleWeeks, weekendCount, weeksOf } from '../../lib/cards'
import type { Loaded } from '../../lib/useLoad'
import type { CalEvent, Calendar, Task } from '../../types'
import { EventMenu } from '../EventPopover'
import { MonthList, UndatedList } from './CardsLists'
import { CardsMonth } from './CardsMonth'
import { CardsPhone } from './CardsPhone'
import { CardsProps } from './CardsProps'
import type { CardActions } from './EventCard'
import { isOwnTask, useCardActions } from './useCardActions'
import './cards.css'

type Tab = 'kc-month' | 'kc-undated' | 'kc-all'

interface Props {
  refDate: string
  today: string
  events: CalEvent[]
  /** As tarefas que geraram os eventos: trazem a lista de cada uma. */
  tasks: Task[]
  cals: Calendar[]
  /** Há filtro ligado? Muda a frase de "nada para mostrar" e oferece limpar. */
  filtered: boolean
  onClearFilters: () => void
  onOpen: (ev: CalEvent, pos: { x: number; y: number }) => void
  /** Busca tudo de novo depois de gravar. */
  onRefresh: () => void
  /** Os Filtros ligados esconderiam esta tarefa? */
  hidesTask: (t: Task) => boolean
  /** Celular: escolher um dia muda a data de referência do Calendário. */
  onPickDay: (day: string) => void
  /** Todas as tarefas sem data (já filtradas), e como está a busca delas. */
  undated: Task[]
  undatedStatus: Loaded<Task[]>['status']
  onRetryUndated: () => void
}

// Monta a visão inteira.
export function CardsView({ refDate, today, events, tasks, cals, filtered, onClearFilters, onOpen, onRefresh, hidesTask, onPickDay, undated, undatedStatus, onRetryUndated }: Props) {
  const k = useKaguya()
  const phone = useBreakpoint() === 'sm'
  // Os cinco ajustes, lembrados neste aparelho. `readCardPrefs` troca qualquer valor estranho pelo inicial.
  const [stored, setPrefs] = usePrefs('kaguya-cartoes', DEFAULT_CARD_PREFS)
  const prefs = useMemo(() => readCardPrefs(stored), [stored])
  // A aba não é lembrada: a visão sempre abre no calendário.
  const [tab, setTab] = useState<Tab>('kc-month')
  const [propsOpen, setPropsOpen] = useState(false)
  const { shown, loose, move, toggle, create, isMoving, isBusy } = useCardActions({ events, tasks, undated, onRefresh, hidesTask })

  // Todos os dias da aba: o mês inteiro ou, na grade, também os dias vizinhos da primeira e da última semana.
  const allDays = useMemo(() => {
    const days = weeksOf(refDate).flat()
    return tab === 'kc-all' ? days.filter((d) => d.slice(0, 7) === refDate.slice(0, 7)) : days
  }, [refDate, tab])
  const weeks = useMemo(() => visibleWeeks(refDate, prefs.showWeekends), [refDate, prefs.showWeekends])
  const listColors = useMemo(() => Object.fromEntries(k.projects.map((p) => [p.id, p.color])) as Record<number, string | null>, [k.projects])
  const byDay = useMemo(
    () => cardsByDay(buildCards(prefs.showDone ? shown : shown.filter((e) => !e.done), tasks, cals, prefs.color, listColors)),
    [shown, tasks, cals, prefs.color, prefs.showDone, listColors],
  )
  // O que os ajustes escondem. A tela conta, para nada sumir calado.
  const weekendHidden = prefs.showWeekends ? 0 : weekendCount(allDays, byDay)
  const doneHidden = !prefs.showDone && shown.some((e) => e.done && allDays.includes(e.day))
  // Só interessa o que está nos dias mostrados: a busca traz alguns dias a mais.
  const visibleDays = prefs.showWeekends ? allDays : allDays.filter((d) => !isWeekend(d))
  const empty = visibleDays.every((d) => !byDay[d]?.length)
  // Menu de ações aberto, e a tarefa para a qual se está escolhendo um dia.
  const [menu, setMenu] = useState<{ ev: CalEvent; pos: { x: number; y: number } } | null>(null)
  // `day` vazio = tarefa ainda sem data.
  const [picking, setPicking] = useState<{ taskId: number; title: string; day: string } | null>(null)
  // Quem tinha o foco quando o menu abriu: volta para lá se a pessoa desistir de escolher o dia.
  const back = useRef<HTMLElement | null>(null)
  // Tarefa que acabou de mudar de dia pelo menu. O cartão é redesenhado no dia novo, e o foco do teclado vai junto com ele.
  const view = useRef<HTMLDivElement>(null)
  const follow = useRef<number | null>(null)
  useEffect(() => {
    if (follow.current === null) return
    // No celular o cartão vai para outro dia e sai da lista: aí o foco fica no nome do dia mostrado.
    const at = view.current?.querySelector<HTMLElement>(`[data-task="${follow.current}"] .kc-dots`) ?? view.current?.querySelector<HTMLElement>('.kc-day-title')
    follow.current = null
    at?.focus()
  }, [byDay])
  const moveByMenu = (taskId: number, from: string, day: string) => { follow.current = from === day ? null : taskId; void move(taskId, day) }

  const actions: CardActions = {
    onOpen,
    onMenu: (ev, pos) => { back.current = document.activeElement as HTMLElement | null; setMenu({ ev, pos }) },
    onToggle: (ev) => void toggle(ev),
    isOwn: isOwnTask,
    isSaving: (ev) => !!ev.taskId && (isMoving(ev.taskId) || isBusy(ev.taskId)),
  }
  // "Mudar dia" sem arrastar, por toque ou teclado. O dia em que a tarefa já está não aparece como opção.
  const dayItems = (ev: CalEvent): MenuItem[] => {
    if (!isOwnTask(ev)) return []
    const to = (id: string, label: string, day: string): MenuItem[] => (ev.day === day ? [] : [{ id, label, onSelect: () => moveByMenu(ev.taskId!, ev.day, day) }])
    return [
      ...to('today', 'Mudar para hoje', today),
      ...to('tomorrow', 'Mudar para amanhã', addDaysISO(today, 1)),
      { id: 'pick', label: 'Mudar para outro dia…', onSelect: () => setPicking({ taskId: ev.taskId!, title: ev.title, day: ev.day }) },
    ]
  }
  // Fecha a escolha de dia e devolve o foco ao cartão, se ele ainda estiver na tela.
  const closePicker = () => { setPicking(null); if (back.current?.isConnected) back.current.focus() }

  return (
    <>
      <div className="kc-top" data-props={propsOpen || undefined}>
        <Tabs
          label="Abas de Cartões" value={tab} onChange={(id) => setTab(id as Tab)}
          tabs={[{ id: 'kc-month', label: 'Calendário' }, { id: 'kc-undated', label: undatedStatus === 'ok' ? `Sem data · ${loose.length}` : 'Sem data' }, { id: 'kc-all', label: 'Todas' }]}
        />
        {/* Um interruptor: o segundo clique fecha. No celular fica só o ícone, com o nome para o leitor de tela. */}
        <button type="button" className="kc-props-btn" aria-label="Propriedades" title="Propriedades" aria-expanded={propsOpen} onClick={() => setPropsOpen((v) => !v)}>
          <Icon name="prefs" size={16} /><span>Propriedades</span>
        </button>
      </div>
      <div className="kc-view" ref={view} role="tabpanel" id={`ds-panel-${tab}`} aria-labelledby={`ds-tab-${tab}`}>
        {tab === 'kc-undated' ? (
          <UndatedList
            items={loose} status={undatedStatus} onRetry={onRetryUndated} today={today} filtered={filtered} onClearFilters={onClearFilters}
            onOpen={(id) => k.openTask(id)} onDay={(t, day) => void move(t.id!, day)} onPick={(t) => { back.current = document.activeElement as HTMLElement | null; setPicking({ taskId: t.id!, title: t.title, day: '' }) }}
          />
        ) : (
          <>
            {weekendHidden > 0 && (
              <p className="kc-empty">
                {pluralize(weekendHidden, 'item', 'itens')} no fim de semana {weekendHidden === 1 ? 'está escondido' : 'estão escondidos'}.
                <Button size="sm" onClick={() => setPrefs({ showWeekends: true })}>Mostrar</Button>
              </p>
            )}
            {/* No celular a lista do dia já diz "Nada neste dia"; a frase do mês só aparece se foi um filtro ou ajuste que escondeu. */}
            {empty && weekendHidden === 0 && (!phone || tab === 'kc-all' || filtered || doneHidden) && (
              <p className="kc-empty" role="status">
                {doneHidden ? 'O que havia neste mês já foi concluído.' : filtered ? 'Nada aparece com esses filtros.' : 'Nada marcado neste mês.'}
                {doneHidden ? <Button size="sm" onClick={() => setPrefs({ showDone: true })}>Mostrar concluídas</Button> : filtered && <Button size="sm" onClick={onClearFilters}>Limpar</Button>}
              </p>
            )}
            {tab === 'kc-all' ? <MonthList days={visibleDays} today={today} byDay={byDay} prefs={prefs} actions={actions} />
              : phone ? <CardsPhone weeks={weeks} refDate={refDate} today={today} byDay={byDay} prefs={prefs} actions={actions} onPick={onPickDay} onCreate={create} />
                // A `key` recomeça a grade a cada mês, com todos os dias fechados.
                : <CardsMonth key={refDate.slice(0, 7)} weeks={weeks} refDate={refDate} today={today} byDay={byDay} prefs={prefs} actions={actions} onMove={(id, day) => void move(id, day)} onCreate={create} />}
          </>
        )}
      </div>
      {propsOpen && <CardsProps prefs={prefs} onChange={setPrefs} phone={phone} onClose={() => setPropsOpen(false)} />}
      {menu && <EventMenu ev={menu.ev} cals={cals} pos={menu.pos} extra={dayItems(menu.ev)} onClose={() => setMenu(null)} onRefresh={onRefresh} onOpen={() => { onOpen(menu.ev, menu.pos); setMenu(null) }} />}
      {picking && (
        <Modal title="Mudar de dia" size="sm" onClose={closePicker}>
          <p className="kc-pick-name">{picking.title}</p>
          <div className="kc-pick"><MiniCalendar value={picking.day} today={today} onPick={(day) => { closePicker(); moveByMenu(picking.taskId, picking.day, day) }} /></div>
        </Modal>
      )}
    </>
  )
}
