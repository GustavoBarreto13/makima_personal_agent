// Diário Visual da Maomao (spec 084): linha do tempo dos últimos 14 dias (hoje incluso), com foto, leitura da IA,
// retorno digestivo e sintomas avulsos. Mostra o que aconteceu, sem julgar: nada de "falhou" ou vermelho.
import { useEffect, useState } from 'react'
import { Button, Chip, confirm, EmptyState, ErrorState, Img, LoadingState, SectionHeader } from '../../design'
import { api } from '../../lib/api'
import { useLoad } from '../makima/lib'
import {
  addDays,
  base,
  blockLabels,
  chipLabels,
  consistencyLabels,
  feedbackLabels,
  getRange,
  getSymptoms,
  gutLabels,
  levelLabels,
  photoUrl,
  pluralize,
  portionLabels,
  today,
  type Meal,
  type Symptom,
} from './maomao'
import type { Actions } from './MaomaoShell'

type Filter = 'tudo' | 'foto' | 'sintomas'
const filterLabels: Record<Filter, string> = { tudo: 'Tudo', foto: 'Com foto', sintomas: 'Sintomas' }

/** Dia "AAAA-MM-DD" → "qui, 18/12" (sem criar Date em UTC). */
function dayLabel(iso: string): string {
  const [y, m, d] = iso.split('-').map(Number)
  return new Intl.DateTimeFormat('pt-BR', { weekday: 'short', day: '2-digit', month: '2-digit' }).format(new Date(y, m - 1, d))
}

function symptomText(s: Symptom): string {
  const parts: string[] = []
  if (s.gases !== null) parts.push(`gases ${levelLabels[s.gases].toLowerCase()}`)
  if (s.distensao !== null) parts.push(`distensão ${levelLabels[s.distensao].toLowerCase()}`)
  if (s.dor !== null) parts.push(`dor ${levelLabels[s.dor].toLowerCase()}`)
  if (s.frequencia !== null) parts.push(`${s.frequencia}x ao banheiro`)
  if (s.consistencia) parts.push(consistencyLabels[s.consistencia].toLowerCase())
  return [parts.join(' · '), s.notes].filter(Boolean).join(' — ')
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
  const [filter, setFilter] = useState<Filter>('tudo')
  // Últimos 14 dias INCLUINDO hoje: de hoje-13 até hoje.
  const [start] = useState(() => addDays(today(), -13))
  const { state, retry, refresh } = useLoad(() => Promise.all([getRange(start, 14), getSymptoms(14)]))
  // Depois de qualquer gravação o shell sobe `rev`: recarrega sem piscar a tela.
  useEffect(() => {
    if (rev > 0) refresh()
  }, [rev, refresh])
  if (state.status === 'error') return <ErrorState onRetry={retry} />
  if (state.status === 'loading') return <LoadingState variant="row" />
  const [{ days }, { symptoms }] = state.data
  const rows = [...days]
    .reverse()
    .map((d) => {
      const meals = filter === 'sintomas' ? [] : d.meals.filter((m) => filter !== 'foto' || m.photo_id)
      const syms = filter === 'foto' ? [] : symptoms.filter((s) => s.day === d.day)
      return { d, meals, syms }
    })
    .filter((r) => r.meals.length || r.syms.length)
  return (
    <>
      <div className="mm-chips" role="group" aria-label="Filtro do diário">
        {(Object.keys(filterLabels) as Filter[]).map((f) => (
          <Chip key={f} on={filter === f} onClick={() => setFilter(f)}>
            {filterLabels[f]}
          </Chip>
        ))}
      </div>
      {!rows.length ? (
        <EmptyState
          icon="camera"
          title={filter === 'tudo' ? 'O diário começa com a primeira refeição' : 'Nada por aqui neste filtro'}
          hint={filter === 'tudo' ? 'Quando puder, registre um prato. Sem pressa.' : 'Troque o filtro para ver o resto.'}
        />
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
    </>
  )
}
