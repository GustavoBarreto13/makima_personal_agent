// @vitest-environment jsdom
// O editor ampliado não pode contar a quebra do Windows como edição: abrir e sair gravaria a nota sem ninguém mexer.
import { cleanup, render } from '@testing-library/react'
import { afterEach, beforeAll, expect, it, vi } from 'vitest'
import { mockLayoutApis, mockMatchMedia } from '../../test-utils'
import { CodeEditor } from './CodeEditor'

beforeAll(() => { mockMatchMedia(false); mockLayoutApis() })
afterEach(cleanup)

it.each(['a()\r\nb()', 'a()\r\nb()\nc()', 'a()\nb()'])('abrir %j não dispara onChange', (value) => {
  const onChange = vi.fn()
  const { rerender } = render(<CodeEditor value={value} lang="" onChange={onChange} />)
  rerender(<CodeEditor value={`${value} `} lang="" onChange={onChange} />)
  expect(onChange).toHaveBeenCalledTimes(1)
})
