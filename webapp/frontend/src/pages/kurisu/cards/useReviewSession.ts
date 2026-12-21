import { useCallback, useEffect, useRef, useState } from 'react'
import { dismissToast, toast } from '../../../design'
import { cardsApi, type Item, type Mode, type Preferences, type Review } from './api/cardsApi'

type Last = { item: Item; done: number }
const message = 'Não foi possível salvar. Tente novamente.'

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
  const [last, setLast] = useState<Last>()
  const [pending, setPending] = useState<Review>()
  const [saving, setSaving] = useState(false)
  const locked = useRef(false)
  const notice = useRef<number | undefined>(undefined)
  const start = useRef(0)
  const generation = useRef(0)
  const item = status === 'ready' ? items[0] : undefined

  const load = useCallback(async (progress = 0) => {
    const token = ++generation.current
    setStatus('loading')
    setDone(progress)
    try {
      await writes
      if (token !== generation.current) return
      const q = await cardsApi.queue(mode, deckId, 10)
      if (token !== generation.current) return
      setPrefs({ two_button_mode: q.two_button_mode, sound_fx_enabled: q.sound_fx_enabled,
        show_intervals_on_buttons: q.show_intervals, low_energy_batch_size: q.low_energy_batch_size })
      const size = mode === 'low_energy' ? q.low_energy_batch_size || 5 : 5
      setGoal(Math.min(size, progress + q.items.length))
      setItems(q.items)
      setStatus(q.items.length ? 'ready' : progress ? 'complete' : 'empty')
    } catch { if (token === generation.current) setStatus('error') }
  }, [mode, deckId])
  useEffect(() => {
    void load()
    return () => {
      generation.current++
      if (notice.current != null) dismissToast(notice.current)
    }
  }, [load])
  useEffect(() => { start.current = performance.now() }, [item])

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
    try { await task() } catch { toast(message) }
    finally { locked.current = false; setBusy(false) }
  }

  function clearLast() {
    if (notice.current != null) dismissToast(notice.current)
    setLast(undefined)
  }

  function undo(record = last) {
    if (!record) return
    void exclusive(async () => {
      await track(cardsApi.undo(record.item.card_id))
      clearLast()
      setDelta(0)
      await load(record.done)
    })
  }
  function rate(rating: number, animate: () => Promise<void>, restore: () => void) {
    if (!item || !rating || status !== 'ready') return
    const body: Review = pending ?? {
      card_id: item.card_id, client_rev_id: crypto.randomUUID(),
      duration_ms: Math.min(86400000, Math.round(performance.now() - start.current)),
      ...(prefs.two_button_mode ? { answer: rating === 1 ? 'errei' : 'lembrei' } : { rating }),
    }
    void exclusive(async () => {
      const token = generation.current
      // O card sai no mesmo instante do clique, enquanto a revisão é gravada no servidor.
      // Só avançamos quando os dois terminam, para nunca pular um card que não foi salvo.
      const [saved] = await Promise.allSettled([track(cardsApi.review(body)), animate()])
      if (token !== generation.current) {
        // A pessoa já saiu desta tela: só avisamos se a gravação não foi confirmada.
        if (saved.status === 'rejected') toast('Não foi possível confirmar a última revisão. Se ela não foi salva, o card volta à fila.')
        return
      }
      clearLast()
      if (saved.status === 'rejected') {
        // Guardar o mesmo corpo (e o mesmo client_rev_id) impede registrar a revisão em dobro.
        setPending(body)
        restore()
        throw saved.reason
      }
      const result = saved.value
      setPending(undefined)
      const record = { item, done }
      setLast(record)
      notice.current = toast('Revisão registrada.', { undo: () => undo(record) })
      const gain = Number(result.card.stability) - Number(item.card.stability)
      setDelta(gain > 0 ? Math.round(gain * 10) / 10 : 0)
      const next = items.slice(1).filter(i => !result.buried_sibling_ids?.includes(i.card_id))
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
        toast(flag ? 'Bandeira aplicada.' : 'Bandeira removida.')
        return
      }
      const note = key === '=' || key === '!'
      const action = key === '=' || key === '-' ? 'bury' : 'suspend'
      await track(cardsApi[action](note ? 'notes' : 'cards', note ? item.note_id : item.card_id))
      toast(action === 'bury' ? 'Guardado até amanhã.' : 'Suspensão aplicada.')
      await load(done)
    })
  }
  return { items, item, status, prefs, configure, saving, done, goal, delta, busy, last, pending, undo, rate, manage,
    retry: () => load(done), again: () => { clearLast(); setDelta(0); void load() } }
}
