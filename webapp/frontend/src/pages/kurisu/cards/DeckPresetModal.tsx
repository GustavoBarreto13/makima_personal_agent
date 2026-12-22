import { useEffect, useRef, useState } from 'react'
import { Button, ErrorState, Field, Icon, Input, LoadingState, Modal, Select, SettingRow, Slider, Toggle, toast } from '../../../design'
import { useLoad } from '../lib/useLoad'
import { cardsApi, type Deck } from './api/cardsApi'
import { equalValue, presetForm, readPreset, type Preset, type PresetErrors, type PresetForm, type PresetValues } from './core/presets'
import { exclusive, explainSave, isFinal, offerUndo, onUndone, track, type Step } from './undo'
import { LoadSimulator, WeightsTuner } from './PresetTuning'
import { useKept } from './useKept'
import './cards.css'

const NEW = 0 // opções novas, só para este baralho
const DEFAULT = 'Padrão' // o servidor o reconhece pelo nome
const DAYS = ['Segunda', 'Terça', 'Quarta', 'Quinta', 'Sexta', 'Sábado', 'Domingo']
const LOADS = [[1, 'Normal'], [0.5, 'Mais leve'], [0, 'O mínimo']] as const
const ORDERS = [['due_asc', 'Mais antigas primeiro'], ['retrievability_asc', 'Mais esquecidas primeiro'], ['retrievability_desc', 'Mais lembradas primeiro'],
  ['difficulty_asc', 'Mais fáceis primeiro'], ['interval_asc', 'Intervalos curtos primeiro'], ['random', 'Sorteadas']] as const
const MIXES = [['after', 'Depois das revisões'], ['mix', 'Misturados'], ['before', 'Antes das revisões']] as const
const LABELS: Record<keyof PresetForm, string> = {
  name: 'Nome', new_per_day: 'Novos por dia', reviews_per_day: 'Revisões por dia', desired_retention: 'Quanto você quer lembrar',
  learning_steps_sec: 'Passos ao aprender', relearning_steps_sec: 'Passos ao reaprender', max_interval_days: 'Intervalo máximo (dias)',
  easy_days: 'Dias mais leves', bury_new_siblings: 'Novos da mesma nota', bury_review_siblings: 'Revisões da mesma nota',
  bury_interday_learning_siblings: 'Em aprendizado da mesma nota', leech_threshold: 'Esquecimentos até avisar', leech_action: 'Quando um card trava',
  review_sort_order: 'Ordem das revisões', new_mix_mode: 'Cards novos', autoplay_audio: 'Tocar o áudio sozinho',
}
const BASIC = new Set<string>(['new_per_day', 'reviews_per_day', 'desired_retention'])
const pretty = (name: string) => name.split('::').join(' / ')

/** Opções de estudo de um baralho. Um conjunto de opções (preset) pode valer para vários baralhos. */
export function DeckPresetModal({ deck, onClose, onSaved }: { deck: Deck; onClose: () => void; onSaved: () => void }) {
  const [reads, setReads] = useState(0)
  useEffect(() => onUndone(action => { if (action.steps || action.lostWeights) setReads(n => n + 1) }), [])
  const { state, retry } = useLoad(async () => {
    const [{ presets }, fresh] = await Promise.all([cardsApi.presets(), cardsApi.decks()])
    return { presets, decks: fresh.decks }
  }, [reads])
  const data = useKept(state)
  const current = data?.decks.find(d => d.id === deck.id) ?? deck
  if (data?.presets.length) return <Options deck={current} decks={data.decks} presets={data.presets} onClose={onClose} onSaved={onSaved} reload={() => setReads(n => n + 1)} />
  return <Modal title={'Opções de ' + pretty(deck.name)} onClose={onClose}>
    {state.status === 'loading' ? <LoadingState variant="stat" count={2} /> : <ErrorState title="Não foi possível abrir as opções" onRetry={retry} />}
  </Modal>
}

const ownOf = (deck: Deck, presets: Preset[]) => presets.find(p => p.id === deck.preset_id) ?? presets.find(p => p.name === DEFAULT) ?? presets[0]

function Options({ deck, decks, presets: loaded, onClose, onSaved, reload }: {
  deck: Deck; decks: Deck[]; presets: Preset[]; onClose: () => void; onSaved: () => void; reload: () => void
}) {
  const [presets, setPresets] = useState(loaded)
  const own = ownOf(deck, presets)
  const [id, setId] = useState(own.id)
  const [source, setSource] = useState(own) // de onde saem os valores: as próprias opções ou, nas novas, as copiadas
  const [form, setForm] = useState(() => presetForm(own))
  const [errors, setErrors] = useState<PresetErrors>({})
  const [error, setError] = useState('')
  const [task, setTask] = useState<'save' | 'delete'>()
  const more = useRef<HTMLDetailsElement>(null)
  const body = useRef<HTMLDivElement>(null)
  const lostName = useRef<string>(undefined) // criação sem resposta: pode ter dado certo
  const offered = useRef(new Set<number>())
  const created = useRef(new Set<number>()) // opções criadas nesta janela

  // Recarregar (depois de um Desfazer, por exemplo) atualiza só o que a pessoa não mexeu.
  const seen = useRef({ loaded, own })
  useEffect(() => {
    if (seen.current.loaded === loaded) return
    const before = seen.current.own
    const next = ownOf(deck, loaded)
    seen.current = { loaded, own: next }
    setPresets(loaded)
    if (id === NEW) return
    const start = presetForm(source)
    const typed = Object.fromEntries(Object.entries(form).filter(([key, value]) => !equalValue(value, start[key as keyof PresetForm])))
    const touched = Object.keys(typed).length > 0
    const found = loaded.find(p => p.id === id)
    if (!found && (touched || created.current.has(id))) {
      // As opções sumiram, mas os valores são da pessoa: ficam prontos para virar opções novas.
      setSource(next)
      return setId(NEW)
    }
    const target = found && (touched || id !== before.id) ? found : next
    setId(target.id)
    setSource(target)
    setForm({ ...presetForm(target), ...typed })
  }, [loaded, deck, id, source, form])

  const { changes, errors: wrong } = readPreset(form, source)
  const edited = Object.keys(changes).length + Object.keys(wrong).length > 0
  const dirty = edited || id !== own.id
  const users = decks.filter(d => d.id !== deck.id && !d.is_filtered && d.preset_id === id).map(d => pretty(d.name))
  const change = (part: Partial<PresetForm>) => { setError(''); setErrors({}); setForm(old => ({ ...old, ...part })) }

  function freeName() {
    const taken = new Set(presets.map(p => p.name))
    const base = pretty(deck.name).slice(0, 110)
    let name = base
    for (let n = 2; taken.has(name); n++) name = base + ' ' + n
    return name
  }
  function choose(next: number) {
    setErrors({})
    setError('')
    setId(next)
    // Nas opções novas valem os valores que já estão na tela.
    if (next === NEW) return setForm(old => ({ ...old, name: freeName() }))
    const preset = presets.find(p => p.id === next)!
    setSource(preset)
    setForm(presetForm(preset))
  }

  /** Cria as opções novas. Se a resposta da tentativa anterior se perdeu, aproveita as que ficaram prontas. */
  async function create(name: string) {
    const known = new Set(presets.map(p => p.id))
    if (lostName.current === name) {
      const found = (await cardsApi.presets()).presets.find(p => p.name === name && !known.has(p.id))
      if (found) return found
    }
    lostName.current = name
    const { id: _id, fsrs_weights, ...rest } = { ...source, ...changes, name }
    const values = Object.fromEntries((Object.keys(LABELS) as (keyof PresetValues)[]).map(key => [key, rest[key]])) as unknown as PresetValues
    try { return (await track(cardsApi.createPreset({ ...values, fsrs_weights }))).preset }
    catch (err) { if (isFinal(err)) lostName.current = undefined; throw err }
  }
  /** O servidor não confere versão nas opções: relê antes de gravar, para não passar por cima de outro aparelho. */
  async function moved() {
    const fresh = (await cardsApi.presets()).presets
    const latest = fresh.find(p => p.id === id)
    if (!latest) throw new Error('gone')
    const keys = (Object.keys(changes) as (keyof PresetValues)[]).filter(key => !equalValue(latest[key], source[key]) && !equalValue(latest[key], changes[key]))
    if (!keys.length) return false
    const kept = Object.fromEntries((Object.keys(changes) as (keyof PresetForm)[]).map(key => [key, form[key]]))
    setPresets(fresh)
    setSource(latest)
    setForm({ ...presetForm(latest), ...kept })
    setError(`Também mudou em outro lugar: ${keys.map(key => LABELS[key]).join(', ')}. Nada foi salvo. Se salvar de novo, vale o que está aqui.`)
    return true
  }

  async function save() {
    if (Object.keys(wrong).length) {
      setErrors(wrong)
      if (more.current && Object.keys(wrong).some(key => !BASIC.has(key))) more.current.open = true
      requestAnimationFrame(() => body.current?.querySelector<HTMLElement>('[aria-invalid=true]')?.focus())
      return
    }
    const ran = await exclusive(async () => {
      setTask('save')
      setError('')
      const steps: Step[] = []
      let done = false
      let target = id
      try {
        if (id === NEW) {
          const preset = await create(form.name.trim())
          target = preset.id
          created.current.add(preset.id)
          steps.push({ createdPreset: preset.id })
          // Uma nova tentativa segue daqui, sem criar outra.
          setPresets(old => [...old, preset])
          setSource(preset)
          setForm(presetForm(preset))
          setId(preset.id)
        } else if (edited) {
          if (await moved()) return
          const { revision_id } = await track(cardsApi.editPreset(id, changes))
          if (revision_id) steps.push({ on: 'presets', revision: revision_id })
        }
        if (target !== deck.preset_id) {
          const { revision_id } = await track(cardsApi.editDeck(deck.id, { preset_id: target }))
          if (revision_id) steps.push({ on: 'decks', revision: revision_id })
        }
        done = true
      } catch (err) {
        const gone = err instanceof Error && err.message === 'gone'
        setError(gone ? 'Estas opções foram apagadas em outro lugar. Escolha outras, ou crie opções novas só para este baralho.' : explainSave(err))
      } finally {
        // O que já foi gravado pode ser desfeito mesmo se o resto falhou; ao tentar de novo, não entra duas vezes.
        const fresh = steps.filter(s => 'createdPreset' in s || !offered.current.has(s.revision))
        fresh.forEach(s => { if ('revision' in s) offered.current.add(s.revision) })
        if (fresh.length) {
          offerUndo({ kind: 'preset', text: done ? 'Opções salvas.' : 'Uma parte das opções foi salva.', steps: fresh })
          onSaved()
        }
        setTask(undefined)
      }
      if (done) {
        if (!steps.length) toast('As opções já estavam assim.')
        onClose()
      }
    })
    if (!ran) toast('Só um instante: a ação anterior está terminando.')
  }

  const remove = () => void exclusive(async () => {
    setTask('delete')
    setError('')
    try {
      const { revision_id } = await track(cardsApi.deletePreset(id))
      offerUndo({ kind: 'preset_delete', text: `Opções “${source.name}” apagadas.`, steps: [{ on: 'presets', revision: revision_id }] })
      choose(own.id)
      reload()
    } catch (err) { setError(explainSave(err)) } finally { setTask(undefined) }
  })

  const input = (key: 'name' | 'new_per_day' | 'reviews_per_day' | 'max_interval_days' | 'leech_threshold' | 'learning_steps_sec' | 'relearning_steps_sec', hint?: string) =>
    <Field label={LABELS[key]} hint={hint} error={errors[key]}>{control => <Input {...control} value={form[key]} maxLength={120}
      inputMode={key === 'name' || key.endsWith('_sec') ? undefined : 'numeric'} disabled={key === 'name' && source.name === DEFAULT && id !== NEW}
      onChange={e => change({ [key]: e.target.value })} />}</Field>
  const select = (key: 'leech_action' | 'review_sort_order' | 'new_mix_mode', options: readonly (readonly [string, string])[]) =>
    <Field label={LABELS[key]}>{control => <Select {...control} value={form[key]} onChange={e => change({ [key]: e.target.value })}>
      {options.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</Select>}</Field>
  const toggle = (key: 'bury_new_siblings' | 'bury_review_siblings' | 'bury_interday_learning_siblings' | 'autoplay_audio') =>
    <SettingRow title={LABELS[key]}><Toggle label={LABELS[key]} checked={form[key]} onChange={on => change({ [key]: on })} /></SettingRow>
  const unused = id !== NEW && id !== own.id && !users.length && source.name !== DEFAULT
  return <Modal title={'Opções de ' + pretty(deck.name)} onClose={onClose} dirty={dirty} footer={<>
    {error && <div className="kc-same" role="alert"><Icon name="info" size={16} /><p>{error}</p></div>}
    <Button variant="primary" icon="check" disabled={!!task || !dirty} onClick={() => void save()}>{task === 'save' ? 'Salvando…' : 'Salvar'}</Button>
  </>}>
    <div className="kc-options" ref={body}>
      <Field label="Opções usadas" hint={edited && id !== NEW ? 'Salve antes de trocar, ou leve as mudanças para opções novas.' : undefined}>{control => <Select {...control} value={id} onChange={e => choose(+e.target.value)}>
        {presets.map(p => <option key={p.id} value={p.id} disabled={edited && p.id !== id}>{p.name}</option>)}
        <option value={NEW}>Novas, só para este baralho</option>
      </Select>}</Field>
      {users.length > 0 && <p className="kc-hint">Também vale para {users.slice(0, 2).join(', ')}{users.length > 2 && ` e mais ${users.length - 2}`}.</p>}
      <div className="kc-choices">{input('new_per_day')}{input('reviews_per_day')}</div>
      <Slider magnetic label={LABELS.desired_retention} min={70} max={99} value={Math.round(form.desired_retention * 100)} format={v => v + '%'}
        ends={['Menos revisões', 'Mais revisões']} onChange={v => change({ desired_retention: v / 100 })} />
      {id !== NEW && <LoadSimulator preset={source} retention={form.desired_retention} onPick={desired_retention => change({ desired_retention })} />}
      <details className="kc-more" ref={more}><summary>Avançado</summary>
        <section><h3>Passos</h3>
          <div className="kc-choices">{input('learning_steps_sec', 'Esperas curtas, como 1m 10m 1d.')}{input('relearning_steps_sec', 'Depois de um Errei.')}</div>
          {input('max_interval_days')}
        </section>
        <section><h3>{LABELS.easy_days}</h3>
          <p className="kc-hint">Nestes dias caem menos revisões; elas vão para os dias por perto.</p>
          <div className="kc-days">{DAYS.map((day, i) => <Field key={day} label={day}>{control => <Select {...control} value={form.easy_days[i]}
            onChange={e => change({ easy_days: form.easy_days.map((old, j) => j === i ? +e.target.value : old) })}>
            {LOADS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            {!LOADS.some(([value]) => value === form.easy_days[i]) && <option value={form.easy_days[i]}>{Math.round(form.easy_days[i] * 100)}%</option>}
          </Select>}</Field>)}</div>
        </section>
        <section><h3>Deixar para amanhã</h3>
          <p className="kc-hint">Depois de responder um card, os outros da mesma nota esperam o dia seguinte.</p>
          {toggle('bury_new_siblings')}{toggle('bury_review_siblings')}{toggle('bury_interday_learning_siblings')}
        </section>
        <section><h3>Cards que travam</h3>
          <div className="kc-choices">{input('leech_threshold')}{select('leech_action', [['tag_only', 'Só marcar com etiqueta'], ['suspend', 'Marcar e suspender']])}</div>
        </section>
        <section><h3>Ordem e áudio</h3>
          <div className="kc-choices">{select('review_sort_order', ORDERS)}{select('new_mix_mode', MIXES)}</div>
          {toggle('autoplay_audio')}
        </section>
        {id !== NEW && <WeightsTuner preset={source} users={users} disabled={!!task} onApplied={reload} />}
        <section><h3>Estas opções</h3>
          {input('name', source.name === DEFAULT && id !== NEW ? 'As opções padrão mantêm este nome.' : undefined)}
          {unused && <Button variant="ghost" icon="delete" disabled={!!task || edited} onClick={remove}>{task === 'delete' ? 'Apagando…' : 'Apagar estas opções'}</Button>}
        </section>
      </details>
    </div>
  </Modal>
}
