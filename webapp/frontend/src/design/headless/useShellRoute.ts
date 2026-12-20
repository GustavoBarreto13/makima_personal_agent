// useShellRoute — rota limpa por nome do agente (/frieren/livro/12) para os shells do app.
//
// O que resolve: antes cada shell guardava a tela no #hash (/books#livro/12) e escutava
// "hashchange"/"popstate" na mão. Agora a tela vive no caminho da URL e o React Router cuida do
// Voltar/Avançar. Links antigos com #hash (/frieren#livro/12) continuam funcionando: o hook lê o
// hash e troca a URL por um caminho limpo (sem criar entrada nova no histórico).
//
// Uso:
//   const { sub, goto } = useShellRoute('/frieren')
//   const route = routeFromHash(sub)   // 'livro/12' → { view: 'catalog', bookId: '12' }
//   goto('diario')                     // → /frieren/diario  (nunca escreve #)

import { useCallback, useEffect } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'

/** Resultado do hook. */
export interface ShellRoute {
  /** Subcaminho relativo ao agente, sem barras nas pontas ('livro/12'; '' no início). */
  sub: string
  /** Query string atual (com '?'), para quem precisa dela. */
  search: string
  /** Vai para outro subcaminho ('' = início do agente). `replace` troca a entrada atual do histórico. */
  goto: (next: string, replace?: boolean) => void
}

/**
 * Decodifica um segmento de URL sem nunca lançar: texto malformado (ex.: '100%') volta como veio.
 *
 * @example
 *   safeDecode('a%3Fb') // 'a?b'
 *   safeDecode('100%')  // '100%'
 */
export function safeDecode(s: string): string {
  try { return decodeURIComponent(s) } catch { return s }
}

/** Tira barras e '#' das pontas de um subcaminho. */
function clean(s: string): string {
  return s.replace(/^[#/]+/, '').replace(/\/+$/, '')
}

/** Base sem barra final ('/frieren/' → '/frieren'; '/' → ''). */
function normBase(base: string): string {
  return base.replace(/\/+$/, '')
}

/**
 * Extrai o subcaminho de um pathname, relativo ao caminho base do agente.
 *
 * @example
 *   subFromPath('/frieren/livro/12', '/frieren') // 'livro/12'
 *   subFromPath('/frieren', '/frieren')          // ''
 *   subFromPath('/outro', '/frieren')            // ''
 */
export function subFromPath(pathname: string, basePath: string): string {
  const base = normBase(basePath)
  if (pathname === base || pathname === `${base}/`) return ''
  if (!pathname.startsWith(`${base}/`)) return ''
  return clean(pathname.slice(base.length))
}

/** O pathname está dentro do agente (igual à base ou abaixo dela)? */
export function isInBase(pathname: string, basePath: string): boolean {
  const base = normBase(basePath)
  return pathname === base || pathname.startsWith(`${base}/`) || (base === '' && pathname.startsWith('/'))
}

/**
 * Monta o caminho limpo de um subcaminho.
 *
 * @example
 *   pathFor('/frieren', 'livro/12') // '/frieren/livro/12'
 *   pathFor('/frieren', '')         // '/frieren'
 *   pathFor('/', 'conversar')       // '/conversar'
 */
export function pathFor(basePath: string, sub: string): string {
  const base = normBase(basePath)
  const s = clean(sub)
  if (!s) return base || '/'
  return `${base}/${s}`
}

/**
 * Liga um shell à rota limpa do seu agente.
 *
 * @param basePath - Prefixo do agente (ex.: '/frieren').
 */
export function useShellRoute(basePath: string): ShellRoute {
  const location = useLocation()
  const navigate = useNavigate()
  const base = normBase(basePath)

  const inBase = isInBase(location.pathname, basePath)
  const pathSub = inBase ? subFromPath(location.pathname, basePath) : ''
  // O hash só vale quando o caminho não diz nada: /frieren#livro/12 (link antigo).
  const hashSub = location.hash ? clean(location.hash) : ''
  const sub = pathSub || hashSub

  // Link antigo com #hash: troca por caminho limpo, preservando a query (?x=y) e sem empilhar histórico.
  useEffect(() => {
    if (!location.hash || !inBase) return
    navigate(pathFor(basePath, pathSub || hashSub) + location.search, { replace: true })
  }, [location.hash, location.search, inBase, basePath, pathSub, hashSub, navigate])

  const search = location.search
  const pathname = location.pathname
  const goto = useCallback((next: string, replace = false) => {
    const target = pathFor(base, next)
    // Mesma tela: não empilha entrada repetida no histórico.
    if (target === pathname && !replace) return
    navigate(target, { replace })
  }, [base, pathname, navigate])

  return { sub, search, goto }
}
