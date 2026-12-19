// Diário Visual da Maomao (spec 084): linha do tempo de pratos (com foto), sintomas avulsos e como cada refeição caiu.
// Mostra o que aconteceu, sem julgar: nada de "falhou", barra vermelha ou comparação com o ideal.
import { useEffect, useState } from 'react'
import { Chip, EmptyState, ErrorState, Img, LoadingState, SectionHeader } from '../../design'
import { api } from '../../lib/api'
import { useLoad } from '../makima/lib'
import {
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
  portionLabels,
  today,
  type Meal,
  type Symptom,
} from './maomao'
import type { Actions } from './MaomaoShell'

/** Dia "AAAA-MM-DD" → "qui, 18/12" (sem criar Date em UTC). */
function dayLabel(iso: string): string {
  const [y, m, d] = iso.split('-').map(Number)
  const date = new Date(y, m - 1, d)
  return new Intl.DateTimeFormat('pt-BR', { weekday: 'short', day: '2-digit', month: '2-digit' }).format(date)
}

/** Primeiro dia da janela: 13 dias atrás (duas semanas), em dia local. */
function startOfWindow(): string {
  const [y, m, d] = today().split('-').map(Number)
  const date = new Date(y, m - 1, d - 13)
  return new Intl.DateTimeFormat('sv-SE').format(date)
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

function MealCard({ meal, run }: { meal: Meal; run: Actions['run'] }) {
  const reading = meal.vision_json
  return (
    <article className="mm-meal">
      {meal.photo_id ? <Img src={photoUrl(meal.photo_id)} alt={meal.title || blockLabels[meal.block]} className="mm-photo" /> : null}
      <div className="mm-meal-body">
        <strong>{blockLabels[meal.block]}</strong>
        <span>{meal.title || reading?.summary || 'Sem descrição'}</span>
        <span className="mm-soft">
          {[meal.portion_eaten ? portionLabels[meal.portion_eaten] : '', reading?.texture_prep, ...meal.emotion_chips.map((c) => chipLabels[c] ?? c)]
            .filter(Boolean)
            .join(' · ')}
        </span>
        {/* Como a refeição caiu: registro opcional, nunca rotula o alimento como proibido. */}
        <div className="mm-chips">
          {Object.entries(feedbackLabels).map(([k, label]) => (
            <Chip
              key={k}
              on={meal.digestive_feedback === k}
              onClick={() => run(() => api.patch(`${base}/meals/${meal.id}`, { digestive_feedback: k }), 'Anotado', () => undefined)}
            >
              {label}
            </Chip>
          ))}
        </div>
      </div>
    </article>
  )
}

export function DiaryView({ run, rev }: Actions & { rev: number }) {
  const [start] = useState(startOfWindow)
  const { state, retry, refresh } = useLoad(() => Promise.all([getRange(start), getSymptoms(14)]))
  // Depois de qualquer gravação o shell sobe `rev`: recarrega sem piscar a tela.
  useEffect(() => {
    if (rev > 0) refresh()
  }, [rev, refresh])
  if (state.status === 'error') return <ErrorState onRetry={retry} />
  if (state.status === 'loading') return <LoadingState variant="row" />
  const [{ days }, { symptoms }] = state.data
  const rows = [...days].reverse().filter((d) => d.meals.length || symptoms.some((s) => s.day === d.day))
  if (!rows.length) {
    return <EmptyState icon="camera" title="O diário começa com a primeira foto" hint="Quando puder, registre um prato. Sem pressa." />
  }
  return (
    <>
      {rows.map((d) => (
        <section key={d.day}>
          <SectionHeader title={dayLabel(d.day)} mono={gutLabels[d.gut_state]} />
          {d.meals.map((m) => (
            <MealCard key={m.id} meal={m} run={run} />
          ))}
          {symptoms
            .filter((s) => s.day === d.day)
            .map((s) => (
              <p key={s.id} className="mm-symptom">
                {symptomText(s) || 'Sintoma anotado'}
              </p>
            ))}
        </section>
      ))}
    </>
  )
}
