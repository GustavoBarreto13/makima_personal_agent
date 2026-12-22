import { useLayoutEffect, useRef, type RefObject } from 'react'
import { toast } from '../../../design'
import { ApiError } from '../../../lib/api'
import { cardsApi } from './api/cardsApi'
import { addTag, mediaIn, mediaTag, safeName, spoken, type SpeechLang } from './core/fieldMedia'
import { readDraft, writeDraft, type Form } from './drafts'
import { microphoneProblem, startRecording } from './recorder'
import { solo } from './solo'
import { offerUndo } from './undo'
import { addFailed, dropFailed, setUploads, shelve, uploadsOf, useUploads, type Failed, type Job, type Working } from './uploads'

const MAX_BYTES = 20 * 1024 * 1024 // limites do servidor
const MAX_SPEECH = 600
export const MAX_RECORDING_MS = 3 * 60_000

type Place = (field: string, tag: string) => void
// Editor aberto de cada nota. Um envio pode terminar depois de a pessoa sair e até de ter voltado.
const editors = new Map<number | undefined, Place>()

/** Coloca a mídia no campo e a registra no histórico do Desfazer. Devolve o formulário novo. */
function attach(form: Form, base: Form, noteId: number | undefined, field: string, tag: string) {
  const before = form.fields[field] ?? ''
  const what = tag.startsWith('<') ? 'Imagem' : 'Áudio'
  if (mediaIn(before).some(m => m.tag === tag)) { toast('Essa mídia já está no campo.'); return form }
  const after = addTag(before, tag)
  offerUndo({ kind: 'attach', text: what === 'Imagem' ? 'Imagem adicionada.' : 'Áudio adicionado.', noteId, media: { field, tag, before, after, added: true, base } })
  return { ...form, fields: { ...form.fields, [field]: after } }
}

interface Options {
  noteId?: number
  form: Form
  saved: Form
  fields: { name: string }[]
  locked: RefObject<boolean> // trava única do editor: salvar e enviar não se cruzam
  setForm: (form: Form) => void
  onError: (text: string) => void
}
/** Envio, gravação e voz dos campos. Só uma tarefa por vez, e nenhuma impede de digitar. */
export function useFieldMedia({ noteId, form, saved, fields, locked, setForm, onError }: Options) {
  const { working, failed } = useUploads(noteId)
  const setWorking = (next?: Working) => setUploads(noteId, { working: next })
  // O tipo de nota pode ter mudado depois do envio: a mídia vai para um campo que existe.
  const at = (field: string) => fields.some(f => f.name === field) ? field : fields[0]?.name ?? field
  const now = useRef({ form, saved })
  const alive = useRef(false)
  const recording = useRef<() => void>(undefined)

  // Antes da pintura: um envio que termina logo em seguida já encontra o editor aberto.
  useLayoutEffect(() => {
    now.current = { form, saved }
    const place: Place = (field, tag) => {
      const next = attach(now.current.form, now.current.saved, noteId, at(field), tag)
      now.current.form = next
      setForm(next)
    }
    editors.set(noteId, place)
    return () => { if (editors.get(noteId) === place) editors.delete(noteId) }
  })
  // Sair durante a gravação solta o microfone; o que foi gravado segue para o rascunho.
  useLayoutEffect(() => {
    alive.current = true
    return () => { alive.current = false; recording.current?.() }
  }, [])

  function deliver(field: string, tag: string) {
    const place = editors.get(noteId)
    if (place) return place(field, tag)
    const base = now.current.saved
    const draft = readDraft(noteId) ?? { form: base, base, pending: [] }
    writeDraft(noteId, { ...draft, form: attach(draft.form, draft.base, noteId, field, tag) })
  }

  /** Reserva a vez. Devolve false, com aviso, se outra tarefa ainda não terminou. */
  function take() {
    if (locked.current || uploadsOf(noteId).working) { toast('Só um instante: a ação anterior está terminando.'); return false }
    locked.current = true
    onError('')
    return true
  }
  function free() { locked.current = false; setWorking(undefined) }

  async function start(job: Job) {
    if (!take()) return
    const abort = new AbortController()
    dropFailed(noteId, job)
    setWorking({ field: job.field, text: job.text, cancel: () => abort.abort() })
    try {
      const { media } = await job.run(abort.signal)
      deliver(job.field, mediaTag(media))
    } catch (err) {
      const reason = err instanceof ApiError && !err.message.startsWith('HTTP') ? err.message : 'Não foi possível concluir agora.'
      if (job.file) {
        addFailed(noteId, { job, text: (abort.signal.aborted ? 'Envio cancelado.' : reason) + ' O arquivo continua aqui.' })
        if (!alive.current) toast('A mídia não foi enviada. O arquivo está guardado no card, para tentar de novo.')
      } else if (!alive.current) toast('O áudio não foi gerado. Você pode gerar de novo no card.')
      else if (!abort.signal.aborted) onError(reason)
    } finally { free() }
  }

  const fileJob = (field: string, file: File): Job => ({ field, file, text: 'Enviando…', run: signal => cardsApi.upload(file, signal) })
  const sendFile = (field: string, file: File) => start(fileJob(field, file))

  async function send(field: string, files: File[]) {
    for (const file of files) {
      // Alguns sistemas não informam o tipo; nesse caso o servidor decide.
      if (file.type && !/^(image|audio)\//.test(file.type)) onError('Aqui entra imagem ou áudio. Escolha outro arquivo.')
      else if (file.size > MAX_BYTES) onError('Esse arquivo passa de 20 MB. Escolha um menor.')
      else await sendFile(field, new File([file], safeName(file.name, file.type), { type: file.type }))
    }
  }

  async function record(field: string) {
    if (!take()) return
    solo() // o microfone gravaria o áudio que está tocando
    setWorking({ field, text: 'Abrindo o microfone…' })
    let session: Awaited<ReturnType<typeof startRecording>>
    try { session = await startRecording(MAX_RECORDING_MS) } catch (err) {
      onError(microphoneProblem(err))
      return free()
    }
    recording.current = session.stop
    if (!alive.current) session.stop() // saiu enquanto o navegador pedia a permissão
    let cancelled = false
    setWorking({ field, text: 'Gravando', since: Date.now(), finish: session.stop, cancel: () => { cancelled = true; session.stop() } })
    let file: File | undefined
    try { file = await session.file } catch { if (!cancelled) onError('A gravação ficou vazia. Toque em Gravar de novo.') }
    recording.current = undefined
    free()
    if (!cancelled) return file && sendFile(field, file)
    if (file) shelve(noteId, { job: fileJob(field, file), text: 'A gravação voltou. Falta enviar.', label: 'Enviar' }, 'Gravação cancelada.')
    else toast('Gravação cancelada.')
  }

  function speak(field: string, lang: SpeechLang) {
    const text = spoken(now.current.form.fields[field] ?? '')
    if ([...text].length > MAX_SPEECH) return onError(`O áudio lê até ${MAX_SPEECH} caracteres por vez. Encurte o texto deste campo.`)
    void start({ field, text: 'Gerando áudio…', run: signal => cardsApi.tts(text, lang, signal) })
  }

  /** Quem tentou salvar precisa saber por que o card ainda não foi. */
  function remind() {
    onError('')
    setUploads(noteId, { failed: failed.map(f => ({ ...f, text: 'Este arquivo ainda não foi enviado. Envie ou dispense, e depois salve.' })) })
  }

  function dismiss(item: Failed) {
    onError('')
    shelve(noteId, item, 'Arquivo dispensado.')
  }

  return { working, failed, at, remind, send, record, speak, dismiss, retry: (item: Failed) => void start(item.job) }
}
