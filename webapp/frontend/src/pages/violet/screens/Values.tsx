// Avaliação dos Valores (spec 076) — ferramenta guiada para clarear os princípios que orientam a vida, separar
// objetivos (com linha de chegada) de direções valorizadas (contínuas) e achar onde a rotina está desalinhada.
// Três fases, uma pergunta por tela (bom de fazer no celular), com salvamento automático:
//   0. Antes de começar — não há certo/errado; objetivo ≠ valor; responda pelo mundo ideal.
//   I. As 12 áreas — o "você ideal" em cada uma (pode pular sem culpa), com perguntas-guia e dicas do roteiro.
//  II. Seis notas de 1 a 10 por área (a Ação é só da semana passada).
//      Diagnóstico — as áreas de alerta: importa muito, a ação satisfaz pouco e preocupa.
// III. Narrativa (uma frase de direção por área) e ações compromissadas nas áreas críticas.
// O resumo vira contexto do Conselho do Dia e da Revisão semanal. Refazer cria uma versão nova (histórico).

import { useEffect, useMemo, useRef, useState, type ReactElement } from 'react'
import {
  Button, Chip, EmptyState, ErrorState, Field, Hero, Icon, Input, LoadingState, MoreFields, Page, ProgressBar, SectionHeader, Textarea, confirm, toast,
} from '../../../design'
import { fmtDate } from '../../../design/core/format'
import { kaguyaApi } from '../../kaguya/api'
import { useViolet } from '../context'
import { useLoad } from '../lib/useLoad'
import { buildSteps, resumeIndex, stepId } from '../lib/valuesSteps'
import { violetApi } from '../violetApi'
import type { ScoreKey, ValuesArea, ValuesAssessment, ValuesDomain, ValuesGuide, ValuesTipStep } from '../types'

/** Roteador da aba Valores: histórico, assistente (rascunho/refazer) ou resumo da avaliação atual, conforme a rota. */
// Componente principal da aba Valores que roteia entre resumo, assistente e histórico.
export function Values() {
  // Contexto de navegação e estado global da Violet.
  const v = useViolet()
  // Roteiro estático das 12 áreas e perguntas-guia.
  const guide = useLoad(() => violetApi.valuesGuide(), [])
  // Avaliação de valores atual (concluída ou rascunho).
  const current = useLoad(() => violetApi.valuesCurrent(), [v.rev])
  if (guide.state.status === 'loading' || current.state.status === 'loading') return <Page><LoadingState count={4} /></Page>
  if (guide.state.status === 'error' || current.state.status === 'error') return <Page><ErrorState onRetry={() => { guide.retry(); current.retry() }} /></Page>
  const g = guide.state.data
  // Avaliação atual (concluída ou rascunho); null = nunca avaliou.
  const a = current.state.data.assessment
  if (v.route.valuesHistory) return <ValuesHistory guide={g} />
  // Só retoma o rascunho se existir um; avaliação concluída + "refazer" começa uma nova versão (o histórico guarda a anterior).
  if (v.route.valuesEdit) return <Wizard guide={g} initial={a?.status === 'draft' ? a : null} />
  return <ValuesSummary guide={g} assessment={a} />
}

// ── Resumo ──────────────────────────────────────────────────────────────────

// Resumo da avaliação atual: ranking de lacunas, alertas, compromissos e check-in semanal (ou o convite para começar).
function ValuesSummary({ guide, assessment: a }: { guide: ValuesGuide; assessment: ValuesAssessment | null }) {
  const v = useViolet()
  // Mapa chave -> rótulo das 12 áreas, para mostrar nomes em vez de códigos.
  const labels = Object.fromEntries(guide.domains.map((d) => [d.key, d.label]))

  // Abre (ou retoma) um rascunho no servidor e vai para o assistente.
  async function start() {
    try { await violetApi.valuesStart(); v.goto({ view: 'values', valuesEdit: true }) }
    catch { toast('Não consegui começar agora.', { tone: 'error' }) }
  }

  if (!a) {
    return (
      <Page>
        <Hero eyebrow="Avaliação dos Valores" eyebrowIcon="values" title="O que realmente importa para você?"
          meta="Uns 30 minutos, guiados. Dá para parar e continuar depois — tudo salva sozinho."
          actions={<Button variant="primary" icon="values" onClick={() => void start()}>Começar a avaliação</Button>} />
        <div className="vl-twocol">
          {guide.intro.map((i) => <section key={i.title} className="vl-card"><h4 className="vl-card-title">{i.title}</h4><p>{i.body}</p></section>)}
        </div>
        <p className="vl-muted">O resumo vira contexto do Conselho do Dia e da Revisão semanal: a Violet passa a levar em conta o que você mesmo disse que valoriza.</p>
      </Page>
    )
  }

  if (a.status === 'draft') {
    const done = a.areas.filter((x) => x.skipped || x.description).length
    return (
      <Page>
        <Hero compact eyebrow="Avaliação dos Valores" eyebrowIcon="values" title="Avaliação em andamento" meta={`${done} de 12 áreas descritas · começou em ${fmtDate(a.started_at.slice(0, 10))}`}
          actions={<>
            <Button variant="primary" icon="right" onClick={() => v.goto({ view: 'values', valuesEdit: true })}>Continuar</Button>
            <Button variant="ghost" icon="delete" onClick={async () => { if (await confirm({ title: 'Descartar o rascunho?', confirmLabel: 'Descartar', danger: true })) { await violetApi.valuesDiscard(); v.reload() } }}>Descartar</Button>
          </>} />
      </Page>
    )
  }

  const d = a.diagnosis
  return (
    <Page>
      <Hero compact eyebrow="Avaliação dos Valores" eyebrowIcon="values" title="Seu mapa de valores"
        meta={`Concluída em ${a.completed_at ? fmtDate(a.completed_at.slice(0, 10)) : '—'} · ${d.alerts.length ? `${d.alerts.length} área(s) de alerta` : 'nenhuma área de alerta'}`}
        actions={<>
          <Button icon="refresh" onClick={() => void start()}>Refazer</Button>
          <Button variant="ghost" icon="history" onClick={() => v.goto({ view: 'values', valuesHistory: true })}>Histórico</Button>
        </>} />

      <WeeklyCheckin guide={guide} assessment={a} />

      {d.alerts.length > 0 && (
        <section className="vl-card vl-alert">
          <h4 className="vl-card-title"><Icon name="warning" size={14} /> Áreas de alerta</h4>
          <p className="vl-muted">Importam muito, a ação da semana satisfaz pouco e preocupam — é daqui que costuma vir a sensação de estar travado.</p>
          <div className="vl-chips">{d.alerts.map((k) => <span key={k} className="vl-pill vl-pill-warn">{labels[k]}</span>)}</div>
        </section>
      )}

      <SectionHeader title="Importância × satisfação" mono="por área" />
      <Gaps ranked={d.ranked} />

      <SectionHeader title="Suas direções" />
      <div className="vl-narratives">
        {d.ranked.map((r) => {
          const area = a.areas.find((x) => x.domain_key === r.domain_key)
          const text = area?.narrative || area?.description
          return text ? (
            <article key={r.domain_key} className="vl-narrative">
              <h4>{r.label}{r.alert && <Icon name="warning" size={13} label="área de alerta" />}</h4>
              <p>{text}</p>
            </article>
          ) : null
        })}
      </div>

      <SectionHeader title="Ações compromissadas" />
      <Commitments assessment={a} labels={labels} />
    </Page>
  )
}

// Lista das áreas ordenadas pela distância entre importância e satisfação (as maiores lacunas primeiro).
function Gaps({ ranked }: { ranked: ValuesAssessment['diagnosis']['ranked'] }) {
  return (
    <div className="vl-card vl-gaps" role="table" aria-label="Importância e satisfação por área">
      {ranked.map((r) => (
        <div key={r.domain_key} className={`vl-gap${r.alert ? ' vl-alert' : ''}`} role="row">
          <span role="cell">{r.label}</span>
          <span role="cell" className="vl-gapbars">
            <span className="vl-gap-imp" style={{ ['--vl-level' as string]: (r.importance ?? 0) / 10 }} title={`Importância ${r.importance ?? '—'}`} />
            <span className="vl-gap-sat" style={{ ['--vl-level' as string]: (r.satisfaction ?? 0) / 10 }} title={`Satisfação ${r.satisfaction ?? '—'}`} />
          </span>
          <span role="cell" className="ds-mono">{r.importance ?? '—'} / {r.satisfaction ?? '—'}</span>
        </div>
      ))}
      <p className="vl-muted vl-small"><span className="vl-key vl-gap-imp" /> importância <span className="vl-key vl-gap-sat" /> satisfação com a ação</p>
    </div>
  )
}

// Compromissos assumidos na avaliação; cada um pode virar tarefa na Kaguya.
function Commitments({ assessment: a, labels }: { assessment: ValuesAssessment; labels: Record<string, string> }) {
  const v = useViolet()
  const [items, setItems] = useState(a.commitments) // compromissos (cópia local para refletir “virou tarefa” sem recarregar)
  // Cria a tarefa na Kaguya, vincula ao compromisso e marca como “Na Kaguya”.
  async function toTask(i: number) {
    const c = items[i]
    try {
      const t = await kaguyaApi.createTask({ title: c.text, description: `Ação compromissada — ${labels[c.domain_key]} (Avaliação dos Valores)` })
      if (!t.id) throw new Error()
      await violetApi.valuesUpdateCommitment(c.id, { task_id: t.id })
      setItems(items.map((x, j) => (j === i ? { ...x, task_id: t.id as number } : x)))
      toast('Virou tarefa na Kaguya.', { tone: 'success' })
    } catch { toast('Não consegui criar a tarefa.', { tone: 'error' }) }
  }
  if (!items.length) return <EmptyState icon="goal" title="Nenhuma ação compromissada" hint="Ao refazer a avaliação, escolha de 1 a 3 áreas críticas e o que fazer nelas na próxima semana." action={<Button onClick={() => v.goto({ view: 'values', valuesEdit: true })}>Abrir avaliação</Button>} />
  return (
    <div className="vl-actions">
      {items.map((c, i) => (
        <div key={c.id} className="vl-action">
          <div><b>{c.text}</b><small>{labels[c.domain_key]}</small></div>
          {c.task_id ? <span className="vl-pill vl-pill-ok"><Icon name="check" size={12} />Na Kaguya</span> : <Button size="sm" icon="task" onClick={() => void toTask(i)}>Virar tarefa</Button>}
        </div>
      ))}
    </div>
  )
}

// Check-in semanal: só das áreas que o usuário marcou como importantes (nota ≥ 7).
function WeeklyCheckin({ guide, assessment }: { guide: ValuesGuide; assessment: ValuesAssessment }) {
  // Áreas com importância >= 7 que entram no check-in semanal.
  const active = assessment.diagnosis.ranked.filter((r) => (r.importance ?? 0) >= 7)
  // Estado do check-in: formulário aberto, notas por área (ação e satisfação) e envio em andamento.
  const [open, setOpen] = useState(false)
  // Notas de ação e satisfação preenchidas por domínio.
  const [vals, setVals] = useState<Record<string, { action: number | null; satisfaction: number | null }>>({})
  // Indica se o envio do check-in está em andamento.
  const [saving, setSaving] = useState(false)
  if (!active.length) return null
  const labels = Object.fromEntries(guide.domains.map((d) => [d.key, d.label]))
  // Envia ao servidor só as áreas com as duas notas preenchidas.
  async function save() {
    setSaving(true)
    try {
      for (const [k, x] of Object.entries(vals)) if (x.action && x.satisfaction) await violetApi.valuesCheckin(k, x.action, x.satisfaction)
      toast('Check-in da semana salvo.', { tone: 'success' }); setOpen(false)
    } catch { toast('Não consegui salvar o check-in.', { tone: 'error' }) }
    setSaving(false)
  }
  return (
    <section className="vl-card">
      <header className="vl-card-head"><Icon name="weekly-review" size={16} /><h3>Check-in da semana</h3><span className="vl-spacer" />
        {!open && <Button size="sm" onClick={() => setOpen(true)}>Fazer agora</Button>}</header>
      <p className="vl-muted">Ação e satisfação da semana que passou, nas áreas que mais importam. Leva um minuto e mantém o mapa vivo sem refazer tudo.</p>
      {open && (
        <>
          {active.map((r) => (
            <div key={r.domain_key} className="vl-checkin">
              <b>{labels[r.domain_key]}</b>
              <ScorePicker label={`Ação em ${labels[r.domain_key]}`} caption="Ação" value={vals[r.domain_key]?.action ?? null} onChange={(n) => setVals({ ...vals, [r.domain_key]: { action: n, satisfaction: vals[r.domain_key]?.satisfaction ?? null } })} />
              <ScorePicker label={`Satisfação em ${labels[r.domain_key]}`} caption="Satisfação" value={vals[r.domain_key]?.satisfaction ?? null} onChange={(n) => setVals({ ...vals, [r.domain_key]: { action: vals[r.domain_key]?.action ?? null, satisfaction: n } })} />
            </div>
          ))}
          <div className="vl-row vl-row-end"><Button variant="ghost" onClick={() => setOpen(false)}>Depois</Button><Button variant="primary" disabled={saving} onClick={() => void save()}>Salvar check-in</Button></div>
        </>
      )}
    </section>
  )
}

// Seletor de nota de 1 a 10 como grupo de botões de rádio (acessível por teclado e leitor de tela).
function ScorePicker({ value, onChange, label, caption, low, high }: { value: number | null; onChange: (n: number) => void; label: string; caption?: string; low?: string; high?: string }) {
  return (
    <div className="vl-score">
      {caption && <small className="vl-muted">{caption}</small>}
      <div className="vl-intensity vl-score-1to10" role="radiogroup" aria-label={label}>
        {Array.from({ length: 10 }, (_, i) => i + 1).map((n) => (
          <button key={n} type="button" role="radio" aria-checked={value === n} className={value === n ? 'vl-on' : undefined}
            style={{ ['--vl-level' as string]: n / 10 }} onClick={() => onChange(n)}>{n}</button>
        ))}
      </div>
      {/* O que significam as duas pontas da escala. */}
      {low && high && <div className="vl-score-ends"><span>1 = {low}</span><span>10 = {high}</span></div>}
    </div>
  )
}

// ── Wizard ──────────────────────────────────────────────────────────────────

/** Dicas curtas da etapa, com o título dizendo para que servem. */
// Lista de dicas que valem para a etapa inteira (vem do roteiro do servidor).
function Tips({ guide, step, title }: { guide: ValuesGuide; step: ValuesTipStep; title: string }) {
  const tips = guide.tips?.[step] ?? []
  if (!tips.length) return null
  return (
    <section className="vl-wz-tips">
      <h3><Icon name="idea" size={15} /> {title}</h3>
      <ul>{tips.map((t) => <li key={t}>{t}</li>)}</ul>
    </section>
  )
}

/** Ajuda para escrever uma área: exemplos, perguntas e cuidados. No computador, começa aberta se a área ainda está vazia. */
// Recolhida para quem já escreveu (não compete com o texto) e no celular (o botão Próximo fica à vista).
function AreaHelp({ guide, domain: d, empty }: { guide: ValuesGuide; domain: ValuesDomain; empty: boolean }) {
  // Guarda como a área estava ao abrir a tela: assim a ajuda não some no meio da primeira frase.
  const [startOpen] = useState(() => empty && !window.matchMedia?.('(max-width: 639px)').matches)
  return (
    <aside className="vl-wz-help" aria-label={`Ajuda para ${d.label}`}>
      <MoreFields filled={startOpen} label="Ajuda para escrever">
        {d.stem && !!d.examples?.length && (
          <section className="vl-wz-tips">
            <h3><Icon name="edit" size={15} /> Para fechar com uma frase</h3>
            <p className="vl-wz-stem">{d.stem}</p>
            <ul>{d.examples.map((x) => <li key={x}>{x}</li>)}</ul>
          </section>
        )}
        <section className="vl-wz-tips">
          <h3><Icon name="help" size={15} /> Se quiser ir mais fundo</h3>
          <ul>{d.questions.map((q) => <li key={q}>{q}</li>)}</ul>
        </section>
        {(d.neighbor || d.care) && (
          <section className="vl-wz-tips">
            <h3><Icon name="info" size={15} /> Nesta área</h3>
            {d.neighbor && <p>{d.neighbor}</p>}
            {d.care && <p>{d.care}</p>}
          </section>
        )}
        <Tips guide={guide} step="describe" title="Vale para todas" />
      </MoreFields>
    </aside>
  )
}

/** Assistente de uma pergunta por tela (bom no celular): salva cada resposta sozinho e retoma de onde parou. */
// Fluxo passo a passo para preencher ou refazer a avaliação de valores.
function Wizard({ guide, initial }: { guide: ValuesGuide; initial: ValuesAssessment | null }) {
  // Contexto da Violet para navegação e recarga.
  const v = useViolet()
  // Avaliação em andamento (null enquanto cria o rascunho no servidor).
  const [a, setA] = useState<ValuesAssessment | null>(initial) // avaliação em andamento (null = ainda criando)
  // Índice do passo atual no assistente.
  const [stepIdx, setStepIdx] = useState(0) // índice do passo atual do assistente
  // Um temporizador de salvamento por área: digitar de novo cancela o anterior (debounce), então não há uma chamada por tecla.
  const pending = useRef<Record<string, number>>({})

  // Sem rascunho (link direto): começa um.
  useEffect(() => {
    if (a) return
    violetApi.valuesStart().then((r) => setA(r.assessment)).catch(() => toast('Não consegui abrir a avaliação.', { tone: 'error' }))
  }, [a])

  // Áreas puladas não ganham tela de notas (pular é permitido, sem culpa).
  const steps = useMemo(() => (a ? buildSteps(guide, a.areas) : []), [a, guide])

  // Retoma de onde parou. O passo fica guardado neste navegador; em outro aparelho, vai para a primeira tela incompleta.
  const storeKey = a ? `violet:values:at:${a.id}` : ''
  useEffect(() => {
    if (!a) return
    let saved: string | null = null
    try { saved = localStorage.getItem(storeKey) } catch { /* sem storage */ }
    setStepIdx(resumeIndex(buildSteps(guide, a.areas), a.areas, guide.scores.map((s) => s.key), saved))
    // Só ao abrir a avaliação: preencher uma área não pode mudar a tela sozinha.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [storeKey])

  if (!a || !steps.length) return <Page><LoadingState count={3} /></Page>
  const step = steps[Math.min(stepIdx, steps.length - 1)]
  // Atalhos para achar o domínio do roteiro e a área da avaliação pela chave.
  const domain = (key: string) => guide.domains.find((d) => d.key === key)!
  // Busca o registro da área na avaliação atual pela chave do domínio.
  const area = (key: string) => a.areas.find((x) => x.domain_key === key)!

  /** Atualiza local na hora e salva no servidor com um respiro (texto) ou já (notas, pular). */
  // Atualiza a área localmente e agenda o salvamento com debounce no servidor.
  const patch = (key: string, body: Partial<ValuesArea> & Partial<Record<ScoreKey, number | null>>, delay = 600) => {
    setA((cur) => cur && { ...cur, areas: cur.areas.map((x) => (x.domain_key === key ? { ...x, ...body } : x)) })
    window.clearTimeout(pending.current[key])
    pending.current[key] = window.setTimeout(() => {
      violetApi.valuesArea(a.id, key, body as never).then((r) => setA((cur) => cur && {
        ...cur, diagnosis: r.diagnosis, areas: cur.areas.map((x) => (x.domain_key === key ? { ...x, hints: r.area.hints } : x)),
      })).catch(() => toast('Não consegui salvar — confira a conexão.', { tone: 'error' }))
    }, delay)
  }

  // Vai para um passo (sem sair dos limites), guarda a posição e volta ao topo: cada passo é uma tela nova.
  const goStep = (i: number) => {
    const to = Math.max(0, Math.min(i, steps.length - 1))
    setStepIdx(to)
    try { localStorage.setItem(storeKey, stepId(steps[to])) } catch { /* sem storage */ }
    window.scrollTo?.({ top: 0 })
  }
  // Avança e volta um passo.
  const next = () => goStep(stepIdx + 1)
  const back = () => goStep(stepIdx - 1)
  const phase = step.t === 'intro' ? 'Antes de começar' : step.t === 'describe' ? 'Fase I · As 12 áreas' : step.t === 'score' ? 'Fase II · As notas' : step.t === 'diagnosis' ? 'Diagnóstico' : 'Fase III · Consolidação'

  // Conclui a avaliação: limpa o passo lembrado e volta à tela de Valores.
  async function finish() {
    try {
      await violetApi.valuesComplete(a!.id)
      try { localStorage.removeItem(storeKey) } catch { /* sem storage */ }
      toast('Avaliação concluída — a Violet já usa isso nos conselhos.', { tone: 'success' })
      v.reload(); v.goto('values')
    } catch { toast('Não consegui concluir.', { tone: 'error' }) }
  }

  let body: ReactElement
  if (step.t === 'intro') {
    const it = guide.intro[step.i]
    body = <div className="vl-wz-intro"><h2>{it.title}</h2><p>{it.body}</p></div>
  } else if (step.t === 'describe') {
    const d = domain(step.key), ar = area(step.key)
    body = (
      <div className="vl-wz vl-wz-split" key={step.key}>
        <div className="vl-wz-main">
          <h2>{d.label}</h2>
          <p>{d.about}</p>
          {d.not_about && <p className="vl-muted">{d.not_about}</p>}
          {ar.skipped ? (
            <div className="vl-card"><p>Você pulou esta área.</p><Button onClick={() => patch(step.key, { skipped: false }, 0)}>Descrever mesmo assim</Button></div>
          ) : (
            <>
              {d.start && <p className="vl-wz-start">{d.start}</p>}
              <Field label="O você ideal nesta área">
                {(c) => (<Textarea {...c} rows={8} value={ar.description ?? ''} onChange={(e) => patch(step.key, { description: e.target.value })}
                  placeholder={d.stem ?? 'Escreva como se ninguém fosse ler, pensando no mundo ideal.'} />)}
              </Field>
              {ar.hints.map((h) => <p key={h} className="vl-hint"><Icon name="info" size={13} /> {h}</p>)}
            </>
          )}
        </div>
        {!ar.skipped && <AreaHelp guide={guide} domain={d} empty={!ar.description} />}
      </div>
    )
  } else if (step.t === 'score') {
    const d = domain(step.key), ar = area(step.key)
    body = (
      <div className="vl-wz vl-wz-split" key={step.key}>
        <div className="vl-wz-main vl-wz-scores">
          <h2>{d.label}</h2>
          {guide.scores.map((s) => (
            <Field key={s.key} label={s.label}>
              {() => (<ScorePicker label={`${s.label} em ${d.label}`} caption={s.key === 'action' && d.action_hint ? `${s.help} ${d.action_hint}` : s.help} low={s.low} high={s.high} value={ar[s.key] ?? null} onChange={(n) => patch(step.key, { [s.key]: n }, 0)} />)}
            </Field>
          ))}
        </div>
        <aside className="vl-wz-help" aria-label="Ajuda para as notas">
          <Tips guide={guide} step="score" title="Para dar as notas" />
          {ar.description && <section className="vl-wz-tips"><h3><Icon name="edit" size={15} /> O que você escreveu</h3><p className="vl-wz-own">{ar.description}</p></section>}
        </aside>
      </div>
    )
  } else if (step.t === 'diagnosis') {
    body = (
      <div className="vl-wz">
        <h2>O ponto cego</h2>
        <Tips guide={guide} step="diagnosis" title="Como ler" />
        <p>Procure as áreas com <b>importância alta</b> (8 a 10) e <b>satisfação com a ação baixa</b> (1 a 4), ainda mais quando a preocupação é alta. Essa distância costuma ser a fonte da frustração ou da sensação de estagnação.</p>
        {a.diagnosis.alerts.length
          ? <div className="vl-chips">{a.diagnosis.alerts.map((k) => <span key={k} className="vl-pill vl-pill-warn">{domain(k).label}</span>)}</div>
          : <p className="vl-muted">Nenhuma área bateu os três critérios ao mesmo tempo — olhe as de maior distância abaixo.</p>}
        <Gaps ranked={a.diagnosis.ranked} />
      </div>
    )
  } else if (step.t === 'narrative') {
    body = (
      <div className="vl-wz">
        <h2>Uma frase de direção por área</h2>
        <p className="vl-muted">A narrativa que vai orientar sua conduta. Curta, no presente, como um jeito de ser (não uma meta).</p>
        <Tips guide={guide} step="narrative" title="Para escrever as frases" />
        {a.areas.filter((x) => !x.skipped).map((x) => (
          <div key={x.domain_key} className="vl-wz-phrase">
            <Field label={domain(x.domain_key).label}>
              {(c) => (<Input {...c} value={x.narrative ?? ''} onChange={(e) => patch(x.domain_key, { narrative: e.target.value })}
                placeholder="Ser alguém que…" />)}
            </Field>
            {x.description && <MoreFields label="Ver o que você escreveu"><p className="vl-wz-own">{x.description}</p></MoreFields>}
          </div>
        ))}
      </div>
    )
  } else if (step.t === 'commit') {
    body = <CommitStep guide={guide} assessment={a} onChange={(c) => setA({ ...a, commitments: c })} />
  } else {
    body = (
      <div className="vl-wz">
        <h2>Pronto</h2>
        <p>Seu mapa fica salvo e passa a fazer parte do contexto da Violet: os conselhos e a revisão semanal vão levar em conta o que você disse que valoriza. As ações aparecem na tela de Valores, e cada uma pode virar tarefa na Kaguya.</p>
        <Button variant="primary" icon="check" onClick={() => void finish()}>Concluir a avaliação</Button>
      </div>
    )
  }

  return (
    <Page className="vl-wz-page">
      <div className="vl-wz-top">
        <button type="button" className="ds-back-l" onClick={() => v.goto('values')}><Icon name="left" size={16} /> Valores</button>
        <span className="vl-muted ds-mono">{phase} · {stepIdx + 1}/{steps.length}</span>
      </div>
      <ProgressBar value={((stepIdx + 1) / steps.length) * 100} label="Progresso da avaliação" />
      {body}
      <div className="vl-wz-nav">
        <Button variant="ghost" icon="left" disabled={stepIdx === 0} onClick={back}>Voltar</Button>
        <span className="vl-spacer" />
        {step.t === 'describe' && !area(step.key).skipped && (
          <Button variant="ghost" onClick={() => { patch(step.key, { skipped: true }, 0); next() }}>Pular esta área</Button>
        )}
        {step.t !== 'done' && <Button variant="primary" iconRight="right" onClick={next}>{step.t === 'intro' ? 'Entendi' : 'Próximo'}</Button>}
      </div>
    </Page>
  )
}

/** Passo final: escolher até 3 áreas críticas e escrever ações concretas (viram compromissos acompanhados no check-in semanal). */
// Passo de compromissos do assistente: adicionar/remover até concluir; `onChange` devolve a lista atualizada ao assistente.
function CommitStep({ guide, assessment: a, onChange }: { guide: ValuesGuide; assessment: ValuesAssessment; onChange: (c: ValuesAssessment['commitments']) => void }) {
  const ranked = a.diagnosis.ranked
  // Sugestão inicial: as áreas de alerta do diagnóstico; sem alerta, as 2 com maior distância entre importância e ação.
  const [chosen, setChosen] = useState<string[]>(() => (a.diagnosis.alerts.length ? a.diagnosis.alerts : ranked.slice(0, 2).map((r) => r.domain_key)).slice(0, 3))
  // Textos digitados por área, ainda não adicionados.
  const [drafts, setDrafts] = useState<Record<string, string>>({})
  // Nome legível da área (cai na própria chave se não achar).
  const label = (k: string) => guide.domains.find((d) => d.key === k)?.label ?? k
  // Exemplo de ação pequena da área, com a versão do dia difícil.
  const example = (k: string) => guide.domains.find((d) => d.key === k)?.small_action
  // Salva a ação digitada da área e a junta aos compromissos.
  async function add(k: string) {
    const text = (drafts[k] ?? '').trim()
    if (!text) return
    try {
      const r = await violetApi.valuesAddCommitment(a.id, k, text)
      onChange([...a.commitments, r.commitment]); setDrafts({ ...drafts, [k]: '' })
    } catch { toast('Não consegui salvar a ação.', { tone: 'error' }) }
  }
  // Apaga o compromisso (mesmo se o servidor falhar, tira da lista local).
  async function remove(id: number) {
    await violetApi.valuesDeleteCommitment(id).catch(() => {})
    onChange(a.commitments.filter((c) => c.id !== id))
  }
  return (
    <div className="vl-wz">
      <h2>Ações compromissadas</h2>
      <p className="vl-muted">Escolha de 1 a 3 áreas críticas. Para cada uma: {guide.key_question.charAt(0).toLowerCase() + guide.key_question.slice(1)}</p>
      <Tips guide={guide} step="commit" title="Para escolher" />
      <div className="vl-chips">
        {ranked.map((r) => (
          <Chip key={r.domain_key} on={chosen.includes(r.domain_key)} disabled={!chosen.includes(r.domain_key) && chosen.length >= 3}
            onClick={() => setChosen(chosen.includes(r.domain_key) ? chosen.filter((x) => x !== r.domain_key) : [...chosen, r.domain_key])}>
            {r.label}{r.alert ? ' · alerta' : ''}
          </Chip>
        ))}
      </div>
      {chosen.map((k) => (
        <section key={k} className="vl-card">
          <h4 className="vl-card-title">{label(k)}</h4>
          {a.commitments.filter((c) => c.domain_key === k).map((c) => (
            <div key={c.id} className="vl-row"><Icon name="check" size={14} /><span>{c.text}</span><span className="vl-spacer" />
              <Button size="sm" variant="ghost" icon="delete" aria-label={`Remover ${c.text}`} onClick={() => void remove(c.id)} /></div>
          ))}
          <div className="vl-row">
            <Input aria-label={`Ação para ${label(k)}`} placeholder="Algo concreto para a próxima semana…" value={drafts[k] ?? ''}
              onChange={(e) => setDrafts({ ...drafts, [k]: e.target.value })} onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); void add(k) } }} />
            <Button icon="add" disabled={!(drafts[k] ?? '').trim()} onClick={() => void add(k)}>Adicionar</Button>
          </div>
          {example(k) && <p className="vl-muted vl-small">Exemplo: {example(k)}</p>}
        </section>
      ))}
    </div>
  )
}

/** Histórico: as versões da avaliação e a evolução das notas por área ao longo do tempo. */
// Tela de histórico de avaliações concluídas e evolução da satisfação por área.
function ValuesHistory({ guide }: { guide: ValuesGuide }) {
  // Contexto da Violet.
  const v = useViolet()
  // Carrega as versões anteriores e a série de evolução por área.
  const { state, retry } = useLoad(() => violetApi.valuesHistory(), [v.rev])
  if (state.status === 'loading') return <Page><LoadingState count={3} /></Page>
  if (state.status === 'error') return <Page><ErrorState onRetry={retry} /></Page>
  const { versions, evolution } = state.data
  return (
    <Page>
      <button type="button" className="ds-back-l" onClick={() => v.goto('values')}><Icon name="left" size={16} /> Valores</button>
      <SectionHeader title="Evolução por área" mono={`${versions.length} avaliação(ões)`} />
      {versions.length < 2 && <p className="vl-muted">Com duas avaliações concluídas, a evolução de cada área aparece aqui.</p>}
      <div className="vl-card">
        {guide.domains.filter((d) => evolution[d.key]?.length).map((d) => (
          <div key={d.key} className="vl-rankrow">
            <span>{d.label}</span>
            <span className="ds-mono">{evolution[d.key].map((p) => `${p.satisfaction ?? '—'}`).join(' → ')}</span>
            <span className="vl-muted vl-small">satisfação</span>
          </div>
        ))}
      </div>
      <SectionHeader title="Versões" />
      {versions.map((x) => (
        <div key={x.id} className="vl-card"><b>{x.completed_at ? fmtDate(x.completed_at.slice(0, 10)) : '—'}</b>
          <p className="vl-muted">{x.diagnosis.alerts.length ? `Alertas: ${x.diagnosis.alerts.map((k) => guide.domains.find((d) => d.key === k)?.label).join(', ')}` : 'Sem áreas de alerta'}</p></div>
      ))}
    </Page>
  )
}
