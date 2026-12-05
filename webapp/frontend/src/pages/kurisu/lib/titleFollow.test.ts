import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { TITLE_IDLE_MS, TitleFollower } from './titleFollow'

describe('TitleFollower', () => {
  beforeEach(() => { vi.useFakeTimers() })
  afterEach(() => { vi.useRealTimers() })

  it('digitar não renomeia a cada tecla: só depois de 2,5 s parado', async () => {
    const run = vi.fn(async () => {})
    const f = new TitleFollower(run)
    for (const t of ['# P', '# Pl', '# Plano']) { f.edit(t); await vi.advanceTimersByTimeAsync(300) }
    expect(run).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(TITLE_IDLE_MS)
    expect(run).toHaveBeenCalledTimes(1)
  })

  it('sair da linha do título assenta na hora', () => {
    const run = vi.fn(async () => {})
    const f = new TitleFollower(run)
    f.edit('# Plano')
    f.move('# Plano') // ainda no título
    expect(run).not.toHaveBeenCalled()
    f.move('texto da nota')
    expect(run).toHaveBeenCalledTimes(1)
  })

  it('mover o cursor sem ter editado o título não faz nada', () => {
    const run = vi.fn(async () => {})
    const f = new TitleFollower(run)
    f.edit('um parágrafo qualquer')
    f.move('outro')
    expect(run).not.toHaveBeenCalled()
  })

  it('perder o foco ou trocar de nota assenta; sem edição, não chama', () => {
    const run = vi.fn(async () => {})
    const f = new TitleFollower(run)
    f.settle()
    expect(run).not.toHaveBeenCalled()
    f.edit('texto')
    f.settle()
    expect(run).toHaveBeenCalledTimes(1)
  })

  it('nunca roda duas vezes ao mesmo tempo: o que chegou no meio vira uma segunda rodada', async () => {
    let release: () => void = () => {}
    const run = vi.fn(() => new Promise<void>((r) => { release = r }))
    const f = new TitleFollower(run)
    f.edit('# A'); f.settle()
    f.edit('# AB'); f.settle()
    expect(run).toHaveBeenCalledTimes(1)
    release()
    await vi.advanceTimersByTimeAsync(0)
    expect(run).toHaveBeenCalledTimes(2)
  })

  it('falha ao sincronizar não derruba nada', async () => {
    const f = new TitleFollower(async () => { throw new Error('rede') })
    f.edit('# A'); f.settle()
    await vi.advanceTimersByTimeAsync(0)
    f.edit('# B'); f.settle() // ainda funciona
  })
})
