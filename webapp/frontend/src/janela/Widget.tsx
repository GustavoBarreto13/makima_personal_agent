// Widget da área de trabalho (spec 093, história 11): Meu dia, agenda, foco ou hábitos, um por janela.
//
// O visual segue os widgets do TickTick: cartão que deixa ver o papel de parede, grupos que recolhem e horário à direita.
// Usa as mesmas linhas do Hoje, com o mesmo Desfazer. O que parece saúde aparece como "Item privado" até a pessoa
// tocar no olho deste widget: a área de trabalho fica à vista de quem passa.

import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { Navigate, useParams } from 'react-router-dom'
import { ErrorState, Icon, IconButton, LoadingState, Menu, toast } from '../design'
import { addDaysISO, parseISODate, WEEKDAYS_LONG } from '../design/core/format'
import { onOfflineSynced, usePendingWrites } from '../lib/offlineWrites'
import { listWidgets, revealWidget, type WidgetKind } from '../native/desktop'
import { kaguyaApi } from '../pages/kaguya/api'
import { createFromCapture } from '../pages/kaguya/components/QuickAddBar'
import { taskParser } from '../pages/kaguya/lib/quickAdd'
import { AgendaRow } from '../pages/makima/components/Agenda'
import { Stale } from '../pages/makima/components/Stale'
import { TaskRow } from '../pages/makima/components/Tasks'
import { useLoad } from '../pages/makima/lib'
import { makimaApi } from '../pages/makima/makimaApi'
import type { HubEvent, TodayPayload } from '../pages/makima/types'
import { saved } from '../pages/makima/undo'
import '../pages/makima/makima.css'
import { Foco } from './Foco'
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
/** Mais que isto vira cobrança; o resto está na tela completa. */
const FEW = 5

export function Widget() {
  const { kind = '', id = '' } = useParams()
  const known = WIDGET_KINDS[kind as WidgetKind]
  const [reveal, setReveal] = useState(false)
  const [menu, setMenu] = useState(false)
  const go = useOpenOut()
  useEffect(() => {
    const read = () => void listWidgets().then((r) => setReveal(r?.widgets.find((w) => w.id === Number(id))?.reveal ?? false), () => {})
    read()
    window.addEventListener('makima:widgets', read)
    return () => window.removeEventListener('makima:widgets', read)
  }, [id])
  if (!known) return <Navigate to="/" replace />
  const flip = () => void revealWidget(Number(id), !reveal).then(() => setReveal(!reveal), () => toast('Não consegui guardar a escolha.', { tone: 'error' }))
  const tools = (
    <span className="jn-menu">
      <IconButton icon="more" size={18} label="Opções do widget" aria-haspopup="menu" aria-expanded={menu} onClick={() => setMenu((open) => !open)} />
      {menu && <Menu label="Opções do widget" onClose={() => setMenu(false)} items={[
        { id: 'reveal', icon: reveal ? 'eye-off' : 'eye', label: reveal ? 'Esconder itens privados' : 'Mostrar itens privados', onSelect: flip },
        { id: 'open', icon: 'outlink', label: 'Abrir na Makima', onSelect: () => go(known.href) },
      ]} />}
    </span>
  )
  return (
    <Frame agent={known.agent} title={known.title} tools={tools}>
      {kind === 'foco' ? <Foco discreet={!reveal} /> : <Items kind={kind as 'dia' | 'agenda' | 'habitos'} reveal={reveal} />}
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

/** Campo do topo do Meu dia: escreve, Enter, pronto. Entende "amanhã 15h", como a captura da Kaguya. */
function AddTask({ today, refresh }: { today: string; refresh: () => void }) {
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
      const id = await createFromCapture(parsed, { projects, due: today })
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

function Items({ kind, reveal }: { kind: 'dia' | 'agenda' | 'habitos'; reveal: boolean }) {
  const { state, retry, refresh } = useLoad<TodayPayload>(() => makimaApi.today())
  const { pending } = usePendingWrites()
  const go = useOpenOut()
  useEffect(() => {
    const timer = setInterval(refresh, REFRESH_MS)
    window.addEventListener('focus', refresh)
    const stop = onOfflineSynced(refresh)
    return () => { clearInterval(timer); window.removeEventListener('focus', refresh); stop() }
  }, [refresh])
  const name = useCallback((item: { title: string; private?: boolean }) => (item.private && !reveal ? 'Item privado' : item.title), [reveal])

  if (state.status === 'loading') return <LoadingState variant="row" count={3} />
  if (state.status === 'error') return <ErrorState onRetry={retry} />
  const today = state.data
  const events = today.events ?? []
  // Uma fonte fora do ar não pode parecer "nada para hoje"
  const broken = today.errors?.some((e) => (kind === 'dia' ? e === 'prioridades' : e === 'agenda' || e === (kind === 'agenda' ? 'kaguya' : 'hábitos')))
  const empty = (text: string) => <p className="jn-none">{broken ? 'Não consegui ler agora. Tento de novo daqui a pouco.' : text}</p>
  const more = (extra: number) => extra > 0 && <button type="button" className="mk-more" onClick={() => go(WIDGET_KINDS[kind].href)}>Mais {extra}</button>
  const list = (items: HubEvent[]) => <>
    <ul className="mk-rows">{items.slice(0, FEW).map((e) => <AgendaRow key={e.id} item={e} title={name(e)} date={today.date} go={go} refresh={refresh} />)}</ul>
    {more(items.length - FEW)}
  </>

  let content: ReactNode
  if (kind === 'dia') {
    const timeOf = (task: number) => events.find((e) => e.task === task && e.day === today.date)?.time
    const steps = (items: TodayPayload['priorities'] = []) => items.map((s) => <TaskRow key={s.task_id} step={{ ...s, title: name(s) }} time={timeOf(s.task_id) ?? undefined} go={go} refresh={refresh} />)
    const now = today.priorities ?? []
    const later = today.more ?? []
    const tomorrow = events.filter((e) => e.task && e.day === addDaysISO(today.date, 1))
    content = <>
      <AddTask today={today.date} refresh={refresh} />
      <Group title="Hoje" count={now.length} open>{now.length > 0 ? <ul className="mk-rows">{steps(now)}</ul> : empty('Nada pedindo você agora.')}</Group>
      {later.length > 0 && <Group title="Se sobrar energia" count={today.more_count ?? later.length}><ul className="mk-rows">{steps(later.slice(0, FEW))}</ul>{more((today.more_count ?? later.length) - FEW)}</Group>}
      {tomorrow.length > 0 && <Group title="Amanhã" count={tomorrow.length}>{list(tomorrow)}</Group>}
    </>
  } else if (kind === 'agenda') {
    const dated = events.filter((e) => !e.habit && e.day >= today.date)
    const days = [...new Set([today.date, ...dated.map((e) => e.day)])].sort()
    content = days.map((day) => {
      const items = dated.filter((e) => e.day === day)
      return <Group key={day} title={dayName(day, today.date)} count={items.length} open={day === today.date}>{items.length > 0 ? list(items) : empty('Nada marcado para hoje.')}</Group>
    })
  } else {
    const habits = events.filter((e) => e.habit && e.day === today.date)
    content = habits.length > 0 ? list(habits) : empty('Nenhum hábito esperando hoje.')
  }
  return (
    <div className="jn-widget" data-kind={kind}>
      <Stale state={state} onRetry={refresh} />
      {pending > 0 && <p className="mk-stale" role="status">{pending === 1 ? '1 registro espera internet.' : `${pending} registros esperam internet.`}</p>}
      {content}
    </div>
  )
}
