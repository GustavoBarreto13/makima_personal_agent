// @vitest-environment jsdom
// O que dói se quebrar: mandar saúde para o lugar errado, transmitir sem confirmação e perder ou repetir o guardado sem internet.

import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

const files = vi.hoisted(() => ({ keepFile: vi.fn(), forgetFile: vi.fn(), forgetAllFiles: vi.fn(), sweepFiles: vi.fn(), withFile: vi.fn(async (b: unknown) => b) }))
vi.mock('./files', () => files)

import { mockLayoutApis, mockMatchMedia } from '../design/test-utils'
import { fromText } from './incoming'
import { Incoming } from './Receive'
import { receive } from './store'
import { suggest } from './suggest'

const network = vi.fn((..._: unknown[]) => Promise.reject(new TypeError('rede')))
beforeEach(() => { mockMatchMedia(false); mockLayoutApis(); vi.stubGlobal('fetch', network); URL.createObjectURL = () => 'blob:x'; URL.revokeObjectURL = () => {} })
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.clearAllMocks(); localStorage.clear() })

const queued = () => Object.keys(localStorage).filter((k) => /^makima-offline-queue(:[^:]+)?$/.test(k)).flatMap((k) => JSON.parse(localStorage.getItem(k)!))

it('separa o link do título, e trecho selecionado continua sendo texto', () => {
  expect(fromText('O Hobbit https://exemplo.com/a.')).toMatchObject({ kind: 'link', url: 'https://exemplo.com/a', title: 'O Hobbit' })
  expect(fromText('veja https://exemplo.com', '', true)).toMatchObject({ kind: 'text' })
})

it('saúde só pode ir para a nota privada, a Maomao ou os Guardados', () => {
  for (const kind of ['link', 'text', 'pdf', 'image'] as const) {
    const s = suggest({ kind, url: 'https://www.themoviedb.org/movie/1-x', text: 'laudo' }, true)
    expect([s.main, ...s.others, ...s.more].every((d) => d === 'note' || d === 'meal')).toBe(true)
  }
})

it('não transmite antes da escolha, e sem internet guarda uma vez só, com o arquivo', async () => {
  render(<MemoryRouter><Incoming /></MemoryRouter>)
  receive([{ kind: 'pdf', file: new File(['%PDF-1.7'], 'manual.pdf'), text: '', title: 'manual', pasted: false }])
  const save = await screen.findByRole('button', { name: 'Guardar para depois' })
  expect(network).not.toHaveBeenCalled()
  fireEvent.click(save)
  fireEvent.click(save) // toque duplo
  await waitFor(() => expect(queued()).toHaveLength(1))
  const [item] = queued()
  expect(item).toMatchObject({ path: '/api/inbox', body: { kind: 'pdf', title: 'manual', has_file: true } })
  expect(files.keepFile).toHaveBeenCalledTimes(1)
  expect(files.keepFile.mock.calls[0][0]).toBe(item.id) // o arquivo espera com a mesma chave do pedido
})
