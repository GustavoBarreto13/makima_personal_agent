// @vitest-environment jsdom
// Filtros ao lado da lista (spec 110): marcar, excluir, tirar com Desfazer, e a coluna que vira folha em área estreita.

import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { cleanup, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { defineCollection } from '../core/collection'
import { __resetToasts } from '../headless/toast'
import { useCollection } from '../headless/useCollection'
import { mockLayoutApis, mockMatchMedia, setMockWidth } from '../test-utils'
import { CollectionLayout, ToastHost } from '../index'

interface Row { id: number; kind: string; done: boolean }
const rows: Row[] = [{ id: 1, kind: 'a', done: true }, { id: 2, kind: 'b', done: false }, { id: 3, kind: 'c', done: false }, { id: 4, kind: 'b', done: true }]
const schema = defineCollection<Row>({
  scope: 'teste:facets', search: (r) => [r.kind],
  facets: [
    { kind: 'enum', id: 'kind', label: 'Tipo', excludable: true, options: [{ value: 'a', label: 'Letra A' }, { value: 'b', label: 'Letra B' }, { value: 'c', label: 'Letra C' }, { value: 'z', label: 'Letra Z' }], get: (r) => r.kind },
    { kind: 'enum', id: 'same', label: 'Igual em todas', options: [{ value: 'x' }], get: () => 'x' },
    { kind: 'flag', id: 'done', label: 'Só feitas', get: (r) => r.done },
  ],
  groups: [], sorts: [{ id: 'id', label: 'Id', value: (r) => r.id }], defaults: { sortBy: 'id', dir: 'asc' },
})

/** Uma tela mínima com o padrão inteiro. */
function Harness() {
  const c = useCollection(schema, rows, { persist: false })
  return (
    <div className="ds-frame">
      <CollectionLayout schema={schema} c={c} items={rows} noun={['letra', 'letras']}>
        <output aria-label="ids">{c.result.items.map((r) => r.id).join(',')}</output>
      </CollectionLayout>
      <ToastHost />
    </div>
  )
}
const ids = () => screen.getByLabelText('ids').textContent
const open = () => userEvent.click(screen.getByRole('button', { name: /^Filtros/ }))

beforeEach(() => { localStorage.clear(); mockMatchMedia(false); mockLayoutApis(); setMockWidth(1200) })
afterEach(() => { cleanup(); __resetToasts(); setMockWidth(1200) })

describe('filtros ao lado da lista', () => {
  it('marca, conta, inverte para "todas, menos" e some com o que não separa nada', async () => {
    render(<Harness />)
    expect(screen.queryByRole('complementary', { name: 'Filtros' })).toBeNull() // começa fechado
    await open()
    const panel = within(screen.getByRole('complementary', { name: 'Filtros' }))
    expect(panel.queryByRole('checkbox', { name: /Letra Z/ })).toBeNull()
    expect(panel.queryByRole('button', { name: 'Igual em todas' })).toBeNull()
    await userEvent.click(panel.getByRole('checkbox', { name: 'Letra B 2' }))
    expect(ids()).toBe('2,4')
    expect(screen.getByText('2 de 4 letras')).toBeTruthy()
    await userEvent.click(panel.getByRole('switch', { name: 'Tipo: todas, menos as marcadas' }))
    expect(ids()).toBe('1,3')
  })

  it('tirar um filtro e limpar têm Desfazer', async () => {
    render(<Harness />)
    await open()
    await userEvent.click(screen.getByRole('checkbox', { name: /Letra B/ }))
    await userEvent.click(screen.getByRole('button', { name: 'Remover filtro Letra B' }))
    expect(ids()).toBe('1,2,3,4')
    await userEvent.click(screen.getByRole('button', { name: /Desfazer/ }))
    expect(ids()).toBe('2,4')
    await userEvent.click(screen.getByRole('button', { name: 'Limpar' }))
    expect(ids()).toBe('1,2,3,4')
    await userEvent.click(screen.getAllByRole('button', { name: /Desfazer/ }).at(-1)!)
    expect(ids()).toBe('2,4')
  })

  it('lembra o painel aberto; em área estreita abre como folha, com o total no botão', async () => {
    const first = render(<Harness />)
    await open()
    first.unmount()
    render(<Harness />)
    expect(screen.getByRole('complementary', { name: 'Filtros' })).toBeTruthy()
    cleanup()
    setMockWidth(390)
    render(<Harness />)
    expect(screen.queryByRole('dialog')).toBeNull() // a folha cobre a lista: nunca abre sozinha
    await open()
    const sheet = within(screen.getByRole('dialog', { name: 'Filtros' }))
    await userEvent.click(sheet.getByRole('checkbox', { name: /Letra A/ }))
    expect(sheet.getByRole('button', { name: 'Ver 1 letra' })).toBeTruthy()
  })
})
