import { beforeEach, describe, expect, it, vi } from 'vitest'

// vi.mock é içado para o topo do arquivo: o que ele usa precisa nascer junto (vi.hoisted).
const { setAuth, clear, post, state } = vi.hoisted(() => ({
  setAuth: vi.fn().mockResolvedValue(undefined),
  clear: vi.fn().mockResolvedValue(undefined),
  post: vi.fn(),
  state: { native: true },
}))

vi.mock('@capacitor/core', () => ({ registerPlugin: () => ({ setAuth, clear }) }))
vi.mock('../lib/api', () => ({ api: { post: (...a: unknown[]) => post(...a) }, apiUrl: (p: string) => `https://makima.test${p}` }))
vi.mock('./nativeAuth', () => ({ isNativeApp: () => state.native }))

import { clearWidgetToken, serverBase, syncWidgetToken } from './widgets'

beforeEach(() => {
  setAuth.mockClear()
  clear.mockClear()
  post.mockReset()
  state.native = true
})

describe('widgets · ponte com o código nativo', () => {
  it('entrega o token dos widgets e o endereço do servidor ao plugin', async () => {
    post.mockResolvedValue({ token: 'tok123' })
    await syncWidgetToken()
    expect(post).toHaveBeenCalledWith('/api/widgets/token', {})
    expect(setAuth).toHaveBeenCalledWith({ token: 'tok123', apiBase: 'https://makima.test' })
  })

  it('no site não faz nada', async () => {
    state.native = false
    await syncWidgetToken()
    await clearWidgetToken()
    expect(post).not.toHaveBeenCalled()
    expect(setAuth).not.toHaveBeenCalled()
    expect(clear).not.toHaveBeenCalled()
  })

  it('sem rede ou sem sessão não lança (o widget só mostra "Abra o app")', async () => {
    post.mockRejectedValue(new Error('401'))
    await expect(syncWidgetToken()).resolves.toBeUndefined()
    expect(setAuth).not.toHaveBeenCalled()
  })

  it('sair da conta apaga o token do widget', async () => {
    await clearWidgetToken()
    expect(clear).toHaveBeenCalledOnce()
  })

  it('o endereço do servidor vai sem a barra final', () => {
    expect(serverBase()).toBe('https://makima.test')
  })
})
