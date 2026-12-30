// Regras PURAS da visão Cartões do Calendário: quais semanas aparecem, o que cada cartão mostra, em que ordem, com que cor e
// quantos cabem por dia. "Puras" = só recebem dados e devolvem dados. Não há tela nem rede aqui, e por isso dá para testar cada
// regra sozinha.

import { parseISODate } from '../../../design/core/format'
import type { IconName } from '../../../design'
import type { CalEvent, Calendar, Task } from '../types'
import { minToLabel, resolveColor, taskToEvent, timeToMin, windowFor } from './calendar'

// ── Ajustes da visão ──────────────────────────────────────────────────────────

// O que pode aparecer embaixo do título, em cada cartão.
export type CardField = 'time' | 'list' | 'person' | 'tag'

// Os cinco ajustes desta visão. Ficam guardados no aparelho e não mexem nas outras visões.
export interface CardPrefs {
  /** Campos mostrados embaixo do título. */
  fields: CardField[]
  /** Mostrar as tarefas concluídas? */
  showDone: boolean
  /** Mostrar sábado e domingo? */
  showWeekends: boolean
  /** Quantos cartões cada dia mostra antes do "+N mais". */
  perDay: 3 | 5 | 'all'
  /** De onde vem a cor do cartão: da origem (calendário), da lista ou sem cor. */
  color: 'origin' | 'list' | 'none'
}

// Valores iniciais: poucos cartões por dia, para o mês não virar uma parede de texto.
export const DEFAULT_CARD_PREFS: CardPrefs = { fields: ['time', 'list'], showDone: true, showWeekends: true, perDay: 3, color: 'origin' }

// Valores aceitos em cada ajuste. O que não estiver aqui é ignorado.
const FIELDS: CardField[] = ['time', 'list', 'person', 'tag']
const PER_DAY: CardPrefs['perDay'][] = [3, 5, 'all']
const COLORS: CardPrefs['color'][] = ['origin', 'list', 'none']

/** Lê os ajustes guardados sem confiar neles: valor estranho ou faltando volta ao inicial, sem erro na tela. */
export function readCardPrefs(raw: unknown): CardPrefs {
  // Se o que veio não é um objeto (vazio, texto, corrompido), trata como "nada guardado".
  const r = (raw && typeof raw === 'object' ? raw : {}) as Partial<Record<keyof CardPrefs, unknown>>
  const d = DEFAULT_CARD_PREFS
  return {
    // Lista vazia é uma escolha válida: a pessoa pode querer só o título.
    fields: Array.isArray(r.fields) ? FIELDS.filter((f) => (r.fields as unknown[]).includes(f)) : d.fields,
    showDone: typeof r.showDone === 'boolean' ? r.showDone : d.showDone,
    showWeekends: typeof r.showWeekends === 'boolean' ? r.showWeekends : d.showWeekends,
    perDay: PER_DAY.find((v) => v === r.perDay) ?? d.perDay,
    color: COLORS.find((v) => v === r.color) ?? d.color,
  }
}

// ── Semanas do mês ────────────────────────────────────────────────────────────

/** As semanas (de domingo a sábado) que têm algum dia do mês: 4, 5 ou 6. A visão Mês mostra sempre 6. */
export function weeksOf(ref: string): string[][] {
  // Os mesmos 42 dias que a visão Mês busca. Assim, trocar entre Mês e Cartões não pede nada novo ao servidor.
  const { days } = windowFor('month', ref)
  const month = parseISODate(ref).getMonth()
  const weeks = Array.from({ length: 6 }, (_, w) => days.slice(w * 7, w * 7 + 7))
  // Fica só a semana em que pelo menos um dia é do mês mostrado.
  return weeks.filter((week) => week.some((d) => parseISODate(d).getMonth() === month))
}

/** As semanas que a tela desenha. Sem fim de semana, sobram 5 dias, e sai a semana em que nenhum deles é do mês. */
export function visibleWeeks(ref: string, showWeekends: boolean): string[][] {
  const weeks = weeksOf(ref)
  if (showWeekends) return weeks
  const month = parseISODate(ref).getMonth()
  return weeks.map((week) => week.filter((d) => !isWeekend(d))).filter((week) => week.some((d) => parseISODate(d).getMonth() === month))
}

/** É sábado ou domingo? */
export const isWeekend = (day: string): boolean => parseISODate(day).getDay() % 6 === 0

// ── Cartões ───────────────────────────────────────────────────────────────────

// Um cartão pronto para desenhar.
export interface CardItem {
  ev: CalEvent
  /** A tarefa que gerou o evento. Fica vazia nos itens do Google e dos outros agentes. */
  task?: Task
  /** Ícone e nome do tipo: a cor nunca é o único sinal do que é o item. */
  icon: IconName
  kind: string
  /** "14:00", ou vazio quando o item não tem horário. */
  time: string
  /** Nome da lista da tarefa. Sem tarefa, o nome do calendário. */
  list: string
  /** Nomes dos responsáveis e etiquetas ("#casa"), ou vazio. */
  person: string
  tag: string
  /** Cor do cartão. `null` = neutro (concluída, ou ajuste "sem cor"). */
  color: string | null
}

// Tipo de cada origem que não é a Kaguya: o ícone e o nome falado pelo leitor de tela.
const SOURCES: Record<string, [IconName, string]> = {
  nami: ['money', 'Finanças'], komi: ['cake', 'Pessoas'], frieren: ['book', 'Leitura'], violet: ['journal', 'Diário'], akane: ['movie', 'Filme'],
  marin: ['anime', 'Anime'], mai: ['series', 'Série'], yato: ['trip', 'Viagem'], futaba: ['game', 'Jogo'],
}

// Escolhe o ícone e o nome do tipo do item.
function kindOf(ev: CalEvent, task?: Task): [IconName, string] {
  if (ev.cal !== 'kaguya') return SOURCES[ev.cal] ?? ['calendar', 'Evento']
  if (ev.done) return ['success', 'Tarefa concluída']
  if (task?.type === 'event') return ['calendar', 'Evento']
  if (task?.type === 'birthday') return ['gift', 'Aniversário']
  // Ocorrência prevista: ainda não existe como tarefa, é só a repetição calculada.
  if (ev.virtual) return ['recurring', 'Tarefa prevista']
  return ['task', 'Tarefa']
}

// Decide a cor do cartão conforme o ajuste. Concluída fica sempre neutra: já saiu do caminho.
function colorOf(ev: CalEvent, task: Task | undefined, cals: Calendar[], mode: CardPrefs['color'], listColors: Record<number, string | null>): string | null {
  if (ev.done || mode === 'none') return null
  const own = mode === 'list' && task ? listColors[task.project_id] : null
  return own || resolveColor(ev, cals)
}

/**
 * Junta cada evento com a tarefa que o gerou. O evento já traz título, dia e horário. A tarefa traz o que o evento não tem: a
 * lista, as pessoas e as etiquetas.
 */
export function buildCards(events: CalEvent[], tasks: Task[], cals: Calendar[], mode: CardPrefs['color'] = 'origin', listColors: Record<number, string | null> = {}): CardItem[] {
  // O id do evento é o mesmo que `taskToEvent` calcula: serve de ponte, inclusive para as previstas, que não têm id próprio.
  const byEvent = new Map<string, Task>()
  for (const t of tasks) { const e = taskToEvent(t); if (e) byEvent.set(e.id, t) }
  return events.map((ev) => {
    const task = ev.cal === 'kaguya' ? byEvent.get(ev.id) : undefined
    const [icon, kind] = kindOf(ev, task)
    return {
      ev, task, icon, kind,
      // Passa por minutos para sair na hora local: o servidor pode mandar o horário em outro fuso.
      time: ev.start && !ev.allDay ? minToLabel(timeToMin(ev.start)) : '',
      list: task?.project_name ?? cals.find((c) => c.id === ev.cal)?.name ?? '',
      person: task?.assignees?.map((a) => a.name).join(', ') ?? '',
      tag: task?.tags?.map((t) => `#${t.name}`).join(' ') ?? '',
      color: colorOf(ev, task, cals, mode, listColors),
    }
  })
}

/** Ordem dentro do dia: sem horário primeiro, depois por horário. Empate mantém a ordem recebida. */
export function sortDay(items: CardItem[]): CardItem[] {
  // Sem horário vale -1, que vem antes da meia-noite (0).
  const at = (c: CardItem) => (c.time ? timeToMin(c.time) : -1)
  return [...items].sort((a, b) => at(a) - at(b))
}

/** Os cartões de cada dia, já em ordem. */
export function cardsByDay(items: CardItem[]): Record<string, CardItem[]> {
  const out: Record<string, CardItem[]> = {}
  for (const c of items) (out[c.ev.day] ??= []).push(c)
  for (const day of Object.keys(out)) out[day] = sortDay(out[day])
  return out
}

/** Separa o que o dia mostra do que fica atrás do "+N mais". */
export function limitDay(items: CardItem[], perDay: CardPrefs['perDay']): { shown: CardItem[]; hidden: number } {
  const shown = perDay === 'all' ? items : items.slice(0, perDay)
  return { shown, hidden: items.length - shown.length }
}

/** Quantos itens somem quando sábado e domingo ficam escondidos. A tela conta isso para nada sumir calado. */
export const weekendCount = (days: string[], byDay: Record<string, CardItem[]>): number =>
  days.filter(isWeekend).reduce((sum, d) => sum + (byDay[d]?.length ?? 0), 0)
