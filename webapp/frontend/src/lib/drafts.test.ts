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

/** Abre o formulário vazio e escreve `value`. */
const open = (value: string | null, restore = vi.fn()) => {
  const form = renderHook(({ v }) => useFormDraft<string>('tarefa', v, restore, { title: (t) => t }), { initialProps: { v: '' as string } })
  if (value) form.rerender({ v: value })
  return form
}
/** Abre a edição do item 7, que hoje tem o texto `saved`. */
const edit = (saved: string, item = 7) => renderHook(({ v }) => useFormDraft<string>('tarefa', v, vi.fn(), { item, title: (t) => t }), { initialProps: { v: saved } })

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

it('ao editar, cada item guarda o seu, e a faixa avisa se o item mudou desde então', () => {
  const form = edit('versão 1')
  expect(form.result.current.written).toBe(false)
  form.rerender({ v: 'versão 1 com mais texto' })
  form.unmount()
  expect(open(null).result.current.offer).toBeNull()
  expect(edit('outro', 8).result.current.offer).toBeNull()
  expect(edit('versão 1').result.current).toMatchObject({ offer: 'versão 1 com mais texto', changed: false })
  expect(edit('versão 2').result.current).toMatchObject({ offer: 'versão 1 com mais texto', changed: true })
  // já salvo com esse mesmo texto em outro lugar: não há o que oferecer
  expect(edit('versão 1 com mais texto').result.current.offer).toBeNull()
})

it('item apagado enquanto a pessoa escrevia: o formulário avisa, e o texto fica', () => {
  const form = edit('a')
  form.rerender({ v: 'Texto longo' })
  act(() => form.result.current.failed(new Error('Tarefa não encontrada.')))
  expect(form.result.current).toMatchObject({ gone: true, written: true })
})
