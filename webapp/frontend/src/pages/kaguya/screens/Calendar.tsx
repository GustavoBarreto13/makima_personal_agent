// Calendário (Calendar Hub): Dia, Semana, Mês e Cartões com as tarefas da Kaguya, os eventos do Google e os itens dos outros agentes
// (finanças, livros, diário…) lado a lado. Criar arrastando um horário vazio, mover e redimensionar tarefas e eventos
// (com Desfazer), soltar tarefas da bandeja na grade, arrastar tarefas entre dias no mês, abrir/concluir pelo evento e a
// faixa de expediente (com almoço e as exceções por dia) desenhada na grade. Respeita o espaço Trabalho/Pessoal.

import { useCallback, useEffect, useMemo, useState } from 'react'
import { ErrorState, Icon, LoadingState, Page, toast } from '../../../design'
import { MONTHS_LONG, WEEKDAYS_SHORT, parseISODate } from '../../../design/core/format'
import { gcalCalendarId, kaguyaApi } from '../api'
import { CalendarSide, type GcalStatus } from '../components/CalendarSide'
import { EventMenu, EventPopover } from '../components/EventPopover'
import { CardsView } from '../components/cards/CardsView'
import { MonthGrid } from '../components/MonthGrid'
import { TimeGrid, type Placement } from '../components/TimeGrid'
import { useKaguya } from '../context'
import { moveToDay } from '../lib/actions'
import {
  gcalToEvent, hubToEvent, isGcalId, isoWeek, localISO, shiftRef, taskToEvent, visibleInSpace, visibleRange, windowFor, workBand, type CalView, type GcalRaw,
} from '../lib/calendar'
import { useLoad } from '../lib/useLoad'
import { useTaskFilter } from '../lib/useTaskFilter'
import type { CalEvent, Calendar, Task } from '../types'

// Chave do localStorage que lembra se o usuário prefere Dia, Semana, Mês ou Cartões.
const VIEW_KEY = 'kaguya-next:calendar-view'
// Lista vazia com referência fixa: evita recalcular os memos a cada render enquanto carrega.
const NO_TASKS: Task[] = []
// Mensagem de erro amigável: esconde o genérico "HTTP 400" e usa o texto de reserva.
const reason = (e: unknown, fallback: string) => (e instanceof Error && e.message && !/^HTTP \d+$/.test(e.message) ? e.message : fallback)

// Lê a visão salva; sem valor válido (ou sem armazenamento) começa na Semana.
function readView(): CalView {
  try { const v = localStorage.getItem(VIEW_KEY); if (v === 'day' || v === 'week' || v === 'month' || v === 'cards') return v } catch { /* sem armazenamento */ }
  return 'week'
}

// Título do cabeçalho: "seg, 5 de dezembro" no Dia; "dezembro de 2026" nas demais.
export function title(view: CalView, ref: string): string {
  const d = parseISODate(ref)
  if (view === 'day') return `${WEEKDAYS_SHORT[d.getDay()]}, ${d.getDate()} de ${MONTHS_LONG[d.getMonth()].toLowerCase()}`
  return `${MONTHS_LONG[d.getMonth()].toLowerCase()} de ${d.getFullYear()}`
}

// Tela do Calendário: busca tarefas, itens do hub e eventos do Google da janela visível e monta a grade (Dia/Semana) ou o Mês.
export function Calendar() {
  const k = useKaguya()
  // Modo de visualização atual do calendário (dia, semana, mês ou cartões).
  const [view, setViewState] = useState<CalView>(readView) // visão atual, lembrada no navegador
  // Em Cartões a lateral começa fechada: com ela aberta, cada dia fica estreito demais para ler. As outras visões não mudam.
  const [sideOpen, setSideOpen] = useState(false)
  // Data de referência usada para calcular a janela visível.
  const [ref, setRef] = useState(k.today) // dia de referência da janela visível
  // Contador local incrementado para forçar recarga das fontes do calendário.
  const [keyed, setKeyed] = useState(0) // sobe quando algo muda no calendário (cor, visibilidade, mover…)
  // Estado do popover de pré-visualização do evento clicado.
  const [popover, setPopover] = useState<{ ev: CalEvent; pos: { x: number; y: number } } | null>(null) // pré-visualização do evento clicado
  // Estado do menu de contexto aberto sobre um evento.
  const [menu, setMenu] = useState<{ ev: CalEvent; pos: { x: number; y: number } } | null>(null) // menu de contexto do evento
  // Cópia otimista das fontes de calendário durante edições locais.
  const [localCals, setLocalCals] = useState<Calendar[] | null>(null) // atualização otimista de cor/visibilidade/contexto

  // Janela de datas (início, fim e dias) da visão atual.
  const win = useMemo(() => windowFor(view, ref), [view, ref])
  const deps = [win.start, win.end, k.rev, keyed, k.space]
  // Tarefas da Kaguya dentro da janela de datas atual.
  const tasks = useLoad(() => kaguyaApi.calendar(win.start, win.end, undefined, k.space), deps)
  // Itens agregados de outros agentes (hub) para a janela atual.
  const hub = useLoad(() => kaguyaApi.calendarAggregate(win.start, win.end).then((r) => r.items).catch(() => []), deps)
  // Eventos do Google Calendar para a janela atual.
  const gcal = useLoad<GcalRaw[]>(() => kaguyaApi.calendarEvents(win.start, win.end).catch(() => []), deps)
  // Lista de fontes de calendário configuradas pelo usuário.
  const sources = useLoad(() => kaguyaApi.calendarSources().catch(() => [] as Calendar[]), [keyed])
  // Status de conexão com o Google Calendar.
  const status = useLoad<GcalStatus>(() => kaguyaApi.gcalStatus().catch(() => ({ connected: false, reason: 'Erro ao verificar a autenticação' })), [])
  // Preferências de horário de expediente e sono.
  const sched = useLoad(() => kaguyaApi.schedule.get().catch(() => null), [k.rev])
  // Exceções pontuais de expediente por data.
  const overrides = useLoad(() => kaguyaApi.schedule.overrides().catch(() => []), [k.rev])
  // Todas as tarefas abertas usadas para montar a bandeja de itens sem data.
  // Se falhar, a bandeja das outras visões só some, como sempre. Em Cartões a aba "Sem data" avisa e deixa tentar de novo.
  const undatedAll = useLoad(() => kaguyaApi.viewTasks('all', k.space), [k.rev, k.space])

  // `cals` = fontes de calendário; `localCals` guarda a edição otimista até o servidor confirmar.
  const cals: Calendar[] = localCals ?? (sources.state.status === 'ok' ? sources.state.data : [])
// Lista de tarefas carregadas na janela atual, ou lista vazia estável durante o carregamento.
  const taskList: Task[] = useMemo(() => (tasks.state.status === 'ok' ? tasks.state.data : NO_TASKS), [tasks.state])
  // O mesmo modal de Filtros do resto da Kaguya. Vale só para o que é da Kaguya (tarefas, eventos e aniversários dela):
  // o Google e os itens dos outros agentes seguem como estão.
  const f = useTaskFilter({ scope: 'calendar', tasks: taskList, showProject: true, showGroup: true })
  // Tarefas da janela após aplicar os filtros ativos da Kaguya.
  const filteredTasks = useMemo(() => f.apply(taskList), [f.apply, taskList]) // eslint-disable-line react-hooks/exhaustive-deps

  // Junta tarefas, itens do hub e eventos do Google num formato único e aplica o espaço (Trabalho/Pessoal).
  const events = useMemo(() => {
    const own = filteredTasks.flatMap((t) => { const e = taskToEvent(t); return e ? [e] : [] })
    const hubEv = (hub.state.status === 'ok' ? hub.state.data : []).map(hubToEvent)
    // O filtro de visibilidade dos calendários Google é local: ligar/desligar é instantâneo e reversível, sem nova consulta.
    const visibleGcal = new Set(cals.filter((c) => isGcalId(c.id) && c.visible !== false).map((c) => c.id))
    const google = (gcal.state.status === 'ok' ? gcal.state.data : []).map(gcalToEvent).filter((e) => visibleGcal.has(e.cal))
    return [...own, ...hubEv, ...google].filter((e) => visibleInSpace(e, k.space, cals))
  }, [filteredTasks, hub.state, gcal.state, cals, k.space])

  // Faixa de expediente (com almoço e exceções) de cada dia visível, desenhada atrás dos eventos.
  const bands = useMemo(() => {
    const prefs = sched.state.status === 'ok' ? sched.state.data : null
    const ov = overrides.state.status === 'ok' ? overrides.state.data : []
    return Object.fromEntries(win.days.map((d) => [d, workBand(d, prefs, ov)]))
  }, [win.days, sched.state, overrides.state])

  // Bandeja: tarefas com data na janela mas sem horário, para arrastar para a grade.
  const unscheduled = useMemo(() => filteredTasks.filter((t) => !t.is_virtual && t.due_date && win.days.includes(t.due_date) && !t.start_at && !t.due_time && !t.completed_at), [filteredTasks, win.days])
  // Tarefas abertas sem data nenhuma (subtarefas ficam de fora). A aba "Sem data" de Cartões usa todas; a bandeja, só as 8 primeiras.
  const applyFilters = f.apply
  const undatedList = useMemo(
    () => (undatedAll.state.status === 'ok' ? applyFilters(undatedAll.state.data.filter((t) => !t.due_date && !t.completed_at && !t.parent_id)) : NO_TASKS),
    [undatedAll.state, applyFilters],
  )
  const undated = useMemo(() => undatedList.slice(0, 8), [undatedList])

  // Troca a visão e lembra a escolha; falha de armazenamento só significa "não lembra".
  const setView = (v: CalView) => { setViewState(v); try { localStorage.setItem(VIEW_KEY, v) } catch { /* só não lembra */ } }
  // Fecha popovers/menus e recarrega tudo (incrementar `keyed` refaz as consultas locais; `k.reload` avisa o resto da Kaguya).
  const refresh = useCallback(() => { setPopover(null); setMenu(null); setKeyed((n) => n + 1); k.reload() }, [k])
  // Acha uma tarefa carregada pelo id.
  const taskById = useCallback((id: number) => taskList.find((t) => t.id === id), [taskList])

  // ── Gravações (com Desfazer) ────────────────────────────────────────────────

  // Move a tarefa para o dia e grava o bloco de horário (início e fim).
  const saveBlock = async (taskId: number, day: string, startMin: number, endMin: number) => {
    await kaguyaApi.updateTask(taskId, { due_date: day })
    await kaguyaApi.setTimeBlock(taskId, { start_at: localISO(day, startMin), end_at: localISO(day, endMin) })
  }
  // Desfazer: devolve vencimento e bloco de tempo ao que eram (ou limpa o bloco se não havia).
  const restoreTask = async (t: Task | undefined, taskId: number) => {
    if (!t) return
    await kaguyaApi.updateTask(taskId, { due_date: t.due_date ?? null })
    if (t.start_at) await kaguyaApi.setTimeBlock(taskId, { start_at: t.start_at, end_at: t.end_at ?? undefined })
    else await kaguyaApi.clearTimeBlock(taskId)
  }

  // Arrastar um evento: tarefa vira novo bloco; evento do Google é atualizado lá. Ambos com Desfazer.
  const onMove = async (ev: CalEvent, to: Placement, from: Placement) => {
    try {
      if (ev.taskId) {
        const before = taskById(ev.taskId)
        await saveBlock(ev.taskId, to.day, to.startMin, to.endMin)
        toast(`“${ev.title}” movida.`, { tone: 'success', undo: () => { void restoreTask(before, ev.taskId!).then(refresh).catch(() => toast('Não foi possível desfazer.', { tone: 'error' })) } })
      } else if (isGcalId(ev.cal)) {
        await kaguyaApi.updateCalendarEvent(ev.id, { start: localISO(to.day, to.startMin), end: localISO(to.day, to.endMin), day: to.day, calendar_id: gcalCalendarId(ev.cal) })
        toast(`“${ev.title}” movido.`, { tone: 'success', undo: () => { void kaguyaApi.updateCalendarEvent(ev.id, { start: localISO(from.day, from.startMin), end: localISO(from.day, from.endMin), day: from.day, calendar_id: gcalCalendarId(ev.cal) }).then(refresh).catch(() => toast('Não foi possível desfazer.', { tone: 'error' })) } })
      }
      refresh()
    } catch (e) { toast(reason(e, 'Não foi possível mover.'), { tone: 'error' }); refresh() }
  }

  // Esticar/encurtar um evento: muda só o horário final (ou início).
  const onResize = async (ev: CalEvent, to: Placement) => {
    try {
      if (ev.taskId) await kaguyaApi.setTimeBlock(ev.taskId, { start_at: localISO(to.day, to.startMin), end_at: localISO(to.day, to.endMin) })
      else if (isGcalId(ev.cal)) await kaguyaApi.updateCalendarEvent(ev.id, { start: localISO(to.day, to.startMin), end: localISO(to.day, to.endMin), day: to.day, calendar_id: gcalCalendarId(ev.cal) })
      refresh()
    } catch (e) { toast(reason(e, 'Não foi possível redimensionar.'), { tone: 'error' }); refresh() }
  }

  // Soltar uma tarefa num horário da grade: vencimento no dia + bloco de tempo (padrão 30 min).
  const onDropTask = async (taskId: number, day: string, startISO: string) => {
    const before = taskById(taskId)
    try {
      await kaguyaApi.updateTask(taskId, { due_date: day })
      await kaguyaApi.setTimeBlock(taskId, { start_at: startISO })
      toast('Tarefa agendada.', { tone: 'success', undo: () => { void (before ? restoreTask(before, taskId) : kaguyaApi.updateTask(taskId, { due_date: null })).then(refresh).catch(() => toast('Não foi possível desfazer.', { tone: 'error' })) } })
      refresh()
    } catch (e) { toast(reason(e, 'Não foi possível agendar.'), { tone: 'error' }) }
  }

  // Soltar uma tarefa num dia do mês: a data muda e o horário reservado vai junto, com a mesma hora e duração.
  // O aviso com Desfazer e a mensagem de erro já saem de `moveToDay`.
  const onDropDay = async (taskId: number, day: string) => {
    const before = taskById(taskId)
    // O dia em que a tela mostra a tarefa: o do horário reservado ou, sem ele, a data. Tarefa sem data não está em dia nenhum.
    const from = before ? taskToEvent(before)?.day : undefined
    if (from === day) return
    await moveToDay({ reload: refresh }, { id: taskId, title: before?.title }, day, from)
  }

  // Arrastar num horário vazio abre "Nova tarefa" já com dia, hora e duração em minutos.
  const onCreate = (day: string, startISO: string, endISO: string) => {
    const s = new Date(startISO)
    const e = new Date(endISO)
    // Dois dígitos (09:05).
    const pad = (n: number) => String(n).padStart(2, '0')
    k.newTask({ due: day, time: `${pad(s.getHours())}:${pad(s.getMinutes())}`, duration: (e.getTime() - s.getTime()) / 60000 })
  }

  // ── Fontes (otimista: reverte se a gravação falhar) ──────────────────────────

  // Muda cor/visibilidade/espaço de uma fonte de calendário: aplica já na tela e reverte se o servidor falhar.
  const patchSource = async (cal: Calendar, patch: Partial<Calendar>, body: { visible?: boolean; color?: string; context?: 'personal' | 'work' }) => {
    const prev = cals
    setLocalCals(cals.map((c) => (c.id === cal.id ? { ...c, ...patch } : c)))
    try { await kaguyaApi.setCalendarPref(cal.id, body); setKeyed((n) => n + 1) } catch (e) { setLocalCals(prev); toast(reason(e, 'Não foi possível salvar.'), { tone: 'error' }) }
  }

  // Só mostra o carregando de tela cheia na primeira carga; eventos e expediente chegam depois sem travar.
  const loading = tasks.state.status === 'loading' || sources.state.status === 'loading'
  // Vai para a visão de um dia específico.
  const goDay = (iso: string) => { setRef(iso); setView('day') }

  const hint = useHint()
  // Faixa de horas exibida na grade (esconde a madrugada sem eventos, se a preferência estiver ligada).
  const range = useMemo(() => visibleRange(sched.state.status === 'ok' ? sched.state.data : null, events, k.prefs.calHideSleep), [sched.state, events, k.prefs.calHideSleep])
  return (
    <Page full fill className="kn-cal kn-legacy">
     <div className="calx" data-variant={k.prefs.calVariant} data-col={k.prefs.calSide}>
      <div className={`cal-bar${view === 'cards' ? ' kc-bar' : ''}`}>
        <div className="cal-title">
          <span className="cal-month">{title(view, ref)}</span>
          {view === 'week' && <span className="cal-week-lbl">SEMANA {isoWeek(ref)}</span>}
        </div>
        <div className="cal-spacer" />
        <div className="cal-nav">
          <button type="button" className="cal-iconbtn" aria-label="Período anterior" title="Período anterior" onClick={() => setRef(shiftRef(view, ref, -1))}><Icon name="left" size={15} /></button>
          <button type="button" className="cal-today" onClick={() => setRef(k.today)}>Hoje</button>
          <button type="button" className="cal-iconbtn" aria-label="Próximo período" title="Próximo período" onClick={() => setRef(shiftRef(view, ref, 1))}><Icon name="right" size={15} /></button>
        </div>
        <button type="button" className={`cal-today cal-filter${f.activeCount > 0 ? ' on' : ''}`} aria-pressed={f.activeCount > 0} title="Filtrar o que é da Kaguya (tarefas, eventos e aniversários)" onClick={f.open}>
          <Icon name="filter" size={14} />{f.activeCount > 0 ? `Filtros · ${f.activeCount}` : 'Filtros'}
        </button>
        {f.activeCount > 0 && <button type="button" className="cal-iconbtn" aria-label="Limpar os filtros do calendário" title="Limpar os filtros" onClick={f.clearAll}><Icon name="close" size={15} /></button>}
        {view === 'cards' && (
          <button type="button" className={`cal-today cal-filter${sideOpen ? ' on' : ''}`} aria-expanded={sideOpen} title={sideOpen ? 'Fechar os calendários' : 'Escolher quais calendários aparecem'} onClick={() => setSideOpen((v) => !v)}>
            <Icon name="calendar" size={14} />Calendários
          </button>
        )}
        {/* Esconder o sono só faz sentido onde há grade de horas (Dia e Semana). */}
        {view !== 'month' && view !== 'cards' && (
          <button type="button" className={`cal-iconbtn${k.prefs.calHideSleep ? ' on' : ''}`} aria-pressed={k.prefs.calHideSleep} title={k.prefs.calHideSleep ? 'Mostrar as 24 horas' : 'Ocultar o período de sono'} aria-label={k.prefs.calHideSleep ? 'Mostrar as 24 horas' : 'Ocultar o período de sono'} onClick={() => k.setPrefs({ calHideSleep: !k.prefs.calHideSleep })}>
            <Icon name="moon" size={15} />
          </button>
        )}
        <div className="cal-seg kc-seg" role="group" aria-label="Visão do calendário">
          {([['day', 'Dia'], ['week', 'Semana'], ['month', 'Mês'], ['cards', 'Cartões']] as [CalView, string][]).map(([v, label]) => (
            <button key={v} type="button" className={view === v ? 'on' : ''} aria-pressed={view === v} onClick={() => setView(v)}>{label}</button>
          ))}
        </div>
      </div>

      <div className="cal-body">
        <div className="cal-stage">
          {tasks.state.status === 'error' && <ErrorState onRetry={tasks.retry} />}
          {loading && <LoadingState variant="card" count={2} />}
          {!loading && tasks.state.status === 'ok' && (view === 'cards' ? (
            <CardsView
              refDate={ref} today={k.today} events={events} tasks={filteredTasks} cals={cals}
              filtered={f.activeCount > 0} onClearFilters={f.clearAll} onOpen={(ev, pos) => setPopover({ ev, pos })}
              onRefresh={refresh} hidesTask={(t) => f.apply([t]).length === 0}
              onPickDay={setRef} undated={undatedList} undatedStatus={undatedAll.state.status} onRetryUndated={undatedAll.retry}
            />
          ) : view === 'month' ? (
            <MonthGrid
              days={win.days} refDate={ref} today={k.today} events={events} cals={cals}
              onDay={goDay} onOpen={(ev, pos) => { setMenu(null); setPopover({ ev, pos }) }} onMenu={(ev, pos) => { setPopover(null); setMenu({ ev, pos }) }}
              onDropTask={(id, day) => void onDropDay(id, day)}
            />
          ) : (
            <TimeGrid
              days={win.days} today={k.today} events={events} cals={cals} bands={bands}
              onOpen={(ev, pos) => { setMenu(null); setPopover({ ev, pos }) }} onMenu={(ev, pos) => { setPopover(null); setMenu({ ev, pos }) }}
              onMove={(ev, to, from) => void onMove(ev, to, from)} onResize={(ev, to) => void onResize(ev, to)}
              onCreate={onCreate} onDropTask={(id, day, iso) => void onDropTask(id, day, iso)} range={range}
            />
          ))}
          {/* A dica fala da grade de horas e de arrastar: em Cartões ela não se aplica. */}
          {view !== 'cards' && <div className={`cal-hint${hint ? ' show' : ''}`}>{window.matchMedia?.('(hover: none)').matches ? 'Toque em um horário vazio para criar • Toque num evento para ver os detalhes' : 'Clique em um horário vazio para criar • Arraste para mover • Solte uma tarefa da lateral na grade para agendar'}</div>}
        </div>
        {(view !== 'cards' || sideOpen) && <CalendarSide
          refDate={ref} today={k.today} onPick={(iso) => setRef(iso)} cals={cals} gcal={status.state.status === 'ok' ? status.state.data : null}
          onToggle={(c) => void patchSource(c, { visible: c.visible === false }, { visible: c.visible === false })}
          onContext={(c) => { const next = c.context === 'work' ? 'personal' : 'work'; void patchSource(c, { context: next }, { context: next }) }}
          onColor={(c, color) => void patchSource(c, { color }, { color })}
          unscheduled={unscheduled} undated={undated} onOpenTask={(id) => k.openTask(id)}
        />}
      </div>

      {f.modal}
      {popover && <EventPopover ev={popover.ev} cals={cals} pos={popover.pos} onClose={() => setPopover(null)} onRefresh={refresh} />}
      {menu && <EventMenu ev={menu.ev} cals={cals} pos={menu.pos} onClose={() => setMenu(null)} onRefresh={refresh} onOpen={() => { setPopover(menu); setMenu(null) }} />}
     </div>
    </Page>
  )
}

/** A dica de uso aparece ao entrar na tela e some depois de 4,2 s (como no calendário antigo). */
// Hook que controla a exibição temporária da dica de uso do calendário.
function useHint(): boolean {
  // Indica se a barra de dica ainda está visível.
  const [on, setOn] = useState(true) // dica visível?
  // Some sozinha depois de 4,2 s.
  useEffect(() => { const t = window.setTimeout(() => setOn(false), 4200); return () => window.clearTimeout(t) }, [])
  return on
}
