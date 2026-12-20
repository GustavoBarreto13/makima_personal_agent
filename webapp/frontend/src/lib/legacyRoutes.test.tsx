// @vitest-environment jsdom
// Redirects dos endereços antigos: subcaminho, ?query e #hash viram a rota limpa por nome do agente.

import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import { afterEach, describe, expect, it } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import { ExactRedirect, LEGACY_EXACT, LEGACY_PREFIXES, LegacyRedirect, legacyTarget } from './legacyRoutes'

afterEach(cleanup)

/** Mostra onde o redirect parou. */
function Where() {
  const l = useLocation()
  return (
    <>
      <span data-testid="where">{l.pathname + l.search + l.hash}</span>
      <span data-testid="path">{l.pathname}</span>
      <span data-testid="search">{l.search}</span>
    </>
  )
}

/** Monta as mesmas rotas do App (só os redirects) e abre `entry`. */
function visit(entry: string) {
  render(
    <MemoryRouter initialEntries={[entry]}>
      <Routes>
        {LEGACY_PREFIXES.map((r) => <Route key={r.from} path={`${r.from}/*`} element={<LegacyRedirect from={r.from} to={r.to} bookNumbers={r.bookNumbers} />} />)}
        {LEGACY_EXACT.map((r) => <Route key={r.from} path={r.from} element={<ExactRedirect to={r.to} />} />)}
        <Route path="*" element={<Where />} />
      </Routes>
    </MemoryRouter>,
  )
  return screen.getByTestId('where').textContent
}

describe('legacyTarget', () => {
  it('preserva subcaminho e query', () => {
    expect(legacyTarget('/kaguya', 'lista/7', '', '?a=1')).toEqual({ pathname: '/kaguya/lista/7', search: '?a=1' })
  })
  it('usa o #hash antigo quando não há subcaminho', () => {
    expect(legacyTarget('/kaguya', '', '#lista/7', '')).toEqual({ pathname: '/kaguya/lista/7', search: '' })
  })
  it('o subcaminho vence o hash', () => {
    expect(legacyTarget('/kaguya', 'hoje', '#lista/7', '')).toEqual({ pathname: '/kaguya/hoje', search: '' })
  })
  it('/books/<número> abre o livro', () => {
    expect(legacyTarget('/frieren', '12', '', '', true)).toEqual({ pathname: '/frieren/livro/12', search: '' })
    expect(legacyTarget('/frieren', 'diario', '', '', true)).toEqual({ pathname: '/frieren/diario', search: '' })
  })
})

describe('redirects do App', () => {
  it.each([
    ['/books', '/frieren'],
    ['/books/12', '/frieren/livro/12'],
    ['/books/diario', '/frieren/diario'],
    ['/books#livro/12', '/frieren/livro/12'],
    ['/books-next', '/frieren'],
    ['/books-next/12', '/frieren/livro/12'],
    ['/tasks', '/kaguya'],
    ['/tasks#lista/7', '/kaguya/lista/7'],
    ['/tasks/lista/7', '/kaguya/lista/7'],
    ['/tasks-next#kanban/3', '/kaguya/kanban/3'],
    ['/movies', '/akane'],
    ['/movies#filme/9', '/akane/filme/9'],
    ['/movies-next', '/akane'],
    ['/animes', '/marin'],
    ['/animes#compartilhar/naruto', '/marin/compartilhar/naruto'],
    ['/series', '/mai'],
    ['/people', '/komi'],
    ['/people#pessoa/3', '/komi/pessoa/3'],
    ['/journal', '/violet'],
    ['/journal#dia/2026-10-12', '/violet/dia/2026-10-12'],
    ['/journal?date=2026-10-12', '/violet?date=2026-10-12'],
    ['/travel', '/yato'],
    ['/travel/viagem/4', '/yato/viagem/4'],
    ['/games', '/futaba'],
    ['/transactions', '/nami/lancamentos'],
    ['/accounts', '/nami/contas'],
    ['/cards', '/nami/cartoes'],
    ['/loans', '/nami/emprestimos'],
    ['/budgets', '/nami/orcamentos'],
    ['/subscriptions', '/nami/recorrentes'],
    ['/subscriptions?x=1', '/nami/recorrentes?x=1'],
  ])('%s → %s', (de, para) => {
    expect(visit(de)).toBe(para)
    cleanup()
  })
})

describe('percent-encoding preservado', () => {
  /** Abre `entry` e devolve pathname e search separados. */
  const parts = (entry: string) => {
    visit(entry)
    const r = { path: screen.getByTestId('path').textContent, search: screen.getByTestId('search').textContent }
    cleanup()
    return r
  }

  it('%3F no id não vira "?" nem trunca; a query fica separada', () => {
    expect(parts('/series/serie/a%3Fb?ref=1')).toEqual({ path: '/mai/serie/a%3Fb', search: '?ref=1' })
  })
  it('%23 no id não vira "#"', () => {
    expect(parts('/series/serie/a%23b')).toEqual({ path: '/mai/serie/a%23b', search: '' })
  })
  it('%25 e "%" solto não quebram', () => {
    expect(parts('/series/serie/100%25').path).toBe('/mai/serie/100%25')
    expect(parts('/travel/viagem/100%25').path).toBe('/yato/viagem/100%25')
  })
  it('?ref=1 sem subcaminho segue na query', () => {
    expect(parts('/books?ref=1')).toEqual({ path: '/frieren', search: '?ref=1' })
  })
  it('#hash legado com %3F mantém o encoding', () => {
    expect(parts('/series#serie/a%3Fb').path).toBe('/mai/serie/a%3Fb')
  })
})
