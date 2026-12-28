// @vitest-environment jsdom
// O que dói se quebrar: transmitir antes da confirmação, mandar assunto de saúde para fora e aceitar arquivo disfarçado.

import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

const api = vi.hoisted(() => ({ create: vi.fn(), uploadAttachment: vi.fn(), remove: vi.fn(), get: vi.fn(), saveText: vi.fn(), quick: vi.fn() }))
vi.mock('../pages/kurisu/kurisuApi', () => ({ kurisuApi: api }))

import { Enviar } from './Enviar'
import { looksHealth, prepare } from '../incoming/incoming'

const network = vi.fn(() => Promise.reject(new Error('rede')))
beforeEach(() => {
  vi.stubGlobal('fetch', network)
  URL.createObjectURL = () => 'blob:x'
  URL.revokeObjectURL = () => {}
  api.create.mockResolvedValue({ note: { id: 'n1' } })
  api.uploadAttachment.mockResolvedValue({ path: 'anexos/exame.pdf' })
})
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.clearAllMocks() })

const drop = async (name: string, content: string) => {
  render(<MemoryRouter><Enviar /></MemoryRouter>)
  const zone = (await screen.findByText('Solte um arquivo aqui')).closest('.jn-send')!
  fireEvent.drop(zone, { dataTransfer: { files: [new File([content], name)], getData: () => '' } })
  await screen.findByText(/Ainda não foi enviado/)
}

it('cancelar não transmite nada', async () => {
  await drop('nota.txt', 'ideia para o projeto')
  fireEvent.click(screen.getByRole('button', { name: 'Cancelar' }))
  await screen.findByText('Solte um arquivo aqui')
  expect(network).not.toHaveBeenCalled()
  expect(api.create).not.toHaveBeenCalled()
})

it('assunto de saúde vai para a pasta privada, com o anexo privado, e só depois do botão', async () => {
  await drop('exame de sangue.pdf', '%PDF-1.7')
  expect(api.uploadAttachment).not.toHaveBeenCalled()
  // Uma nota comum seria espelhada fora da Makima: com saúde marcada, essa opção não existe
  expect(screen.queryByRole('button', { name: 'Pôr numa nota' })).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Criar nota' }))
  await waitFor(() => expect(api.create).toHaveBeenCalledWith(expect.objectContaining({ folder: 'Privado' })))
  expect(api.uploadAttachment).toHaveBeenCalledWith(expect.any(File), true)
})

it('recusa formato sem importador e programa disfarçado de texto', async () => {
  await expect(prepare(new File(['x'], 'livro.epub'))).rejects.toThrow('Ainda não importo')
  await expect(prepare(new File(['MZ\0\0'], 'programa.txt'))).rejects.toThrow('não é um arquivo de texto')
  expect(looksHealth('Resultado_exame_2026') && looksHealth('Receita médica') && !looksHealth('Receita de bolo')).toBe(true)
})
