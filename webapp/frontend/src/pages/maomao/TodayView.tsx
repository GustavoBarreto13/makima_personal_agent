// Tela "Hoje" da Maomao (spec 084): fase do intestino, 4 blocos, suplementos e água por garrafa.
// Regras de tom: nada de meta, barra de progresso, sequência, contagem de falha ou cor de alerta.
import { useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button, Chip, EmptyState, Hero, Icon, ListRow, SectionHeader, SegmentedControl } from '../../design'
import { api } from '../../lib/api'
import {
  base,
  blockLabels,
  getBottles,
  getDay,
  getExperiments,
  getFreezer,
  logExperiment,
  gutLabels,
  liters,
  mainBlocks,
  portionLabels,
  today,
  type Block,
  type DayData,
  type GutState,
  type LowSafeAlert,
  type Meal,
} from './maomao'
import { useLoad } from '../makima/lib'
import { ErrorState, LoadingState } from '../../design'
import type { Actions } from './MaomaoShell'
import { RestockNote } from './RecipesFreezerView'

/** Saudação curta e acolhedora pelo horário (fuso de São Paulo). */
function greeting(hour: number): string {
  if (hour < 5) return 'Madrugada tranquila'
  if (hour < 12) return 'Bom dia'
  if (hour < 18) return 'Boa tarde'
  return 'Boa noite'
}

/** Uma linha por bloco: mostra o que foi registrado ou convida com 1 toque (e confirma o planejado em 1 toque). */
function BlockRow({ block, meals, open, run }: { block: Block; meals: Meal[]; open: Actions['open']; run: Actions['run'] }) {
  const done = meals.filter((m) => m.status === 'consumido' || m.status === 'resgate')
  const first = done[0]
  // Refeição planejada (ex.: montada com o freezer) ainda não comida: 1 toque confirma e dá baixa no freezer.
  const planned = meals.find((m) => m.status === 'planejado')
  const meta = first
    ? [first.title, first.portion_eaten ? portionLabels[first.portion_eaten] : ''].filter(Boolean).join(' · ')
    : planned
      ? `Planejado: ${planned.title || 'refeição do dia'}`
      : 'Quando puder'
  return (
    <div className="mm-blockrow">
      <ListRow
        title={blockLabels[block]}
        meta={meta}
        icon={first ? 'check' : 'dining'}
        hue={145}
        onOpen={() => open({ kind: 'meal', block })}
        trailing={first ? <Icon name="success" size={16} label="Registrado" /> : undefined}
      />
      {planned && (
        <Button
          size="sm"
          icon="check"
          onClick={() => run(() => api.patch(`${base}/meals/${planned.id}`, { status: 'consumido' }), 'Anotado. Obrigada por se cuidar.', () => undefined)}
        >
          Comi o planejado
        </Button>
      )}
    </div>
  )
}

/** Card discreto do experimento semanal. Se falhar, só ele mostra o erro: o resto do Hoje segue inteiro. */
function ExperimentCard({ open, run, rev }: Actions & { rev: number }) {
  const { state, retry, refresh } = useLoad(getExperiments)
  useEffect(() => {
    if (rev > 0) refresh()
  }, [rev, refresh])
  return (
    <section>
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

export function TodayView({ day, open, run, rev }: Actions & { day: string; rev: number }) {
  const navigate = useNavigate()
  const { state, retry, refresh } = useLoad<[DayData, Awaited<ReturnType<typeof getBottles>>, LowSafeAlert[]]>(() =>
    Promise.all([
      getDay(day),
      getBottles(),
      // O aviso de reposição é um extra: se o freezer falhar, a tela de Hoje continua inteira.
      getFreezer().then((f) => f.low_safe_alerts ?? []).catch(() => [] as LowSafeAlert[]),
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
  const byBlock = (b: Block) => data.meals.filter((m) => m.block === b)
  const extras = byBlock('pequena_dose')
  return (
    <>
      <Hero
        eyebrow="Cuidado de hoje"
        eyebrowIcon="food"
        title={greeting(hour) + '.'}
        meta={
          <span>
            Como está o intestino hoje?
          </span>
        }
        actions={
          <SegmentedControl<GutState>
            label="Estado do dia"
            value={gut}
            options={(Object.keys(gutLabels) as GutState[]).map((g) => ({ value: g, label: gutLabels[g] }))}
            onChange={(g) => run(() => api.put(`${base}/day/state`, { date: day, gut_state: g }), 'Anotado', () => undefined)}
          />
        }
      />

      {data.suggestions.hide_heavy && (
        <p className="mm-soft mm-note">
          Hoje vale o leve e o macio: caldo, arroz bem cozido, purê. Poucas garfadas já são cuidado.{' '}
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
      <RestockNote alerts={alerts} open={open} />

      <section>
        <SectionHeader title="Os blocos do dia" mono={`${data.blocks_nourished} cuidados hoje`} />
        {mainBlocks.map((b) => (
          <BlockRow key={b} block={b} meals={byBlock(b)} open={open} run={run} />
        ))}
        <ListRow
          title="Pequena dose"
          meta={extras.length ? `${extras.length} registro${extras.length > 1 ? 's' : ''}` : 'Um lanche, um gole de caldo, o que descer'}
          icon="add"
          hue={145}
          onOpen={() => open({ kind: 'meal', block: 'pequena_dose' })}
        />
      </section>

      <ExperimentCard open={open} run={run} rev={rev} />

      <section>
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
          <div className="mm-chips">
            {data.supplements.map((s) => (
              <Chip
                key={s.id}
                on={s.taken}
                icon={s.taken ? 'check' : 'pill'}
                onClick={() => run(() => api.post(`${base}/supplements/${s.id}/toggle`, { day }), s.taken ? 'Desmarcado' : 'Tomado. Obrigada por se cuidar.', () => undefined)}
              >
                {s.name}
                {s.dose_note ? ` · ${s.dose_note}` : ''}
              </Chip>
            ))}
          </div>
        )}
      </section>

      <section>
        <SectionHeader title="Água e líquidos" mono={data.hydration.total_ml ? `hoje: ${liters(data.hydration.total_ml)}` : undefined} />
        {bottles.length === 0 ? (
          <EmptyState
            icon="water"
            title="Cadastre suas garrafas"
            hint="Uma vez só (ex.: 1 L e 600 ml). Depois é só marcar quantas bebeu."
            action={<Button onClick={() => open({ kind: 'bottle' })}>Cadastrar garrafa</Button>}
          />
        ) : (
          <div className="mm-chips">
            {bottles.map((b) => (
              <span key={b.id} className="mm-bottle">
                <Button
                  icon="water"
                  onClick={() => run(() => api.post(`${base}/hydration`, { day, bottle_id: b.id, quantity: 1 }), 'Anotado', () => undefined)}
                >
                  {b.name || 'Garrafa'} {liters(b.volume_ml)}
                </Button>
                <Button
                  size="sm"
                  aria-label={`Meia garrafa ${b.name}`}
                  onClick={() => run(() => api.post(`${base}/hydration`, { day, bottle_id: b.id, quantity: 0.5 }), 'Anotado', () => undefined)}
                >
                  ½
                </Button>
              </span>
            ))}
            <Button size="sm" variant="ghost" icon="add" onClick={() => open({ kind: 'bottle' })}>
              Garrafa
            </Button>
          </div>
        )}
      </section>

      <section>
        <SectionHeader title="Mais" />
        <div className="mm-chips">
          <Button icon="pulse" onClick={() => open({ kind: 'symptom' })}>
            Registrar sintoma
          </Button>
          <Button icon="weight" variant="ghost" onClick={() => open({ kind: 'weight' })}>
            Anotar peso
          </Button>
        </div>
      </section>
    </>
  )
}
export { today }
