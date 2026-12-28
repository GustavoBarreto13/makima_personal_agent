// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { useRef } from 'react'
import { MemoryRouter } from 'react-router-dom'
import { api } from '../lib/api'
import { Handoff } from './Handoff'
import { ResumeOffer } from './ResumeOffer'
import { samePlace, snippetAt } from './resume'
import type { Incoming } from './devicesApi'

vi.mock('../native/nativeAuth', async (load) => ({ ...(await load<object>()), isNativeApp: () => true }))

beforeEach(() => { vi.stubGlobal('requestAnimationFrame', (f: () => void) => { f(); return 0 }) })
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals() })

const goTo = vi.fn(() => true)
let here = 0
function Reader({ id }: { id: string }) {
  const box = useRef<HTMLDivElement>(null)
  return <>
    <ResumeOffer kind="note" refId={id} box={box} read={() => ({ pos: here, snippet: 'x' })} goTo={goTo} />
    <div ref={box} data-testid="box" />
  </>
}
const scroll = (top: number) => { const box = screen.getByTestId('box'); box.scrollTop = top; fireEvent.scroll(box) }

it('oferece o ponto do outro aparelho sem mover a tela, e só vai com um toque', async () => {
  here = 0; goTo.mockClear()
  vi.spyOn(api, 'get').mockResolvedValue({ position: { pos: 5000, snippet: 'Capítulo 3' }, device_name: 'PC', updated_at: '' })
  const put = vi.spyOn(api, 'put').mockResolvedValue(undefined)
  const view = render(<Reader id="a" />)
  await screen.findByText(/Você parou em “Capítulo 3” \(PC\)/)
  expect(goTo).not.toHaveBeenCalled()
  fireEvent.click(screen.getByText('Ir para lá'))
  expect(goTo).toHaveBeenCalledWith({ pos: 5000, snippet: 'Capítulo 3' })
  // Abrir e sair sem ler não apaga o ponto deixado no outro aparelho.
  view.unmount()
  expect(put).not.toHaveBeenCalled()
})

it('rolar fecha a oferta e, ao sair, guarda o ponto do item certo', async () => {
  here = 0
  vi.spyOn(api, 'get').mockResolvedValue({ position: { pos: 5000, snippet: 'Capítulo 3' }, device_name: 'PC', updated_at: '' })
  const put = vi.spyOn(api, 'put').mockResolvedValue(undefined)
  const view = render(<Reader id="a" />)
  await screen.findByText(/Capítulo 3/)
  scroll(300) // a própria tela se arrumando
  expect(screen.queryByText(/Capítulo 3/)).toBeTruthy()
  fireEvent.wheel(screen.getByTestId('box'))
  here = 900
  act(() => scroll(500))
  expect(screen.queryByText(/Capítulo 3/)).toBeNull()
  here = 10 // a próxima nota já está na tela quando a anterior é guardada
  view.rerender(<Reader id="b" />)
  expect(put).toHaveBeenCalledWith('/api/devices/resume', { kind: 'note', ref: 'a', position: { pos: 900, snippet: 'x' } })
})

it('não oferece o mesmo lugar, e o trecho sai sem marcas', () => {
  expect(samePlace({ pos: 1000 }, { pos: 1100 })).toBe(true)
  expect(samePlace({ message_id: 5 }, { message_id: 9 })).toBe(false)
  expect(samePlace({ message_id: 5, end: true }, { message_id: 9 })).toBe(true)
  expect(snippetAt('\n\n## **Título** da [[Nota]]\ntexto', 0)).toBe('Título da Nota')
})

const item: Incoming = { id: 'h1', from_name: 'PC', path: '/', title: '', kind: 'item', inbox_id: 'i1', private: true, gone: false }

it('item de saúde chega sem nome, e Guardar tem volta', async () => {
  vi.spyOn(api, 'get').mockResolvedValue({ incoming: [item], sent: [], only_active: false })
  const post = vi.spyOn(api, 'post').mockResolvedValue({})
  render(<MemoryRouter><Handoff /></MemoryRouter>)
  await screen.findByText(/Um item protegido, de PC/)
  fireEvent.click(screen.getByText('Guardar'))
  await waitFor(() => expect(post).toHaveBeenCalledWith('/api/devices/handoff/h1/save', {}))
  // Sem a opção ligada, o uso do aparelho nunca é informado.
  expect(post.mock.calls.some(([path]) => path.endsWith('/active'))).toBe(false)
})
