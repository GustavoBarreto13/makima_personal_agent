// @vitest-environment jsdom
// Fim da sessão com respostas de cards guardadas só no aparelho: nenhum caminho pode prender a pessoa
// fora do login nem apagar respostas sem ela confirmar.
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import App from './App'
import { ApiError, api } from './lib/api'
import { saveDraft } from './lib/drafts'
import { openCardsDb } from './pages/kurisu/cards/offline/cardsDb'
import { fakeIndexedDB } from './pages/kurisu/cards/offline/fakeIdb'
import { resetOfflineCards } from './pages/kurisu/cards/offline/runtime'
import { countKeptImages, keepImage } from './pages/kurisu/lib/drawingKeep'

// O Hub e as pontes do app não interessam aqui: basta saber que a pessoa entrou e poder sair.
vi.mock('./pages/makima/MakimaShell', () => ({
  MakimaShell: ({ onSignOut }: { onSignOut: () => void }) => <button onClick={onSignOut}>Sair do Hub</button>,
}))
vi.mock('./native/NativeBridge', () => ({ NativeBridge: () => null }))
vi.mock('./native/AppLock', () => ({ AppLock: () => null }))

const answer = { client_rev_id: 'r1', card_id: 1, rating: 3 }
let factory: IDBFactory

beforeEach(async () => {
  factory = fakeIndexedDB()
  vi.stubGlobal('indexedDB', factory)
  resetOfflineCards()
  window.history.replaceState(null, '', '/')
  const db = await openCardsDb(factory)
  await db.write([{ store: 'revlog_outbox', put: answer }])
})
afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

const outbox = async () => (await openCardsDb(factory)).getAll('revlog_outbox')

it('sessão expirada (401) com respostas guardadas chega ao login sem perguntar e as envia depois de entrar', async () => {
  const get = vi.spyOn(api, 'get').mockRejectedValue(new ApiError('Sem sessão', 401))
  const post = vi.spyOn(api, 'post').mockRejectedValue(new TypeError('Sem rede'))
  render(<App />)
  expect(await screen.findByRole('button', { name: 'Entrar com Google' })).toBeTruthy()
  expect(screen.queryByRole('alertdialog')).toBeNull()
  expect(await outbox()).toEqual([expect.objectContaining(answer)])

  // O login do site recarrega a página: o App monta de novo, agora com sessão.
  cleanup()
  get.mockResolvedValue({ email: 'a@b.c', name: 'Ana' })
  render(<App />)
  await screen.findByRole('button', { name: 'Sair do Hub' })
  await waitFor(() => expect(post).toHaveBeenCalledWith('/api/kurisu/cards/sync/push', {
    reviews: [expect.objectContaining({ client_rev_id: 'r1' })],
  }))
})

it('sessão expirada chega ao login mesmo se o banco do aparelho não abrir', async () => {
  vi.spyOn(api, 'get').mockRejectedValue(new ApiError('Sem sessão', 401))
  vi.stubGlobal('indexedDB', { open() { throw new Error('Banco bloqueado') } })
  render(<App />)
  fireEvent.click(await screen.findByRole('button', { name: 'Ir para o login' }))
  expect(await screen.findByRole('button', { name: 'Entrar com Google' })).toBeTruthy()
})

it('sair da conta ainda pergunta, na moldura do Design System, e Manter respostas volta ao app', async () => {
  vi.spyOn(api, 'get').mockResolvedValue({ email: 'a@b.c', name: 'Ana' })
  vi.spyOn(api, 'post').mockRejectedValue(new TypeError('Sem rede'))
  render(<App />)
  fireEvent.click(await screen.findByRole('button', { name: 'Sair do Hub' }))
  const dialog = await screen.findByRole('alertdialog')
  // Sem a .ds-frame, as regras de celular não valem e a tela fica presa na coluna do menu.
  expect(dialog.closest('.ds-frame')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Manter respostas' }))
  expect(await screen.findByRole('button', { name: 'Sair do Hub' })).toBeTruthy()
  expect(await outbox()).toHaveLength(1)
})

it('limpeza incompleta depois de escolher apagar não promete enviar as respostas', async () => {
  vi.spyOn(api, 'get').mockResolvedValue({ email: 'a@b.c', name: 'Ana' })
  vi.spyOn(api, 'post').mockRejectedValue(new TypeError('Sem rede'))
  vi.stubGlobal('fetch', vi.fn(async () => new Response('{}'))) // o servidor encerra a sessão
  factory.deleteDatabase = () => { throw new Error('Outra aba está aberta') }
  render(<App />)
  fireEvent.click(await screen.findByRole('button', { name: 'Sair do Hub' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Apagar respostas' }))
  expect(await screen.findByText('A limpeza ficou pendente')).toBeTruthy()
  expect(document.body.textContent).not.toContain('serão enviadas')
  expect(document.body.textContent).toContain('ainda não foram apagadas')
})

const keep = () => keepImage({ noteId: 'd', file: { id: 'foto', mimeType: 'image/png', dataURL: 'data:image/png;base64,AAAA', created: 1 }, elements: [{ id: 'img', type: 'image', fileId: 'foto' }] })

it('imagem de desenho guardada só no aparelho: sair pergunta antes, manter volta ao app e apagar limpa', async () => {
  vi.spyOn(api, 'get').mockResolvedValue({ email: 'a@b.c', name: 'Ana' })
  vi.spyOn(api, 'post').mockRejectedValue(new TypeError('Sem rede'))
  vi.stubGlobal('fetch', vi.fn(async () => new Response('{}')))
  await (await openCardsDb(factory)).write([{ store: 'revlog_outbox', clear: true }])
  await keep()
  sessionStorage.setItem('kurisu:properties:v1:a%40b.c:n1', '{}')
  render(<App />)
  await screen.findByRole('button', { name: 'Sair do Hub' })
  saveDraft('quick', { text: 'algo só meu' })
  fireEvent.click(screen.getByRole('button', { name: 'Sair do Hub' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Manter imagens' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Sair do Hub' }))
  expect(await countKeptImages()).toBe(1)
  fireEvent.click(await screen.findByRole('button', { name: 'Apagar imagens' }))
  expect(await screen.findByRole('button', { name: 'Entrar com Google' })).toBeTruthy()
  expect(await countKeptImages()).toBe(0)
  expect(sessionStorage.getItem('kurisu:properties:v1:a%40b.c:n1')).toBeNull()
  expect(JSON.stringify({ ...localStorage })).not.toContain('algo só meu') // rascunho não fica para quem entrar depois
})

it('sessão expirada não apaga a imagem de desenho guardada no aparelho', async () => {
  vi.spyOn(api, 'get').mockRejectedValue(new ApiError('Sem sessão', 401))
  await keep()
  render(<App />)
  expect(await screen.findByRole('button', { name: 'Entrar com Google' })).toBeTruthy()
  expect(await countKeptImages()).toBe(1)
})
