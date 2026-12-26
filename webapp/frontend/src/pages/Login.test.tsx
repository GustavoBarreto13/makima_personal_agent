// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { isNativeApp, signInWithGoogle } from '../native/nativeAuth'
import Login, { buildLoginUrl } from './Login'

vi.mock('../native/nativeAuth', () => ({
  isNativeApp: vi.fn(),
  signInWithGoogle: vi.fn(),
  LoginError: Error,
}))

afterEach(() => {
  vi.unstubAllGlobals()
  cleanup()
  vi.resetAllMocks()
})

it.each(['/', '//evil.com', '/books\\evil', 'https://evil.com', 'books'])(
  'omite next para %s',
  (path) => expect(buildLoginUrl(path)).toBe('/auth/login'),
)

it('codifica caminho, consulta e fragmento em um único parâmetro', () => {
  expect(buildLoginUrl('/books?q=1#livro/12')).toBe('/auth/login?next=%2Fbooks%3Fq%3D1%23livro%2F12')
})

function clickLogin(native: boolean) {
  vi.mocked(isNativeApp).mockReturnValue(native)
  const onLoggedIn = vi.fn()
  const location = { pathname: '/books', search: '?q=1', hash: '#livro/12', href: '' }
  vi.stubGlobal('window', Object.create(window, { location: { value: location } }))
  render(<Login onLoggedIn={onLoggedIn} />)
  fireEvent.click(screen.getByRole('button', { name: 'Entrar com Google' }))
  return { location, onLoggedIn }
}

it('na web redireciona ao login com o destino completo', async () => {
  const { location, onLoggedIn } = clickLogin(false)
  await waitFor(() => expect(location.href).toBe('/auth/login?next=%2Fbooks%3Fq%3D1%23livro%2F12'))
  expect(signInWithGoogle).not.toHaveBeenCalled()
  expect(onLoggedIn).not.toHaveBeenCalled()
})

it('no Android autentica pelo seletor nativo e avisa o App sem redirecionar', async () => {
  const { location, onLoggedIn } = clickLogin(true)
  await waitFor(() => expect(onLoggedIn).toHaveBeenCalledTimes(1))
  expect(signInWithGoogle).toHaveBeenCalledTimes(1)
  expect(location.href).toBe('')
})

it('no Windows entra pelo programa; se não der, explica e deixa tentar de novo', async () => {
  const invoke = vi.fn(async (command: string) => {
    if (command === 'desktop_info') return { version: '0.1.0', features: ['login'] }
    if (invoke.mock.calls.filter(([c]) => c === 'sign_in').length === 1) throw { code: 'negado' }
  })
  ;(window as { __TAURI_INTERNALS__?: unknown }).__TAURI_INTERNALS__ = { invoke }
  try {
    const { location, onLoggedIn } = clickLogin(false)
    expect((await screen.findByRole('alert')).textContent).toBe('Esta conta não tem acesso à Makima.')
    expect(onLoggedIn).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Entrar com Google' }))
    await waitFor(() => expect(onLoggedIn).toHaveBeenCalledTimes(1))
    expect(location.href).toBe('')
  } finally {
    delete (window as { __TAURI_INTERNALS__?: unknown }).__TAURI_INTERNALS__
  }
})
