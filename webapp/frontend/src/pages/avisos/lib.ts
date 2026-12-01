// Funções puras da Central de Avisos: rotas por hash, agrupamento por dia (fuso local), texto das imagens.

import { AGENTS, type AgentInfo } from '../../design/core/agents'
import type { Notice, View } from './types'

// ── rotas por hash: #nao-lidas · #todas · #newsletters · #arquivadas · #canais · #remetentes · #nao-lidas/ler/12 ──

export interface Route {
  view: View
  /** Aviso aberto na leitura. */
  id?: number
}

const SLUG: Record<View, string> = {
  unread: 'nao-lidas', all: 'todas', newsletters: 'newsletters', archived: 'arquivadas', channels: 'canais', senders: 'remetentes',
}
const BY_SLUG = Object.fromEntries(Object.entries(SLUG).map(([view, slug]) => [slug, view as View])) as Record<string, View>

export function routeFromHash(hash: string): Route {
  const parts = hash.replace(/^#/, '').split('/').filter(Boolean)
  // Link curto vindo de push/deep link: #ler/41 (sem saber de qual aba veio).
  if (parts[0] === 'ler') {
    const id = Number(parts[1])
    return Number.isInteger(id) && id > 0 ? { view: 'all', id } : { view: 'unread' }
  }
  const view = BY_SLUG[parts[0] ?? ''] ?? 'unread'
  if (parts[1] === 'ler') {
    const id = Number(parts[2])
    if (Number.isInteger(id) && id > 0) return { view, id }
  }
  return { view }
}

export function hashFor(route: Route): string {
  return route.id ? `${SLUG[route.view]}/ler/${route.id}` : SLUG[route.view]
}

// ── datas: sempre as partes LOCAIS do navegador (America/Sao_Paulo), nunca toISOString().slice ──

const pad = (n: number) => String(n).padStart(2, '0')

export function dayKey(iso: string): string {
  const d = new Date(iso)
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}

export function timeLabel(iso: string): string {
  const d = new Date(iso)
  return `${pad(d.getHours())}:${pad(d.getMinutes())}`
}

const WEEKDAYS = ['dom', 'seg', 'ter', 'qua', 'qui', 'sex', 'sáb']
const MONTHS = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez']

export function dayLabel(key: string, todayKey: string): string {
  if (key === todayKey) return 'Hoje'
  const [y, m, d] = key.split('-').map(Number)
  const ontem = new Date(Number(todayKey.slice(0, 4)), Number(todayKey.slice(5, 7)) - 1, Number(todayKey.slice(8, 10)) - 1)
  if (key === `${ontem.getFullYear()}-${pad(ontem.getMonth() + 1)}-${pad(ontem.getDate())}`) return 'Ontem'
  const date = new Date(y, m - 1, d)
  const ano = y === Number(todayKey.slice(0, 4)) ? '' : ` de ${y}`
  return `${WEEKDAYS[date.getDay()]}, ${d} de ${MONTHS[m - 1]}${ano}`
}

export function longStamp(iso: string): string {
  const d = new Date(iso)
  return `${WEEKDAYS[d.getDay()]}, ${d.getDate()} de ${MONTHS[d.getMonth()]} de ${d.getFullYear()} · ${timeLabel(iso)}`
}

export interface DayGroup {
  key: string
  label: string
  items: Notice[]
}

/** Agrupa (já ordenados do mais novo para o mais antigo) por dia local. */
export function groupByDay(items: Notice[], todayKey: string): DayGroup[] {
  const groups: DayGroup[] = []
  for (const n of items) {
    const key = dayKey(n.created_at)
    const last = groups[groups.length - 1]
    if (last && last.key === key) last.items.push(n)
    else groups.push({ key, label: dayLabel(key, todayKey), items: [n] })
  }
  return groups
}

// ── corpo ────────────────────────────────────────────────────────────────────

/** Newsletters chegam com as imagens em `data-src` (bloqueadas); ao liberar, viram `src`. */
export function withImages(html: string, show: boolean): string {
  return show ? html.replace(/\sdata-src="/g, ' src="') : html
}

export const hasBlockedImages = (html: string): boolean => /\sdata-src="/.test(html)

// ── agentes ──────────────────────────────────────────────────────────────────

export function agentOf(id: string): AgentInfo | null {
  return AGENTS.find((a) => a.id === id) ?? null
}
