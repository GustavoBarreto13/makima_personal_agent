import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { carried, dropCarried } from '../../../incoming/carry'
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { Button, EmptyState, ErrorState, Field, Icon, IconButton, LoadingState, Page, Select, TagInput, Textarea, toast, useBreakpoint, useHotkeys, usePrefs } from '../../../design'
import { ApiError } from '../../../lib/api'
import { useLoad } from '../lib/useLoad'
import { cardsApi, type Deck, type Duplicate, type Note, type NoteType } from './api/cardsApi'
import { cardOrds, carryFields, fromHtml, toHtml, wrapCloze } from './core/editor'
import { removeAt, splitMedia, undoMedia, withBody, type FieldMedia } from './core/fieldMedia'
import { MediaList, MediaMenu } from './FieldMedia'
import { NotePreview } from './NotePreview'
import { OcclusionEditor } from './OcclusionEditor'
import { equal, readDraft, writeDraft, type Draft, type Form } from './drafts'
import { forgetMedia, isFinal, offerUndo, onUndone, type Pin } from './undo'
import { UndoButton } from './UndoButton'
import { useKept } from './useKept'
import { useFieldMedia } from './useFieldMedia'
import { shelveWith } from './uploads'
import { saveNote, type Pending } from './noteWrites'
import './cards.css'

const SHOWN_FIELDS = 3 // os demais ficam recolhidos
const DUPLICATE_MS = 500
const MIXED = 0 // cards da nota espalhados em mais de um baralho

const none: Pending = []

const deckLabel = (name: string) => name.split('::').join(' / ')

/** Escrita de texto que preserva o Ctrl+Z do próprio campo. */
function insert(area: HTMLTextAreaElement, from: number, to: number, text: string) {
  area.focus()
  area.setSelectionRange(from, to)
  if (document.execCommand?.('insertText', false, text)) return
  area.setRangeText(text, from, to, 'end')
  area.dispatchEvent(new Event('input', { bubbles: true }))
}

/** O que a pessoa mudou vale; o resto acompanha o que está salvo agora. */
function merge(saved: Form, { form, base }: Draft): Form {
  const fields = { ...saved.fields }
  for (const name of Object.keys(form.fields)) if (form.fields[name] !== base.fields[name]) fields[name] = form.fields[name]
  return { typeId: saved.typeId, fields, deckId: form.deckId !== base.deckId ? form.deckId : saved.deckId,
    tags: form.tags.join('\n') !== base.tags.join('\n') ? form.tags : saved.tags }
}

/** O que a pessoa mudou e também mudou em outro lugar, para ela saber antes de salvar. */
function clashes(saved: Form, { form, base, pending }: Draft): string[] {
  if (pending.length) return [] // a diferença pode ser o próprio pedido sem resposta; o salvar confere
  const three = (pick: (f: Form) => string) => new Set([pick(saved), pick(form), pick(base)]).size === 3
  const found = Object.keys(form.fields).filter(name => three(f => f.fields[name] ?? '')).map(name => `“${name}”`)
  if (three(f => f.tags.join('\n'))) found.push('Etiquetas')
  if (three(f => String(f.deckId))) found.push('Baralho')
  return found
}

/** Mensagem de um erro ao gravar. */
function explain(err: unknown) {
  const keep = ' Seu texto continua aqui.'
  if (!isFinal(err)) return 'Não foi possível concluir.' + keep.replace('.', ', é só tentar de novo.')
  const plain = err.message.startsWith('HTTP')
  if (err.status === 422) return (plain ? 'O texto passou do limite de tamanho. Divida em mais de um card e salve de novo.'
    : 'Há um caractere que não pode ser guardado. Ele costuma vir de um trecho colado: apague esse trecho e salve de novo.') + keep
  return (plain ? 'Não foi possível concluir.' : err.message) + keep
}

/** Editor ao lado da tabela de cards: salvar não fecha, e tudo que a nota tem já aparece aberto. */
export interface PanelMode {
  onClose: () => void
  /** Algo foi gravado: a tabela atualiza. */
  onChanged: () => void
  tools?: ReactNode // trocar de card
  info?: ReactNode // dados de estudo do card
}

/** Editor de notas: `/kurisu/cards/novo`, `/kurisu/cards/nota/:id` e por cima da revisão (`?editar=<id>`). */
export default function NoteEditorScreen({ noteId, ord, panel, onOpenNote }: { noteId?: number; ord?: number; panel?: PanelMode; onOpenNote?: (id: number) => void }) {
  const navigate = useNavigate()
  const location = useLocation()
  // Volta para onde a pessoa estava; em um link aberto direto não há para onde voltar.
  const close = () => {
    if (panel) return panel.onClose()
    if (location.key !== 'default') navigate(-1)
    else navigate(noteId && location.search ? location.pathname : '/kurisu/cards', { replace: true })
  }
  // A oclusão de imagem fica no endereço: recarregar a página volta para ela.
  const [params, setParams] = useSearchParams()
  const setOcclusion = (on: boolean) => setParams(on ? { tipo: 'oclusao' } : {}, { replace: true })
  const [reloads, setReloads] = useState(0)
  useEffect(() => onUndone((action, refused) => { if (!refused && noteId && action.noteId === noteId && action.revisions) setReloads(n => n + 1) }), [noteId])
  const { state, retry } = useLoad(async () => {
    const [{ decks }, { notetypes }, note] = await Promise.all([cardsApi.decks(), cardsApi.notetypes(),
      noteId ? cardsApi.note(noteId).then(r => r.note).catch(err => { if (err instanceof ApiError && err.status === 404) return null; throw err }) : undefined])
    return { decks: decks.filter(d => !d.is_filtered), types: notetypes, note, stamp: crypto.randomUUID() }
  }, [noteId, reloads])
  // No painel, uma recarga que falha não tira da tela o que a pessoa está editando.
  const kept = useKept(state, !!panel)
  const data = state.status === 'ok' ? state.data : panel ? kept : undefined
  const back = <Button variant="primary" onClick={close}>Voltar</Button>
  const refresh = () => { setReloads(n => n + 1); panel?.onChanged() }
  const content = <>
    {!data && state.status === 'loading' && <LoadingState variant="stat" count={2} />}
    {!data && state.status === 'error' && <ErrorState title="Não foi possível abrir o editor" onRetry={retry} />}
    {data && (data.note === null
      ? <EmptyState icon="cards" title="Esta nota não está mais aqui" hint="Ela pode ter sido apagada em outra tela." action={back} />
      : !data.decks.length || !data.types.length
        ? <EmptyState icon="cards" title="Falta um baralho" hint="Importe um arquivo do Anki em Baralhos. Depois você cria cards aqui." action={back} />
        : (data.note ? data.note.occlusion?.image_field : params.get('tipo') === 'oclusao')
          ? <OcclusionEditor key={data.stamp} decks={data.decks} note={data.note} close={panel ? refresh : close} reload={() => setReloads(n => n + 1)} onText={() => setOcclusion(false)} />
        : <Editor key={data.stamp} {...data} note={data.note} ord={ord} panel={panel} close={close} reload={() => setReloads(n => n + 1)} onOcclusion={() => setOcclusion(true)}
            openNote={onOpenNote ?? (id => navigate('/kurisu/cards/nota/' + id))} />)}
  </>
  if (panel) return <section className="kc-panel" tabIndex={-1} aria-label="Card aberto">
    <div className="kc-panelhead">{panel.tools}<IconButton icon="close" label="Fechar o card" onClick={panel.onClose} /></div>
    {content}
    {panel.info}
  </section>
  return <Page className="kc-editor">
    <div className="kc-row">
      <Button icon="left" variant="ghost" onClick={close}>Voltar</Button>
      <UndoButton hotkey />
    </div>
    {content}
  </Page>
}

function Editor({ decks, types: loaded, note: opened, ord, panel, close, reload, openNote, onOcclusion }: {
  decks: Deck[]; types: NoteType[]; note?: Note; ord?: number; panel?: PanelMode; close: () => void; reload: () => void; openNote: (id: number) => void; onOcclusion: () => void
}) {
  // No painel a nota continua aberta depois de salvar: a versão nova entra aqui, e o próximo salvamento parte dela.
  const [note, setNote] = useState(opened)
  const [prefs, setPrefs] = usePrefs('kurisu.cards.editor', { typeId: 0, deckId: 0 })
  const [types, setTypes] = useState(loaded)
  const find = (id: number) => types.find(t => t.id === id)
  const [start] = useState(() => {
    // Oclusão de imagem tem editor próprio (OcclusionEditor).
    const usable = loaded.filter(t => t.kind !== 'image_occlusion')
    const first = usable.find(t => t.id === prefs.typeId) ?? usable.find(t => /^(basic|básico)$/i.test(t.name)) ?? usable[0] ?? loaded[0]
    const inDecks = new Set(note?.cards.map(c => c.deck_id))
    const saved: Form = note
      ? { typeId: note.notetype_id, deckId: inDecks.size === 1 ? note.cards[0].deck_id : MIXED, tags: note.tags,
        fields: Object.fromEntries(Object.entries(note.fields).map(([name, html]) => [name, fromHtml(html)])) }
      : { typeId: first.id, deckId: (decks.find(d => d.id === prefs.deckId) ?? decks[0]).id, fields: {}, tags: [] }
    const draft = readDraft(note?.id)
    // Trecho vindo do "Compartilhar": entra no primeiro campo, sem passar por cima de um rascunho.
    const came = !note && !draft ? carried('card') : null
    if (came) return { saved, pending: none, form: { ...saved, fields: { [first.fields[0]?.name ?? '']: [came.text || came.title, came.url].filter(Boolean).join('\n') } } }
    if (!draft) return { saved, form: saved, pending: none }
    if (note) return { saved, form: merge(saved, draft), pending: draft.pending, clash: clashes(saved, draft) }
    const valid = loaded.some(t => t.id === draft.form.typeId) && decks.some(d => d.id === draft.form.deckId)
    return valid ? { saved: draft.base, form: draft.form, pending: draft.pending } : { saved, pending: none, form: { ...saved, fields: draft.form.fields, tags: draft.form.tags } }
  })
  useEffect(() => dropCarried('card'), [])
  const [saved, setSaved] = useState<Form>(start.saved)
  const [form, setForm] = useState<Form>(start.form)
  const [pending, setPending] = useState<Pending>(start.pending)
  const [task, setBusy] = useState<'save' | 'delete' | 'pin'>()
  const [error, setError] = useState('')
  const [conflict, setConflict] = useState(false)
  const [clash, setClash] = useState(start.clash ?? [])
  const locked = useRef(false)
  const areas = useRef(new Map<string, HTMLTextAreaElement>())
  const lastArea = useRef<HTMLTextAreaElement>(undefined)
  const wide = !['sm', 'md'].includes(useBreakpoint())
  const type = find(form.typeId)
  const dirty = !equal(form, saved)
  const html = useMemo(() => Object.fromEntries((type?.fields ?? []).map(({ name }) => {
    const text = form.fields[name] ?? ''
    // Um campo intocado segue com o HTML original, byte a byte.
    return [name, note && text === fromHtml(note.fields[name] ?? '') ? note.fields[name] ?? '' : toHtml(text)]
  })), [type, form.fields, note])
  const change = (part: Partial<Form>) => { setError(''); setForm(old => ({ ...old, ...part })) }
  const write = (name: string, text: string) => { setError(''); setForm(old => ({ ...old, fields: { ...old.fields, [name]: text } })) }

  const media = useFieldMedia({ noteId: note?.id, form, saved, fields: type?.fields ?? [], locked, setForm, onError: setError })
  const busy = task ?? (media.working && 'media')

  // Rascunho: sair, recarregar ou perder a conexão não apaga o que foi digitado.
  useEffect(() => { writeDraft(note?.id, dirty || pending.length ? { form, base: saved, pending } : undefined) }, [note, form, saved, dirty, pending])

  // Desfazer uma criação devolve o texto ao formulário, se nada novo foi digitado.
  const pristine = useRef(true)
  useEffect(() => { pristine.current = !dirty }, [dirty])
  useEffect(() => onUndone(({ kind, form: text, pin, draft, media, noteId }, refused) => {
    if (refused) return
    if (pin) paintPin(pin)
    if (media && noteId === note?.id) setForm(old => {
      // Depois de trocar o tipo de nota, a mídia está no campo que ficou no lugar.
      const names = loaded.find(t => t.id === old.typeId)?.fields.map(f => f.name) ?? []
      const name = names.includes(media.field) ? media.field : names[0]
      return { ...old, fields: { ...old.fields, [name]: undoMedia(old.fields[name] ?? '', media) } }
    })
    if (draft && noteId === note?.id) {
      if (note) { setForm(merge(saved, draft)); setClash(clashes(saved, draft)) }
      else if (loaded.some(t => t.id === draft.form.typeId)) setForm(draft.form)
    }
    if (kind === 'create' && text && !note && pristine.current && loaded.some(t => t.id === text.typeId)) setForm(text)
  }), [note, loaded, saved])
  // Quem saiu da tela durante o salvamento não deve ser levado a outro lugar quando ele termina.
  const alive = useRef(false)
  useEffect(() => { alive.current = true; return () => { alive.current = false } }, [])

  // Trocar de card com texto por salvar não perde nada: ele fica guardado, e a pessoa fica sabendo.
  const unsaved = useRef(false)
  const sheet = useRef<HTMLFormElement>(null)
  useEffect(() => { unsaved.current = !!panel && dirty })
  useEffect(() => () => { if (unsaved.current) toast('O que você não salvou ficou guardado naquele card.') }, [])

  const focusFirst = useCallback((list: NoteType | undefined) => {
    const name = list?.fields.find(f => !f.sticky)?.name ?? list?.fields[0]?.name
    if (name) areas.current.get(name)?.focus()
  }, [])
  useEffect(() => { if (!note && wide) focusFirst(find(form.typeId)) }, []) // eslint-disable-line react-hooks/exhaustive-deps

  async function exclusive(kind: 'save' | 'delete' | 'pin', task: () => Promise<void>) {
    if (locked.current) return
    locked.current = true
    setBusy(kind)
    setError('')
    setConflict(false)
    try { await task() }
    catch (err) {
      if (note && isFinal(err) && err.status === 409) {
        setConflict(true)
        setError('Esta nota mudou em outro lugar, está tudo certo. Seu texto continua aqui. Recarregue para juntar as duas versões.')
      } else setError(explain(err))
    } finally { locked.current = false; setBusy(undefined) }
  }

  /** O arquivo que não chegou ao servidor ficaria fora do card: a pessoa decide antes de salvar. */
  function unsent() {
    media.remind() // na linha do arquivo: no celular, a barra de Salvar cobriria um aviso no rodapé
    const row = document.querySelector('.kc-tasks [role=alert]')
    const more = row?.closest('details')
    if (more) more.open = true // o campo pode estar recolhido
    row?.querySelector('button')?.focus()
  }

  function save() {
    if (!type || media.working || (!dirty && !pending.length)) return
    if (media.failed.length) return unsent()
    const target = { notetype_id: type.id, deck_id: form.deckId, fields: html, tags: form.tags }
    if (note) return void exclusive('save', async () => {
      const { note: fresh, revisions, notices } = await saveNote(target, note, pending, setPending)
      setPending(none)
      setSaved(form)
      writeDraft(note.id)
      forgetMedia(note.id)
      if (revisions.length) offerUndo({ kind: 'update', text: ['Nota atualizada.', ...notices].join(' '), noteId: note.id, revisions })
      else toast(['A nota já estava assim.', ...notices].join(' '))
      if (!alive.current) return
      if (!panel) return close()
      setNote(fresh)
      panel.onChanged()
      // O botão Salvar desativa e soltaria o foco: ele vai para o painel, onde as setas já trocam de card.
      const now = document.activeElement
      if (!now || now === document.body || now.closest('.kc-save')) sheet.current?.closest<HTMLElement>('.kc-panel')?.focus({ preventScroll: true })
    })
    if (!cardOrds(type, html).length) {
      setError(type.kind === 'standard' ? `Escreva em “${type.fields[0].name}” para criar o card.` : 'Selecione um trecho do texto e toque em Criar lacuna.')
      return
    }
    void exclusive('save', async () => {
      const result = await saveNote(target, undefined, pending, setPending)
      setPending(none)
      writeDraft(undefined)
      forgetMedia()
      setPrefs({ typeId: type.id, deckId: form.deckId })
      const next: Form = { ...form, fields: Object.fromEntries(type.fields.filter(f => f.sticky).map(f => [f.name, form.fields[f.name] ?? ''])) }
      setForm(next)
      setSaved(next)
      const total = result.note.cards.length
      offerUndo({ kind: 'create', text: [total > 1 ? total + ' cards criados.' : 'Card criado.', ...result.notices].join(' '), noteId: result.note.id, revisions: result.revisions, form })
      focusFirst(type)
    })
  }

  function remove() {
    if (!note) return
    void exclusive('delete', async () => {
      const { revision_id } = await cardsApi.deleteNote(note.id)
      offerUndo({ kind: 'delete', text: 'Nota apagada.', noteId: note.id, revisions: [revision_id] })
      panel?.onChanged()
      if (alive.current) close()
    })
  }

  // O pino muda o tipo de nota, então o Desfazer precisa valer também depois de sair desta tela.
  const paintPin = ({ typeId, field, sticky }: Pin) => setTypes(old => old.map(t => t.id !== typeId ? t
    : { ...t, fields: t.fields.map(f => f.name === field ? { ...f, sticky } : f) }))
  const lostPin = useRef<Pin>(undefined) // pedido sem resposta: tentar de novo repete o mesmo
  function pin(name: string, sticky: boolean) {
    if (!type) return
    void exclusive('pin', async () => {
      const old = lostPin.current
      const pin = old?.typeId === type.id && old.field === name && old.sticky === sticky ? old
        : { typeId: type.id, field: name, sticky, client_op_id: crypto.randomUUID() }
      lostPin.current = pin
      const { previous } = await cardsApi.stickyField(pin.typeId, name, sticky, pin.client_op_id)
      lostPin.current = undefined
      paintPin(pin)
      const text = sticky ? `“${name}” fica para o próximo card.` : `“${name}” volta a limpar.`
      if (previous === sticky) toast(text) // já estava assim: não há o que desfazer
      else offerUndo({ kind: 'sticky', text, pin: { ...pin, sticky: previous, client_op_id: crypto.randomUUID() } })
    })
  }

  function discard() {
    const draft = { form, base: saved, pending }
    setError('')
    setConflict(false)
    setForm(saved)
    shelveWith({ kind: 'discard', text: note ? 'Mudanças descartadas.' : 'Campos limpos.', noteId: note?.id, draft })
  }

  function removeMedia(field: string, item: FieldMedia) {
    const before = form.fields[field] ?? ''
    const after = removeAt(before, item)
    write(field, after)
    offerUndo({ kind: 'detach', text: item.kind === 'image' ? 'Imagem removida.' : 'Áudio removido.', noteId: note?.id,
      media: { field, tag: item.tag, before, after, added: false, base: saved } })
    areas.current.get(field)?.closest('.kc-field')?.querySelector<HTMLElement>('[aria-haspopup]')?.focus() // o botão tocado sumiu
  }

  function paste(e: React.ClipboardEvent, field: string) {
    // Planilhas e editores copiam o texto com uma figura dele junto: nesse caso vale o texto.
    const images = [...e.clipboardData.files].filter(f => f.type.startsWith('image/'))
    if (!images.length || e.clipboardData.getData('text/plain')) return
    e.preventDefault()
    void media.send(field, images)
  }

  function addCloze() {
    if (type?.kind !== 'cloze') return void toast('Lacunas funcionam nos tipos de nota Cloze. Você pode trocar o tipo ali em cima.')
    const area = lastArea.current?.isConnected ? lastArea.current : areas.current.get(type.fields[0].name)
    if (!area || area.readOnly) return
    const cut = wrapCloze(area.value, area.selectionStart, area.selectionEnd)
    insert(area, cut.from, cut.to, cut.text)
    // O React reescreve o valor depois do evento, por isso o cursor vai para o lugar em seguida.
    requestAnimationFrame(() => area.setSelectionRange(cut.caret, cut.caret))
  }

  useHotkeys([
    { keys: 'mod+shift+c', global: true, handler: e => { e.preventDefault(); addCloze() } },
    // Espera o campo de etiquetas guardar o que estava sendo digitado antes de salvar.
    { keys: 'mod+enter', global: true, handler: e => { e.preventDefault(); setTimeout(() => latest.current()) } },
  ])
  const latest = useRef(save)
  useEffect(() => { latest.current = save })

  const duplicates = useDuplicates(type, html, note)
  if (!type) return <EmptyState icon="cards" title="O tipo desta nota não está mais aqui" hint="Ele pode ter sido apagado em outra tela." />
  const saving = busy === 'save'
  const row = ({ name, sticky }: NoteType['fields'][number]) => <div className="kc-field" key={name}>
    <Field label={name}>{control => <Textarea {...control} rows={2} value={splitMedia(form.fields[name] ?? '').body} readOnly={saving} lang={type.lang ?? undefined}
      ref={(el: HTMLTextAreaElement | null) => { if (el) areas.current.set(name, el); else areas.current.delete(name) }}
      onFocus={e => { lastArea.current = e.currentTarget }} onChange={e => write(name, withBody(form.fields[name] ?? '', e.target.value))} onPaste={e => paste(e, name)} />}</Field>
    <div className="kc-fieldtools">
      <MediaMenu field={name} text={form.fields[name] ?? ''} lang={type.lang} disabled={!!busy} media={media} />
      {!note && <IconButton icon="pin" size={16} label={'Fixar ' + name} aria-pressed={!!sticky} disabled={!!busy} onClick={() => pin(name, !sticky)} />}
    </div>
    <MediaList field={name} text={form.fields[name] ?? ''} disabled={!!busy} media={media} onRemove={item => removeMedia(name, item)} />
  </div>
  const shown = panel ? type.fields.length : SHOWN_FIELDS
  const extra = type.fields.slice(shown)
  const used = extra.filter(f => form.fields[f.name]?.trim()).length
  const tagsField = <Field label="Etiquetas" hint="Use :: para criar níveis, como JLPT::N5.">{control => <TagInput id={control.id} keepCase value={form.tags} onChange={tags => change({ tags })} />}</Field>
  return <div className="kc-write">
    <form ref={sheet} className="kc-glass kc-form" aria-label={note ? 'Editar nota' : 'Novo card'} onSubmit={e => { e.preventDefault(); save() }}>
      {!panel && <h2>{note ? 'Editar nota' : 'Novo card'}</h2>}
      <div className="kc-choices">
        {!note && <Field label="Tipo de nota">{control => <Select {...control} value={form.typeId} disabled={!!busy}
          onChange={e => { if (e.target.value === 'occlusion') return onOcclusion(); const to = find(+e.target.value); if (to) change({ typeId: to.id, fields: carryFields(type, to, form.fields) }) }}>
          {types.filter(t => t.kind !== 'image_occlusion' || t.id === type.id).map(t => <option key={t.id} value={t.id}>{t.name}</option>)}
          <option value="occlusion">Oclusão de imagem</option>
        </Select>}</Field>}
        <Field label="Baralho">{control => <Select {...control} value={form.deckId} disabled={!!busy} onChange={e => change({ deckId: +e.target.value })}>
          {note && saved.deckId === MIXED && <option value={MIXED}>Manter nos baralhos atuais</option>}
          {decks.map(d => <option key={d.id} value={d.id}>{deckLabel(d.name)}</option>)}
        </Select>}</Field>
      </div>
      {type.fields.slice(0, shown).map(row)}
      {/* O botão não rouba o foco: a seleção do texto continua valendo no toque. */}
      {type.kind === 'cloze' && <Button className="kc-cloze" icon="add" kbd="Ctrl+Shift+C" disabled={saving} onMouseDown={e => e.preventDefault()} onClick={addCloze}>Criar lacuna</Button>}
      {clash.length > 0 && dirty && <div className="kc-same" role="status">
        <Icon name="info" size={16} />
        <p>Também mudou em outro lugar: {clash.join(', ')}. Ao salvar, vale o que está aqui. Descartar mudanças mostra a outra versão, e dá para voltar.</p>
      </div>}
      <div role="status">{duplicates.length > 0 && <div className="kc-same">
        <Icon name="info" size={16} />
        <p>Já existe uma nota assim em {duplicates[0].deck_names.map(deckLabel).join(', ') || 'outro baralho'}. Você pode salvar mesmo assim.</p>
        <Button size="sm" onClick={() => openNote(duplicates[0].note_id)}>Abrir a existente</Button>
      </div>}</div>
      {extra.length > 0 && <details className="kc-more"><summary>Mais campos ({extra.length}){used > 0 && ` · ${used} em uso`}</summary>{extra.map(row)}</details>}
      {panel ? tagsField : <details className="kc-more"><summary>Etiquetas{form.tags.length > 0 && ` (${form.tags.length})`}</summary>{tagsField}</details>}
      {error && <div className="kc-same" role="alert"><Icon name="info" size={16} /><p>{error}</p>
        {conflict && <Button size="sm" icon="refresh" onClick={reload}>Recarregar nota</Button>}</div>}
      <div className="kc-save">
        <Button type="submit" variant="primary" icon="check" disabled={!!busy || (!dirty && !pending.length)}>{saving ? 'Salvando…' : note ? 'Salvar' : 'Salvar card'}</Button>
        {dirty && <Button variant="ghost" disabled={!!busy} onClick={discard}>{note ? 'Descartar mudanças' : 'Limpar'}</Button>}
        {note && <Button className="kc-remove" variant="ghost" icon="delete" disabled={!!busy} onClick={remove}>
          {busy === 'delete' ? 'Apagando…' : note.cards.length > 1 ? `Apagar nota (${note.cards.length} cards)` : 'Apagar nota'}</Button>}
      </div>
    </form>
    <details className="kc-glass kc-look" key={String(wide)} open={wide || undefined}>
      <summary>Prévia</summary>
      <NotePreview start={ord} type={type} fields={html} kurisuNotes={note?.kurisu_notes ?? null} />
    </details>
  </div>
}

/** Procura notas iguais enquanto a pessoa digita. É só um aviso: se a busca falhar, nada aparece. */
function useDuplicates(type: NoteType | undefined, fields: Record<string, string>, note?: Note) {
  const [found, setFound] = useState<{ key: string; list: Duplicate[] }>()
  const name = type?.fields[type.sort_field_idx]?.name ?? type?.fields[0]?.name ?? ''
  const value = fields[name] ?? ''
  // Uma nota que já convivia com outra igual não precisa do aviso a cada edição.
  const key = type && value.trim() && value !== note?.fields[name] ? type.id + ':' + value : ''
  useEffect(() => {
    if (!type || !key) return
    let live = true
    const timer = setTimeout(() => {
      cardsApi.duplicates({ notetype_id: type.id, fields: { [name]: value }, exclude_note_id: note?.id })
        .then(r => { if (live) setFound({ key, list: r.duplicates }) }, () => {})
    }, DUPLICATE_MS)
    return () => { live = false; clearTimeout(timer) }
  }, [key]) // eslint-disable-line react-hooks/exhaustive-deps
  return found && found.key === key ? found.list : []
}
