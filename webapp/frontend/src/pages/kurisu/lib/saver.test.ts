import { describe, expect, it, vi } from 'vitest'
import type { WriteResult } from '../../../lib/offlineWrites'
import type { Note, SaveResult } from '../types'
import { NoteSaver, type Outcome, type PropertyMark } from './saver'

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
  it('a edição de propriedade vai marcada, recebe o registro do Desfazer e não marca a gravação seguinte', async () => {
    const flags: boolean[] = []
    const replies = [new Error('sem rede'), { ...ok('b', 'h1'), data: { status: 'ok', note: note('b', 'h1'), undo_id: 7 } } as WriteResult<SaveResult>, ok('c', 'h2')]
    const saver = new NoteSaver({
      save: async (_id, _text, _base, properties) => { flags.push(properties); const r = replies.shift()!; if (r instanceof Error) throw r; return r },
      hash: async () => null, onOutcome: () => {},
    })
    saver.open('n1', 'a', 'h0')
    const mark: PropertyMark = {}
    await saver.submit('n1', 'b', undefined, mark)
    expect(mark.undoId).toBeUndefined()
    await saver.submit('n1', 'b') // tentar de novo: a marca não se perdeu com a falha
    expect(mark.undoId).toBe(7)
    await saver.submit('n1', 'c')
    expect(flags).toEqual([true, true, false])
  })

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
    // Quem espera a gravação só segue quando o texto mais novo está salvo, então aqui ninguém espera antes de liberar.
    void saver.submit('n1', 'c')
    const last = saver.submit('n1', 'd')
    release()
    await Promise.all([first, last])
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

describe('NoteSaver — abas (spec 090)', () => {
  it('falha guarda o rascunho; ler a nota de novo não o troca, e tentar de novo grava', async () => {
    const { saver, calls } = setup([new Error('500'), ok('b', 'h1')])
    await saver.submit('n1', 'b')
    expect(saver.status('n1')).toBe('error')
    expect(saver.hasUnsaved()).toBe(true)
    expect(saver.reconcile('n1', 'outro', 'h9', 'b', saver.rev('n1'))).toBe('keep')
    await saver.submit('n1', 'b')
    expect(saver.status('n1')).toBe('saved')
    expect(calls[1]).toEqual({ text: 'b', base: 'h0' })
  })

  it('leitura pedida antes de uma gravação chega velha e é ignorada; sem nada daqui, a do servidor vale', async () => {
    const { saver } = setup([ok('b', 'h1')])
    const rev = saver.rev('n1')
    await saver.submit('n1', 'b')
    expect(saver.reconcile('n1', 'a', 'h0', 'b', rev)).toBe('keep')
    expect(saver.hashOf('n1')).toBe('h1')
    expect(saver.reconcile('n1', 'c', 'h2', 'b digitando', saver.rev('n1'))).toBe('keep')
    expect(saver.reconcile('n1', 'c', 'h2', 'b', saver.rev('n1'))).toBe('replace')
  })

  it('conflito: o que foi digitado durante o envio também vai para a cópia', async () => {
    let screen = 'b'
    const calls: Array<[string, string, string]> = []
    const outcomes: Outcome[] = []
    const saver = new NoteSaver({
      save: async (id, text, base) => {
        calls.push([id, text, base])
        if (id === 'copia') return ok(text, 'x')
        screen = 'b e mais'
        return { queued: false, data: { status: 'conflict', copy: { ...note('', ''), id: 'copia' }, note: note('servidor', 'h5'), message: '' } }
      },
      hash: async (t) => `h(${t})`, onOutcome: (_id, o) => outcomes.push(o), latest: () => screen,
    })
    saver.open('n1', 'a', 'h0')
    await saver.submit('n1', 'b')
    expect(calls).toEqual([['n1', 'b', 'h0'], ['copia', 'b e mais', 'h(b)']])
    expect(outcomes.map((o) => o.kind)).toEqual(['conflict'])
    expect(saver.hashOf('n1')).toBe('h5')
  })
})

describe('NoteSaver — versões (spec 090)', () => {
  const conflict = (server: string, hash: string): WriteResult<SaveResult> => ({ queued: false, data: { status: 'conflict', copy: { ...note('', ''), id: 'copia' }, note: note(server, hash), message: '' } as SaveResult })

  it('conflito com o texto da tela inválido: a cópia não o recebe e ele continua como rascunho, com o hash antigo', async () => {
    let screen = 'ok'
    const calls: Array<[string, string, string]> = []
    const outcomes: Outcome[] = []
    const saver = new NoteSaver({
      save: async (id, text, base) => { calls.push([id, text, base]); if (calls.length === 1) screen = 'quebrado'; return conflict('servidor', 'h5') },
      hash: async (t) => `h(${t})`, onOutcome: (_id, o) => outcomes.push(o), latest: () => screen,
      validate: (_a, t) => (t === 'quebrado' ? 'Revise' : undefined),
    })
    saver.open('n1', 'a', 'h0')
    await saver.submit('n1', 'ok')
    expect(calls).toEqual([['n1', 'ok', 'h0']])
    expect(outcomes).toEqual([{ kind: 'error', message: 'Revise' }])
    expect(saver.status('n1')).toBe('error')
    expect(saver.textOf('n1')).toBe('quebrado')
    screen = 'corrigido'
    await saver.submit('n1', 'corrigido')
    expect(calls[1]).toEqual(['n1', 'corrigido', 'h0'])
    expect(outcomes.at(-1)).toMatchObject({ kind: 'conflict' })
  })

  it('texto feito sobre uma versão que já saiu vai com o hash dela; o que a cópia já guarda não vai de novo', async () => {
    const { saver, calls, outcomes } = setup([conflict('servidor', 'h5'), conflict('servidor', 'h5'), ok('novo', 'h6')])
    const old = saver.version('n1')
    await saver.submit('n1', 'b', old)
    expect(saver.version('n1')).not.toBe(old)
    await saver.submit('n1', 'b', old)
    expect(calls).toHaveLength(1)
    await saver.submit('n1', 'b tarde', old)
    expect(calls[1]).toEqual({ text: 'b tarde', base: 'h0' })
    expect(outcomes.at(-1)).toMatchObject({ kind: 'copied', copy: { id: 'copia' } })
    expect(saver.textOf('n1')).toBe('servidor')
    await saver.submit('n1', 'novo', saver.version('n1'))
    expect(calls[2]).toEqual({ text: 'novo', base: 'h5' })
  })

  it('texto atrasado que não chegou ao servidor fica guardado e sai na próxima tentativa', async () => {
    const { saver, calls } = setup([conflict('servidor', 'h5'), new Error('500'), conflict('servidor', 'h5')])
    const old = saver.version('n1')
    await saver.submit('n1', 'b', old)
    await saver.submit('n1', 'b tarde', old)
    expect(saver.status('n1')).toBe('error')
    expect(saver.hasUnsaved()).toBe(true)
    await saver.submit('n1', 'servidor')
    expect(calls[2]).toEqual({ text: 'b tarde', base: 'h0' })
    expect(saver.status('n1')).toBe('saved')
  })

  it('adotar o texto do servidor só vale sem nada pendente aqui', async () => {
    const { saver } = setup([new Error('500'), { queued: true }])
    await saver.submit('n1', 'b')
    expect(saver.adopt('n1', 'do servidor', 'h9', 'b')).toBe('keep')
    expect([saver.textOf('n1'), saver.hashOf('n1')]).toEqual(['b', 'h0'])
    await saver.submit('n1', 'b')
    expect(saver.adopt('n1', 'do servidor', 'h9', 'b')).toBe('keep')
    saver.synced()
    expect(saver.adopt('n1', 'do servidor', 'h9', 'b digitando')).toBe('keep')
    const before = saver.version('n1')
    expect(saver.adopt('n1', 'b', 'h9', 'b')).toBe('replace')
    expect(saver.version('n1')).toBe(before)
    expect(saver.adopt('n1', 'do servidor', 'h10', 'b')).toBe('replace')
    expect(saver.version('n1')).not.toBe(before)
  })
})
