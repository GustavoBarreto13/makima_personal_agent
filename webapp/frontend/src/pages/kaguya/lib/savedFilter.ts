// Regras dos filtros da Kaguya, sem tela e sem rede:
//   isComplete / completeRules  separam a regra pronta da que ainda falta preencher (a incompleta não filtra nem se perde)
//   allRules                    junta filtro salvo e regras avançadas num pedido só para o servidor
//   toSavedRules                traduz os filtros rápidos ligados para a mesma linguagem das regras, para guardar com nome

import type { FacetValue } from '../../../design/core/collection'
import type { FilterCondition, FilterNode, FilterRules } from '../types'

// Operadores que não pedem valor: "sem data", "vencidas", "adiadas".
const NO_VALUE = new Set(['none', 'overdue', 'deferred'])

/** Um item da regra é um grupo (tem condições dentro) ou uma condição simples? */
export const isGroup = (n: FilterNode): n is FilterRules => 'conditions' in n

/** A condição já tem tudo o que precisa para valer? */
export function isComplete(c: FilterCondition): boolean {
  if (NO_VALUE.has(c.op)) return true
  if (Array.isArray(c.value)) return c.value.length > 0
  if (typeof c.value === 'string') return c.value.trim() !== ''
  return c.value !== null && c.value !== undefined
}

/** Só a parte pronta das regras; `null` quando nada está pronto. */
export function completeRules(rules: FilterRules | null): FilterRules | null {
  if (!rules) return null
  const conditions = rules.conditions.flatMap((n): FilterNode[] => {
    if (!isGroup(n)) return isComplete(n) ? [n] : []
    const inner = completeRules(n)
    return inner ? [inner] : []
  })
  return conditions.length ? { ...rules, conditions } : null
}

/** Quantas condições simples há na regra, contando as de dentro dos grupos. */
export function countConditions(rules: FilterRules | null): number {
  return rules ? rules.conditions.reduce((n, c) => n + (isGroup(c) ? countConditions(c) : 1), 0) : 0
}

/** Várias regras que precisam valer juntas viram uma só. */
export function allRules(...parts: (FilterRules | null | undefined)[]): FilterRules | null {
  const list = parts.filter((p): p is FilterRules => !!p && p.conditions.length > 0)
  return list.length < 2 ? list[0] ?? null : { combinator: 'and', conditions: list }
}

// Atalhos para montar condições.
const cond = (field: FilterCondition['field'], op: string, value: unknown = null): FilterCondition => ({ field, op, value })
/** Um item sozinho não precisa de grupo. */
const join = (combinator: FilterRules['combinator'], list: FilterNode[]): FilterNode[] => (list.length > 1 ? [{ combinator, conditions: list }] : list)

// Cada faixa de vencimento em datas RELATIVAS (hoje, amanhã, 7 dias), para o filtro salvo não envelhecer.
const DUE: Record<string, FilterNode> = {
  overdue: cond('due_date', 'overdue'),
  past: { combinator: 'and', conditions: [cond('type', 'in', ['event']), cond('due_date', 'before', 'today')] },
  today: cond('due_date', 'eq', 'today'),
  tomorrow: cond('due_date', 'eq', 'tomorrow'),
  week: { combinator: 'and', conditions: [cond('due_date', 'after', 'tomorrow'), cond('due_date', 'before', '8d')] },
  later: cond('due_date', 'after', '7d'),
  none: cond('due_date', 'none'),
}
// Interruptor da tela → campo da regra.
const FLAGS: Record<string, FilterCondition['field']> = { myday: 'my_day', recurring: 'recurring', blocked: 'blocked', notes: 'has_description', subtasks: 'has_children' }

/**
 * Os filtros ligados, prontos para guardar com nome.
 *
 * @returns `rules` (ou `null`, se nada dá para guardar) e `left`, o que não tem regra equivalente e ficaria de fora.
 */
export function toSavedRules(facets: Record<string, FacetValue>, ...extra: (FilterRules | null | undefined)[]): { rules: FilterRules | null; left: string[] } {
  const left: string[] = []
  const conditions: FilterNode[] = []
  for (const [id, v] of Object.entries(facets)) {
    if (FLAGS[id]) { if (v.flag) conditions.push(cond(FLAGS[id], 'eq', true)); continue }
    let on = Object.keys(v.values ?? {}).filter((x) => v.values?.[x])
    const minus = v.mode === 'nothas'
    // Não existe regra para "a lista não tem grupo".
    if (id === 'group' && on.includes('none')) { left.push('Sem grupo'); on = on.filter((x) => x !== 'none') }
    if (!on.length) continue
    switch (id) {
      case 'type': conditions.push(cond('type', minus ? 'not_in' : 'in', on)); break
      case 'project': conditions.push(cond('project_id', minus ? 'not_in' : 'in', on.map(Number))); break
      case 'group': conditions.push(cond('group_id', minus ? 'not_in' : 'in', on.map(Number))); break
      case 'priority': conditions.push(...join('or', on.map((p) => cond('priority', 'eq', Number(p))))); break
      case 'due': conditions.push(...join('or', on.map((b) => DUE[b]))); break
      case 'gtd': conditions.push(...join('or', on.map((g) => (g === 'none' ? cond('gtd_status', 'none') : cond('gtd_status', 'eq', g))))); break
      case 'context': conditions.push(...join('or', on.map((x) => (x === 'none' ? cond('context_id', 'none') : cond('context_id', 'eq', Number(x)))))); break
      case 'tags': conditions.push(...(minus ? on.map((t) => cond('tag', 'not_has', t)) : join('or', on.map((t) => cond('tag', 'has', t))))); break
    }
  }
  const quick: FilterRules | null = conditions.length ? { combinator: 'and', conditions } : null
  return { rules: allRules(quick, ...extra), left }
}
