import { AgendaRow } from '../components/Agenda'
import { Favorites } from './Apps'
import { AgentPortrait } from '../../../design/ui/AgentPortrait'
import { readJSON } from '../../../design/core/ports'
import { webStorage } from '../../../design/headless/web'
// Tela "Hoje": o que está acontecendo agora, o que pede ação e os números escolhidos.
// Cada bloco vem isolado do backend; um bloco vazio some, nunca derruba a tela. Os dados se renovam sozinhos
// (ao voltar ao app e a cada minuto) e a contagem do foco anda sem recarregar.
// O título ("Boa noite") e a data ficam na barra do topo (AppShell), não repetidos aqui.

import { useEffect, useState } from 'react'
import { Button, ErrorState, Icon, LoadingState, Modal, Page, SectionHeader, type IconName } from '../../../design'
import { getAgent, type AgentId } from '../../../design/core/agents'
import { CaptureForm } from '../../../quick/CaptureForm'
import { onCaptured } from '../../../quick/actions'
import { WidgetRows } from '../components/WidgetRows'
import { useAutoRefresh, useFocusCountdown } from '../hooks'
import { makimaApi } from '../makimaApi'
import { Stale } from '../components/Stale'
import { remaining, useLoad, visibleWidgets, type HomePrefs } from '../lib'
import type { AttentionItem, FocusNow, TodayPayload } from '../types'

// Ícone de cada tipo de item de atenção; se o servidor não mandar tipo, usa o ícone do tom (perigo/aviso/info).
const ITEM_ICON: Record<NonNullable<AttentionItem['icon']>, IconName> = { task: 'task', money: 'money', cake: 'cake' }
const TONE_FALLBACK: Record<AttentionItem['tone'], IconName> = { danger: 'warning', warn: 'clock', info: 'info' }

// Tela Hoje: a captura fica fixa e o painel (carregando/erro/dados) aparece abaixo.
export function Today({ prefs, setPrefs, go, talk }: { talk: (context: string) => void; prefs: HomePrefs; setPrefs: (p: Partial<HomePrefs>) => void; go: (href: string) => void }) {
  const { state, retry, refresh } = useLoad(() => makimaApi.today())
  // Recarrega em silêncio ao voltar ao app e a cada minuto, para o painel não ficar velho.
  useAutoRefresh(refresh)
  // E na hora em que algo é registrado, corrigido ou desfeito.
  useEffect(() => onCaptured(refresh), [refresh])

  // A captura fica sempre no MESMO lugar da árvore (nunca remonta quando o painel termina de carregar):
  // assim o que o usuário já digitou não se perde, e ela segue disponível se o painel falhar.
  return (
    <Page>
      <div className="mk-stack">
        <Favorites prefs={prefs} />
        <section className="mk-cap" aria-label="Registrar"><CaptureForm inline name="hoje" onLeave={go} /></section>
        {/* Fica fora do painel: funciona mesmo se o resumo do dia não carregar. */}
        <Button className="mk-light" variant="ghost" size="sm" icon="cards" onClick={() => go('/kurisu/cards/leve')}>Começar leve (5 cards)</Button>
        {state.status === 'loading' && <LoadingState variant="row" count={4} label="Carregando seu dia…" />}
        {state.status === 'error' && <ErrorState onRetry={retry} />}
        <Stale state={state} onRetry={refresh} />
        {state.status === 'ok' && <TodayBody talk={talk} data={state.data} loadedAt={state.at} prefs={prefs} setPrefs={setPrefs} go={go} refresh={refresh} />}
      </div>
    </Page>
  )
}

// Corpo do painel: Agora, Precisa de você e Seus números; cada bloco vazio simplesmente não aparece.
function TodayBody({ talk, data, loadedAt, prefs, setPrefs, go, refresh }: {
  talk: (context: string) => void; data: TodayPayload; loadedAt: number; prefs: HomePrefs; setPrefs: (p: Partial<HomePrefs>) => void; go: (href: string) => void; refresh: () => void
}) {
  const [editing, setEditing] = useState(false)
  const hideMoney = readJSON(webStorage, 'ds:prefs:nami', { hide: false }).hide
  const [expanded, setExpanded] = useState(false)
  const canQuote = (agent: string) => !prefs.discreet && !(hideMoney && agent === 'nami')
  const safe = (agent: string, title: string) => prefs.discreet ? 'Detalhes ocultos'
    : agent === 'nami' && hideMoney ? 'Vencimento · valor oculto' : title
  const { now, numbers, date } = data
  const events = (data.events ?? []).map(e => ({ ...e, title: safe(e.agent, e.title) }))
  const attention = data.attention.map(a => ({ ...a, label: safe(a.agent, a.label) }))
  const widgets = visibleWidgets(prefs).filter(w => numbers[w.id])
  const next = now.next
  const clock = new Intl.DateTimeFormat('pt-BR', { timeZone: 'America/Sao_Paulo', hour: '2-digit', minute: '2-digit' }).format(new Date())
  const minutes = (time: string) => Number(time.slice(0, 2)) * 60 + Number(time.slice(3))
  const urgent = attention.find(a => a.tone === 'danger')
  const until = next ? minutes(next.time) - minutes(clock) : Infinity
  const priority = next && until >= 0 && until <= 60 ? next :
    events.find(e => e.overdue) ?? urgent ?? next ?? attention[0] ?? events[0]
  const selected = now.focus ? undefined : priority
  const leadEvent = events.find(event => event.id === selected?.id)
  const remainingEvents = events.filter(e => e.id !== selected?.id)
  const remainingAttention = attention.filter(a => a.id !== selected?.id)
  const visibleAttention = expanded ? remainingAttention : remainingAttention.slice(0, 3)
  const dismissed = prefs.dismissed?.day === date ? prefs.dismissed.ids : []
  const groups = [
    { title: 'Hoje', rows: remainingEvents.filter(e => e.day === date || e.overdue) },
    { title: 'Próximos dias', rows: remainingEvents.filter(e => e.day > date) },
    { title: 'Continue de onde parou', rows: (data.resume ?? []).filter(e => !dismissed.includes(e.id)), resume: true },
  ]
  return (
    <>
      <section className="mk-lead" aria-label="Agora">
        <AgentPortrait agent="makima" frame="hero" />
        <div>
          <Button size="sm" variant="ghost" onClick={() => setPrefs({ discreet: !prefs.discreet })}>
            {prefs.discreet ? 'Revelar detalhes' : 'Modo discreto'}
          </Button>
          {now.focus ? <FocusRow focus={{ ...now.focus, title: safe('kaguya', now.focus.title) }} loadedAt={loadedAt} go={go} onZero={refresh} />
            : selected ? <button className="mk-headline" onClick={() => go(selected.href)}>
              <span>{'label' in selected || ('overdue' in selected && selected.overdue) ? 'Precisa de atenção' :
                [('day' in selected && selected.day !== date) ? selected.day.slice(5).split('-').reverse().join('/') : 'Hoje', selected.time].filter(Boolean).join(' · ')}</span>
              <strong>{'label' in selected ? selected.label : safe('kaguya', selected.title)}</strong>
            </button> : <><h2>{data.errors?.length ? 'Resumo parcial' : 'Seu dia está livre'}</h2><span>Se quiser, registre algo no campo abaixo.</span></>}
        </div>
      </section>
      {leadEvent && <AgendaRow key={leadEvent.id} item={leadEvent} controlsOnly date={date} go={go} refresh={refresh} talk={canQuote(leadEvent.agent) ? talk : undefined} />}
      {selected && 'label' in selected && canQuote(selected.agent) && <Button size="sm" onClick={() => talk(selected.label)}>Conversar sobre o destaque</Button>}
      {data.errors?.length ? <small>Fontes indisponíveis · {data.errors.join(', ')}</small> : null}
      {remainingAttention.length > 0 && <section>
        <p className="mk-label">Precisa de você <span className="mk-badge" aria-label={remainingAttention.length + ' itens'}>{remainingAttention.length}</span></p>
        <div className="mk-list">{visibleAttention.map(a => <div key={a.id} className="mk-entry">
          <AttentionRow item={a} go={go} />
          {canQuote(a.agent) && <Button size="sm" variant="ghost" onClick={() => talk(a.label)}>Chat</Button>}
        </div>)}</div>
        {remainingAttention.length > 3 && <Button variant="ghost" size="sm" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
          {expanded ? 'Mostrar menos' : 'Ver mais (' + (remainingAttention.length - 3) + ')'}
        </Button>}
      </section>}
      {now.focus && next && !next.id && <button className="mk-row" onClick={() => go(next.href)}>{safe('kaguya', next.title)}</button>}
      {groups.map(group => group.rows.length > 0 && <section key={group.title}>
        <SectionHeader title={group.title} />
        <div className="mk-list">{group.rows.map(row => <AgendaRow key={row.id} date={date}
          item={{ ...row, title: safe(row.agent, row.title) }} go={go} refresh={refresh} talk={canQuote(row.agent) ? talk : undefined}
          dismiss={group.resume ? () => setPrefs({ dismissed: { day: date, ids: [...dismissed, row.id] } }) : undefined} />)}</div>
      </section>)}
      {widgets.length > 0 && (
        <section aria-labelledby="mk-nums">
          <SectionHeader title="Seus números" id="mk-nums" action={<Button variant="ghost" size="sm" icon="prefs" onClick={() => setEditing(true)}>Editar</Button>} />
          <div className="mk-nums">
            {widgets.map((w) => {
              const s = numbers[w.id]!
              const agent = getAgent(w.agent as AgentId)
              return (
                <button key={w.id} type="button" className="mk-num" data-agent={agent.id} onClick={() => go(s.href ?? agent.route)}>
                  <span className="mk-label" style={{ margin: 0 }}>{agent.name}</span>
                  <b>{prefs.discreet || (hideMoney && w.agent === 'nami') ? '••••' : s.v}</b>
                  <span>{s.k}</span>
                </button>
              )
            })}
          </div>
        </section>
      )}

      {editing && (
        <Modal title="Seus números" size="sm" onClose={() => setEditing(false)} footer={<Button variant="primary" onClick={() => setEditing(false)}>Pronto</Button>}>
          <p className="mk-agent-k" style={{ marginTop: 0 }}>Escolha o que aparece na tela Hoje e a ordem.</p>
          <WidgetRows prefs={prefs} setPrefs={setPrefs} />
        </Modal>
      )}
    </>
  )
}

// Linha do foco em andamento; a contagem regressiva anda localmente (sem pedir ao servidor) e recarrega ao chegar a zero.
function FocusRow({ focus, loadedAt, go, onZero }: { focus: FocusNow; loadedAt: number; go: (href: string) => void; onZero: () => void }) {
  const left = useFocusCountdown(focus.remaining_sec, loadedAt, onZero)
  const what = focus.phase === 'pausa' ? 'Pausa' : 'Foco'
  const time = left === null ? '' : left === 0 ? ' · terminando…' : ` · ${remaining(left)} restantes`
  return (
    <button type="button" className="mk-row" onClick={() => go(focus.href)}>
      <span className="mk-ic" data-tone="focus"><Icon name="focus" size={18} /></span>
      <span className="mk-row-t">
        <strong>{what}{time}</strong>
        <span>{focus.title}</span>
      </span>
      <span className="mk-row-a">Abrir</span>
    </button>
  )
}

// Linha de algo que pede ação; clicar leva direto ao lugar do problema (`href`).
function AttentionRow({ item, go }: { item: AttentionItem; go: (href: string) => void }) {
  return (
    <button type="button" className="mk-row" onClick={() => go(item.href)}>
      <span className="mk-ic" data-tone={item.tone}><Icon name={item.icon ? ITEM_ICON[item.icon] : TONE_FALLBACK[item.tone]} size={18} /></span>
      <span className="mk-row-t"><strong>{item.label}</strong></span>
      <span className="mk-row-a">{item.action}</span>
    </button>
  )
}
