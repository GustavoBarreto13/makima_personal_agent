import { api } from '../../lib/api'
import { createCaptureParser, type CaptureResult } from '../../design/core/capture'
export const base = '/api/games'
export const get = <T>(path: string) => api.get<T>(base + path)
export const post = <T = unknown>(path: string, body: unknown = {}) => api.post<T>(base + path, body)
export const patch = (path: string, body: unknown) => api.patch(base + path, body)
export const remove = (path: string) => api.del(base + path)
export const statuses = {
  jogando: 'Jogando',
  continuo: 'Contínuo',
  backlog: 'Backlog',
  zerado: 'Zerado',
  pausado: 'Pausado',
  abandonado: 'Abandonado',
  wishlist: 'Lista de desejos',
  biblioteca: 'Biblioteca',
}
export const platforms = {
  pc: 'PC',
  steam: 'Steam',
  xbox: 'Xbox',
  pc_gamepass: 'PC Game Pass',
  ambos: 'PC e console',
  outro: 'Outra',
}
export const milestones = {
  started: 'Comecei',
  beaten: 'Zerei',
  '100_percent': '100% / 1000G',
  abandoned: 'Abandonei',
}
export type Game = {
  id: string
  title: string
  status: keyof typeof statuses
  platform_played: keyof typeof platforms
  via_gamepass: boolean
  release_date?: string
  release_year?: number
  date_started?: string
  date_finished?: string
  cover_url?: string
  backdrop_url?: string
  total_minutes: number
  manual_minutes: number
  price_paid?: number
  cost_per_hour?: number
  rating?: number
  liked: boolean
  completed_100: boolean
  tags?: string[]
  genres?: string[]
  developers?: string[]
  overview?: string
  review?: string
  notes?: string
  abandon_reason?: string
  current_cycle: number
  hltb_main_hours?: number
  hltb_extra_hours?: number
  hltb_completionist_hours?: number
  achievements_total: number
  achievements_unlocked: number
  days_until?: number
}
export type Log = {
  id: string
  game_id: string
  game_title: string
  duration_minutes: number
  platform: Game['platform_played']
  milestone?: keyof typeof milestones
  played_date: string
  cycle: number
  notes?: string
  rating?: number
  people?: { id: string; name: string }[]
}
export type List = { id: string; name: string; description?: string; ranked: boolean }
export type Detail = {
  game: Game
  play_logs: Log[]
  game_runs: { cycle: number; label: string; build_notes: string }[]
  vault_items: { id: string; title: string; url: string }[]
  recommenders?: { id: string; name: string }[]
}
export type Search = { title: string; igdb_id: number; release_year?: number; cover_url?: string; local_id?: string }
/** O que o servidor anotou de uma gravação: onde e como desfazê-la (ver `agents/futaba/undo.py`). Gravação guardada sem
 *  internet traz só `tmp`, o número provisório dela na fila do aparelho. */
export type UndoStep = { path: string; changes?: unknown; mark?: string | null; tmp?: number }
/** Resposta de uma gravação. `queued`: ainda está na fila do aparelho, esperando internet. */
type Saved = { queued?: boolean; undo?: UndoStep } | null | undefined
/**
 * Junta os passos de Desfazer das respostas de uma gravação (uma resposta, ou uma lista quando o formulário grava duas
 * coisas). Se todas esperam internet, a fila reconhece o `tmp` e cancela o envio (offline/hold.ts). Se só uma parte
 * espera, devolve nenhum: não há como desfazer as duas juntas.
 */
export function undoSteps(result: unknown): UndoStep[] {
  const all = [result].flat() as Saved[]
  const steps = all.flatMap((r) => (r?.undo ? [r.undo] : []))
  const waiting = all.filter((r) => r?.queued).length
  if (!waiting) return steps
  // "fila" ocupa o lugar do id: o pedido não sai do aparelho, só diz à fila o que cancelar.
  return waiting === all.length ? steps.map(({ tmp }) => ({ path: '/fila/undo', tmp })) : []
}
/** Manda desfazer: o servidor devolve todos os passos de uma vez, ou nenhum se algo mudou depois. */
export const sendUndo = (steps: UndoStep[]) => post(steps[0]!.path, { steps })
/** Faz gravações em sequência. Se uma falhar, desfaz as anteriores: o formulário nunca fica salvo pela metade. */
export async function inOrder(...writes: (() => Promise<unknown>)[]): Promise<unknown[]> {
  const saved: unknown[] = []
  try {
    for (const write of writes) saved.push(await write())
    return saved
  } catch (e) {
    const steps = undoSteps(saved)
    if (steps.length) await sendUndo(steps).catch(() => undefined) // o erro que importa mostrar é o da gravação
    throw e
  }
}
/**
 * Grava e avisa. O Desfazer do aviso vem sozinho, da resposta do servidor; `undo` serve só para as gravações que têm um
 * endereço próprio de restaurar.
 */
export type Request = (
  operation: () => Promise<unknown>,
  message?: string,
  after?: () => void,
  undo?: () => Promise<unknown>,
) => void
export type Draft = Omit<Partial<Log>, 'people'> & {
  /** Veio do formulário de sessão: depois de adicionar o jogo, volta para ele. */
  back?: 'log'
  /** Pessoas já vinculadas na Komi (ao editar uma sessão). */
  known?: { id: string; name: string }[]
  title?: string
  tags?: string[]
  price?: number
  status?: Game['status']
  people?: string[]
}
export const today = () => new Intl.DateTimeFormat('sv-SE', { timeZone: 'America/Sao_Paulo' }).format(new Date())
export const dateLabel = (value: string) => value.split('-').reverse().join('/')
export const duration = (n: number) =>
  n >= 60 ? Math.floor(n / 60) + 'h' + (n % 60 ? ' ' + (n % 60) + 'min' : '') : (n || 0) + 'min'
export const parse = (text: string) =>
  createCaptureParser({
    rules: ['duration', 'rating', 'amount', 'person', 'tag', 'place', 'date'],
    dateDirection: 'past',
    hoursAsDuration: true,
    today: today(),
  })(text)
export function draftFrom({ fields: f }: CaptureResult): Draft {
  const platform = f.place?.toLowerCase()
  const match = f.title.match(/(?:^|\s)(zerado|100%|abandonado|pausado|backlog|wishlist|jogando)(?=\s|$)/i)
  const mark = match?.[1].toLowerCase()
  return {
    title: f.title.replace(match?.[0] || '', '').trim(),
    duration_minutes: f.duration ?? undefined,
    played_date: f.dueDate ?? today(),
    platform:
      platform === 'gamepass'
        ? 'pc_gamepass'
        : platform && Object.prototype.hasOwnProperty.call(platforms, platform)
          ? (platform as Game['platform_played'])
          : undefined,
    rating: f.rating ?? undefined,
    people: f.people,
    tags: f.tags,
    price: f.amount ?? undefined,
    milestone:
      mark === 'zerado'
        ? 'beaten'
        : mark === '100%'
          ? '100_percent'
          : mark === 'abandonado'
            ? 'abandoned'
            : mark === 'jogando'
              ? 'started'
              : undefined,
    status: mark === 'backlog' || mark === 'wishlist' || mark === 'pausado' ? mark : undefined,
  }
}
export const fits = (g: Game, range: string) => {
  const h = g.hltb_main_hours
  return !range || (!!h && (range === 'short' ? h < 10 : range === 'medium' ? h >= 10 && h <= 25 : h > 25))
}
export const options = (map: Record<string, string>) => Object.entries(map)
