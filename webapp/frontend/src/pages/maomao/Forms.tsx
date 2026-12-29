// Formulários da Maomao (spec 084): sempre curtos, tudo opcional, sem culpa. Todos usam só componentes do design/.
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Button, CancelButton, Chip, confirm, Field, Img, Input, Modal, NumberInput, SegmentedControl, Textarea, toast } from '../../design'
import { carried, dropCarried } from '../../incoming/carry'
import { askOnce } from '../../media/consent'
import { PhotoButtons } from '../../media/PhotoPicker'
import { useFormDraft } from '../../lib/useFormDraft'
import type { Actions } from './MaomaoShell'
import { api } from '../../lib/api'
import {
  base,
  undoCreated,
  blockLabels,
  chipLabels,
  consistencyLabels,
  getDay,
  getFreezer,
  getRecipes,
  levelLabels,
  mainBlocks,
  portionLabels,
  portionsByRecipe,
  keepPhoto,
  sendPhoto,
  shortDay,
  today,
  liquidKinds,
  type Block,
  type Bottle,
  type FreezerItem,
  type Meal,
  type Portion,
  type Supplement,
  type Vision,
} from './maomao'

/** Grupo rotulado de chips/segmentos (não há um <input> único para ligar ao rótulo, então usa role=group). */
function Group({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <div className="ds-field" role="group" aria-label={label}>
      <span className="mm-label">{label}</span>
      {children}
      {hint ? <span className="ds-hint">{hint}</span> : null}
    </div>
  )
}

type Run = Actions['run']
type FormProps = { run: Run; close: () => void; busy: boolean; day: string }

/** Uma porção do freezer que dá para escolher no montador (já somada por receita). */
type Pick = { recipeId: number; name: string; portions: number; category: string }

/** Foto já guardada e, só se a pessoa pediu, a leitura da IA para conferir antes de salvar. */
type PhotoDraft = { photoId: string; file: File; preview: string | null; vision: Vision | null; failed: boolean }

/** Resumo editável da leitura da IA (alimentos, textura e grupos). Nada aqui julga o prato. */
function VisionReading({ draft }: { draft: PhotoDraft }) {
  const v = draft.vision
  return (
    <div className="mm-photo-preview">
      {/* `ratio` reserva a altura: sem ele a caixa fica com altura zero e a foto some. */}
      {draft.preview ? <Img src={draft.preview} alt="Foto do prato" ratio="square" className="mm-photo-big" /> : null}
      <div className="mm-row-body">
        {!draft.failed && !v ? <span className="mm-soft">Foto guardada. Ninguém leu.</span> : draft.failed || !v ? (
          <span className="mm-soft">A IA não conseguiu ler esta foto. Descreva o prato do seu jeito e salve normalmente.</span>
        ) : (
          <>
            {v.foods?.length ? <span><strong>Vi:</strong> {v.foods.join(', ')}</span> : null}
            {v.texture_prep ? <span className="mm-soft">Textura e preparo: {v.texture_prep}</span> : null}
            {v.nutrient_groups?.length ? <span className="mm-soft">Grupos: {v.nutrient_groups.join(', ')}</span> : null}
          </>
        )}
      </div>
    </div>
  )
}

/** Confirma a remoção do plano ou registro na lista e no editor. */
export function RemoveMeal({ meal, run, editing = false, busy }: { meal: Meal; run: Run; editing?: boolean; busy?: boolean }) {
  const remove = async () => {
    const planned = meal.status === 'planejado'
    const ok = await confirm({
      title: planned ? 'Tirar do plano?' : 'Tirar este registro?',
      body: `${meal.title || blockLabels[meal.block]} · ${shortDay(meal.day)}`,
      confirmLabel: 'Tirar',
    })
    if (ok) run(() => api.del(`${base}/meals/${meal.id}`), planned ? 'Plano removido' : 'Registro removido', editing ? undefined : () => undefined)
  }
  return (
    <Button size={editing ? undefined : 'sm'} variant="ghost" icon="close" aria-label={editing ? undefined : `Tirar ${meal.title || blockLabels[meal.block]}`} disabled={busy} onClick={remove}>
      {editing ? 'Remover' : 'Tirar'}
    </Button>
  )
}

/**
 * Registrar ou planejar um bloco do dia (ou editar uma refeição já registrada).
 * Topo: "Já comi" × "Planejar bloco"; o prato aparece logo de cara; freezer e foto são atalhos opcionais.
 */
export function MealForm({ run, close, busy, day, block: start, planning = false, meal, openFreezer = false }: FormProps & { block: Block; planning?: boolean; meal?: Meal; openFreezer?: boolean }) {
  const future = day > today()
  const editing = Boolean(meal)
  const [mode, setMode] = useState<'comi' | 'plan'>(future || planning || meal?.status === 'planejado' ? 'plan' : 'comi')
  const [block, setBlock] = useState<Block>(start)
  const [portion, setPortion] = useState<Portion>(meal?.portion_eaten ?? 'tudo')
  // Foto ou texto que veio do "Compartilhar" ou do Registrar.
  const [came] = useState(() => (meal ? null : carried('meal')))
  const [title, setTitle] = useState(meal?.title ?? came?.text.slice(0, 200) ?? '')
  const [chips, setChips] = useState<string[]>(meal?.emotion_chips ?? [])
  // A foto só é guardada. Quem quiser que a IA leia toca em "Ler a foto", e confere o prato antes de salvar.
  const [photo, setPhoto] = useState<PhotoDraft | null>(null)
  const [reading, setReading] = useState(false)
  const [photoError, setPhotoError] = useState('')
  // Montador do freezer: 1–2 porções escolhidas preenchem o prato.
  const [options, setOptions] = useState<Pick[]>([])
  const [picked, setPicked] = useState<Pick[]>([])
  const [showAll, setShowAll] = useState(false)
  const [freezerState, setFreezerState] = useState<'loading' | 'ok' | 'error'>(editing ? 'ok' : 'loading')
  const [tries, setTries] = useState(0)
  const [allowed, setAllowed] = useState<Set<number> | null>(null)
  // Divulgação progressiva: freezer e "como estava" ficam recolhidos, a não ser que já haja algo escolhido.
  const [freezerOpen, setFreezerOpen] = useState(openFreezer)
  const [momentOpen, setMomentOpen] = useState((meal?.emotion_chips.length ?? 0) > 0)
  const toggle = (c: string) => setChips((cur) => (cur.includes(c) ? cur.filter((x) => x !== c) : [...cur, c]))
  const planningNow = mode === 'plan'

  // Carrega o freezer (em dia sensível/crise, só o que combina com a fase). Se falhar, o registro manual segue.
  useEffect(() => {
    if (editing) return
    let live = true
    setFreezerState('loading')
    Promise.all([getFreezer(), getDay(day).catch(() => undefined)])
      .then(async ([freezer, current]) => {
        const items: FreezerItem[] = freezer.items ?? []
        const totals = portionsByRecipe(items)
        const names = new Map(items.map((i) => [i.recipe_id, i.name]))
        const cats = new Map(items.map((i) => [i.recipe_id, i.category as string]))
        const list = [...totals].filter(([, n]) => n > 0).map(([recipeId, portions]) => ({ recipeId, name: names.get(recipeId) ?? '', portions, category: cats.get(recipeId) ?? '' }))
        const gut = current?.daily_state?.gut_state
        const fit = gut && gut !== 'estavel' ? new Set((await getRecipes({ gut_state: gut })).recipes.map((r) => r.id)) : null
        if (live) {
          setOptions(list)
          setAllowed(fit)
          setFreezerState('ok')
        }
      })
      .catch(() => live && setFreezerState('error'))
    return () => {
      live = false
    }
  }, [day, tries, editing])

  // Rascunho: o que ainda não foi salvo fica no aparelho. O nome na faixa é genérico, para nada de saúde aparecer.
  const kept = useFormDraft('refeicao', { mode, block, portion, title, chips }, (v) => {
    setMode(v.mode); setBlock(v.block); setPortion(v.portion); setTitle(v.title); setChips(v.chips); setMomentOpen(v.chips.length > 0)
  }, { item: meal?.id, title: () => (meal ? 'mudanças nesta refeição' : 'um registro') })

  const visible = options.filter((o) => showAll || !allowed || allowed.has(o.recipeId))
  const togglePick = (o: Pick) => {
    const next = picked.some((p) => p.recipeId === o.recipeId) ? picked.filter((p) => p.recipeId !== o.recipeId) : picked.length < 2 ? [...picked, o] : picked
    setPicked(next)
    setTitle(next.map((p) => p.name).join(' + '))
  }
  // Combinações prontas (carboidrato + proteína/legume): 1 toque salva o bloco já com os dois.
  const carb = visible.find((o) => o.category === 'carboidrato')
  const combos = carb ? visible.filter((o) => o.category === 'proteina' || o.category === 'legume_complemento').slice(0, 2).map((o) => [carb, o]) : []

  // Guarda a foto, sem mandar para nenhuma IA.
  const store = async (f: File) => {
    setReading(true)
    setPhotoError('')
    const preview = typeof URL !== 'undefined' && typeof URL.createObjectURL === 'function' ? URL.createObjectURL(f) : null
    try {
      setPhoto({ photoId: await keepPhoto(f), file: f, preview, vision: null, failed: false })
    } catch (e) {
      setPhotoError(e instanceof Error ? e.message : 'Não consegui guardar a foto agora.')
    } finally {
      setReading(false)
    }
  }
  const first = useRef(true)
  useEffect(() => {
    if (!first.current) return
    first.current = false
    dropCarried('meal')
    if (came?.files?.[0]) void store(came.files[0])
  })

  // Lê a foto com a IA sem salvar; se falhar, o formulário continua utilizável (edição manual).
  const readPhoto = async ({ file: f, preview }: PhotoDraft) => {
    const ok = await askOnce('meal-photo', { title: 'A foto vai para uma IA de fora', body: 'O Gemini, do Google, lê a foto do prato e sugere o que há nele. Vou perguntar só desta vez.', confirmLabel: 'Pode ler' })
    if (!ok) return
    setReading(true)
    setPhotoError('')
    try {
      const res = await sendPhoto(f, { day, block, portion }, false)
      setPhoto({ photoId: res.photo_id, file: f, preview, vision: res.vision ?? null, failed: Boolean(res.vision_failed) })
      const guess = res.vision?.summary || res.vision?.foods?.join(', ') || ''
      if (!title.trim() && guess) setTitle(guess)
    } catch (e) {
      setPhotoError(e instanceof Error ? e.message : 'Não consegui ler a foto agora.')
    } finally {
      setReading(false)
    }
  }

  const save = (only?: Pick[]) => {
    if (meal) {
      run(
        kept.saving(() => api.patch(`${base}/meals/${meal.id}`, { title, ...(!planningNow ? { portion_eaten: portion, emotion_chips: chips } : {}), ...(mode === 'comi' && meal.status === 'planejado' ? { status: 'consumido' } : {}) })),
        'Refeição atualizada',
      )
      return
    }
    const chosen = only ?? picked
    const ids = chosen.map((p) => p.recipeId)
    run(
      kept.saving(() =>
        api.post(`${base}/meals`, {
          day,
          block,
          title: only ? only.map((p) => p.name).join(' + ') : title,
          emotion_chips: chips,
          ...(planningNow ? { status: 'planejado' } : { portion_eaten: portion }),
          ...(ids.length ? { recipe_ids: ids } : {}),
          ...(!planningNow && photo ? { photo_id: photo.photoId, ...(photo.vision && !photo.failed ? { vision_json: photo.vision } : {}) } : {}),
        })),
      planningNow ? 'Bloco planejado. Confirme com 1 toque quando comer.' : 'Anotado. Cada pedacinho conta.',
      close,
      undoCreated('meals'),
    )
  }

  return (
    <Modal
      title={editing ? 'Editar refeição' : planningNow ? 'Planejar bloco' : 'Registrar refeição'}
      onClose={close}
      draft={kept}
      footer={
        <>
          {meal && <RemoveMeal meal={meal} run={run} editing busy={busy} />}
          <CancelButton draft={kept} onClose={close} disabled={busy} />
          <Button variant="primary" disabled={busy || reading} onClick={() => save()}>
            {planningNow ? 'Planejar' : 'Salvar'}
          </Button>
        </>
      }
    >
      <div className="mm-stack">
        <strong>{shortDay(day)} · {blockLabels[block]}</strong>
        {!editing && !future && (
          <SegmentedControl<'comi' | 'plan'>
            label="Já comi ou planejar"
            value={mode}
            options={[
              { value: 'comi', label: 'Já comi' },
              { value: 'plan', label: 'Planejar bloco' },
            ]}
            onChange={setMode}
          />
        )}
        {!editing && (
          <Group label="Qual bloco?">
            <div className="mm-chips">
              {([...mainBlocks, 'pequena_dose'] as Block[]).map((b) => (
                <Chip key={b} on={block === b} onClick={() => setBlock(b)}>
                  {blockLabels[b]}
                </Chip>
              ))}
            </div>
          </Group>
        )}
        <Field label="O que é o prato?">
          {(c) => <Input {...c} value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Ex.: arroz com frango" />}
        </Field>

        {!editing && !planningNow && (
          <>
            {photo ? (
              <>
                <VisionReading draft={photo} />
                <div className="mm-chips">
                  {!photo.vision && <Button size="sm" icon="scan" disabled={reading} onClick={() => void readPhoto(photo)}>{reading ? 'Lendo a foto…' : 'Ler a foto'}</Button>}
                  <PhotoButtons size="sm" label="Trocar foto" disabled={reading} onFiles={([f]) => void store(f)} />
                  <Button size="sm" variant="ghost" icon="close" onClick={() => { const old = photo; setPhoto(null); toast('Foto retirada', { undo: () => setPhoto(old) }) }}>
                    Tirar foto
                  </Button>
                </div>
              </>
            ) : (
              <div className="mm-chips">
                <PhotoButtons label={reading ? 'Guardando…' : 'Foto'} disabled={reading} onFiles={([f]) => void store(f)} />
                <span className="mm-soft">Opcional. A foto fica só na Makima.</span>
              </div>
            )}
            {photoError && <div className="mm-note" role="alert">{photoError} Dá para seguir com o registro manual.</div>}
          </>
        )}

        {!editing && (
          <>
            <Button variant="ghost" size="sm" icon="food" iconRight={freezerOpen || picked.length > 0 ? 'up' : 'down'} onClick={() => setFreezerOpen(!freezerOpen)}>
              Montar com o freezer
            </Button>
            {(freezerOpen || picked.length > 0) && (
              <>
                {freezerState === 'error' && (
                  <div className="mm-note mm-restock" role="alert">
                    <span>Não consegui abrir o freezer agora. O registro manual segue normal.</span>
                    <Button size="sm" icon="refresh" onClick={() => setTries((n) => n + 1)}>
                      Tentar de novo
                    </Button>
                  </div>
                )}
                {freezerState === 'loading' && <p className="mm-soft">Olhando o freezer…</p>}
                {freezerState === 'ok' && options.length === 0 && (
                  <p className="mm-soft">O freezer está vazio. Você pode escrever o prato acima.</p>
                )}
                {combos.length > 0 && (
                  <Group label="Combinação pronta do freezer" hint={planningNow ? '1 toque: planeja o bloco com os dois.' : '1 toque: registra como comido, com os dois, e dá baixa no freezer.'}>
                    <div className="mm-chips">
                      {combos.map((c) => (
                        <Button key={c.map((p) => p.recipeId).join('-')} icon="food" disabled={busy} onClick={() => save(c)}>
                          {c.map((p) => p.name).join(' + ')}
                        </Button>
                      ))}
                    </div>
                  </Group>
                )}
                {options.length > 0 && (
                  <Group label="Montar com o freezer" hint="Escolha 1 ou 2 porções: o prato se preenche sozinho.">
                    <div className="mm-chips">
                      {visible.map((o) => (
                        <Chip key={o.recipeId} on={picked.some((p) => p.recipeId === o.recipeId)} icon="food" onClick={() => togglePick(o)}>
                          {o.name} ({o.portions}x)
                        </Chip>
                      ))}
                      {allowed && !showAll && options.length > visible.length && <Chip onClick={() => setShowAll(true)}>Mostrar tudo</Chip>}
                    </div>
                  </Group>
                )}
              </>
            )}
          </>
        )}

        {!planningNow && (
          <Group label="Quanto desceu?" hint="Qualquer quantidade conta como cuidado.">
            <div className="mm-chips">
              {(Object.keys(portionLabels) as Portion[]).map((p) => (
                <Chip key={p} on={portion === p} onClick={() => setPortion(p)}>
                  {portionLabels[p]}
                </Chip>
              ))}
            </div>
          </Group>
        )}
        {!planningNow && <Button variant="ghost" size="sm" icon="heart" iconRight={momentOpen ? 'up' : 'down'} onClick={() => setMomentOpen(!momentOpen)}>
          Como estava o momento (opcional)
        </Button>}
        {!planningNow && momentOpen && (
        <Group label="Como estava o momento? (opcional)">
          <div className="mm-chips">
            {Object.entries(chipLabels).map(([k, label]) => (
              <Chip key={k} on={chips.includes(k)} onClick={() => toggle(k)}>
                {label}
              </Chip>
            ))}
          </div>
        </Group>
        )}
      </div>
    </Modal>
  )
}

/** Líquido avulso: ml livre + tipo. Funciona mesmo sem nenhuma garrafa cadastrada. */
export function HydrationForm({ run, close, busy, day }: FormProps) {
  const [ml, setMl] = useState<number | null>(null)
  const [kind, setKind] = useState('agua')
  return (
    <Modal
      title="Outro volume"
      size="sm"
      onClose={close}
      footer={
        <Button variant="primary" disabled={busy || !ml} onClick={() => run(() => api.post(`${base}/hydration`, { day, volume_ml: ml, kind, quantity: 1 }), 'Anotado', close, undoCreated('hydration'))}>
          Salvar
        </Button>
      }
    >
      <div className="mm-stack">
        <Field label="Quantos ml?" hint="Ex.: 250 para um copo.">
          {(c) => <NumberInput {...c} min={10} max={5000} value={ml ?? ''} onChange={(e) => setMl(e.target.value === '' ? null : Number(e.target.value))} autoFocus />}
        </Field>
        <Group label="Tipo">
          <div className="mm-chips">
            {Object.entries(liquidKinds).map(([k, label]) => (
              <Chip key={k} on={kind === k} onClick={() => setKind(k)}>
                {label}
              </Chip>
            ))}
          </div>
        </Group>
      </div>
    </Modal>
  )
}

/** Sintoma em 2 passos: marca só o que se aplica; nada é ligado a uma comida. */
export function SymptomForm({ run, close, busy, day }: FormProps) {
  const [v, setV] = useState<{ gases?: number; distensao?: number; dor?: number }>({})
  const [freq, setFreq] = useState<number | null>(null)
  const [cons, setCons] = useState<string>('')
  const [notes, setNotes] = useState('')
  // Rascunho: o que ainda não foi salvo fica no aparelho. O nome na faixa é genérico, para nada de saúde aparecer.
  const kept = useFormDraft('sintoma', { v, freq, cons, notes }, (old) => { setV(old.v); setFreq(old.freq); setCons(old.cons); setNotes(old.notes) }, { title: () => 'um registro' })
  const empty = !Object.keys(v).length && freq === null && !cons && !notes
  const level = (key: 'gases' | 'distensao' | 'dor', label: string) => (
    <Group label={label}>
      <SegmentedControl
        label={label}
        value={String(v[key] ?? '')}
        options={levelLabels.map((l, i) => ({ value: String(i), label: l }))}
        onChange={(x) => setV({ ...v, [key]: Number(x) })}
      />
    </Group>
  )
  return (
    <Modal
      title="Registrar sintoma"
      onClose={close}
      draft={kept}
      footer={
        <>
        <CancelButton draft={kept} onClose={close} disabled={busy} />
        <Button
          variant="primary"
          disabled={busy || empty}
          onClick={() =>
            run(
              kept.saving(() => api.post(`${base}/symptoms`, { day, ...v, frequencia: freq, consistencia: cons || null, notes })),
              'Anotado. Isso entra no quadro do dia, sem culpar nenhuma comida.',
              close,
              undoCreated('symptoms'),
            )
          }
        >
          Salvar
        </Button>
        </>
      }
    >
      <div className="mm-stack">
        <p className="mm-soft">Marque só o que se aplica. Não precisa ligar a nenhuma refeição.</p>
        {level('gases', 'Gases')}
        {level('distensao', 'Distensão')}
        {level('dor', 'Dor')}
        <Field label="Idas ao banheiro">
          {(c) => <NumberInput {...c} min={0} max={50} value={freq ?? ''} onChange={(e) => setFreq(e.target.value === '' ? null : Number(e.target.value))} />}
        </Field>
        <Group label="Consistência">
          <div className="mm-chips">
            {Object.entries(consistencyLabels).map(([k, label]) => (
              <Chip key={k} on={cons === k} onClick={() => setCons(cons === k ? '' : k)}>
                {label}
              </Chip>
            ))}
          </div>
        </Group>
        <Field label="Observação (opcional)">
          {(c) => <Textarea {...c} value={notes} onChange={(e) => setNotes(e.target.value)} rows={2} />}
        </Field>
      </div>
    </Modal>
  )
}

/** Pergunta gentil antes de arquivar (nunca vermelho): o item some da lista, mas o histórico fica. */
const askArchive = (name: string) => confirm({ title: `Arquivar "${name}"?`, body: 'Some da lista de hoje. O histórico continua guardado.', confirmLabel: 'Arquivar' })

/** Cadastrar ou editar um suplemento: nome, dose e (opcional) horário do lembrete; editar também permite arquivar. */
export function SupplementForm({ run, close, busy, supplement }: Omit<FormProps, 'day'> & { supplement?: Supplement }) {
  const [name, setName] = useState(supplement?.name ?? '')
  const [dose, setDose] = useState(supplement?.dose_note ?? '')
  const [time, setTime] = useState(supplement?.reminder_time ?? '')
  // Rascunho: o que ainda não foi salvo fica no aparelho. O nome na faixa é genérico, para nada de saúde aparecer.
  const kept = useFormDraft('suplemento', { name, dose, time }, (v) => { setName(v.name); setDose(v.dose); setTime(v.time) }, { item: supplement?.id, title: () => 'um cadastro' })
  return (
    <Modal
      title={supplement ? 'Editar suplemento' : 'Novo suplemento'}
      onClose={close}
      draft={kept}
      footer={
        <>
          {supplement && (
            <Button
              variant="ghost"
              icon="archive"
              disabled={busy}
              onClick={() => void askArchive(supplement.name).then((ok) => ok && run(() => api.patch(`${base}/supplements/${supplement.id}`, { active: false }), 'Suplemento arquivado'))}
            >
              Arquivar
            </Button>
          )}
          <CancelButton draft={kept} onClose={close} disabled={busy} />
          <Button
            variant="primary"
            disabled={busy || !name.trim()}
            onClick={() =>
              run(
                kept.saving(() => (supplement ? api.patch(`${base}/supplements/${supplement.id}`, { name, dose_note: dose, reminder_time: time }) : api.post(`${base}/supplements`, { name, dose_note: dose, reminder_time: time }))),
                supplement ? 'Suplemento atualizado' : 'Suplemento cadastrado',
              )
            }
          >
            Salvar
          </Button>
        </>
      }
    >
      <div className="mm-stack">
        <Field label="Nome">
          {(c) => <Input {...c} value={name} onChange={(e) => setName(e.target.value)} placeholder="Ex.: Vitamina D" autoFocus />}
        </Field>
        <Field label="Dose ou observação (opcional)">
          {(c) => <Input {...c} value={dose} onChange={(e) => setDose(e.target.value)} placeholder="Ex.: 1 cápsula" />}
        </Field>
        <Field label="Lembrete às (opcional)" hint="Formato 24 h, como 09:00. Sem horário, não há lembrete.">
          {(c) => <Input {...c} value={time} onChange={(e) => setTime(e.target.value)} placeholder="09:00" inputMode="numeric" />}
        </Field>
      </div>
    </Modal>
  )
}

/** Cadastrar ou editar uma garrafa (tamanho em ml, nome opcional); editar também permite arquivar. */
export function BottleForm({ run, close, busy, bottle }: Omit<FormProps, 'day'> & { bottle?: Bottle }) {
  const [ml, setMl] = useState<number | null>(bottle?.volume_ml ?? null)
  const [name, setName] = useState(bottle?.name ?? '')
  return (
    <Modal
      title={bottle ? 'Editar garrafa' : 'Nova garrafa'}
      onClose={close}
      footer={
        <>
          {bottle && (
            <Button
              variant="ghost"
              icon="archive"
              disabled={busy}
              onClick={() => void askArchive(bottle.name || 'Garrafa').then((ok) => ok && run(() => api.patch(`${base}/bottles/${bottle.id}`, { active: false }), 'Garrafa arquivada'))}
            >
              Arquivar
            </Button>
          )}
          <Button
            variant="primary"
            disabled={busy || !ml}
            onClick={() =>
              run(() => (bottle ? api.patch(`${base}/bottles/${bottle.id}`, { volume_ml: ml, name }) : api.post(`${base}/bottles`, { volume_ml: ml, name })), bottle ? 'Garrafa atualizada' : 'Garrafa cadastrada')
            }
          >
            Salvar
          </Button>
        </>
      }
    >
      <div className="mm-stack">
        <Field label="Tamanho (ml)" hint="Ex.: 1000 para 1 L, 600 para 600 ml.">
          {(c) => <NumberInput {...c} min={50} max={5000} value={ml ?? ''} onChange={(e) => setMl(e.target.value === '' ? null : Number(e.target.value))} autoFocus />}
        </Field>
        <Field label="Nome (opcional)">
          {(c) => <Input {...c} value={name} onChange={(e) => setName(e.target.value)} placeholder="Ex.: Grande" />}
        </Field>
      </div>
    </Modal>
  )
}

/** Peso avulso: opcional, sem meta, sem lembrete. */
export function WeightForm({ run, close, busy, day }: FormProps) {
  const [kg, setKg] = useState('')
  const value = Number(kg.replace(',', '.'))
  return (
    <Modal
      title="Anotar peso"
      onClose={close}
      footer={
        <Button
          variant="primary"
          disabled={busy || !(value >= 20)}
          onClick={() => run(() => api.post(`${base}/weight`, { day, weight_kg: value }), 'Peso anotado para a consulta', close, undoCreated('weight'))}
        >
          Salvar
        </Button>
      }
    >
      <div className="mm-stack">
        <p className="mm-soft">Só para levar à consulta. Sem meta e sem lembrete.</p>
        <Field label="Peso (kg)">
          {(c) => <Input {...c} value={kg} onChange={(e) => setKg(e.target.value)} inputMode="decimal" placeholder="52,3" autoFocus />}
        </Field>
      </div>
    </Modal>
  )
}


