// Diário Visual da Maomao (spec 084): linha do tempo dos últimos 14 dias (hoje incluso), com foto, leitura da IA,
// retorno digestivo e sintomas avulsos. Mostra o que aconteceu, sem julgar: nada de "falhou" ou vermelho.
import { useEffect, useMemo, useState } from 'react'
import {
  Button, Chip, CollectionFilters, collectionChips, confirm, countLabel, defineCollection, EmptyState, ErrorState, FilterBar, FilterSplit, Img, LoadingState, SectionHeader,
  useCollection, useFilterPanel,
} from '../../design'
import { api } from '../../lib/api'
import { useLoad } from '../makima/lib'
import {
  addDays,
  base,
  blockLabels,
  chipLabels,
  symptomText,
  feedbackLabels,
  getRange,
  getSymptoms,
  gutLabels,
  photoUrl,
  pluralize,
  portionLabels,
  today,
  type Meal,
  type Symptom,
} from './maomao'
import type { Actions } from './MaomaoShell'

// Refeições e sintomas numa lista só, para filtrar os dois com as mesmas opções.
type Entry = { day: string; meal?: Meal; symptom?: Symptom }
const NOUN: [string, string] = ['registro', 'registros']
const schema = defineCollection<Entry>({
  scope: 'maomao:diary',
  search: () => [],
  facets: [
    { kind: 'enum', id: 'kind', label: 'Mostrar', options: [{ value: 'meal', label: 'Refeições' }, { value: 'symptom', label: 'Sintomas' }], get: (e) => (e.meal ? 'meal' : 'symptom') },
    { kind: 'flag', id: 'photo', label: 'Com foto', get: (e) => !!e.meal?.photo_id },
  ],
  groups: [],
  sorts: [{ id: 'day', label: 'Dia', value: (e) => e.day }],
})

/** Dia "AAAA-MM-DD" → "qui, 18/12" (sem criar Date em UTC). */
function dayLabel(iso: string): string {
  const [y, m, d] = iso.split('-').map(Number)
  return new Intl.DateTimeFormat('pt-BR', { weekday: 'short', day: '2-digit', month: '2-digit' }).format(new Date(y, m - 1, d))
}

/** Pergunta gentil antes de apagar (sem vermelho): apagar é definitivo, então vale confirmar. */
const askDelete = (title: string) => confirm({ title, body: 'Esse registro some do diário.', confirmLabel: 'Apagar' })

function MealCard({ meal, open, run }: { meal: Meal; open: Actions['open']; run: Actions['run'] }) {
  const reading = meal.vision_json
  return (
    <article className="mm-meal">
      {meal.photo_id ? <Img src={photoUrl(meal.photo_id)} alt={meal.title || blockLabels[meal.block]} ratio="still" className="mm-photo" /> : null}
      <div className="mm-meal-body">
        <strong>
          {blockLabels[meal.block]}
          {meal.status === 'planejado' ? <span className="mm-badge mm-badge-plan">Planejado</span> : null}
        </strong>
        <span>{meal.title || reading?.summary || 'Sem descrição'}</span>
        {reading?.foods?.length ? <span className="mm-soft">Vi: {reading.foods.join(', ')}</span> : null}
        <span className="mm-soft">
          {[meal.portion_eaten ? portionLabels[meal.portion_eaten] : '', reading?.texture_prep, ...meal.emotion_chips.map((c) => chipLabels[c] ?? c)].filter(Boolean).join(' · ')}
        </span>
        {/* Como a refeição caiu: registro opcional, nunca rotula o alimento como proibido. */}
        {meal.status !== 'planejado' && (
          <div className="mm-chips" role="group" aria-label="Como caiu">
            {Object.entries(feedbackLabels).map(([k, label]) => (
              <Chip key={k} on={meal.digestive_feedback === k} onClick={() => run(() => api.patch(`${base}/meals/${meal.id}`, { digestive_feedback: k }), 'Anotado', () => undefined)}>
                {label}
              </Chip>
            ))}
          </div>
        )}
        <div className="mm-chips">
          <Button size="sm" variant="ghost" icon="edit" aria-label={`Editar ${meal.title || blockLabels[meal.block]}`} onClick={() => open({ kind: 'meal', block: meal.block, meal })}>
            Editar
          </Button>
          <Button
            size="sm"
            variant="ghost"
            icon="delete"
            aria-label={`Apagar ${meal.title || blockLabels[meal.block]}`}
            onClick={() => void askDelete('Apagar esta refeição?').then((ok) => ok && run(() => api.del(`${base}/meals/${meal.id}`), 'Refeição apagada', () => undefined))}
          >
            Apagar
          </Button>
        </div>
      </div>
    </article>
  )
}

export function DiaryView({ open, run, rev }: Actions & { rev: number }) {
  // Últimos 14 dias INCLUINDO hoje: de hoje-13 até hoje.
  const [start] = useState(() => addDays(today(), -13))
  const { state, retry, refresh } = useLoad(() => Promise.all([getRange(start, 14), getSymptoms(14)]))
  // Depois de qualquer gravação o shell sobe `rev`: recarrega sem piscar a tela.
  useEffect(() => {
    if (rev > 0) refresh()
  }, [rev, refresh])
  // Todos os registros do período; os filtros escolhem quais aparecem.
  const entries = useMemo<Entry[]>(() => {
    if (state.status !== 'ok') return []
    const [{ days }, { symptoms }] = state.data
    return days.flatMap((d) => [
      ...d.meals.map((meal) => ({ day: d.day, meal })),
      ...symptoms.filter((s) => s.day === d.day).map((symptom) => ({ day: d.day, symptom })),
    ])
  }, [state])
  const c = useCollection(schema, entries)
  const panel = useFilterPanel(schema.scope)
  if (state.status === 'error') return <ErrorState onRetry={retry} />
  if (state.status === 'loading') return <LoadingState variant="row" />
  const [{ days }] = state.data
  const rows = [...days]
    .reverse()
    .map((d) => {
      const mine = c.result.items.filter((e) => e.day === d.day)
      return { d, meals: mine.flatMap((e) => e.meal ?? []), syms: mine.flatMap((e) => e.symptom ?? []) }
    })
    .filter((r) => r.meals.length || r.syms.length)
  if (!entries.length) return <EmptyState icon="camera" title="O diário começa com a primeira refeição" hint="Quando puder, registre um prato. Sem pressa." />
  return (
    <>
      <FilterBar panel={panel} chips={collectionChips(c)} count={countLabel(c.result.count, c.result.total, NOUN)} onClear={c.clearAll} />
      <FilterSplit panel={panel} action={`Ver ${c.result.count} ${pluralize(c.result.count, ...NOUN)}`} filters={<CollectionFilters schema={schema} c={c} items={entries} />}>
      {!rows.length ? (
        <EmptyState icon="filter" title="Os filtros esconderam tudo" hint="Tire um deles ou limpe para ver o diário de novo." action={<Button onClick={c.clearAll}>Limpar filtros</Button>} />
      ) : (
        rows.map(({ d, meals, syms }) => (
          <section key={d.day}>
            <SectionHeader title={dayLabel(d.day)} />
            <p className="mm-soft">{`${gutLabels[d.gut_state]} · ${d.blocks_nourished} ${pluralize(d.blocks_nourished, 'bloco cuidado', 'blocos cuidados')}`}</p>
            <div className="mm-diary-grid">
              {meals.map((m) => (
                <MealCard key={m.id} meal={m} open={open} run={run} />
              ))}
            </div>
            {syms.map((s) => (
              <div key={s.id} className="mm-symptom">
                <span>{symptomText(s) || 'Sintoma anotado'}</span>
                <Button
                  size="sm"
                  variant="ghost"
                  icon="delete"
                  aria-label="Apagar sintoma"
                  onClick={() => void askDelete('Apagar este sintoma?').then((ok) => ok && run(() => api.del(`${base}/symptoms/${s.id}`), 'Sintoma apagado', () => undefined))}
                >
                  Apagar
                </Button>
              </div>
            ))}
          </section>
        ))
      )}
      </FilterSplit>
    </>
  )
}
