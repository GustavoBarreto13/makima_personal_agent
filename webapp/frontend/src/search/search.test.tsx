// @vitest-environment jsdom
// Busca e fixados: só o que faria a pessoa perder algo ou vazar assunto privado. O servidor é falso (responde ao `fetch`).

import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter, useLocation } from 'react-router-dom'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { ConfirmHost, ToastHost } from '../design'
import { __resetToasts } from '../design/headless/toast'
import { mockLayoutApis, mockMatchMedia } from '../design/test-utils'
import { clearAccountDrafts } from '../lib/drafts'
import { findActions } from './actions'
import { Pins } from './Pins'
import { readRecents } from './recents'
import { SearchProvider, usePins, useSearch } from './SearchProvider'
import { SearchSheet } from './SearchSheet'
import type { Pin, SearchHit } from './searchApi'

const hit = (kind: string, group: string, agent: string, label: string): SearchHit =>
  ({ id: `${kind}:1`, kind, ref_id: '1', group, agent: agent as never, label, context: '', icon: 'trip', href: `/${agent}/${kind}/1`, date: null, pinnable: kind !== 'note' })
const TRIP = hit('trip', 'Viagens', 'yato', 'Japão em maio')
const NOTE = hit('note', 'Notas', 'kurisu', 'Hiragana')
const PIN: Pin = { id: 7, kind: 'book', ref_id: '9', agent: 'frieren', label: 'O Hobbit', icon: 'book', href: '/frieren/livro/9', missing: false }

let calls: string[]
let answer: { results: SearchHit[]; errors: string[]; private: boolean }
let pins: Pin[]
const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })

beforeEach(() => {
  mockMatchMedia(false)
  mockLayoutApis()
  localStorage.setItem('makima-last-user', JSON.stringify({ email: 'ana@exemplo.com', name: 'Ana' }))
  calls = []
  answer = { results: [TRIP, NOTE], errors: [], private: false }
  pins = [PIN]
  vi.stubGlobal('fetch', vi.fn(async (url: string, init: RequestInit = {}) => {
    const { pathname, search } = new URL(url, 'http://x')
    calls.push(`${init.method ?? 'GET'} ${pathname}${decodeURIComponent(search)}`)
    if (pathname.endsWith('/search')) return json({ q: '', ...answer })
    if (init.method === 'DELETE') { pins = []; return json({ status: 'ok' }) }
    if (pathname.endsWith('/restore')) { pins = [PIN]; return json({ status: 'ok' }) }
    return json(pins)
  }))
})
afterEach(() => { cleanup(); __resetToasts(); localStorage.clear(); vi.unstubAllGlobals() })

const Where = () => <output data-testid="where">{useLocation().pathname}</output>
const Opener = () => { const s = useSearch(); return <button onClick={() => s.open()}>abrir</button> }
const PinsHere = () => { usePins(); return <Pins go={() => {}} limit={4} /> }
const show = (extra?: React.ReactNode) => render(<MemoryRouter><SearchProvider><Opener /><SearchSheet />{extra}</SearchProvider><Where /><ToastHost /><ConfirmHost /></MemoryRouter>)
/** Abre a busca e escreve. */
function look(text: string) {
  fireEvent.click(screen.getByText('abrir'))
  fireEvent.change(screen.getByLabelText('Buscar em tudo'), { target: { value: text } })
}

it('acha em vários agentes, filtra sem perder o texto e avisa o que não respondeu', async () => {
  answer.errors = ['Livros']
  show()
  look('japão')
  expect(await screen.findByRole('region', { name: 'Yato' })).toBeTruthy()
  expect(screen.getByRole('region', { name: 'Kurisu' })).toBeTruthy()
  expect(screen.getByText('Não respondeu agora: Livros.')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Notas' }))
  await waitFor(() => expect(calls.some((c) => c.includes('q=japão') && c.includes('kind=note'))).toBe(true))
  expect(screen.queryByRole('region', { name: 'Yato' })).toBeNull()
  expect(screen.getByLabelText<HTMLInputElement>('Buscar em tudo').value).toBe('japão')
})

it('guarda nas recentes o que deu certo, apaga com volta e some ao sair da conta', async () => {
  show()
  look('japão')
  fireEvent.click(await screen.findByRole('button', { name: /Japão em maio Viagens|Japão em maioViagens/ }))
  expect(screen.getByTestId('where').textContent).toBe('/yato/trip/1')
  expect(readRecents()).toEqual(['japão'])
  fireEvent.click(screen.getByText('abrir'))
  fireEvent.click(screen.getByRole('button', { name: 'Limpar' }))
  expect(readRecents()).toEqual([])
  fireEvent.click(screen.getByRole('button', { name: 'Desfazer' }))
  expect(readRecents()).toEqual(['japão'])
  clearAccountDrafts('ana@exemplo.com')
  expect(readRecents()).toEqual([])
})

it('assunto de saúde nunca fica nas recentes, nem enquanto a resposta não chegou', async () => {
  answer = { results: [], errors: [], private: true }
  show()
  look('farmácia')
  const send = () => fireEvent.submit(screen.getByRole('search'))
  send()
  expect(readRecents()).toEqual([])
  await screen.findByText(/Diário e saúde ficam fora da busca/)
  send()
  expect(readRecents()).toEqual([])
})

it('retirar um fixado tem volta', async () => {
  show(<PinsHere />)
  fireEvent.click(await screen.findByRole('button', { name: 'Organizar fixados' }))
  fireEvent.click(screen.getByRole('button', { name: 'Retirar O Hobbit dos fixados' }))
  await waitFor(() => expect(screen.queryByText('O Hobbit')).toBeNull())
  fireEvent.click(screen.getByRole('button', { name: 'Desfazer' }))
  expect(await screen.findByText('O Hobbit')).toBeTruthy()
  expect(calls).toContain('POST /api/hub/pins/7/restore')
})

it('item apagado: explica e só retira o atalho se a pessoa quiser', async () => {
  pins = [{ ...PIN, missing: true }]
  show(<PinsHere />)
  fireEvent.click(await screen.findByText('O Hobbit'))
  const box = within(await screen.findByRole('alertdialog'))
  expect(calls.some((c) => c.startsWith('DELETE'))).toBe(false)
  fireEvent.click(box.getByRole('button', { name: 'Retirar atalho' }))
  await waitFor(() => expect(calls).toContain('DELETE /api/hub/pins/7'))
})

it('"despesa" oferece registrar um gasto e abrir os orçamentos', () => {
  const names = (q: string) => findActions(q, () => {}, () => {}).map((a) => a.label)
  expect(names('despesa')).toEqual(['Registrar gasto', 'Abrir Orçamentos', 'Abrir Cartões'])
  expect(names('japão')).toEqual([])
})
