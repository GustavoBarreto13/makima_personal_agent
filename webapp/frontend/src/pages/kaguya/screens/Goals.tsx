// Metas: a direção, nas palavras da pessoa. A lista agrupa as abertas por área e põe rascunhos e encerradas à parte. O
// detalhe (DetailPage do DS) tem a semana com "Fiz hoje", os marcos, os movimentos vinculados e a pergunta leve sobre
// seguir com ela. Nada aqui fala em atraso, falha ou sequência. Escrever e editar ficam em `GoalEditor.tsx`.

import { useCallback, useState } from 'react'
import {
  Button, Chip, DetailPage, EmptyState, ErrorState, Icon, IconButton, Img, Input, LoadingState, NumberInput, Page, ProgressBar, SectionHeader, Select, toast,
} from '../../../design'
import { getAgent } from '../../../design/core/agents'
import { fmtDate } from '../../../design/core/format'
import { kaguyaApi } from '../api'
import { ExperimentModal } from '../components/GoalModals'
import { GoalReview } from '../components/GoalReview'
import { GoalWeek, logGoal, weekText } from '../components/GoalWeek'
import { VERDICT_LABEL } from '../components/ExperimentResult'
import { useKaguya } from '../context'
import { reason } from '../lib/reason'
import { useLoad } from '../lib/useLoad'
import { VALUE_LABEL } from '../lib/valueAreas'
import type { Goal, GoalOutcome, LinkableItem, MovementType } from '../types'

// Cor de destaque do agente Kaguya (vem do cadastro de agentes do Design System).
const HUE = getAgent('kaguya').hue
// Como uma meta terminou. Os três primeiros são de metas antigas, com nomes que não julgam.
const OUTCOME_LABEL: Record<GoalOutcome, string> = { achieved: 'Cheguei lá', missed: 'Encerrada', revise: 'Mudou', let_go: 'Deixei ir' }
// Tipos de "movimento": itens que podem ser vinculados a uma meta para fazê-la andar.
const MOVEMENTS: { value: MovementType; label: string }[] = [{ value: 'experiment', label: 'Experimento' }, { value: 'task', label: 'Tarefa' }, { value: 'habit', label: 'Hábito' }]

/** Área mostrada: a dos valores ou, nas metas antigas, o texto livre. */
const areaOf = (g: Pick<Goal, 'value_area' | 'life_area'>): string => (g.value_area ? VALUE_LABEL[g.value_area] ?? '' : g.life_area?.trim() ?? '')

/** Resume o progresso numérico: métrica (atual/alvo + unidade) e marcos concluídos, separados por " · ". */
export function metricSummary(g: Pick<Goal, 'metric_target' | 'metric_current' | 'metric_unit' | 'milestones_total' | 'milestones_done'>): string {
  const parts: string[] = []
  if (g.metric_target != null) parts.push(`${g.metric_current ?? 0}/${g.metric_target}${g.metric_unit ? ` ${g.metric_unit}` : ''}`)
  if (g.milestones_total > 0) parts.push(`${g.milestones_done}/${g.milestones_total} marcos`)
  return parts.join(' · ')
}

/** Cartão de uma meta na lista: título (abre o detalhe), a semana e "Fiz hoje". */
function GoalCard({ goal, onOpen, reload }: { goal: Goal; onOpen: (id: number) => void; reload: () => void }) {
  const closed = goal.status === 'closed'
  const numbers = metricSummary(goal)
  return (
    <article className={`kn-goal${closed ? ' kn-goal-closed' : ''}`} aria-label={goal.title}>
      <div className="kn-goal-h">
        <button type="button" className="kn-goal-title" onClick={() => onOpen(goal.id)}>{goal.title}</button>
        {closed && goal.outcome && <Chip on>{OUTCOME_LABEL[goal.outcome]}</Chip>}
      </div>
      {goal.status === 'active' && <p>{weekText(goal)}</p>}
      {goal.total_done > 0 && <p className="kn-note">Você já fez isto {goal.total_done} {goal.total_done === 1 ? 'vez' : 'vezes'}.</p>}
      {numbers && <p className="ds-mono kn-goal-meta">{numbers}</p>}
      {goal.status === 'draft' && <div><Button icon="edit" onClick={() => onOpen(goal.id)}>Continuar escrevendo</Button></div>}
      {goal.status === 'active' && (goal.logged_today
        ? <div><Chip on icon="check" onClick={() => onOpen(goal.id)}>{goal.logged_today === 'minimum' ? 'Mínimo feito hoje' : 'Feito hoje'}</Chip></div>
        : <div><Button icon="check" onClick={() => void logGoal(goal, 'normal', reload)}>Fiz hoje</Button></div>)}
    </article>
  )
}

/** Tela de Metas: as abertas por área, os rascunhos e as encerradas. */
export function Goals() {
  const k = useKaguya()
  const { state, retry } = useLoad(() => kaguyaApi.goals.list(true, true), [k.rev])
  // Abre o detalhe de uma meta.
  const open = (id: number) => k.goto({ view: 'goals', id })
  // Escrever uma meta é uma página própria.
  const create = () => k.goto({ view: 'goals', mode: 'new' })

  return (
    <Page wide className="kn-page kn-big">
      <div className="kn-quick">
        <p className="kn-note">Uma direção para seguir, no seu ritmo. Poucas de cada vez já basta.</p>
        <Button variant="primary" icon="add" onClick={create}>Nova meta</Button>
      </div>
      {state.status === 'loading' && <LoadingState variant="card" count={3} />}
      {state.status === 'error' && <ErrorState onRetry={retry} />}
      {state.status === 'ok' && (() => {
        const goals = state.data
        const active = goals.filter((g) => g.status === 'active')
        const drafts = goals.filter((g) => g.status === 'draft')
        const closed = goals.filter((g) => g.status === 'closed')
        if (goals.length === 0) {
          return <EmptyState icon="goal" title="Nenhuma meta ainda" hint="Escreva uma do seu jeito. Se preferir, comece por um teste pequeno em Experimentos." action={<Button variant="primary" icon="add" onClick={create}>Nova meta</Button>} />
        }
        const byArea = new Map<string, Goal[]>()
        for (const g of active) byArea.set(areaOf(g), [...(byArea.get(areaOf(g)) ?? []), g])
        // “Sem área” por último.
        const areas = [...byArea.keys()].sort((a, b) => (a === '' ? 1 : b === '' ? -1 : a.localeCompare(b)))
        return (
          <div className="kn-areas">
            {areas.map((a) => (
              <section key={a || 'sem'} aria-label={a || 'Sem área'}>
                <SectionHeader title={a || 'Sem área'} mono={`${byArea.get(a)!.length}`} />
                <div className="kn-goals">{byArea.get(a)!.map((g) => <GoalCard key={g.id} goal={g} onOpen={open} reload={k.reload} />)}</div>
              </section>
            ))}
            {drafts.length > 0 && (
              <section aria-label="Rascunhos">
                <SectionHeader title="Rascunhos" mono={`${drafts.length}`} />
                <div className="kn-goals">{drafts.map((g) => <GoalCard key={g.id} goal={g} onOpen={open} reload={k.reload} />)}</div>
              </section>
            )}
            {closed.length > 0 && (
              <section aria-label="Encerradas">
                <SectionHeader title="Encerradas" mono={`${closed.length}`} />
                <div className="kn-goals">{closed.map((g) => <GoalCard key={g.id} goal={g} onOpen={open} reload={k.reload} />)}</div>
              </section>
            )}
          </div>
        )
      })()}
    </Page>
  )
}

/** Detalhe de uma meta: a semana, métrica e marcos, movimentos vinculados e a pergunta sobre seguir com ela. */
export function GoalDetail({ id }: { id: number }) {
  const k = useKaguya()
  const { state, retry } = useLoad(() => kaguyaApi.goals.get(id), [id, k.rev])
  const [tab, setTab] = useState('progresso') // aba aberta
  const [rethinking, setRethinking] = useState(false) // a pessoa abriu a pergunta sobre a meta
  const [newExp, setNewExp] = useState(false) // modal de novo experimento (já vinculado à meta)
  const [metric, setMetric] = useState<string | null>(null) // valor digitado da métrica (null = usa o valor salvo)
  const [milestone, setMilestone] = useState('') // título do novo marco
  const [linkType, setLinkType] = useState<MovementType>('experiment') // tipo de movimento a vincular
  const [linkItem, setLinkItem] = useState('') // id do item escolhido para vincular (texto do select)
  const [extProvider, setExtProvider] = useState('') // provedor externo escolhido (vazio = o primeiro)
  const [extQuery, setExtQuery] = useState('') // texto da busca no provedor externo
  const [extResults, setExtResults] = useState<{ id: string; label: string; sublabel?: string | null }[]>([]) // resultados da busca externa
  // Itens que podem ser vinculados (do tipo escolhido) e provedores externos de vínculo.
  const linkables = useLoad<LinkableItem[]>(() => kaguyaApi.goals.linkable(linkType), [linkType, k.rev])
  const providers = useLoad(() => kaguyaApi.goals.linkProviders(), [])

  // Volta para a lista de metas.
  const back = useCallback(() => k.goto({ view: 'goals' }), [k])
  // Executa uma ação, avisa o resultado e recarrega; em erro mostra o motivo no toast.
  const run = async (fn: () => Promise<unknown>, fallback: string, ok?: string) => {
    try { await fn(); if (ok) toast(ok, { tone: 'success' }); k.reload() } catch (e) { toast(reason(e, fallback), { tone: 'error' }) }
  }

  if (state.status === 'loading') return <Page wide><LoadingState variant="card" count={2} /></Page>
  if (state.status === 'error') return <Page wide><ErrorState onRetry={retry} /></Page>
  const goal = state.data
  const closed = goal.status === 'closed'
  const mv = goal.movements ?? { experiments: [], tasks: [], habits: [] }
  const external = Object.entries(mv.external ?? {})
  const picked = linkables.state.status === 'ok' ? linkables.state.data.find((l) => String(l.id) === linkItem) : undefined
  const metricValue = metric ?? (goal.metric_current != null ? String(goal.metric_current) : '')
  const providerId = extProvider || (providers.state.status === 'ok' ? providers.state.data[0]?.id ?? '' : '')

  // Salva o valor atual da métrica; campo vazio vale 0 e texto não numérico é recusado.
  const saveMetric = () => {
    const v = metricValue.trim() === '' ? 0 : Number(metricValue)
    if (Number.isNaN(v)) { toast('Valor inválido.', { tone: 'error' }); return }
    void run(() => kaguyaApi.goals.update(id, { metric_current: v }), 'Não foi possível atualizar a métrica.', 'Métrica atualizada.').then(() => setMetric(null))
  }
  const edit = () => k.goto({ view: 'goals', id, mode: 'edit' })
  // Reabrir = desfazer a última resposta, que foi a que encerrou a meta.
  const reopen = () => run(() => kaguyaApi.goals.undoReview(id, goal.last_review_id!), 'Não foi possível reabrir.', 'Meta aberta de novo.')
  const numbers = metricSummary(goal)
  // Uma pergunta por vez: com esta aberta, a da semana passada espera.
  const asking = goal.status === 'active' && (goal.review_invite != null || rethinking)

  // Conteúdo da aba Acompanhar: a semana, o que a pessoa escreveu, métrica e marcos.
  const progresso = (
    <div className="kn-er">
      <div className="kn-er-col">
      {asking && <GoalReview key={goal.last_review_id ?? 0} goal={goal} onClose={() => setRethinking(false)} />}
      {goal.status === 'active' && <GoalWeek goal={goal} onEdit={edit} askLastWeek={!asking} />}
      {goal.status === 'draft' && <p>Rascunho: ele fica guardado enquanto você testa. Para valer como meta, toque em “Continuar escrevendo”.</p>}
      {goal.status === 'draft' && mv.experiments.length > 0 && (
        <section className="kn-ge-box" aria-label="Seu teste">
          <h3>Seu teste</h3>
          {mv.experiments.map((e) => <div key={e.id} className="kn-ge-ask"><span>{e.title}</span><Button onClick={() => k.goto({ view: 'experiments', id: e.id })}>Abrir o teste</Button></div>)}
        </section>
      )}
      {closed && goal.total_done > 0 && <p className="kn-gw-total">Você fez isto <b>{goal.total_done} {goal.total_done === 1 ? 'vez' : 'vezes'}</b>.</p>}
      {closed && goal.review && <p><b>O que você percebeu:</b> {goal.review}</p>}
      {goal.why && <p><b>Por quê:</b> {goal.why}</p>}
      {goal.anti_goals && <p><b>O que evitar:</b> {goal.anti_goals}</p>}
      {goal.accountability && <p><b>Com quem contar:</b> {goal.accountability}</p>}
      {numbers && goal.progress_pct != null && <ProgressBar value={goal.progress_pct} label={numbers} />}
      </div>

      <div className="kn-er-col">
      {goal.metric_target != null && !closed && (
        <section aria-label="Métrica">
          <SectionHeader title="Métrica" />
          <Button size="sm" icon={goal.metric_mode === 'auto' ? 'link' : 'edit'} title="Alternar entre valor manual e calculado a partir dos itens vinculados"
            onClick={() => void run(() => kaguyaApi.goals.setMetricMode(id, goal.metric_mode === 'auto' ? 'manual' : 'auto'), 'Não foi possível alternar o modo da métrica.')}>
            {goal.metric_mode === 'auto' ? 'Automática' : 'Manual'}
          </Button>
          {goal.metric_mode === 'auto' ? (
            <p className="ds-hint">Calculada a partir dos itens vinculados: <b>{goal.metric_current}</b> de {goal.metric_target}{goal.metric_unit ? ` ${goal.metric_unit}` : ''}.</p>
          ) : (
            <div className="kn-quick-i">
              <NumberInput aria-label={`Valor atual (de ${goal.metric_target}${goal.metric_unit ? ` ${goal.metric_unit}` : ''})`} value={metricValue} onChange={(e) => setMetric(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') saveMetric() }} />
              <span className="ds-hint">de {goal.metric_target}{goal.metric_unit ? ` ${goal.metric_unit}` : ''}</span>
              <Button variant="primary" onClick={saveMetric}>Salvar</Button>
            </div>
          )}
        </section>
      )}

      <section aria-label="Marcos">
        <SectionHeader title="Marcos" mono={goal.milestones_total ? `${goal.milestones_done}/${goal.milestones_total}` : undefined} />
        <ul className="kn-ms">
          {(goal.milestones ?? []).map((m) => (
            <li key={m.id} className={m.done ? 'kn-ms-done' : ''}>
              <button type="button" className={`kn-check kn-p1${m.done ? ' kn-checked' : ''}`} role="checkbox" aria-checked={m.done} aria-label={m.done ? `Reabrir o marco “${m.title}”` : `Concluir o marco “${m.title}”`} disabled={closed}
                onClick={() => void run(() => kaguyaApi.goals.updateMilestone(id, m.id, { done: !m.done }), 'Não foi possível atualizar o marco.')}>
                {m.done && <Icon name="check" size={12} strokeWidth={3} />}
              </button>
              <span className="kn-title">{m.title}</span>
              {!closed && <IconButton icon="delete" label={`Remover o marco “${m.title}”`} size={14} onClick={() => void run(() => kaguyaApi.goals.delMilestone(id, m.id), 'Não foi possível remover o marco.')} />}
            </li>
          ))}
        </ul>
        {!closed && (
          <div className="kn-quick-i">
            <Input aria-label="Novo marco" value={milestone} placeholder="Novo marco…" onChange={(e) => setMilestone(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter' && milestone.trim()) void run(() => kaguyaApi.goals.addMilestone(id, milestone.trim()), 'Não foi possível adicionar o marco.', 'Marco adicionado.').then(() => setMilestone('')) }} />
            <Button icon="add" disabled={!milestone.trim()} onClick={() => void run(() => kaguyaApi.goals.addMilestone(id, milestone.trim()), 'Não foi possível adicionar o marco.', 'Marco adicionado.').then(() => setMilestone(''))}>Adicionar</Button>
          </div>
        )}
      </section>
      </div>
    </div>
  )

  // Botão de desvincular um item; o item continua existindo, só deixa de contar para a meta.
  const unlink = (type: MovementType, itemId: number, label: string) =>
    <IconButton icon="close" label={`Desvincular ${label}`} size={14} onClick={() => void run(() => kaguyaApi.goals.unlink(id, type, itemId), 'Não foi possível desvincular.', 'Item desvinculado.')} />

  // Conteúdo da aba Movimentos: experimentos, tarefas e hábitos vinculados.
  const movimentos = (
    <>
      {mv.experiments.length > 0 && (
        <section aria-label="Experimentos vinculados"><SectionHeader title="Experimentos" />
          <ul className="kn-sublist">{mv.experiments.map((e) => (
            <li key={e.id}><button type="button" className="kn-main" onClick={() => k.goto({ view: 'experiments', id: e.id })}><span className="kn-title">{e.title}</span></button><span className="ds-mono">{e.verdict ? VERDICT_LABEL[e.verdict] : e.status === 'paused' ? 'Pausado' : 'Em andamento'}</span>{!closed && unlink('experiment', e.id, e.title)}{e.review && <p className="kn-note kn-sub-note">Você aprendeu: {e.review}</p>}</li>
          ))}</ul>
        </section>
      )}
      {mv.tasks.length > 0 && (
        <section aria-label="Tarefas vinculadas"><SectionHeader title="Tarefas" />
          <ul className="kn-sublist">{mv.tasks.map((t) => (
            <li key={t.id}><button type="button" className="kn-main" onClick={() => k.openTask(t.id)}><span className="kn-title">{t.title}</span></button><span className="ds-mono">{t.completed ? 'concluída' : 'aberta'}</span>{!closed && unlink('task', t.id, t.title)}</li>
          ))}</ul>
        </section>
      )}
      {mv.habits.length > 0 && (
        <section aria-label="Hábitos vinculados"><SectionHeader title="Hábitos" />
          <ul className="kn-sublist">{mv.habits.map((h) => (
            <li key={h.id}><span className="kn-title">{h.name}</span><span className="ds-mono">consistência {h.consistency}</span>{!closed && unlink('habit', h.id, h.name)}</li>
          ))}</ul>
        </section>
      )}
      {external.map(([pid, group]) => (
        <section key={pid} aria-label={group.provider_name}>
          <SectionHeader title={group.provider_name} mono={group.unavailable ? 'indisponível agora' : undefined} />
          <ul className="kn-sublist">{group.items.map((item) => (
            <li key={item.id}>
              {item.cover_url && <Img src={item.cover_url} size="mini" className="kn-cover" />}
              <span className="kn-title">{item.label}{item.sublabel ? ` — ${item.sublabel}` : ''}</span>
              <span className="ds-mono">{item.done ? 'concluído' : 'em andamento'}</span>
              {!closed && <IconButton icon="close" label={`Desvincular ${item.label}`} size={14} onClick={() => void run(() => kaguyaApi.goals.unlinkExternal(id, pid, item.id), 'Não foi possível desvincular.', 'Item desvinculado.')} />}
            </li>
          ))}</ul>
        </section>
      ))}
      {mv.experiments.length === 0 && mv.tasks.length === 0 && mv.habits.length === 0 && external.length === 0 && <p className="ds-hint">Nenhum movimento vinculado ainda.</p>}

      {!closed && (
        <section aria-label="Vincular">
          <SectionHeader title="Vincular movimento" />
          <div className="kn-quick">
            <Select aria-label="Tipo de movimento" value={linkType} onChange={(e) => { setLinkType(e.target.value as MovementType); setLinkItem('') }}>
              {MOVEMENTS.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
            </Select>
            <Select aria-label="Item a vincular" value={linkItem} onChange={(e) => setLinkItem(e.target.value)}>
              <option value="">Escolher item…</option>
              {linkables.state.status === 'ok' && linkables.state.data.map((l) => <option key={l.id} value={l.id}>{l.label}{l.linked_goal_id != null ? ' (vinculado)' : ''}</option>)}
            </Select>
            <Button variant="primary" disabled={!linkItem} onClick={() => void run(() => kaguyaApi.goals.link(id, linkType, Number(linkItem)), 'Não foi possível vincular.', 'Item vinculado.').then(() => setLinkItem(''))}>Vincular</Button>
            {linkType === 'experiment' && <Button icon="add" onClick={() => setNewExp(true)}>Novo experimento</Button>}
          </div>
          {picked?.linked_goal_id != null && picked.linked_goal_id !== id && <p className="ds-hint">Este item já pertence a outra meta — vincular vai movê-lo para esta.</p>}

          {providers.state.status === 'ok' && providers.state.data.length > 0 && (
            <>
              <SectionHeader title="Itens de outros agentes" />
              <div className="kn-quick">
                <Select aria-label="Fonte" value={providerId} onChange={(e) => setExtProvider(e.target.value)}>
                  {providers.state.data.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                </Select>
                <Input aria-label="Buscar item" placeholder="Buscar…" value={extQuery} onChange={(e) => setExtQuery(e.target.value)}
                  onKeyDown={(e) => { if (e.key === 'Enter') void kaguyaApi.goals.searchLinkItems(providerId, extQuery).then(setExtResults).catch(() => { setExtResults([]); toast('Não foi possível buscar.', { tone: 'error' }) }) }} />
                <Button onClick={() => void kaguyaApi.goals.searchLinkItems(providerId, extQuery).then(setExtResults).catch(() => { setExtResults([]); toast('Não foi possível buscar.', { tone: 'error' }) })}>Buscar</Button>
              </div>
              {extResults.length > 0 && (
                <ul className="kn-sublist" aria-label="Resultados da busca">
                  {extResults.map((r) => (
                    <li key={r.id}><span className="kn-title">{r.label}{r.sublabel ? ` — ${r.sublabel}` : ''}</span><Button size="sm" variant="primary" onClick={() => void run(() => kaguyaApi.goals.linkExternal(id, providerId, r.id), 'Não foi possível vincular.', 'Item vinculado.')}>Vincular</Button></li>
                  ))}
                </ul>
              )}
            </>
          )}
        </section>
      )}
    </>
  )

  return (
    <Page wide className="kn-page kn-big">
      <DetailPage
        backLabel="Metas"
        onBack={back}
        title={goal.title}
        subtitle={`Até ${fmtDate(goal.deadline)}`}
        chips={<>{areaOf(goal) && <Chip on>{areaOf(goal)}</Chip>}{goal.status === 'draft' && <Chip on>Rascunho</Chip>}{closed && goal.outcome && <Chip on>{OUTCOME_LABEL[goal.outcome]}</Chip>}</>}
        icon="goal"
        hue={HUE}
        actions={closed
          ? goal.last_review_id != null && <Button icon="undo" onClick={() => void reopen()}>Reabrir</Button>
          : (
            <>
              <Button icon="edit" variant={goal.status === 'draft' ? 'primary' : 'default'} onClick={edit}>{goal.status === 'draft' ? 'Continuar escrevendo' : 'Editar'}</Button>
              {goal.status === 'active' && <Button variant="ghost" onClick={() => { setTab('progresso'); setRethinking(true) }}>Repensar a meta</Button>}
            </>
          )}
        tabs={[{ id: 'progresso', label: 'Acompanhar', content: progresso }, { id: 'movimentos', label: 'Movimentos', content: movimentos }]}
        tab={tab}
        onTab={setTab}
      />
      {newExp && <ExperimentModal goalId={id} onClose={() => setNewExp(false)} onSaved={k.reload} />}
    </Page>
  )
}
