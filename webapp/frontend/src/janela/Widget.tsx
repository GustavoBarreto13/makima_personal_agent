// Widget da área de trabalho (spec 093, história 11): Meu dia, agenda, foco ou hábitos, um por janela.
//
// Usa as mesmas linhas do Hoje, com o mesmo Desfazer. O que parece saúde aparece como "Item privado" até a pessoa
// tocar no olho deste widget: a área de trabalho fica à vista de quem passa.

import { useCallback, useEffect, useState } from 'react'
import { Navigate, useParams } from 'react-router-dom'
import { ErrorState, IconButton, LoadingState, toast } from '../design'
import { onOfflineSynced, usePendingWrites } from '../lib/offlineWrites'
import { listWidgets, revealWidget, type WidgetKind } from '../native/desktop'
import { AgendaRow } from '../pages/makima/components/Agenda'
import { Stale } from '../pages/makima/components/Stale'
import { TaskRow } from '../pages/makima/components/Tasks'
import { useLoad } from '../pages/makima/lib'
import { makimaApi } from '../pages/makima/makimaApi'
import type { HubEvent, TodayPayload } from '../pages/makima/types'
import '../pages/makima/makima.css'
import { Foco } from './Foco'
import { Frame, useOpenOut } from './Janela'

/** Nome, agente e tela completa de cada tipo. A galeria em Preferências usa a mesma lista. */
export const WIDGET_KINDS: Record<WidgetKind, { title: string; agent: 'makima' | 'kaguya'; href: string }> = {
  dia: { title: 'Meu dia', agent: 'makima', href: '/' },
  agenda: { title: 'Agenda de hoje', agent: 'kaguya', href: '/kaguya/calendario' },
  foco: { title: 'Foco', agent: 'kaguya', href: '/kaguya/foco' },
  habitos: { title: 'Hábitos', agent: 'kaguya', href: '/kaguya/habitos' },
}

/** Um widget fica aberto o dia todo: atualizar pouco poupa o computador. Mexer na janela atualiza na hora. */
const REFRESH_MS = 5 * 60_000
/** Mais que isto vira cobrança; o resto está na tela completa. */
const FEW = 5

export function Widget() {
  const { kind = '', id = '' } = useParams()
  const known = WIDGET_KINDS[kind as WidgetKind]
  const [reveal, setReveal] = useState(false)
  useEffect(() => {
    const read = () => void listWidgets().then((r) => setReveal(r?.widgets.find((w) => w.id === Number(id))?.reveal ?? false), () => {})
    read()
    window.addEventListener('makima:widgets', read)
    return () => window.removeEventListener('makima:widgets', read)
  }, [id])
  if (!known) return <Navigate to="/" replace />
  const flip = () => void revealWidget(Number(id), !reveal).then(() => setReveal(!reveal), () => toast('Não consegui guardar a escolha.', { tone: 'error' }))
  return (
    <Frame agent={known.agent} title={known.title} out={known.href}
      tools={<IconButton icon={reveal ? 'eye' : 'eye-off'} size={16} label={reveal ? 'Esconder itens privados' : 'Mostrar itens privados'} aria-pressed={reveal} onClick={flip} />}>
      {kind === 'foco' ? <Foco discreet={!reveal} /> : <Items kind={kind as 'dia' | 'agenda' | 'habitos'} reveal={reveal} />}
    </Frame>
  )
}

function Items({ kind, reveal }: { kind: 'dia' | 'agenda' | 'habitos'; reveal: boolean }) {
  const { state, retry, refresh } = useLoad<TodayPayload>(() => makimaApi.today())
  const { pending } = usePendingWrites()
  const go = useOpenOut()
  useEffect(() => {
    const timer = setInterval(refresh, REFRESH_MS)
    window.addEventListener('focus', refresh)
    const stop = onOfflineSynced(refresh)
    return () => { clearInterval(timer); window.removeEventListener('focus', refresh); stop() }
  }, [refresh])
  const name = useCallback((item: { title: string; private?: boolean }) => (item.private && !reveal ? 'Item privado' : item.title), [reveal])

  if (state.status === 'loading') return <LoadingState variant="row" count={3} />
  if (state.status === 'error') return <ErrorState onRetry={retry} />
  const today = state.data
  // Uma fonte fora do ar não pode parecer "nada para hoje"
  const broken = today.errors?.some((e) => (kind === 'dia' ? e === 'prioridades' : e === 'agenda' || e === (kind === 'agenda' ? 'kaguya' : 'hábitos')))
  const events = (today.events ?? []).filter((e) => e.day === today.date && (kind === 'habitos' ? e.habit : !e.habit))
  const row = (e: HubEvent) => <AgendaRow key={e.id} item={e} title={name(e)} date={today.date} go={go} refresh={refresh} />
  const rows = kind === 'dia'
    ? (today.priorities ?? []).map((s) => <TaskRow key={s.task_id} step={{ ...s, title: name(s) }} go={go} refresh={refresh} />)
    : events.slice(0, FEW).map(row)
  const extra = kind === 'dia' ? 0 : events.length - FEW
  return (
    <div className="jn-widget">
      <Stale state={state} onRetry={refresh} />
      {pending > 0 && <p className="mk-stale" role="status">{pending === 1 ? '1 registro espera internet.' : `${pending} registros esperam internet.`}</p>}
      {rows.length > 0 ? <ul className="mk-rows">{rows}</ul>
        : <p>{broken ? 'Não consegui ler agora. Tento de novo daqui a pouco.' : { dia: 'Nada pedindo você agora.', agenda: 'Nada marcado para hoje.', habitos: 'Nenhum hábito esperando hoje.' }[kind]}</p>}
      {extra > 0 && <button type="button" className="mk-more" onClick={() => go(WIDGET_KINDS[kind].href)}>Mais {extra}</button>}
    </div>
  )
}
