import { createHash } from 'node:crypto'
import { describe, expect, it, vi } from 'vitest'
import type { WriteResult } from '../../../lib/offlineWrites'
import type { Note, SaveResult } from '../types'
import { sha256Hex } from './hash'
import { NoteSaver, STALE_BASE, type Outcome, type PropertyMark } from './saver'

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

  it('nota CRLF: a fila offline e a cópia de conflito levam o texto com as mesmas quebras, e o hash é o dele', async () => {
    const [one, two, three] = ['a', 'b', 'c'].map((t) => `# T\r\n${t}\r\n`)
    const conflict = { queued: false, data: { status: 'conflict', copy: { id: 'c1' }, note: note('servidor\r\n', 'hs') } } as unknown as WriteResult<SaveResult>
    const replies: WriteResult<SaveResult>[] = [{ queued: true }, conflict]
    const calls: Array<{ text: string; base: string }> = []
    const saver = new NoteSaver({ save: async (_id, text, base) => { calls.push({ text, base }); return replies.shift()! }, hash: sha256Hex, onOutcome: () => {} })
    saver.open('n1', one, 'h0')
    await saver.submit('n1', two)
    await saver.submit('n1', three)
    expect(calls).toEqual([{ text: two, base: 'h0' }, { text: three, base: createHash('sha256').update(two).digest('hex') }])
    expect(saver.textOf('n1')).toBe('servidor\r\n')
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

  it('texto feito sobre uma versão que já saiu nunca vai com um hash que o servidor aceite; o que a cópia já guarda não vai de novo', async () => {
    const { saver, calls, outcomes } = setup([conflict('servidor', 'h5'), conflict('servidor', 'h5'), ok('novo', 'h6')])
    const old = saver.version('n1')
    await saver.submit('n1', 'b', old)
    expect(saver.version('n1')).not.toBe(old)
    await saver.submit('n1', 'b', old)
    expect(calls).toHaveLength(1)
    await saver.submit('n1', 'b tarde', old)
    expect(calls[1]).toEqual({ text: 'b tarde', base: STALE_BASE })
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
    expect(calls[2]).toEqual({ text: 'b tarde', base: STALE_BASE })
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

// Servidor que segue a regra do de verdade: o hash vem só do conteúdo (texto que volta ao que era volta ao mesmo hash),
// `base_hash` vazio é recusado com 422 e cada gravação de propriedade ganha um registro próprio no Desfazer.
function fakeServer(first: string) {
  const s = {
    body: first, copies: [] as string[], undo: [] as Array<{ id: number; before: string; after: string }>, offline: false, refuse: null as string | null, gate: Promise.resolve(),
    save: async (id: string, text: string, base: string, properties: boolean): Promise<WriteResult<SaveResult>> => {
      await s.gate
      if (s.offline) throw new Error('sem rede')
      if (!base) throw Object.assign(new Error('Informe o base_hash'), { status: 422 })
      if (text === s.refuse) throw Object.assign(new Error('Texto recusado'), { status: 422 })
      if (id !== 'n1' || (base !== `h(${s.body})` && text !== s.body)) {
        s.copies.push(text)
        return { queued: false, data: { status: 'conflict', copy: { ...note(text, `h(${text})`), id: `copia${s.copies.length}` }, note: note(s.body, `h(${s.body})`), message: '' } as SaveResult }
      }
      const undo_id = properties ? s.undo.push({ id: s.undo.length + 1, before: s.body, after: text }) : null
      s.body = text
      return { queued: false, data: { status: 'ok', note: note(text, `h(${text})`), undo_id } as SaveResult }
    },
  }
  const outcomes: Outcome[] = []
  const saver = new NoteSaver({ save: s.save, hash: async (t) => `h(${t})`, onOutcome: (_id, o) => outcomes.push(o) })
  saver.open('n1', first, `h(${first})`)
  const adopt = (text: string) => { s.body = text; expect(saver.adopt('n1', text, `h(${text})`, saver.textOf('n1'))).toBe('replace') }
  return { s, saver, outcomes, adopt }
}

describe('NoteSaver — a versão é uma sequência, não o conteúdo (spec 090)', () => {
  it('texto atrasado vira cópia mesmo quando a nota voltou ao conteúdo em que ele nasceu', async () => {
    const { s, saver, outcomes, adopt } = fakeServer('A')
    const old = saver.version('n1')
    adopt('R')
    adopt('A')
    await saver.submit('n1', 'A com imagem', old)
    expect(s.body).toBe('A')
    expect(s.copies).toEqual(['A com imagem'])
    expect(outcomes.at(-1)).toMatchObject({ kind: 'copied', copy: { id: 'copia1' } })
    expect(saver.textOf('n1')).toBe('A')
  })

  it('texto atrasado de muitas versões atrás também vira uma cópia, uma vez só', async () => {
    const { s, saver, adopt } = fakeServer('A')
    const old = saver.version('n1')
    for (const text of ['B', 'C', 'D', 'E', 'F', 'G']) adopt(text)
    await saver.submit('n1', 'A com imagem', old)
    await saver.submit('n1', 'A com imagem', old)
    expect(s.copies).toEqual(['A com imagem'])
    expect(s.body).toBe('G')
    expect(saver.status('n1')).toBe('saved')
  })

  it('conflito sem hash no navegador: o que foi digitado durante o envio ainda chega a uma cópia', async () => {
    const { s } = fakeServer('servidor')
    const saver = new NoteSaver({ save: s.save, hash: async () => null, onOutcome: () => {}, latest: () => 'meu e mais' })
    saver.open('n1', 'velho', 'h(velho)')
    await saver.submit('n1', 'meu')
    expect(s.copies.at(-1)).toBe('meu e mais')
    expect(s.body).toBe('servidor')
    expect(saver.status('n1')).toBe('saved')
  })
})

describe('NoteSaver — uma etapa por edição de propriedade (spec 090)', () => {
  const slow = () => {
    const all = fakeServer('p=1 q=1')
    let release!: () => void
    all.s.gate = new Promise<void>((r) => { release = r })
    return { ...all, release }
  }

  it('duas propriedades editadas com o corpo ainda subindo ganham registros separados', async () => {
    const { s, saver, release } = slow()
    const [p, q]: PropertyMark[] = [{}, {}]
    void saver.submit('n1', 'p=1 q=1 corpo')
    void saver.submit('n1', 'p=2 q=1 corpo', undefined, p)
    void saver.submit('n1', 'p=2 q=2 corpo', undefined, q)
    expect(saver.textOf('n1')).toBe('p=2 q=2 corpo')
    release()
    await saver.idle('n1')
    expect([p.undoId, q.undoId]).toEqual([1, 2])
    expect(s.undo).toEqual([
      { id: 1, before: 'p=1 q=1 corpo', after: 'p=2 q=1 corpo' },
      { id: 2, before: 'p=2 q=1 corpo', after: 'p=2 q=2 corpo' },
    ])
    expect(s.body).toBe('p=2 q=2 corpo')
  })

  it('o que se digita depois da propriedade não entra no registro dela', async () => {
    const { s, saver, release } = slow()
    const p: PropertyMark = {}
    void saver.submit('n1', 'p=2 q=1', undefined, p)
    void saver.submit('n1', 'p=2 q=1 cor')
    void saver.submit('n1', 'p=2 q=1 corpo')
    release()
    await saver.idle('n1')
    expect(s.undo).toEqual([{ id: 1, before: 'p=1 q=1', after: 'p=2 q=1' }])
    expect(s.body).toBe('p=2 q=1 corpo')
  })

  it('sem rede as etapas esperam na ordem e, na nova tentativa, cada uma ganha o seu registro', async () => {
    const { s, saver } = fakeServer('p=1 q=1')
    const [p, q]: PropertyMark[] = [{}, {}]
    s.offline = true
    await saver.submit('n1', 'p=2 q=1', undefined, p)
    await saver.submit('n1', 'p=2 q=2', undefined, q)
    expect(saver.status('n1')).toBe('error')
    expect(saver.textOf('n1')).toBe('p=2 q=2')
    s.offline = false
    await saver.submit('n1', 'p=2 q=2')
    expect([p.undoId, q.undoId]).toEqual([1, 2])
    expect(s.body).toBe('p=2 q=2')
    expect(saver.status('n1')).toBe('saved')
  })

  it('desfazer aqui a segunda, ainda na fila, deixa só a primeira', async () => {
    const { s, saver, release } = slow()
    const [p, q]: PropertyMark[] = [{}, {}]
    void saver.submit('n1', 'p=1 q=1 corpo')
    void saver.submit('n1', 'p=2 q=1 corpo', undefined, p)
    void saver.submit('n1', 'p=2 q=2 corpo', undefined, q)
    void saver.submit('n1', 'p=2 q=1 corpo')
    release()
    await saver.idle('n1')
    expect(s.body).toBe('p=2 q=1 corpo')
    expect(s.undo).toHaveLength(1)
    expect(q.undoId).toBeUndefined()
  })

  it('etapa que o servidor recusa de vez não prende o texto mais novo', async () => {
    const { s, saver, release } = slow()
    s.refuse = 'p=9 q=1'
    void saver.submit('n1', 'p=9 q=1', undefined, {})
    void saver.submit('n1', 'p=3 q=1')
    release()
    await saver.idle('n1')
    expect(s.body).toBe('p=3 q=1')
    expect(saver.status('n1')).toBe('saved')
  })
})
