// Widgets de tarefas da Kaguya. Os dois são CONFIGURÁVEIS: a lista mostra qualquer visão, lista, filtro salvo ou tag;
// a agenda escolhe o período e quais tipos de item entram. O que aparece aqui nas páginas são só exemplos de configuração.

import { Fragment, useMemo } from 'react'
import { Icon } from '../../../design'
import { Check, Foot, Frame, Header, ProgressLine, Stale, hue, stateBody, type CommonProps } from './shared'
import { DOW_SHORT, KIND_LABEL, agendaDays, dueLabel, sourceById, tasksOf, type AgendaDay, type AgendaItem, type AgendaKind, type WTask } from './widgetData'

// Ícone de cada tipo de item da agenda.
const KIND_ICON: Record<AgendaItem['kind'], 'calendar' | 'task' | 'cake' | 'invoice' | 'cinema'> = { event: 'calendar', task: 'task', birthday: 'cake', bill: 'invoice', session: 'cinema' }

// ── Lista ───────────────────────────────────────────────────────────────────────────────────────────

// Configuração do widget de lista de tarefas (fonte, agrupamento por dia e exibição de concluídas).
export interface ListCfg { sourceId: string; groupByDay: boolean; showDone: boolean }

// Propriedades do widget de lista de tarefas na grade de demonstração.
interface ListProps extends CommonProps { cols: number; rows: number; cfg: ListCfg; done: ReadonlySet<string>; toggle: (id: string) => void }

/** O que vai à direita da linha: hora (se é hoje), "Ontem" em vermelho (atrasada) ou o dia (+ hora). */
function metaOf(t: WTask, grouped: boolean): { text: string | null; late: boolean } {
  if (t.due !== null && t.due < 0) return { text: dueLabel(t.due), late: true }
  if (t.due === 0) return { text: t.time, late: false }
  if (grouped) return { text: t.time, late: false }
  const d = dueLabel(t.due)
  return { text: d ? (t.time ? `${d} ${t.time}` : d) : t.time, late: false }
}

// Widget de lista de tarefas. Três modos: "discreto" (só o número), 2×2 (a próxima tarefa em destaque) e lista completa.
export function ListWidget({ cols, rows, cfg, state, discreet, time, done, toggle }: ListProps) {
  const source = sourceById(cfg.sourceId)
  // `done` guarda as concluídas só nesta demonstração (nada é gravado). `late` conta as atrasadas (due < 0 = dias no passado).
  const all = useMemo(() => tasksOf(source), [source])
  const open = all.filter((t) => !done.has(t.id))
  const late = open.filter((t) => t.due !== null && t.due < 0).length
  const shown = cfg.showDone ? [...open, ...all.filter((t) => done.has(t.id))] : open
  const narrow = cols <= 2
  const body = stateBody(state, { icon: 'success', text: 'Tudo em dia' })
  const next = open[0]

  const big = (
    <div className="wg-big">
      <b>{open.length}</b>
      <span>{open.length === 1 ? 'tarefa' : 'tarefas'}{late > 0 && <> · <em>{late} {late === 1 ? 'atrasada' : 'atrasadas'}</em></>}</span>
    </div>
  )

  let content
  if (body) content = body
  else if (discreet) content = <div className="wg-dis">{big}<ProgressLine done={all.length - open.length} total={all.length} /></div>
  else if (narrow && rows <= 2) {
    // 2×2: a PRÓXIMA tarefa, grande, com o botão de concluir — em vez de uma lista que não cabe.
    content = next ? (
      <div className="wg-next">
        <small>{next.due !== null && next.due < 0 ? 'Atrasada' : 'Próxima'}</small>
        <b>{next.title}</b>
        <div className="wg-next-f">
          <span className={metaOf(next, false).late ? 'wg-late' : undefined}>{metaOf(next, false).text ?? 'sem hora'}{open.length > 1 && <i> · +{open.length - 1}</i>}</span>
          <Check on={done.has(next.id)} prio={next.prio} label={`Concluir: ${next.title}`} onToggle={() => toggle(next.id)} />
        </div>
      </div>
    ) : <div className="wg-msg"><Icon name="success" size={22} /><b>Tudo em dia</b></div>
  } else {
    // `last` lembra o grupo da linha anterior: só imprime o cabeçalho (Atrasadas/Hoje/…) quando o grupo muda.
    let last = ''
    content = (
      <ul className="wg-list" data-narrow={narrow} aria-label={`Tarefas: ${source.label}`}>
        {shown.map((t) => {
          const group = t.due !== null && t.due < 0 ? 'Atrasadas' : dueLabel(t.due) ?? 'Sem data'
          const head = cfg.groupByDay && group !== last
          last = group
          const m = metaOf(t, cfg.groupByDay)
          return (
            <Fragment key={t.id}>
              {head && <li className="wg-grp" data-late={group === 'Atrasadas'}>{group}</li>}
              <li className="wg-row" data-done={done.has(t.id)}>
                <Check on={done.has(t.id)} prio={t.prio} label={`Concluir: ${t.title}`} onToggle={() => toggle(t.id)} />
                <span className="wg-row-b">
                  <span className="wg-row-t">{t.title}</span>
                  {narrow && m.text && <span className={`wg-row-s${m.late ? ' wg-late' : ''}`}>{m.text}</span>}
                </span>
                {!narrow && m.text && <span className={`wg-row-m${m.late ? ' wg-late' : ''}`}>{m.text}</span>}
              </li>
            </Fragment>
          )
        })}
      </ul>
    )
  }

  return (
    <Frame cols={cols} rows={rows} name={`Lista · ${source.label}`}>
      <Header title={discreet ? 'Tarefas' : source.label} count={state === 'normal' || state === 'stale' ? open.length : undefined} icon={narrow ? undefined : discreet ? 'task' : source.icon} add={state === 'normal' || state === 'stale'} />
      {content}
      {rows >= 3 && !narrow && <Foot state={state} time={time} />}
      <Stale state={state} time={time} />
    </Frame>
  )
}

// ── Agenda ──────────────────────────────────────────────────────────────────────────────────────────

// Configuração do widget de agenda (horizonte em dias e tipos de item exibidos).
export interface AgendaCfg { days: number; kinds: ReadonlySet<AgendaKind> }

// Propriedades do widget de agenda na grade de demonstração.
interface AgendaProps extends CommonProps { cols: number; rows: number; cfg: AgendaCfg }

// Item da agenda: tarefa aparece com caixinha; os demais tipos com ícone próprio. A cor vem do `hue` do item.
function Pill({ item }: { item: AgendaItem }) {
  if (item.kind === 'task') {
    return (
      <div className="wg-task wg-hue" style={hue(item.hue)}>
        <span className="wg-tbox" /><span className="wg-pill-t">{item.title}</span>{item.time && <time>{item.time}</time>}
      </div>
    )
  }
  return (
    <div className="wg-pill wg-hue" style={hue(item.hue)}>
      <Icon name={KIND_ICON[item.kind]} size={13} /><span className="wg-pill-t">{item.title}</span>{item.time && <time>{item.time}</time>}
    </div>
  )
}

// Widget de agenda: no 2×2 mostra só o próximo compromisso; em tamanhos maiores, os dias do período.
export function AgendaWidget({ cols, rows, cfg, state, discreet, time }: AgendaProps) {
  const days = useMemo(() => agendaDays(cfg.days, cfg.kinds), [cfg.days, cfg.kinds])
  const flat = days.flatMap((d) => d.items.map((i) => ({ d, i })))
  const body = stateBody(state, { icon: 'calendar', text: cfg.days === 1 ? 'Dia livre' : 'Período livre' })
  const title = cfg.days === 1 ? 'Hoje' : `Próx. ${cfg.days} dias`
  const narrow = cols <= 2 && rows <= 2

  let content
  if (body) content = body
  else if (narrow) {
    // 2×2: o PRÓXIMO compromisso, grande, e o que vem depois.
    // Prefere compromissos a tarefas para o destaque; se só houver tarefas, usa a primeira delas.
    const first = flat.find((x) => x.i.kind !== 'task') ?? flat[0]
    const second = flat.find((x) => x !== first && x.i.kind !== 'task') ?? flat.find((x) => x !== first)
    content = first ? (
      <div className="wg-next wg-hue" style={hue(first.i.hue)}>
        <small>{first.d.offset === 0 ? 'Hoje' : first.d.offset === 1 ? 'Amanhã' : DOW_SHORT[first.d.dow]}{first.i.time ? ` · ${first.i.time}` : ''}</small>
        <b>{discreet ? `${flat.length} ${flat.length === 1 ? 'compromisso' : 'compromissos'}` : first.i.title}</b>
        {!discreet && second && <span className="wg-next-n"><Icon name={KIND_ICON[second.i.kind]} size={12} />{second.i.title}</span>}
        <div className="wg-next-f"><span>{flat.length} {flat.length === 1 ? 'item' : 'itens'}</span><Icon name="calendar" size={16} /></div>
      </div>
    ) : <div className="wg-msg"><Icon name="calendar" size={22} /><b>Nada marcado</b></div>
  } else {
    const pendingTasks = flat.filter((x) => x.d.offset === 0 && x.i.kind === 'task').length
    const chipRow = pendingTasks > 0 && rows >= 3 && cfg.kinds.has('task') ? 1 : 0
    const budget = (rows >= 4 ? 6 : rows === 3 ? 4 : 3) - chipRow
    let used = 0
    const shown: AgendaDay[] = []
    for (const d of days) {
      if (d.items.length === 0 && d.offset !== 0) continue
      const cost = discreet ? 1 : Math.max(1, d.items.length)
      if (used + cost > budget) break
      used += cost
      shown.push(d)
    }
    const hidden = flat.length - shown.reduce((n, d) => n + d.items.length, 0)
    content = (
      <div className="wg-ag">
        {chipRow > 0 && <div className="wg-chip"><Icon name="task" size={13} />{pendingTasks} {pendingTasks === 1 ? 'tarefa pendente' : 'tarefas pendentes'}</div>}
        {shown.map((d) => (
          <section key={d.offset} className="wg-day">
            <div className="wg-dd" data-today={d.offset === 0}>
              <small>{DOW_SHORT[d.dow]}</small>
              <b>{d.date}</b>
            </div>
            <div className="wg-di">
              {d.items.length === 0 && <span className="wg-free">Nada marcado</span>}
              {discreet && d.items.length > 0
                ? <span className="wg-free">{d.items.length} {d.items.length === 1 ? 'item' : 'itens'}</span>
                : d.items.map((i) => <Pill key={i.id} item={i} />)}
            </div>
          </section>
        ))}
        {hidden > 0 && <div className="wg-more">+{hidden} {hidden === 1 ? 'item' : 'itens'} depois</div>}
      </div>
    )
  }

  return (
    <Frame cols={cols} rows={rows} name={`Agenda · ${cfg.days === 1 ? 'hoje' : `${cfg.days} dias`}`}>
      <Header title={title} icon={cols <= 2 ? undefined : 'calendar'} add={state === 'normal' || state === 'stale'} />
      {content}
      {rows >= 4 && <Foot state={state} time={time} />}
      <Stale state={state} time={time} />
    </Frame>
  )
}

// Conjunto padrão com todos os tipos de item suportados pelo widget de agenda.
export const kindsAll = new Set<AgendaKind>(Object.keys(KIND_LABEL) as AgendaKind[])
