// Tela "Hoje" da Maomao (spec 084): planejar e acompanhar o dia em um lugar só.
// Faixa da semana → fase do intestino → 4 blocos como cartões (aberto / planejado / cuidado) → painéis do dia.
// Regras de tom: nada de meta, barra de progresso, sequência, contagem de falha ou cor de alerta.
import { Fragment, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button, Chip, confirm, EmptyState, ErrorState, Hero, Icon, Img, LoadingState, SectionHeader, SegmentedControl } from '../../design'
import { api } from '../../lib/api'
import {
  base,
  undoCreated,
  blockLabels,
  chipLabels,
  feedbackLabels,
  getBottles,
  getDay,
  getExperiments,
  getFreezer,
  gutLabels,
  levelWords,
  liters,
  logExperiment,
  mainBlocks,
  photoUrl,
  pluralize,
  portionLabels,
  sleepWords,
  symptomText,
  today,
  type Block,
  type DayData,
  type GutState,
  type LowSafeAlert,
  type Meal,
} from './maomao'
import { useLoad } from '../makima/lib'
import type { Actions } from './MaomaoShell'
import { RestockNote } from './RecipesFreezerView'
import { RemoveMeal } from './Forms'
import { WeekStrip } from './WeekStrip'

/** Saudação curta e acolhedora pelo horário (fuso de São Paulo). */
function greeting(hour: number): string {
  if (hour < 5) return 'Madrugada tranquila'
  if (hour < 12) return 'Bom dia'
  if (hour < 18) return 'Boa tarde'
  return 'Boa noite'
}

/** "2026-12-24" → "quinta, 24/12" sem criar Date em UTC. */
function dayTitle(iso: string): string {
  const [y, m, d] = iso.split('-').map(Number)
  const dow = (new Date(y, m - 1, d).getDay() + 6) % 7
  const long = ['segunda', 'terça', 'quarta', 'quinta', 'sexta', 'sábado', 'domingo'][dow]
  return `${long}, ${String(d).padStart(2, '0')}/${String(m).padStart(2, '0')}`
}

function MealEntry({ meal, open, run }: Actions & { meal: Meal }) {
  const planned = meal.status === 'planejado'
  return (
    <div className="mm-entry">
      <span>
        {meal.title || meal.vision_json?.summary || (planned ? 'Refeição planejada' : 'Lanche extra')}
        {!planned && meal.portion_eaten && <span className="mm-soft"> · {portionLabels[meal.portion_eaten]}</span>}
      </span>
      <div className="mm-chips">
        <Button size="sm" variant="ghost" icon="edit" aria-label={`Editar ${meal.title || blockLabels[meal.block]}`} onClick={() => open({ kind: 'meal', block: meal.block, meal })}>Editar</Button>
        <RemoveMeal meal={meal} run={run} />
      </div>
    </div>
  )
}

/**
 * Cartão de um bloco do dia, com 3 estados visuais (sem vermelho):
 * aberto (convite de 1 toque), planejado (confirmar em 1 toque) e cuidado (o que foi, com foto e como caiu).
 */
function BlockCard({ block, meals, open, run }: { block: Block; meals: Meal[]; open: Actions['open']; run: Actions['run'] }) {
  const done = meals.filter((m) => m.status === 'consumido' || m.status === 'resgate')
  const plans = meals.filter((m) => m.status === 'planejado')
  const state = done.length ? 'cared' : plans.length ? 'planned' : 'open'
  return (
    <article className="mm-block" data-state={state} aria-label={blockLabels[block]}>
      <header className="mm-block-head">
        <strong>{blockLabels[block]}</strong>
        {state === 'cared' && (
          <span className="mm-badge">
            <Icon name="success" size={14} /> Cuidado
          </span>
        )}
        {state === 'planned' && <span className="mm-badge mm-badge-plan">Planejado</span>}
      </header>

      {state === 'open' && (
        <>
          <p className="mm-soft">Quando puder. Qualquer pedacinho conta.</p>
          <div className="mm-chips">
            <Button size="sm" icon="calendar" onClick={() => open({ kind: 'meal', block, planning: true })}>
              Planejar
            </Button>
            <Button size="sm" variant="primary" icon="dining" onClick={() => open({ kind: 'meal', block })}>
              Registrar
            </Button>
            <Button size="sm" icon="camera" onClick={() => open({ kind: 'meal', block })}>
              Foto
            </Button>
          </div>
        </>
      )}

      {plans.map((planned) => (
        <Fragment key={planned.id}>
          <p>{planned.title || 'Refeição planejada'}</p>
          <div className="mm-chips">
            <Button size="sm" variant="primary" icon="check" onClick={() => run(
              () => api.patch(`${base}/meals/${planned.id}`, { status: 'consumido' }),
              'Anotado. Obrigada por se cuidar.',
              () => undefined,
              () => () => api.patch(`${base}/meals/${planned.id}`, { status: 'planejado' }),
            )}>
              Comi o planejado
            </Button>
            <Button size="sm" variant="ghost" icon="edit" aria-label={`Editar ${planned.title || blockLabels[planned.block]}`} onClick={() => open({ kind: 'meal', block, meal: planned })}>
              Editar
            </Button>
            <RemoveMeal meal={planned} run={run} />
          </div>
        </Fragment>
      ))}

      {done.map((cared, index) => (
        <Fragment key={cared.id}>
          <div className="mm-block-meal">
            {cared.photo_id ? <Img src={photoUrl(cared.photo_id)} alt={cared.title || blockLabels[block]} className="mm-thumb" /> : null}
            <div className="mm-row-body">
              <span>{cared.title || cared.vision_json?.summary || 'Refeição registrada'}</span>
              <span className="mm-soft">
                {[cared.portion_eaten ? portionLabels[cared.portion_eaten] : '', ...cared.emotion_chips.map((c) => chipLabels[c] ?? c)].filter(Boolean).join(' · ')}
              </span>
            </div>
          </div>
          {/* Como caiu: registro opcional de 1 toque, nunca rotula o alimento como proibido. */}
          <div className="mm-chips" role="group" aria-label="Como caiu">
            {Object.entries(feedbackLabels).map(([k, label]) => (
              <Chip key={k} on={cared.digestive_feedback === k} onClick={() => run(() => api.patch(`${base}/meals/${cared.id}`, { digestive_feedback: k }), 'Anotado', () => undefined)}>
                {label}
              </Chip>
            ))}
          </div>
          <div className="mm-chips">
            <Button size="sm" variant="ghost" icon="edit" aria-label={`Editar ${cared.title || blockLabels[cared.block]}`} onClick={() => open({ kind: 'meal', block, meal: cared })}>
              Editar
            </Button>
            <RemoveMeal meal={cared} run={run} />
            {index === done.length - 1 && (
              <Button size="sm" variant="ghost" icon="add" onClick={() => open({ kind: 'meal', block })}>
                Adicionar
              </Button>
            )}
          </div>
        </Fragment>
      ))}
    </article>
  )
}

/** Contexto do dia: emoções da Violet, sono/estresse/cansaço em 1 toque e acesso a sintomas. */
function ContextCard({ data, day, open, run }: { data: DayData; day: string; open: Actions['open']; run: Actions['run'] }) {
  const st = data.daily_state
  // PUT exige a fase: reenvia a atual e muda só o campo tocado (tocar de novo no mesmo valor limpa).
  const set = (field: 'sleep_quality' | 'stress_level' | 'fatigue_level', value: number) =>
    run(
      () =>
        api.put(`${base}/day/state`, {
          date: day,
          gut_state: st.gut_state,
          sleep_quality: st.sleep_quality ?? null,
          stress_level: st.stress_level ?? null,
          fatigue_level: st.fatigue_level ?? null,
          [field]: st[field] === value ? null : value,
        }),
      'Anotado',
      () => undefined,
    )
  const scale = (label: string, field: 'sleep_quality' | 'stress_level' | 'fatigue_level', words: string[]) => (
    <div className="mm-scale" role="group" aria-label={label}>
      <span className="mm-label">{label}</span>
      <div className="mm-chips">
        {[1, 2, 3].map((n) => (
          <Chip key={n} on={st[field] === n} onClick={() => set(field, n)} aria-label={`${label}: ${words[n]}`}>
            {words[n]}
          </Chip>
        ))}
      </div>
    </div>
  )
  const emotions = data.violet_context.available ? data.violet_context.emotions : []
  return (
    <section className="mm-card">
      <SectionHeader title="Contexto e sintomas" />
      {emotions.length > 0 && <p className="mm-soft">Na Violet: {emotions.map((e) => e.name).join(', ')}.</p>}
      {scale('Sono', 'sleep_quality', sleepWords)}
      {scale('Estresse', 'stress_level', levelWords)}
      {scale('Cansaço', 'fatigue_level', levelWords)}
      <div className="mm-chips">
        <Button icon="pulse" onClick={() => open({ kind: 'symptom' })}>
          Registrar sintoma
        </Button>
        {data.symptoms.length > 0 && (
          <span className="mm-soft">
            {data.symptoms.length} {pluralize(data.symptoms.length, 'sintoma anotado', 'sintomas anotados')}
          </span>
        )}
      </div>
      {data.symptoms.map((symptom) => (
        <div className="mm-entry" key={symptom.id}>
          <span>{symptomText(symptom) || 'Sintoma anotado'}</span>
          <Button size="sm" variant="ghost" icon="close" aria-label={`Tirar sintoma: ${symptomText(symptom) || 'sintoma anotado'}`} onClick={async () => {
            if (await confirm({ title: 'Tirar este sintoma?', body: symptomText(symptom), confirmLabel: 'Tirar' })) {
              run(() => api.del(`${base}/symptoms/${symptom.id}`), 'Sintoma removido', () => undefined)
            }
          }}>Tirar</Button>
        </div>
      ))}
    </section>
  )
}

/** Suplementos: check de 1 toque, editar/arquivar e cadastrar. */
function SupplementsCard({ data, day, open, run }: { data: DayData; day: string; open: Actions['open']; run: Actions['run'] }) {
  return (
    <section className="mm-card">
      <SectionHeader
        title="Suplementos"
        action={
          <Button size="sm" variant="ghost" icon="add" onClick={() => open({ kind: 'supplement' })}>
            Novo
          </Button>
        }
      />
      {data.supplements.length === 0 ? (
        <EmptyState icon="pill" title="Nenhum suplemento cadastrado" hint="Cadastre os seus e receba um lembrete leve." />
      ) : (
        data.supplements.map((s) => (
          <div key={s.id} className="mm-supp">
            <Chip
              on={s.taken}
              icon={s.taken ? 'check' : 'pill'}
              onClick={() => run(() => api.post(`${base}/supplements/${s.id}/toggle`, { day }), s.taken ? 'Desmarcado' : 'Tomado. Obrigada por se cuidar.', () => undefined)}
            >
              {s.name}
              {s.dose_note ? ` · ${s.dose_note}` : ''}
            </Chip>
            <Button size="sm" variant="ghost" icon="edit" aria-label={`Editar ${s.name}`} onClick={() => open({ kind: 'supplement', supplement: s })} />
          </div>
        ))
      )}
    </section>
  )
}

/** Água e líquidos: total neutro (sem meta), garrafas com + e ½, "Outro volume" e desfazer o último. */
function WaterCard({ data, bottles, open, run, day }: { data: DayData; bottles: { id: number; name: string; volume_ml: number }[]; open: Actions['open']; run: Actions['run']; day: string }) {
  const h = data.hydration
  const logs = h.logs ?? []
  const last = logs.length ? logs.reduce((a, b) => (b.id > a.id ? b : a)) : null
  const total = h.total_ml ? liters(h.total_ml) : 'Nada anotado ainda'
  const add = (id: number, quantity: number) => run(() => api.post(`${base}/hydration`, { day, bottle_id: id, quantity }), 'Anotado', () => undefined, undoCreated('hydration'))
  return (
    <section className="mm-card">
      <SectionHeader title="Água e líquidos" />
      <p className="mm-total">{total}</p>
      {bottles.length === 0 && <p className="mm-soft">Sem garrafa cadastrada: use “Outro volume” ou cadastre uma (ex.: 1 L).</p>}
      {bottles.map((b) => (
        <div key={b.id} className="mm-supp">
          <span className="mm-bottle">
            <Button icon="water" onClick={() => add(b.id, 1)}>
              {b.name || 'Garrafa'} {liters(b.volume_ml)}
            </Button>
            <Button size="sm" aria-label={`Meia garrafa ${b.name}`} onClick={() => add(b.id, 0.5)}>
              ½
            </Button>
          </span>
          <Button size="sm" variant="ghost" icon="edit" aria-label={`Editar garrafa ${b.name || liters(b.volume_ml)}`} onClick={() => open({ kind: 'bottle', bottle: b })} />
        </div>
      ))}
      <div className="mm-chips">
        <Button icon="add" onClick={() => open({ kind: 'hydration' })}>
          Outro volume
        </Button>
        <Button size="sm" variant="ghost" icon="add" onClick={() => open({ kind: 'bottle' })}>
          Garrafa
        </Button>
        {last && (
          <Button size="sm" variant="ghost" icon="undo" onClick={() => run(() => api.del(`${base}/hydration/${last.id}`), 'Desfeito', () => undefined)}>
            Desfazer último
          </Button>
        )}
      </div>
    </section>
  )
}

/** Card discreto do experimento semanal. Se falhar, só ele mostra o erro: o resto do Hoje segue inteiro. */
function ExperimentCard({ open, run, rev }: Actions & { rev: number }) {
  const { state, retry, refresh } = useLoad(getExperiments)
  useEffect(() => {
    if (rev > 0) refresh()
  }, [rev, refresh])
  return (
    <section className="mm-card">
      <SectionHeader title="Experimento da semana" />
      {state.status === 'loading' && <LoadingState variant="row" />}
      {state.status === 'error' && <ErrorState title="Não consegui carregar o experimento" onRetry={retry} />}
      {state.status === 'ok' &&
        (state.data.active_experiment ? (
          <div className="mm-row">
            <div className="mm-row-body">
              <strong>{state.data.active_experiment.title}</strong>
              {state.data.active_experiment.hypothesis ? <span className="mm-soft">{state.data.active_experiment.hypothesis}</span> : null}
              {state.data.active_experiment.action && state.data.active_experiment.action !== state.data.active_experiment.title ? (
                <span className="mm-soft">Ação mínima: {state.data.active_experiment.action}</span>
              ) : null}
            </div>
            <div className="mm-chips">
              {state.data.active_experiment.logged_current ? (
                <span className="mm-soft">Anotado hoje</span>
              ) : (
                <Button icon="check" onClick={() => run(() => logExperiment(state.data.active_experiment!.id, 'fiz'), 'Anotado. Obrigada por observar.', () => undefined)}>
                  Fiz hoje
                </Button>
              )}
              <Button variant="ghost" onClick={() => open({ kind: 'experiment-review', experiment: state.data.active_experiment! })}>
                Revisar
              </Button>
            </div>
          </div>
        ) : (
          <Button variant="ghost" icon="add" onClick={() => open({ kind: 'experiment-create' })}>
            Novo experimento
          </Button>
        ))}
    </section>
  )
}

export function TodayView({ day, setDay, open, run, rev }: Actions & { day: string; setDay: (d: string) => void; rev: number }) {
  const todayIso = today()
  return (
    <>
      <WeekStrip day={day} todayIso={todayIso} onPick={setDay} rev={rev} />
      {/* O corpo recarrega por dia: key evita misturar dados do dia anterior com o novo. */}
      <DayBody key={day} day={day} todayIso={todayIso} open={open} run={run} rev={rev} />
    </>
  )
}

function DayBody({ day, todayIso, open, run, rev }: Actions & { day: string; todayIso: string; rev: number }) {
  const navigate = useNavigate()
  const future = day > todayIso
  const { state, retry, refresh } = useLoad<[DayData, Awaited<ReturnType<typeof getBottles>>, LowSafeAlert[]]>(() =>
    Promise.all([
      getDay(day),
      future ? { bottles: [] } : getBottles(),
      // O aviso de reposição é um extra: se o freezer falhar, a tela de Hoje continua inteira.
      future ? [] : getFreezer().then((f) => f.low_safe_alerts ?? []).catch(() => [] as LowSafeAlert[]),
    ]),
  )
  // Depois de qualquer gravação o shell sobe `rev`: recarrega sem piscar a tela.
  useEffect(() => {
    if (rev > 0) refresh()
  }, [rev, refresh])
  if (state.status === 'error') return <ErrorState onRetry={retry} />
  if (state.status === 'loading') return <LoadingState variant="row" />
  const [data, { bottles }, alerts] = state.data
  const gut = data.daily_state.gut_state
  const hour = Number(new Intl.DateTimeFormat('pt-BR', { timeZone: 'America/Sao_Paulo', hour: '2-digit', hourCycle: 'h23' }).format(new Date()))
  const isToday = day === todayIso
  const byBlock = (b: Block) => data.meals.filter((m) => m.block === b)
  const extras = byBlock('pequena_dose')
  const plans = data.meals.filter((m) => m.status === 'planejado')
  const summary = [
    data.blocks_nourished && `${data.blocks_nourished} ${pluralize(data.blocks_nourished, 'bloco cuidado', 'blocos cuidados')}`,
    plans.length && `${plans.length} ${pluralize(plans.length, 'plano', 'planos')}`,
    data.hydration.total_ml && liters(data.hydration.total_ml),
  ].filter(Boolean).join(' · ')
  const firstOpen = mainBlocks.find((b) => !byBlock(b).length) ?? 'pequena_dose'
  if (future) {
    const blocks: Block[] = extras.length ? [...mainBlocks, 'pequena_dose'] : mainBlocks
    return (
      <section className="mm-planner">
        <span className="mm-label">Planejando</span>
        <SectionHeader title={dayTitle(day)} />
        <div className="mm-blocks">
          {blocks.map((block) => {
            const items = plans.filter((m) => m.block === block)
            return (
              <article key={block} className="mm-block" data-state={items.length ? 'planned' : 'open'} aria-label={blockLabels[block]}>
                <header className="mm-block-head">
                  <strong>{blockLabels[block]}</strong>
                  {items.length > 0 && <span className="mm-badge mm-badge-plan">Planejado</span>}
                </header>
                {items.map((meal) => (
                  <MealEntry key={meal.id} meal={meal} open={open} run={run} />
                ))}
                {!items.length && (
                  <div className="mm-chips">
                    <Button size="sm" variant="primary" icon="calendar" onClick={() => open({ kind: 'meal', block, planning: true })}>Planejar</Button>
                    <Button size="sm" icon="food" onClick={() => open({ kind: 'meal', block, planning: true, freezer: true })}>Usar freezer</Button>
                  </div>
                )}
              </article>
            )
          })}
        </div>
        {!extras.length && <Button icon="add" variant="ghost" onClick={() => open({ kind: 'meal', block: 'pequena_dose', planning: true })}>Planejar lanche extra</Button>}
      </section>
    )
  }
  const gentle =
    gut === 'estavel' && !data.suggestions.hide_heavy
      ? ''
      : `${gut === 'crise' ? 'Em crise, vá no seu ritmo. ' : ''}Hoje vale o leve e o macio: caldo, arroz bem cozido, purê. Poucas garfadas já são cuidado.`
  return (
    <>
      {isToday && (
        <div className="mm-block-head">
          <strong>{summary || 'Seu dia'}</strong>
          <Button icon="calendar" onClick={() => open({ kind: 'meal', block: firstOpen, planning: true })}>Planejar hoje</Button>
        </div>
      )}
      <Hero
        eyebrow={isToday ? 'Cuidado de hoje' : 'Resumo do dia'}
        eyebrowIcon="food"
        title={isToday ? greeting(hour) + '.' : `${dayTitle(day)}.`}
        meta={<span>{isToday ? 'Como está o intestino hoje?' : 'Como estava o intestino?'}</span>}
        actions={
          <SegmentedControl<GutState>
            label="Estado do dia"
            value={gut}
            options={(Object.keys(gutLabels) as GutState[]).map((g) => ({ value: g, label: gutLabels[g] }))}
            onChange={(g) => run(() => api.put(`${base}/day/state`, { date: day, gut_state: g }), 'Anotado', () => undefined)}
          />
        }
      />

      {gentle && (
        <p className="mm-soft mm-note">
          {gentle}{' '}
          <Button size="sm" variant="ghost" icon="food" onClick={() => navigate('/maomao/receitas')}>
            Ver resgate e freezer
          </Button>
        </p>
      )}
      <div className="mm-chips">
        {/* Destaque suave (primário) em dia sensível ou de crise; nunca cor de alerta. */}
        <Button variant={gut === 'estavel' ? 'ghost' : 'primary'} icon="heart" onClick={() => open({ kind: 'difficult-meal' })}>
          Tá difícil comer agora
        </Button>
      </div>


      <section>
        <SectionHeader title="Os blocos do dia" mono={`${data.blocks_nourished} ${pluralize(data.blocks_nourished, 'cuidado', 'cuidados')} ${isToday ? 'hoje' : 'neste dia'}`} />
        <div className="mm-blocks">
          {mainBlocks.map((b) => (
            <BlockCard key={b} block={b} meals={byBlock(b)} open={open} run={run} />
          ))}
        </div>
        <div className="mm-extra">
          <span>
            <strong>Pequena dose</strong>
            <span className="mm-soft">
              {' '}
              {extras.length ? `${extras.length} ${pluralize(extras.length, 'registro', 'registros')}` : 'Um lanche, um gole de caldo, o que descer'}
            </span>
          </span>
          <Button size="sm" icon="add" onClick={() => open({ kind: 'meal', block: 'pequena_dose' })}>
            Lanche extra
          </Button>
        </div>
        {extras.map((meal) => <MealEntry key={meal.id} meal={meal} open={open} run={run} />)}
      </section>

      <RestockNote alerts={alerts} open={open} />
      <div className="mm-panels">
        <ContextCard data={data} day={day} open={open} run={run} />
        <SupplementsCard data={data} day={day} open={open} run={run} />
        <WaterCard data={data} bottles={bottles} open={open} run={run} day={day} />
        <div className="mm-stack">
          <ExperimentCard open={open} run={run} rev={rev} />
          <Button icon="weight" variant="ghost" onClick={() => open({ kind: 'weight' })}>
            Anotar peso
          </Button>
        </div>
      </div>
    </>
  )
}
export { today }
