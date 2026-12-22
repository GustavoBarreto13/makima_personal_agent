import { useCallback, useEffect, useRef, useState } from 'react'
import { Button, EmptyState, ErrorState, Field, Icon, IconButton, LoadingState, SegmentedControl, Select, TagInput, Textarea, toast, useHotkeys, usePrefs } from '../../../design'
import { ApiError } from '../../../lib/api'
import { cardsApi, type Deck, type Note } from './api/cardsApi'
import { safeName, splitMedia, withBody } from './core/fieldMedia'
import { canGroup, canSplit, cardCount, grouped, shaped, ungrouped, type Drawing, type Drawn, type OcclusionMode, type Shape } from './core/occlusion'
import { load } from './media'
import { currentOcclusion, NEW, readOcclusion, sameForm, useOcclusionDraft, writeOcclusion, type OcclusionForm } from './occlusionDrafts'
import { formOf, MIXED, saveOcclusion } from './occlusionWrites'
import { OcclusionCanvas } from './OcclusionCanvas'
import { forgetDrawing, isFinal, offerUndo, onUndone, type Action } from './undo'
import { addFailed, dropFailed, setUploads, shelve, shelveWith, uploadsOf, useUploads, type Job } from './uploads'
import { useKept } from './useKept'
import { useLoad } from '../lib/useLoad'

const MAX_BYTES = 20 * 1024 * 1024 // limite do servidor
const TEXTS = ['Header', 'Back Extra', 'Comments'] // campos do tipo que o servidor cria
const labels: Record<string, string> = { Header: 'Cabeçalho', 'Back Extra': 'Verso extra', Comments: 'Comentários' }
const hints: Record<OcclusionMode, string> = {
  hide_all: 'Tudo fica coberto, e cada card pergunta uma máscara.',
  hide_one: 'Só a máscara perguntada fica coberta. O resto da imagem ajuda a lembrar.',
}
const deckLabel = (name: string) => name.split('::').join(' / ')
const keepText = ' O desenho continua aqui.'
function explain(err: unknown) {
  if (!isFinal(err)) return 'Não foi possível concluir. O desenho continua aqui, é só tentar de novo.'
  return (err.message.startsWith('HTTP') ? 'Não foi possível concluir.' : err.message) + keepText
}

/** Editor de oclusão de imagem: nota nova (`/novo?tipo=oclusao`) ou existente. Substitui o editor de texto na mesma tela. */
export function OcclusionEditor({ decks, note, close, reload, onText }: {
  decks: Deck[]; note?: Note; close: () => void; reload: () => void; onText: () => void
}) {
  const slot = note?.id ?? NEW
  const [prefs, setPrefs] = usePrefs('kurisu.cards.occlusion', { deckId: 0 })
  const [saved, setSaved] = useState<OcclusionForm>(() => note ? formOf(note)
    : { deckId: (decks.find(d => d.id === prefs.deckId) ?? decks[0]).id, fields: {}, tags: [], drawing: { mode: 'hide_all', image: null, masks: [] } })
  const { form, pending, clash } = currentOcclusion(useOcclusionDraft(slot), saved)
  const { drawing } = form
  const { working, failed } = useUploads(slot)
  const [shape, setShape] = useState<Shape>('rect')
  const [picked, setSelected] = useState<string[]>([])
  const selected = picked.filter(key => drawing.masks.some(m => m.key === key))
  const [task, setTask] = useState<'save' | 'delete'>()
  const [error, setError] = useState('')
  const [conflict, setConflict] = useState(false)
  const locked = useRef(false)
  const input = useRef<HTMLInputElement>(null)
  const alive = useRef(false)
  useEffect(() => { alive.current = true; return () => { alive.current = false } }, [])
  useEffect(() => onUndone(({ occlusion }) => { if (occlusion?.slot === slot) { setError(''); setConflict(false) } }), [slot])
  // Com aviso, a barra do Salvar deixa de ser fixa para não cobrir as ações da imagem: a tela vai até ela.
  const notice = useRef<HTMLDivElement>(null)
  useEffect(() => { if (error) notice.current?.scrollIntoView({ block: 'center' }) }, [error])
  const dirty = !sameForm(form, saved)
  const cards = cardCount(drawing.masks)
  const busy = !!task

  const write = useCallback((edit: (form: OcclusionForm) => OcclusionForm) => {
    // Lê o rascunho na hora: um envio pode terminar depois de outras mudanças, ou com o editor fechado.
    const now = currentOcclusion(readOcclusion(slot), saved)
    const next = edit(now.form)
    writeOcclusion(slot, { form: next, base: saved, pending: now.pending })
    return { slot, before: now.form, after: next, base: saved }
  }, [slot, saved])
  const change = (part: Partial<OcclusionForm>) => { setError(''); write(old => ({ ...old, ...part })) }
  /** Muda o desenho e guarda como voltar. Desenhar e ajustar não mostram aviso: o Desfazer fica no topo e no Ctrl+Z. */
  function draw(kind: Action['kind'], text: string, edit: (drawing: Drawing) => Partial<Drawing>, quiet = false) {
    setError('')
    const occlusion = write(old => ({ ...old, drawing: { ...old.drawing, ...edit(old.drawing) } }))
    if (!sameForm(occlusion.before, occlusion.after)) offerUndo({ kind, text, noteId: slot, occlusion }, quiet)
  }
  function add(mask: Drawn) {
    draw('mask_add', 'Máscara criada.', old => ({ masks: [...old.masks, mask] }), true)
    setSelected([mask.key])
  }
  function remove(keys: readonly string[]) {
    draw('mask_remove', keys.length > 1 ? 'Máscaras removidas.' : 'Máscara removida.', old => ({ masks: old.masks.filter(m => !keys.includes(m.key)) }))
  }

  // ── imagem ──
  async function upload(job: Job) {
    if (uploadsOf(slot).working || locked.current) return void toast('Só um instante: a ação anterior está terminando.')
    setError('')
    const abort = new AbortController()
    dropFailed(slot, job)
    setUploads(slot, { working: { field: job.field, text: job.text, cancel: () => abort.abort() } })
    try {
      const { media } = await job.run(abort.signal)
      if (media.kind !== 'image') throw new ApiError('Aqui entra uma imagem. Escolha outro arquivo.', 400)
      draw('mask_image', readImage() ? 'Imagem trocada. As máscaras ficaram no lugar.' : 'Imagem adicionada.', () => ({ image: media.filename }), !readImage())
    } catch (err) {
      const reason = abort.signal.aborted ? 'Envio cancelado.' : isFinal(err) && !err.message.startsWith('HTTP') ? err.message : 'A imagem não foi enviada.'
      addFailed(slot, { job, text: reason + ' O arquivo continua aqui.' })
      if (!alive.current) toast('A imagem não foi enviada. O arquivo está guardado no card, para tentar de novo.')
    } finally { setUploads(slot, { working: undefined }) }
  }
  const readImage = () => currentOcclusion(readOcclusion(slot), saved).form.drawing.image
  function choose(file?: File) {
    if (!file) return
    if (file.type && !file.type.startsWith('image/')) return setError('Aqui entra uma imagem. Escolha outro arquivo.')
    if (file.size > MAX_BYTES) return setError('Esse arquivo passa de 20 MB. Escolha um menor.')
    const named = new File([file], safeName(file.name, file.type), { type: file.type })
    void upload({ field: 'Imagem', file: named, text: 'Enviando imagem…', run: signal => cardsApi.upload(named, signal) })
  }
  const latest = useRef({ choose, save })
  useEffect(() => { latest.current = { choose, save } })
  useEffect(() => {
    function paste(e: ClipboardEvent) {
      const file = [...e.clipboardData?.files ?? []].find(f => f.type.startsWith('image/'))
      if (!file || locked.current || e.clipboardData?.getData('text/plain')) return
      e.preventDefault()
      latest.current.choose(file)
    }
    document.addEventListener('paste', paste)
    return () => document.removeEventListener('paste', paste)
  }, [])
  const { state: picture, retry } = useLoad(async () => drawing.image ? { name: drawing.image, src: await load(drawing.image) } : null, [drawing.image])
  const image = useKept(picture) // trocar a imagem não pisca a anterior

  // ── gravação ──
  async function exclusive(kind: 'save' | 'delete', run: () => Promise<void>) {
    if (locked.current) return
    locked.current = true
    setTask(kind)
    setError('')
    setConflict(false)
    try { await run() } catch (err) {
      if (note && isFinal(err) && err.status === 409) {
        setConflict(true)
        setError('Esta nota mudou em outro lugar.' + keepText + ' Recarregue para juntar as duas versões.')
      } else setError(explain(err))
    } finally { locked.current = false; setTask(undefined) }
  }
  function save() {
    if (working || (!dirty && !pending.length)) return
    if (failed.length) return setError('Há uma imagem que ainda não foi enviada. Tente de novo ou dispense o arquivo antes de salvar.')
    if (!drawing.image) return setError('Escolha uma imagem para criar o card.')
    if (!cards) return setError('Arraste na imagem para cobrir ao menos uma parte.')
    void exclusive('save', async () => {
      const { note: stored, revisions, notices } = await saveOcclusion(form, note, saved, pending, next => writeOcclusion(slot, { form, base: saved, pending: next }))
      forgetDrawing(slot)
      if (note) {
        writeOcclusion(slot)
        if (revisions.length) offerUndo({ kind: 'update', text: ['Nota atualizada.', ...notices].join(' '), noteId: note.id, revisions })
        else toast(['A nota já estava assim.', ...notices].join(' '))
        if (alive.current) close()
        return
      }
      const blank = { ...saved, deckId: form.deckId }
      writeOcclusion(slot)
      setPrefs({ deckId: form.deckId })
      setSaved(blank)
      const total = stored.cards.length
      offerUndo({ kind: 'create', text: [total > 1 ? total + ' cards criados.' : 'Card criado.', ...notices].join(' '), noteId: stored.id, revisions,
        occlusion: { slot, before: form, after: blank, base: blank } })
    })
  }
  function destroy() {
    if (!note) return
    void exclusive('delete', async () => {
      const { revision_id } = await cardsApi.deleteNote(note.id)
      offerUndo({ kind: 'delete', text: 'Nota apagada.', noteId: note.id, revisions: [revision_id] })
      if (alive.current) close()
    })
  }
  function discard() {
    setError('')
    setConflict(false)
    writeOcclusion(slot, { form: saved, base: saved, pending })
    shelveWith({ kind: 'discard', text: note ? 'Mudanças descartadas.' : 'Tudo limpo.', noteId: slot, occlusion: { slot, before: form, after: saved, base: saved } })
  }
  // Espera o campo de etiquetas guardar o que estava sendo digitado antes de salvar.
  useHotkeys([{ keys: 'mod+enter', global: true, handler: e => { e.preventDefault(); setTimeout(() => latest.current.save()) } }])

  const texts = note ? Object.keys(saved.fields) : TEXTS
  const used = texts.filter(name => form.fields[name]?.trim()).length + (form.tags.length ? 1 : 0)
  const hidden = note ? (note.fields[note.occlusion!.field]?.match(/\{\{c\d+::/g)?.length ?? 0) - note.occlusion!.masks.length : 0
  return <form className="kc-glass kc-form kc-occlusion" aria-label={note ? 'Editar oclusão de imagem' : 'Nova oclusão de imagem'} onSubmit={e => { e.preventDefault(); save() }}>
    <div className="kc-row"><h2>Oclusão de imagem</h2>{!note && <Button size="sm" variant="ghost" icon="pen" onClick={onText}>Card de texto</Button>}</div>
    <input ref={input} type="file" accept="image/*" hidden aria-label="Arquivo de imagem" onChange={e => { const file = e.target.files?.[0]; e.target.value = ''; choose(file) }} />
    {working && <div className="kc-same"><Icon name="upload" size={16} /><p role="status">{working.text}</p><Button size="sm" variant="ghost" onClick={working.cancel}>Cancelar</Button></div>}
    {failed.map((item, i) => <div className="kc-same" role="alert" key={i}><Icon name="info" size={16} /><p>{item.text}</p>
      <Button size="sm" icon="refresh" disabled={busy || !!working} onClick={() => void upload(item.job)}>Tentar de novo</Button>
      <Button size="sm" variant="ghost" disabled={busy} onClick={() => shelve(slot, item, 'dismiss', 'Arquivo dispensado.')}>Dispensar</Button></div>)}
    {!drawing.image ? !working && <EmptyState icon="camera" title="Escolha uma imagem" hint="Um mapa, um diagrama ou um print. Também dá para colar com Ctrl+V."
      action={<Button variant={failed.length ? 'default' : 'primary'} icon="upload" onClick={() => input.current?.click()}>Escolher imagem</Button>} /> : <>
      <div className="kc-iobar">
        <SegmentedControl label="Forma da máscara" value={shape} onChange={setShape} options={[{ value: 'rect', label: 'Retângulo' }, { value: 'ellipse', label: 'Elipse' }]} />
        <IconButton icon="add" label="Adicionar máscara no centro" disabled={busy} onClick={() => add({ ...shaped(shape, [0.4, 0.4], [0.6, 0.6]), key: crypto.randomUUID() })} />
        <IconButton icon="camera" label="Trocar imagem" disabled={busy || !!working} onClick={() => input.current?.click()} />
      </div>
      {picture.status === 'error' ? <ErrorState title="Não foi possível abrir a imagem" hint="As máscaras continuam guardadas." onRetry={retry} />
        : !image ? <LoadingState variant="stat" count={1} />
        : <OcclusionCanvas src={image.src} masks={drawing.masks} shape={shape} disabled={busy} selected={selected} onSelect={setSelected} onAdd={add} onRemove={remove}
            onChange={edit => draw('mask_change', 'Máscara ajustada.', old => ({ masks: edit(old.masks) }), true)} />}
      <div className="kc-ioselect">{selected.length
        ? <div className="kc-iobar" role="group" aria-label="Máscaras selecionadas">
          <Button size="sm" icon="group" disabled={busy || !canGroup(drawing.masks, selected)} onClick={() => draw('mask_group', 'Agrupadas em um card só.', old => ({ masks: grouped(old.masks, selected, crypto.randomUUID()) }))}>Agrupar</Button>
          <Button size="sm" disabled={busy || !canSplit(drawing.masks, selected)} onClick={() => draw('mask_split', 'Cada máscara é um card.', old => ({ masks: ungrouped(old.masks, selected) }))}>Separar</Button>
          <Button size="sm" icon="delete" disabled={busy} onClick={() => remove(selected)}>Remover</Button>
        </div>
        : <p className="kc-iohint">{drawing.masks.length ? 'Toque em uma máscara para ajustar. Selecione duas ou mais para agrupar em um card.' : 'Arraste na imagem para cobrir uma parte.'}</p>}</div>
      <div className="kc-iomode">
        <SegmentedControl label="O que cobrir" value={drawing.mode} onChange={mode => { if (!busy) draw('mask_mode', mode === 'hide_all' ? 'Todas ficam cobertas.' : 'Só a perguntada fica coberta.', () => ({ mode })) }}
          options={[{ value: 'hide_all', label: 'Todas' }, { value: 'hide_one', label: 'Só a perguntada' }]} />
        <p className="kc-iohint">{hints[drawing.mode]}</p>
      </div>
    </>}
    {hidden > 0 && <div className="kc-same" role="status"><Icon name="info" size={16} /><p>{hidden === 1 ? 'Uma máscara não pode ser mostrada aqui. Ela continua guardada.' : hidden + ' máscaras não podem ser mostradas aqui. Elas continuam guardadas.'}</p></div>}
    {clash.length > 0 && dirty && <div className="kc-same" role="status"><Icon name="info" size={16} />
      <p>Também mudou em outro lugar: {clash.join(', ')}. Ao salvar, vale o que está aqui. Descartar mudanças mostra a outra versão, e dá para voltar.</p></div>}
    <Field label="Baralho">{control => <Select {...control} value={form.deckId} disabled={busy} onChange={e => change({ deckId: +e.target.value })}>
      {note && saved.deckId === MIXED && <option value={MIXED}>Manter nos baralhos atuais</option>}
      {decks.map(d => <option key={d.id} value={d.id}>{deckLabel(d.name)}</option>)}
    </Select>}</Field>
    <details className="kc-more"><summary>Textos e etiquetas{used > 0 && ` · ${used} em uso`}</summary>
      {texts.map(name => <div className="kc-field" key={name}><Field label={labels[name] ?? name}>{control => <Textarea {...control} rows={2} readOnly={busy} value={splitMedia(form.fields[name] ?? '').body}
        onChange={e => change({ fields: { ...form.fields, [name]: withBody(form.fields[name] ?? '', e.target.value) } })} />}</Field></div>)}
      <div className="kc-field"><Field label="Etiquetas" hint="Use :: para criar níveis, como Mapas::Brasil.">{control => <TagInput id={control.id} keepCase value={form.tags} onChange={tags => change({ tags })} />}</Field></div>
    </details>
    {/* Fora da barra fixa: no celular ele quebraria sozinho para outra linha. */}
    {note && <Button className="kc-iodelete" variant="ghost" icon="delete" disabled={busy} onClick={destroy}>
        {task === 'delete' ? 'Apagando…' : note.cards.length > 1 ? `Apagar nota (${note.cards.length} cards)` : 'Apagar nota'}</Button>}
    <div className="kc-save">
      {error && <div className="kc-same" role="alert" ref={notice}><Icon name="info" size={16} /><p>{error}</p>
        {conflict && <Button size="sm" icon="refresh" onClick={reload}>Recarregar nota</Button>}</div>}
      <Button type="submit" variant="primary" icon="check" disabled={busy || !!working || (!dirty && !pending.length)}>
        {task === 'save' ? 'Salvando…' : note ? 'Salvar' : cards > 1 ? `Salvar ${cards} cards` : 'Salvar card'}</Button>
      {dirty && <Button variant="ghost" disabled={busy || !!working} onClick={discard}>{note ? 'Descartar mudanças' : 'Limpar'}</Button>}
    </div>
  </form>
}
