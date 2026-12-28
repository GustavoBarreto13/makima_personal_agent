// @vitest-environment jsdom
// Testes da lógica pura do app Android: botão voltar, privacidade, bloqueio e canais de push.

import { describe, expect, it } from 'vitest'
import { closeTopOverlay, decideBack, hasOpenOverlay } from './backButton'
import { isSensitiveRoute } from './privacy'
import { LOCK_GRACE_MS, OpenAreas, shouldLock, waitLabel } from './appLockRules'
import { DEFAULT_CHANNEL_ID, PUSH_CHANNELS, channelFor } from './pushChannels'
import { parseDeepLink } from '../lib/deepLink'

describe('decideBack', () => {
  it('modal aberto: fecha o modal primeiro', () => {
    expect(decideBack({ overlayOpen: true, canGoBack: true })).toBe('close-overlay')
  })
  it('sem modal e com histórico: volta de tela', () => {
    expect(decideBack({ overlayOpen: false, canGoBack: true })).toBe('history-back')
  })
  it('sem modal e sem histórico: minimiza o app em vez de fechar', () => {
    expect(decideBack({ overlayOpen: false, canGoBack: false })).toBe('minimize')
  })
})

describe('overlay no DOM', () => {
  it('detecta aria-modal e dispara Esc', () => {
    expect(hasOpenOverlay()).toBe(false)
    const d = document.createElement('div')
    d.setAttribute('aria-modal', 'true')
    document.body.appendChild(d)
    expect(hasOpenOverlay()).toBe(true)

    let tecla = ''
    const ouvinte = (e: KeyboardEvent) => { tecla = e.key }
    document.addEventListener('keydown', ouvinte)
    closeTopOverlay()
    document.removeEventListener('keydown', ouvinte)
    expect(tecla).toBe('Escape')
    d.remove()
  })

  it('com duas janelas abertas, o Esc sai só da que está por cima (a que já está fechando não conta)', () => {
    document.body.innerHTML = '<div id="baixo" aria-modal="true"></div><div id="cima" aria-modal="true"></div><div class="ds-closing"><div aria-modal="true"></div></div>'
    let origem = ''
    const ouvinte = (e: KeyboardEvent) => { origem = (e.target as HTMLElement).id }
    document.addEventListener('keydown', ouvinte)
    closeTopOverlay()
    document.removeEventListener('keydown', ouvinte)
    expect(origem).toBe('cima')
    document.body.innerHTML = ''
  })
})

describe('isSensitiveRoute', () => {
  it.each(['/violet', '/violet/dia/2026-10-12', '/journal', '/journal/x', '/nami', '/nami/contas', '/maomao', '/maomao/dia', '/Lucy'])('%s é sensível', (r) => {
    expect(isSensitiveRoute(r)).toBe(true)
  })
  it.each(['/', '/kaguya', '/frieren', '/violetx', '/journalx', '/namix'])('%s não é sensível', (r) => {
    expect(isSensitiveRoute(r)).toBe(false)
  })
})

describe('isSensitiveRoute — casamento do React Router', () => {
  it.each(['/Violet', '/NAMI', '/Journal/dia/1', '/%76iolet', '/%76iolet/hoje', '/Nami/contas'])('%s é sensível', (r) => {
    expect(isSensitiveRoute(r)).toBe(true)
  })
  it.each(['/violetx', '/%76ioletx', '/x/violet', '/%E0%A4%A', '', '/'])('%s não é sensível (e não lança)', (r) => {
    expect(isSensitiveRoute(r)).toBe(false)
  })
})

describe('shouldLock', () => {
  it('sem registro de segundo plano não bloqueia (a volta do prompt da biometria não pode reabri-lo)', () => {
    expect(shouldLock({ backgroundedAt: null, now: 1000 })).toBe(false)
  })
  it('troca rápida de app não bloqueia', () => {
    expect(shouldLock({ backgroundedAt: 0, now: LOCK_GRACE_MS - 1 })).toBe(false)
  })
  it('ficar fora além do prazo bloqueia', () => {
    expect(shouldLock({ backgroundedAt: 0, now: LOCK_GRACE_MS })).toBe(true)
  })
})

describe('áreas protegidas', () => {
  it('dentro não há prazo; fora, vale por 2 minutos; o app sair da tela tranca tudo', () => {
    const areas = new OpenAreas()
    expect(areas.isOpen('violet', 0)).toBe(false)
    areas.open('violet')
    expect(areas.isOpen('violet', 999 * LOCK_GRACE_MS)).toBe(true)
    areas.leave('violet', 1000)
    expect(areas.isOpen('violet', 1000 + LOCK_GRACE_MS - 1)).toBe(true)
    expect(areas.isOpen('violet', 1000 + LOCK_GRACE_MS)).toBe(false)
    // Voltar depois do prazo não reabre sozinho.
    areas.enter('violet', 1000 + LOCK_GRACE_MS)
    expect(areas.isOpen('violet', 1000 + LOCK_GRACE_MS)).toBe(false)
    areas.open('violet'); areas.open('nami')
    areas.closeAll()
    expect(areas.isOpen('violet', 0) || areas.isOpen('nami', 0)).toBe(false)
  })
  it('a espera aparece em minutos e segundos', () => {
    expect(waitLabel(30_000)).toBe('0:30')
    expect(waitLabel(119_001)).toBe('2:00')
  })
})

describe('canais de push', () => {
  it('agente conhecido usa o próprio canal; desconhecido cai no geral', () => {
    expect(channelFor('Kaguya')).toBe('kaguya')
    expect(channelFor('nami')).toBe('nami')
    expect(channelFor('xpto')).toBe(DEFAULT_CHANNEL_ID)
    expect(channelFor(null)).toBe(DEFAULT_CHANNEL_ID)
  })
  it('Nami, Violet e Lucy escondem o conteúdo na tela de bloqueio (igual ao backend)', () => {
    const privados = PUSH_CHANNELS.filter((c) => c.private).map((c) => c.id).sort()
    expect(privados).toEqual(['lucy', 'maomao', 'nami', 'violet'])
  })
  it('todo canal tem id único', () => {
    const ids = PUSH_CHANNELS.map((c) => c.id)
    expect(new Set(ids).size).toBe(ids.length)
  })
})

describe('links dos avisos do servidor', () => {
  // Cada deep link que os scripts do scheduler mandam precisa abrir uma tela de verdade.
  it.each([
    ['makima://kaguya', '/kaguya'],
    ['makima://nami', '/nami'],
    ['makima://violet', '/violet'],
    ['makima://makima', '/'],
  ])('%s → %s', (link, rota) => {
    expect(parseDeepLink(link)).toBe(rota)
  })
})
