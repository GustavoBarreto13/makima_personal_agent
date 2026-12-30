// O filtro único das telas de tarefas (Lista, Quadro, Matriz, Calendário). Junta três coisas que valem ao mesmo tempo:
//   1) filtros rápidos (Lista, Prioridade, Vencimento…), na tela, pelo `useCollection`;
//   2) um filtro salvo com nome (a smart-list), escolhido no painel;
//   3) regras avançadas (E/OU).
// O 2 e o 3 são avaliados no servidor, que devolve os ids aceitos. Tudo fica guardado por tela, no aparelho.
// A tela recebe a lista já filtrada e as peças prontas (chips, links da linha e fim do painel).

import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import { CollectionFilters, collectionChips, countLabel, FilterBar, FilterLink, toast, type FilterChip, type FilterPanel } from '../../../design'
import { clearFilters, filterItems, type CollectionSchema } from '../../../design/core/collection'
import { pluralize } from '../../../design/core/format'
import { readJSON, writeJSON } from '../../../design/core/ports'
import { useCollection, type UseCollection } from '../../../design/headless/useCollection'
import { webStorage } from '../../../design/headless/web'
import { kaguyaApi } from '../api'
import { AdvancedRules, SavedFilters, SaveFilterModal } from '../components/TaskFilters'
import { useKaguya } from '../context'
import type { Filter, FilterRules, Task, TaskContext } from '../types'
import { allRules, completeRules, countConditions, toSavedRules } from './savedFilter'
import { makeTasksSchema, type TaskSchemaOptions } from './schemas'
import { safe, useLoad } from './useLoad'

export const NOUN: [string, string] = ['tarefa', 'tarefas']

/** Tarefa projetada de uma série recorrente não tem id próprio: vale o da série. */
const defaultIdOf = (t: Task): number | null => t.id ?? t.series_task_id ?? null

// Quanto esperar (ms) depois da última tecla antes de perguntar ao servidor: digitar "casa" não vira quatro pedidos.
const TYPING = 300

// O que o `useCollection` não guarda: regras avançadas (mesmo incompletas), subtarefas à mostra e o filtro salvo em uso.
interface Extra { rules: FilterRules | null; subs: boolean; saved: number | null }
const NO_EXTRA: Extra = { rules: null, subs: false, saved: null }

/** Guarda o `Extra` de cada tela no aparelho e relê quando a mesma tela troca de lista. */
function useExtra(scope: string): [Extra, (patch: Partial<Extra>) => void] {
  const key = `kaguya:filter-extra:${scope}`
  const [box, setBox] = useState(() => ({ key, value: readJSON(webStorage, key, NO_EXTRA) }))
  const current = box.key === key ? box : { key, value: readJSON(webStorage, key, NO_EXTRA) }
  if (current !== box) setBox(current)
  useEffect(() => { writeJSON(webStorage, box.key, box.value) }, [box])
  const patch = useCallback((p: Partial<Extra>) => setBox((b) => ({ ...b, value: { ...b.value, ...p } })), [])
  return [current.value, patch]
}

// Opções de configuração do hook de filtragem de tarefas.
export interface TaskFilterOptions {
  /** Identifica a tela (`list:12`, `calendar`…): cada uma guarda os próprios filtros. */
  scope: string
  tasks: Task[]
  /** Oferece o filtro de Lista (telas que cruzam listas). */
  showProject?: boolean
  /** Oferece o filtro de Grupo (telas que cruzam grupos). */
  showGroup?: boolean
  /** A tela começa só com as tarefas principais e oferece “Mostrar N subtarefas”. */
  hideSubtasks?: boolean
  sortBy?: TaskSchemaOptions['sortBy']
  groupBy?: TaskSchemaOptions['groupBy']
  idOf?: (t: Task) => number | null | undefined
}

// Resultado: a coleção filtrada e as peças que a tela encaixa na linha dos filtros e no painel.
export interface TaskFilter {
  schema: CollectionSchema<Task>
  c: UseCollection<Task>
  /** A lista sem os filtros rápidos: dela saem as opções e as contagens do painel. */
  items: Task[]
  /** Aplica os filtros em vigor a outra lista de tarefas, sem busca nem ordenação. */
  apply: (list: Task[]) => Task[]
  /** Todos os filtros ligados, um a um. */
  chips: FilterChip[]
  /** Só os que não vêm do esquema (filtro salvo e regras): o `CollectionLayout` já mostra os outros. */
  ownChips: FilterChip[]
  /** Limpa tudo, com Desfazer. */
  clearAll: () => void
  /** Ações da linha: subtarefas, salvar filtro, tentar de novo. */
  links: ReactNode
  /** Fim do painel: filtros salvos e regras avançadas. */
  footer: ReactNode
}

// Hook que combina filtros rápidos locais, filtro salvo e regras avançadas avaliadas no servidor.
export function useTaskFilter({ scope, tasks, showProject = false, showGroup = false, hideSubtasks = false, sortBy, groupBy, idOf = defaultIdOf }: TaskFilterOptions): TaskFilter {
  const k = useKaguya()
  const contexts = useLoad<TaskContext[]>(() => safe(() => kaguyaApi.listContexts(), []), [])
  const contextNames = useMemo(
    () => Object.fromEntries((contexts.state.status === 'ok' ? contexts.state.data : []).map((x) => [x.id, x.name])) as Record<number, string>,
    [contexts.state],
  )
  const projectGroups = useMemo(() => Object.fromEntries(k.projects.map((p) => [p.id, p.group_id ?? null])) as Record<number, number | null>, [k.projects])
  const groupNames = useMemo(() => Object.fromEntries(k.groups.map((g) => [g.id, g.name])) as Record<number, string>, [k.groups])

  const [extra, setExtra] = useExtra(scope)
  const [saving, setSaving] = useState(false) // janela "Salvar filtro" aberta?
  // Filtro salvo em uso. Se ele foi excluído, simplesmente deixa de valer.
  const saved: Filter | null = k.filters.find((x) => x.id === extra.saved) ?? null
  // Só a parte pronta das regras vale; a incompleta continua no painel, esperando.
  const ready = useMemo(() => completeRules(extra.rules), [extra.rules])
  // O pedido ao servidor em texto: só pergunta de novo quando ele muda de verdade.
  const ask = JSON.stringify(allRules(saved?.rules, ready))

  const [ids, setIds] = useState<Set<number> | null>(null)
  const [failed, setFailed] = useState(false)
  const [tries, setTries] = useState(0)
  // Regras → ids aceitos (refaz quando muda a regra, o espaço ou os dados).
  useEffect(() => {
    const rules = JSON.parse(ask) as FilterRules | null
    setFailed(false)
    if (!rules) { setIds(null); return }
    let live = true
    const timer = setTimeout(() => {
      kaguyaApi.taskFilterIds(rules, k.space)
        .then((r) => { if (live) setIds(r.ids ? new Set(r.ids) : null) })
        // Sem resposta, os outros filtros continuam valendo e a regra fica guardada: a linha oferece tentar de novo.
        .catch(() => { if (live) { setIds(null); setFailed(true) } })
    }, TYPING)
    return () => { live = false; clearTimeout(timer) }
  }, [ask, k.space, k.rev, tries])

  // A tarefa passa pelo filtro salvo e pelas regras?
  const accepts = (t: Task) => { const id = idOf(t); return !ids || (id != null && ids.has(id)) }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const accepted = useMemo(() => (ids ? tasks.filter(accepts) : tasks), [tasks, ids])
  // Sem "Mostrar subtarefas", só as principais entram na lista e nas contagens.
  const mainOnly = hideSubtasks && !extra.subs
  const items = useMemo(() => (mainOnly ? accepted.filter((t) => t.parent_id == null) : accepted), [accepted, mainOnly])

  // Esquema da coleção de tarefas com facetas de contexto, projeto e grupo conforme a tela.
  const schema = useMemo(
    () => makeTasksSchema({
      scope: `kaguya:${scope}`, today: k.today, sortBy, groupBy, contextNames,
      projectNames: showProject ? k.projectNames : undefined,
      projectGroups: showGroup ? projectGroups : undefined, groupNames: showGroup ? groupNames : undefined,
    }),
    [scope, k.today, sortBy, groupBy, contextNames, showProject, showGroup, k.projectNames, projectGroups, groupNames],
  )
  const c = useCollection(schema, items, { today: k.today })

  // Lista, grupo ou local que não existe mais: o filtro sai e a tela avisa, em vez de esconder tudo sem explicação.
  useEffect(() => {
    let facets = c.state.facets
    for (const f of schema.facets) {
      if (f.kind !== 'enum' || !['project', 'group', 'context'].includes(f.id)) continue
      const values = facets[f.id]?.values ?? {}
      const alive = Object.fromEntries(Object.entries(values).filter(([v]) => f.options.some((o) => o.value === v)))
      if (Object.keys(alive).length === Object.keys(values).length) continue
      facets = { ...facets, [f.id]: Object.values(alive).some(Boolean) ? { ...facets[f.id], values: alive } : {} }
    }
    if (facets === c.state.facets) return
    c.applyFilters({ q: c.state.q, facets })
    toast('Um filtro saiu: o item dele não aparece mais aqui.')
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [schema, c.state.facets])

  const apply = useCallback(
    (list: Task[]) => filterItems(schema, { ...c.state, q: '' }, ids ? list.filter(accepts) : list, k.today),
    [schema, c.state, ids, k.today], // eslint-disable-line react-hooks/exhaustive-deps
  )

  // Troca parte do extra e oferece voltar atrás.
  const undoable = (patch: Partial<Extra>, message: string) => {
    const before = extra
    setExtra(patch)
    toast(message, { undo: () => setExtra(before) })
  }
  const ownChips: FilterChip[] = [
    ...(saved ? [{ key: 'saved', label: saved.name, onRemove: () => undoable({ saved: null }, `Filtro “${saved.name}” removido.`) }] : []),
    ...(ready ? [{ key: 'rules', label: `Regras · ${countConditions(ready)}`, onRemove: () => undoable({ rules: null }, 'Regras avançadas removidas.') }] : []),
  ]
  const chips = [...ownChips, ...collectionChips(c)]
  // Limpa os três tipos de filtro de uma vez; Desfazer devolve todos.
  const clearAll = () => {
    const before = { q: c.state.q, facets: c.state.facets, extra }
    const empty = clearFilters(schema, c.state)
    c.applyFilters({ q: empty.q, facets: empty.facets })
    setExtra({ rules: null, saved: null })
    toast('Filtros limpos.', { undo: () => { c.applyFilters(before); setExtra(before.extra) } })
  }

  // Quantas subtarefas estão escondidas, respeitando os filtros ligados.
  const subs = mainOnly ? apply(tasks.filter((t) => t.parent_id != null)).length : 0
  const links = (
    <>
      {subs > 0 && <FilterLink onClick={() => setExtra({ subs: true })}>Mostrar {pluralize(subs, 'subtarefa', 'subtarefas')}</FilterLink>}
      {hideSubtasks && extra.subs && <FilterLink onClick={() => setExtra({ subs: false })}>Esconder subtarefas</FilterLink>}
      {chips.length > 0 && <FilterLink onClick={() => setSaving(true)}>Salvar filtro</FilterLink>}
      {failed && <span className="ds-fcount" role="status">As regras não carregaram. <FilterLink onClick={() => setTries((n) => n + 1)}>Tentar de novo</FilterLink></span>}
      {saving && <SaveFilterModal {...toSavedRules(c.state.facets, saved?.rules, ready)} onClose={() => setSaving(false)} />}
    </>
  )
  // Na tela do próprio filtro salvo não faz sentido oferecer ele mesmo.
  const others = k.filters.filter((x) => scope !== `filter:${x.id}`)
  const footer = (
    <>
      <SavedFilters filters={others} current={saved?.id ?? null} onPick={(id) => setExtra({ saved: id })} />
      <AdvancedRules rules={extra.rules} onChange={(rules) => setExtra({ rules: rules.conditions.length ? rules : null })} />
    </>
  )

  return { schema, c, items, apply, chips, ownChips, clearAll, links, footer }
}

/** A linha dos filtros nas telas com barra própria (Quadro e Calendário). */
export function TaskFilterBar({ f, panel, count = countLabel(f.c.result.count, f.c.result.total, NOUN) }: { f: TaskFilter; panel: FilterPanel; count?: string }) {
  return <FilterBar panel={panel} chips={f.chips} count={count} onClear={f.clearAll}>{f.links}</FilterBar>
}

/** Os grupos do painel nas telas com barra própria. */
export function taskFilterGroups(f: TaskFilter, panel: FilterPanel, note?: string): ReactNode {
  return (
    <>
      {note && <p className="ds-hint">{note}</p>}
      <CollectionFilters schema={f.schema} c={f.c} items={f.items} startOpen={panel.narrow ? 1 : 2}>{f.footer}</CollectionFilters>
    </>
  )
}
