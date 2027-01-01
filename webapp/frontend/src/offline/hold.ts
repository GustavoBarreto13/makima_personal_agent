// Guardar uma gravação feita sem internet (spec 102, FR-011, FR-013 e FR-014).
//
// Guardar não é só pôr no fim da fila. Antes, a gravação nova pode:
//   - desfazer outra que ainda não saiu (Desfazer, reabrir, desmarcar): as duas somem e nada vai ao servidor;
//   - apagar um item criado aqui mesmo: some a criação e tudo que dependia dela;
//   - mudar de novo o mesmo item: as duas mudanças viram uma, com o valor de antes da primeira.
// O que já pode ter chegado ao servidor nunca é mexido: a gravação nova entra depois dela, na ordem.

import type { PersistentQueue, QueuedRequest, QueueMethod } from '../design/core/offlineQueue'
import { baseOf, madeUp, newTmp, pageDate, ruleFor, targetOf, tmpsIn, type Rule } from './rules'

type Row = Record<string, unknown>
export interface Write { id: string; method: QueueMethod; path: string; body?: unknown; uncertain?: boolean }

const same = (a: unknown, b: unknown) => JSON.stringify(a ?? null) === JSON.stringify(b ?? null)
/**
 * Marcas de Desfazer que as respostas provisórias deram à tela: dizem quais gravações da fila cancelar.
 *
 * A Frieren manda vários passos juntos (`steps`): registrar a leitura e terminar o livro são duas gravações, desfeitas de
 * uma vez. Se algum passo não veio da fila, não há marca: cancelar só um deles deixaria o outro valendo.
 */
const undoMarks = (body: unknown): number[] => {
  const b = (body ?? {}) as { undo?: { tmp?: number }; previous?: { tmp?: number }; undo_token?: string; steps?: { tmp?: number }[] }
  const marks = b.steps?.map((s) => s.tmp) ?? [b.undo?.tmp ?? b.previous?.tmp ?? Number(b.undo_token)]
  return marks.every((m): m is number => !!m && m < 0) ? marks : []
}
const OPPOSITE: [QueueMethod, RegExp, QueueMethod, (path: string) => string][] = [
  ['POST', /\/restore$/, 'DELETE', (p) => p.replace(/\/restore$/, '')],
  ['POST', /^\/api\/tasks\/-?\d+\/reopen$/, 'POST', (p) => p.replace(/reopen$/, 'complete')],
  ['DELETE', /\/(checkin|my-day|log|time-block)$/, 'POST', (p) => p],
  ['POST', /\/toggle$/, 'POST', (p) => p],
]

/**
 * Guarda a gravação e devolve a resposta provisória para a tela.
 *
 * @param queue - Fila de envios.
 * @param write - O pedido.
 * @param shown - O item como a tela o mostrava, quando se sabe.
 */
export function hold(queue: PersistentQueue, write: Write, shown: Row | null): Row {
  const { method, path, body } = write
  const rule: Rule = ruleFor(method, path) ?? { method, route: /^$/, agent: 'makima', label: 'Alteração', kind: 'act' }
  const answer = (tmp: number) => madeUp(rule, path, body, tmp, shown)
  // O primeiro item, durante um envio, pode estar a caminho. O incerto pode já estar gravado.
  const free = () => queue.pending().filter((q, i) => !q.uncertain && !(queue.sending() && i === 0))
  const again = queue.pending().find((q) => q.id === write.id)
  if (again) return answer(again.tmp ?? 0)

  if (!write.uncertain) {
    const marks = undoMarks(body)
    const marked = free().filter((q) => marks.includes(q.prev?.tmp ?? 0) || marks.includes(q.tmp ?? 0))
    if (marked.length && marked.length === marks.length) {
      for (const q of marked) {
        // Última mudança de um envio que já juntava duas: volta ao que ele era antes dela, e a primeira segue na fila.
        if (q.prev && marks.includes(q.prev.tmp)) queue.change({ ...q, body: q.prev.body, base: q.prev.base, prev: undefined })
        else queue.remove(q.id)
      }
      return answer(marks[0])
    }
    const other = marks.length ? undefined : OPPOSITE.find(([m, route]) => m === method && route.test(path.split('?')[0]))
    const undone = other && free().find((q) => q.method === other[2] && q.path.split('?')[0] === other[3](path.split('?')[0]) && (!/\/checkin$|\/log$/.test(q.path) || sameDay(q, path)))
    if (undone) { queue.remove(undone.id); return answer(undone.tmp ?? newTmp()) }

    const target = rule.kind === 'gone' ? Number(targetOf(rule, path)) : 0
    if (target < 0 && free().some((q) => q.tmp === target)) {
      free().filter((q) => q.tmp === target || tmpsIn([q.path, q.body]).includes(target)).forEach((q) => queue.remove(q.id))
      return answer(target)
    }

    const twin = free().find((q) => q.method === method && q.path === path && joins(rule, path, q.body, body))
    if (twin) {
      const mark = newTmp()
      const next: QueuedRequest = { ...twin, prev: { tmp: mark, body: twin.body, base: twin.base }, body: { ...(twin.body as Row), ...(body as Row) }, base: { ...baseOf(rule, path, body, shown), ...twin.base } }
      // Voltou ao que era antes: não há mais nada a enviar.
      const back = rule.kind === 'edit' && Object.keys(next.body as Row).every((k) => next.base && k in next.base && same((next.body as Row)[k], next.base[k]))
      if (back) { queue.remove(twin.id); return answer(twin.tmp ?? 0) }
      queue.change(next)
      // Editar: o número é só a marca do Desfazer, e vale para esta mudança. Nos outros casos ele é também o id do item
      // criado, que não pode trocar no meio do caminho.
      return answer(rule.kind === 'edit' ? mark : (twin.tmp ?? 0))
    }
  }
  const item = queue.enqueue({ ...write, tmp: newTmp(), base: baseOf(rule, path, body, shown) ?? undefined })
  return answer(item.tmp!)
}

/** Duas gravações do mesmo endereço que viram uma só. */
function joins(r: Rule, path: string, a: unknown, b: unknown): boolean {
  if (path === '/api/journal/bullets') {
    const [x, y] = [a, b] as Row[]
    return x.position !== undefined && x.page_id === y.page_id && x.position === y.position
  }
  return r.kind === 'edit' || r.method === 'PUT'
}

/** Desmarcar cancela a marcação do mesmo dia, não a de outro. */
function sameDay(q: QueuedRequest, path: string): boolean {
  const wanted = new URLSearchParams(path.split('?')[1] ?? '')
  const day = wanted.get('date') ?? wanted.get('period_date')
  const b = (q.body ?? {}) as { date?: string; period_date?: string }
  return !day || day === (b.date ?? b.period_date)
}

// ── Números provisórios na hora de enviar ────────────────────────────────────

/** O id que o servidor deu ao item criado. */
export function realId(method: string, path: string, answer: unknown): unknown {
  const a = (answer ?? {}) as Row
  const wrap = ruleFor(method, path)?.wrap
  return (wrap && (a[wrap] as Row | undefined)?.id) ?? a.id ?? a.log_id ?? a.diary_id ?? a.nami_transaction_id ?? null
}

/** Troca cada número provisório conhecido pelo verdadeiro, no endereço e no corpo. */
export function swap<T extends { path: string; body?: unknown }>(req: T, ids: Record<string, unknown>): T {
  const change = (v: unknown): unknown => {
    if ((typeof v === 'number' || typeof v === 'string') && String(v) in ids) return ids[String(v)]
    if (Array.isArray(v)) return v.map(change)
    return v && typeof v === 'object' ? Object.fromEntries(Object.entries(v).map(([k, x]) => [k, change(x)])) : v
  }
  const path = req.path.replace(/-\d{8,}/g, (m) => (m in ids ? encodeURIComponent(String(ids[m])) : m))
  return { ...req, path, body: change(req.body) }
}

/** Dias do diário que ainda não têm página no servidor, citados num pedido. */
export const missingPages = (req: { path: string; body?: unknown }, ids: Record<string, unknown>): string[] => {
  const page = (req.body as Row | undefined)?.page_id ?? Number(/[?&]page_id=(-\d{8})(&|$)/.exec(req.path)?.[1])
  const date = pageDate(page)
  return date && !(String(page) in ids) ? [date] : []
}
