// @vitest-environment jsdom
// Rascunhos: o que a pessoa escreveu volta depois de recarregar, não aparece em outra conta e some ao sair.

import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { __resetToasts, undoLast } from '../design/headless/toast'
import { clearAccountDrafts, readDraft, saveDraft } from './drafts'
import { useFormDraft } from './useFormDraft'

/** Conta aberta no aparelho, trocada a cada teste. */
let account = 'ana@example.com'
vi.mock('../pwa/session', () => ({ readLastUser: () => (account ? { email: account, name: '' } : null) }))
beforeEach(() => { account = 'ana@example.com'; localStorage.clear(); __resetToasts() })
afterEach(() => vi.restoreAllMocks())

const open = (value: string | null, restore = vi.fn()) => renderHook(({ v }) => useFormDraft<string>('tarefa', v, restore), { initialProps: { v: value } })

it('fica separado por conta e some só da conta que saiu', () => {
  saveDraft('tarefa', 'da Ana')
  account = 'bia@example.com'
  expect(readDraft('tarefa')).toBeNull()
  saveDraft('tarefa', 'da Bia')
  clearAccountDrafts('ana@example.com')
  expect(readDraft('tarefa')).toBe('da Bia')
  account = 'ana@example.com'
  expect(readDraft('tarefa')).toBeNull()
})

it('o formulário fechado sem salvar é oferecido depois, e salvar tira o rascunho', () => {
  open('comprar arroz').unmount()
  const restore = vi.fn()
  const again = open(null, restore)
  expect(again.result.current.offer).toBe('comprar arroz')
  act(() => again.result.current.resume())
  expect(restore).toHaveBeenCalledWith('comprar arroz')
  again.rerender({ v: 'comprar arroz' })
  act(() => again.result.current.done())
  again.unmount()
  expect(open(null).result.current.offer).toBeNull()
})

it('começar outro sem responder à oferta não apaga o primeiro', () => {
  open('primeiro').unmount()
  const second = open('segundo')
  act(() => second.result.current.done())
  second.unmount()
  expect(open(null).result.current.offer).toBe('primeiro')
})

it('descartar pode ser desfeito', () => {
  const form = open('ideia')
  act(() => form.result.current.discard())
  form.unmount()
  expect(open(null).result.current.offer).toBeNull()
  act(() => undoLast())
  expect(open(null).result.current.offer).toBe('ideia')
})

it('sem conta conhecida nada fica guardado, e o formulário sabe disso para perguntar antes de fechar', () => {
  account = ''
  expect(open('texto').result.current.stored).toBe(false)
  account = 'ana@example.com'
  expect(open('texto').result.current.stored).toBe(true)
})
