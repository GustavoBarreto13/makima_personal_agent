import { useCallback, useEffect, useRef, useState } from 'react'
import { dismissToast, toast } from '../../../design'
import { ApiError } from '../../../lib/api'
import { cardsApi, type Item, type Mode, type Preferences, type Queue, type Review } from './api/cardsApi'
import { exclusive as oneAtATime, forgetReviews, offerUndo, onUndone, settled, track, useUndo, type Action } from './undo'
import { readLocalData } from './offline/cardsDb'
import { disconnected, networkFailure, offlineCards } from './offline/runtime'
import { buildStudyQueue } from './offline/studyQueue'

const message = 'Não foi possível salvar. Tente novamente.'
const answeredElsewhere = 'Este card já foi respondido em outro lugar, está tudo certo. Vamos seguir com a fila atualizada.'
const lostUndo = 'Este card já foi respondido em outro lugar, está tudo certo. A sua resposta anterior a ele não pode mais ser desfeita por aqui.'

/** Diz se o servidor recusou a revisão porque o card já foi respondido em outra aba ou aparelho (HTTP 409). */
const isConflict = (err: unknown) => err instanceof ApiError && err.status === 409

export function useReviewSession(mode: Mode, deckId?: number) {
  const [items, setItems] = useState<Item[]>([])
  const [status, setStatus] = useState<'loading' | 'ready' | 'empty' | 'error' | 'complete'>('loading')
  const [prefs, setPrefs] = useState<Preferences>({ two_button_mode: false, sound_fx_enabled: false, show_intervals_on_buttons: true, low_energy_batch_size: 5 })
  const [done, setDone] = useState(0)
  const [goal, setGoal] = useState(5)
  const [delta, setDelta] = useState(0)
  const { running: busy } = useUndo()
  const [pending, setPending] = useState<Review>()
  const [local, setLocal] = useState(false)
  const [skippedOcclusion, setSkippedOcclusion] = useState(0)
  const reviewedAt = useRef('')
  const attemptedOnline = useRef(false)
  const [saving, setSaving] = useState(false)
  const block = useRef(crypto.randomUUID()) // o progresso guardado em uma ação só vale para este bloco
  const warning = useRef<number | undefined>(undefined) // aviso de que algo não foi salvo
  const start = useRef(0)
  const progress = useRef(0) // progresso atual, para o Desfazer de um aviso criado antes de o bloco avançar
  const generation = useRef(0)
  const item = status === 'ready' ? items[0] : undefined

  const localQueue = useCallback(async () => {
    const { db } = await offlineCards()
    return buildStudyQueue(await readLocalData(db), new Date(), { mode, deckId })
  }, [mode, deckId])

  const load = useCallback(async (reached = 0, preferLocal = false) => {
    const token = ++generation.current
    setStatus('loading')
    setDone(reached)
    try {
      await settled()
      if (token !== generation.current) return
      let q: Queue | undefined
      let skipped: number | undefined
      if (!preferLocal && !disconnected()) try {
        q = await cardsApi.queue(mode, deckId, 10)
        const upcoming = q.items
        if (globalThis.caches && globalThis.indexedDB && upcoming.length) {
          void offlineCards().then(runtime => runtime.download(async cache => {
            await runtime.engine.sync()
            const next = buildStudyQueue(await readLocalData(runtime.db), new Date(), { mode, deckId, limit: 30 })
            await cache.prefetch([...new Set([...upcoming, ...next.items].map(i => i.card_id))])
          })).catch(() => {})
        }
      } catch (error) {
        if (!networkFailure(error)) throw error
      }
      if (!q) {
        const cached = await localQueue()
        q = cached
        skipped = cached.skipped_occlusion
      }
      if (token !== generation.current) return
      setLocal(skipped !== undefined)
      setSkippedOcclusion(skipped ?? 0)
      setPrefs({ two_button_mode: q.two_button_mode, sound_fx_enabled: q.sound_fx_enabled,
        show_intervals_on_buttons: q.show_intervals, low_energy_batch_size: q.low_energy_batch_size })
      const size = mode === 'low_energy' ? q.low_energy_batch_size || 5 : 5
      // Recarregar com o bloco já completo mantém a tela de conclusão, sem puxar cards além da meta.
      const next = reached < size ? q.items : []
      setGoal(Math.min(size, reached + next.length))
      setItems(next)
      setStatus(next.length ? 'ready' : reached ? 'complete' : 'empty')
    } catch { if (token === generation.current) setStatus('error') }
  }, [mode, deckId, localQueue])
  // Fica vazio quando a tela fecha: o Desfazer do aviso continua valendo, mas não há fila para recarregar.
  const reload = useRef<typeof load>(undefined)
  useEffect(() => {
    reload.current = load
    void load()
    return () => {
      reload.current = undefined
      generation.current++
    }
  }, [load])
  useEffect(() => { start.current = performance.now() }, [item])
  useEffect(() => { progress.current = done }, [done])

  async function configure(changes: Partial<Preferences>) {
    if (saving || local || disconnected()) return
    setSaving(true)
    try {
      await cardsApi.configure(changes)
      setPrefs(old => ({ ...old, ...changes }))
    } catch { toast(message) }
    finally { setSaving(false) }
  }

  async function exclusive(task: () => Promise<void>) {
    await oneAtATime(async () => {
      // Uma nova tentativa aposenta o aviso da anterior.
      if (warning.current != null) dismissToast(warning.current)
      try { await task() } catch { warning.current = toast(message) }
    })
  }
  const offer = (action: Action) => offerUndo({ ...action, block: { id: block.current, done } })

  /** Explica que a resposta foi recusada porque o card já foi respondido em outro aparelho. */
  const conflict = (cardId: number) => toast(forgetReviews(cardId) ? lostUndo : answeredElsewhere)

  // O Desfazer mexe no servidor; aqui a tela acompanha.
  useEffect(() => onUndone(async ({ review, flag, release, block: at }, refused) => {
    if (!review && refused) return
    if (flag) return setItems(old => old.map(i => i.card_id === flag.card_id ? { ...i, card: { ...i.card, flag: flag.flag } } : i))
    if (!review && !release) return
    // A fila recarregada já reflete o que foi gravado; uma avaliação que falhou pode ser refeita nela.
    setPending(undefined)
    setDelta(0)
    // Sem desfazer nada neste bloco, ele continua de onde estava.
    await reload.current?.(!refused && at?.id === block.current ? at.done : progress.current)
  }), [])

  function rate(rating: number, animate: () => Promise<void>, restore: () => void) {
    if (!item || !rating || status !== 'ready') return
    const body: Review = pending ?? {
      card_id: item.card_id, client_rev_id: crypto.randomUUID(),
      duration_ms: Math.min(86400000, Math.round(performance.now() - start.current)),
      expected_reps: item.card.reps,
      ...(prefs.two_button_mode ? { answer: rating === 1 ? 'errei' : 'lembrei' } : { rating }),
    }
    if (!pending) {
      reviewedAt.current = new Date().toISOString()
      attemptedOnline.current = false
    }
    const time = reviewedAt.current
    void exclusive(async () => {
      const token = generation.current
      // O card sai no mesmo instante do clique, enquanto a revisão é gravada no servidor.
      // Só avançamos quando os dois terminam, para nunca pular um card que não foi salvo.
      const card = item
      async function save() {
        if (!local && !disconnected()) {
          attemptedOnline.current = true
          try { return { kind: 'online' as const, result: await cardsApi.review(body) } }
          catch (error) { if (!networkFailure(error)) throw error }
        }
        // A oclusão só é avaliada online. Se a chamada já saiu, guardamos a mesma resposta para confirmar o envio.
        if (card.notetype.kind === 'image_occlusion' && !attemptedOnline.current) return { kind: 'unavailable' as const }
        const { engine } = await offlineCards()
        await engine.record({
          client_rev_id: body.client_rev_id, card_id: body.card_id, duration_ms: body.duration_ms,
          rating: 'rating' in body ? body.rating : body.answer === 'errei' ? 1 : 3, reviewed_at: time,
        }, attemptedOnline.current)
        if (!disconnected()) void engine.sync().catch(() => {})
        return { kind: 'offline' as const }
      }
      const [saved] = await Promise.allSettled([track(save()), animate()])
      const offline = saved.status === 'fulfilled' && saved.value.kind === 'offline'
      const action: Action = { kind: 'review', text: offline ? 'Resposta guardada neste aparelho.' : 'Revisão registrada.', review: { card_id: item.card_id, client_rev_id: body.client_rev_id, offline } }
      if (token !== generation.current) {
        // A pessoa já saiu desta tela, mas ainda precisa saber o resultado e poder desfazer.
        if (saved.status === 'fulfilled' && saved.value.kind !== 'unavailable') offer(action)
        else if (saved.status === 'rejected' && isConflict(saved.reason)) conflict(item.card_id)
        else toast('Não foi possível confirmar a última revisão. Se ela não foi salva, o card volta à fila.')
        return
      }
      if (saved.status === 'rejected' && isConflict(saved.reason)) {
        // Reenviar o mesmo pedido daria 409 para sempre: descartamos e buscamos o estado atual do servidor.
        setPending(undefined)
        setDelta(0)
        conflict(item.card_id)
        await load(done)
        return
      }
      if (saved.status === 'rejected') {
        // Guardar o mesmo corpo (e o mesmo client_rev_id) impede registrar a revisão em dobro.
        setPending(body)
        restore()
        throw saved.reason
      }
      if (saved.value.kind === 'unavailable') {
        setPending(undefined)
        toast('Este card precisa de internet. Você pode seguir com os cards disponíveis no aparelho.')
        await load(done, true)
        return
      }
      setPending(undefined)
      offer(action)
      if (saved.value.kind === 'offline') {
        setDelta(0)
        if (done + 1 >= goal) {
          setItems([])
          setDone(done + 1)
          setStatus('complete')
        } else {
          await load(done + 1, true)
        }
        return
      }
      const result = saved.value.result
      const gain = Number(result.card.stability) - Number(item.card.stability)
      setDelta(gain > 0 ? Math.round(gain * 10) / 10 : 0)
      // Se o mesmo card ainda aparece adiante, ele passa a valer com o estado que o servidor acabou de devolver.
      const next = items.slice(1).filter(i => !result.buried_sibling_ids?.includes(i.card_id))
        .map(i => i.card_id === item.card_id ? { ...i, card: result.card } : i)
      setItems(done + 1 >= goal ? [] : next)
      setDone(done + 1)
      if (done + 1 >= goal || !next.length) setStatus('complete')
    })
  }
  function manage(key: string) {
    if (!item || pending || local || disconnected()) return
    void exclusive(async () => {
      if (key.startsWith('ctrl+')) {
        const flag = Number(key.slice(5))
        await track(cardsApi.flag(item.card_id, flag))
        setItems([{ ...item, card: { ...item.card, flag } }, ...items.slice(1)])
        offer({ kind: 'flag', text: flag ? 'Bandeira aplicada.' : 'Bandeira removida.', flag: { card_id: item.card_id, flag: item.card.flag } })
        return
      }
      const note = key === '=' || key === '!'
      const action = key === '=' || key === '-' ? 'bury' : 'suspend'
      const result = await track(cardsApi[action](note ? 'notes' : 'cards', note ? item.note_id : item.card_id))
      // Na nota, devolvemos só os cards que esta ação mudou: um irmão guardado antes continua guardado.
      const ids = note ? result.affected_card_ids ?? [] : [item.card_id]
      offer({ kind: action, text: action === 'bury' ? 'Guardado até amanhã.' : 'Suspensão aplicada.', release: ids })
      await reload.current?.(done)
    })
  }
  return { items, item, status, local, skippedOcclusion, prefs, configure, saving, done, goal, delta, busy, pending, rate, manage,
    retry: () => load(done), again: () => { setDelta(0); void load() } }
}
