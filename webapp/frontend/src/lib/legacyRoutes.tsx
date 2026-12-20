// Endereços antigos do app → rotas limpas por nome do agente (/books → /frieren, /journal → /violet…).
//
// Quem salvou um atalho, recebeu um e-mail ou tem um aviso antigo continua chegando na tela certa:
// o subcaminho (/books/12), a query (?date=…) e o #hash antigo (#livro/12) viram um caminho limpo.

import { Navigate, useLocation } from 'react-router-dom'

/** Prefixos antigos com subcaminho livre: (endereço antigo) → (rota nova). */
export const LEGACY_PREFIXES: ReadonlyArray<{ from: string; to: string; bookNumbers?: boolean }> = [
  { from: '/books', to: '/frieren', bookNumbers: true },
  { from: '/books-next', to: '/frieren', bookNumbers: true },
  { from: '/tasks', to: '/kaguya' },
  { from: '/tasks-next', to: '/kaguya' },
  { from: '/movies', to: '/akane' },
  { from: '/movies-next', to: '/akane' },
  { from: '/animes', to: '/marin' },
  { from: '/series', to: '/mai' },
  { from: '/people', to: '/komi' },
  { from: '/journal', to: '/violet' },
  { from: '/travel', to: '/yato' },
  { from: '/games', to: '/futaba' },
]

/** Endereços antigos exatos das finanças → tela equivalente da Nami. */
export const LEGACY_EXACT: ReadonlyArray<{ from: string; to: string }> = [
  { from: '/transactions', to: '/nami/lancamentos' },
  { from: '/accounts', to: '/nami/contas' },
  { from: '/cards', to: '/nami/cartoes' },
  { from: '/loans', to: '/nami/emprestimos' },
  { from: '/budgets', to: '/nami/orcamentos' },
  { from: '/subscriptions', to: '/nami/recorrentes' },
]

/**
 * Monta o destino de um endereço antigo SEM decodificar nada: o percent-encoding (%3F, %23, %25) segue
 * intacto no `pathname`, e a query vai separada em `search`.
 *
 * @param to - Rota nova do agente (ex.: '/frieren').
 * @param splat - Resto do caminho antigo, ainda codificado (ex.: '12' em /books/12).
 * @param hash - #hash antigo (ex.: '#livro/12'); só vale se não houver subcaminho.
 * @param search - Query string (?x=y), preservada.
 * @param bookNumbers - /books/<número> abre o livro: vira /frieren/livro/<número>.
 *
 * @example
 *   legacyTarget('/frieren', '12', '', '', true) // { pathname: '/frieren/livro/12', search: '' }
 *   legacyTarget('/kaguya', '', '#lista/7', '')  // { pathname: '/kaguya/lista/7', search: '' }
 */
export function legacyTarget(to: string, splat: string, hash: string, search: string, bookNumbers = false): { pathname: string; search: string } {
  let sub = splat.replace(/^\/+|\/+$/g, '')
  if (!sub && hash) sub = hash.replace(/^[#/]+/, '').replace(/\/+$/, '')
  if (bookNumbers && /^\d+$/.test(sub)) sub = `livro/${sub}`
  return { pathname: `${to}${sub ? `/${sub}` : ''}`, search }
}

/** Redireciona um prefixo antigo (com subcaminho, query e #hash) para a rota nova. */
export function LegacyRedirect({ from, to, bookNumbers = false }: { from: string; to: string; bookNumbers?: boolean }) {
  const { pathname, hash, search } = useLocation()
  // O sufixo sai do pathname bruto (o `useParams()['*']` já vem decodificado e corromperia %3F, %25…).
  const splat = pathname.slice(from.length)
  return <Navigate to={legacyTarget(to, splat, hash, search, bookNumbers)} replace />
}

/** Redireciona um endereço antigo exato para a tela equivalente, preservando a query. */
export function ExactRedirect({ to }: { to: string }) {
  const { search } = useLocation()
  return <Navigate to={{ pathname: to, search }} replace />
}
