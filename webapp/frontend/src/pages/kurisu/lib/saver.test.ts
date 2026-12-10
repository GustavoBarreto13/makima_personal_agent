import { describe, expect, it, vi } from 'vitest'
import type { WriteResult } from '../../../lib/offlineWrites'
import type { Note, SaveResult } from '../types'
import { NoteSaver, type Outcome } from './saver'

const note = (body: string, hash: string): Note => ({
  id: 'n1', path: 'N.md', folder: '', title: 'N', preview: '', tags: [], pinned: false, words: 1, created_at: null, updated_at: '2026-12-03T10:00:00Z',
  body_md: body, content_hash: hash, frontmatter: {}, outline: [], follow_title: true, people: [], refs: [],
})
const ok = (body: string, hash: string): WriteResult<SaveResult> => ({ queued: false, data: { status: 'ok', note: note(body, hash) } })

function setup(responses: Array<WriteResult<SaveResult> | Error>) {
  const calls: Array<{ text: string; base: string }> = []
  const outcomes: Outcome[] = []
  const save = vi.fn(async (_id: string, text: string, base: string) => {
    calls.push({ text, base })
    const r = responses.shift()
    if (!r) throw new Error('sem resposta combinada')
    if (r instanceof Error) throw r
    return r
  })
  const saver = new NoteSaver({ save, hash: async (t) => `h(${t})`, onOutcome: (_id, o) => outcomes.push(o) })
  saver.open('n1', 'a', 'h0')
  return { saver, calls, outcomes }
}

describe('NoteSaver', () => {
  it('grava o texto novo com o hash que o servidor tinha e passa a usar o devolvido', async () => {
    const { saver, calls } = setup([ok('b', 'h1'), ok('c', 'h2')])
    await saver.submit('n1', 'b')
    await saver.submit('n1', 'c')
    expect(calls).toEqual([{ text: 'b', base: 'h0' }, { text: 'c', base: 'h1' }])
  })

  it('o total de palavras de hoje que vem com a gravação segue no resultado', async () => {
    const r = ok('b', 'h1')
    if (!r.queued) r.data = { ...r.data, status: 'ok', today_words: 412 } as SaveResult
    const { saver, outcomes } = setup([r])
    await saver.submit('n1', 'b')
    expect(outcomes[0]).toMatchObject({ kind: 'saved', today: 412 })
  })

  it('texto igual ao que o servidor já tem não envia nada', async () => {
    const { saver, calls } = setup([])
    await saver.submit('n1', 'a')
    expect(calls).toEqual([])
  })

  it('texto que chega durante um envio espera e só o mais recente é gravado', async () => {
    let release!: () => void
    const gate = new Promise<void>((r) => { release = r })
    const calls: string[] = []
    const saver = new NoteSaver({
      save: async (_id, text) => {
        calls.push(text)
        if (text === 'b') await gate
        return ok(text, `h(${text})`)
      },
      hash: async () => null,
      onOutcome: () => {},
    })
    saver.open('n1', 'a', 'h0')
    const first = saver.submit('n1', 'b')
    await saver.submit('n1', 'c')
    await saver.submit('n1', 'd')
    release()
    await first
    expect(calls).toEqual(['b', 'd'])
  })

  it('gravação que foi para a fila offline prevê o hash e a próxima sai com ele', async () => {
    const { saver, calls, outcomes } = setup([{ queued: true }, ok('c', 'h2')])
    await saver.submit('n1', 'b')
    await saver.submit('n1', 'c')
    expect(outcomes[0]).toEqual({ kind: 'queued' })
    expect(calls[1]).toEqual({ text: 'c', base: 'h(b)' })
  })

  it('conflito: avisa com a cópia e passa a tratar a versão do servidor como a atual', async () => {
    const copy = { ...note('mine', 'hc'), id: 'copy' }
    const { saver, calls, outcomes } = setup([
      { queued: false, data: { status: 'conflict', copy, note: note('server', 'hs') } },
      ok('server2', 'h3'),
    ])
    await saver.submit('n1', 'mine')
    expect(outcomes[0]).toMatchObject({ kind: 'conflict', copy: { id: 'copy' } })
    await saver.submit('n1', 'server2')
    expect(calls[1].base).toBe('hs')
  })

  it('erro avisa a tela e deixa tentar de novo com o mesmo hash', async () => {
    const { saver, calls, outcomes } = setup([new Error('sem rede'), ok('b', 'h1')])
    await saver.submit('n1', 'b')
    expect(outcomes[0]).toEqual({ kind: 'error', message: 'sem rede' })
    await saver.submit('n1', 'b')
    expect(calls.map((c) => c.base)).toEqual(['h0', 'h0'])
  })

  it('isDirty: texto diferente do servidor é pendente; igual não', async () => {
    const { saver } = setup([ok('b', 'h1')])
    expect(saver.isDirty('n1', 'a')).toBe(false)
    expect(saver.isDirty('n1', 'b')).toBe(true)
    await saver.submit('n1', 'b')
    expect(saver.isDirty('n1', 'b')).toBe(false)
  })
})
