import { describe, it, expect } from 'vitest'
import { draftFrom, parse, fits, duration, today, type Game } from './games'
describe('Futaba · registro', () => {
  it('mantém as posições dos tokens e interpreta a linha toda', () => {
    const input = 'Hades 2h30 ontem @steam ★4.5 +Ana #rogue R$ 29,90 zerado'
    const parsed = parse(input)
    expect(parsed.text).toBe(input)
    expect(draftFrom(parsed)).toMatchObject({
      title: 'Hades',
      duration_minutes: 150,
      platform: 'steam',
      rating: 4.5,
      people: ['Ana'],
      tags: ['rogue'],
      price: 29.9,
      milestone: 'beaten',
    })
  })
  it('separa números do título, minutos e serviço', () => {
    expect(draftFrom(parse('Persona 5 90min @gamepass 100%'))).toMatchObject({
      title: 'Persona 5',
      duration_minutes: 90,
      platform: 'pc_gamepass',
      milestone: '100_percent',
    })
  })
  it('aceita uma intenção sem tempo de jogo', () => {
    expect(draftFrom(parse('Disco Elysium wishlist'))).toMatchObject({
      title: 'Disco Elysium',
      status: 'wishlist',
      duration_minutes: undefined,
    })
  })
  it('não trata tempo desconhecido como jogo curto', () => {
    expect(fits({} as Game, 'short')).toBe(false)
    expect(fits({ hltb_main_hours: 10 } as Game, 'medium')).toBe(true)
    expect(fits({ hltb_main_hours: 25 } as Game, 'long')).toBe(false)
    expect(duration(125)).toBe('2h 5min')
  })
  it('lê durações em todas as formas', () => {
    const minutes = (text: string) => draftFrom(parse(text)).duration_minutes
    expect(minutes('Hades 45min')).toBe(45)
    expect(minutes('Hades 90 min')).toBe(90)
    expect(minutes('Hades 2h')).toBe(120)
    expect(minutes('Hades 1h30')).toBe(90)
    expect(minutes('Hades 2h 20min')).toBe(140)
    expect(minutes('Hades 1,5h')).toBe(90)
    expect(minutes('Hades')).toBeUndefined()
  })
  it('combina título, data, duração, nota, plataforma, valor, tags e pessoas', () => {
    const d = draftFrom(parse('Persona 5 Royal 2h30 ★4.5 @xbox R$ 199,90 #jrpg +Ana +Bia-Lima 15/12 zerado'))
    expect(d).toMatchObject({
      title: 'Persona 5 Royal',
      duration_minutes: 150,
      rating: 4.5,
      platform: 'xbox',
      price: 199.9,
      tags: ['jrpg'],
      people: ['Ana', 'Bia Lima'],
      milestone: 'beaten',
    })
    expect(d.played_date).toMatch(/-12-15$/)
  })
  it('cada marco e status vira o campo certo', () => {
    expect(draftFrom(parse('Celeste 100%')).milestone).toBe('100_percent')
    expect(draftFrom(parse('Hollow Knight abandonado')).milestone).toBe('abandoned')
    expect(draftFrom(parse('FIFA jogando')).milestone).toBe('started')
    expect(draftFrom(parse('Disco Elysium pausado')).status).toBe('pausado')
    expect(draftFrom(parse('Doom wishlist R$ 50'))).toMatchObject({ title: 'Doom', status: 'wishlist', price: 50 })
    expect(draftFrom(parse('Hades backlog')).status).toBe('backlog')
  })
  it('plataformas válidas, nota mínima e título com número', () => {
    expect(draftFrom(parse('Elden Ring @gamepass')).platform).toBe('pc_gamepass')
    expect(draftFrom(parse('Hades @pc ★0.5'))).toMatchObject({ platform: 'pc', rating: 0.5 })
    expect(draftFrom(parse('Dark Souls 2 1h20'))).toMatchObject({ title: 'Dark Souls 2', duration_minutes: 80 })
    expect(draftFrom(parse('Hades @plataformainexistente')).platform).toBeUndefined()
  })
  it('data: hoje por padrão, ontem e dia/mês no passado', () => {
    expect(draftFrom(parse('Hades')).played_date).toBe(today())
    expect((draftFrom(parse('Hades ontem')).played_date ?? '') < today()).toBe(true)
    expect(draftFrom(parse('Mario 10/01')).played_date).toMatch(/^\d{4}-01-10$/)
  })
  it('linha sem título não vira rascunho utilizável', () => {
    expect(draftFrom(parse('zerado')).title).toBe('')
  })
})
