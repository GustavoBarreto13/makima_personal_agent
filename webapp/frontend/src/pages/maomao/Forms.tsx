// Formulários da Maomao (spec 084): sempre curtos, tudo opcional, sem culpa. Todos usam só componentes do design/.
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Button, Chip, Field, Input, Modal, NumberInput, SegmentedControl, Textarea } from '../../design'
import { api } from '../../lib/api'
import {
  base,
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
  sendPhoto,
  type Block,
  type FreezerItem,
  type Portion,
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

type Run = (operation: () => Promise<unknown>, message?: string) => void
type FormProps = { run: Run; close: () => void; busy: boolean; day: string }

/** Uma porção do freezer que dá para escolher no montador (já somada por receita). */
type Pick = { recipeId: number; name: string; portions: number; category: string }

/** Registrar um bloco do dia: bloco → quanto comeu → (opcional) freezer, foto, prato e como estava. */
export function MealForm({ run, close, busy, day, block: start }: FormProps & { block: Block }) {
  const [block, setBlock] = useState<Block>(start)
  const [portion, setPortion] = useState<Portion>('tudo')
  const [title, setTitle] = useState('')
  const [chips, setChips] = useState<string[]>([])
  const [more, setMore] = useState(false)
  // Montador do freezer: 1–2 porções escolhidas preenchem o prato; "Comi agora" ou "Planejar bloco".
  const [options, setOptions] = useState<Pick[]>([])
  const [picked, setPicked] = useState<Pick[]>([])
  const [showAll, setShowAll] = useState(false)
  const [freezerState, setFreezerState] = useState<'loading' | 'ok' | 'error'>('loading')
  const [tries, setTries] = useState(0)
  const [allowed, setAllowed] = useState<Set<number> | null>(null)
  const file = useRef<HTMLInputElement>(null)
  const toggle = (c: string) => setChips((cur) => (cur.includes(c) ? cur.filter((x) => x !== c) : [...cur, c]))

  // Carrega o freezer (e, em dia sensível/crise, só o que combina com a fase). Se falhar, o formulário segue sem o montador.
  useEffect(() => {
    let live = true
    setFreezerState('loading')
    Promise.all([getFreezer(), getDay(day).catch(() => undefined)])
      .then(async ([freezer, today]) => {
        const items: FreezerItem[] = freezer.items ?? []
        const totals = portionsByRecipe(items)
        const names = new Map(items.map((i) => [i.recipe_id, i.name]))
        const cats = new Map(items.map((i) => [i.recipe_id, i.category as string]))
        const list = [...totals].filter(([, n]) => n > 0).map(([recipeId, portions]) => ({ recipeId, name: names.get(recipeId) ?? '', portions, category: cats.get(recipeId) ?? '' }))
        const gut = today?.daily_state?.gut_state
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
  }, [day, tries])

  const visible = options.filter((o) => showAll || !allowed || allowed.has(o.recipeId))
  const togglePick = (o: Pick) => {
    const next = picked.some((p) => p.recipeId === o.recipeId) ? picked.filter((p) => p.recipeId !== o.recipeId) : picked.length < 2 ? [...picked, o] : picked
    setPicked(next)
    // O prato se preenche sozinho com o que foi escolhido (dá para ajustar em "O que era?").
    setTitle(next.map((p) => p.name).join(' + '))
  }
  // Combinações prontas (carboidrato + proteína/legume): 1 toque salva o bloco já com os dois.
  const carb = visible.find((o) => o.category === 'carboidrato')
  const combos = carb ? visible.filter((o) => o.category === 'proteina' || o.category === 'legume_complemento').slice(0, 2).map((o) => [carb, o]) : []
  const recipeIds = picked.map((p) => p.recipeId)
  // Salva o bloco: "Comi agora" (dá baixa no freezer) ou "Planejar bloco" (confirma depois com 1 toque).
  const save = (planning: boolean, only?: Pick[]) =>
    run(
      () =>
        api.post(`${base}/meals`, {
          day,
          block,
          title: only ? only.map((p) => p.name).join(' + ') : title,
          portion_eaten: portion,
          emotion_chips: chips,
          ...((only ? only.map((p) => p.recipeId) : recipeIds).length ? { recipe_ids: only ? only.map((p) => p.recipeId) : recipeIds } : {}),
          ...(planning ? { status: 'planejado' } : {}),
        }),
      planning ? 'Bloco planejado. Confirme com 1 toque quando comer.' : 'Anotado. Cada pedacinho conta.',
    )

  return (
    <Modal
      title="Registrar refeição"
      onClose={close}
      footer={
        <>
          {/* A foto já registra a refeição: a IA preenche o prato e dá para corrigir depois. */}
          <Button
            icon="camera"
            disabled={busy}
            onClick={() => file.current?.click()}
          >
            Registrar com foto
          </Button>
          {picked.length > 0 ? (
            <>
              <Button disabled={busy} onClick={() => save(true)}>
                Planejar bloco
              </Button>
              <Button variant="primary" disabled={busy} onClick={() => save(false)}>
                Comi agora
              </Button>
            </>
          ) : (
            <Button variant="primary" disabled={busy} onClick={() => save(false)}>
              Salvar
            </Button>
          )}
          <input
            ref={file}
            type="file"
            accept="image/*"
            capture="environment"
            hidden
            onChange={(e) => {
              const f = e.target.files?.[0]
              if (f) run(() => sendPhoto(f, { day, block, portion }), 'Foto guardada. Obrigada por se cuidar.')
            }}
          />
        </>
      }
    >
      <div className="mm-stack">
        <Group label="Qual bloco?">
          <div className="mm-chips">
            {([...mainBlocks, 'pequena_dose'] as Block[]).map((b) => (
              <Chip key={b} on={block === b} onClick={() => setBlock(b)}>
                {blockLabels[b]}
              </Chip>
            ))}
          </div>
        </Group>
        {freezerState === 'error' && (
          <div className="mm-note mm-restock" role="alert">
            <span>Não consegui abrir o freezer agora. O registro manual segue normal.</span>
            <Button size="sm" icon="refresh" onClick={() => setTries((n) => n + 1)}>
              Tentar de novo
            </Button>
          </div>
        )}
        {freezerState === 'loading' && <p className="mm-soft">Olhando o freezer…</p>}
        {combos.length > 0 && (
          <Group label="Combinação pronta do freezer" hint="1 toque: registra como comido, com os dois e já dá baixa no freezer.">
            <div className="mm-chips">
              {combos.map((c) => (
                <Button key={c.map((p) => p.recipeId).join('-')} icon="food" disabled={busy} onClick={() => save(false, c)}>
                  {c.map((p) => p.name).join(' + ')}
                </Button>
              ))}
            </div>
          </Group>
        )}
        {options.length > 0 && (
          <Group label="Montar com o freezer" hint="Escolha 1 ou 2 porções: o prato se preenche e o freezer dá baixa sozinho.">
            <div className="mm-chips">
              {visible.map((o) => (
                <Chip key={o.recipeId} on={picked.some((p) => p.recipeId === o.recipeId)} icon="food" onClick={() => togglePick(o)}>
                  {o.name} ({o.portions}x)
                </Chip>
              ))}
              {allowed && !showAll && options.length > visible.length && (
                <Chip onClick={() => setShowAll(true)}>Mostrar tudo</Chip>
              )}
            </div>
          </Group>
        )}
        <Group label="Quanto desceu?" hint="Qualquer quantidade conta como cuidado.">
          <div className="mm-chips">
            {(Object.keys(portionLabels) as Portion[]).map((p) => (
              <Chip key={p} on={portion === p} onClick={() => setPortion(p)}>
                {portionLabels[p]}
              </Chip>
            ))}
          </div>
        </Group>
        <Button variant="ghost" size="sm" iconRight={more ? 'up' : 'down'} onClick={() => setMore(!more)}>
          {more ? 'Menos' : 'O que era e como estava (opcional)'}
        </Button>
        {more && (
          <>
            <Field label="O que era?">
              {(c) => <Input {...c} value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Ex.: arroz com frango" />}
            </Field>
            <Group label="Como estava o momento?">
              <div className="mm-chips">
                {Object.entries(chipLabels).map(([k, label]) => (
                  <Chip key={k} on={chips.includes(k)} onClick={() => toggle(k)}>
                    {label}
                  </Chip>
                ))}
              </div>
            </Group>
          </>
        )}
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
      dirty={!empty}
      footer={
        <Button
          variant="primary"
          disabled={busy || empty}
          onClick={() =>
            run(
              () => api.post(`${base}/symptoms`, { day, ...v, frequencia: freq, consistencia: cons || null, notes }),
              'Anotado. Isso entra no quadro do dia, sem culpar nenhuma comida.',
            )
          }
        >
          Salvar
        </Button>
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

/** Cadastrar suplemento: nome, dose e (opcional) horário do lembrete. */
export function SupplementForm({ run, close, busy }: Omit<FormProps, 'day'>) {
  const [name, setName] = useState('')
  const [dose, setDose] = useState('')
  const [time, setTime] = useState('')
  return (
    <Modal
      title="Novo suplemento"
      onClose={close}
      footer={
        <Button
          variant="primary"
          disabled={busy || !name.trim()}
          onClick={() => run(() => api.post(`${base}/supplements`, { name, dose_note: dose, reminder_time: time }), 'Suplemento cadastrado')}
        >
          Salvar
        </Button>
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

/** Cadastrar uma garrafa (tamanho em ml, nome opcional). */
export function BottleForm({ run, close, busy }: Omit<FormProps, 'day'>) {
  const [ml, setMl] = useState<number | null>(null)
  const [name, setName] = useState('')
  return (
    <Modal
      title="Nova garrafa"
      onClose={close}
      footer={
        <Button
          variant="primary"
          disabled={busy || !ml}
          onClick={() => run(() => api.post(`${base}/bottles`, { volume_ml: ml, name }), 'Garrafa cadastrada')}
        >
          Salvar
        </Button>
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
          onClick={() => run(() => api.post(`${base}/weight`, { day, weight_kg: value }), 'Peso anotado para a consulta')}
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


