// Para onde um item recebido deve ir: uma sugestão e até duas alternativas (spec 099, FR-003). Só regras, no aparelho: o
// conteúdo não sai daqui antes de a pessoa escolher.

import type { IconName } from '../design'
import { parseSharedLink, shareSearchText, type ShareAgent } from '../lib/shareTarget'
import type { IncomingKind } from './incoming'

/** `append` = pôr numa nota que existe; `register` = o painel Registrar; `later` = Guardados. */
export type Destination = 'note' | 'append' | 'task' | 'register' | 'bank' | 'card' | 'chat' | 'meal' | 'place' | 'book' | 'movie' | 'series' | 'anime' | 'game' | 'later'

export const DESTINATIONS: Record<Destination, { label: string; icon: IconName }> = {
  note: { label: 'Criar nota', icon: 'note-add' }, append: { label: 'Pôr numa nota', icon: 'notebook' }, task: { label: 'Tarefa', icon: 'task' },
  register: { label: 'Registrar', icon: 'register' }, bank: { label: 'Levar para a Nami', icon: 'money' }, card: { label: 'Flashcard', icon: 'cards' },
  chat: { label: 'Perguntar no Chat', icon: 'journal' }, meal: { label: 'Refeição', icon: 'dining' }, place: { label: 'Lugar de uma viagem', icon: 'place' },
  book: { label: 'Livro', icon: 'book' }, movie: { label: 'Filme', icon: 'movie' }, series: { label: 'Série', icon: 'series' },
  anime: { label: 'Anime', icon: 'anime' }, game: { label: 'Jogo', icon: 'game' }, later: { label: 'Guardar para depois', icon: 'inbox' },
}

const BY_AGENT: Record<ShareAgent, Destination> = { akane: 'movie', mai: 'series', marin: 'anime', frieren: 'book', futaba: 'game', yato: 'place' }
/** Agente de cada destino que termina num formulário com busca. */
export const FORM_AGENT: Partial<Record<Destination, string>> = { movie: 'akane', series: 'mai', anime: 'marin', book: 'frieren', game: 'futaba' }

export interface Suggestion {
  main: Destination
  /** Até duas alternativas, além de Guardar para depois. */
  others: Destination[]
  /** O resto, atrás de "Mais destinos". */
  more: Destination[]
  /** Nome para a busca do agente, tirado do endereço. */
  search: string
}

/** Textos com mais que isto são leitura, e não uma tarefa. */
const SHORT = 140

/**
 * Sugere o destino de um item.
 *
 * @example
 *   suggest({ kind: 'link', url: 'https://www.themoviedb.org/movie/603-the-matrix', text: '' }, false).main // 'movie'
 */
export function suggest(item: { kind: IncomingKind; url?: string | null; text?: string | null }, health: boolean): Suggestion {
  // Saúde só tem dois lugares: a pasta Privado e a Maomao.
  if (health) return { main: 'note', others: item.kind === 'image' || item.kind === 'text' ? ['meal'] : [], more: [], search: '' }
  if (item.kind === 'bank') return { main: 'bank', others: [], more: [], search: '' }
  if (item.kind === 'link') {
    const found = parseSharedLink(item.url ?? '')
    const search = found ? shareSearchText(found) : ''
    if (found?.agents.length) {
      const [main, second] = found.agents.map((a) => BY_AGENT[a])
      return { main, others: second ? [second, 'note'] : found.provider === 'amazon' ? ['task', 'note'] : ['note', 'task'], more: second ? ['task', 'append'] : ['append'], search }
    }
    // Vídeo e rede social são para ver depois; artigo costuma virar nota.
    if (found) return { main: 'later', others: ['note', 'task'], more: ['append', 'card'], search }
    return { main: 'note', others: ['task', 'append'], more: ['card', 'chat'], search }
  }
  if (item.kind === 'text') {
    return (item.text ?? '').trim().length <= SHORT
      ? { main: 'task', others: ['note', 'card'], more: ['append', 'register', 'chat'], search: '' }
      : { main: 'note', others: ['append', 'card'], more: ['chat'], search: '' }
  }
  return { main: 'note', others: ['append'], more: item.kind === 'image' ? ['meal'] : [], search: '' }
}
