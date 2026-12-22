import { useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button, EmptyState, ErrorState, Field, Icon, Input, ListRow, LoadingState, Modal, Page, Select, StatusChip, pluralize } from '../../../design'
import { getAgent } from '../../../design/core/agents'
import { useLoad } from '../lib/useLoad'
import { cardsApi, type Model, type NewModel } from './api/cardsApi'
import { readModelDraft } from './modelDrafts'
import { exclusive, explainSave, offerUndo, track, useUndo } from './undo'
import { UndoButton } from './UndoButton'
import './cards.css'

const SHOWN = 3 // os demais ficam recolhidos
const HUE = getAgent('kurisu').hue

/** Modelos de card (tipos de nota): `/kurisu/cards/modelos`. */
export default function ModelsScreen() {
  const navigate = useNavigate()
  const { undone } = useUndo()
  const { state, retry } = useLoad(() => cardsApi.models().then(r => [...r.notetypes].sort((a, b) => b.note_count - a.note_count)), [undone])
  const [creating, setCreating] = useState(false)
  const models = state.status === 'ok' ? state.data : undefined
  const add = <Button icon="add" variant="primary" onClick={() => setCreating(true)}>Novo modelo</Button>
  const list = (some: Model[]) => <div className="ds-list">{some.map(m => <ListRow key={m.id} hue={HUE} icon="template" title={m.name}
    meta={[pluralize(m.note_count, 'nota', 'notas'), pluralize(m.fields.length, 'campo', 'campos'), m.kind === 'cloze' ? 'Lacunas' : pluralize(m.templates.length, 'card por nota', 'cards por nota')].join(' · ')}
    trailing={readModelDraft(m.id) && <StatusChip status="planned" label="Rascunho" />} onOpen={() => navigate('/kurisu/cards/modelos/' + m.id)} />)}</div>
  return <Page className="kc-models">
    <div className="kc-row">
      <Button icon="left" variant="ghost" onClick={() => navigate('/kurisu/cards')}>Baralhos</Button>
      <UndoButton hotkey />
    </div>
    <div className="kc-row">
      <div>
        <h2>Modelos de card</h2>
        <p>O modelo define os campos da nota e a aparência dos cards.</p>
      </div>
      {!!models?.length && add}
    </div>
    {state.status === 'loading' && <LoadingState variant="stat" count={2} />}
    {state.status === 'error' && <ErrorState title="Não foi possível abrir os modelos" onRetry={retry} />}
    {models && (models.length ? list(models.slice(0, SHOWN))
      : <EmptyState icon="template" title="Nenhum modelo por aqui" hint="Crie um agora, ou importe um arquivo do Anki em Baralhos: os modelos vêm junto." action={add} />)}
    {models && models.length > SHOWN && <details className="kc-more"><summary>Mais {models.length - SHOWN}</summary>{list(models.slice(SHOWN))}</details>}
    {creating && models && <NewModelModal models={models} onClose={() => setCreating(false)} onCreated={id => navigate('/kurisu/cards/modelos/' + id)} />}
  </Page>
}

type Start = Omit<NewModel, 'name' | 'client_op_id'>
const css = '.card {\n  text-align: center;\n}\n'
const starts: Record<string, Start> = {
  standard: { kind: 'standard', css, lang: null, sort_field_idx: 0, fields: [{ name: 'Frente' }, { name: 'Verso' }],
    templates: [{ name: 'Card 1', qfmt: '{{Frente}}', afmt: '{{FrontSide}}\n\n<hr id="answer">\n\n{{Verso}}' }] },
  cloze: { kind: 'cloze', css, lang: null, sort_field_idx: 0, fields: [{ name: 'Texto' }, { name: 'Extra' }],
    templates: [{ name: 'Lacuna', qfmt: '{{cloze:Texto}}', afmt: '{{cloze:Texto}}\n\n<br>\n\n{{Extra}}' }] },
}
const copyOf = ({ kind, css, lang, sort_field_idx, fields, templates }: Model): Start => ({ kind, css, lang, sort_field_idx,
  fields: fields.map(({ name, sticky, rtl }) => ({ name, sticky, rtl })), templates: templates.map(({ name, qfmt, afmt }) => ({ name, qfmt, afmt })) })

function NewModelModal({ models, onClose, onCreated }: { models: Model[]; onClose: () => void; onCreated: (id: number) => void }) {
  const [name, setName] = useState('')
  const [from, setFrom] = useState('standard')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const last = useRef<{ key: string; id: string }>(undefined) // o mesmo pedido repete o identificador: a rede pode ter caído só na resposta
  const create = () => void exclusive(async () => {
    const source = models.find(m => String(m.id) === from)
    const body = { ...(source ? copyOf(source) : starts[from]), name: name.trim() }
    if (!body.name) return setError('Dê um nome ao modelo.')
    const key = JSON.stringify(body)
    if (last.current?.key !== key) last.current = { key, id: crypto.randomUUID() }
    setBusy(true)
    setError('')
    try {
      const { notetype, revision_id } = await track(cardsApi.createModel({ ...body, client_op_id: last.current.id }))
      offerUndo({ kind: 'type_create', text: `Modelo “${notetype.name}” criado.`, steps: [{ on: 'notetypes', revision: revision_id }] })
      onCreated(notetype.id)
    } catch (err) { setError(explainSave(err)); setBusy(false) }
  })
  return <Modal title="Novo modelo" size="sm" onClose={onClose} footer={<>
    {error && <div className="kc-same" role="alert"><Icon name="info" size={16} /><p>{error}</p></div>}
    <Button variant="ghost" onClick={onClose}>Cancelar</Button>
    <Button variant="primary" icon="check" disabled={busy} onClick={create}>{busy ? 'Criando…' : 'Criar modelo'}</Button>
  </>}>
    <form className="kc-form" onSubmit={e => { e.preventDefault(); create() }}>
      <Field label="Nome">{control => <Input {...control} autoFocus maxLength={200} value={name} onChange={e => setName(e.target.value)} />}</Field>
      <Field label="Começar de">{control => <Select {...control} value={from} onChange={e => setFrom(e.target.value)}>
        <option value="standard">Frente e verso</option>
        <option value="cloze">Texto com lacunas</option>
        {models.filter(m => m.kind !== 'image_occlusion').map(m => <option key={m.id} value={m.id}>Cópia de {m.name}</option>)}
      </Select>}</Field>
    </form>
  </Modal>
}
