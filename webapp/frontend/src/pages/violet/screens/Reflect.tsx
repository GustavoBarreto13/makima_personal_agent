// Refletir — um stream de seções para uns 5 minutos por dia (modelo do Journalistic, spec 076):
// revisão da semana · pergunta do dia (responder vira uma nota de hoje) · gema e ideia do dia · foco (metas da
// Kaguya) · ontem · esta semana · fixados (30 dias) · um ano atrás · memory lane (com o dado).
// As escolhas "aleatórias" mudam a cada dia e não mudam ao recarregar; o dado sorteia de novo. A engrenagem
// liga/desliga seções e fixa tags e pessoas. A revisão semanal (domingo à noite) também abre aqui, inteira.

import { useMemo, useState } from 'react'
import {
  Button, EmptyState, ErrorState, Hero, Icon, IconButton, LoadingState, Page, ProgressBar, SectionHeader, Select, Sheet, Textarea, Toggle, toast,
} from '../../../design'
import { fmtDate, fmtDateLong, fmtRange, fmtRelative, pluralize } from '../../../design/core/format'
import { kaguyaApi } from '../../kaguya/api'
import { Essay } from '../components/Essay'
import { RichText } from '../components/RichText'
import { REFLECT_SECTIONS, useViolet, type ReflectSection } from '../context'
import { fontClass, kindMeta } from '../lib/kinds'
import { AGENT_META, refIcon } from '../lib/refs'
import { useLoad } from '../lib/useLoad'
import { violetApi } from '../violetApi'
import type { DayEntry, MentionCount, ReflectPayload, WeeklyReview } from '../types'

/** Aba Refletir: escolhe entre o fluxo de releitura, a lista de revisões semanais ou uma revisão específica (pela rota). */
// Roteador interno da aba Refletir entre fluxo diário, lista e revisão semanal.
export function Reflect() {
  const v = useViolet()
  if (v.route.week) return <WeeklyReviewView week={v.route.week} />
  if (v.route.weeks) return <WeeklyReviewList />
  return <ReflectStream />
}

/** Fluxo "Refletir" (modelo do Journalistic): pergunta do dia, pérolas, ideias, memória e resumo da semana. */
// Fluxo principal de releitura diária com seções configuráveis.
function ReflectStream() {
  const v = useViolet()
  // Contadores de "sortear de novo" por seção; mudar o número refaz só aquela busca.
  const [reroll, setReroll] = useState({ prompt: 0, gem: 0, idea: 0, memory: 0 })
  const { state, retry } = useLoad(() => violetApi.reflect(v.today, v.prefs.pins, reroll), [v.today, v.prefs.pins.join(','), reroll, v.rev])
  // Controla a abertura da folha de configurações de seções e fixados.
  const [settings, setSettings] = useState(false)  // abre a folha de seções (liga/desliga e fixa tags/pessoas)
  // Texto digitado como resposta à pergunta do dia.
  const [answer, setAnswer] = useState('')          // texto digitado na resposta da pergunta do dia
  // Indica se a resposta está sendo salva no diário de hoje.
  const [answering, setAnswering] = useState(false)
  // Seções ocultas nas configurações não são desenhadas.
  const show = (s: ReflectSection) => !v.prefs.hiddenSections.includes(s)
  // Sorteia de novo só a seção pedida: somar 1 muda a chave da busca e o servidor devolve outra escolha.
  const bump = (k: keyof typeof reroll) => setReroll((r) => ({ ...r, [k]: r[k] + 1 }))

  if (state.status === 'loading') return <Page><LoadingState variant="card" count={4} label="Separando o que reler…" /></Page>
  if (state.status === 'error') return <Page><ErrorState onRetry={retry} /></Page>
  // r: tudo que o servidor montou para hoje (pergunta, gema, ideia, foco, ontem, semana, fixados, ano atrás, memory lane).
  const r = state.data

  // A resposta vira um momento de hoje ("pergunta" — resposta), colocado depois do último (posição +1000, espaçada
  // para caber inserções no meio sem renumerar tudo). Cria a página do dia se ainda não existir.
  async function saveAnswer() {
    const text = answer.trim()
    if (!text) return
    setAnswering(true)
    try {
      const page = await violetApi.ensurePage(v.today)
      const last = page.bullets.reduce((m, b) => Math.max(m, b.position), 0)
      await violetApi.upsertBullet({ page_id: page.page.id as number, position: last + 1000, content: `“${r.prompt.text}” — ${text}`, kind: 'note' })
      setAnswer('')
      v.reload()
      toast('Resposta guardada no dia de hoje.', { tone: 'success' })
    } catch { toast('Não consegui guardar a resposta.', { tone: 'error' }) }
    setAnswering(false)
  }

  // A revisão semanal só aparece no topo até 2 dias depois do fim da semana (depois disso fica só em "Revisões semanais").
  const weekly = r.weekly_review
  const showWeekly = show('weekly') && weekly && (Date.parse(`${v.today}T12:00:00`) - Date.parse(`${weekly.week_end}T12:00:00`)) / 86400000 <= 2

  return (
    <Page>
      <Hero
        compact
        eyebrow="Refletir"
        eyebrowIcon="insight"
        title="Uns minutos para olhar para trás"
        meta={r.stats.days_written ? `${pluralize(r.stats.days_written, 'dia escrito', 'dias escritos')} desde ${r.stats.first_date ? fmtDate(r.stats.first_date) : '—'}` : 'Comece escrevendo — o Refletir cresce com o diário.'}
        actions={<Button variant="ghost" icon="prefs" onClick={() => setSettings(true)}>Seções</Button>}
      />

      {/* Revisão semanal em destaque no topo (só até 2 dias depois do fim da semana). */}
      {showWeekly && weekly && (
        <section className={`vl-card vl-weekly vl-tone-${weekly.tone ?? 'guia'}`}>
          <header className="vl-card-head"><Icon name="weekly-review" size={16} /><h3>Revisão da semana</h3><span className="vl-muted ds-mono">{fmtRange(weekly.week_start, weekly.week_end)}</span>{weekly.tone === 'tapa_na_cara' && <span className="vl-pill vl-pill-warn">semana pesada</span>}</header>
          {weekly.verdict && <p className="vl-verdict">{weekly.verdict}</p>}
          <div className="vl-row"><Button variant="primary" icon="journal" onClick={() => v.goto({ view: 'reflect', week: weekly.week_start })}>Ler a revisão</Button></div>
        </section>
      )}

      {/* Pergunta do dia: a resposta vira um momento no diário de hoje. */}
      {show('prompt') && (
        <section className="vl-card vl-prompt">
          <header className="vl-card-head"><Icon name="quote" size={16} /><h3>Pergunta do dia</h3><span className="vl-spacer" />
            <IconButton icon="refresh" label="Outra pergunta" size={16} onClick={() => bump('prompt')} /></header>
          <p className="vl-prompt-q">{r.prompt.text}</p>
          <Textarea rows={2} value={answer} onChange={(e) => setAnswer(e.target.value)} placeholder="Responder… (vira uma nota de hoje)" aria-label="Resposta" />
          <div className="vl-row vl-row-end"><Button disabled={!answer.trim() || answering} icon="check" onClick={() => void saveAnswer()}>Guardar resposta</Button></div>
        </section>
      )}

      {/* Gema e ideia do dia lado a lado: trechos antigos sorteados (marcados como Sabedoria / Ideia). */}
      {(show('gem') || show('idea')) && (
        <div className="vl-twocol">
          {show('gem') && <Pick title="Gema do dia" icon="wisdom" item={r.gem} empty="Marque um momento como Sabedoria e ele pode aparecer aqui." onRoll={() => bump('gem')} />}
          {show('idea') && <Pick title="Ideia do dia" icon="idea" item={r.idea} empty="Ideias que você registrar voltam aqui de vez em quando." onRoll={() => bump('idea')} />}
        </div>
      )}

      {/* Foco: metas da Kaguya, com progresso e prazo; o clique abre a meta no app da Kaguya. */}
      {show('focus') && r.focus.length > 0 && (
        <section className="vl-card">
          <header className="vl-card-head"><Icon name="goal" size={16} /><h3>Foco</h3><span className="vl-muted">metas da Kaguya</span></header>
          {r.focus.map((g) => (
            <button key={g.id} type="button" className="vl-goal" onClick={() => v.openLink(g.deep_link)}>
              <span className="vl-goal-top"><b>{g.title}</b><span className="vl-muted ds-mono">{g.is_overdue ? 'atrasada' : g.days_remaining != null ? `${g.days_remaining} dias` : ''}</span></span>
              <ProgressBar value={g.progress_pct ?? 0} label={`${g.progress_pct ?? 0}% de ${g.title}`} />
              {g.why && <small className="vl-muted">{g.why}</small>}
            </button>
          ))}
        </section>
      )}

      {/* Ontem: prévia do que foi escrito ou convite para escrever. */}
      {show('yesterday') && (
        <section className="vl-card">
          <header className="vl-card-head"><Icon name="days" size={16} /><h3>Ontem</h3><span className="vl-muted ds-mono">{fmtDate(r.yesterday.date)}</span></header>
          {r.yesterday.entry ? <DayPreview entry={r.yesterday.entry} /> : (
            <div className="vl-row"><p className="vl-muted">Você não escreveu ontem.</p><Button icon="edit" onClick={() => v.goto({ view: 'write', date: r.yesterday.date })}>Escrever sobre ontem</Button></div>
          )}
        </section>
      )}

      {show('week') && r.week && <WeekCard week={r.week} />}

      {/* Fixados: frequência de tags/pessoas escolhidas nos últimos 30 dias (uma barrinha por dia). */}
      {show('pins') && (
        <section className="vl-card">
          <header className="vl-card-head"><Icon name="pin" size={16} /><h3>Fixados · 30 dias</h3><span className="vl-spacer" /><Button size="sm" variant="ghost" icon="add" onClick={() => setSettings(true)}>Fixar</Button></header>
          {r.pins.length === 0 && <p className="vl-muted">Fixe uma tag (#treino) ou uma pessoa para ver a frequência dela no último mês.</p>}
          {r.pins.map((p) => (
            <div key={p.pin} className="vl-pin">
              <button type="button" className="vl-linklike" onClick={() => v.goto(p.kind === 'tag' ? { view: 'tags', tag: p.value } : { view: 'people', person: p.value })}>
                {p.kind === 'tag' ? `#${p.label}` : `@${p.label}`}
              </button>
              <span className="vl-pinstrip" role="img" aria-label={`${p.total} vezes em 30 dias`}>
                {p.days.map((d) => <span key={d.date} className={d.count ? 'vl-on' : undefined} title={`${fmtDate(d.date)}: ${d.count}`} />)}
              </span>
              <span className="ds-mono vl-muted">{p.total}</span>
            </div>
          ))}
        </section>
      )}

      {/* Um ano atrás: o mesmo dia de 12 meses antes, se houver texto. */}
      {show('yearAgo') && r.year_ago && (
        <section className="vl-card">
          <header className="vl-card-head"><Icon name="history" size={16} /><h3>Um ano atrás</h3><span className="vl-muted ds-mono">{fmtDateLong(r.year_ago.date)}</span></header>
          {r.year_ago.entry ? <DayPreview entry={r.year_ago.entry} /> : <p className="vl-muted">Nesse dia, há um ano, você não escreveu.</p>}
        </section>
      )}

      {/* Memory lane: um dia qualquer do passado, sorteado (o dado sorteia outro). */}
      {show('memory') && (
        <section className="vl-card">
          <header className="vl-card-head"><Icon name="dice" size={16} /><h3>Memory lane</h3><span className="vl-spacer" />
            {r.memory_lane && <IconButton icon="dice" label="Sortear outro dia" size={16} onClick={() => bump('memory')} />}</header>
          {r.memory_lane?.entry ? (
            <><p className="vl-muted ds-mono">{fmtDateLong(r.memory_lane.date)} · há {pluralize(r.memory_lane.days_ago, 'dia', 'dias')}</p><DayPreview entry={r.memory_lane.entry} /></>
          ) : <p className="vl-muted">Com 10 dias escritos, a Violet começa a trazer lembranças daqui.</p>}
        </section>
      )}

      <div className="vl-row vl-row-center"><Button variant="ghost" icon="weekly-review" onClick={() => v.goto({ view: 'reflect', weeks: true })}>Revisões semanais</Button></div>

      {settings && <ReflectSettings onClose={() => setSettings(false)} />}
    </Page>
  )
}

/** Cartão que sorteia um trecho antigo do diário (sabedoria ou ideia) com botão para sortear outro. */
// Cartão de destaque sorteado (gema ou ideia do dia) com botão de novo sorteio.
function Pick({ title, icon, item, empty, onRoll }: { title: string; icon: 'wisdom' | 'idea'; item: { id: number; content: string; date: string; font: DayEntry['font'] } | null; empty: string; onRoll: () => void }) {
  const v = useViolet()
  return (
    <section className="vl-card vl-pick">
      <header className="vl-card-head"><Icon name={icon} size={16} /><h3>{title}</h3><span className="vl-spacer" />
        {item && <IconButton icon="refresh" label={`Outra ${title.toLowerCase()}`} size={16} onClick={onRoll} />}</header>
      {item ? (
        <>
          <blockquote className={`vl-pick-text ${fontClass(item.font)}`}><RichText text={item.content} /></blockquote>
          <button type="button" className="vl-linklike vl-small" onClick={() => v.goto({ view: 'write', date: item.date })}>{fmtDateLong(item.date)}</button>
        </>
      ) : <p className="vl-muted">{empty}</p>}
    </section>
  )
}

/** Prévia de um dia do diário, na fonte escolhida para aquele dia. */
// Exibe resumo de momentos, sonho e emoções de uma entrada diária.
export function DayPreview({ entry }: { entry: DayEntry }) {
  const v = useViolet()
  return (
    <div className={`vl-daypreview ${fontClass(entry.font)}`}>
      {entry.dream && <p className="vl-daypreview-dream"><Icon name="dream" size={13} /> {entry.dream}</p>}
      <ul>
        {entry.bullets.map((b) => (
          <li key={b.id} data-kind={b.kind}><Icon name={b.favorite ? 'heart' : kindMeta(b.kind).icon} size={12} /><span><RichText text={b.content} /></span></li>
        ))}
      </ul>
      <div className="vl-row vl-small">
        {entry.emotions.map((e, i) => <span key={i} className="vl-pill">{e.name} {e.intensity}</span>)}
        {entry.bullet_count > entry.bullets.length && <span className="vl-muted">+{entry.bullet_count - entry.bullets.length} momentos</span>}
        <span className="vl-spacer" />
        <button type="button" className="vl-linklike" onClick={() => v.goto({ view: 'write', date: entry.date })}>Abrir o dia</button>
      </div>
    </div>
  )
}

/** Resumo da semana: destaques, sabedorias, ideias e gratidões agrupados. */
// Cartão que agrupa destaques, favoritos, sabedoria, ideias e menções da semana.
function WeekCard({ week }: { week: NonNullable<ReflectPayload['week']> }) {
  const v = useViolet()
  // Monta um bloco (ex.: "Destaques") com até 5 linhas clicáveis; devolve false (nada na tela) se não houver itens.
  const list = (title: string, items: { id: number; content: string; date: string }[], icon: 'highlight' | 'wisdom' | 'idea' | 'heart') => items.length > 0 && (
    <div className="vl-weekgroup">
      <h4><Icon name={icon} size={13} />{title}</h4>
      {items.slice(0, 5).map((b) => (
        <button key={b.id} type="button" className="vl-weekline" onClick={() => v.goto({ view: 'write', date: b.date })}>
          <span className="ds-mono vl-muted">{fmtRelative(b.date, v.today)}</span><span><RichText text={b.content} interactive={false} /></span>
        </button>
      ))}
    </div>
  )
  // Semana sem nenhuma marcação: mostra a mensagem de "nada ainda" em vez de blocos vazios.
  const empty = !week.highlights.length && !week.wisdom.length && !week.ideas.length && !week.favorites.length && !week.new_people.length && !week.new_tags.length && !week.refs.length
  return (
    <section className="vl-card">
      <header className="vl-card-head"><Icon name="weekly-review" size={16} /><h3>Esta semana</h3><span className="vl-muted ds-mono">{fmtRange(week.since, week.until)}</span></header>
      {empty && <p className="vl-muted">Nada marcado nesta semana ainda — destaques, ideias e sabedoria aparecem aqui.</p>}
      {list('Destaques', week.highlights, 'highlight')}
      {list('Favoritos', week.favorites, 'heart')}
      {list('Sabedoria', week.wisdom, 'wisdom')}
      {list('Ideias', week.ideas, 'idea')}
      {(week.new_people.length > 0 || week.new_tags.length > 0) && (
        <div className="vl-weekgroup">
          <h4><Icon name="sparkles" size={13} />Novos no diário</h4>
          <div className="vl-row vl-wrap">
            {week.new_people.map((p) => <button key={p.person_id ?? p.value} type="button" className="vl-chip vl-chip-person" onClick={() => v.goto({ view: 'people', person: p.person_id ?? `nome:${p.value}` })}>@{p.value}</button>)}
            {week.new_tags.map((t) => <button key={t.value} type="button" className="vl-chip vl-chip-tag" onClick={() => v.goto({ view: 'tags', tag: t.value })}>#{t.value}</button>)}
          </div>
        </div>
      )}
      {week.refs.length > 0 && (
        <div className="vl-weekgroup">
          <h4><Icon name="link" size={13} />O que entrou no diário</h4>
          <div className="vl-row vl-wrap">
            {week.refs.map((x) => (
              <button key={`${x.agent}:${x.entity_type}:${x.entity_id}`} type="button" className="vl-chip vl-chip-ref" data-agent={x.agent}
                onClick={() => v.goto({ view: 'collection', ref: { agent: x.agent, entityType: x.entity_type, entityId: x.entity_id } })}>
                <Icon name={refIcon(x.agent, x.entity_type)} size={12} />{x.label}<small>{AGENT_META[x.agent]?.label}</small>
              </button>
            ))}
          </div>
        </div>
      )}
    </section>
  )
}

/** Configurações do Refletir: seções visíveis e etiquetas/pessoas fixadas (pins) para sempre reaparecerem. */
// Folha de preferências para ativar/ocultar seções e gerenciar fixados do Refletir.
function ReflectSettings({ onClose }: { onClose: () => void }) {
  const v = useViolet()
  // Lista de tags mencionadas no diário disponíveis para fixar.
  const tags = useLoad(() => violetApi.mentions('tag'), [])
  // Lista de pessoas mencionadas no diário disponíveis para fixar.
  const people = useLoad(() => violetApi.mentions('person'), [])
  // Valor selecionado no seletor de nova tag ou pessoa para fixar.
  const [pick, setPick] = useState('')  // opção escolhida no seletor de fixar ("tag:treino" ou "person:<id>")
  // Opções de fixar: etiquetas e pessoas ainda não fixadas (até 30 de cada para a lista não crescer demais).
  const options = useMemo(() => {
    const t = tags.state.status === 'ok' ? tags.state.data : []
    const p = people.state.status === 'ok' ? people.state.data.filter((x: MentionCount) => x.person_id) : []
    return [...t.slice(0, 30).map((x) => ({ value: `tag:${x.value}`, label: `#${x.value}` })), ...p.slice(0, 30).map((x) => ({ value: `person:${x.person_id}`, label: `@${x.value}` }))]
      .filter((o) => !v.prefs.pins.includes(o.value))
  }, [tags.state, people.state, v.prefs.pins])
  // Converte o pin salvo ("tag:x" / "person:id") em rótulo legível (#x / @Nome).
  const label = (pin: string) => {
    const [k, val] = [pin.slice(0, pin.indexOf(':')), pin.slice(pin.indexOf(':') + 1)]
    if (k === 'tag') return `#${val}`
    const p = people.state.status === 'ok' ? people.state.data.find((x) => x.person_id === val) : null
    return `@${p?.value ?? 'pessoa'}`
  }
  return (
    <Sheet title="Seções do Refletir" onClose={onClose}>
      {REFLECT_SECTIONS.map((s) => (
        <div key={s.id} className="vl-row vl-settingrow">
          <span>{s.label}</span><span className="vl-spacer" />
          <Toggle label={s.label} checked={!v.prefs.hiddenSections.includes(s.id)}
            onChange={(on) => v.setPrefs({ hiddenSections: on ? v.prefs.hiddenSections.filter((x) => x !== s.id) : [...v.prefs.hiddenSections, s.id] })} />
        </div>
      ))}
      <h4 className="vl-card-title">Fixados</h4>
      {v.prefs.pins.map((p) => (
        <div key={p} className="vl-row vl-settingrow"><span>{label(p)}</span><span className="vl-spacer" />
          <IconButton icon="close" label={`Desafixar ${label(p)}`} size={16} onClick={() => v.setPrefs({ pins: v.prefs.pins.filter((x) => x !== p) })} /></div>
      ))}
      <div className="vl-row">
        <Select aria-label="Tag ou pessoa para fixar" value={pick} onChange={(e) => setPick(e.target.value)}>
          <option value="">Escolher tag ou pessoa…</option>
          {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
        </Select>
        <Button icon="pin" disabled={!pick || v.prefs.pins.length >= 6} onClick={() => { v.setPrefs({ pins: [...v.prefs.pins, pick] }); setPick('') }}>Fixar</Button>
      </div>
    </Sheet>
  )
}

// ── Revisão semanal ─────────────────────────────────────────────────────────

/** Uma revisão semanal gerada pela Violet; pode ser gerada na hora quando ainda não existe. */
// Visualização detalhada de uma revisão semanal com opção de gerar ou regerar.
function WeeklyReviewView({ week }: { week: string }) {
  const v = useViolet()
  const { state, retry } = useLoad(() => violetApi.weeklyReview(week), [week])
  // undefined = ainda vale a revisão carregada do servidor; depois de gerar/atualizar, guardamos a nova aqui.
  const [review, setReview] = useState<WeeklyReview | null | undefined>(undefined)
  // Indica se a geração da revisão semanal pela IA está em andamento.
  const [busy, setBusy] = useState(false)
  if (state.status === 'loading') return <Page><LoadingState variant="card" count={2} /></Page>
  if (state.status === 'error') return <Page><ErrorState onRetry={retry} /></Page>
  const r = review !== undefined ? review : state.data.review

  // Pede ao servidor para escrever a revisão agora (a IA lê a semana inteira, por isso demora).
  async function generate() {
    setBusy(true)
    try { setReview((await violetApi.generateWeeklyReview(week)).review) }
    catch (e) { toast(e instanceof Error ? e.message : 'Não consegui gerar a revisão.', { tone: 'error' }) }
    setBusy(false)
  }
  // Transforma o compromisso de índice i em tarefa na Kaguya e grava o vínculo (task_id) na revisão.
  async function toTask(i: number) {
    if (!r) return
    try {
      const t = await kaguyaApi.createTask({ title: r.actions[i].texto, description: `Da revisão da semana (${fmtRange(r.week_start, r.week_end)}): ${r.actions[i].motivo}` })
      if (!t.id) throw new Error()
      setReview((await violetApi.markWeeklyActionAsTask(r.week_start, i, t.id)).review)
      toast('Virou tarefa na Kaguya.', { tone: 'success' })
    } catch { toast('Não consegui criar a tarefa.', { tone: 'error' }) }
  }

  return (
    <Page>
      <button type="button" className="ds-back-l" onClick={() => v.goto({ view: 'reflect', weeks: true })}><Icon name="left" size={16} /> Revisões</button>
      {!r ? (
        <EmptyState icon="weekly-review" title="Ainda não há revisão desta semana"
          hint={busy ? 'A Violet está lendo a semana inteira — leva um ou dois minutos.' : 'Ela sai sozinha no domingo à noite pelo Hermes; você também pode pedir agora.'}
          action={<Button variant="primary" icon="sparkles" disabled={busy} onClick={() => void generate()}>{busy ? 'Escrevendo…' : 'Gerar a revisão'}</Button>} />
      ) : (
        <article className={`vl-card vl-weekly vl-tone-${r.tone ?? 'guia'}`}>
          <header className="vl-card-head"><Icon name="weekly-review" size={16} /><h3>Revisão da semana</h3><span className="vl-muted ds-mono">{fmtRange(r.week_start, r.week_end)}</span>{r.tone === 'tapa_na_cara' && <span className="vl-pill vl-pill-warn">semana pesada</span>}</header>
          {/* Números da semana; cada um só aparece se o servidor calculou. */}
          <div className="vl-kpis">
            {r.metrics.forca != null && <div className="vl-kpi"><b>{r.metrics.forca}%</b><span>força {r.metrics.forca_antes != null && `(antes ${r.metrics.forca_antes}%)`}</span></div>}
            {r.metrics.dias_escritos != null && <div className="vl-kpi"><b>{r.metrics.dias_escritos}</b><span>dias escritos</span></div>}
            {r.metrics.emocao_media != null && <div className="vl-kpi"><b>{r.metrics.emocao_media}</b><span>intensidade emocional</span></div>}
            {r.metrics.foco_min != null && <div className="vl-kpi"><b>{r.metrics.foco_min}</b><span>min de foco</span></div>}
          </div>
          <Essay markdown={r.essay_md} sources={r.sources} />
          {r.actions.length > 0 && (
            <div className="vl-actions">
              <h4>Compromissos</h4>
              {r.actions.map((a, i) => (
                <div key={i} className="vl-action">
                  <div><b>{a.texto}</b><small>{a.motivo}</small></div>
                  {a.task_id ? <span className="vl-pill vl-pill-ok"><Icon name="check" size={12} />Na Kaguya</span> : <Button size="sm" icon="task" onClick={() => void toTask(i)}>Virar tarefa</Button>}
                </div>
              ))}
            </div>
          )}
          <footer className="vl-card-foot"><Button size="sm" variant="ghost" icon="refresh" disabled={busy} onClick={() => void generate()}>{busy ? 'Reescrevendo…' : 'Regerar'}</Button>
            {r.sent_at && <span className="vl-muted ds-mono vl-small">enviada pelo Hermes</span>}</footer>
        </article>
      )}
    </Page>
  )
}

/** Lista das últimas 26 revisões semanais. */
// Tela de histórico com as últimas revisões semanais geradas.
function WeeklyReviewList() {
  const v = useViolet()
  const { state, retry } = useLoad(() => violetApi.weeklyReviews(26), [v.rev])
  return (
    <Page>
      <button type="button" className="ds-back-l" onClick={() => v.goto('reflect')}><Icon name="left" size={16} /> Refletir</button>
      <SectionHeader title="Revisões semanais" action={<Button size="sm" icon="sparkles" onClick={() => v.goto({ view: 'reflect', week: v.today })}>Desta semana</Button>} />
      {state.status === 'loading' && <LoadingState count={4} />}
      {state.status === 'error' && <ErrorState onRetry={retry} />}
      {state.status === 'ok' && state.data.items.length === 0 && (
        <EmptyState icon="weekly-review" title="Nenhuma revisão ainda" hint="Todo domingo à noite a Violet manda pelo Hermes um balanço franco da semana." />
      )}
      {state.status === 'ok' && state.data.items.map((it) => (
        <button key={it.id} type="button" className="vl-weekitem" onClick={() => v.goto({ view: 'reflect', week: it.week_start })}>
          <span className="ds-mono">{fmtDate(it.week_start)}</span>
          <span className={`vl-pill${it.tone === 'tapa_na_cara' ? ' vl-pill-warn' : ' vl-pill-ok'}`}>{it.tone === 'tapa_na_cara' ? 'semana pesada' : 'guia'}</span>
          <span className="vl-weekitem-v">{it.verdict}</span>
          <Icon name="right" size={14} />
        </button>
      ))}
    </Page>
  )
}
