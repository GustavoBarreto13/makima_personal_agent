// Respostas montadas a partir de outras guardadas (spec 102).
//
// A agenda pode ser aberta em qualquer semana, e o extrato, em qualquer período. Guardar cada combinação seria impossível:
// o app guarda uma janela larga e recorta dela o que a tela pediu. As regras de recorte repetem as do servidor.
// Sem React nem rede.

import { pageTmp } from './rules'

type Row = Record<string, unknown>
/** Endereço guardado que serve de fonte, e como tirar dele a resposta. Mais de uma fonte: elas se somam. */
export interface Derived { from: string[]; make: (sources: unknown[]) => unknown }

const query = (path: string) => new URLSearchParams(path.split('?')[1] ?? '')
const fold = (s: unknown) => String(s ?? '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase()
const plus = (iso: string, days: number) => {
  const [y, m, d] = iso.split('-').map(Number)
  const at = new Date(y, m - 1, d + days)
  return `${at.getFullYear()}-${String(at.getMonth() + 1).padStart(2, '0')}-${String(at.getDate()).padStart(2, '0')}`
}

/** Acha janelas guardadas da mesma rota (e dos mesmos outros parâmetros) que cobrem o período pedido. */
function covering(known: string[], route: string, start: string, end: string, names: [string, string], same: Record<string, string | null>): string | undefined {
  return known.find((k) => {
    if (k.split('?')[0] !== route) return false
    const q = query(k)
    return (q.get(names[0]) ?? '9') <= start && (q.get(names[1]) ?? '') >= end && Object.entries(same).every(([n, v]) => (q.get(n) ?? null) === v)
  })
}

/**
 * Diz de onde tirar uma resposta que não está guardada com aquele endereço.
 *
 * @param path - Endereço pedido.
 * @param known - Endereços guardados.
 * @returns A fonte e o recorte, ou `null` se só com internet.
 */
export function derive(path: string, known: string[]): Derived | null {
  const route = path.split('?')[0]
  const q = query(path)

  if (route === '/api/tasks/calendar' || route === '/api/tasks/calendar/aggregate' || route === '/api/tasks/calendar/events') {
    const [start, end] = [q.get('start') ?? '', q.get('end') ?? '']
    const from = covering(known, route, start, end, ['start', 'end'], { space: q.get('space') })
    if (!from) return null
    const day = (v: unknown) => String(v ?? '').slice(0, 10)
    const tasks = (rows: Row[]) => rows.filter((t) => day(t.due_date) >= start && day(t.due_date) <= end && (!q.get('project_id') || String(t.project_id) === q.get('project_id')))
    const wanted = q.get('sources')?.split(',')
    const items = (rows: Row[]) => rows.filter((i) => day(i.date) <= end && (day(i.end) || day(i.date)) >= start && (!wanted || wanted.includes(String(i.cal))))
    return { from: [from], make: ([data]) => (Array.isArray(data) ? (route.endsWith('/events') ? items(data) : tasks(data)) : { ...(data as Row), items: items((data as { items: Row[] }).items) }) }
  }

  if (route === '/api/tasks/completed') {
    const from = known.find((k) => k.split('?')[0] === route && query(k).get('space') === q.get('space'))
    const text = fold(q.get('q'))
    // A resposta agrupa por dia ou lista direto: nos dois casos, filtra as tarefas pelo título.
    const only = (v: unknown): unknown => Array.isArray(v) ? v.map(only).filter((x) => x !== undefined)
      : typeof v === 'object' && v ? ('completed_at' in v ? (fold((v as Row).title).includes(text) ? v : undefined) : Object.fromEntries(Object.entries(v).map(([k, x]) => [k, Array.isArray(x) ? only(x) : x]))) : v
    return from ? { from: [from], make: ([data]) => (text ? only(data) : data) } : null
  }

  if (route === '/api/finances/transactions') {
    const wide = known.find((k) => k.split('?')[0] === route && query(k).get('limit') === '5000')
    if (!wide) return null
    // Período que começa antes do guardado: mostra o que há, e a tela diz de quando são os dados.
    const [start, end] = [q.get('start_date') ?? '', q.get('end_date') ?? '9999']
    const text = fold(q.get('q'))
    const [limit, offset] = [Number(q.get('limit') ?? 0), Number(q.get('offset') ?? 0)]
    return { from: [wide], make: ([data]) => {
      const rows = (data as { transactions: Row[] }).transactions.filter((t) => String(t.data) >= start && String(t.data) <= end
        && ['tipo', 'categoria', 'account_id', 'card_id'].every((f) => !q.get(f) || t[f] === q.get(f)) && (!text || fold(t.name).includes(text) || fold(t.notes).includes(text)))
      const page = limit ? rows.slice(offset, offset + limit) : rows
      return { status: 'ok', transactions: page, count: page.length, total: page.reduce((n, t) => n + Number(t.valor), 0), has_more: limit > 0 && rows.length > offset + limit }
    } }
  }

  if (route === '/api/maomao/week') {
    const start = q.get('start')
    if (!start) return null
    const end = plus(start, Number(q.get('days') ?? 7) - 1)
    const from = known.filter((k) => { if (k.split('?')[0] !== route) return false; const s = query(k).get('start') ?? '9'; return s <= end && plus(s, Number(query(k).get('days')) - 1) >= start })
    return from.length ? { from, make: (all) => ({ ...(all[0] as Row), start, days: all.flatMap((d) => (d as { days: Row[] }).days).filter((d) => String(d.day) >= start && String(d.day) <= end).sort((a, b) => (String(a.day) < String(b.day) ? -1 : 1)) }) } : null
  }
  if (route === '/api/maomao/symptoms') {
    const from = known.find((k) => k.split('?')[0] === route)
    const days = Number(q.get('days') ?? 7)
    return from ? { from: [from], make: ([data]) => {
      const rows = (data as { symptoms: Row[] }).symptoms
      const now = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Sao_Paulo' }).format(new Date())
      return { ...(data as Row), symptoms: rows.filter((s) => String(s.day) > plus(now, -days)) }
    } } : null
  }

  // Dia do diário sem nada escrito: não há o que baixar, e a tela precisa abrir para escrever.
  if (route === '/api/journal/page' && known.some((k) => k.startsWith('/api/journal/page?'))) {
    const date = q.get('date') ?? ''
    return { from: [], make: () => ({ page: { id: null, date, type_id: 1, dream: null, font: null, num: 0, created_at: null, updated_at: null }, bullets: [] }) }
  }
  if (/^\/api\/journal\/(letters|unsaid|emotion-logs)$/.test(route) && known.some((k) => k.startsWith('/api/journal/'))) {
    const id = Number(q.get('page_id'))
    return id < 0 ? { from: [], make: () => [] } : null
  }
  return null
}

/** A resposta de "criar o dia" quando não há internet: o número provisório é o próprio dia. */
export const blankPage = (date: string) => ({ page: { id: pageTmp(date), date, type_id: 1, dream: null, font: null, num: 0, created_at: null, updated_at: null }, bullets: [] })
