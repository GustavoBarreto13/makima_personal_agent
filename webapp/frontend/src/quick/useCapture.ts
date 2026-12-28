// Estado do campo de registro: o texto, o que o servidor entendeu, o que a pessoa corrigiu e o salvar.
//
//   - Digitar nunca grava: meio segundo depois da última letra aparece só a prévia.
//   - Cada registro tem um id. Toque duplo, reenvio e resposta perdida usam o mesmo id, e o servidor grava uma vez só.
//   - Tudo o que foi escrito fica num rascunho no aparelho até ser salvo ou apagado.

import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError } from '../lib/api'
import { clearDraft, readDraft, saveDraft } from '../lib/drafts'
import { friendly, newId, saveCapture } from './actions'
import { draftOf, fieldsOf, isKind, keepHand, missingOf, offlinePreview, type Draft, type Hand } from './model'
import { quickApi, type CommitBody } from './quickApi'
import type { Kind, Preview } from './types'

/** Espera depois da última letra antes de pedir a prévia. */
const PAUSE_MS = 500
/** Enter só salva se a prévia já estava à vista há este tempo: quem aperta Enter para "entender" não salva sem ver. */
const SEEN_MS = 400

/** Tentativa de salvar que ainda não teve resposta certa. `payload` diz se a pessoa mudou algo desde então. */
interface Attempt { id: string; payload: string }
interface Stored { text: string; hand: Hand; attempt: Attempt | null }

export type EditField = 'kind' | 'title' | 'valor' | 'categoria' | 'source' | 'data'

export function useCapture({ name, seed, onSaved }: { name: string; seed?: { text?: string; kind?: Kind }; onSaved?: () => void }) {
  // Começa pelo rascunho guardado; o que veio de quem abriu o painel (`seed`) vale por cima.
  const [start] = useState<Stored>(() => {
    const kept = readDraft<Stored>(name)
    if (seed?.text) return { text: seed.text, hand: seed.kind ? { kind: seed.kind } : {}, attempt: null }
    return { text: kept?.text ?? '', hand: { ...kept?.hand, ...(seed?.kind ? { kind: seed.kind } : {}) }, attempt: kept?.attempt ?? null }
  })
  const [text, setText] = useState(start.text)
  const [hand, setHand] = useState<Hand>(start.hand)
  // A prévia lembra de qual texto saiu: se o texto já mudou, ela está velha e não pode ser salva.
  const [seen, setSeen] = useState<{ preview: Preview; text: string; offline?: boolean } | null>(null)
  const [reading, setReading] = useState(false) // o servidor está lendo a frase
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [editing, setEditing] = useState<EditField | null>(null) // informação aberta para corrigir
  const [linked, setLinked] = useState<string[]>([]) // contatos sugeridos que a pessoa confirmou

  const attempt = useRef(start.attempt)
  const lock = useRef(false) // trava do toque duplo: vale na hora, antes de o botão ser desativado
  const turn = useRef(0) // só a resposta do pedido mais novo vale
  const shownAt = useRef(0)
  const latest = useRef({ text, hand, seen })
  latest.current = { text, hand, seen }

  const store = useCallback(() => {
    const { text: t, hand: h } = latest.current
    if (t.trim() || h.title || h.valor) saveDraft(name, { text: t, hand: h, attempt: attempt.current } satisfies Stored)
    else clearDraft(name)
  }, [name])
  useEffect(store, [text, hand, store])

  /** Pede a prévia do texto de agora. */
  const understand = useCallback(async () => {
    const mine = ++turn.current
    const said = latest.current.text
    setReading(true)
    let preview: Preview
    let offline = false
    try {
      preview = await quickApi.parse(said)
    } catch (e) {
      if (mine !== turn.current) return
      if (e instanceof ApiError) { setReading(false); setError(friendly(e, 'Não consegui ler a frase agora. Tente de novo.')); return }
      // Sem internet dá para guardar mesmo assim: a pessoa diz o que é.
      preview = offlinePreview(said)
      offline = true
    }
    if (mine !== turn.current) return
    setReading(false)
    setError('')
    setHand((h) => keepHand(h, latest.current.seen?.preview ?? null, preview))
    if (!latest.current.seen || latest.current.seen.preview.kind !== preview.kind) shownAt.current = Date.now()
    setSeen({ preview, text: said, offline })
  }, [])

  useEffect(() => {
    if (!text.trim()) {
      // Texto apagado: sobra só o tipo escolhido (se houver), para a pessoa continuar de onde estava.
      turn.current++
      setReading(false)
      setHand((h) => (Object.keys(h).length > (h.kind ? 1 : 0) ? (h.kind ? { kind: h.kind } : {}) : h))
      // Com o tipo escolhido e nada escrito, a leitura vazia traz as contas e categorias para os seletores.
      if (hand.kind) void understand()
      else setSeen(null)
      return
    }
    if (latest.current.seen?.text === text) return
    const t = setTimeout(() => void understand(), PAUSE_MS)
    return () => clearTimeout(t)
  }, [text, hand.kind, understand])

  const preview = seen?.preview ?? null
  const stale = !!text.trim() && seen?.text !== text
  // Ação direta em outro agente (diário, foco, busca…): não há rascunho a salvar aqui.
  const action = preview?.kind === 'action' && !hand.kind && text.trim() ? preview : null
  // Dúvida: pergunta antes de mostrar o que vai ser salvo.
  const question = preview && !action && !hand.kind && text.trim() && preview.choices.length ? preview : null
  const draft: Draft | null = question ? null : hand.kind || (preview && isKind(preview.kind)) ? draftOf(preview, text, hand) : null

  /** Volta ao começo. Devolve o que havia, para o Desfazer do "Apagar". */
  const reset = useCallback((): (() => void) => {
    const before = { ...latest.current, attempt: attempt.current }
    turn.current++
    attempt.current = null
    setText(''); setHand({}); setSeen(null); setError(''); setEditing(null); setReading(false); setLinked([])
    return () => { attempt.current = before.attempt; setText(before.text); setHand(before.hand); setSeen(before.seen) }
  }, [])

  const patch = (p: Hand) => { setHand((h) => ({ ...h, ...p })); setError('') }

  const people = [...(preview?.people ?? []), ...(preview?.contacts ?? []).filter((p) => linked.includes(p.id))]

  const save = async () => {
    if (lock.current || !draft || stale) return
    const missing = missingOf(draft, preview?.options.accounts.length ?? 0)
    if (missing) {
      setError(missing.ask)
      if (missing.field !== 'body') setEditing(missing.field)
      return
    }
    lock.current = true
    setSaving(true)
    setError('')
    const body: CommitBody = { kind: draft.kind, fields: fieldsOf(draft), person_ids: draft.kind === 'note' ? [] : people.map((p) => p.id) }
    const payload = JSON.stringify(body)
    try {
      // A tentativa anterior pode ter gravado sem avisar. Se a pessoa mudou algo desde então, aquela sai antes de esta entrar.
      if (attempt.current && attempt.current.payload !== payload) { await quickApi.undo(attempt.current.id); attempt.current = null }
      attempt.current ??= { id: newId(), payload }
      store() // o id vai para o disco antes do envio: se o app fechar no meio, a próxima tentativa usa o mesmo
      await saveCapture(attempt.current.id, body)
      const next = preview?.rest
      reset()
      // O segundo pedido da linha ocupa o campo, com a própria prévia e o próprio Desfazer.
      if (next) { setText(next); return }
      clearDraft(name)
      onSaved?.()
    } catch (e) {
      // Recusa clara do servidor (4xx): nada foi gravado, a próxima tentativa é um registro novo.
      if (e instanceof ApiError && e.status < 500 && e.status !== 408 && e.status !== 429) attempt.current = null
      setError(friendly(e, 'Não deu para salvar. O que você escreveu continua aqui; tente de novo.'))
    } finally {
      lock.current = false
      setSaving(false)
    }
  }

  /** Enter: adianta a prévia; com ela já à vista, salva. */
  const enter = () => {
    if (!text.trim() && !draft) return
    if (stale) void understand()
    else if (Date.now() - shownAt.current > SEEN_MS) void save()
  }

  /** Troca só o rascunho guardado: o que já foi salvo não volta se o painel fechar no meio. */
  const keep = useCallback((rest: string) => { if (rest) saveDraft(name, { text: rest, hand: {}, attempt: null } satisfies Stored); else clearDraft(name) }, [name])

  return {
    // Vários pedidos na frase. Com o tipo escolhido à mão, vale o caminho de um pedido só.
    items: !stale && !hand.kind && text.trim() ? preview?.items : undefined, keep,
    text, setText, draft, question, action, stale, understand, setError, rest: preview?.rest ?? '',
    contacts: draft?.kind === 'task' ? (preview?.contacts ?? []).filter((p) => !linked.includes(p.id)) : [],
    link: (id: string) => setLinked((l) => [...l, id]), offline: !!seen?.offline, options: preview?.options ?? { categories: [], accounts: [] },
    people, warnings: preview?.warnings ?? [], reading, saving, error, editing, setEditing, patch, reset, save, enter,
    ready: !!draft && !stale && !saving,
  }
}
