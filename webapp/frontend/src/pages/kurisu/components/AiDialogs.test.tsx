// @vitest-environment jsdom
// Perguntar às notas e propostas da IA (spec 080, fatia 6): a IA só propõe; o usuário aceita ou descarta.

import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { mockLayoutApis, mockMatchMedia } from '../../../design/test-utils'

const api = vi.hoisted(() => ({ ask: vi.fn(), aiPropose: vi.fn(), aiAccept: vi.fn() }))
vi.mock('../kurisuApi', () => ({ kurisuApi: api }))

import { AiDialog } from './AiDialog'
import { AskDialog } from './AskDialog'

beforeAll(() => { mockMatchMedia(false); mockLayoutApis() })
afterEach(() => { cleanup(); api.ask.mockReset(); api.aiPropose.mockReset(); api.aiAccept.mockReset() })

describe('AskDialog', () => {
  it('mostra a resposta com a citação e abre a nota de origem', async () => {
    api.ask.mockResolvedValue({
      status: 'ok', found: true, answer: 'Foco vem do treino [1].',
      sources: [{ n: 1, note_id: 'n1', title: 'Foco', path: 'Estudo/Foco.md' }],
    })
    const open = vi.fn(); const close = vi.fn()
    const user = userEvent.setup()
    render(<AskDialog onClose={close} onOpenNote={open} />)
    await user.type(screen.getByRole('textbox'), 'O que escrevi sobre foco?')
    await user.click(screen.getByRole('button', { name: 'Perguntar' }))
    await user.click(await screen.findByRole('button', { name: /Abrir a nota Foco/ }))
    expect(api.ask).toHaveBeenCalledWith('O que escrevi sobre foco?', 'all')
    expect(open).toHaveBeenCalledWith('n1')
    expect(close).toHaveBeenCalled()
  })

  it('quando nada responde, diz isso e não mostra fontes', async () => {
    api.ask.mockResolvedValue({ status: 'ok', found: false, answer: 'Não encontrei nas suas notas nada que responda isso.', sources: [] })
    const user = userEvent.setup()
    render(<AskDialog onClose={() => undefined} onOpenNote={() => undefined} />)
    await user.type(screen.getByRole('textbox'), 'Qual a capital da Mongólia?')
    await user.click(screen.getByRole('button', { name: 'Perguntar' }))
    expect(await screen.findByText(/Não encontrei nas suas notas/)).toBeTruthy()
    expect(screen.queryByRole('list', { name: 'Notas usadas' })).toBeNull()
  })

  it('não pergunta com a caixa vazia', async () => {
    const user = userEvent.setup()
    render(<AskDialog onClose={() => undefined} onOpenNote={() => undefined} />)
    await user.click(screen.getByRole('button', { name: 'Perguntar' }))
    expect(api.ask).not.toHaveBeenCalled()
    expect(await screen.findByText('Escreva a pergunta.')).toBeTruthy()
  })
})

describe('AiDialog', () => {
  it('tags: só as marcadas vão no aceite e a nota volta atualizada', async () => {
    api.aiPropose.mockResolvedValue({ status: 'ok', action: 'tags', note_id: 'n1', base_hash: 'h1', empty: false, tags: ['estudo', 'foco'] })
    const note = { id: 'n1', body_md: 'novo', content_hash: 'h2', words: 1 }
    api.aiAccept.mockResolvedValue({ status: 'ok', note })
    const applied = vi.fn(); const close = vi.fn()
    const user = userEvent.setup()
    render(<AiDialog noteId="n1" action="tags" onClose={close} onApplied={applied} notify={vi.fn()} />)
    await user.click(await screen.findByRole('checkbox', { name: /#foco/ }))
    await user.click(screen.getByRole('button', { name: 'Acrescentar as marcadas' }))
    expect(api.aiAccept).toHaveBeenCalledWith('n1', 'tags', { base_hash: 'h1', items: ['estudo'] })
    expect(applied).toHaveBeenCalledWith(note)
    expect(close).toHaveBeenCalled()
  })

  it('proposta vazia não oferece aceitar', async () => {
    api.aiPropose.mockResolvedValue({ status: 'ok', action: 'links', note_id: 'n1', base_hash: 'h1', empty: true, links: [] })
    render(<AiDialog noteId="n1" action="links" onClose={() => undefined} onApplied={() => undefined} notify={vi.fn()} />)
    expect(await screen.findByText(/Não achei outras notas/)).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Linkar as marcadas' })).toBeNull()
  })

  it('conflito mostra o aviso e não aplica nem fecha', async () => {
    api.aiPropose.mockResolvedValue({ status: 'ok', action: 'summary', note_id: 'n1', base_hash: 'h1', empty: false, summary: 'Um resumo.' })
    api.aiAccept.mockResolvedValue({ status: 'conflict', message: 'A nota mudou enquanto a IA pensava.' })
    const applied = vi.fn(); const close = vi.fn()
    const user = userEvent.setup()
    render(<AiDialog noteId="n1" action="summary" onClose={close} onApplied={applied} notify={vi.fn()} />)
    await user.click(await screen.findByRole('button', { name: 'Acrescentar o resumo' }))
    expect(await screen.findByText('A nota mudou enquanto a IA pensava.')).toBeTruthy()
    expect(applied).not.toHaveBeenCalled()
    expect(close).not.toHaveBeenCalled()
  })

  it('tarefas: cria na Kaguya só as marcadas', async () => {
    api.aiPropose.mockResolvedValue({ status: 'ok', action: 'tasks', note_id: 'n1', base_hash: 'h1', empty: false, tasks: [{ title: 'Ligar para o contador', due: '2026-12-10' }, { title: 'Revisar plano', due: null }] })
    api.aiAccept.mockResolvedValue({ status: 'ok', created: ['Revisar plano'], failed: [] })
    const user = userEvent.setup()
    render(<AiDialog noteId="n1" action="tasks" onClose={() => undefined} onApplied={() => undefined} notify={vi.fn()} />)
    await user.click(await screen.findByRole('checkbox', { name: /Ligar para o contador/ }))
    await user.click(screen.getByRole('button', { name: 'Criar na Kaguya' }))
    expect(api.aiAccept).toHaveBeenCalledWith('n1', 'tasks', { items: [{ title: 'Revisar plano', due: null }] })
  })
})
