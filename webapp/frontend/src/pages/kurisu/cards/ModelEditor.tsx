import { useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button, EmptyState, ErrorState, Field, Icon, IconButton, Input, LoadingState, Page, SegmentedControl, Select, pluralize, toast, useBreakpoint, useHotkeys } from '../../../design'
import { CodeEditor } from '../../../design/ui/note-editor'
import { ApiError } from '../../../lib/api'
import { useLoad } from '../lib/useLoad'
import { cardsApi, type Model, type NoteType } from './api/cardsApi'
import { adopt, formOf, merge, modelProblem, nextChange, sampleFields, type ModelForm, type TemplateForm } from './core/models'
import { readModelDraft, writeModelDraft, type PendingModel } from './modelDrafts'
import { NotePreview } from './NotePreview'
import { exclusive, explainSave, forgetParts, isFinal, offerUndo, onUndone, track, type Step } from './undo'
import { UndoButton } from './UndoButton'
import { useKept } from './useKept'
import './cards.css'

type Side = 'front' | 'back' | 'css'
const SIDES = [{ value: 'front', label: 'Frente' }, { value: 'back', label: 'Verso' }, { value: 'css', label: 'Estilo' }] as const
const LANGS = [['', 'Automático'], ['ja', 'Japonês'], ['en', 'Inglês'], ['pt-BR', 'Português']]
const MAX_REQUESTS = 3 // renomear e reordenar juntos levam dois
const LIST = '/kurisu/cards/modelos'

/** Editor de um modelo de card: `/kurisu/cards/modelos/<id>`. */
export default function ModelEditor({ id }: { id: number }) {
  const navigate = useNavigate()
  const close = () => navigate(LIST)
  const [reloads, setReloads] = useState(0)
  useEffect(() => onUndone((action, refused) => { if (!refused && (action.steps || action.model?.id === id)) setReloads(n => n + 1) }), [id])
  const { state, retry } = useLoad(async () => ({
    model: await cardsApi.model(id).then(r => r.notetype, err => { if (err instanceof ApiError && err.status === 404) return null; throw err }) }), [id, reloads])
  const data = useKept(state)
  return <Page className="kc-models">
    <div className="kc-row">
      <Button icon="left" variant="ghost" onClick={close}>Modelos</Button>
      <UndoButton hotkey />
    </div>
    {state.status === 'loading' && <LoadingState variant="stat" count={2} />}
    {state.status === 'error' && !data && <ErrorState title="Não foi possível abrir o modelo" onRetry={retry} />}
    {data && (data.model ? <Editor model={data.model} close={close} reload={() => setReloads(n => n + 1)} />
      : <EmptyState icon="template" title="Este modelo não está mais aqui" hint="Ele pode ter sido apagado ou a criação dele foi desfeita." action={<Button variant="primary" onClick={close}>Ver modelos</Button>} />)}
  </Page>
}

function start(model: Model): { saved: Model; form: ModelForm; clash: string[]; pending?: PendingModel } {
  const draft = readModelDraft(model.id)
  if (!draft) return { saved: model, form: formOf(model), clash: [] }
  // Com um pedido sem resposta, a diferença pode ser ele mesmo: salvar confere antes de juntar.
  if (draft.pending) return { saved: draft.base, form: draft.form, pending: draft.pending, clash: [] }
  return { saved: model, ...merge(formOf(draft.base), formOf(model), draft.form) }
}

function Editor({ model, close, reload }: { model: Model; close: () => void; reload: () => void }) {
  const [first] = useState(() => start(model))
  const [saved, setSaved] = useState(first.saved)
  const [form, setForm] = useState(first.form)
  const [pending, setPending] = useState<PendingModel | undefined>(first.pending)
  const [clash, setClash] = useState(first.clash)
  const [side, setSide] = useState<Side>('front')
  const [picked, setPicked] = useState(form.templates[0].key)
  const [task, setTask] = useState<'save' | 'delete'>()
  const [error, setError] = useState('')
  const [conflict, setConflict] = useState(false)
  const wide = !['sm', 'md'].includes(useBreakpoint())
  const dirty = useMemo(() => !!nextChange(saved, form), [saved, form])
  const now = useRef(form) // a resposta do servidor chega depois: vale o texto de agora, não o do clique
  now.current = form
  const alive = useRef(false)
  useEffect(() => { alive.current = true; return () => { alive.current = false } }, [])

  // Recarregar ou desfazer troca o conteúdo sem recriar a tela: o lado, o card e as seções abertas ficam como estão.
  function adoptModel(from: Model) {
    const next = start(from)
    setSaved(next.saved)
    setForm(next.form)
    setPending(next.pending)
    setClash(next.clash)
    setError('')
    setConflict(false)
  }
  const shownModel = useRef(model)
  useEffect(() => {
    if (shownModel.current === model) return
    shownModel.current = model
    adoptModel(model)
  }, [model])
  // O rascunho devolvido pelo Desfazer entra na hora: esperar a recarga daria tempo de escrever por cima dele.
  useEffect(() => onUndone((action, refused) => { if (!refused && action.model?.id === saved.id) adoptModel(saved) }), [saved])

  // Rascunho: sair, recarregar ou perder a conexão não apaga o que foi escrito.
  useEffect(() => { writeModelDraft(model.id, dirty || pending ? { base: saved, form, pending } : undefined) }, [model.id, saved, form, pending, dirty])

  const index = Math.max(0, form.templates.findIndex(t => t.key === picked))
  const template = form.templates[index]
  const standard = saved.kind === 'standard'
  const change = (part: Partial<ModelForm>) => { setError(''); setForm(old => ({ ...old, ...part })) }
  const edit = (key: string, part: Partial<TemplateForm>) => { setError(''); setForm(old => ({ ...old, templates: old.templates.map(t => t.key === key ? { ...t, ...part } : t) })) }

  async function save() {
    const problem = modelProblem(form)
    if (problem) return setError(problem)
    if (!dirty && !pending) return
    const ran = await exclusive(async () => {
      setTask('save')
      setError('')
      setConflict(false)
      let type = saved
      let mine = form
      let open = pending
      const steps: Step[] = []
      const said = new Set<string>()
      let [made, gone] = [0, 0]
      const keep = (next?: PendingModel) => {
        open = next
        if (alive.current) { mine = now.current; setPending(next) }
        writeModelDraft(model.id, next || nextChange(type, mine) ? { base: type, form: mine, pending: next } : undefined)
      }
      try {
        for (let i = 0; i < MAX_REQUESTS; i++) {
          if (!open) {
            const next = nextChange(type, mine)
            if (!next || modelProblem(mine)) break
            keep({ snapshot: next.snapshot, body: { ...next.body, base_version: type.version, client_op_id: crypto.randomUUID() } })
          }
          const { snapshot, body } = open!
          const reply = await track(cardsApi.editModel(type.id, body)).catch(err => { if (isFinal(err)) keep(); throw err })
          if (alive.current) mine = now.current
          const joined = merge(adopt(snapshot, snapshot), formOf(reply.notetype), adopt(mine, snapshot))
          type = reply.notetype
          mine = now.current = joined.form
          setSaved(type)
          setForm(mine)
          setClash(joined.clash)
          setPicked(old => { const at = snapshot.templates.findIndex(t => t.key === old); return at < 0 ? old : 't' + at })
          keep()
          if (reply.revision_id) steps.push({ on: 'notetypes', revision: reply.revision_id })
          reply.avisos.forEach(text => said.add(text))
          made += reply.cards_criados
          gone += reply.cards_removidos
        }
        if (!steps.length) toast('O modelo já estava assim.')
      } catch (err) {
        const stale = isFinal(err) && err.status === 409
        const text = stale ? 'Este modelo mudou em outro lugar. Seu texto continua aqui. Recarregue para juntar as duas versões.' : explainSave(err)
        setConflict(stale)
        setError(text)
        if (!alive.current) toast(text)
      } finally {
        if (steps.length) {
          forgetParts(model.id)
          offerUndo({ kind: 'type_update', steps, text: ['Modelo salvo.', made > 0 && pluralize(made, 'card criado', 'cards criados') + '.',
            gone > 0 && pluralize(gone, 'card removido', 'cards removidos') + '.', ...said].filter(Boolean).join(' ') })
        }
        setTask(undefined)
      }
    })
    if (!ran) toast('Só um instante: a ação anterior está terminando.')
  }

  function discard() {
    offerUndo({ kind: 'type_discard', text: 'Mudanças descartadas.', model: { id: model.id, draft: { base: saved, form, pending } } })
    writeModelDraft(model.id)
    setError('')
    setClash([])
    setPending(undefined)
    setForm(formOf(saved))
    if (pending || conflict) reload() // o que está salvo pode já ser outro
    setConflict(false)
  }

  const remove = () => void exclusive(async () => {
    setTask('delete')
    setError('')
    try {
      const { revision_id } = await track(cardsApi.deleteModel(model.id))
      offerUndo({ kind: 'type_delete', text: `Modelo “${saved.name}” apagado.`, steps: [{ on: 'notetypes', revision: revision_id }] })
      if (alive.current) close()
    } catch (err) { setError(explainSave(err)) } finally { setTask(undefined) }
  })

  function addCard() {
    const key = crypto.randomUUID()
    const names = new Set(form.templates.map(t => t.name))
    let n = form.templates.length + 1
    while (names.has('Card ' + n)) n++
    change({ templates: [...form.templates, { key, name: 'Card ' + n, qfmt: `{{${form.fields.at(-1)!.name}}}`, afmt: `{{FrontSide}}\n\n<hr id="answer">\n\n{{${form.fields[0].name}}}` }] })
    setPicked(key)
    if (side === 'css') setSide('front')
  }
  function dropCard() {
    offerUndo({ kind: 'type_part', text: `“${template.name}” saiu do modelo.`, model: { id: model.id, draft: { base: saved, form }, part: { index, template } } })
    change({ templates: form.templates.filter(t => t !== template) })
  }
  function move(at: number, by: number) {
    const fields = [...form.fields]
    const [field] = fields.splice(at, 1)
    fields.splice(at + by, 0, field)
    change({ fields })
  }
  function dropField(at: number) {
    const field = form.fields[at]
    offerUndo({ kind: 'type_part', text: `Campo “${field.name || 'sem nome'}” removido.`, model: { id: model.id, draft: { base: saved, form }, part: { index: at, field } } })
    const fields = form.fields.filter(f => f !== field)
    change({ fields, sort: form.sort === field.key ? fields[0].key : form.sort })
  }

  const latest = useRef(save)
  useEffect(() => { latest.current = save })
  useHotkeys([{ keys: 'mod+enter', global: true, handler: e => { if (!e.defaultPrevented) { e.preventDefault(); void latest.current() } } }])

  const text = side === 'css' ? form.css : side === 'front' ? template.qfmt : template.afmt
  const write = (value: string) => side === 'css' ? change({ css: value }) : edit(template.key, side === 'front' ? { qfmt: value } : { afmt: value })
  const sample = useMemo(() => sampleFields(saved.kind, form), [saved.kind, form])
  const shown = useMemo<NoteType>(() => ({ id: saved.id, name: form.name, kind: saved.kind, lang: form.lang || null, css: form.css, sort_field_idx: 0,
    fields: Object.keys(sample).map(name => ({ name })), templates: form.templates.map((t, ord) => ({ ...t, ord })) }), [saved, form, sample])

  // Com notas, o servidor só aceita tirar o último card.
  const removable = standard && form.templates.length > 1 && (!saved.note_count || index === form.templates.length - 1)
  const added = form.templates.filter(t => t.ord === undefined)
  const removed = saved.templates.filter(t => !form.templates.some(f => f.ord === t.ord))
  const quote = (list: { name: string }[]) => list.map(t => `“${t.name}”`).join(', ')
  const notes = pluralize(saved.note_count, 'nota', 'notas')
  const busy = !!task
  return <div className="kc-write">
    <form className="kc-glass kc-form" aria-label="Editar modelo" onSubmit={e => { e.preventDefault(); void save() }}>
      <Field label="Nome do modelo">{control => <Input {...control} maxLength={200} value={form.name} onChange={e => change({ name: e.target.value })} />}</Field>
      <div className="kc-row">
        <SegmentedControl label="Parte do modelo" value={side} onChange={setSide} options={[...SIDES]} />
        {form.templates.length > 1 && <Select className="kc-pick" aria-label="Card do modelo" value={template.key} onChange={e => setPicked(e.target.value)}>
          {form.templates.map(t => <option key={t.key} value={t.key}>{t.name}</option>)}
        </Select>}
      </div>
      <div>
        <CodeEditor key={side === 'css' ? side : template.key + side} className="kc-code" value={text} lang={side === 'css' ? 'css' : 'html'} onChange={write} onSubmit={() => void latest.current()}
          label={side === 'css' ? 'Estilo (CSS)' : `${side === 'front' ? 'Frente' : 'Verso'} (HTML)`} />
        <p className="kc-hint">{side === 'css' ? 'O estilo vale para todos os cards deste modelo.' : <>Campos: {form.fields.filter(f => f.name.trim()).map(f => <code key={f.key}>{`{{${saved.kind === 'cloze' && f === form.fields[0] ? 'cloze:' : ''}${f.name}}}`}</code>)}</>}</p>
      </div>
      <details className="kc-more"><summary>Campos ({form.fields.length})</summary>
        <ul className="kc-parts">{form.fields.map((f, i) => <li key={f.key}>
          <Input aria-label={'Campo ' + (i + 1)} maxLength={100} value={f.name} onChange={e => change({ fields: form.fields.map(x => x === f ? { ...x, name: e.target.value } : x) })} />
          <IconButton icon="up" label={`Subir ${f.name}`} disabled={!i} onClick={() => move(i, -1)} />
          <IconButton icon="down" label={`Descer ${f.name}`} disabled={i === form.fields.length - 1} onClick={() => move(i, 1)} />
          {!f.from && <IconButton icon="close" label={`Remover ${f.name || 'campo'}`} onClick={() => dropField(i)} />}
        </li>)}</ul>
        <Button size="sm" icon="add" onClick={() => change({ fields: [...form.fields, { key: crypto.randomUUID(), name: '' }] })}>Adicionar campo</Button>
        <p className="kc-hint">Renomear leva junto o texto das notas. Um campo já salvo não pode ser removido.</p>
      </details>
      {standard && <details className="kc-more"><summary>Cards por nota ({form.templates.length})</summary>
        <Field label="Nome do card aberto">{control => <Input {...control} value={template.name} onChange={e => edit(template.key, { name: e.target.value })} />}</Field>
        <div className="kc-links">
          <Button size="sm" icon="add" onClick={addCard}>Adicionar card</Button>
          {removable && <Button size="sm" variant="ghost" icon="delete" onClick={dropCard}>Remover “{template.name}”</Button>}
        </div>
      </details>}
      <details className="kc-more"><summary>Avançado</summary>
        <div className="kc-choices">
          <Field label="Campo que identifica a nota" hint="Usado na busca e para achar repetidas.">{control => <Select {...control} value={form.sort} onChange={e => change({ sort: e.target.value })}>
            {form.fields.map(f => <option key={f.key} value={f.key}>{f.name}</option>)}
          </Select>}</Field>
          <Field label="Idioma">{control => <Select {...control} value={form.lang} onChange={e => change({ lang: e.target.value })}>
            {LANGS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            {!LANGS.some(([value]) => value === form.lang) && <option value={form.lang}>{form.lang}</option>}
          </Select>}</Field>
        </div>
        {saved.anki_mid < 0 ? <p className="kc-hint">Este modelo veio com o app e não pode ser apagado.</p>
          : saved.note_count > 0 ? <p className="kc-hint">Este modelo tem {notes}, por isso não pode ser apagado.</p>
          : <Button variant="ghost" icon="delete" disabled={busy} onClick={remove}>{task === 'delete' ? 'Apagando…' : 'Apagar modelo'}</Button>}
      </details>
      {clash.length > 0 && dirty && <div className="kc-same" role="status"><Icon name="info" size={16} />
        <p>Também mudou em outro lugar: {clash.join(', ')}. Ao salvar, vale o que está aqui. Descartar mudanças mostra a outra versão, e dá para voltar.</p></div>}
      {saved.note_count > 0 && added.length + removed.length > 0 && <div className="kc-same" role="status"><Icon name="info" size={16} />
        <p>{[added.length && `Ao salvar, entra ${quote(added)} em ${notes}.`, removed.length && `Ao salvar, sai ${quote(removed)} de ${notes}, com o agendamento.`].filter(Boolean).join(' ')} Dá para desfazer depois.</p></div>}
      <div className="kc-save">
        {/* No celular esta barra é fixa: aqui dentro o aviso nunca fica escondido atrás dela. */}
        {error && <div className="kc-same" role="alert"><Icon name="info" size={16} /><p>{error}</p>
          {conflict && <Button size="sm" icon="refresh" onClick={reload}>Recarregar modelo</Button>}</div>}
        <Button type="submit" variant="primary" icon="check" kbd="Ctrl+Enter" disabled={busy || (!dirty && !pending)}>{task === 'save' ? 'Salvando…' : 'Salvar'}</Button>
        {(dirty || pending) && <Button variant="ghost" disabled={busy} onClick={discard}>Descartar mudanças</Button>}
      </div>
    </form>
    <details className="kc-glass kc-look" key={String(wide)} open={wide || undefined}>
      <summary>Prévia</summary>
      <NotePreview type={shown} fields={sample} kurisuNotes={null} focus={{ ord: standard ? index : undefined, side: side === 'css' ? undefined : side }} />
    </details>
  </div>
}
