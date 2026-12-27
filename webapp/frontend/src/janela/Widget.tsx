// Widget da área de trabalho (spec 093, história 11): Meu dia, agenda, foco ou hábitos, um por janela.
//
// O visual segue os widgets do TickTick: cartão que deixa ver o papel de parede, grupos que recolhem e horário à direita.
// Usa as mesmas linhas do Hoje, com o mesmo Desfazer. O que parece saúde aparece como "Item privado" até a pessoa
// tocar no olho deste widget: a área de trabalho fica à vista de quem passa.

import { useEffect, useState, type CSSProperties, type FormEvent, type ReactNode } from 'react'
import { Navigate, useParams } from 'react-router-dom'
import { Button, ErrorState, Icon, IconButton, LoadingState, Menu, toast } from '../design'
import { addDaysISO, parseISODate, WEEKDAYS_LONG } from '../design/core/format'
import { onOfflineSynced, usePendingWrites } from '../lib/offlineWrites'
import { listWidgets, revealWidget, type WidgetKind } from '../native/desktop'
import { kaguyaApi } from '../pages/kaguya/api'
import { createFromCapture } from '../pages/kaguya/components/QuickAddBar'
import { taskParser } from '../pages/kaguya/lib/quickAdd'
import { PRIORITY_LABEL } from '../pages/kaguya/lib/taskView'
import { AgendaRow } from '../pages/makima/components/Agenda'
import { Stale } from '../pages/makima/components/Stale'
import { useLoad, type Loaded } from '../pages/makima/lib'
import { makimaApi } from '../pages/makima/makimaApi'
import type { HubEvent, Step, WidgetHabit } from '../pages/makima/types'
import { failed, saved } from '../pages/makima/undo'
import '../pages/makima/makima.css'
import { FilterBar, FilterSheet, passes, toQuery, useFilters, type FilterKind, type Filters } from './filters'
import { Foco } from './Foco'
import { TransparencySlider, useHasGlass } from './glass'
import { Frame, useOpenOut } from './Janela'

/** Nome, agente e tela completa de cada tipo. A galeria em Preferências usa a mesma lista. */
export const WIDGET_KINDS: Record<WidgetKind, { title: string; agent: 'kaguya'; href: string }> = {
  dia: { title: 'Meu dia', agent: 'kaguya', href: '/' },
  agenda: { title: 'Agenda', agent: 'kaguya', href: '/kaguya/calendario' },
  foco: { title: 'Foco', agent: 'kaguya', href: '/kaguya/foco' },
  habitos: { title: 'Hábitos', agent: 'kaguya', href: '/kaguya/habitos' },
}

/** Um widget fica aberto o dia todo: atualizar pouco poupa o computador. Mexer na janela atualiza na hora. */
const REFRESH_MS = 5 * 60_000
/** Mais que isto de uma vez vira cobrança; o resto abre em um toque. */
const FEW = 5

export function Widget() {
  const { kind = '', id = '' } = useParams()
  const known = WIDGET_KINDS[kind as WidgetKind]
  const [reveal, setReveal] = useState(false)
  const [menu, setMenu] = useState(false)
  const [choosing, setChoosing] = useState(false)
  const [tuning, setTuning] = useState(false)
  const glass = useHasGlass()
  const [filters, setFilters] = useFilters(id)
  const go = useOpenOut()
  useEffect(() => {
    const read = () => void listWidgets().then((r) => setReveal(r?.widgets.find((w) => w.id === Number(id))?.reveal ?? false), () => {})
    read()
    window.addEventListener('makima:widgets', read)
    return () => window.removeEventListener('makima:widgets', read)
  }, [id])
  if (!known) return <Navigate to="/" replace />
  const flip = () => void revealWidget(Number(id), !reveal).then(() => setReveal(!reveal), () => toast('Não consegui guardar a escolha.', { tone: 'error' }))
  const filtered = Object.keys(filters).length > 0
  const tools = (
    <span className="jn-menu">
      {kind !== 'foco' && <IconButton icon="filter" size={18} label="Filtros" aria-haspopup="dialog" data-on={filtered || undefined} onClick={() => setChoosing(true)} />}
      <IconButton icon="more" size={18} label="Opções do widget" aria-haspopup="menu" aria-expanded={menu} onClick={() => setMenu((open) => !open)} />
      {menu && <Menu label="Opções do widget" onClose={() => setMenu(false)} items={[
        { id: 'reveal', icon: reveal ? 'eye-off' : 'eye', label: reveal ? 'Esconder itens privados' : 'Mostrar itens privados', onSelect: flip },
        ...(glass ? [{ id: 'glass', icon: 'prefs' as const, label: 'Transparência', onSelect: () => setTuning(true) }] : []),
        { id: 'open', icon: 'outlink', label: 'Abrir na Makima', onSelect: () => go(known.href) },
      ]} />}
    </span>
  )
  return (
    <Frame agent={known.agent} title={known.title} tools={tools}>
      {/* Aqui dentro, e não numa folha por cima: a folha taparia justamente o que está mudando. */}
      {tuning && (
        <section className="jn-tune" aria-label="Transparência">
          <TransparencySlider />
          <Button size="sm" onClick={() => setTuning(false)}>Pronto</Button>
        </section>
      )}
      {kind === 'foco' ? <Foco discreet={!reveal} /> : (
        <div className="jn-widget" data-kind={kind}>
          <FilterBar filters={filters} reveal={reveal} onOpen={() => setChoosing(true)} onChange={setFilters} />
          {kind === 'agenda' ? <Agenda filters={filters} reveal={reveal} />
            : kind === 'habitos' ? <Habits show={filters.show} reveal={reveal} />
              // A chave faz a lista recomeçar quando o filtro muda, em vez de mostrar por um instante a anterior.
              : filtered ? <Found key={toQuery(filters)} filters={filters} reveal={reveal} onChange={setFilters} />
                : <Day reveal={reveal} />}
        </div>
      )}
      {choosing && <FilterSheet kind={kind as FilterKind} filters={filters} onChange={setFilters} onClose={() => setChoosing(false)} />}
    </Frame>
  )
}

/** Grupo com título que recolhe. Só o de hoje nasce aberto, para o widget não virar uma parede de tarefas. */
function Group({ title, count, open: start = false, children }: { title: string; count: number; open?: boolean; children: ReactNode }) {
  const [open, setOpen] = useState(start)
  return (
    <section>
      <h2><button type="button" className="jn-group" aria-expanded={open} onClick={() => setOpen(!open)}>
        <Icon name="down" size={14} />{title}{!open && count > 0 && <span>{count}</span>}
      </button></h2>
      {open && children}
    </section>
  )
}

/** Campo do topo do Meu dia: escreve, Enter, pronto. Entende "amanhã 15h", como a captura da Kaguya. Com filtro, nasce na lista e no dia dele. */
function AddTask({ due, list, refresh }: { due?: string; list?: string; refresh: () => void }) {
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const send = async (e: FormEvent) => {
    e.preventDefault()
    if (!text.trim() || busy) return
    setBusy(true)
    try {
      const parsed = taskParser(text)
      // As listas só importam quando o texto cita uma (@casa).
      const projects = parsed.fields.place ? (await kaguyaApi.sidebar()).projects : []
      const id = await createFromCapture(parsed, { projects, due, projectId: list ? Number(list) : undefined })
      if (id === false) return // o motivo já apareceu; o texto fica para tentar de novo
      setText('')
      if (id === 0) return // sem internet: ficou guardada no aparelho
      // Próxima ação: sem isto ela nasceria no Backlog, que não aparece no dia. Se falhar, a tarefa continua criada.
      await kaguyaApi.updateTask(id, { gtd_status: 'next_action' }).catch(() => {})
      saved('Tarefa criada', () => kaguyaApi.remove(id), refresh)
    } catch {
      toast('Não consegui criar agora. Tente de novo.', { tone: 'error' })
    } finally {
      setBusy(false)
    }
  }
  return (
    <form className="jn-add" onSubmit={(e) => void send(e)}>
      <Icon name="add" size={16} />
      <input aria-label="Adicionar tarefa" placeholder="Adicionar tarefa" maxLength={300} value={text} onChange={(e) => setText(e.target.value)} />
    </form>
  )
}

/** "Hoje", "Amanhã" ou o dia da semana. */
const dayName = (day: string, today: string) => {
  if (day === today) return 'Hoje'
  if (day === addDaysISO(today, 1)) return 'Amanhã'
  const name = WEEKDAYS_LONG[parseISODate(day).getDay()]
  return name[0].toUpperCase() + name.slice(1)
}

const nameOf = (item: { title: string; private?: boolean }, reveal: boolean) => (item.private && !reveal ? 'Item privado' : item.title)

/** Segunda linha: lista, prioridade e etiquetas. Item privado não mostra nada disso, porque a lista já o entregaria. */
function Details({ item, reveal, extra }: { item: HubEvent; reveal: boolean; extra?: string }) {
  if (item.private && !reveal) return null
  const { list, priority = 0, tags = [] } = item
  if (!list && !extra) return null
  return (
    <small>
      {list && <em><i style={{ background: list.color ?? undefined }} />{list.name}</em>}
      {priority > 0 && <em data-priority={priority}><Icon name="flag" size={11} />{PRIORITY_LABEL[priority]}</em>}
      {tags.slice(0, 2).map((t) => <em key={t}>#{t}</em>)}
      {tags.length > 2 && <em>+{tags.length - 2}</em>}
      {extra && <em>{extra}</em>}
    </small>
  )
}

/** Linhas de um grupo: as primeiras à vista e o resto em um toque, aqui mesmo. */
function Rows({ items, date, reveal, refresh, extra }: { items: HubEvent[]; date: string; reveal: boolean; refresh: () => void; extra?: (item: HubEvent) => string | undefined }) {
  const [all, setAll] = useState(false)
  const go = useOpenOut()
  return <>
    <ul className="mk-rows">
      {(all ? items : items.slice(0, FEW)).map((e) => <AgendaRow key={e.id} item={e} title={nameOf(e, reveal)} date={date} go={go} refresh={refresh} meta={<Details item={e} reveal={reveal} extra={extra?.(e)} />} />)}
    </ul>
    {!all && items.length > FEW && <button type="button" className="mk-more" onClick={() => setAll(true)}>Mais {items.length - FEW}</button>}
  </>
}

/** Carrega e mantém em dia: a cada poucos minutos, ao mexer na janela e quando a internet volta. */
function useLive<T>(load: () => Promise<T>) {
  const { state, retry, refresh } = useLoad<T>(load)
  useEffect(() => {
    const timer = setInterval(refresh, REFRESH_MS)
    window.addEventListener('focus', refresh)
    const stop = onOfflineSynced(refresh)
    return () => { clearInterval(timer); window.removeEventListener('focus', refresh); stop() }
  }, [refresh])
  return { state, retry, refresh }
}

/** Avisos de carregando, erro, dado antigo e registro na fila, iguais em todos os widgets. */
function Live<T>({ live, children }: { live: { state: Loaded<T>; retry: () => void; refresh: () => void }; children: (data: T) => ReactNode }) {
  const { pending } = usePendingWrites()
  const { state, retry, refresh } = live
  if (state.status === 'loading') return <LoadingState variant="row" count={3} />
  if (state.status === 'error') return <ErrorState onRetry={retry} />
  return <>
    <Stale state={state} onRetry={refresh} />
    {pending > 0 && <p className="mk-stale" role="status">{pending === 1 ? '1 registro espera internet.' : `${pending} registros esperam internet.`}</p>}
    {children(state.data)}
  </>
}

/** Uma fonte fora do ar não pode parecer "nada para hoje". */
const Empty = ({ broken, children }: { broken?: boolean; children: ReactNode }) => <p className="jn-none">{broken ? 'Não consegui ler agora. Tento de novo daqui a pouco.' : children}</p>

/** Meu dia sem filtro: até três prioridades escolhidas pelo Hoje e o resto recolhido. */
function Day({ reveal }: { reveal: boolean }) {
  const live = useLive(() => makimaApi.today())
  const go = useOpenOut()
  return <Live live={live}>{(today) => {
    const events = today.events ?? []
    const row = (s: Step): HubEvent => ({ ...s, id: `step-${s.task_id}`, agent: 'kaguya', day: today.date, task: s.task_id, time: events.find((e) => e.task === s.task_id && e.day === today.date)?.time })
    const minutes = new Map([...today.priorities ?? [], ...today.more ?? []].map((s) => [s.task_id, `${s.minutes} min`]))
    const shared = { date: today.date, reveal, refresh: live.refresh }
    const now = (today.priorities ?? []).map(row)
    const later = (today.more ?? []).map(row)
    const left = (today.more_count ?? later.length) - later.length
    const tomorrow = events.filter((e) => e.task && e.day === addDaysISO(today.date, 1))
    return <>
      <AddTask due={today.date} refresh={live.refresh} />
      <Group title="Hoje" count={now.length} open>
        {now.length > 0 ? <Rows {...shared} items={now} extra={(e) => minutes.get(e.task!)} /> : <Empty broken={today.errors?.includes('prioridades')}>Nada pedindo você agora.</Empty>}
      </Group>
      {later.length > 0 && <Group title="Se sobrar energia" count={later.length + left}>
        <Rows {...shared} items={later} extra={(e) => minutes.get(e.task!)} />
        {left > 0 && <button type="button" className="mk-more" onClick={() => go('/kaguya/hoje')}>Mais {left} na Kaguya</button>}
      </Group>}
      {tomorrow.length > 0 && <Group title="Amanhã" count={tomorrow.length}><Rows {...shared} items={tomorrow} /></Group>}
    </>
  }}</Live>
}

/** Meu dia com filtro: todas as tarefas abertas que passam, separadas por dia. */
function Found({ filters, reveal, onChange }: { filters: Filters; reveal: boolean; onChange: (f: Filters) => void }) {
  const live = useLive(() => makimaApi.widgetTasks(toQuery(filters)))
  const go = useOpenOut()
  return <Live live={live}>{({ date, items, total }) => {
    const tomorrow = addDaysISO(date, 1)
    const week = addDaysISO(date, 6)
    const groups = new Map<string, HubEvent[]>()
    for (const item of items) {
      const title = !item.day ? 'Sem data' : item.day > week ? 'Depois' : dayName(item.day, date)
      groups.set(title, [...groups.get(title) ?? [], item])
    }
    const due = { amanha: tomorrow, 'sem-data': undefined, semana: date, todas: undefined }
    return <>
      <AddTask due={filters.when ? due[filters.when] : date} list={filters.list?.id} refresh={live.refresh} />
      {/* Só o primeiro grupo nasce aberto. */}
      {[...groups].map(([title, rows], i) => <Group key={title} title={title} count={rows.length} open={i === 0}><Rows items={rows} date={date} reveal={reveal} refresh={live.refresh} /></Group>)}
      {total > items.length && <button type="button" className="mk-more" onClick={() => go('/kaguya')}>Mais {total - items.length} na Kaguya</button>}
      {items.length === 0 && <>
        <Empty>Nada com esses filtros.</Empty>
        {filters.when !== 'todas' && <Button size="sm" onClick={() => onChange({ ...filters, when: 'todas' })}>Ver qualquer data</Button>}
      </>}
    </>
  }}</Live>
}

function Agenda({ filters, reveal }: { filters: Filters; reveal: boolean }) {
  const live = useLive(() => makimaApi.today())
  return <Live live={live}>{(today) => {
    const last = addDaysISO(today.date, Number(filters.days ?? 7) - 1)
    const dated = (today.events ?? []).filter((e) => !e.habit && e.day >= today.date && e.day <= last && passes(e, filters))
    const days = [...new Set([today.date, ...dated.map((e) => e.day)])].sort()
    const broken = today.errors?.some((e) => e === 'agenda' || e === 'kaguya')
    return days.map((day) => {
      const items = dated.filter((e) => e.day === day)
      return (
        <Group key={day} title={dayName(day, today.date)} count={items.length} open={day === today.date}>
          {items.length > 0 ? <Rows items={items} date={today.date} reveal={reveal} refresh={live.refresh} /> : <Empty broken={broken}>Nada para hoje aqui.</Empty>}
        </Group>
      )
    })
  }}</Live>
}

/** Meta do hábito em palavras: "Todo dia", "3x por semana". */
const often = ({ times, every }: WidgetHabit) => (times >= every ? 'Todo dia' : every === 7 ? `${times}x por semana` : `${times}x a cada ${every} dias`)

function Habits({ show, reveal }: { show: Filters['show']; reveal: boolean }) {
  const live = useLive(() => makimaApi.widgetHabits())
  const go = useOpenOut()
  return <Live live={live}>{({ date, items }) => {
    const shown = items.filter((h) => show === 'todos' || !h.done && (show !== 'meu-dia' || h.my_day))
    if (!shown.length) return <Empty>Nenhum hábito esperando hoje.</Empty>
    return (
      <ul className="mk-rows">
        {/* Os que faltam primeiro; os feitos descem. */}
        {[...shown].sort((a, b) => Number(a.done) - Number(b.done)).map((h) => {
          const hidden = h.private && !reveal
          const title = hidden ? 'Item privado' : [h.icon, h.title].filter(Boolean).join(' ')
          const color = hidden ? null : h.color
          return h.done
            ? <DoneHabit key={h.id} habit={h} title={title} color={color} date={date} refresh={live.refresh} />
            : <AgendaRow key={h.id} item={h} title={title} color={color} date={date} go={go} refresh={live.refresh} meta={<Details item={h} reveal={reveal} extra={often(h)} />} />
        })}
      </ul>
    )
  }}</Live>
}

/** Hábito já feito. Tocar no círculo desmarca, com Desfazer; o que outro agente marcou fica só à vista. */
function DoneHabit({ habit, title, color, date, refresh }: { habit: WidgetHabit; title: string; color: string | null; date: string; refresh: () => void }) {
  const [busy, setBusy] = useState(false)
  const clear = async () => {
    setBusy(true)
    try {
      await kaguyaApi.removeCheckin(habit.habit, date)
      saved('Hábito desmarcado', () => kaguyaApi.checkin(habit.habit, { date, value: habit.value ?? null }), refresh)
    } catch (e) {
      failed(e)
    } finally {
      setBusy(false)
    }
  }
  return (
    <li data-done style={color ? { '--mk-own': color } as CSSProperties : undefined}>
      <button type="button" className="mk-check" data-on aria-label={habit.auto ? `${title}: feito` : `Desmarcar ${title}`} disabled={busy || habit.auto} onClick={() => void clear()}><i><Icon name="check" size={14} /></i></button>
      <span className="mk-t"><b>{title}</b><span>Feito</span></span>
    </li>
  )
}
