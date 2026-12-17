// Dados FICTÍCIOS dos mockups de widget (nada vem do backend). Tudo é relativo a "hoje" no fuso local do
// navegador (partes locais, nunca toISOString): o widget real vai usar America/Sao_Paulo vindo da API.

import type { IconName } from '../../../design'

// Letras iniciais dos dias da semana (domingo a sábado).
export const DOW_LETTER = ['D', 'S', 'T', 'Q', 'Q', 'S', 'S'] as const
// Abreviações dos dias da semana em português.
export const DOW_SHORT = ['dom', 'seg', 'ter', 'qua', 'qui', 'sex', 'sáb'] as const

// Estados visuais simulados pelos mockups de widget.
export type WidgetState = 'normal' | 'empty' | 'loading' | 'login' | 'stale'

/** "HH:MM" local de agora — o rodapé "atualizado às". */
export function nowHM(): string {
  const d = new Date()
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

// Formata um valor numérico em reais (BRL).
export const brl = (n: number) => n.toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' })

// ── Tarefas: uma lista mestra e QUALQUER fonte que o usuário escolher ─────────────────────────────────

// Tarefa fictícia usada nos mockups de widget da Kaguya.
export interface WTask {
  id: string
  title: string
  /** "09:00" ou null (o dia todo). */
  time: string | null
  /** 0 nenhuma · 1 baixa · 2 média · 3 alta — mesma escala da Kaguya. */
  prio: 0 | 1 | 2 | 3
  /** Dias até o vencimento (negativo = atrasada); null = sem data. */
  due: number | null
  project: string | null
  tags: string[]
  waiting?: boolean
  myDay?: boolean
}

// Lista mestra de tarefas fictícias para os widgets.
export const TASKS: WTask[] = [
  { id: 't1', title: 'Pagar o boleto da internet', time: null, prio: 3, due: -1, project: 'Casa', tags: ['contas'], myDay: true },
  { id: 't2', title: 'Responder o e-mail da Bia', time: null, prio: 2, due: -2, project: 'Cliente X', tags: [] },
  { id: 't3', title: 'Revisar a proposta do cliente', time: '09:00', prio: 2, due: 0, project: 'Cliente X', tags: [], myDay: true },
  { id: 't4', title: 'Estudar japonês — 20 min', time: '12:30', prio: 1, due: 0, project: 'Estudos', tags: ['estudo'], myDay: true },
  { id: 't5', title: 'Ligar para o dentista', time: '16:30', prio: 2, due: 0, project: 'Casa', tags: [], myDay: true },
  { id: 't6', title: 'Comprar o presente da Ana', time: null, prio: 0, due: 0, project: 'Casa', tags: [], myDay: true },
  { id: 't7', title: 'Planejar a semana', time: '20:00', prio: 1, due: 0, project: 'Estudos', tags: [], myDay: true },
  { id: 't8', title: 'Enviar o relatório mensal', time: '10:00', prio: 3, due: 1, project: 'Cliente X', tags: [] },
  { id: 't9', title: 'Revisar os flashcards', time: null, prio: 1, due: 1, project: 'Estudos', tags: ['estudo'] },
  { id: 't10', title: 'Renovar a CNH', time: null, prio: 2, due: 3, project: 'Casa', tags: ['contas'] },
  { id: 't11', title: 'Ideia: planilha de metas', time: null, prio: 0, due: null, project: null, tags: [] },
  { id: 't12', title: 'Ver passagem para Lisboa', time: null, prio: 0, due: null, project: null, tags: [] },
  { id: 't13', title: 'Trocar a lâmpada da sala', time: null, prio: 0, due: null, project: null, tags: [] },
  { id: 't14', title: 'Orçamento da reforma (aguardando)', time: null, prio: 1, due: 4, project: 'Casa', tags: [], waiting: true },
]

// Categorias de origem de tarefas disponíveis no seletor do widget.
export type SourceGroup = 'Visões' | 'Listas' | 'Filtros salvos' | 'Tags'

// Definição de uma fonte de tarefas filtrável no widget.
export interface WSource {
  id: string
  group: SourceGroup
  label: string
  icon: IconName
  /** Rota real que alimenta a fonte (para o plano do backend). */
  route: string
  match: (t: WTask) => boolean
}

/** Tudo que a Kaguya já sabe listar: visões, listas (projetos), filtros salvos e tags. */
export const SOURCES: WSource[] = [
  { id: 'myday', group: 'Visões', label: 'Meu Dia', icon: 'sunrise', route: 'GET /api/tasks/my-day', match: (t) => !!t.myDay },
  { id: 'today', group: 'Visões', label: 'Hoje + vencidas', icon: 'task', route: 'GET /api/tasks/filters/today-overdue', match: (t) => t.due !== null && t.due <= 0 },
  { id: 'next7', group: 'Visões', label: 'Próximos 7 dias', icon: 'days', route: 'GET /api/tasks/views/next7', match: (t) => t.due !== null && t.due >= 0 && t.due <= 7 },
  { id: 'inbox', group: 'Visões', label: 'Caixa de entrada', icon: 'inbox', route: 'GET /api/tasks/views/inbox', match: (t) => t.project === null },
  { id: 'p-casa', group: 'Listas', label: 'Casa', icon: 'folder', route: 'GET /api/tasks/projects/{id}/tasks', match: (t) => t.project === 'Casa' },
  { id: 'p-cliente', group: 'Listas', label: 'Cliente X', icon: 'work', route: 'GET /api/tasks/projects/{id}/tasks', match: (t) => t.project === 'Cliente X' },
  { id: 'p-estudos', group: 'Listas', label: 'Estudos', icon: 'folder', route: 'GET /api/tasks/projects/{id}/tasks', match: (t) => t.project === 'Estudos' },
  { id: 'f-alta', group: 'Filtros salvos', label: 'Prioridade alta', icon: 'flag', route: 'GET /api/tasks/filters/{id}/tasks', match: (t) => t.prio >= 2 },
  { id: 'f-wait', group: 'Filtros salvos', label: 'Aguardando', icon: 'waiting', route: 'GET /api/tasks/filters/{id}/tasks', match: (t) => !!t.waiting },
  { id: 'g-estudo', group: 'Tags', label: '#estudo', icon: 'tag', route: 'GET /api/tasks/by-tag', match: (t) => t.tags.includes('estudo') },
]

// Busca uma fonte pelo identificador, retornando a primeira como fallback.
export const sourceById = (id: string) => SOURCES.find((s) => s.id === id) ?? SOURCES[0]

/** Rótulo do vencimento: "Ontem", "seg", "Hoje", "Amanhã", "qui"… */
export function dueLabel(due: number | null): string | null {
  if (due === null) return null
  if (due === 0) return 'Hoje'
  if (due === 1) return 'Amanhã'
  if (due === -1) return 'Ontem'
  const d = new Date()
  return DOW_SHORT[new Date(d.getFullYear(), d.getMonth(), d.getDate() + due).getDay()]
}

/** Atrasadas primeiro, depois por data, hora e prioridade (a ordem padrão da Kaguya). */
export function tasksOf(source: WSource): WTask[] {
  return TASKS.filter(source.match).sort((a, b) => (a.due ?? 99) - (b.due ?? 99) || (a.time ?? '99').localeCompare(b.time ?? '99') || b.prio - a.prio)
}

// ── Agenda (tarefas + Calendar Hub + aniversários da Komi) ────────────────────────────────────────────

// Tipos de item exibidos no widget de agenda.
export type AgendaKind = 'event' | 'task' | 'birthday' | 'bill' | 'session'

// Rótulos legíveis para cada tipo de item da agenda.
export const KIND_LABEL: Record<AgendaKind, string> = { task: 'Tarefas', event: 'Eventos', birthday: 'Aniversários', bill: 'Finanças', session: 'Cinema' }

// Item fictício exibido na lista de agenda do widget.
export interface AgendaItem {
  id: string
  title: string
  kind: AgendaKind
  /** "09:00" ou null (o dia todo). */
  time: string | null
  /** Matiz (OKLCH) da fonte do Calendar Hub — mesmos valores de agents/kaguya/calendar_hub.py. */
  hue: number
  /** Quantos dias depois de hoje (0–6). */
  day: number
}

// Matizes OKLCH de referência de cada agente.
export const HUE = { kaguya: 250, nami: 52, frieren: 184, violet: 300, akane: 15, marin: 350, mai: 285, komi: 150 } as const

// Itens fictícios da agenda distribuídos nos próximos dias.
export const AGENDA: AgendaItem[] = [
  { id: 'a1', title: 'Revisar a proposta do cliente', kind: 'task', time: '09:00', hue: HUE.kaguya, day: 0 },
  { id: 'a2', title: 'Reunião de alinhamento', kind: 'event', time: '10:30', hue: HUE.kaguya, day: 0 },
  { id: 'a3', title: 'Aniversário da Bia', kind: 'birthday', time: null, hue: HUE.komi, day: 1 },
  { id: 'a4', title: 'Dentista', kind: 'event', time: '16:30', hue: HUE.kaguya, day: 1 },
  { id: 'a5', title: 'Fatura do cartão vence', kind: 'bill', time: null, hue: HUE.nami, day: 2 },
  { id: 'a6', title: 'Perfect Blue (sessão)', kind: 'session', time: '20:00', hue: HUE.akane, day: 3 },
  { id: 'a7', title: 'Jantar com a família', kind: 'event', time: '19:30', hue: HUE.kaguya, day: 4 },
  { id: 'a8', title: 'Aniversário do Pai', kind: 'birthday', time: null, hue: HUE.komi, day: 6 },
]

// Dia da agenda com deslocamento, dia da semana, número do dia e itens filtrados.
export interface AgendaDay {
  offset: number
  dow: number
  date: number
  items: AgendaItem[]
}

/** Os `count` dias a partir de hoje com os itens filtrados por tipo. Partes locais da data. */
export function agendaDays(count: number, kinds: ReadonlySet<AgendaKind>): AgendaDay[] {
  const base = new Date()
  return Array.from({ length: count }, (_, offset) => {
    const d = new Date(base.getFullYear(), base.getMonth(), base.getDate() + offset)
    return { offset, dow: d.getDay(), date: d.getDate(), items: AGENDA.filter((a) => a.day === offset && kinds.has(a.kind)) }
  })
}

// Nome do mês atual capitalizado em português.
export function monthLabel(): string {
  const m = new Date().toLocaleDateString('pt-BR', { month: 'long' })
  return m.charAt(0).toUpperCase() + m.slice(1)
}

// ── Hábitos ───────────────────────────────────────────────────────────────────────────────────────────

/** done = feito · miss = não feito · off = fora da agenda · pending = hoje, ainda aberto · future. */
export type CellState = 'done' | 'miss' | 'off' | 'pending' | 'future'

// Hábito fictício usado nos mockups de widget de hábitos.
export interface WHabit {
  id: string
  name: string
  icon: IconName
  /** Matiz da cor do hábito. No Android virá como cor ARGB do endpoint. */
  hue: number
  /** Domingo → sábado: d feito · m não feito · o fora da agenda. O dia de hoje é sempre aberto até marcar. */
  pattern: string
  /** `consistency` da Kaguya (0–100): score que perdoa falhas, não é sequência de dias. */
  consistency: number
  /** `recent_done` / `recent_total` (últimos 14 dias). */
  recentDone: number
  recentTotal: number
}

// Lista de hábitos fictícios para os widgets.
export const HABITS: WHabit[] = [
  { id: 'h1', name: 'Meditar', icon: 'sparkles', hue: 290, pattern: 'ddmddmp', consistency: 72, recentDone: 10, recentTotal: 14 },
  { id: 'h2', name: 'Dormir cedo', icon: 'moon', hue: 270, pattern: 'dddmddp', consistency: 64, recentDone: 9, recentTotal: 14 },
  { id: 'h3', name: 'Comer frutas', icon: 'food', hue: 150, pattern: 'ddmdddp', consistency: 81, recentDone: 12, recentTotal: 14 },
  { id: 'h4', name: 'Exercício', icon: 'workout', hue: 25, pattern: 'odododp', consistency: 58, recentDone: 6, recentTotal: 10 },
  { id: 'h5', name: 'Ler 20 min', icon: 'book', hue: 190, pattern: 'dddddmp', consistency: 78, recentDone: 11, recentTotal: 14 },
]

/** Estado de cada dia da semana (domingo → sábado) do hábito, dado o dia de hoje e o check-in feito agora. */
export function weekCells(h: WHabit, todayDow: number, checkedToday: boolean): CellState[] {
  return Array.from({ length: 7 }, (_, i) => {
    if (i > todayDow) return 'future'
    const c = h.pattern[i]
    if (i === todayDow) return checkedToday ? 'done' : 'pending'
    return c === 'd' ? 'done' : c === 'o' ? 'off' : 'miss'
  })
}

// ── Makima (chat geral, Hermes) ───────────────────────────────────────────────────────────────────────

// Exemplo de conversa e atalhos rápidos do widget da Makima.
export const CHAT = {
  you: 'gastei 42 no mercado',
  reply: 'Lancei R$ 42,00 em Supermercado (Nubank). Quer que eu finalize a lista de compras?',
  time: '09:12',
  chips: ['Anotar tarefa', 'Lancei gasto', 'Li 20 págs'],
}

// ── Frieren (leitura) ─────────────────────────────────────────────────────────────────────────────────

// Unidade de progresso de leitura suportada nos widgets da Frieren.
export type ReadUnit = 'pages' | 'chapters' | 'volumes'

// Livro ou mangá fictício em andamento para o widget de leitura.
export interface WBook {
  id: string
  title: string
  author: string
  unit: ReadUnit
  pos: number
  total: number
  hue: number
  /** Passos rápidos do widget, na unidade do livro. */
  steps: number[]
}

// Abreviações das unidades de leitura exibidas nos botões rápidos.
export const UNIT_ABBR: Record<ReadUnit, string> = { pages: 'pág.', chapters: 'cap.', volumes: 'vol.' }

// Livros fictícios exibidos no widget da Frieren.
export const BOOKS: WBook[] = [
  { id: 'b1', title: 'Duna', author: 'Frank Herbert', unit: 'pages', pos: 212, total: 680, hue: 70, steps: [10, 25] },
  { id: 'b2', title: 'Vagabond', author: 'Takehiko Inoue', unit: 'chapters', pos: 87, total: 327, hue: 25, steps: [1, 5] },
  { id: 'b3', title: 'Sapiens', author: 'Yuval Noah Harari', unit: 'chapters', pos: 7, total: 20, hue: 150, steps: [1] },
]

// Resumo fictício de sequência e meta diária de leitura.
export const READING = { streak: 12, todayPages: 18, goalPages: 30 }

// ── Sugestões de outros agentes ───────────────────────────────────────────────────────────────────────

// Dados fictícios da sessão de foco ativa e meta diária.
export const FOCUS = { task: 'Revisar a proposta do cliente', minutes: 25, todayMin: 100, sessions: 4, goalMin: 120 }

// Dados fictícios de saldo livre e próximas contas da Nami.
export const PLAN = {
  livre: 1248.5,
  perDay: 83.2,
  days: 15,
  bills: [
    { name: 'Internet', value: 119.9, due: 'qui' },
    { name: 'Cartão Nubank', value: 1840, due: 'dia 10' },
  ],
}

// Episódios fictícios em andamento para o widget de animes/séries.
export const WATCH = [
  { id: 'w1', title: 'Frieren', where: 'Ep. 12 de 28', next: 'próximo sex 12:00', hue: HUE.marin, pos: 12, total: 28 },
  { id: 'w2', title: 'Severance', where: 'T2 · Ep. 5 de 10', next: 'próximo sex', hue: HUE.mai, pos: 5, total: 10 },
]

// Padrão semanal e sugestão fictícia para o widget do diário (Violet).
export const DIARY = {
  /** Últimos 7 dias escritos (domingo → sábado), como a força da escrita da Violet. */
  pattern: 'dmddmdp',
  counsel: 'Você escreveu mais à noite esta semana. Que tal registrar uma coisa boa do dia?',
}

// Aniversário próximo e contatos pendentes para o widget da Komi.
export const PEOPLE = {
  birthday: { name: 'Bia', inDays: 1, turns: 30 },
  hello: [
    { name: 'Caio', days: 32 },
    { name: 'Marina', days: 21 },
    { name: 'Tio Zé', days: 45 },
  ],
}

// ── Cinema (Akane): filme de hoje, sorteado da watchlist ──────────────────────────────────────────────────

// Filme fictício da watchlist usado no widget da Akane.
export interface WMovie { id: string; title: string; year: number; runtime: number; genre: string; hue: number }

/** Filmes com status 'watchlist' (GET /api/movies/watchlist). Dado fictício. */
export const WATCHLIST: WMovie[] = [
  { id: 'm1', title: 'Paddington 2', year: 2017, runtime: 103, genre: 'Comédia', hue: 25 },
  { id: 'm2', title: 'Perfect Days', year: 2023, runtime: 124, genre: 'Drama', hue: 150 },
  { id: 'm3', title: 'A Viagem de Chihiro', year: 2001, runtime: 125, genre: 'Animação', hue: 200 },
  { id: 'm4', title: 'Aftersun', year: 2022, runtime: 102, genre: 'Drama', hue: 52 },
  { id: 'm5', title: 'Ladrões de Bicicleta', year: 1948, runtime: 89, genre: 'Drama', hue: 285 },
  { id: 'm6', title: 'Mad Max: Estrada da Fúria', year: 2015, runtime: 120, genre: 'Ação', hue: 40 },
  { id: 'm7', title: 'Past Lives', year: 2023, runtime: 106, genre: 'Romance', hue: 350 },
]

/** "AAAA-MM-DD" pelas partes locais (UTC-3), nunca toISOString. */
export function localDayKey(d = new Date()): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

/**
 * O filme do dia: fixo para a data (o widget não troca a cada atualização) e sempre o mesmo em todos os aparelhos.
 * `skips` é quantas vezes o usuário tocou em "Outro" hoje; cada toque anda para o próximo da ordem embaralhada do dia.
 * A ordem é um embaralhamento determinístico pela data, então "Outro" nunca repete um filme antes de passar por todos.
 */
export function pickMovie(list: readonly WMovie[], dayKey: string, skips = 0): WMovie | undefined {
  if (list.length === 0) return undefined
  let seed = 0
  for (const c of dayKey) seed = (seed * 31 + c.charCodeAt(0)) >>> 0
  const order = list.map((m, i) => ({ m, k: ((seed ^ (i * 2654435761)) >>> 0) % 100003 })).sort((a, b) => a.k - b.k)
  return order[skips % order.length].m
}
