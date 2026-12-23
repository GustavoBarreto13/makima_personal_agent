// @vitest-environment jsdom
import { afterEach, expect, it } from 'vitest'
import { clearPropertyDrafts, readPropertyDraft, writePropertyDraft } from './propertyDrafts'

const draft = () => ({ fields: new Map([['Valor de ordem', { base: '4', value: '[x' }]]), adding: true, key: 'fonte', value: '' })
afterEach(() => sessionStorage.clear())

it('guarda por conta e por nota, e apaga quando não há mais nada por salvar', () => {
  writePropertyDraft('a@x', 'n1', draft())
  expect(readPropertyDraft('a@x', 'n1')).toEqual(draft())
  expect(readPropertyDraft('a@x', 'n2').fields.size).toBe(0)
  expect(readPropertyDraft('b@x', 'n1').fields.size).toBe(0)
  writePropertyDraft('a@x', 'n1', { fields: new Map(), adding: true, key: '', value: '' })
  expect(sessionStorage.length).toBe(0)
})

it('sem conta não guarda, e conteúdo quebrado não derruba a tela', () => {
  writePropertyDraft('', 'n1', draft())
  expect(sessionStorage.length).toBe(0)
  for (const raw of ['{', '{"fields":[1,["a"],["b",1,2]]}', '"x"']) {
    sessionStorage.setItem('kurisu:properties:v1:a%40x:n1', raw)
    expect(readPropertyDraft('a@x', 'n1')).toEqual({ fields: new Map(), adding: false, key: '', value: '' })
  }
})

it('o logout apaga os rascunhos de todas as notas e só eles', () => {
  writePropertyDraft('a@x', 'n1', draft())
  writePropertyDraft('b@x', 'n2', draft())
  sessionStorage.setItem('outra', '1')
  clearPropertyDrafts(sessionStorage)
  expect(Object.keys(sessionStorage)).toEqual(['outra'])
})
