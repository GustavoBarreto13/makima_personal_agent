// Testes de pages/avisos/lib.ts: rotas por hash, agrupamento por dia (fuso local) e imagens bloqueadas.

import { describe, expect, it } from 'vitest'
import { dayLabel, groupByDay, hasBlockedImages, hashFor, routeFromHash, withImages } from './lib'
import type { Notice } from './types'

const notice = (id: number, created_at: string): Notice => ({
  id, kind: 'kaguya_digest', kind_label: 'Digest', agent: 'kaguya', title: `t${id}`, summary: '', body_format: 'telegram_html',
  link: null, sender_id: null, created_at, read_at: null, archived_at: null, read: false, archived: false,
})

describe('rotas por hash', () => {
  it('abas, filtro de leitura e leitura de ida e volta', () => {
    expect(routeFromHash('#notificacoes')).toEqual({ view: 'notifications', filter: 'unread' })
    expect(routeFromHash('#notificacoes/lidas')).toEqual({ view: 'notifications', filter: 'read' })
    expect(routeFromHash('#newsletters/ler/12')).toEqual({ view: 'newsletters', filter: 'unread', id: 12 })
    expect(routeFromHash('#newsletters/lidas/ler/12')).toEqual({ view: 'newsletters', filter: 'read', id: 12 })
    expect(routeFromHash('#arquivadas')).toEqual({ view: 'archived' })
    expect(hashFor({ view: 'archived' })).toBe('arquivadas')
    expect(hashFor({ view: 'notifications', filter: 'unread' })).toBe('notificacoes')
    expect(hashFor({ view: 'notifications', filter: 'read' })).toBe('notificacoes/lidas')
    expect(hashFor({ view: 'notifications', filter: 'unread', id: 7 })).toBe('notificacoes/ler/7')
    expect(hashFor({ view: 'newsletters', filter: 'read', id: 5 })).toBe('newsletters/lidas/ler/5')
    expect(routeFromHash(`#${hashFor({ view: 'newsletters', filter: 'read', id: 5 })}`)).toEqual({ view: 'newsletters', filter: 'read', id: 5 })
  })
  it('links antigos #nao-lidas e #todas abrem Notificações', () => {
    expect(routeFromHash('#nao-lidas')).toEqual({ view: 'notifications', filter: 'unread' })
    expect(routeFromHash('#todas/ler/3')).toEqual({ view: 'notifications', filter: 'unread', id: 3 })
  })
  it('link curto #ler/<id> vem de push e abre em Notificações', () => {
    expect(routeFromHash('#ler/41')).toEqual({ view: 'notifications', filter: 'unread', id: 41 })
  })
  it('lixo cai em Notificações não lidas', () => {
    expect(routeFromHash('')).toEqual({ view: 'notifications', filter: 'unread' })
    expect(routeFromHash('#ler/abc')).toEqual({ view: 'notifications', filter: 'unread' })
    expect(routeFromHash('#qualquer-coisa/ler/-3')).toEqual({ view: 'notifications', filter: 'unread' })
  })
})

describe('dias', () => {
  it('Hoje, Ontem e data por extenso', () => {
    expect(dayLabel('2026-12-01', '2026-12-01')).toBe('Hoje')
    expect(dayLabel('2026-11-30', '2026-12-01')).toBe('Ontem')
    expect(dayLabel('2026-11-25', '2026-12-01')).toBe('qua, 25 de nov')
    expect(dayLabel('2025-12-30', '2026-12-01')).toBe('ter, 30 de dez de 2025')
  })
  it('Ontem atravessa a virada de mês', () => {
    expect(dayLabel('2026-11-30', '2026-12-01')).toBe('Ontem')
    expect(dayLabel('2026-02-28', '2026-03-01')).toBe('Ontem')
  })
  it('agrupa por dia local mantendo a ordem', () => {
    const d = (day: number, h: number) => new Date(2026, 11, day, h, 0).toISOString() // partes locais
    const groups = groupByDay([notice(3, d(1, 20)), notice(2, d(1, 8)), notice(1, d(30, 9))].map((n, i) => ({ ...n, id: 3 - i })), '2026-12-01')
    expect(groups.map((g) => [g.label, g.items.length])).toEqual([['Hoje', 2], ['qua, 30 de dez', 1]])
  })
})

describe('imagens de newsletter', () => {
  const html = '<p>oi</p><img data-src="https://x/a.jpg" alt="a">'
  it('ficam bloqueadas até o usuário liberar', () => {
    expect(hasBlockedImages(html)).toBe(true)
    expect(withImages(html, false)).toBe(html)
    expect(withImages(html, true)).toContain(' src="https://x/a.jpg"')
    expect(hasBlockedImages('<p>sem imagem</p>')).toBe(false)
  })
})
