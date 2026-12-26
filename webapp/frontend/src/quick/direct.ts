// Ações diretas do Registrar em outros agentes (spec 093): diário, foco, leitura, jogo e filme para assistir.
//
// Elas não passam pelo histórico de registros rápidos. Cada uma avisa o que gravou e oferece o Desfazer. O texto do
// diário nunca aparece no aviso.

import { toast } from '../design/headless/toast'
import { todayISO } from '../design/core/format'
import { api } from '../lib/api'
import { cancelOfflineWrite, writeOrQueue } from '../lib/offlineWrites'
import { akaneApi } from '../pages/akane/akaneApi'
import { kaguyaApi } from '../pages/kaguya/api'
import { announce, friendly, newId } from './actions'
import type { Choice, Preview } from './types'

type Args = Record<string, unknown>
type Answer = Record<string, unknown>
interface Write { path: string; body: (a: Args) => unknown; done: string; undo: (r: Answer) => string }

/** Ações que são um envio só. `undo` monta o endereço que apaga o que foi criado. */
const WRITES: Record<string, Write> = {
  diary: {
    path: '/api/journal/bullets', body: (a) => ({ date: todayISO(), content: a.content }), done: 'Guardado no diário',
    undo: (r) => `/api/journal/bullets/${(r.bullet as { id: number }).id}`,
  },
  reading: { path: '/api/books/{id}/log', body: (a) => ({ current_page: a.current_page }), done: 'Leitura registrada', undo: (r) => `/api/books/{id}/logs/${r.log_id}` },
  play: {
    path: '/api/games/logs', body: (a) => ({ game_id: a.game_id, duration_minutes: a.duration_minutes }), done: 'Sessão de jogo registrada',
    undo: (r) => `/api/games/logs/${(r.log as { id: string }).id}`,
  },
  'add-movie': { path: '/api/movies', body: (a) => ({ tmdb_id: a.tmdb_id, status: 'watchlist' }), done: 'Filme na lista para assistir', undo: (r) => `/api/movies/${r.id}` },
}

/** Desfaz e avisa. Se falhar, o aviso traz o botão de novo. */
async function revert(run: () => Promise<unknown>, again: () => void): Promise<void> {
  try {
    await run()
    announce()
    toast('Desfeito', { undo: again })
  } catch (e) {
    toast(friendly(e, 'Não deu para desfazer agora.'), { tone: 'error', undo: () => void revert(run, again) })
  }
}

/**
 * Executa uma ação direta. Lança se o servidor recusar: quem chama mantém o texto na tela.
 *
 * @param key - Id do envio. Tentar de novo com o mesmo id não grava duas vezes.
 */
export async function runDirect(choice: Choice, key: string): Promise<void> {
  const args = choice.args ?? {}
  // Refazer é um registro novo: o id antigo já foi usado.
  const again = () => void runDirect(choice, newId()).catch((e) => toast(friendly(e, 'Não deu para refazer agora.'), { tone: 'error' }))
  if (choice.do === 'focus') {
    // Foco não espera internet: começar depois, sozinho, seria pior do que avisar agora.
    const session = await kaguyaApi.focus.start({ focus_min: Number(args.focus_min), break_min: 5, remember: false })
    announce()
    toast(`Foco de ${session.duration_planned_min} min começou`, { tone: 'success', undo: () => void revert(() => kaguyaApi.focus.discard(session.id), again) })
    return
  }
  const write = WRITES[choice.do ?? '']
  if (!write) throw new Error(`Ação desconhecida: ${choice.do}`)
  const at = (path: string) => path.replace('{id}', encodeURIComponent(String(args.id)))
  const r = await writeOrQueue<Answer>('POST', at(write.path), write.body(args), key, true)
  announce()
  if (!r.queued) {
    toast(write.done, { tone: 'success', undo: () => void revert(() => api.del(at(write.undo(r.data))), again) })
    return
  }
  toast('Sem internet. Salvo no aparelho, envio quando voltar.', {
    undo: () => void cancelOfflineWrite(key).then((ok) => toast(ok ? 'Cancelado' : 'Já foi enviado. Para tirar, abra o agente.', ok ? { undo: again } : {})),
  })
}

/** Procura um filme e devolve até três opções. O que já está no catálogo abre a página dele. */
export async function findMovie(title: string): Promise<Choice[]> {
  const { results } = await akaneApi.tmdbSearch(title)
  return results.slice(0, 3).map((m) => {
    const label = m.year ? `${m.title} (${m.year})` : m.title
    return m.local_id
      ? { kind: 'open', label: `${label} · já está na Akane`, href: `/akane/filme/${m.local_id}` }
      : { kind: 'do', do: 'add-movie', label, args: { tmdb_id: m.tmdb_id } }
  })
}

/** Pergunta de cada ação. */
const ASK: Record<string, string> = {
  diary: 'Guardar no diário de hoje?', focus: 'Começar um foco?', reading: 'Qual livro?', play: 'Qual jogo?', watch: 'Pôr na lista para assistir?',
}
/** Para onde ir quando não há o que oferecer. */
const FALLBACK: Record<string, [string, Choice]> = {
  diary: ['Escreva o texto depois de /diario.', { kind: 'open', label: 'Abrir o diário', href: '/violet?registrar=1' }],
  reading: ['Não achei esse livro entre os seus.', { kind: 'open', label: 'Abrir a Frieren', href: '/frieren?registrar=1' }],
  play: ['Não achei esse jogo entre os seus.', { kind: 'open', label: 'Abrir a Futaba', href: '/futaba/sessao' }],
}

/** Pergunta e opções de uma ação; `null` = ela mostra uma lista (busca, agentes ou o dia). */
export function askAction(p: Preview): { text: string; choices: Choice[] } | null {
  const name = String(p.fields.do)
  if (p.choices.length) return { text: p.choices[0].kind === 'open' ? 'Já há um foco em andamento.' : ASK[name] ?? 'O que fazer?', choices: p.choices }
  const empty = FALLBACK[name]
  return empty ? { text: empty[0], choices: [empty[1]] } : null
}
