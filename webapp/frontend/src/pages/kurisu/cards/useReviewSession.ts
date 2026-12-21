import { useCallback, useEffect, useRef, useState } from 'react'
import { dismissToast, toast } from '../../../design'
import { ApiError } from '../../../lib/api'
import { cardsApi, type Item, type Mode, type Preferences, type Review } from './api/cardsApi'

/** Uma ação já gravada: como revertê-la no servidor e o que atualizar na tela depois. */
type Change = {
  done: number // progresso do bloco no momento da ação
  revert: () => Promise<unknown>
  reviewed?: number // card avaliado, quando a ação é uma revisão
  patch?: () => void // ajuste local que dispensa recarregar a fila
}
const message = 'Não foi possível salvar. Tente novamente.'
const answeredElsewhere = 'Este card já foi respondido em outro lugar, está tudo certo. Vamos seguir com a fila atualizada.'

const lostUndo = 'Este card já foi respondido em outro lugar, está tudo certo. A sua resposta anterior a ele não pode mais ser desfeita por aqui.'
const changedElsewhere = 'Este card mudou em outro lugar, está tudo certo. Não dá mais para desfazer esta resposta por aqui.'
const missingReview = 'Não dá mais para desfazer esta resposta, está tudo certo. Vamos seguir com a fila atualizada.'

/** Diz se repetir o Desfazer não adianta: o card mudou, sumiu ou a ação já foi desfeita. */
const isFinal = (err: unknown) => err instanceof ApiError && [400, 404, 409].includes(err.status)

/** Diz se o servidor recusou a revisão porque o card já foi respondido em outra aba ou aparelho (HTTP 409). */
const isConflict = (err: unknown) => err instanceof ApiError && err.status === 409

// Gravações ainda sem resposta do servidor. Fica fora do componente porque a pessoa pode sair da
// tela e voltar antes do fim: buscar a fila cedo demais traria o mesmo card e o gravaria duas vezes.
let writes: Promise<unknown> = Promise.resolve()

/** Registra uma gravação em andamento e a devolve sem mudanças. */
function track<T>(write: Promise<T>) {
  writes = Promise.allSettled([writes, write])
  return write
}

export function useReviewSession(mode: Mode, deckId?: number) {
  const [items, setItems] = useState<Item[]>([])
  const [status, setStatus] = useState<'loading' | 'ready' | 'empty' | 'error' | 'complete'>('loading')
  const [prefs, setPrefs] = useState<Preferences>({ two_button_mode: false, sound_fx_enabled: false, show_intervals_on_buttons: true, low_energy_batch_size: 5 })
  const [done, setDone] = useState(0)
  const [goal, setGoal] = useState(5)
  const [delta, setDelta] = useState(0)
  const [busy, setBusy] = useState(false)
  const [history, setHistory] = useState<Change[]>([]) // da ação mais antiga para a mais recente
  const last = history.at(-1)
  const [pending, setPending] = useState<Review>()
  const [saving, setSaving] = useState(false)
  const locked = useRef(false)
  const notice = useRef<{ id: number; text: string; change: Change }>(undefined) // aviso com o Desfazer da última ação
  const warning = useRef<number | undefined>(undefined) // aviso de que algo não foi salvo
  const start = useRef(0)
  const progress = useRef(0) // progresso atual, para o Desfazer de um aviso criado antes de o bloco avançar
  const generation = useRef(0)
  const item = status === 'ready' ? items[0] : undefined

  const load = useCallback(async (reached = 0) => {
    const token = ++generation.current
    setStatus('loading')
    setDone(reached)
    try {
      await writes
      if (token !== generation.current) return
      const q = await cardsApi.queue(mode, deckId, 10)
      if (token !== generation.current) return
      setPrefs({ two_button_mode: q.two_button_mode, sound_fx_enabled: q.sound_fx_enabled,
        show_intervals_on_buttons: q.show_intervals, low_energy_batch_size: q.low_energy_batch_size })
      const size = mode === 'low_energy' ? q.low_energy_batch_size || 5 : 5
      // Recarregar com o bloco já completo mantém a tela de conclusão, sem puxar cards além da meta.
      const next = reached < size ? q.items : []
      setGoal(Math.min(size, reached + next.length))
      setItems(next)
      setStatus(next.length ? 'ready' : reached ? 'complete' : 'empty')
    } catch { if (token === generation.current) setStatus('error') }
  }, [mode, deckId])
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
    if (saving) return
    setSaving(true)
    try {
      await cardsApi.configure(changes)
      setPrefs(old => ({ ...old, ...changes }))
    } catch { toast(message) }
    finally { setSaving(false) }
  }

  async function exclusive(task: () => Promise<void>) {
    if (locked.current) return
    locked.current = true
    setBusy(true)
    // Uma nova tentativa aposenta o aviso da anterior.
    if (warning.current != null) dismissToast(warning.current)
    try { await task() } catch { warning.current = toast(message) }
    finally { locked.current = false; setBusy(false) }
  }

  /** Guarda a ação no histórico e mostra o aviso com Desfazer. */
  function offer(text: string, change: Change) {
    setHistory(old => [...old, change])
    show(text, change)
  }

  /** Mostra o aviso com Desfazer, no lugar do anterior. */
  function show(text: string, change: Change) {
    hide()
    notice.current = { id: toast(text, { undo: () => undo(change) }), text, change }
  }
  function hide() {
    if (notice.current) dismissToast(notice.current.id)
    notice.current = undefined
  }

  /**
   * Tira do histórico as revisões de um card que mudou em outro aparelho. O servidor só desfaz a última
   * revisão do card, e a daqui deixou de ser a última. As ações nos outros cards continuam desfazíveis.
   */
  function forget(cardId: number) {
    setHistory(old => old.filter(c => c.reviewed !== cardId))
    if (notice.current?.change.reviewed === cardId) hide()
  }

  /** Explica que a resposta foi recusada porque o card já foi respondido em outro aparelho. */
  function conflict(cardId: number) {
    const lost = history.some(c => c.reviewed === cardId)
    forget(cardId)
    toast(lost ? lostUndo : answeredElsewhere)
  }

  function undo(change = last) {
    if (!change) return
    if (locked.current) {
      // Ainda gravando: quem chamou vai fechar este aviso, então mostramos outro igual para usar em seguida.
      if (notice.current?.change === change) show(notice.current.text, change)
      return
    }
    void exclusive(async () => {
      let failure: unknown // recusa definitiva do servidor; vazio quando a ação foi desfeita
      try { await track(change.revert()) }
      catch (err) {
        if (!isFinal(err)) {
          // A ação segue no histórico, e o aviso oferece a nova tentativa mesmo para quem já saiu da tela.
          show('Não foi possível desfazer. Tente novamente.', change)
          return
        }
        failure = err
      }
      hide()
      setHistory(old => old.filter(c => c !== change))
      if (failure && change.reviewed === undefined) {
        toast('Não dá mais para desfazer: o card mudou depois disso.')
        return
      }
      if (isConflict(failure)) forget(change.reviewed!)
      toast(!failure ? 'Desfeito.' : isConflict(failure) ? changedElsewhere : missingReview)
      if (!reload.current) return
      if (change.patch) return change.patch()
      // A fila recarregada já reflete o que foi gravado; uma avaliação que falhou pode ser refeita nela.
      setPending(undefined)
      setDelta(0)
      // Sem desfazer nada, o bloco continua de onde estava.
      await reload.current(failure ? progress.current : change.done)
    })
  }

  function rate(rating: number, animate: () => Promise<void>, restore: () => void) {
    if (!item || !rating || status !== 'ready') return
    const body: Review = pending ?? {
      card_id: item.card_id, client_rev_id: crypto.randomUUID(),
      duration_ms: Math.min(86400000, Math.round(performance.now() - start.current)),
      expected_reps: item.card.reps,
      ...(prefs.two_button_mode ? { answer: rating === 1 ? 'errei' : 'lembrei' } : { rating }),
    }
    void exclusive(async () => {
      const token = generation.current
      // O card sai no mesmo instante do clique, enquanto a revisão é gravada no servidor.
      // Só avançamos quando os dois terminam, para nunca pular um card que não foi salvo.
      const [saved] = await Promise.allSettled([track(cardsApi.review(body)), animate()])
      const change: Change = { done, reviewed: item.card_id, revert: () => cardsApi.undo(item.card_id, body.client_rev_id) }
      if (token !== generation.current) {
        // A pessoa já saiu desta tela, mas ainda precisa saber o resultado e poder desfazer.
        if (saved.status === 'fulfilled') offer('Revisão registrada.', change)
        else if (isConflict(saved.reason)) conflict(item.card_id)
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
      const result = saved.value
      setPending(undefined)
      offer('Revisão registrada.', change)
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
    if (!item || pending) return
    void exclusive(async () => {
      if (key.startsWith('ctrl+')) {
        const flag = Number(key.slice(5))
        await track(cardsApi.flag(item.card_id, flag))
        setItems([{ ...item, card: { ...item.card, flag } }, ...items.slice(1)])
        const before = item.card.flag
        offer(flag ? 'Bandeira aplicada.' : 'Bandeira removida.', { done, revert: () => cardsApi.flag(item.card_id, before),
          patch: () => setItems(old => old.map(i => i.card_id === item.card_id ? { ...i, card: { ...i.card, flag: before } } : i)) })
        return
      }
      const note = key === '=' || key === '!'
      const action = key === '=' || key === '-' ? 'bury' : 'suspend'
      const result = await track(cardsApi[action](note ? 'notes' : 'cards', note ? item.note_id : item.card_id))
      // Na nota, devolvemos só os cards que esta ação mudou: um irmão guardado antes continua guardado.
      const ids = note ? result.affected_card_ids ?? [] : [item.card_id]
      offer(action === 'bury' ? 'Guardado até amanhã.' : 'Suspensão aplicada.',
        { done, revert: () => Promise.all(ids.map(id => cardsApi[action]('cards', id, false))) })
      await reload.current?.(done)
    })
  }
  return { items, item, status, prefs, configure, saving, done, goal, delta, busy, last, pending, undo, rate, manage,
    retry: () => load(done), again: () => { setDelta(0); void load() } }
}
