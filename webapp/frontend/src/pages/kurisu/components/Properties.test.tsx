// @vitest-environment jsdom
import { useState } from 'react'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { applyTextEdits, type TextEdit } from '../lib/frontmatter'
import { Properties } from './Properties'

const initial = '---\nordem: 4\natualizado: 2026-12-19\nagente: frieren\n---\n# Nota'
afterEach(cleanup)

function setup(start = initial, startAdding = false) {
  const onEdit = vi.fn()
  function Harness() {
    const [markdown, setMarkdown] = useState(start)
    const [source, setSource] = useState(false)
    const [collapsed, setCollapsed] = useState(false)
    const [adding, setAdding] = useState(startAdding)
    return <>
      <Properties {...{ markdown, source, collapsed, adding }} onSourceChange={setSource}
        onCollapsedChange={setCollapsed} onAddingChange={setAdding}
        onEdit={(expected: string, edits: readonly TextEdit[]) => { onEdit(expected, edits); setMarkdown(applyTextEdits(expected, edits)) }} />
      <output data-testid="markdown">{markdown}</output>
    </>
  }
  render(<Harness />)
  return { onEdit, user: userEvent.setup(), current: () => screen.getByTestId('markdown').textContent }
}

describe('Propriedades da nota', () => {
  it('valor recusado continua no campo depois de sair da nota e voltar', async () => {
    const user = userEvent.setup()
    const draft = { key: '', value: '', fields: new Map() }
    const nada = () => {}
    const panel = <Properties markdown={initial} source={false} collapsed={false} adding={false} draft={draft} onSourceChange={nada} onCollapsedChange={nada} onAddingChange={nada} onEdit={nada} />
    const first = render(panel)
    const field = () => screen.getByRole<HTMLInputElement>('textbox', { name: 'Valor de atualizado' })
    await user.clear(field()); await user.type(field(), '99/99/2026{Enter}')
    expect(field().getAttribute('aria-invalid')).toBe('true')
    first.unmount()
    render(panel)
    expect(field().value).toBe('99/99/2026')
    expect(screen.getByRole('alert').textContent).toContain('ainda não foi salvo')
    await user.type(field(), '{Escape}')
    expect(field().value).toBe('19/12/2026')
    expect(draft.fields.size).toBe(0)
  })

  it('recolhe e abre fonte sem gravar, exibe data civil e protege vínculo', async () => {
    const { user, onEdit } = setup()
    const date = screen.getByRole<HTMLInputElement>('textbox', { name: 'Valor de atualizado' })
    expect(date.value).toBe('19/12/2026')
    expect(screen.getByRole<HTMLInputElement>('textbox', { name: 'Valor de agente' }).readOnly).toBe(true)
    expect(screen.queryByRole('button', { name: 'Remover agente' })).toBeNull()
    await user.click(screen.getByRole('button', { name: 'Propriedades' }))
    expect(screen.queryByRole('textbox', { name: 'Valor de atualizado' })).toBeNull()
    await user.click(screen.getByRole('button', { name: 'Alternar fonte YAML' }))
    expect(screen.getByRole('button', { name: 'Alternar fonte YAML' }).getAttribute('aria-pressed')).toBe('true')
    expect(onEdit).not.toHaveBeenCalled()
  })

  it('confirma uma edição por Enter, avança por Tab e cancela com Esc', async () => {
    const { user, onEdit, current } = setup()
    const number = screen.getByRole('textbox', { name: 'Valor de ordem' })
    await user.clear(number)
    await user.type(number, '5{Enter}')
    expect(onEdit).toHaveBeenCalledTimes(1)
    expect(current()).toBe(initial.replace('4', '5'))
    await user.clear(number)
    await user.type(number, '6{Escape}')
    await user.tab()
    expect(onEdit).toHaveBeenCalledTimes(1)
    expect((number as HTMLInputElement).value).toBe('5')
    await user.clear(number)
    await user.type(number, '7')
    await user.tab()
    expect(onEdit).toHaveBeenCalledTimes(2)
    expect(current()).toContain('ordem: 7')
  })

  it('exibe erro de duplicata junto ao nome sem perder o rascunho', async () => {
    const { user, onEdit } = setup()
    const input = screen.getByRole<HTMLInputElement>('textbox', { name: 'Nome de ordem' })
    await user.clear(input)
    await user.type(input, 'atualizado{Enter}')
    expect(screen.getByRole('alert').textContent).toContain('Já existe')
    expect(input.getAttribute('aria-invalid')).toBe('true')
    expect(input.value).toBe('atualizado')
    expect(onEdit).not.toHaveBeenCalled()
  })

  it('mantém o foco na linha quando Tab confirma um novo nome', async () => {
    const { user, current } = setup()
    const input = screen.getByRole('textbox', { name: 'Nome de ordem' })
    await user.clear(input)
    await user.type(input, 'prioridade')
    await user.tab()
    expect(current()).toContain('prioridade: 4')
    expect(document.activeElement).toBe(screen.getByRole('textbox', { name: 'Valor de prioridade' }))
  })

  it('adiciona a primeira propriedade por ordem do menu e remove em uma operação', async () => {
    const absent = setup('# Nota')
    expect(screen.queryByRole('region')).toBeNull()
    expect(absent.onEdit).not.toHaveBeenCalled()
    cleanup()
    const { user, onEdit, current } = setup('# Nota', true)
    await user.type(screen.getByRole('textbox', { name: 'Nome da nova propriedade' }), 'ordem{Enter}')
    await user.type(screen.getByRole('textbox', { name: 'Valor da nova propriedade' }), '4{Enter}')
    expect(current()).toBe('---\nordem: 4\n---\n# Nota')
    expect(onEdit).toHaveBeenCalledTimes(1)
    await user.click(screen.getByRole('button', { name: 'Remover ordem' }))
    expect(current()).toBe('# Nota')
    expect(onEdit).toHaveBeenCalledTimes(2)
  })

  it('reordena com setas e arraste', async () => {
    const { user, onEdit, current } = setup()
    const handle = screen.getByRole('button', { name: 'Reordenar ordem com as setas' })
    handle.focus()
    await user.keyboard('{ArrowDown}')
    expect(current()).toContain('atualizado: 2026-12-19\nordem: 4')
    const dataTransfer = { effectAllowed: '', setData: vi.fn() }
    fireEvent.dragStart(handle, { dataTransfer })
    const target = screen.getByRole('textbox', { name: 'Nome de atualizado' })
    fireEvent.dragOver(target, { dataTransfer })
    fireEvent.drop(target, { dataTransfer })
    expect(current()).toBe(initial)
    expect(onEdit).toHaveBeenCalledTimes(2)
  })

  it('mantém a fonte disponível com bloco inválido e bloqueia retorno ao formulário', async () => {
    const { user, onEdit } = setup('---\na: 1\na: 2\n---\n# Nota')
    const source = screen.getByRole('button', { name: 'Alternar fonte YAML' })
    expect(screen.getByRole('alert').textContent).toContain('Revise o YAML')
    await user.click(source)
    expect(source.getAttribute('aria-pressed')).toBe('true')
    await user.click(source)
    expect(source.getAttribute('aria-pressed')).toBe('true')
    expect(onEdit).not.toHaveBeenCalled()
  })
})
