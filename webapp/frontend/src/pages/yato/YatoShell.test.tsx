// @vitest-environment jsdom
// Rotas reais do Yato: /yato/viagem/<id> deixa a viagem ativa, e as telas trocam pela URL (Voltar incluso).

import { MemoryRouter, useLocation, useNavigate } from 'react-router-dom'
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { mockLayoutApis, mockMatchMedia } from '../../design/test-utils'

const TRIPS = [
  { id: 't1', city: 'Santos', state_uf: 'SP', status: 'planejada', start_date: '2027-01-10', end_date: '2027-01-15' },
  { id: 't2', city: 'Recife', state_uf: 'PE', status: 'planejada', start_date: '2027-03-10', end_date: '2027-03-15' },
]

// Só a lista de viagens responde; o resto falha (o shell trata cada falha sem derrubar a tela).
const getTrip = vi.hoisted(() => vi.fn())
const listFail = vi.hoisted(() => ({ n: 0 })) // quantas chamadas seguidas de listTrips devem falhar
vi.mock('./yatoApi', () => ({
  yatoApi: new Proxy({}, {
    get: (_t, prop) => {
      if (prop === 'listTrips') return () => (listFail.n-- > 0 ? Promise.reject(new Error('sem rede')) : Promise.resolve({ trips: TRIPS }))
      if (prop === 'getTrip') return (id: string) => { getTrip(id); return Promise.reject(new Error('sem rede')) }
      return () => Promise.reject(new Error('sem rede'))
    },
  }),
}))

import { YatoShell } from './YatoShell'

beforeAll(() => { mockMatchMedia(false); mockLayoutApis() })
afterEach(() => { cleanup(); getTrip.mockClear(); listFail.n = 0 })

/** Mostra a URL atual do roteador. */
function Where() {
  const l = useLocation()
  const nav = useNavigate()
  return (
    <>
      <span data-testid="where">{l.pathname + l.search + l.hash}</span>
      <button data-testid="voltar" onClick={() => nav(-1)}>voltar-teste</button>
    </>
  )
}

const open = (entry: string) => render(<MemoryRouter initialEntries={[entry]}><Where /><YatoShell /></MemoryRouter>)

describe('YatoShell com URL limpa', () => {
  it('/yato/viagem/<id> torna essa viagem a ativa', async () => {
    open('/yato/viagem/t2')
    const select = await screen.findByRole('combobox')
    await waitFor(() => expect((select as HTMLSelectElement).value).toBe('t2'))
  })

  it('sem id na URL, a viagem ativa é a primeira da lista', async () => {
    open('/yato')
    const select = await screen.findByRole('combobox')
    await waitFor(() => expect((select as HTMLSelectElement).value).toBe('t1'))
  })

  it('o menu lateral troca a URL a cada tela', async () => {
    const user = userEvent.setup()
    open('/yato')
    await user.click(await screen.findByRole('button', { name: 'Orçamento' }))
    expect(screen.getByTestId('where').textContent).toBe('/yato/orcamento')
    await user.click(screen.getByRole('button', { name: 'Checklist' }))
    expect(screen.getByTestId('where').textContent).toBe('/yato/checklist')
    await user.click(screen.getByRole('button', { name: 'Início' }))
    expect(screen.getByTestId('where').textContent).toBe('/yato')
  })

  it('o item Roteiro abre /yato/viagem/<id> da viagem ativa', async () => {
    const user = userEvent.setup()
    open('/yato')
    await waitFor(() => expect((screen.getByRole('combobox') as HTMLSelectElement).value).toBe('t1'))
    await user.click(screen.getByRole('button', { name: 'Roteiro' }))
    expect(screen.getByTestId('where').textContent).toBe('/yato/viagem/t1')
  })

  it('trocar a viagem no seletor, na tela do roteiro, leva a URL e o roteiro para a nova viagem; Voltar restaura a anterior', async () => {
    const user = userEvent.setup()
    open('/yato/viagem/t1')
    const select = await screen.findByRole('combobox') as HTMLSelectElement
    await waitFor(() => expect(getTrip).toHaveBeenCalledWith('t1'))
    await user.selectOptions(select, 't2')
    expect(screen.getByTestId('where').textContent).toBe('/yato/viagem/t2')
    expect(select.value).toBe('t2')
    await waitFor(() => expect(getTrip).toHaveBeenCalledWith('t2'))
    await user.click(screen.getByTestId('voltar'))
    expect(screen.getByTestId('where').textContent).toBe('/yato/viagem/t1')
    await waitFor(() => expect(select.value).toBe('t1'))
  })

  it('fora da tela do roteiro, o seletor só troca a viagem ativa (URL intacta)', async () => {
    const user = userEvent.setup()
    open('/yato/orcamento')
    const select = await screen.findByRole('combobox') as HTMLSelectElement
    await user.selectOptions(select, 't2')
    expect(screen.getByTestId('where').textContent).toBe('/yato/orcamento')
    expect(select.value).toBe('t2')
  })

  it('id ausente na URL: mostra aviso recuperável e a seleção não diverge do roteiro', async () => {
    const user = userEvent.setup()
    open('/yato/viagem/nao-existe')
    expect(await screen.findByText(/Não encontrei essa viagem/)).toBeTruthy()
    expect(getTrip).not.toHaveBeenCalledWith('nao-existe')
    await user.click(screen.getByRole('button', { name: 'Ver minhas viagens' }))
    expect(screen.getByTestId('where').textContent).toBe('/yato/viagens')
  })

  it('id com % solto (/yato/viagem/100%) não derruba a tela', async () => {
    open('/yato/viagem/100%')
    expect(await screen.findByText(/Não encontrei essa viagem/)).toBeTruthy()
  })

  it('listTrips falha no 1º carregamento: sai de "Carregando", oferece saídas e "Tentar novamente" abre o roteiro certo', async () => {
    listFail.n = 1
    const user = userEvent.setup()
    open('/yato/viagem/t2')
    expect(await screen.findByText(/Não foi possível carregar as viagens/)).toBeTruthy()
    expect(screen.queryByText(/Carregando viagem/)).toBeNull()
    expect(screen.getByRole('button', { name: 'Ver minhas viagens' })).toBeTruthy()
    await user.click(screen.getByRole('button', { name: 'Tentar novamente' }))
    await waitFor(() => expect(getTrip).toHaveBeenCalledWith('t2'))
    expect((screen.getByRole('combobox') as HTMLSelectElement).value).toBe('t2')
  })

  it('com a lista falhando, "Ver minhas viagens" leva a /yato/viagens', async () => {
    listFail.n = 1
    const user = userEvent.setup()
    open('/yato/viagem/t2')
    await user.click(await screen.findByRole('button', { name: 'Ver minhas viagens' }))
    expect(screen.getByTestId('where').textContent).toBe('/yato/viagens')
  })
})
