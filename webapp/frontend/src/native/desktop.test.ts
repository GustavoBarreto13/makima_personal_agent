// @vitest-environment jsdom
// O site precisa funcionar igual com e sem o programa do Windows.

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const w = window as { __TAURI_INTERNALS__?: unknown }
// Recarrega o módulo a cada teste, porque ele guarda a primeira resposta do programa.
const load = () => import('./desktop')

beforeEach(() => vi.resetModules())
afterEach(() => {
  delete w.__TAURI_INTERNALS__
})

describe('ponte com o Makima Desktop', () => {
  it('no navegador responde "não disponível" sem erro', async () => {
    const d = await load()
    expect(d.isDesktop()).toBe(false)
    expect(await d.desktopInfo()).toBeNull()
    expect(await d.hasFeature('quick')).toBe(false)
  })

  it('no programa informa os recursos e pergunta uma vez só', async () => {
    const invoke = vi.fn().mockResolvedValue({ version: '0.1.0', features: ['lock'] })
    w.__TAURI_INTERNALS__ = { invoke }
    const d = await load()
    expect(d.isDesktop()).toBe(true)
    expect(await d.hasFeature('lock')).toBe(true)
    expect(await d.hasFeature('quick')).toBe(false)
    expect(invoke).toHaveBeenCalledTimes(1)
  })

  it('se a ponte recusar, segue como web e tenta de novo depois', async () => {
    const invoke = vi.fn().mockRejectedValueOnce('negado').mockResolvedValue({ version: '0.1.0', features: [] })
    w.__TAURI_INTERNALS__ = { invoke }
    const d = await load()
    expect(await d.desktopInfo()).toBeNull()
    expect((await d.desktopInfo())?.version).toBe('0.1.0')
  })
})

it('o programa só leva a janela a telas da Makima, nunca a outro site', async () => {
  const { desktopRoute } = await import('./DesktopGo')
  expect(['/avisos', 'makima://kaguya/hoje'].map(desktopRoute)).toEqual(['/avisos', '/kaguya/hoje'])
  expect(['//evil.com', '/\\evil.com', 'https://evil.com', 'javascript:alert(1)', null].map(desktopRoute)).toEqual([null, null, null, null, null])
})
