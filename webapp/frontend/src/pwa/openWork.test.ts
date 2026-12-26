// @vitest-environment jsdom
// Uma versão nova não pode apagar o que a pessoa está escrevendo.

import { expect, it } from 'vitest'
import { openWork, watchOpenWork } from './openWork'

it('segura a recarga enquanto há texto na tela, e só enquanto há', async () => {
  watchOpenWork()
  const noFocus = async () => false
  document.body.innerHTML = '<input type="search"><textarea></textarea>'
  const [search, area] = [document.querySelector('input')!, document.querySelector('textarea')!]
  const type = (el: HTMLInputElement | HTMLTextAreaElement, text: string) => { el.value = text; el.dispatchEvent(new Event('input', { bubbles: true })) }

  type(search, 'nami') // busca não se perde
  expect(await openWork(noFocus)).toBeNull()
  type(area, 'comprar café')
  expect(await openWork(noFocus)).toBe('writing')
  area.remove() // salvou e o formulário fechou
  expect(await openWork(noFocus)).toBeNull()

  expect(await openWork(async () => true)).toBe('focus')
  expect(await openWork(async () => { throw new Error('sem rede') })).toBeNull()
})
