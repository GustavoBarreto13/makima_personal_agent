// Grade de 24 horas das visões Dia e Semana. Cabeçalho fixo (dias + faixa “dia inteiro”), colunas por dia com a linha de
// “agora”, a faixa de expediente (com o almoço) e os eventos em faixas quando se sobrepõem. Mover e redimensionar por
// ponteiro (de 15 em 15 min), criar arrastando uma área vazia e soltar uma tarefa da bandeja num horário.
//
// A grade NÃO fala com a rede: devolve o que o usuário fez (`onMove`, `onResize`, `onCreate`, `onDropTask`) e quem a usa
// grava. Os ponteiros usam listeners nativos na `window`, criados por gesto e removidos no fim — o React delega eventos na
// raiz e o pointer capture em filhos não entrega o movimento em tempo real.

import { useCallback, useEffect, useRef, useState, type CSSProperties, type PointerEvent as ReactPointerEvent } from 'react'
import { Icon } from '../../../design'
import { parseISODate, WEEKDAYS_SHORT } from '../../../design/core/format'
import { assignLanes, FULL_DAY, isEditable, localISO, minToLabel, resolveColor, snapTo15, type TimeRange, type WorkBand } from '../lib/calendar'
import type { CalEvent, Calendar } from '../types'

// Onde um evento ficou: dia (YYYY-MM-DD) e minutos desde 00:00 do início e do fim.
export interface Placement { day: string; startMin: number; endMin: number }

// Propriedades da grade: dados de entrada e os avisos do que o usuário fez (a grade em si não grava nada).
interface Props {
  days: string[]
  today: string
  events: CalEvent[]
  cals: Calendar[]
  bands: Record<string, WorkBand | null>
  onOpen: (ev: CalEvent, pos: { x: number; y: number }) => void
  onMenu: (ev: CalEvent, pos: { x: number; y: number }) => void
  onMove: (ev: CalEvent, to: Placement, from: Placement) => void
  onResize: (ev: CalEvent, to: Placement) => void
  onCreate: (day: string, startISO: string, endISO: string) => void
  onDropTask: (taskId: number, day: string, startISO: string) => void
  /** Do que a grade mostra (padrão: o dia todo). Fora dele, eventos são recortados. */
  range?: TimeRange
}

// Tipo de gesto em andamento: mover um evento, esticar o fim dele ou criar um novo arrastando área vazia.
type Mode = 'move' | 'resize' | 'create'
// Estado de um arraste: onde começou (tela e minutos), a coluna de referência e se já passou do limiar (`dragging`).
interface Drag { mode: Mode; ev?: CalEvent; startX: number; startY: number; originMin: number; originEnd: number; originDay: string; colEl: HTMLElement; offsetMin: number; dragging: boolean }


// A grade em si. `days` são as colunas (1 no Dia, 7 na Semana); `range` limita as horas visíveis.
export function TimeGrid({ days, today, events, cals, bands, onOpen, onMenu, onMove, onResize, onCreate, onDropTask, range = FULL_DAY }: Props) {
  // Duração total em minutos do intervalo visível na grade.
  const span = range.end - range.start
  /** Posição vertical (%) de um minuto dentro do intervalo visível; fora dele fica no limite. */
  // Converte um minuto do dia para posição percentual vertical na grade.
  const pct = (min: number) => `${(Math.min(Math.max(min, range.start), range.end) - range.start) / span * 100}%`
  /** Altura (%) do trecho entre dois minutos, recortado ao intervalo visível. */
  // Calcula a altura percentual de um intervalo de minutos na grade.
  const hpct = (from: number, to: number) => `${(Math.min(Math.max(to, range.start), range.end) - Math.min(Math.max(from, range.start), range.end)) / span * 100}%`
  // Referência do contêiner com rolagem da grade.
  const scrollRef = useRef<HTMLDivElement>(null)
  // Referência do elemento da grade de colunas.
  const gridRef = useRef<HTMLDivElement>(null)
  // Estado mutável do gesto de arraste em andamento.
  const drag = useRef<Drag | null>(null)
  // Flag temporária para ignorar o click sintético disparado logo após soltar um arraste.
  const justDragged = useRef(false) // impede o click sintético que o navegador dispara logo após o arraste
  // Retângulo fantasma exibido durante mover, redimensionar ou criar evento.
  const [ghost, setGhost] = useState<(Placement & { left: string; width: string }) | null>(null)
  // Quantidade de colunas (dias) exibidas na grade.
  const ncols = days.length
  // Minuto atual do dia para posicionar a linha de "agora".
  const nowMin = (() => { const n = new Date(); return n.getHours() * 60 + n.getMinutes() })()

  // Abre mostrando ~07:00 (ou o começo do intervalo, quando ele começa depois).
  // No celular a semana é mais larga que a tela (colunas de largura mínima, ver legacy.css): rola até o dia de hoje.
  useEffect(() => {
    const sc = scrollRef.current
    if (!sc) return
    sc.scrollTop = sc.scrollHeight * Math.max(0, (420 - range.start) / span)
    const col = sc.querySelector<HTMLElement>('.cg-col.today-col')
    // Ontem · hoje · amanhã: hoje fica na coluna do meio (o gutter de horas é fixo à esquerda).
    const gutter = sc.querySelector<HTMLElement>('.cg-gutter')?.offsetWidth ?? 0
    if (col && sc.scrollWidth > sc.clientWidth) sc.scrollLeft = Math.max(0, col.offsetLeft - gutter - col.offsetWidth)
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  // Descobre em qual coluna (dia) está um X da tela, medindo cada coluna; null se o ponteiro saiu da grade.
  const colFromX = useCallback((x: number) => {
    const cols = gridRef.current?.querySelectorAll<HTMLElement>('.cg-col')
    if (!cols) return null
    for (let i = 0; i < cols.length; i++) {
      const r = cols[i].getBoundingClientRect()
      if (x >= r.left && x <= r.right) return days[i]
    }
    return null
  }, [days])

  // Converte um Y da tela em minutos do dia, compensando zoom/escala da página (`scale`).
  const yToMin = useCallback((y: number, col: HTMLElement) => {
    const r = col.getBoundingClientRect()
    const scale = r.height / (col.offsetHeight || r.height || 1)
    return range.start + (((y - r.top) / scale) / (col.offsetHeight || r.height || 1)) * span
  }, [range.start, span])

  // Mostra o "fantasma": o retângulo de onde o evento ficaria se soltasse agora.
  const ghostAt = (day: string, startMin: number, endMin: number) => {
    const i = Math.max(0, days.indexOf(day))
    setGhost({ day, startMin, endMin, left: `calc(var(--gutter) + ${(i / ncols) * 100}%)`, width: `${100 / ncols}%` })
  }

  // Começa mover/esticar um evento. Só eventos editáveis (ex.: calendário Google com escrita). Ao soltar, avisa `onMove`/`onResize`; antes de 4 px é só um clique.
  const startEventDrag = (e: ReactPointerEvent<HTMLElement>, ev: CalEvent, mode: 'move' | 'resize', startMin: number, endMin: number, day: string) => {
    if (!isEditable(ev, cals)) return
    e.preventDefault()
    e.stopPropagation()
    const colEl = (e.currentTarget as HTMLElement).closest('.cg-col') as HTMLElement | null
    if (!colEl) return
    const d: Drag = { mode, ev, startX: e.clientX, startY: e.clientY, originMin: startMin, originEnd: endMin, originDay: day, colEl, offsetMin: mode === 'move' ? yToMin(e.clientY, colEl) - startMin : 0, dragging: false }
    drag.current = d
    // Calcula o novo posicionamento (dia e intervalo) a partir das coordenadas do ponteiro.
    const place = (clientX: number, clientY: number): Placement => {
      const raw = yToMin(clientY, d.colEl)
      const day2 = colFromX(clientX) ?? d.originDay // fora da grade, vale o dia de origem
      if (d.mode === 'move') { const s = snapTo15(raw - d.offsetMin); return { day: day2, startMin: s, endMin: s + (d.originEnd - d.originMin) } }
      return { day: d.originDay, startMin: d.originMin, endMin: Math.max(d.originMin + 15, snapTo15(raw)) }
    }
    // Atualiza o fantasma enquanto o ponteiro se move durante o arraste.
    const onMoveEv = (me: PointerEvent) => {
      if (!d.dragging && Math.abs(me.clientY - d.startY) + Math.abs(me.clientX - d.startX) < 4) return
      d.dragging = true
      const p = place(me.clientX, me.clientY)
      ghostAt(p.day, p.startMin, p.endMin)
    }
    // Finaliza o arraste ao soltar o ponteiro e notifica onMove ou onResize.
    const onUp = (ue: PointerEvent) => {
      window.removeEventListener('pointermove', onMoveEv)
      window.removeEventListener('pointerup', onUp)
      drag.current = null
      setGhost(null)
      if (!d.dragging || !d.ev) return
      justDragged.current = true
      setTimeout(() => { justDragged.current = false }, 0)
      const p = place(ue.clientX, ue.clientY)
      if (d.mode === 'move') onMove(d.ev, p, { day: d.originDay, startMin: d.originMin, endMin: d.originEnd })
      else onResize(d.ev, p)
    }
    window.addEventListener('pointermove', onMoveEv)
    window.addEventListener('pointerup', onUp)
  }

  // Criar arrastando: o gesto nasce numa área vazia da coluna (clique em evento é ignorado), em passos de 15 min e mínimo de 30.
  const colDown = (e: ReactPointerEvent<HTMLDivElement>, day: string) => {
    if ((e.target as HTMLElement).closest('.cg-event')) return
    e.preventDefault()
    e.currentTarget.setPointerCapture?.(e.pointerId)
    drag.current = { mode: 'create', startX: e.clientX, startY: e.clientY, originMin: snapTo15(yToMin(e.clientY, e.currentTarget)), originEnd: 0, originDay: day, colEl: e.currentTarget, offsetMin: 0, dragging: false }
  }
  // Atualiza o fantasma de criação enquanto o ponteiro se move pela coluna.
  const colMove = (e: ReactPointerEvent<HTMLDivElement>, day: string) => {
    const d = drag.current
    if (!d || d.mode !== 'create') return
    if (!d.dragging && Math.abs(e.clientY - d.startY) < 4) return
    d.dragging = true
    ghostAt(day, d.originMin, Math.max(d.originMin + 30, snapTo15(yToMin(e.clientY, d.colEl))))
  }
  // Conclui o arraste de criação e dispara onCreate com o intervalo selecionado.
  const colUp = (e: ReactPointerEvent<HTMLDivElement>, day: string) => {
    const d = drag.current
    if (!d || d.mode !== 'create') return
    drag.current = null
    setGhost(null)
    if (!d.dragging) return
    const end = Math.max(d.originMin + 30, snapTo15(yToMin(e.clientY, d.colEl)))
    onCreate(day, localISO(day, d.originMin), localISO(day, end))
  }

  // Agrupa os eventos por dia para desenhar cada coluna.
  const byDay: Record<string, CalEvent[]> = {}
  for (const ev of events) if (ev.day) (byDay[ev.day] ??= []).push(ev)

  // `--col-min` é 0 no desktop (colunas dividem a largura) e ~84px no celular (a semana rola na horizontal).
  const cols = { gridTemplateColumns: `var(--gutter) repeat(${ncols}, minmax(var(--col-min, 0px), 1fr))` }
  return (
    <div className="cal-scroll" ref={scrollRef} style={{ '--ncols': ncols } as CSSProperties}>
      <div className="cal-stickytop">
        <div className="cal-dayhead" style={cols}>
          <div className="cdh-corner"><span className="cdh-tz">BRT</span></div>
          {days.map((iso) => (
            <div key={iso} className={`cdh-day${iso === today ? ' today' : ''}`}>
              <span className="cdh-dow">{WEEKDAYS_SHORT[parseISODate(iso).getDay()]}</span>
              <span className="cdh-num">{parseISODate(iso).getDate()}</span>
            </div>
          ))}
        </div>
        <div className="cal-allday" style={cols}>
          <div className="cad-label">Todo o dia</div>
          {days.map((iso) => (
            <div key={iso} className="cad-col">
              {(byDay[iso] ?? []).filter((e) => e.allDay || !e.start).map((ev) => (
                <div
                  key={ev.id}
                  className={['cad-pill', ev.done ? 'done' : '', ev.virtual ? 'virtual' : ''].filter(Boolean).join(' ')}
                  style={{ '--cc': resolveColor(ev, cals) } as CSSProperties}
                  role="button"
                  tabIndex={0}
                  title={ev.title}
                  onClick={(e) => onOpen(ev, { x: e.clientX, y: e.clientY })}
                  onKeyDown={(e) => { if (e.key === 'Enter') { const r = e.currentTarget.getBoundingClientRect(); onOpen(ev, { x: r.left, y: r.bottom }) } }}
                  onContextMenu={(e) => { e.preventDefault(); onMenu(ev, { x: e.clientX, y: e.clientY }) }}
                >
                  {ev.recurring && <Icon name="recurring" size={11} />}{ev.title}
                </div>
              ))}
            </div>
          ))}
        </div>
      </div>

      <div ref={gridRef} className="cal-grid" style={{ ...cols, position: 'relative', height: `calc(${span / 60} * var(--hh))` }}>
        <div className="cg-gutter">
          {Array.from({ length: Math.floor(span / 60) + 1 }, (_, i) => range.start / 60 + i).map((h, i) => (
            <div key={h} className="cg-hourlabel" style={{ top: `${(i * 60 / span) * 100}%` }}>{i === 0 || h === 24 ? '' : `${String(h).padStart(2, '0')}:00`}</div>
          ))}
        </div>
        {days.map((iso, colIdx) => {
          const band = bands[iso]
          const timed = assignLanes(byDay[iso] ?? [])
          return (
            <div
              key={iso}
              className={`cg-col${iso === today ? ' today-col' : ''}`}
              style={{ position: 'relative', height: '100%', gridColumn: colIdx + 2 }}
              data-day={iso}
              onPointerDown={(e) => colDown(e, iso)}
              onPointerMove={(e) => colMove(e, iso)}
              onPointerUp={(e) => colUp(e, iso)}
              onDragOver={(e) => { if (e.dataTransfer.types.includes('text/task-id')) { e.preventDefault(); e.dataTransfer.dropEffect = 'move' } }}
              onDrop={(e) => {
                e.preventDefault()
                const id = Number(e.dataTransfer.getData('text/task-id'))
                if (id) onDropTask(id, iso, localISO(iso, snapTo15(yToMin(e.clientY, e.currentTarget))))
              }}
            >
              {band && <div className="cg-work" style={{ top: pct(band.start), height: hpct(band.start, band.end) }} aria-hidden="true" />}
              {band?.lunch && <div className="cg-lunch" style={{ top: pct(band.lunch[0]), height: hpct(band.lunch[0], band.lunch[1]) }} aria-hidden="true" />}
              {iso === today && nowMin >= range.start && nowMin <= range.end && <div className="cg-now" style={{ top: pct(nowMin) }} aria-label={`Agora: ${minToLabel(nowMin)}`} />}
              {timed.map(({ ev, lane, totalLanes, startMin, endMin }) => {
                const editable = isEditable(ev, cals)
                const heightPct = Math.max(((Math.min(endMin, range.end) - Math.max(startMin, range.start)) / span) * 100, 2)
                return (
                  <div
                    key={ev.id}
                    className={['cg-event', ev.kind === 'task' ? 'task' : '', endMin - startMin <= 30 ? 'tiny' : '', ev.done ? 'done' : '', ev.virtual ? 'virtual' : ''].filter(Boolean).join(' ')}
                    style={{
                      '--cc': resolveColor(ev, cals), top: pct(startMin), height: `${heightPct}%`,
                      left: `${(lane / totalLanes) * 100}%`, width: `calc(${100 / totalLanes}% - 2px)`, cursor: editable ? 'grab' : 'pointer',
                    } as CSSProperties}
                    role="button"
                    tabIndex={0}
                    aria-label={`${ev.title}, ${minToLabel(startMin)} às ${minToLabel(endMin)}`}
                    title={`${minToLabel(startMin)}–${minToLabel(endMin)} · ${ev.title}`}
                    onClick={(e) => { if (!drag.current?.dragging && !justDragged.current) onOpen(ev, { x: e.clientX, y: e.clientY }) }}
                    onKeyDown={(e) => { if (e.key === 'Enter') { const r = e.currentTarget.getBoundingClientRect(); onOpen(ev, { x: r.left, y: r.bottom }) } }}
                    onContextMenu={(e) => { e.preventDefault(); onMenu(ev, { x: e.clientX, y: e.clientY }) }}
                    onPointerDown={editable ? (e) => startEventDrag(e, ev, 'move', startMin, endMin, iso) : undefined}
                  >
                    <span className="ce-title">{ev.recurring && <Icon name="recurring" size={11} />}{ev.title}</span>
                    <span className="ce-time">{minToLabel(startMin)}</span>
                    {editable && <div className="cg-resize" aria-hidden="true" onPointerDown={(e) => { e.stopPropagation(); startEventDrag(e, ev, 'resize', startMin, endMin, iso) }} />}
                  </div>
                )
              })}
            </div>
          )
        })}
        {ghost && (
          <div className="cg-ghost" style={{ position: 'absolute', left: ghost.left, width: ghost.width, top: pct(ghost.startMin), height: hpct(ghost.startMin, ghost.endMin), pointerEvents: 'none' }}>
            <span className="gh-time">{minToLabel(ghost.startMin)} – {minToLabel(ghost.endMin)}</span>
          </div>
        )}
      </div>
    </div>
  )
}
