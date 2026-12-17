// Funções puras da Central de Avisos: rotas por hash, agrupamento por dia (fuso local), texto das imagens.

import { AGENTS, type AgentInfo } from '../../design/core/agents'
import type { Notice, ReadFilter, View } from './types'

// ── rotas por hash: #notificacoes[/lidas] · #newsletters[/lidas] · #arquivadas · #canais · #remetentes ──
// A leitura é `<aba>[/lidas]/ler/<id>`. `#nao-lidas` e `#todas` (links antigos) abrem Notificações.

// Estado de navegação da Central de Avisos decodificado do hash da URL.
export interface Route {
  view: View
  /** Só em Notificações e Newsletters: não lidas (padrão) ou lidas. */
  filter?: ReadFilter
  /** Aviso aberto na leitura. */
  id?: number
}

// Mapeamento de cada visão da Central de Avisos para seu slug de hash.
const SLUG: Record<View, string> = {
  notifications: 'notificacoes', newsletters: 'newsletters', archived: 'arquivadas', channels: 'canais', senders: 'remetentes',
}
// Mapa reverso de slugs (incluindo aliases legados) para a visão correspondente.
const BY_SLUG: Record<string, View> = {
  ...Object.fromEntries(Object.entries(SLUG).map(([view, slug]) => [slug, view as View])),
  'nao-lidas': 'notifications',
  todas: 'notifications',
}

/** Notificações e Newsletters têm o par Não lidas · Lidas; as demais telas não. */
export const hasReadFilter = (view: View): boolean => view === 'notifications' || view === 'newsletters'

// Converte o hash da URL em um objeto Route estruturado.
export function routeFromHash(hash: string): Route {
  const parts = hash.replace(/^#/, '').split('/').filter(Boolean)
  // Link curto vindo de push/deep link: #ler/41 (sem saber de qual aba veio — a tela corrige se for newsletter).
  if (parts[0] === 'ler') {
    const id = Number(parts[1])
    return Number.isInteger(id) && id > 0 ? { view: 'notifications', filter: 'unread', id } : { view: 'notifications', filter: 'unread' }
  }
  const view = BY_SLUG[parts[0] ?? ''] ?? 'notifications'
  const rest = parts.slice(1)
  const filter: ReadFilter | undefined = hasReadFilter(view) ? (rest[0] === 'lidas' ? 'read' : 'unread') : undefined
  if (rest[0] === 'lidas') rest.shift()
  if (rest[0] === 'ler') {
    const id = Number(rest[1])
    if (Number.isInteger(id) && id > 0) return { view, filter, id }
  }
  return filter ? { view, filter } : { view }
}

// Serializa um objeto Route de volta para o formato de hash da URL.
export function hashFor(route: Route): string {
  const base = route.filter === 'read' && hasReadFilter(route.view) ? `${SLUG[route.view]}/lidas` : SLUG[route.view]
  return route.id ? `${base}/ler/${route.id}` : base
}

// ── datas: sempre as partes LOCAIS do navegador (America/Sao_Paulo), nunca toISOString().slice ──

// Preenche um número com zero à esquerda até ter dois dígitos.
const pad = (n: number) => String(n).padStart(2, '0')

// Extrai a chave de dia local (AAAA-MM-DD) a partir de um timestamp ISO.
export function dayKey(iso: string): string {
  const d = new Date(iso)
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}

// Formata a hora local (HH:MM) de um timestamp ISO.
export function timeLabel(iso: string): string {
  const d = new Date(iso)
  return `${pad(d.getHours())}:${pad(d.getMinutes())}`
}

// Abreviações dos dias da semana usadas nos cabeçalhos de data.
const WEEKDAYS = ['dom', 'seg', 'ter', 'qua', 'qui', 'sex', 'sáb']
// Abreviações dos meses usadas nos cabeçalhos de data.
const MONTHS = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez']

// Gera o rótulo legível do dia ("Hoje", "Ontem" ou data abreviada).
export function dayLabel(key: string, todayKey: string): string {
  if (key === todayKey) return 'Hoje'
  const [y, m, d] = key.split('-').map(Number)
  const ontem = new Date(Number(todayKey.slice(0, 4)), Number(todayKey.slice(5, 7)) - 1, Number(todayKey.slice(8, 10)) - 1)
  if (key === `${ontem.getFullYear()}-${pad(ontem.getMonth() + 1)}-${pad(ontem.getDate())}`) return 'Ontem'
  const date = new Date(y, m - 1, d)
  const ano = y === Number(todayKey.slice(0, 4)) ? '' : ` de ${y}`
  return `${WEEKDAYS[date.getDay()]}, ${d} de ${MONTHS[m - 1]}${ano}`
}

// Formata data e hora completas no fuso local para a tela de leitura.
export function longStamp(iso: string): string {
  const d = new Date(iso)
  return `${WEEKDAYS[d.getDay()]}, ${d.getDate()} de ${MONTHS[d.getMonth()]} de ${d.getFullYear()} · ${timeLabel(iso)}`
}

// Grupo de avisos pertencentes ao mesmo dia local.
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

// Verifica se o HTML contém imagens bloqueadas em `data-src`.
export const hasBlockedImages = (html: string): boolean => /\sdata-src="/.test(html)

// ── agentes ──────────────────────────────────────────────────────────────────

// Busca os metadados do agente pelo identificador, retornando null se não existir.
export function agentOf(id: string): AgentInfo | null {
  return AGENTS.find((a) => a.id === id) ?? null
}
