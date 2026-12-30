import { describe, expect, it } from 'vitest'
import type { FilterRules } from '../types'
import { allRules, completeRules, countConditions, toSavedRules } from './savedFilter'

const and = (...conditions: FilterRules['conditions']): FilterRules => ({ combinator: 'and', conditions })
const or = (...conditions: FilterRules['conditions']): FilterRules => ({ combinator: 'or', conditions })

describe('regras avançadas', () => {
  it('a condição incompleta não vale, nem dentro de um grupo; a completa continua valendo', () => {
    const vazia = { field: 'tag', op: 'has', value: '' } as const
    const semData = { field: 'due_date', op: 'none', value: null } as const
    expect(completeRules(and(vazia))).toBeNull()
    expect(completeRules(or(vazia, semData, and({ field: 'project_id', op: 'in', value: [] })))).toEqual(or(semData))
    expect(countConditions(or(semData, and(semData, semData)))).toBe(3)
  })
  it('filtro salvo com OU se soma às regras sem virar uma coisa só', () => {
    const a = or({ field: 'priority', op: 'eq', value: 3 })
    const b = and({ field: 'my_day', op: 'eq', value: true })
    expect(allRules(a, null)).toBe(a)
    expect(allRules(a, b)).toEqual(and(a, b))
  })
})

describe('toSavedRules', () => {
  it('traduz cada filtro rápido; várias opções do mesmo filtro valem como OU', () => {
    const { rules, left } = toSavedRules({
      project: { values: { 12: true, 15: false }, mode: 'nothas' },
      priority: { values: { 3: true, 2: true } },
      due: { values: { week: true } },
      tags: { values: { casa: true, rua: true }, mode: 'nothas' },
      myday: { flag: true },
      blocked: { flag: false },
    })
    expect(left).toEqual([])
    expect(rules).toEqual(and(
      { field: 'project_id', op: 'not_in', value: [12] },
      or({ field: 'priority', op: 'eq', value: 2 }, { field: 'priority', op: 'eq', value: 3 }),
      and({ field: 'due_date', op: 'after', value: 'tomorrow' }, { field: 'due_date', op: 'before', value: '8d' }),
      { field: 'tag', op: 'not_has', value: 'casa' },
      { field: 'tag', op: 'not_has', value: 'rua' },
      { field: 'my_day', op: 'eq', value: true },
    ))
  })
  it('diz o que não dá para guardar em vez de sumir com ele', () => {
    expect(toSavedRules({ group: { values: { none: true } } })).toEqual({ rules: null, left: ['Sem grupo'] })
  })
})
