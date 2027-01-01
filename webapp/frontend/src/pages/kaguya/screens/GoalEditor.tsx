// Escrever uma meta (nova ou já salva). O texto é de quem escreve: a tela só confere cinco pontos, mostra os valores ao
// lado e faz perguntas. Nada é completado sozinho, e sempre dá para salvar, com tudo claro ou não.

import { useState } from 'react'
import { Button, Chip, DatePicker, DraftNotice, ErrorState, Field, Icon, Input, LoadingState, MoreFields, NumberInput, Page, Textarea, toast } from '../../../design'
import { addDaysISO, fmtDate } from '../../../design/core/format'
import { useFormDraft } from '../../../lib/useFormDraft'
import { kaguyaApi } from '../api'
import { ExperimentIdeas } from '../components/ExperimentIdeas'
import { ExperimentModal, type ExperimentPrefill } from '../components/GoalModals'
import { GoalValue } from '../components/GoalValue'
import { useKaguya } from '../context'
import { checkGoal, dateInText, rhythmInText } from '../lib/goalCheck'
import { reason } from '../lib/reason'
import { safe, useLoad } from '../lib/useLoad'
import type { Goal, GoalBody } from '../types'

/** Carrega a meta (quando é edição) e só então abre o formulário, já com os valores dela. */
export function GoalEditor({ id }: { id?: number }) {
  const { state, retry } = useLoad<Goal | null>(() => (id === undefined ? Promise.resolve(null) : kaguyaApi.goals.get(id)), [id])
  if (state.status === 'loading') return <Page wide><LoadingState variant="card" count={2} /></Page>
  if (state.status === 'error') return <Page wide><ErrorState onRetry={retry} /></Page>
  return <Editor key={id ?? 'nova'} goal={state.data} />
}

/** Número de um campo de texto; vazio ou inválido vira `null`. */
const num = (s: string): number | null => (s.trim() && Number(s) > 0 ? Number(s) : null)
const str = (n: number | null | undefined): string => (n == null ? '' : String(n))
const text = (s: string): string | null => s.trim() || null

function Editor({ goal }: { goal: Goal | null }) {
  const k = useKaguya()
  const isNew = !goal
  // Tudo num objeto só: o rascunho do aparelho guarda e devolve de uma vez.
  const [f, setF] = useState({
    title: goal?.title ?? '', area: goal?.value_area ?? null as string | null, aboutHealth: goal?.about_health ?? false,
    deadline: goal?.deadline ?? addDaysISO(k.today, 90),
    // Meta já salva: a data conta como escolhida. Em rascunho e meta nova, os 90 dias são só uma sugestão.
    chosen: goal?.status === 'active',
    weekly: str(goal?.weekly_target), current: goal?.weekly_current == null ? '' : String(goal.weekly_current),
    minimum: goal?.minimum_text ?? '', starter: goal?.starter_text ?? '', obstacle: goal?.obstacle_text ?? '',
    why: goal?.why ?? '', target: str(goal?.metric_target), unit: goal?.metric_unit ?? '', anti: goal?.anti_goals ?? '', account: goal?.accountability ?? '',
  })
  const set = (patch: Partial<typeof f>) => setF((old) => ({ ...old, ...patch }))
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  const [testing, setTesting] = useState(false) // "Testar antes" aberto?
  const [prefill, setPrefill] = useState<ExperimentPrefill | null>(null) // teste escolhido, esperando confirmação
  // Quantas metas já estão abertas: com três, uma frase lembra que dá para deixar uma descansar.
  const open = useLoad(() => safe(() => kaguyaApi.goals.list(), []), [])
  const openCount = open.state.status === 'ok' ? open.state.data.length : 0

  const kept = useFormDraft('meta', f, setF, { item: goal?.id, title: (v) => v.title.trim() || 'uma meta' })
  const points = checkGoal({
    title: f.title, weeklyTarget: num(f.weekly), weeklyCurrent: f.current.trim() === '' ? null : Number(f.current),
    metricTarget: num(f.target), why: f.why, valueArea: f.area, deadlineChosen: f.chosen,
  }, k.today)
  // O que está só no texto vira uma oferta de um toque; a tela não preenche sozinha.
  const rhythm = f.weekly.trim() ? null : rhythmInText(f.title)
  const date = f.chosen ? null : dateInText(f.title, k.today)

  // Monta o que vai para o servidor. O título vai exatamente como foi escrito.
  const body = (): GoalBody & { title: string; deadline: string } => ({
    title: f.title, deadline: f.deadline, value_area: f.area, about_health: f.aboutHealth ? true : goal?.about_health == null ? null : false,
    weekly_target: num(f.weekly), weekly_current: f.current.trim() === '' ? null : Number(f.current),
    minimum_text: text(f.minimum), starter_text: text(f.starter), obstacle_text: text(f.obstacle), why: text(f.why),
    metric_target: num(f.target), metric_unit: num(f.target) ? text(f.unit) : null, anti_goals: text(f.anti), accountability: text(f.account),
  })
  const fail = () => toast('Não foi possível desfazer.', { tone: 'error' })

  const save = async () => {
    if (!f.title.trim()) { setError('Escreva a meta do seu jeito. Uma frase já basta.'); return }
    setSaving(true)
    try {
      if (goal) {
        const res = await kaguyaApi.goals.update(goal.id, { ...body(), draft: false })
        toast('Meta salva.', { tone: 'success', undo: () => { if (res.previous) void kaguyaApi.goals.update(goal.id, res.previous).then(k.reload).catch(fail) } })
        kept.done(); k.reload(); k.goto({ view: 'goals', id: goal.id })
      } else {
        const res = await kaguyaApi.goals.create(body())
        // Desfazer manda para a lixeira e volta para a lista, para não sobrar uma tela de meta que não existe.
        toast('Meta salva.', { tone: 'success', undo: () => {
          void kaguyaApi.goals.del(res.id!).then(() => {
            // Tocar sem querer acontece (há outros "Desfazer" na tela): dá para trazer a meta de volta com tudo.
            toast('Meta retirada.', { undo: () => { void kaguyaApi.goals.restore(res.id!).then(k.reload).catch(fail) } })
            k.goto({ view: 'goals' }); k.reload()
          }).catch(fail)
        } })
        kept.done(); k.reload(); k.goto({ view: 'goals', id: res.id })
      }
    } catch (e) { kept.failed(e); setError(reason(e, 'Não foi possível salvar a meta.')) } finally { setSaving(false) }
  }

  const remove = async () => {
    if (!goal) return
    try {
      await kaguyaApi.goals.del(goal.id)
      toast('Meta excluída.', { undo: () => { void kaguyaApi.goals.restore(goal.id).then(k.reload).catch(fail) } })
      kept.done(); k.reload(); k.goto({ view: 'goals' })
    } catch (e) { toast(reason(e, 'Não foi possível excluir a meta.'), { tone: 'error' }) }
  }

  return (
    <Page wide className="kn-page kn-big">
      <div><button type="button" className="ds-back-l" onClick={() => k.goto({ view: 'goals', id: goal?.id })}><Icon name="left" size={16} /> {goal ? 'Voltar para a meta' : 'Metas'}</button></div>
      <DraftNotice draft={kept} />
      <div className="kn-ge">
        <div className="kn-ge-main">
          <Field label="O que você quer?" error={error || undefined}>{(c) => (
            <Textarea {...c} className="kn-ge-title" autoFocus={isNew} rows={2} value={f.title} placeholder="Escreva do seu jeito" onChange={(e) => { set({ title: e.target.value }); setError('') }} />
          )}</Field>

          <div className="kn-props">
            <Field label="Quantas vezes por semana">{(c) => <NumberInput {...c} min={1} max={7} value={f.weekly} placeholder="Se tiver ritmo" onChange={(e) => set({ weekly: e.target.value })} />}</Field>
            <Field label="Até quando">{(c) => <DatePicker id={c.id} value={f.deadline} onChange={(deadline) => set({ deadline, chosen: true })} />}</Field>
          </div>
          {(rhythm !== null || date !== null || !f.chosen) && (
            <div className="kn-chips">
              {rhythm !== null && <Chip icon="add" onClick={() => set({ weekly: String(rhythm) })}>Usar {rhythm} por semana</Chip>}
              {date !== null
                ? <Chip icon="add" onClick={() => set({ deadline: date, chosen: true })}>Usar {fmtDate(date)}</Chip>
                : !f.chosen && <Chip icon="check" onClick={() => set({ chosen: true })}>Pode ser {fmtDate(f.deadline)}</Chip>}
            </div>
          )}

          <MoreFields filled={!!(f.minimum || f.starter || f.obstacle || f.current)} label="Para facilitar (opcional)">
            <Field label="Em semana ruim, o mínimo que já vale" hint="Fazer o mínimo conta igual.">{(c) => <Input {...c} value={f.minimum} placeholder="Ex.: 10 minutos" onChange={(e) => set({ minimum: e.target.value })} />}</Field>
            <Field label="Um começo de 2 minutos, e quando">{(c) => <Input {...c} value={f.starter} placeholder="Ex.: depois do café, separar o material" onChange={(e) => set({ starter: e.target.value })} />}</Field>
            <Field label="Se travar, então…">{(c) => <Input {...c} value={f.obstacle} placeholder="Ex.: faço só a primeira parte" onChange={(e) => set({ obstacle: e.target.value })} />}</Field>
            <Field label="Quantas vezes por semana você já faz hoje">{(c) => <NumberInput {...c} min={0} max={7} value={f.current} onChange={(e) => set({ current: e.target.value })} />}</Field>
          </MoreFields>
          <MoreFields filled={!!(f.why || f.target || f.anti || f.account)} label="Mais detalhes (opcional)">
            <Field label="Por que isso importa">{(c) => <Input {...c} value={f.why} onChange={(e) => set({ why: e.target.value })} />}</Field>
            <div className="kn-props">
              <Field label="Número para acompanhar">{(c) => <NumberInput {...c} min={1} value={f.target} placeholder="12" onChange={(e) => set({ target: e.target.value })} />}</Field>
              <Field label="De quê">{(c) => <Input {...c} value={f.unit} placeholder="livros, aulas…" onChange={(e) => set({ unit: e.target.value })} />}</Field>
            </div>
            <Field label="O que evitar no caminho">{(c) => <Input {...c} value={f.anti} onChange={(e) => set({ anti: e.target.value })} />}</Field>
            <Field label="Com quem contar">{(c) => <Input {...c} value={f.account} onChange={(e) => set({ account: e.target.value })} />}</Field>
          </MoreFields>

          {goal?.status !== 'active' && openCount >= 3 && <p className="kn-note kn-ge-last">Você já tem {openCount} metas abertas. Dá para salvar mesmo assim ou deixar uma descansar antes.</p>}
          <div className="kn-chips kn-ge-actions kn-ge-last">
            <Button variant="primary" disabled={saving} onClick={() => void save()}>{saving ? 'Salvando…' : 'Salvar meta'}</Button>
            <Button icon="experiment" disabled={!f.title.trim()} onClick={() => setTesting(true)}>Testar antes</Button>
            {goal && <Button variant="ghost" icon="delete" onClick={() => void remove()}>Excluir</Button>}
          </div>
        </div>

        <aside className="kn-ge-side" aria-label="Ajuda para a meta">
          <section className="kn-ge-box" aria-labelledby="kn-ge-chk" aria-live="polite">
            <h3 id="kn-ge-chk">Como ela está</h3>
            {points.length === 0 && <p className="kn-note">Quando você escrever, aparecem aqui algumas perguntas para ajudar. Você responde se quiser.</p>}
            {points.length > 0 && points.every((p) => p.clear) ? <p className="kn-ic"><Icon name="check" size={16} /> Já está bom.</p> : (
              <ul className="kn-pts">
                {points.map((p) => (
                  <li key={p.key} className={p.clear ? 'kn-pt-ok' : undefined}>
                    <Icon name={p.clear ? 'check' : 'help'} size={16} />
                    <div><b>{p.label}</b>{p.clear ? <span className="ds-sr-only">: claro</span> : <span>{p.question}</span>}</div>
                  </li>
                ))}
              </ul>
            )}
          </section>
          <GoalValue title={f.title} area={f.area} onArea={(area) => set({ area })} aboutHealth={f.aboutHealth} onAboutHealth={(aboutHealth) => set({ aboutHealth })} />
        </aside>
      </div>

      {testing && (
        <ExperimentIdeas title={f.title} area={f.area} aboutHealth={f.aboutHealth} onClose={() => setTesting(false)}
          onPick={(idea, aboutHealth) => { setTesting(false); setPrefill({ title: idea?.title ?? '', days: idea?.days ?? 7, aboutHealth }) }} />
      )}
      {prefill && (
        <ExperimentModal
          goalId={goal?.id}
          prefill={prefill}
          // Meta ainda não salva: ela só vira rascunho quando o teste é confirmado, e sai junto no Desfazer.
          draftGoal={goal ? undefined : { title: f.title, create: async () => (await kaguyaApi.goals.create({ ...body(), draft: true })).id! }}
          onClose={() => setPrefill(null)}
          onSaved={(goalId) => { kept.done(); k.reload(); if (goalId != null) k.goto({ view: 'goals', id: goalId }) }}
        />
      )}
    </Page>
  )
}
