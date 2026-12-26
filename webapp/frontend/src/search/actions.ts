// O que dá para FAZER a partir do texto buscado: registrar algo ou abrir um lugar ("despesa" → Registrar gasto, Abrir Orçamentos).

import { ACTIVE_AGENTS } from '../design/core/agents'
import { AGENT_SEARCH, foldText, type CommandProvider } from '../design/headless/commands'
import type { IconName } from '../design/ui/icons'
import { directActions } from '../quick/catalog'
import type { Kind } from '../quick/types'

export interface Doable { id: string; label: string; icon: IconName; run: () => void }
interface Entry extends Doable { keywords?: string }

/** Telas que a pessoa procura pelo assunto, e não pelo nome do agente. */
const PLACES: { label: string; icon: IconName; href: string; keywords: string }[] = [
  { label: 'Abrir Orçamentos', icon: 'money', href: '/nami/orcamentos', keywords: 'despesa gasto limite planejar' },
  { label: 'Abrir Cartões', icon: 'card', href: '/nami/cartoes', keywords: 'fatura crédito despesa' },
  { label: 'Abrir Lista de compras', icon: 'cart', href: '/nami/lista-compras', keywords: 'mercado supermercado' },
  { label: 'Abrir Calendário', icon: 'calendar', href: '/kaguya/calendario', keywords: 'agenda compromisso semana mês' },
  { label: 'Abrir Hábitos', icon: 'habit', href: '/kaguya/habitos', keywords: 'rotina' },
  { label: 'Abrir Avisos', icon: 'bell', href: '/avisos', keywords: 'notificação newsletter resumo' },
]
/** Ações em que "Registrar X" soaria errado. */
const SPOKEN: Record<string, string> = { focus: 'Iniciar foco', journal: 'Escrever no diário' }
/** No máximo três: a lista de ações não pode empurrar o que a pessoa procura. */
const MAX_ACTIONS = 3

/** Cada palavra escrita precisa ser o começo de uma palavra do nome ou do assunto (e "despesas" também acha "despesa"). */
export function matches(query: string, text: string): boolean {
  const words = foldText(text).split(/\s+/)
  const asked = foldText(query.trim()).split(/\s+/).filter((w) => w.length > 2)
  return asked.length > 0 && asked.every((q) => words.some((w) => w.startsWith(q) || (w.length > 3 && q.startsWith(w))))
}

/**
 * Ações que combinam com o texto. Os comandos da tela aberta (Ctrl+K) ficam de fora de propósito: eles trazem nomes de listas
 * da pessoa, que poderiam ser de saúde e não passaram pelo filtro do servidor.
 *
 * @param query - O que a pessoa escreveu.
 * @param go - Abre um endereço.
 * @param register - Abre o painel Registrar num tipo.
 */
export function findActions(query: string, go: (href: string) => void, register: (kind: Kind) => void): Doable[] {
  const all: Entry[] = [
    ...directActions().map((a) => ({ id: a.id, label: SPOKEN[a.id] ?? `Registrar ${a.label.toLowerCase()}`, icon: a.icon, keywords: `${a.label} ${a.keywords ?? ''}`, run: () => (a.kind ? register(a.kind) : go(a.href!)) })),
    ...PLACES.map((p) => ({ id: p.href, label: p.label, icon: p.icon, keywords: p.keywords, run: () => go(p.href) })),
    ...ACTIVE_AGENTS.map((a) => ({ id: a.id, label: `Abrir ${a.name}`, icon: 'apps' as IconName, keywords: a.domain, run: () => go(a.route) })),
  ]
  return all.filter((a) => matches(query, `${a.label} ${a.keywords ?? ''}`)).slice(0, MAX_ACTIONS)
}

/** "Buscar “texto” em Nami": no celular o campo de busca do agente não aparece, e este é o caminho até ele. */
export function searchHere(query: string, providers: CommandProvider[]): Doable[] {
  return providers.flatMap((p) => p.search?.(query) ?? []).filter((r) => r.id === AGENT_SEARCH).map((r) => ({ id: r.id, label: r.label, icon: 'search', run: r.run }))
}
