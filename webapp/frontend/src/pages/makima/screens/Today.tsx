// Tela "Hoje": uma linha do dia, de cima para baixo (spec 097, Entrega 3, desenho "Linha do dia").
// Primeiro o que fazer agora, depois até duas prioridades, os compromissos na hora deles e, sem pressa, o que está em
// andamento. O resto fica recolhido. Cada bloco vem isolado do backend: se um falhar, só ele avisa.
// Os dados se renovam sozinhos (ao voltar ao app e a cada minuto) e a contagem do foco anda sem recarregar.
// O título ("Boa noite") e a data ficam na barra do topo (AppShell), não repetidos aqui.

import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Button, ErrorState, Icon, IconButton, LoadingState, Page, Toggle, toast, type IconName } from '../../../design'
import { getAgent, type AgentId } from '../../../design/core/agents'
import { fmtMinutes } from '../../kaguya/lib/taskView'
import { TimeDial } from '../../kaguya/components/TimeDial'
import { readJSON } from '../../../design/core/ports'
import { webStorage } from '../../../design/headless/web'
import { AgentPortrait } from '../../../design/ui/AgentPortrait'
import { FocusCard } from '../../../foco/FocusCard'
import { CaptureForm } from '../../../quick/CaptureForm'
import { onCaptured } from '../../../quick/actions'
import { isProtected, useHiddenAgents } from '../../../native/protection'
import { Pins } from '../../../search/Pins'
import { usePins, useSearch } from '../../../search/SearchProvider'
import { AgendaRow } from '../components/Agenda'
import { CalmDay } from '../components/CalmDay'
import { LeisureBlock } from '../components/LeisureBlock'
import { Failed, Rows, SHORT, Stop } from '../components/Line'
import { ModeEditor } from '../components/ModeEditor'
import { ModePicker, applyMode } from '../components/ModePicker'
import { ProjectBlock } from '../components/ProjectBlock'
import { ResumeRow } from '../components/Resume'
import { Stale } from '../components/Stale'
import { StudyBlock } from '../components/StudyBlock'
import { Lead, TaskRow } from '../components/Tasks'
import { TripBlock } from '../components/TripBlock'
import { useAutoRefresh, useFocusCountdown } from '../hooks'
import { blockList, dayName, failuresByBlock, formatClock, remaining, setBlockMode, useLoad, visibleWidgets, type BlockId, type ModePrefs } from '../lib'
import { makimaApi } from '../makimaApi'
import { CALM, blockSize, showsJournal } from '../modes'
import type { AttentionItem, FocusNow, HubEvent, TodayPayload } from '../types'
import type { Modes } from '../useModes'

// Ícone de cada tipo de item de atenção; se o servidor não mandar tipo, usa o ícone do tom (perigo/aviso/info).
const ITEM_ICON: Record<NonNullable<AttentionItem['icon']>, IconName> = { task: 'task', money: 'money', cake: 'cake' }
const TONE_FALLBACK: Record<AttentionItem['tone'], IconName> = { danger: 'warning', warn: 'clock', info: 'info' }
const LIGHT_CARDS = '/kurisu/cards/leve'

type Props = { talk: (context: string) => void; modes: Modes; go: (href: string) => void }

// Tela Hoje: a captura fica fixa no topo e a linha do dia (carregando/erro/dados) aparece abaixo.
export function Today({ modes, go, talk }: Props) {
  const { prefs, setPrefs, mode } = modes
  // Baixa energia: o servidor manda uma ação pequena e uma alternativa. Acaba sozinha na virada do dia (ver modes.ts).
  const light = mode.id === CALM
  const { state, retry, refresh } = useLoad(() => makimaApi.today(light))
  // Recarrega em silêncio ao voltar ao app e a cada minuto, para o painel não ficar velho.
  useAutoRefresh(refresh)
  // Os fixados têm lista própria (a mesma da busca e de Apps), então se renovam junto.
  const { reloadPins } = useSearch()
  useAutoRefresh(reloadPins)
  // E na hora em que algo é registrado, corrigido ou desfeito.
  useEffect(() => onCaptured(refresh), [refresh])
  // Proteger um agente tira daqui o que é dele.
  const hidden = useHiddenAgents()
  const before = useRef(hidden)
  useEffect(() => { if (before.current !== hidden) { before.current = hidden; refresh() } }, [hidden, refresh])
  // Ligar ou desligar a Baixa energia muda as prioridades. A primeira carga já sai certa, por isso ela é pulada aqui.
  const asked = useRef(light)
  useEffect(() => { if (asked.current !== light) { asked.current = light; refresh() } }, [light, refresh])
  // Modo aberto para ajustar.
  const [editing, setEditing] = useState<string>()
  const back = modes.modes.find((m) => m.id === (prefs.modeBefore ?? 'dia')) ?? modes.modes[0]

  // Foco em andamento: a linha do dia já o mostra grande em "Agora". O botão do topo só aparece se aquele bloco não estiver à vista.
  const focusShown = state.status === 'ok' && !!state.data.now.focus && (light || blockList(mode.blocks).some((b) => b.id === 'agora' && b.mode === 'open'))

  // A captura fica sempre no MESMO lugar da árvore (nunca remonta quando o painel termina de carregar):
  // assim o que o usuário já digitou não se perde, e ela segue disponível se o painel falhar.
  return (
    <Page>
      <div className="mk-stack mk-today">
        <ModePicker modes={modes} onEdit={setEditing} />
        {!focusShown && <FocusCard go={go} />}
        <section className="mk-cap" aria-label="Registrar"><CaptureForm inline name="hoje" onLeave={go} /></section>
        {state.status === 'loading' && <LoadingState variant="row" count={4} label="Carregando seu dia…" />}
        {state.status === 'error' && <>
          <ErrorState onRetry={retry} />
          {/* Funciona mesmo sem o resumo do dia. */}
          <Button variant="ghost" size="sm" icon="cards" onClick={() => go(LIGHT_CARDS)}>Começar leve (5 cards)</Button>
        </>}
        <Stale state={state} onRetry={refresh} />
        {state.status === 'ok' && (light
          ? <CalmDay data={state.data} hide={!!prefs.discreet} go={go} refresh={refresh}
            focus={state.data.now.focus && <FocusLead focus={state.data.now.focus} title={prefs.discreet ? 'Detalhes ocultos' : state.data.now.focus.title} loadedAt={state.at} go={go} onZero={refresh} />} />
          // Cada modo monta a própria linha: o que estava aberto num não aparece no outro.
          : <DayLine key={mode.id} talk={talk} data={state.data} loadedAt={state.at} modes={modes} go={go} refresh={refresh} />)}
        <div className="mk-foot">
          <label className="mk-light">Baixa energia<Toggle label="Baixa energia" checked={light} onChange={(on) => applyMode(modes, on ? { id: CALM, name: 'Baixa energia' } : back)} /></label>
          <IconButton icon={prefs.discreet ? 'eye-off' : 'eye'} label={prefs.discreet ? 'Revelar detalhes' : 'Modo discreto'} aria-pressed={!!prefs.discreet} onClick={() => setPrefs({ discreet: !prefs.discreet })} />
          <IconButton icon="prefs" label="Organizar o Hoje" onClick={() => setEditing(mode.id)} />
        </div>
      </div>
      {editing && <ModeEditor key={editing} modes={modes} id={editing} onClose={() => setEditing(undefined)} />}
    </Page>
  )
}

// A linha do dia: monta cada bloco e os coloca na ordem escolhida. Bloco vazio não aparece.
function DayLine({ talk, data, loadedAt, modes, go, refresh }: Props & { data: TodayPayload; loadedAt: number; refresh: () => void }) {
  const { now, numbers, date } = data
  const { prefs, setPrefs, mode } = modes
  const change = (part: ModePrefs) => modes.edit(mode.id, part)
  /** Quantas linhas o bloco mostra de início, pelo tamanho escolhido. */
  const limit = (id: BlockId) => (blockSize(mode, id) === 'full' ? Infinity : SHORT)
  const pins = usePins()
  const { reloadPins } = useSearch()
  const hide = !!prefs.discreet
  const hideMoney = readJSON(webStorage, 'ds:prefs:nami', { hide: false }).hide
  // Título que pode aparecer agora: o modo discreto esconde todos; "esconder valores" da Nami, só os de dinheiro.
  const safe = (title: string, money: boolean) => hide ? 'Detalhes ocultos' : money && hideMoney ? 'Vencimento · valor oculto' : title
  const failures = failuresByBlock(data.errors)

  // ── prioridades: o destaque e as próximas, sempre no mesmo total ──
  const [picked, pick] = useState<number>()
  const steps = data.first_steps ?? []
  const priorities = data.priorities ?? []
  // Com foco em andamento, ele é o destaque. Sem foco, vale a escolha de "Trocar" enquanto ela ainda existir.
  const lead = now.focus ? undefined : steps.find((s) => s.task_id === picked) ?? steps[0]
  const others = priorities.filter((s) => s.task_id !== lead?.task_id)
  const room = lead ? Math.max(0, priorities.length - 1) : priorities.length
  const next = others.slice(0, room)
  // Quem saiu para dar lugar ao destaque trocado vai para as recolhidas, em vez de sumir.
  const folded = [...others.slice(room), ...(data.more ?? [])].filter((s) => s.task_id !== lead?.task_id)
  const total = priorities.length + (data.more_count ?? 0)
  const foldedCount = total - next.length - (lead ? 1 : 0)
  const [showFolded, setShowFolded] = useState(blockSize(mode, 'prioridades') === 'full')
  const swap = () => pick(steps[(steps.findIndex((s) => s.task_id === lead!.task_id) + 1) % steps.length].task_id)

  // ── o que está em andamento ──
  const dismissed = prefs.dismissed?.day === date ? prefs.dismissed.ids : []
  // O foco em andamento já é o destaque; não se repete em "Quando quiser".
  const resume = (data.resume ?? []).filter((r) => !dismissed.includes(r.id) && !(now.focus && r.id.startsWith('focus-')))
  // O servidor põe na frente o que mudou por último. Com a tela aberta, cada item fica no lugar em que apareceu:
  // marcar um episódio não pode trocar a lista de ordem debaixo do dedo.
  const seen = useRef<string[]>([])
  seen.current.push(...resume.map((r) => r.id).filter((id) => !seen.current.includes(id)))
  resume.sort((a, b) => seen.current.indexOf(a.id) - seen.current.indexOf(b.id))

  // ── compromissos: as tarefas de hoje já estão nas prioridades, então só entram aqui se aquele cálculo falhou ──
  const events = (data.events ?? []).filter((e) => (showsJournal(mode) || e.agent !== 'violet') && (!(e.task && (e.day <= date || e.overdue)) || failures.prioridades))
  const today = events.filter((e) => e.day <= date)
  // Só o que ainda vem ganha um ponto com a hora; o que já passou fica quieto em "Ao longo do dia".
  const clock = formatClock(new Date())
  const timed = today.filter((e) => e.time && !e.overdue && e.time >= clock)
  // A viagem em curso já está em "Quando quiser": não aparece duas vezes.
  const loose = today.filter((e) => !timed.includes(e) && !resume.some((r) => r.href === e.href))
  const days = [...new Set(events.filter((e) => e.day > date).map((e) => e.day))]
  const [allDays, setAllDays] = useState(false)
  const row = (e: HubEvent, showTime = true) => <AgendaRow key={e.id} item={e} title={safe(e.title, e.agent === 'nami' || !!e.payment)} date={date} go={go} refresh={refresh} showTime={showTime} />

  const attention = data.attention
  const dismiss = (id: string) => {
    const before = prefs.dismissed
    setPrefs({ dismissed: { day: date, ids: [...dismissed, id] } })
    toast('Escondido por hoje', { undo: () => setPrefs({ dismissed: before }) })
  }
  const widgets = visibleWidgets(prefs).filter((w) => numbers[w.id] && (showsJournal(mode) || w.agent !== 'violet')).slice(0, blockSize(mode, 'numeros') === 'full' ? undefined : 2)

  const blocks = blockList(mode.blocks)
  const isOpen = (id: BlockId) => blocks.find((b) => b.id === id)!.mode === 'open'
  /** Nome, estado e o toque que abre ou recolhe um bloco. */
  const fold = (id: BlockId) => ({ open: isOpen(id), onToggle: () => { change({ blocks: setBlockMode(mode.blocks, id, isOpen(id) ? 'collapsed' : 'open') }) } })
  /** Aviso só do bloco que não carregou inteiro. */
  const partial = (id: BlockId) => failures[id] && <Failed text={`Não carregou agora: ${failures[id].join(', ')}.`} onRetry={refresh} />
  /** Bloco com conteúdo próprio de um modo. */
  // Bloco inteiro de um agente protegido não mostra nada: só o caminho até ele, que passa pela trava.
  const closed = (id: AgentId) => <Button size="sm" onClick={() => go(getAgent(id).route)}>Abrir {getAgent(id).name}, que está protegida</Button>
  const own = (id: BlockId, content: () => ReactNode) => () => <Stop key={id} name={blocks.find((b) => b.id === id)!.label} {...fold(id)}>{isOpen(id) && content()}</Stop>

  const stops: Record<BlockId, () => ReactNode> = {
    agora: () => (
      <Stop key="agora" name="Agora" now {...fold('agora')}>
        {now.focus ? <FocusLead focus={now.focus} title={safe(now.focus.title, false)} loadedAt={loadedAt} go={go} onZero={refresh} />
          : lead ? <Lead key={lead.task_id} compact={blockSize(mode, 'agora') === 'compact'} step={lead} date={date} go={go} refresh={refresh} hide={hide} onSwap={steps.length > 1 ? swap : undefined} onTalk={hide ? undefined : () => talk(lead.title)} />
            : failures.prioridades ? partial('prioridades')
              : <div className="mk-now"><h3>Seu dia está livre</h3><p>Se quiser, registre algo no campo acima.</p></div>}
      </Stop>
    ),
    prioridades: () => (next.length > 0 || foldedCount > 0) && (
      <Stop key="prioridades" name="Depois" {...fold('prioridades')}>
        <ul className="mk-rows">{next.map((s) => <TaskRow key={s.task_id} step={s} go={go} refresh={refresh} hide={hide} />)}</ul>
        {foldedCount > 0 && <button type="button" className="mk-more" aria-expanded={showFolded} onClick={() => setShowFolded(!showFolded)}>
          {showFolded ? 'Recolher' : `Mais ${foldedCount} para outro momento`}
        </button>}
        {showFolded && <>
          <ul className="mk-rows">{folded.map((s) => <TaskRow key={s.task_id} step={s} go={go} refresh={refresh} hide={hide} />)}</ul>
          {foldedCount > folded.length && <button type="button" className="mk-more" onClick={() => go('/kaguya/hoje')}>Ver todas na Kaguya</button>}
        </>}
      </Stop>
    ),
    compromissos: () => {
      if (!timed.length && !loose.length && !days.length && !failures.compromissos) return null
      if (!isOpen('compromissos')) return <Stop key="compromissos" name="Compromissos" {...fold('compromissos')}>{null}</Stop>
      return [
        // Cada compromisso com hora é um ponto da linha.
        ...timed.map((e) => <Stop key={e.id} name={e.time!}><ul className="mk-rows">{row(e, false)}</ul></Stop>),
        (loose.length > 0 || failures.compromissos) && <Stop key="solto" name="Ao longo do dia"><Rows limit={limit('compromissos')} items={loose.map((e) => row(e))} />{partial('compromissos')}</Stop>,
      ]
    },
    atencao: () => (attention.length > 0 || failures.atencao) && (
      <Stop key="atencao" name="Precisa de você" {...fold('atencao')}>
        <Rows limit={limit('atencao')} items={attention.map((a) => {
          const money = a.agent === 'nami'
          const label = safe(a.label, money)
          return <li key={a.id}>
            <span className="mk-ic" data-tone={a.tone}><Icon name={a.icon ? ITEM_ICON[a.icon] : TONE_FALLBACK[a.tone]} size={18} /></span>
            <button type="button" className="mk-t" onClick={() => go(a.href)}><b>{label}</b></button>
            {!hide && !(money && hideMoney) && <IconButton icon="journal" size={16} label={`Conversar sobre ${label}`} onClick={() => talk(a.label)} />}
          </li>
        })} />
        {partial('atencao')}
      </Stop>
    ),
    continuar: () => (
      <Stop key="continuar" name="Quando quiser" {...fold('continuar')}>
        <Rows limit={limit('continuar')} items={resume.map((r) => <ResumeRow key={r.id} item={r} go={go} refresh={refresh} hide={hide} onDismiss={() => dismiss(r.id)} />)} />
        <ul className="mk-rows"><li>
          <AgentPortrait agent="kurisu" className="mk-avatar" />
          <button type="button" className="mk-t" onClick={() => go(LIGHT_CARDS)}><b>Começar leve (5 cards)</b></button>
        </li></ul>
        {partial('continuar')}
      </Stop>
    ),
    fixados: () => (pins.list.length > 0 || pins.status === 'error') && (
      <Stop key="fixados" name="Fixados" {...fold('fixados')}>
        {pins.status === 'error'
          ? <Failed text="Os fixados não carregaram." onRetry={reloadPins} />
          : <Pins go={go} limit={blockSize(mode, 'fixados') === 'full' ? Infinity : 4} hide={hide} />}
      </Stop>
    ),
    numeros: () => widgets.length > 0 && (
      <Stop key="numeros" name="Seus números" {...fold('numeros')}>
        <div className="mk-nums">
          {widgets.map((w) => {
            const s = numbers[w.id]!
            const agent = getAgent(w.agent as AgentId)
            return (
              <button key={w.id} type="button" className="mk-num" data-agent={agent.id} onClick={() => go(s.href ?? agent.route)}>
                <span className="mk-label" style={{ margin: 0 }}>{agent.name}</span>
                <b>{hide || (hideMoney && w.agent === 'nami') ? '••••' : s.v}</b>
                <span>{s.k}</span>
              </button>
            )
          })}
        </div>
      </Stop>
    ),
    projeto: own('projeto', () => isProtected('kaguya') ? closed('kaguya') : <ProjectBlock target={mode.ref} onPick={(ref) => { change({ ref }) }} date={date} refresh={refresh} go={go} hide={hide} limit={limit('projeto')} />),
    estudo: own('estudo', () => isProtected('kurisu') ? closed('kurisu') : <StudyBlock target={mode.ref} onPick={(ref) => { change({ ref }) }} refresh={refresh} go={go} hide={hide} limit={limit('estudo')} />),
    lazer: own('lazer', () => <LeisureBlock go={go} hide={hide} limit={limit('lazer')} />),
    viagem: own('viagem', () => isProtected('yato') ? closed('yato') : <TripBlock today={date} go={go} hide={hide} limit={limit('viagem')} />),
  }

  // Os próximos dias vêm depois do que é de hoje, mas antes dos números quando eles fecham a linha.
  const shown = blocks.filter((b) => b.mode !== 'hidden').map((b) => b.id)
  const at = shown[shown.length - 1] === 'numeros' ? shown.length - 1 : shown.length
  const ahead = shown.includes('compromissos') && isOpen('compromissos') && days.length > 0 && [
    ...(allDays ? days : days.slice(0, 1)).map((day) => <Stop key={day} name={dayName(day, date)}><Rows limit={limit('compromissos')} items={events.filter((e) => e.day === day).map((e) => row(e))} /></Stop>),
    days.length > 1 && <li key="dias" className="mk-stop-more"><button type="button" className="mk-more" aria-expanded={allDays} onClick={() => setAllDays(!allDays)}>{allDays ? 'Só o próximo dia' : 'Ver o resto da semana'}</button></li>,
  ]
  return (
    <ol className="mk-line">
      {shown.slice(0, at).map((id) => stops[id]())}
      {ahead}
      {shown.slice(at).map((id) => stops[id]())}
    </ol>
  )
}

// Foco em andamento no lugar do destaque; a contagem anda no aparelho (sem pedir ao servidor) e recarrega ao chegar a zero.
function FocusLead({ focus, title, loadedAt, go, onZero }: { focus: FocusNow; title: string; loadedAt: number; go: (href: string) => void; onZero: () => void }) {
  const left = useFocusCountdown(focus.paused ? null : focus.remaining_sec, loadedAt, onZero)
  // O cronômetro usa a mesma contagem: o que saiu do restante é o que já passou.
  const passed = focus.count_up && left !== null ? (focus.elapsed_sec ?? 0) + (focus.remaining_sec ?? 0) - left : null
  const name = focus.count_up ? 'Cronômetro' : 'Foco'
  const what = focus.paused ? `${name} pausado` : focus.phase === 'pausa' ? 'Pausa' : name
  const time = left === null ? '' : passed !== null ? ` · ${passed < 60 ? remaining(passed) : fmtMinutes(Math.floor(passed / 60))}` : left === 0 ? ' · terminando…' : ` · ${remaining(left)} restantes`
  return (
    <div className="mk-now">
      <div className="mk-now-dial">
        <div><h3>{title}</h3><p>{what}{time}</p></div>
        {left !== null && <TimeDial left={passed !== null ? (passed / 60) % 60 : left / 60} phase={focus.phase === 'pausa' ? 'pausa' : 'foco'} />}
      </div>
      <Button variant="primary" block icon="focus" onClick={() => go(focus.href)}>{focus.count_up ? 'Voltar ao cronômetro' : 'Voltar ao foco'}</Button>
    </div>
  )
}
