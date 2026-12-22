// @vitest-environment jsdom
// Modelos de card (spec 089, T033): criar, editar campos, cards e estilo, apagar e desfazer.
import { EditorView } from '@codemirror/view'
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeAll, beforeEach, expect, it, vi } from 'vitest'
import { MemoryRouter, Route, Routes, useParams } from 'react-router-dom'
import { ToastHost } from '../../../design'
import { __resetToasts } from '../../../design/headless/toast'
import { mockLayoutApis, mockMatchMedia } from '../../../design/test-utils'
import { ApiError } from '../../../lib/api'
import { cardsApi, type Model, type ModelPatch } from './api/cardsApi'
import ModelEditor from './ModelEditor'
import ModelsScreen from './ModelsScreen'
import { readModelDraft } from './modelDrafts'
import { __resetUndo } from './undo'

const model = (more: Partial<Model> = {}): Model => ({
  id: 7, anki_mid: 99, name: 'Vocabulário', kind: 'standard', lang: null, css: '.card {}', sort_field_idx: 0, note_count: 12, version: 'v1',
  fields: [{ name: 'Frente' }, { name: 'Verso' }], templates: [{ ord: 0, name: 'Card 1', qfmt: '{{Frente}}', afmt: '{{Verso}}' }], ...more,
})

// Servidor de mentira: guarda o estado antes de cada revisão, repete pelo client_op_id e confere a versão.
let server: Model[]
let past: Model[][]
let ops: Map<string, number>
let sent: ModelPatch[]
let lose: boolean // grava, mas a resposta se perde
const commit = (next: Model[]) => { past.push(server); server = next; return past.length }

beforeAll(() => { mockLayoutApis(); mockMatchMedia(false) })
beforeEach(() => {
  server = [model()]; past = []; ops = new Map(); sent = []; lose = false
  vi.spyOn(cardsApi, 'models').mockImplementation(async () => ({ notetypes: structuredClone(server) }))
  vi.spyOn(cardsApi, 'model').mockImplementation(async id => {
    const found = server.find(m => m.id === id)
    if (!found) throw new ApiError('Tipo de nota não encontrado.', 404)
    return { notetype: structuredClone(found) }
  })
  vi.spyOn(cardsApi, 'createModel').mockImplementation(async ({ client_op_id: _, ...body }) => {
    const made = { ...model({ note_count: 0 }), ...body, id: 8, templates: body.templates.map((t, ord) => ({ ...t, ord })) }
    return { revision_id: commit([...server, made]), notetype: structuredClone(made) }
  })
  vi.spyOn(cardsApi, 'editModel').mockImplementation(async (id, patch) => {
    sent.push(structuredClone(patch))
    const old = server.find(m => m.id === id)!
    let revision = ops.get(patch.client_op_id)
    const duplicate = revision !== undefined
    if (!duplicate) {
      if (patch.base_version !== old.version) throw new ApiError('O tipo de nota mudou em outro lugar.', 409)
      const { base_version: _v, client_op_id, fields, templates, ...rest } = patch
      const next: Model = { ...old, ...rest, version: 'v' + (past.length + 2), fields: fields?.map(name => ({ name })) ?? old.fields,
        templates: templates?.map((t, ord) => ({ ...t, ord })) ?? old.templates }
      revision = commit(server.map(m => m.id === id ? next : m))
      ops.set(client_op_id, revision)
      if (lose) { lose = false; throw new TypeError('Failed to fetch') }
    }
    return { duplicate, revision_id: revision!, notetype: structuredClone(server.find(m => m.id === id)!), cards_criados: 0, cards_removidos: 0, avisos: [] }
  })
  vi.spyOn(cardsApi, 'deleteModel').mockImplementation(async id => ({ revision_id: commit(server.filter(m => m.id !== id)) }))
  vi.spyOn(cardsApi, 'undoStructure').mockImplementation(async (_on, revision) => { server = past[revision - 1] })
})
afterEach(() => { cleanup(); vi.restoreAllMocks(); sessionStorage.clear(); localStorage.clear(); __resetToasts(); __resetUndo() })

const Edit = () => <ModelEditor id={Number(useParams().id)} />
const open = (path = '/kurisu/cards/modelos/7') => render(<MemoryRouter initialEntries={[path]}><ToastHost /><Routes>
  <Route path="/kurisu/cards/modelos" element={<ModelsScreen />} />
  <Route path="/kurisu/cards/modelos/:id" element={<Edit />} />
</Routes></MemoryRouter>)
const button = (name: string | RegExp) => screen.findByRole<HTMLButtonElement>('button', { name })
const press = async (name: string | RegExp) => { const b = await button(name); await waitFor(() => expect(b.disabled).toBe(false)); fireEvent.click(b) }
const type = async (label: string, value: string) => fireEvent.change(await screen.findByLabelText(label), { target: { value } })
const code = async (label: RegExp) => EditorView.findFromDOM(await screen.findByRole('textbox', { name: label }))!
async function write(label: RegExp, text: string) {
  const view = await code(label)
  act(() => view.dispatch({ changes: { from: 0, to: view.state.doc.length, insert: text } }))
}
const save = () => press(/^Salvar/)
const saved = () => screen.findByText(/Modelo salvo\./)
const undoIt = async (name: string) => { await press(name); await screen.findByText(/Desfeito/) }

it('lista os mais usados e recolhe o resto', async () => {
  server = [1, 2, 3, 4].map(n => model({ id: n, name: 'M' + n, note_count: n }))
  open('/kurisu/cards/modelos')
  const more = (await screen.findByText('Mais 1')).closest('details')!
  expect(more.open).toBe(false)
  expect(within(more).getByText('M1')).toBeTruthy()
  expect(within(more).queryByText('M4')).toBeNull()
})

it('cria a partir de uma cópia, abre o editor e desfaz', async () => {
  open('/kurisu/cards/modelos')
  await press('Novo modelo')
  await press('Criar modelo')
  expect((await screen.findByRole('alert')).textContent).toMatch(/Dê um nome/)
  await type('Nome', 'Kanji')
  await type('Começar de', '7')
  await press('Criar modelo')
  // Pelo rótulo do editor: o campo da janela de criação tem o mesmo valor.
  expect((await screen.findByLabelText<HTMLInputElement>('Nome do modelo')).value).toBe('Kanji')
  expect(server[1]).toMatchObject({ name: 'Kanji', css: '.card {}' })
  await undoIt('Desfazer modelo novo')
  expect(await screen.findByText('Este modelo não está mais aqui')).toBeTruthy()
  expect(server).toHaveLength(1)
})

it('edita frente, verso e estilo, envia só o que mudou com a versão, e desfaz', async () => {
  open()
  await write(/^Frente/, '<b>{{Frente}}</b>')
  fireEvent.click(await screen.findByRole('radio', { name: 'Estilo' }).catch(() => screen.getByRole('button', { name: 'Estilo' })))
  await write(/^Estilo/, '.card { color: red }')
  await save()
  await saved()
  expect(sent).toHaveLength(1)
  expect(sent[0]).toMatchObject({ base_version: 'v1', css: '.card { color: red }', templates: [{ ord: 0, qfmt: '<b>{{Frente}}</b>' }] })
  expect(sent[0]).not.toHaveProperty('fields')
  expect(readModelDraft(7)).toBeUndefined()
  await undoIt('Desfazer edição do modelo')
  expect(server[0].css).toBe('.card {}')
  await waitFor(async () => expect((await code(/^Estilo/)).state.doc.toString()).toBe('.card {}'))
  expect(server[0].templates[0].qfmt).toBe('{{Frente}}')
})

it('renomeia, acrescenta e reordena campos; um só Desfazer cobre os dois pedidos', async () => {
  open()
  await type('Campo 1', 'Termo')
  await press('Descer Termo')
  await press('Adicionar campo')
  await type('Campo 3', 'Dica')
  await save()
  await saved()
  expect(sent.map(s => s.fields)).toEqual([['Termo', 'Verso'], ['Verso', 'Termo', 'Dica']])
  expect(sent[1].sort_field_idx).toBe(1)
  await undoIt('Desfazer edição do modelo')
  expect(server[0].fields.map(f => f.name)).toEqual(['Frente', 'Verso'])
})

it('avisa antes de salvar que o card some das notas, e a remoção no rascunho também se desfaz', async () => {
  server = [model({ templates: [...model().templates, { ord: 1, name: 'Inverso', qfmt: '{{Verso}}', afmt: '' }] })]
  open()
  await type('Card do modelo', 't1')
  await press('Remover “Inverso”')
  expect(await screen.findByText(/sai “Inverso” de 12 notas/)).toBeTruthy()
  await type('Nome do modelo', 'Outro nome')
  await undoIt('Desfazer remoção')
  await waitFor(() => expect(screen.queryByText(/sai “Inverso”/)).toBeNull())
  expect(await screen.findByDisplayValue('Outro nome')).toBeTruthy() // o que veio depois da remoção fica
  expect(sent).toHaveLength(0)
})

it('descartar volta ao que está salvo, e o Desfazer devolve o texto', async () => {
  open()
  await type('Nome do modelo', 'Rascunho meu')
  await press('Descartar mudanças')
  expect(await screen.findByDisplayValue('Vocabulário')).toBeTruthy()
  await undoIt('Desfazer descarte')
  expect(await screen.findByDisplayValue('Rascunho meu')).toBeTruthy()
})

it('sair e voltar não perde o rascunho', async () => {
  open()
  await type('Nome do modelo', 'Rascunho meu')
  await press('Modelos')
  expect(await screen.findByText('Rascunho')).toBeTruthy()
  await press(/Vocabulário/)
  expect(await screen.findByDisplayValue('Rascunho meu')).toBeTruthy()
})

it('409 mantém o texto; recarregar junta as versões e o Desfazer anterior continua', async () => {
  open()
  await type('Nome do modelo', 'Primeiro')
  await save()
  await saved()
  server = [{ ...server[0], css: 'de outro lugar', version: 'x' }]
  await type('Nome do modelo', 'Segundo')
  await save()
  expect((await screen.findByRole('alert')).textContent).toMatch(/Seu texto continua aqui/)
  expect((await button('Desfazer edição do modelo')).disabled).toBe(false)
  // No celular a barra do Salvar é fixa: o aviso e o Recarregar moram nela para não ficarem escondidos.
  const bar = (await button(/^Salvar/)).closest<HTMLElement>('.kc-save')!
  expect(within(within(bar).getByRole('alert')).getByRole('button', { name: 'Recarregar modelo' })).toBeTruthy()
  await press('Recarregar modelo')
  await waitFor(() => expect(screen.queryByRole('alert')).toBeNull())
  await save()
  await waitFor(() => expect(server[0]).toMatchObject({ name: 'Segundo', css: 'de outro lugar' }))
})

it('resposta perdida: tentar de novo repete o mesmo pedido, e o Desfazer vale', async () => {
  open()
  await type('Nome do modelo', 'Novo nome')
  lose = true
  await save()
  expect((await screen.findByRole('alert')).textContent).toMatch(/tentar de novo/)
  await type('Nome do modelo', 'Mais novo')
  await save()
  await saved()
  expect(sent[1]).toEqual(sent[0])
  expect(server[0].name).toBe('Mais novo')
  await undoIt('Desfazer edição do modelo')
  expect(server[0].name).toBe('Vocabulário')
})

it('recusa do servidor aparece com o motivo dele', async () => {
  vi.mocked(cardsApi.editModel).mockRejectedValueOnce(new ApiError('O modelo não pode ter <script>.', 400))
  open()
  await write(/^Frente/, '<script></script>')
  await save()
  expect((await screen.findByRole('alert')).textContent).toBe('O modelo não pode ter <script>.')
  expect((await code(/^Frente/)).state.doc.toString()).toBe('<script></script>')
})

it('só apaga modelo sem notas, com Desfazer', async () => {
  open()
  expect(await screen.findByText(/tem 12 notas, por isso não pode ser apagado/)).toBeTruthy()
  expect(screen.queryByRole('button', { name: 'Apagar modelo' })).toBeNull()
  cleanup()
  server = [model({ note_count: 0 })]
  open()
  await press('Apagar modelo')
  expect(await screen.findByText('Nenhum modelo por aqui')).toBeTruthy()
  await undoIt('Desfazer exclusão do modelo')
  expect(await screen.findByText('Vocabulário')).toBeTruthy()
})

it('salvar e desfazer mantêm o lado, o card e as seções abertas', async () => {
  server = [model({ templates: [...model().templates, { ord: 1, name: 'Inverso', qfmt: '{{Verso}}', afmt: '{{Frente}}' }] })]
  open()
  await type('Card do modelo', 't1')
  fireEvent.click(await screen.findByRole('radio', { name: 'Verso' }).catch(() => screen.getAllByRole('button', { name: 'Verso' })[0]))
  fireEvent.click(screen.getByText('Campos (2)'))
  const intact = async (text: string) => {
    expect((await code(/^Verso/)).state.doc.toString()).toBe(text)
    expect((await screen.findByLabelText<HTMLSelectElement>('Card do modelo')).value).toBe('t1')
    expect(screen.getByText('Campos (2)').closest('details')!.open).toBe(true)
  }
  await write(/^Verso/, 'novo')
  await save()
  await saved()
  await intact('novo')
  await undoIt('Desfazer edição do modelo')
  await waitFor(() => intact('{{Frente}}'))
  // O que foi digitado depois de salvar também fica quando a gravação é desfeita.
  await write(/^Verso/, 'outro')
  await save()
  await waitFor(() => expect(server[0].templates[1].afmt).toBe('outro'))
  await type('Nome do modelo', 'Digitado depois')
  await undoIt('Desfazer edição do modelo')
  await waitFor(() => intact('{{Frente}}'))
  expect(await screen.findByDisplayValue('Digitado depois')).toBeTruthy()
})
