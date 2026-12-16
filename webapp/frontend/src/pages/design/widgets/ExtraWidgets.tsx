// SUGESTÕES de widgets de outros agentes, todos com dado que já existe no sistema:
// Foco (Kaguya), Livre pra gastar (Nami), Assistindo (Marin/Mai), Diário (Violet) e Pessoas (Komi).

import { useState } from 'react'
import { Icon } from '../../../design'
import { Frame, Header, ProgressLine, Stale, hue, stateBody, type CommonProps } from './shared'
import { DIARY, DOW_LETTER, FOCUS, PEOPLE, PLAN, WATCH, brl } from './widgetData'

// ── Foco (Kaguya · spec 037/062) ─────────────────────────────────────────────────────────────────

// Widget de Foco: cronômetro da sessão (simulado ao tocar) e o total do dia.
export function FocusWidget({ cols, state, discreet, time }: CommonProps & { cols: number }) {
  const [on, setOn] = useState(false)
  const body = stateBody(state, { icon: 'focus', text: 'Sem foco hoje' }, cols > 2)
  const clock = on ? '18:42' : `${FOCUS.minutes}:00`
  const today = `${Math.floor(FOCUS.todayMin / 60)}h${String(FOCUS.todayMin % 60).padStart(2, '0')} hoje · ${FOCUS.sessions} sessões`
  return (
    <Frame cols={cols} rows={cols > 2 ? 1 : 2} name="Foco">
      {body ?? (cols > 2 ? (
        <div className="wg-fc1">
          <button type="button" className="wg-play" aria-pressed={on} aria-label={on ? 'Pausar o foco' : 'Iniciar o foco'} onClick={() => setOn(!on)}><Icon name={on ? 'pause' : 'play'} size={22} /></button>
          <span className="wg-fc-t"><b>{on ? clock : 'Iniciar foco'}</b><small>{discreet ? today : on ? FOCUS.task : today}</small></span>
          <span className="wg-fc-r"><ProgressLine done={FOCUS.todayMin} total={FOCUS.goalMin} /></span>
        </div>
      ) : (
        <div className="wg-fc2">
          <Header title="Foco" add={false} icon="focus" />
          <b className="wg-fc-clock">{clock}</b>
          <small>{on ? 'em foco' : `${FOCUS.minutes} min`}</small>
          <button type="button" className="wg-cap-new" aria-pressed={on} onClick={() => setOn(!on)}><Icon name={on ? 'pause' : 'play'} size={18} />{on ? 'Pausar' : 'Iniciar'}</button>
          <ProgressLine done={FOCUS.todayMin} total={FOCUS.goalMin} />
        </div>
      ))}
      <Stale state={state} time={time} />
    </Frame>
  )
}

// ── Livre pra gastar (Nami · spec 071) ───────────────────────────────────────────────────────────

// Widget "Livre pra gastar" da Nami; no modo discreto os valores viram bolinhas.
export function PlanWidget({ cols, state, discreet, time }: CommonProps & { cols: number }) {
  const body = stateBody(state, { icon: 'money', text: 'Sem plano do mês' })
  const v = (n: number) => (discreet ? 'R$ ••••' : brl(n))
  return (
    <Frame cols={cols} rows={2} name="Livre pra gastar" agent="nami">
      <Header title={cols > 2 ? 'Livre pra gastar' : 'Livre'} add={false} icon="money" />
      {body ?? (
        <div className="wg-pl">
          <b className="wg-pl-v">{v(PLAN.livre)}</b>
          <small>{discreet ? 'por dia' : `${brl(PLAN.perDay)} por dia · faltam ${PLAN.days} dias`}</small>
          {cols > 2 && (
            <ul className="wg-pl-b" aria-label="A pagar">
              {PLAN.bills.slice(0, 1).map((b) => <li key={b.name}><span>{discreet ? 'Conta' : b.name}</span><em>{b.due}</em><b>{v(b.value)}</b></li>)}
            </ul>
          )}
          <button type="button" className="wg-cap-new"><Icon name="add" size={18} />{cols > 2 ? 'Lançar gasto' : 'Gasto'}</button>
        </div>
      )}
      <Stale state={state} time={time} />
    </Frame>
  )
}

// ── Assistindo (Marin + Mai) ─────────────────────────────────────────────────────────────────────

// Widget "Assistindo" (Marin/Mai): o que está em andamento e o próximo episódio.
export function WatchWidget({ state, discreet, time }: CommonProps) {
  const [pos, setPos] = useState<Record<string, number>>(() => Object.fromEntries(WATCH.map((w) => [w.id, w.pos])))
  const body = stateBody(state, { icon: 'anime', text: 'Nada em andamento' })
  return (
    <Frame cols={4} rows={2} name="Assistindo" agent="marin">
      <Header title="Assistindo" add={false} icon="anime" />
      {body ?? (
        <ul className="wg-list">
          {WATCH.map((w) => (
            <li key={w.id} className="wg-wt wg-hue" style={hue(w.hue)}>
              <span className="wg-wt-t"><b>{discreet ? 'Título' : w.title}</b><small>{w.where.replace(/\d+ de/, `${pos[w.id]} de`)} · {w.next}</small><ProgressLine done={pos[w.id]} total={w.total} color /></span>
              <button type="button" className="wg-step" aria-label={`Vi mais um episódio de ${w.title}`} onClick={() => setPos((p) => ({ ...p, [w.id]: Math.min(w.total, p[w.id] + 1) }))}>+1 ep.</button>
            </li>
          ))}
        </ul>
      )}
      <Stale state={state} time={time} />
    </Frame>
  )
}

// ── Diário (Violet · spec 076) ───────────────────────────────────────────────────────────────────

// Widget do Diário da Violet: semana em bolinhas (dias escritos), a frase do Conselho do dia e o botão "Escrever agora".
export function DiaryWidget({ state, discreet, time }: CommonProps) {
  const body = stateBody(state, { icon: 'journal', text: 'Sem diário hoje' })
  const t = new Date().getDay()
  return (
    <Frame cols={4} rows={2} name="Diário" agent="violet">
      <Header title="Diário" add={false} icon="journal" />
      {body ?? (
        <div className="wg-dy">
          <div className="wg-dy-d" aria-label="Dias escritos na semana">
            {DOW_LETTER.map((l, i) => <span key={i} data-s={i > t ? 'future' : i === t ? 'pending' : DIARY.pattern[i] === 'd' ? 'done' : 'miss'}><em>{l}</em></span>)}
          </div>
          <p className="wg-dy-c">{discreet ? 'Conselho do dia disponível.' : DIARY.counsel}</p>
          <button type="button" className="wg-cap-new"><Icon name="edit" size={18} />Escrever agora</button>
        </div>
      )}
      <Stale state={state} time={time} />
    </Frame>
  )
}

// ── Pessoas (Komi · spec 077) ────────────────────────────────────────────────────────────────────

// Widget de Pessoas da Komi: próximo aniversário e quem está sem contato.
export function PeopleWidget({ state, discreet, time }: CommonProps) {
  const body = stateBody(state, { icon: 'people', text: 'Ninguém por perto' })
  const b = PEOPLE.birthday
  return (
    <Frame cols={4} rows={2} name="Pessoas" agent="komi">
      <Header title="Pessoas" add={false} icon="people" />
      {body ?? (
        <div className="wg-pp">
          <div className="wg-pp-b"><Icon name="cake" size={20} /><span><b>{discreet ? 'Aniversário' : `Aniversário da ${b.name}`}</b><small>{b.inDays === 1 ? 'amanhã' : `em ${b.inDays} dias`}{discreet ? '' : ` · ${b.turns} anos`}</small></span></div>
          <div className="wg-pp-h">Pede um oi</div>
          <ul className="wg-pp-l">
            {PEOPLE.hello.map((p) => <li key={p.name}><button type="button" aria-label={`Falar com ${p.name}`}><span className="wg-pp-a">{discreet ? '?' : p.name.slice(0, 1)}</span><b>{discreet ? 'Contato' : p.name}</b><small>{p.days} dias</small></button></li>)}
          </ul>
        </div>
      )}
      <Stale state={state} time={time} />
    </Frame>
  )
}
