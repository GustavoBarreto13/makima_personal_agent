// Motor de coleções — filtrar, agrupar e ordenar listas de qualquer domínio.
// Portado da lógica de pages/kaguya/lib/listControls.ts, mas sem saber o que é "tarefa":
// cada domínio descreve um ESQUEMA de facetas (defineCollection). TypeScript puro, sem DOM.
//
// Regras do padrão: toda tela com lista/grade de itens usa este motor. No mínimo: busca + uma faceta
// de status/tipo + uma data + ordenação por 2 campos.

import { dayNumber, todayISO } from './format'

// ── facetas ──────────────────────────────────────────────────────────────────

// Faixas de data de um filtro (últimos 7/30/90 dias, este ano ou todas).
export type DateBucket = 'last7' | 'last30' | 'last90' | 'thisYear' | 'all'

// Campos comuns a todo tipo de faceta (filtro): identificador e rótulo.
interface FacetBase {
  id: string
  label: string
}

/** Escolha entre opções (multi-seleção por padrão). Com `excludable`, o `mode` `nothas` vira "todas menos as marcadas". */
// Faceta de seleção múltipla baseada em opções predefinidas.
export interface EnumFacet<T> extends FacetBase {
  kind: 'enum'
  options: { value: string; label?: string }[]
  /** O valor do item; uma lista quando ele cabe em mais de uma opção (ex.: jogo do PC que também está no Game Pass). */
  get: (item: T) => string | string[]
  excludable?: boolean
}

/** Etiquetas livres, com modo "tem / não tem". Opções vêm dos próprios itens. */
// Faceta de filtragem por tags livres extraídas dos itens.
export interface TagsFacet<T> extends FacetBase {
  kind: 'tags'
  get: (item: T) => string[]
}

/** Valor numérico com mínimo (ex.: nota mínima). */
// Faceta numérica com limite mínimo configurável.
export interface RangeFacet<T> extends FacetBase {
  kind: 'range'
  get: (item: T) => number | null
  min: number
  max: number
  step: number
  /** Como o controle é desenhado. */
  display: 'stars' | 'slider'
}

/** Janela de datas por atalhos (últimos 7/30/90 dias, este ano, tudo). */
// Faceta de intervalo de datas por faixas predefinidas.
export interface DateFacet<T> extends FacetBase {
  kind: 'dateRange'
  get: (item: T) => string
  buckets: DateBucket[]
  /** Padrão do esquema (não conta como "filtro ativo"). */
  defaultBucket: DateBucket
  /** `false` quando a tela busca cada período no servidor: a lista à mão não sabe quantos itens os outros períodos têm. */
  counts?: false
}

/** Liga/desliga (ex.: só favoritos, só recordes). */
// Faceta booleana simples de ativar/desativar.
export interface FlagFacet<T> extends FacetBase {
  kind: 'flag'
  get: (item: T) => boolean
}

/** Pessoas da Komi, por id. */
// Faceta de filtragem por pessoas associadas ao item.
export interface PeopleFacet<T> extends FacetBase {
  kind: 'people'
  /** Pessoas do item: o id guarda a escolha, o nome aparece na tela. */
  get: (item: T) => { id: string; name: string }[]
}

// Uma faceta é um dos seis tipos de filtro (união discriminada por `kind`).
export type Facet<T> = EnumFacet<T> | TagsFacet<T> | RangeFacet<T> | DateFacet<T> | FlagFacet<T> | PeopleFacet<T>

// Forma de agrupar a lista (ex.: por status): cada grupo recebe uma chave e um título.
export interface GroupDef<T> {
  id: string
  label: string
  key: (item: T) => string
}

// Forma de ordenar a lista: como extrair o valor de cada item.
export interface SortDef<T> {
  id: string
  label: string
  value: (item: T) => number | string
}

// Declaração completa de uma coleção: filtros, agrupamentos, ordenações e escopo de persistência.
export interface CollectionSchema<T> {
  /** Escopo de persistência, ex.: "frieren:library". */
  scope: string
  /** Textos pesquisáveis do item. */
  search: (item: T) => string[]
  facets: Facet<T>[]
  groups: GroupDef<T>[]
  sorts: SortDef<T>[]
  defaults?: Partial<Pick<CollectionState, 'groupBy' | 'sortBy' | 'dir'>>
}

// ── estado ───────────────────────────────────────────────────────────────────

// Valor escolhido pelo usuário em uma faceta (o que vale depende do tipo dela).
export interface FacetValue {
  /** enum / tags / people: valores marcados. */
  values?: Record<string, boolean>
  /** tags: "tem" ou "não tem". enum excludable: "só estas" ou "todas menos estas". */
  mode?: 'has' | 'nothas'
  /** range: mínimo escolhido (0 = sem filtro). */
  min?: number
  /** dateRange: atalho escolhido. */
  bucket?: DateBucket
  /** flag. */
  flag?: boolean
}

// Estado da coleção: busca, valores dos filtros, ordenação e agrupamento escolhidos.
export interface CollectionState {
  q: string
  facets: Record<string, FacetValue>
  groupBy: string
  sortBy: string
  dir: 'asc' | 'desc'
}

/** Valida e devolve o schema (exige ao menos uma ordenação). */
// Registra e valida a definição de uma coleção.
export function defineCollection<T>(schema: CollectionSchema<T>): CollectionSchema<T> {
  if (!schema.sorts.length) throw new Error(`Coleção ${schema.scope}: declare ao menos 1 ordenação`)
  return schema
}

/** Estado inicial: sem busca, sem filtros ativos e com a primeira ordenação. */
// Constrói o estado padrão de uma coleção a partir do schema.
export function defaultState<T>(schema: CollectionSchema<T>): CollectionState {
  const facets: Record<string, FacetValue> = {}
  for (const f of schema.facets) {
    if (f.kind === 'dateRange') facets[f.id] = { bucket: f.defaultBucket }
  }
  return {
    q: '',
    facets,
    groupBy: schema.defaults?.groupBy ?? 'none',
    sortBy: schema.defaults?.sortBy ?? schema.sorts[0].id,
    dir: schema.defaults?.dir ?? 'desc',
  }
}

/** Mescla um estado salvo com os padrões atuais (esquemas mudam; o salvo pode estar defasado). */
// Normaliza um estado persistido: ordem e agrupamento que não existem mais voltam ao padrão.
export function normalizeState<T>(schema: CollectionSchema<T>, saved: Partial<CollectionState> | null | undefined): CollectionState {
  const d = defaultState(schema)
  if (!saved) return d
  // Um filtro que o esquema ainda não tem fica guardado sem valer: as opções dele podem vir do servidor daqui a pouco.
  const facets = { ...saved.facets }
  for (const id of Object.keys(d.facets)) facets[id] = { ...d.facets[id], ...facets[id] }
  const groupOk = saved.groupBy === 'none' || schema.groups.some((g) => g.id === saved.groupBy)
  const sortOk = schema.sorts.some((s) => s.id === saved.sortBy)
  return {
    q: '',
    facets,
    groupBy: groupOk && saved.groupBy ? saved.groupBy : d.groupBy,
    sortBy: sortOk && saved.sortBy ? saved.sortBy : d.sortBy,
    dir: saved.dir === 'asc' || saved.dir === 'desc' ? saved.dir : d.dir,
  }
}

// ── filtragem ────────────────────────────────────────────────────────────────

// Chaves marcadas (valor true) de um mapa de seleção.
const selected = (v?: Record<string, boolean>): string[] => Object.keys(v ?? {}).filter((k) => v?.[k])

// Quantos dias atrás cada faixa de data aceita (null = sem limite).
function bucketMaxAge(b: DateBucket): number | null {
  return b === 'last7' ? 7 : b === 'last30' ? 30 : b === 'last90' ? 90 : null
}

// Diz se o item passa pelo filtro de uma faceta (sem valor escolhido, passa).
function passesFacet<T>(f: Facet<T>, v: FacetValue | undefined, item: T, today: string): boolean {
  if (!v) return true
  switch (f.kind) {
    case 'enum': {
      const sel = selected(v.values)
      if (!sel.length) return true
      const has = [f.get(item)].flat().some((x) => sel.includes(x))
      return f.excludable && v.mode === 'nothas' ? !has : has
    }
    case 'tags': {
      const sel = selected(v.values)
      if (!sel.length) return true
      const has = sel.some((t) => f.get(item).includes(t))
      return v.mode === 'nothas' ? !has : has
    }
    case 'people': {
      const sel = selected(v.values)
      return !sel.length || f.get(item).some((p) => sel.includes(p.id))
    }
    case 'range': {
      if (!v.min) return true
      const x = f.get(item)
      return x !== null && x >= v.min
    }
    case 'flag':
      return !v.flag || f.get(item)
    case 'dateRange': {
      const b = v.bucket ?? f.defaultBucket
      if (b === 'all') return true
      const date = f.get(item)
      if (b === 'thisYear') return date.slice(0, 4) === today.slice(0, 4)
      const max = bucketMaxAge(b) as number
      return dayNumber(today) - dayNumber(date) <= max
    }
  }
}

/** Aplica a busca e todas as facetas; o item precisa passar por todas. */
// Filtra a lista de itens segundo a busca textual e as facetas ativas.
export function filterItems<T>(schema: CollectionSchema<T>, state: CollectionState, items: T[], today: string = todayISO()): T[] {
  const q = state.q.trim().toLowerCase()
  return items.filter((item) => {
    for (const f of schema.facets) if (!passesFacet(f, state.facets[f.id], item, today)) return false
    if (q && !schema.search(item).join(' ').toLowerCase().includes(q)) return false
    return true
  })
}

/** Ordena sem alterar a lista original (cópia). */
// Retorna uma cópia ordenada dos itens conforme a ordenação selecionada.
export function sortItems<T>(schema: CollectionSchema<T>, state: CollectionState, items: T[]): T[] {
  const def = schema.sorts.find((s) => s.id === state.sortBy) ?? schema.sorts[0]
  const sign = state.dir === 'asc' ? 1 : -1
  return [...items].sort((a, b) => {
    const x = def.value(a)
    const y = def.value(b)
    if (typeof x === 'number' && typeof y === 'number') return (x - y) * sign
    return String(x).localeCompare(String(y), 'pt-BR') * sign
  })
}

// Um grupo de itens com chave e título para exibir.
export interface Group<T> {
  key: string
  items: T[]
}

/** Agrupa preservando a ordem de primeira aparição (a lista já vem ordenada). */
// Particiona os itens em grupos definidos pelo estado atual.
export function groupItems<T>(schema: CollectionSchema<T>, state: CollectionState, items: T[]): Group<T>[] {
  const def = schema.groups.find((g) => g.id === state.groupBy)
  if (!def) return [{ key: '', items }]
  const map = new Map<string, T[]>()
  for (const item of items) {
    const k = def.key(item)
    const arr = map.get(k)
    if (arr) arr.push(item)
    else map.set(k, [item])
  }
  return [...map.entries()].map(([key, arr]) => ({ key, items: arr }))
}

// Resultado de rodar a coleção: itens filtrados/ordenados e seus grupos.
export interface CollectionResult<T> {
  /** Itens filtrados e ordenados. */
  items: T[]
  groups: Group<T>[]
  /** Quantos passaram nos filtros. */
  count: number
  /** Total sem filtros. */
  total: number
}

/** Filtra, ordena e agrupa de uma vez. */
// Executa o pipeline completo da coleção (filtrar, ordenar e agrupar).
export function runCollection<T>(schema: CollectionSchema<T>, state: CollectionState, all: T[], today: string = todayISO()): CollectionResult<T> {
  const filtered = filterItems(schema, state, all, today)
  const items = sortItems(schema, state, filtered)
  return { items, groups: groupItems(schema, state, items), count: items.length, total: all.length }
}

// ── chips de filtros ativos ──────────────────────────────────────────────────

// Um chip de filtro ativo (o que aparece sob a barra, com botão de remover).
export interface ActiveChip {
  /** Faceta de origem ('q' para a busca). */
  facetId: string
  /** Valor específico (enum/tags/people), quando aplicável. */
  value?: string
  label: string
}

/** Lista os filtros ativos como chips legíveis. `items` serve para mostrar o nome das pessoas no lugar do id. */
// Gera a lista de chips representando busca e filtros ativos.
export function activeChips<T>(schema: CollectionSchema<T>, state: CollectionState, items: T[] = []): ActiveChip[] {
  const out: ActiveChip[] = []
  if (state.q.trim()) out.push({ facetId: 'q', label: `“${state.q.trim()}”` })
  for (const f of schema.facets) {
    const v = state.facets[f.id]
    if (!v) continue
    if (f.kind === 'enum') {
      const minus = f.excludable && v.mode === 'nothas' ? 'Sem ' : ''
      for (const k of selected(v.values)) out.push({ facetId: f.id, value: k, label: `${minus}${f.options.find((o) => o.value === k)?.label ?? k}` })
    } else if (f.kind === 'tags') {
      for (const k of selected(v.values)) out.push({ facetId: f.id, value: k, label: `${v.mode === 'nothas' ? 'sem #' : '#'}${k}` })
    } else if (f.kind === 'people') {
      // Procura o nome em qualquer item que cite a pessoa; se ela não aparece mais em nenhum, sobra o rótulo da faceta.
      const nameOf = (id: string) => items.flatMap((i) => f.get(i)).find((p) => p.id === id)?.name
      for (const k of selected(v.values)) out.push({ facetId: f.id, value: k, label: nameOf(k) ?? f.label })
    } else if (f.kind === 'range' && v.min) {
      out.push({ facetId: f.id, label: `${f.label} ≥ ${v.min.toFixed(1)}` })
    } else if (f.kind === 'flag' && v.flag) {
      out.push({ facetId: f.id, label: f.label })
    } else if (f.kind === 'dateRange' && v.bucket && v.bucket !== f.defaultBucket) {
      out.push({ facetId: f.id, label: BUCKET_LABEL[v.bucket] })
    }
  }
  return out
}

// Rótulos legíveis de cada faixa de data para exibição em chips e seletores.
export const BUCKET_LABEL: Record<DateBucket, string> = {
  last7: 'Últimos 7 dias',
  last30: 'Últimos 30 dias',
  last90: 'Últimos 90 dias',
  thisYear: 'Este ano',
  all: 'Tudo',
}

/** Remove um chip (retorna novo estado). */
// Remove um filtro específico correspondente ao chip clicado.
export function clearChip<T>(schema: CollectionSchema<T>, state: CollectionState, chip: ActiveChip): CollectionState {
  if (chip.facetId === 'q') return { ...state, q: '' }
  const f = schema.facets.find((x) => x.id === chip.facetId)
  if (!f) return state
  const facets = { ...state.facets }
  const cur = { ...(facets[f.id] ?? {}) }
  if (f.kind === 'enum' || f.kind === 'tags' || f.kind === 'people') {
    const values = { ...(cur.values ?? {}) }
    if (chip.value !== undefined) delete values[chip.value]
    cur.values = values
    // Sem nada marcado, "todas, menos" se desliga: a próxima marcação volta a querer dizer "só estas".
    if (cur.mode && !selected(values).length) cur.mode = 'has'
  } else if (f.kind === 'range') cur.min = 0
  else if (f.kind === 'flag') cur.flag = false
  else if (f.kind === 'dateRange') cur.bucket = f.defaultBucket
  facets[f.id] = cur
  return { ...state, facets }
}

/** Limpa todos os filtros, mantendo agrupar/ordenar. */
// Restaura busca e facetas para o padrão preservando agrupamento e ordenação.
export function clearFilters<T>(schema: CollectionSchema<T>, state: CollectionState): CollectionState {
  const d = defaultState(schema)
  return { ...d, groupBy: state.groupBy, sortBy: state.sortBy, dir: state.dir }
}

/** Há algum filtro ou busca ativo? */
// Verifica se existe ao menos um filtro ou termo de busca ativo.
export function hasActiveFilters<T>(schema: CollectionSchema<T>, state: CollectionState): boolean {
  return activeChips(schema, state).length > 0
}

// ── URL: filtros e ordenação em query string (compartilhável, e vira deep link no app) ─────

/** Converte o estado em query string, gravando só o que difere do padrão. */
// Serializa o estado da coleção em parâmetros de URL.
export function stateToQuery<T>(schema: CollectionSchema<T>, state: CollectionState): string {
  const p = new URLSearchParams()
  const d = defaultState(schema)
  if (state.q.trim()) p.set('q', state.q.trim())
  if (state.groupBy !== d.groupBy) p.set('g', state.groupBy)
  if (state.sortBy !== d.sortBy) p.set('s', state.sortBy)
  if (state.dir !== d.dir) p.set('d', state.dir)
  for (const f of schema.facets) {
    const v = state.facets[f.id]
    if (!v) continue
    if (f.kind === 'enum' || f.kind === 'tags' || f.kind === 'people') {
      const sel = selected(v.values)
      if (sel.length) p.set(`f.${f.id}`, sel.join(','))
      if ((f.kind === 'tags' || (f.kind === 'enum' && f.excludable)) && v.mode === 'nothas') p.set(`m.${f.id}`, 'nothas')
    } else if (f.kind === 'range' && v.min) p.set(`f.${f.id}`, String(v.min))
    else if (f.kind === 'flag' && v.flag) p.set(`f.${f.id}`, '1')
    else if (f.kind === 'dateRange' && v.bucket && v.bucket !== f.defaultBucket) p.set(`f.${f.id}`, v.bucket)
  }
  return p.toString()
}

/** Lê a query string e reconstrói o estado (valores ausentes ficam no padrão). */
// Desserializa parâmetros de URL em um estado de coleção válido.
export function queryToState<T>(schema: CollectionSchema<T>, query: string): CollectionState {
  const p = new URLSearchParams(query)
  const s = defaultState(schema)
  s.q = p.get('q') ?? ''
  const g = p.get('g')
  if (g && (g === 'none' || schema.groups.some((x) => x.id === g))) s.groupBy = g
  const so = p.get('s')
  if (so && schema.sorts.some((x) => x.id === so)) s.sortBy = so
  const dir = p.get('d')
  if (dir === 'asc' || dir === 'desc') s.dir = dir
  for (const f of schema.facets) {
    const raw = p.get(`f.${f.id}`)
    if (raw === null) continue
    if (f.kind === 'enum' || f.kind === 'tags' || f.kind === 'people') {
      const values: Record<string, boolean> = {}
      raw.split(',').filter(Boolean).forEach((k) => (values[k] = true))
      s.facets[f.id] = f.kind === 'tags' || (f.kind === 'enum' && f.excludable) ? { values, mode: p.get(`m.${f.id}`) === 'nothas' ? 'nothas' : 'has' } : { values }
    } else if (f.kind === 'range') s.facets[f.id] = { min: Number(raw) || 0 }
    else if (f.kind === 'flag') s.facets[f.id] = { flag: raw === '1' }
    else if (f.kind === 'dateRange' && (f.buckets as string[]).includes(raw)) s.facets[f.id] = { bucket: raw as DateBucket }
  }
  return s
}

// ── opções com contagem (o painel de filtros) ────────────────────────────────

// Uma opção do painel: quantos itens ela traria agora (`count`) e quantos existem na lista sem filtro nenhum (`total`).
export interface FacetOption {
  value: string
  label: string
  count: number
  total: number
}

/** Valores de um item em uma faceta, do jeito que aparecem como opção (a nota não tem opções: é um controle próprio). */
function facetValues<T>(f: Facet<T>, item: T, today: string): string[] {
  switch (f.kind) {
    case 'enum': return [...new Set([f.get(item)].flat())]
    case 'tags': return [...new Set(f.get(item))]
    case 'people': return [...new Set(f.get(item).map((p) => p.id))]
    case 'flag': return f.get(item) ? ['1'] : []
    case 'dateRange': return f.buckets.filter((b) => passesFacet(f, { bucket: b }, item, today))
    case 'range': return []
  }
}

/**
 * Opções de cada faceta com a contagem. Cada grupo é contado ignorando a escolha dele mesmo e respeitando a dos outros:
 * assim o número diz o que a opção traria, e marcar uma não zera as vizinhas.
 */
export function facetOptions<T>(schema: CollectionSchema<T>, state: CollectionState, items: T[], today: string = todayISO()): Record<string, FacetOption[]> {
  const q = state.q.trim().toLowerCase()
  // Contadores por faceta: valor → [agora, no total].
  const tally = new Map(schema.facets.map((f) => [f.id, new Map<string, [number, number]>()]))
  const names = new Map<string, string>()
  for (const item of items) {
    // Quais facetas barram este item. Nenhuma: conta em todas. Uma só: conta apenas nela. Duas ou mais: em nenhuma.
    const blocked = schema.facets.filter((f) => !passesFacet(f, state.facets[f.id], item, today))
    const searched = !q || schema.search(item).join(' ').toLowerCase().includes(q)
    for (const f of schema.facets) {
      const now = searched && (blocked.length === 0 || (blocked.length === 1 && blocked[0] === f)) ? 1 : 0
      const map = tally.get(f.id)!
      for (const v of facetValues(f, item, today)) {
        const cur = map.get(v) ?? [0, 0]
        map.set(v, [cur[0] + now, cur[1] + 1])
      }
      if (f.kind === 'people') for (const p of f.get(item)) names.set(p.id, p.name)
    }
  }
  return Object.fromEntries(schema.facets.map((f) => {
    const map = tally.get(f.id)!
    const option = (value: string, label: string): FacetOption => ({ value, label, count: map.get(value)?.[0] ?? 0, total: map.get(value)?.[1] ?? 0 })
    if (f.kind === 'enum') return [f.id, f.options.map((o) => option(o.value, o.label ?? o.value))]
    if (f.kind === 'dateRange') return [f.id, f.buckets.map((b) => option(b, BUCKET_LABEL[b]))]
    if (f.kind === 'flag') return [f.id, [option('1', f.label)]]
    // Etiquetas e pessoas podem ser muitas: as mais usadas primeiro. A ordem vem do total, para não dançar a cada clique.
    const label = (v: string) => (f.kind === 'people' ? names.get(v) ?? v : v)
    return [f.id, [...map.keys()].map((v) => option(v, label(v))).sort((a, b) => b.total - a.total || a.label.localeCompare(b.label, 'pt-BR'))]
  }))
}
