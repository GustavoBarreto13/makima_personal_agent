// O que pode ser gravado sem internet, e como a gravação aparece na tela antes de chegar ao servidor (spec 102, FR-011).
//
// Cada regra diz: qual pedido (verbo e endereço), o nome curto dele e o tipo.
//   new    cria um item. Ele ganha um número provisório (negativo) até o servidor dar o verdadeiro;
//   edit   muda campos de um item. O pedido leva junto o valor de antes, para o servidor perceber se mudou em outro lugar;
//   gone   tira o item das listas;
//   act    outra ação (marcar, adiar, restaurar). Fica na fila; a tela mostra pelo aviso de "esperando internet".
//
// O que NÃO está aqui pede internet: busca fora, leitura por IA, sincronização, envio de arquivo, exclusão definitiva,
// simulações e mudanças de estrutura (listas, colunas, modelos). Sem React nem rede: dá para testar no Node.

import type { AgentId } from '../design/core/agents'
import type { QueuedRequest, QueueMethod } from '../design/core/offlineQueue'

/** Os agentes e a Central de Avisos, que não é um agente. */
export type Area = AgentId | 'avisos'
export type Kind = 'new' | 'edit' | 'gone' | 'act'
type Row = Record<string, unknown>

export interface Rule {
  method: QueueMethod
  route: RegExp
  agent: Area
  label: string
  kind: Kind
  /** Campos que o item precisa ter. Em agentes com número simples, a tarefa 5 e a lista 5 têm o mesmo número. */
  has?: string[]
  /** Nome do item dentro da resposta (ex.: `{ bullet: … }`). */
  wrap?: string
}

const rule = (method: QueueMethod, route: string, agent: Area, label: string, kind: Kind, extra: Pick<Rule, 'has' | 'wrap'> = {}): Rule =>
  ({ method, route: new RegExp(`^/api/${route}$`), agent, label, kind, ...extra })

const N = '(-?\\d+)' // negativo: item criado aqui, ainda sem número do servidor
const U = '([\\w.%-]+)'
const TASK = { has: ['title', 'due_date'] }
const EXPERIMENT = { has: ['title', 'start_date', 'end_date'] }

export const RULES: Rule[] = [
  // Kaguya
  rule('POST', 'tasks', 'kaguya', 'Tarefa', 'new'),
  rule('PATCH', `tasks/${N}`, 'kaguya', 'Tarefa mudada', 'edit', TASK),
  rule('DELETE', `tasks/${N}`, 'kaguya', 'Tarefa excluída', 'gone', TASK),
  rule('POST', `tasks/${N}/complete`, 'kaguya', 'Tarefa concluída', 'act', TASK),
  rule('POST', `tasks/${N}/(?:reopen|restore|move|position|reschedule|my-day|time-block)`, 'kaguya', 'Mudança em tarefa', 'act'),
  rule('DELETE', `tasks/${N}/(?:my-day|time-block)`, 'kaguya', 'Mudança em tarefa', 'act'),
  rule('POST', 'tasks/bulk(?:/undo)?', 'kaguya', 'Mudança em tarefas', 'act'),
  rule('POST', `tasks/inbox/${N}/process`, 'kaguya', 'Entrada organizada', 'act'),
  rule('POST', `tasks/habits/${N}/(?:checkin|my-day)`, 'kaguya', 'Hábito marcado', 'act'),
  rule('DELETE', `tasks/habits/${N}/(?:checkin|my-day)`, 'kaguya', 'Hábito desmarcado', 'act'),
  rule('PATCH', `tasks/habits/${N}`, 'kaguya', 'Hábito mudado', 'edit', { has: ['name', 'freq_num'] }),
  rule('POST', `tasks/experiments/${N}/(?:log|pause|resume)`, 'kaguya', 'Experimento anotado', 'act'),
  rule('DELETE', `tasks/experiments/${N}/log`, 'kaguya', 'Anotação do experimento desfeita', 'act'),
  rule('PATCH', `tasks/experiments/${N}`, 'kaguya', 'Experimento mudado', 'edit', EXPERIMENT),
  rule('PATCH', `tasks/goals/${N}`, 'kaguya', 'Meta mudada', 'edit', { has: ['title', 'milestones'] }),
  rule('PATCH', `tasks/goals/${N}/milestones/${N}`, 'kaguya', 'Marco da meta', 'act'),

  // Violet
  rule('POST', 'journal/page', 'violet', 'Dia aberto', 'act'),
  rule('POST', 'journal/bullets', 'violet', 'Momento do diário', 'new', { wrap: 'bullet' }),
  rule('DELETE', `journal/bullets/${N}`, 'violet', 'Momento apagado', 'gone', { has: ['page_id', 'position'], wrap: 'bullet' }),
  rule('PATCH', `journal/bullets/${N}/favorite`, 'violet', 'Momento favorito', 'edit', { has: ['page_id', 'position'] }),
  rule('PUT', 'journal/page/(?:font|dream)', 'violet', 'Diário', 'act'),
  rule('POST', 'journal/unsaid', 'violet', 'Não dito', 'new', { wrap: 'unsaid' }),
  rule('PATCH', `journal/unsaid/${N}`, 'violet', 'Não dito mudado', 'edit', { has: ['body', 'reason'], wrap: 'unsaid' }),
  rule('POST', `journal/unsaid/${N}/resolve`, 'violet', 'Não dito resolvido', 'act', { wrap: 'unsaid' }),
  rule('DELETE', `journal/unsaid/${N}`, 'violet', 'Não dito apagado', 'gone', { has: ['body', 'reason'] }),
  rule('POST', 'journal/letters', 'violet', 'Carta', 'new', { wrap: 'letter' }),
  rule('PATCH', `journal/letters/${N}`, 'violet', 'Carta mudada', 'edit', { has: ['body', 'recipient'], wrap: 'letter' }),
  rule('DELETE', `journal/letters/${N}`, 'violet', 'Carta apagada', 'gone', { has: ['recipient'] }),
  rule('POST', `journal/letters/${N}/(?:seal|unseal|restore)`, 'violet', 'Carta', 'act', { wrap: 'letter' }),
  rule('POST', 'journal/emotion-logs', 'violet', 'Registro emocional', 'new', { wrap: 'log' }),
  rule('PATCH', `journal/emotion-logs/${N}`, 'violet', 'Registro emocional mudado', 'edit', { has: ['situation', 'intensity'], wrap: 'log' }),
  rule('DELETE', `journal/emotion-logs/${N}`, 'violet', 'Registro emocional apagado', 'gone', { has: ['situation', 'intensity'] }),
  rule('POST', 'journal/values/checkin', 'violet', 'Check-in de valores', 'act'),

  // Maomao
  rule('POST', 'maomao/meals', 'maomao', 'Refeição', 'new', { wrap: 'meal' }),
  rule('PATCH', `maomao/meals/${N}`, 'maomao', 'Refeição mudada', 'edit', { has: ['block', 'portion_eaten'], wrap: 'meal' }),
  rule('DELETE', `maomao/meals/${N}`, 'maomao', 'Refeição apagada', 'gone', { has: ['block', 'portion_eaten'] }),
  rule('POST', 'maomao/symptoms', 'maomao', 'Sintoma', 'new', { wrap: 'symptom' }),
  rule('DELETE', `maomao/symptoms/${N}`, 'maomao', 'Sintoma apagado', 'gone', { has: ['gases', 'dor'] }),
  rule('POST', 'maomao/hydration', 'maomao', 'Hidratação', 'new', { wrap: 'log' }),
  rule('DELETE', `maomao/hydration/${N}`, 'maomao', 'Hidratação desfeita', 'gone', { has: ['volume_ml', 'quantity'] }),
  rule('POST', `maomao/supplements/${N}/toggle`, 'maomao', 'Suplemento', 'act'),
  rule('PUT', 'maomao/day/state', 'maomao', 'Como está o dia', 'act'),
  rule('POST', 'maomao/weight', 'maomao', 'Peso para a consulta', 'new', { wrap: 'weight' }),
  rule('DELETE', `maomao/weight/${N}`, 'maomao', 'Peso apagado', 'act'),
  rule('PATCH', `maomao/freezer/${N}`, 'maomao', 'Freezer', 'act'),
  rule('PATCH', `maomao/recipes/${N}`, 'maomao', 'Receita mudada', 'edit', { has: ['title', 'ingredients'] }),
  rule('POST', `maomao/experiments/${N}/log`, 'maomao', 'Experimento anotado', 'act'),

  // Nami
  rule('POST', 'finances/transactions', 'nami', 'Lançamento', 'new'),
  rule('PATCH', `finances/transactions/${U}`, 'nami', 'Lançamento mudado', 'edit'),
  rule('DELETE', `finances/transactions/${U}`, 'nami', 'Lançamento apagado', 'gone'),
  rule('POST', 'finances/inbox/(?:accept|ignore|restore)', 'nami', 'Compra conferida', 'act'),
  rule('POST', `finances/shopping-lists/${U}/items`, 'nami', 'Item da lista de compras', 'act'),
  rule('PATCH', `finances/shopping-items/${U}`, 'nami', 'Item da lista de compras', 'edit'),
  rule('DELETE', `finances/shopping-items/${U}`, 'nami', 'Item tirado da lista', 'gone'),
  rule('PATCH', `finances/(?:subscriptions|accounts|cards|loans|personal-loans|installments)/${U}`, 'nami', 'Cadastro mudado', 'edit'),

  // Kurisu
  rule('POST', 'kurisu/notes', 'kurisu', 'Nota', 'new', { wrap: 'note' }),
  rule('PATCH', `kurisu/notes/${U}`, 'kurisu', 'Texto de uma nota', 'edit', { wrap: 'note' }),
  rule('DELETE', `kurisu/notes/${U}`, 'kurisu', 'Nota na lixeira', 'gone'),
  rule('POST', `kurisu/notes/${U}/restore`, 'kurisu', 'Nota restaurada', 'act', { wrap: 'note' }),

  // Frieren
  rule('POST', `books/${U}/log`, 'frieren', 'Leitura', 'new'),
  rule('PATCH', `books/${U}/(?:status|like|metadata)`, 'frieren', 'Livro mudado', 'edit'),
  rule('POST', `books/${U}/finish`, 'frieren', 'Livro terminado', 'act'),
  rule('PATCH', `books/${U}/logs/${U}`, 'frieren', 'Leitura corrigida', 'act'),
  rule('DELETE', `books/${U}/logs/${U}`, 'frieren', 'Leitura apagada', 'act'),
  rule('POST', `books/${U}/undo`, 'frieren', 'Mudança desfeita', 'act'),
  rule('POST', `books/${U}/bullets`, 'frieren', 'Marcação do livro', 'new', { wrap: 'bullet' }),
  rule('PATCH', `books/bullets/${U}`, 'frieren', 'Marcação mudada', 'edit', { wrap: 'bullet' }),
  rule('DELETE', `books/bullets/${U}`, 'frieren', 'Marcação apagada', 'gone'),

  // Akane
  rule('POST', `movies/${U}/watch`, 'akane', 'Sessão de filme', 'new'),
  rule('PATCH', `movies/${U}/(?:status|like|notes|rating)`, 'akane', 'Filme mudado', 'edit'),
  rule('PATCH', `movies/diary/${U}`, 'akane', 'Sessão corrigida', 'edit'),
  rule('DELETE', `movies/diary/${U}`, 'akane', 'Sessão apagada', 'gone'),
  rule('POST', `movies/diary/${U}/(?:restore|undo|undo-edit)`, 'akane', 'Sessão desfeita', 'act'),
  rule('POST', `movies/${U}/(?:undo|restore)`, 'akane', 'Mudança desfeita', 'act'),

  // Marin
  rule('POST', `animes/${U}/log`, 'marin', 'Episódio de anime', 'new'),
  rule('PATCH', `animes/${U}/(?:status|score|like|notes)`, 'marin', 'Anime mudado', 'edit'),
  rule('DELETE', `animes/logs/${U}`, 'marin', 'Episódio desfeito', 'gone'),
  rule('POST', `animes/${U}/undo`, 'marin', 'Mudança desfeita', 'act'),
  rule('POST', 'animes/logs/restore', 'marin', 'Episódio de volta', 'act'),

  // Mai
  rule('POST', `series/${U}/log`, 'mai', 'Episódio de série', 'new'),
  rule('PATCH', `series/logs/${U}`, 'mai', 'Sessão corrigida', 'edit'),
  rule('DELETE', `series/logs/${U}`, 'mai', 'Sessão apagada', 'gone'),
  rule('PATCH', `series/${U}/(?:status|rating|notes)`, 'mai', 'Série mudada', 'edit'),
  rule('PATCH', `series/${U}/(?:episodes/\\d+/\\d+|seasons/\\d+/watched)`, 'mai', 'Episódio visto', 'act'),

  // Futaba
  rule('POST', 'games/logs', 'futaba', 'Sessão de jogo', 'new'),
  rule('PATCH', `games/logs/${U}`, 'futaba', 'Sessão corrigida', 'edit'),
  rule('DELETE', `games/logs/${U}`, 'futaba', 'Sessão apagada', 'gone'),
  rule('PATCH', `games/${U}`, 'futaba', 'Jogo mudado', 'edit'),
  rule('POST', `games/${U}/undo`, 'futaba', 'Mudança desfeita', 'act'),

  // Komi
  rule('POST', 'people/', 'komi', 'Pessoa', 'new'),
  rule('PATCH', `people/${U}`, 'komi', 'Pessoa mudada', 'edit', { has: ['name'] }),
  rule('POST', `people/${U}/interactions`, 'komi', 'Conversa com alguém', 'new'),
  rule('PATCH', `people/interactions/${N}`, 'komi', 'Conversa corrigida', 'edit', { has: ['happened_at'] }),
  rule('DELETE', `people/interactions/${N}`, 'komi', 'Conversa apagada', 'gone', { has: ['happened_at'] }),
  rule('POST', `people/${U}/notes`, 'komi', 'Anotação sobre alguém', 'new'),
  rule('PATCH', `people/notes/${N}`, 'komi', 'Anotação mudada', 'edit', { has: ['text'] }),
  rule('DELETE', `people/notes/${N}`, 'komi', 'Anotação apagada', 'gone', { has: ['text'] }),
  rule('POST', `people/${U}/dates`, 'komi', 'Data importante', 'new'),

  // Yato
  rule('POST', `travel/trips/${U}/itinerary`, 'yato', 'Lugar no roteiro', 'new', { wrap: 'item' }),
  rule('PATCH', `travel/itinerary/${U}`, 'yato', 'Lugar mudado', 'edit', { wrap: 'item' }),
  rule('DELETE', `travel/itinerary/${U}`, 'yato', 'Lugar tirado', 'gone'),
  rule('POST', `travel/trips/${U}/checklist`, 'yato', 'Item da mala', 'new'),
  rule('PATCH', `travel/checklist/${U}`, 'yato', 'Item da mala', 'edit'),
  rule('DELETE', `travel/checklist/${U}`, 'yato', 'Item da mala tirado', 'gone'),
  rule('POST', `travel/trips/${U}/expenses`, 'yato', 'Gasto da viagem', 'new'),

  // Avisos e entrada
  rule('PATCH', `notifications/${N}`, 'avisos', 'Aviso', 'act'),
  rule('POST', 'notifications/bulk', 'avisos', 'Avisos', 'act'),
  rule('POST', 'inbox(?:/.*)?', 'kaguya', 'Guardado para depois', 'act'),
  rule('PATCH', 'inbox/.*', 'kaguya', 'Guardado para depois', 'act'),
]

/** Áreas de quem não tem regra própria: rota do servidor → agente. */
const AREAS: [string, Area][] = [
  ['/api/tasks', 'kaguya'], ['/api/journal', 'violet'], ['/api/maomao', 'maomao'], ['/api/finances', 'nami'], ['/api/kurisu', 'kurisu'], ['/api/books', 'frieren'],
  ['/api/movies', 'akane'], ['/api/animes', 'marin'], ['/api/series', 'mai'], ['/api/games', 'futaba'], ['/api/people', 'komi'], ['/api/travel', 'yato'], ['/api/notifications', 'avisos'],
]
/** De qual agente é um endereço. */
export const agentOf = (path: string): Area => AREAS.find(([p]) => path.startsWith(p))?.[1] ?? 'makima'

export const ruleFor = (method: string, path: string): Rule | undefined => {
  const route = path.split('?')[0]
  return RULES.find((r) => r.method === method && r.route.test(route))
}

/** O número do item no endereço (o último, em rotas como `/books/1/logs/2`). */
export function targetOf(r: Rule, path: string): string | null {
  const found = r.route.exec(path.split('?')[0])?.slice(1).filter(Boolean) ?? []
  return found.length ? decodeURIComponent(found[found.length - 1]!) : null
}

// ── Números provisórios ──────────────────────────────────────────────────────

let last = 0
/** Número negativo e único. Negativo porque o servidor só usa positivos: nunca se confunde com um item de verdade. */
export function newTmp(now = Date.now()): number {
  last = Math.max(last + 1, now * 10)
  return -last
}
/** Acha números provisórios dentro de um pedido. */
export const tmpsIn = (value: unknown): number[] => [...new Set((JSON.stringify(value) ?? '').match(/-\d{14}(?!\d)/g) ?? [])].map(Number)

/** Página do diário que ainda não existe no servidor: o número é o dia, negativo. */
export const pageTmp = (date: string): number => -Number(date.replaceAll('-', ''))
export const pageDate = (id: unknown): string | null => {
  const s = typeof id === 'number' && id < 0 ? String(-id) : ''
  return /^\d{8}$/.test(s) ? `${s.slice(0, 4)}-${s.slice(4, 6)}-${s.slice(6)}` : null
}

// ── Como a gravação aparece ──────────────────────────────────────────────────

const isRow = (v: unknown): v is Row => typeof v === 'object' && v !== null && !Array.isArray(v)
const PENDING = '_pending'
/** O item espera a internet? As listas usam para mostrar a marca. */
export const isPending = (item: unknown): boolean => isRow(item) && item[PENDING] === true

/** Percorre a resposta trocando ou tirando itens. `see` devolve o novo item, `null` para tirar, ou `undefined` para deixar. */
export function walk(value: unknown, see: (row: Row) => Row | null | undefined): unknown {
  if (Array.isArray(value)) return value.map((v) => walk(v, see)).filter((v) => v !== undefined)
  if (!isRow(value)) return value
  const seen = see(value)
  if (seen === null) return undefined
  const row = seen ?? value
  return Object.fromEntries(Object.entries(row).map(([k, v]) => [k, isRow(v) || Array.isArray(v) ? walk(v, see) ?? null : v]))
}

/** Só os campos que o item já tem: o pedido pode levar coisas que não são do item. */
const merge = (row: Row, body: Row): Row => ({ ...row, ...Object.fromEntries(Object.entries(body).filter(([k]) => k in row)), [PENDING]: true })

const TASK_BLANK = { column_id: null, parent_id: null, description: null, type: 'task', priority: 0, due_date: null, due_time: null, position: 0, completed_at: null, my_day_date: null, start_at: null, end_at: null, duration_min: null, tags: [], subtasks: [], assignees: [] }

/** Mostra um pedido guardado numa resposta guardada. Devolve a resposta nova; a original não muda. */
export function applyWrite(path: string, data: unknown, req: Pick<QueuedRequest, 'method' | 'path' | 'body' | 'createdAt' | 'tmp'>): unknown {
  const r = ruleFor(req.method, req.path)
  if (!r) return data
  const body = isRow(req.body) ? req.body : {}
  const id = targetOf(r, req.path)
  const match = (row: Row) => String(row.id) === id && (r.has ?? []).every((k) => k in row)

  if (r.kind === 'gone') return walk(data, (row) => (match(row) ? null : undefined)) ?? data
  if (r.kind === 'edit') return walk(data, (row) => (match(row) ? merge(row, body) : undefined))
  const created: Row = { ...body, id: req.tmp, created_at: req.createdAt, [PENDING]: true }

  if (r.label === 'Tarefa concluída' || (/\/bulk$/.test(req.path) && body.action === 'complete')) {
    const ids = new Set(id ? [id] : (Array.isArray(body.task_ids) ? body.task_ids : []).map(String))
    // Onde as concluídas também aparecem, a tarefa fica, riscada. Nas listas de abertas, ela sai.
    const keeps = /include_completed=true|\/tasks\/\d+$/.test(path)
    return walk(data, (row) => {
      if (ids.has(String(row.id)) && 'due_date' in row) return keeps ? { ...row, completed_at: req.createdAt, [PENDING]: true } : null
      // No Hoje e nos widgets o item traz o número da tarefa em `task`.
      return typeof row.task === 'number' && ids.has(String(row.task)) ? null : undefined
    }) ?? data
  }
  if (/^\/api\/tasks$/.test(req.path)) {
    const list = new RegExp(`[?&]project_id=${body.project_id}(&|$)`).test(path) || /\/tasks\/views\/all$/.test(path)
      || (!body.project_id && /\/tasks\/(views\/inbox|inbox\/queue)$/.test(path))
    return list && Array.isArray(data) ? [...data, { ...TASK_BLANK, ...created }] : data
  }
  if (/\/habits\/-?\d+\/checkin$/.test(req.path)) {
    return walk(data, (row) => (match(row) && 'done_today' in row ? { ...row, done_today: req.method === 'POST', [PENDING]: true } : undefined))
  }
  if (req.path === '/api/journal/bullets') {
    return walk(data, (row) => {
      const page = isRow(row.page) ? row.page : null
      if (!page || !Array.isArray(row.bullets)) return undefined
      if (body.date ? page.date !== body.date : (page.id ?? pageTmp(String(page.date))) !== body.page_id) return undefined
      const at = body.position ?? Math.max(-1, ...row.bullets.map((b) => Number((b as Row).position))) + 1
      const others = row.bullets.filter((b) => (b as Row).position !== at)
      const old = row.bullets.find((b) => (b as Row).position === at) as Row | undefined
      const text = String(body.content ?? '')
      const next = text.trim() ? [...others, { kind: 'bullet', favorite: false, page_id: page.id, ...created, ...(old ? { ...old, ...body, [PENDING]: true } : {}), position: at }] : others
      return { ...row, bullets: next.sort((a, b) => Number((a as Row).position) - Number((b as Row).position)) }
    })
  }
  if (req.path === '/api/finances/transactions' && isRow(data) && Array.isArray(data.transactions) && /\/transactions(\?|$)/.test(path)) {
    return { ...data, transactions: [{ categoria: null, notes: null, people: [], data: req.createdAt.slice(0, 10), ...created }, ...data.transactions] }
  }
  // O dia da Maomao: uma resposta só reúne refeições, água, sintomas e suplementos.
  if (req.path.startsWith('/api/maomao/')) return walk(data, (row) => (Array.isArray(row.meals) && row.day === (body.day ?? body.date) ? maomaoDay(row, req.path, body, created, id) : undefined))
  // Cartas, não ditos e registros: a lista do dia e a lista geral.
  const list = ({ 'Não dito': /\/journal\/unsaid(\/all)?(\?|$)/, Carta: /\/journal\/letters(\/all)?(\?|$)/, 'Registro emocional': /\/journal\/emotion-logs(\/all)?(\?|$)/ } as Record<string, RegExp>)[r.label]
  if (r.kind === 'new' && list?.test(path) && Array.isArray(data)) {
    const wanted = new URLSearchParams(path.split('?')[1]).get('page_id')
    return wanted && wanted !== String(body.page_id) ? data : [{ ...created, date: pageDate(body.page_id) ?? req.createdAt.slice(0, 10) }, ...data]
  }
  return data
}

function maomaoDay(day: Row, path: string, body: Row, created: Row, id: string | null): Row | undefined {
  if (path.endsWith('/meals')) return { ...day, meals: [...(day.meals as Row[]).filter((m) => !(m.status === 'planejado' && m.block === body.block)), { portion_eaten: null, photo_id: null, emotion_chips: [], digestive_feedback: null, notes: '', eaten_at: created.created_at, status: 'consumido', title: '', ...created }] }
  if (path.endsWith('/symptoms') && Array.isArray(day.symptoms)) return { ...day, symptoms: [...day.symptoms, { notes: '', ...created }] }
  if (path.endsWith('/hydration') && isRow(day.hydration)) {
    // Garrafa cadastrada: o volume dela só o servidor sabe somar. Aqui conta o que a pessoa informou.
    const ml = Number(body.volume_ml ?? 0) * Number(body.quantity ?? 1)
    return { ...day, hydration: { ...day.hydration, total_ml: Number(day.hydration.total_ml ?? 0) + ml, logs: [...((day.hydration.logs as Row[]) ?? []), { volume_ml: ml, bottle_id: null, quantity: 1, ...created }] } }
  }
  if (path.endsWith('/toggle') && Array.isArray(day.supplements)) return { ...day, supplements: day.supplements.map((s) => (isRow(s) && String(s.id) === id ? { ...s, taken: !s.taken, [PENDING]: true } : s)) }
  if (path.endsWith('/day/state') && isRow(day.daily_state)) return { ...day, daily_state: merge(day.daily_state, body) }
  return undefined
}

/**
 * Resumo que usa o número do item, mas com outro significado nos campos: a última sessão do Início da Marin (`log_id`,
 * as notas são da sessão) e as contas a pagar do plano da Nami (`due`, a situação é a do mês). Não serve de "antes".
 */
const isDigest = (row: Row) => 'log_id' in row || 'due' in row

/** Acha, numa resposta que a tela mostrou, o item que o pedido vai mudar. */
export function findRow(r: Rule, path: string, body: unknown, data: unknown): Row | null {
  const id = targetOf(r, path)
  const b = isRow(body) ? body : {}
  // Momento do diário: o que identifica é a posição no dia. O estado do dia da Maomao: a data.
  const is = path === '/api/journal/bullets' ? (row: Row) => 'favorite' in row && row.page_id === b.page_id && row.position === b.position
    : path === '/api/maomao/day/state' ? (row: Row) => 'gut_state' in row && 'sleep_quality' in row
      : (row: Row) => id !== null && String(row.id) === id && !isDigest(row) && (r.has ?? []).every((k) => k in row)
  let found: Row | null = null
  walk(data, (row) => { if (!found && is(row)) found = row; return undefined })
  return found
}

/** Valor de antes de cada campo que muda. É com isto que o servidor percebe um conflito. */
export function baseOf(r: Rule, path: string, body: unknown, row: Row | null): Row | null {
  // Momento novo numa posição livre: o servidor precisa saber que ali não havia nada, para não escrever por cima.
  if (path === '/api/journal/bullets') return isRow(body) && body.position !== undefined ? { content: row?.content ?? null } : null
  if (!row || !isRow(body) || (r.kind !== 'edit' && path !== '/api/maomao/day/state')) return null
  const fields = Object.fromEntries(Object.keys(body).filter((k) => k in row && k !== 'id').map((k) => [k, row[k] ?? null]))
  return Object.keys(fields).length ? fields : null
}

/** A resposta que a tela recebe quando a gravação ficou guardada. Traz o número provisório onde cada tela procura. */
export function madeUp(r: Rule, path: string, body: unknown, tmp: number, before: Row | null = null): Row {
  const id = r.kind === 'new' ? tmp : targetOf(r, path)
  const item = { ...before, ...(isRow(body) ? body : {}), id: typeof before?.id === 'number' ? before.id : id, [PENDING]: true }
  const undo = { tmp }
  return {
    ...item, status: 'ok', queued: true, item,
    log_id: tmp, diary_id: tmp, nami_transaction_id: tmp, undo_token: String(tmp), undo_ids: [tmp], undo, previous: undo, updated_at: null, affected: 1,
    ...(r.wrap ? { [r.wrap]: item } : {}),
  }
}
