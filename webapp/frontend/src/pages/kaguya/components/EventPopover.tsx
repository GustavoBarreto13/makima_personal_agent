// Detalhe de um evento do calendário (popover ancorado onde se clicou) e o menu de contexto (clique direito).
// Tarefa: título editável, concluir/reabrir, abrir no painel, duração (regrava o bloco), duplicar e excluir.
// Evento do Google (calendário com escrita): título, duração, cor própria, duplicar e excluir. Itens dos outros agentes
// são só leitura, com o atalho para abrir na origem. Excluir sempre confirma.

import { useEffect, useRef, useState, type CSSProperties, type KeyboardEvent as ReactKeyboardEvent } from 'react'
import { Button, Icon, Menu, Select, confirm, toast, type MenuItem } from '../../../design'
import { fmtDate } from '../../../design/core/format'
import { gcalCalendarId, kaguyaApi } from '../api'
import { useKaguya } from '../context'
import * as act from '../lib/actions'
import { isEditable, isGcalId, localISO, minToLabel, resolveColor, timeToMin } from '../lib/calendar'
import { CAL_SWATCHES } from '../lib/calSwatches'
import { DURATIONS, snapDuration } from '../lib/durations'
import { mapsLinkFor } from '../lib/maps'
import type { CalEvent, Calendar } from '../types'

// Limita `v` ao intervalo [lo, hi] (usado para o popover não sair da tela).
const clamp = (v: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, v))
// Mensagem de erro legível; o genérico "HTTP 500" cai no texto padrão.
const reason = (e: unknown, fallback: string) => (e instanceof Error && e.message && !/^HTTP \d+$/.test(e.message) ? e.message : fallback)

// Props comuns ao popover e ao menu: o evento, os calendários conhecidos e os callbacks de fechar/recarregar.
interface Common { ev: CalEvent; cals: Calendar[]; onClose: () => void; onRefresh: () => void }

/** Conclui/reabre a tarefa do evento. Busca a tarefa de verdade: com subtarefas abertas, a ação pede confirmação. */
// Alterna o estado de conclusão da tarefa associada ao evento.
async function toggleTaskOf(ev: CalEvent, k: ReturnType<typeof useKaguya>): Promise<void> {
  if (ev.taskId) await act.toggleComplete({ reload: k.reload }, await kaguyaApi.getTask(ev.taskId))
}

/** Duplicar: tarefa (com subtarefas, pelo servidor) ou evento do Google no mesmo horário. */
// Duplica a tarefa ou o evento do Google Calendar no mesmo horário.
async function duplicate(ev: CalEvent, k: ReturnType<typeof useKaguya>): Promise<void> {
  if (ev.cal === 'kaguya' && ev.taskId) {
    const id = await act.duplicate({ reload: k.reload }, await kaguyaApi.getTask(ev.taskId))
    if (id) k.openTask(id)
  } else if (isGcalId(ev.cal)) {
    await kaguyaApi.createCalendarEvent({ title: `${ev.title} (cópia)`, day: ev.day, start: ev.start ?? undefined, end: ev.end ?? undefined, allDay: ev.allDay })
    toast('Evento duplicado.', { tone: 'success' })
  }
}

// Exclui após confirmar: tarefa vai para a lixeira (restaurável); evento do Google é apagado de vez. Devolve se excluiu.
async function remove(ev: CalEvent): Promise<boolean> {
  const ok = await confirm({ title: `Excluir “${ev.title}”?`, body: ev.cal === 'kaguya' ? 'A tarefa vai para a lixeira — dá para restaurar de lá.' : 'O evento será apagado do Google Calendar.', confirmLabel: 'Excluir', danger: true })
  if (!ok) return false
  if (ev.cal === 'kaguya' && ev.taskId) await kaguyaApi.remove(ev.taskId)
  else if (isGcalId(ev.cal)) await kaguyaApi.deleteCalendarEvent(ev.id, gcalCalendarId(ev.cal))
  toast('Excluído.', { tone: 'success' })
  return true
}

// Popover de detalhe ancorado na posição do clique; só edita o que é editável (tarefas e calendários do Google com escrita).
export function EventPopover({ ev, cals, pos, onClose, onRefresh }: Common & { pos: { x: number; y: number } }) {
  // Contexto global da Kaguya.
  const k = useKaguya()
  // Calendário ao qual este evento pertence.
  const cal = cals.find((c) => c.id === ev.cal)
  // Itens de outros agentes (Nami, Frieren…) são só leitura: o calendário só os exibe.
  const editable = isEditable(ev, cals)
  // Rascunho do título editável do evento.
  const [title, setTitle] = useState(ev.title)
  // Indica se há uma mutação em andamento no popover.
  const [busy, setBusy] = useState(false)
  // Controla a exibição do seletor de cores do evento.
  const [colors, setColors] = useState(false)
  // Duração atual arredondada para uma das opções do seletor (`snapDuration`).
  const initial = ev.start && ev.end ? snapDuration(timeToMin(ev.end) - timeToMin(ev.start)) : 0
  // Duração selecionada em minutos.
  const [duration, setDuration] = useState(initial)
  // Referência do contêiner do popover para gerenciamento de foco.
  const ref = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [onClose])
  useEffect(() => { ref.current?.querySelector<HTMLElement>('input, button')?.focus() }, [])

  // Executa uma mutação assíncrona com estado de ocupado, recarga e tratamento de erro.
  const run = async (fn: () => Promise<unknown>, fallback: string) => {
    setBusy(true)
    try { await fn(); onRefresh() } catch (e) { toast(reason(e, fallback), { tone: 'error' }) } finally { setBusy(false) }
  }

  // Persiste o novo título editado se houver alteração válida.
  const saveTitle = () => {
    if (!editable || title.trim() === ev.title || !title.trim()) { setTitle(ev.title); return }
    void run(async () => {
      if (ev.taskId) await kaguyaApi.updateTask(ev.taskId, { title: title.trim() })
      else await kaguyaApi.updateCalendarEvent(ev.id, { title: title.trim(), calendar_id: gcalCalendarId(ev.cal) })
    }, 'Não foi possível renomear.')
  }

  // Atualiza a duração do evento ou bloco de tempo a partir do seletor.
  const changeDuration = (min: number) => {
    setDuration(min)
    if (!ev.start || !editable || min <= 0) return
    const start = timeToMin(ev.start)
    const s = localISO(ev.day, start)
    const e = localISO(ev.day, start + min)
    void run(async () => {
      if (ev.taskId) await kaguyaApi.setTimeBlock(ev.taskId, { start_at: s, end_at: e })
      else await kaguyaApi.updateCalendarEvent(ev.id, { start: s, end: e, day: ev.day, calendar_id: gcalCalendarId(ev.cal) })
    }, 'Não foi possível mudar a duração.')
    // Se falhar, a lista recarrega com a duração real (onRefresh) — o seletor volta junto.
  }

  // Aplica ou limpa a cor personalizada de um evento do Google Calendar.
  const color = (c: string | null) => {
    setColors(false)
    void run(() => kaguyaApi.updateCalendarEvent(ev.id, { color: c, calendar_id: gcalCalendarId(ev.cal) }), 'Não foi possível mudar a cor.')
  }

  const left = clamp(pos.x, 12, window.innerWidth - 308)
  const top = clamp(pos.y, 12, window.innerHeight - 260)
  const time = ev.allDay || !ev.start ? 'Dia inteiro' : `${minToLabel(timeToMin(ev.start))} – ${minToLabel(timeToMin(ev.end ?? ev.start) + (ev.end ? 0 : 30))}`

  return (
    <>
      <div className="cal-pop-scrim" onClick={onClose} aria-hidden="true" />
      <div ref={ref} className="cal-pop" style={{ '--cc': resolveColor(ev, cals), left, top } as CSSProperties} role="dialog" aria-label={`Evento: ${ev.title}`}>
        <div className="cal-pop-bar" />
        <div className="cal-pop-body">
          {editable
            ? <input className="cpop-title" aria-label="Título do evento" value={title} disabled={busy} onChange={(e) => setTitle(e.target.value)} onBlur={saveTitle} onKeyDown={(e) => { if (e.key === 'Enter') (e.target as HTMLInputElement).blur() }} />
            : <span className="cpop-title">{ev.title}</span>}
          <div className="cpop-meta"><Icon name="clock" size={13} />{fmtDate(ev.day)} · {time}{ev.recurring && <> · <Icon name="recurring" size={12} /> repete</>}{ev.virtual && ' · prevista'}{ev.skipped && ' · não feita'}</div>
          {editable && !ev.allDay && ev.start && (
            <Select aria-label="Duração" value={duration} disabled={busy} onChange={(e) => changeDuration(Number(e.target.value))}>
              {DURATIONS.filter((d) => d.v > 0).map((d) => <option key={d.v} value={d.v}>{d.label}</option>)}
            </Select>
          )}
          {ev.loc && <div className="cpop-meta"><Icon name="place" size={13} /><a href={mapsLinkFor(ev.loc)} target="_blank" rel="noreferrer">{ev.loc}</a></div>}
          <div className="cpop-cal"><span className="pc-dot" />{cal?.name ?? ev.cal}</div>

          {colors && (
            <div className="cal-colors" role="listbox" aria-label="Cor do evento">
              {CAL_SWATCHES.map((s, i) => <button key={s} type="button" role="option" aria-selected={ev.color === s} aria-label={`Cor ${i + 1}`} className={`cal-sw${ev.color === s ? ' sel' : ''}`} style={{ background: s } as CSSProperties} onClick={() => color(s)} />)}
              <Button size="sm" variant="ghost" onClick={() => color(null)}>Cor do calendário</Button>
            </div>
          )}

          <div className="cpop-actions">
            {ev.taskId && <Button size="sm" variant="primary" icon="detail-panel" onClick={() => { k.openTask(ev.taskId); onClose() }}>Abrir tarefa</Button>}
            {ev.virtual && ev.seriesTaskId && <Button size="sm" variant="primary" icon="detail-panel" onClick={() => { k.openTask(ev.seriesTaskId!); onClose() }}>Abrir série</Button>}
            {ev.taskId && <Button size="sm" icon={ev.done ? 'undo' : 'check'} disabled={busy} onClick={() => void run(() => toggleTaskOf(ev, k), 'Não foi possível concluir.')}>{ev.done ? 'Reabrir' : 'Concluir'}</Button>}
            {!editable && ev.deepLink && <Button size="sm" variant="primary" icon="link" onClick={() => { window.location.href = ev.deepLink! }}>Abrir em {cal?.name ?? ev.cal}</Button>}
            {editable && isGcalId(ev.cal) && <Button size="sm" icon="palette" aria-pressed={colors} onClick={() => setColors((v) => !v)}>Cor</Button>}
            {editable && <Button size="sm" icon="copy" disabled={busy} onClick={() => void run(() => duplicate(ev, k), 'Não foi possível duplicar.')}>Duplicar</Button>}
            {editable && <Button size="sm" variant="danger" icon="delete" disabled={busy} onClick={() => void (async () => { try { if (await remove(ev)) { onClose(); onRefresh() } } catch (e) { toast(reason(e, 'Não foi possível excluir.'), { tone: 'error' }) } })()}>Excluir</Button>}
          </div>
        </div>
      </div>
    </>
  )
}

/** Menu do clique direito: as ações mais usadas sem abrir o detalhe. */
// Menu de contexto rápido exibido ao clicar com o botão direito em um evento.
// `extra` acrescenta ações (a visão Cartões põe ali o "Mudar dia"). Sem ele, o menu das outras visões fica exatamente igual.
export function EventMenu({ ev, cals, pos, onClose, onRefresh, onOpen, extra }: Common & { pos: { x: number; y: number }; onOpen: () => void; extra?: MenuItem[] }) {
  const k = useKaguya()
  const editable = isEditable(ev, cals)
  const cal = cals.find((c) => c.id === ev.cal)
  // Envolve uma ação: roda, recarrega o calendário e mostra o erro como aviso (nunca deixa a promessa solta).
  const guard = (fn: () => Promise<unknown>, fallback: string) => () => { void fn().then(onRefresh).catch((e) => toast(reason(e, fallback), { tone: 'error' })) }
  const items: MenuItem[] = [{ id: 'open', label: 'Ver detalhes', onSelect: onOpen }]
  if (ev.taskId) {
    items.push({ id: 'panel', label: 'Abrir tarefa', onSelect: () => k.openTask(ev.taskId) })
    items.push({ id: 'done', label: ev.done ? 'Reabrir' : 'Concluir', onSelect: guard(() => toggleTaskOf(ev, k), 'Não foi possível concluir.') })
  } else if (ev.virtual && ev.seriesTaskId) {
    items.push({ id: 'series', label: 'Abrir série', onSelect: () => k.openTask(ev.seriesTaskId!) })
  }
  if (extra) items.push(...extra)
  if (editable) {
    items.push({ id: 'dup', label: 'Duplicar', onSelect: guard(() => duplicate(ev, k), 'Não foi possível duplicar.') })
    items.push({ id: 'del', label: 'Excluir', onSelect: guard(() => remove(ev), 'Não foi possível excluir.') })
  } else if (ev.deepLink) items.push({ id: 'link', label: `Abrir em ${cal?.name ?? ev.cal}`, onSelect: () => { window.location.href = ev.deepLink! } })
  // Com `extra`, o menu também é usado só pelo teclado: o foco entra nele, as setas andam e, ao fechar, o foco volta.
  const box = useRef<HTMLDivElement>(null)
  const byKeyboard = !!extra
  useEffect(() => {
    if (!byKeyboard) return
    const back = document.activeElement as HTMLElement | null
    box.current?.querySelector<HTMLElement>('.ds-mi')?.focus()
    // Só devolve o foco se ninguém o pegou: "Abrir tarefa", por exemplo, leva o foco para o painel.
    return () => { if (back?.isConnected && (!document.activeElement || document.activeElement === document.body)) back.focus() }
  }, [byKeyboard])
  // Setas ↑/↓ andam pelos itens e dão a volta no fim da lista.
  const onArrows = (e: ReactKeyboardEvent) => {
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return
    e.preventDefault()
    const all = [...(box.current?.querySelectorAll<HTMLElement>('.ds-mi') ?? [])]
    all[(all.indexOf(document.activeElement as HTMLElement) + (e.key === 'ArrowDown' ? 1 : -1) + all.length) % all.length]?.focus()
  }
  // Altura reservada para o menu caber na janela: a de sempre ou, com itens a mais, uma folga maior.
  const room = extra ? items.length * 40 + 24 : 200
  return (
    <>
      <div className="cal-pop-scrim" onClick={onClose} aria-hidden="true" />
      <div ref={box} onKeyDown={byKeyboard ? onArrows : undefined} className={`cal-ctx${extra ? ' kc-menu' : ''}`} style={{ left: clamp(pos.x, 8, window.innerWidth - 220), top: clamp(pos.y, 8, window.innerHeight - room) }}>
        <Menu items={items} onClose={onClose} label={`Ações de ${ev.title}`} className="kn-ctx-menu" />
      </div>
    </>
  )
}
