// Respostas do Registrar que não gravam nada: buscar em todos os agentes, abrir um agente e o resumo do dia.

import { useEffect, useState } from 'react'
import { Chip, EmptyState, ErrorState, Icon, LoadingState, type IconName } from '../design'
import { ACTIVE_AGENTS } from '../design/core/agents'
import { makimaApi } from '../pages/makima/makimaApi'
import type { TodayPayload } from '../pages/makima/types'
import { searchApi, type SearchHit } from '../search/searchApi'
import { hidesMoney } from './actions'

type Go = (href: string) => void
interface Row { id: string; label: string; hint?: string; icon: IconName; href: string }

/** Lista de destinos: tocar abre. */
function Rows({ rows, go }: { rows: Row[]; go: Go }) {
  return rows.map((r) => (
    <button type="button" className="qk-go" key={r.id} onClick={() => go(r.href)}>
      <span className="qk-lead"><Icon name={r.icon} size={18} /></span><span className="qk-tx"><b>{r.label}</b>{r.hint && <small>{r.hint}</small>}</span>
    </button>
  ))
}

/** Carrega uma vez por `key`; a resposta de um pedido antigo é ignorada. */
function useOnce<T>(load: () => Promise<T>, key: string) {
  const [state, setState] = useState<{ data?: T; failed?: boolean }>({})
  const [tries, setTries] = useState(0)
  useEffect(() => {
    let active = true
    setState({})
    load().then((data) => { if (active) setState({ data }) }, () => { if (active) setState({ failed: true }) })
    return () => { active = false }
    // `load` muda a cada desenho; quem diz se o pedido é outro é `key`
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, tries])
  return { ...state, retry: () => setTries((n) => n + 1) }
}

function Search({ q, go }: { q: string; go: Go }) {
  const { data, failed, retry } = useOnce(() => searchApi.search(q), q)
  const [group, setGroup] = useState('')
  if (q.length < 2) return <p className="qk-hint">Escreva o que procurar depois de /buscar.</p>
  if (failed) return <ErrorState onRetry={retry} />
  if (!data) return <LoadingState variant="row" count={3} label="Procurando…" />
  // Uma parte fora do ar não pode parecer "não existe".
  const partial = data.errors.length > 0 && <p className="qk-hint" role="status">Não consegui procurar em: {data.errors.join(', ')}.</p>
  if (!data.results.length) return partial || <EmptyState icon="search" title="Nada encontrado" hint="Tente outra palavra." />
  const groups = [...new Set(data.results.map((h) => h.group))]
  const hide = hidesMoney()
  // O valor vem no fim do nome do lançamento ("Mercado · R$ 45").
  const label = (h: SearchHit) => (hide && h.agent === 'nami' ? h.label.replace(/ · R\$.*$/, '') : h.label)
  // Outra busca pode não ter o grupo escolhido antes: aí vale "todos".
  const shown = data.results.filter((h) => !groups.includes(group) || h.group === group)
  return <>
    {groups.length > 1 && <div className="qk-strip" role="group" aria-label="Filtrar por tipo">
      {groups.map((g) => <Chip key={g} on={g === group} aria-pressed={g === group} onClick={() => setGroup(g === group ? '' : g)}>{g}</Chip>)}
    </div>}
    <Rows go={go} rows={shown.map((h) => ({ id: h.id, label: label(h), hint: h.context ? `${h.group} · ${h.context}` : h.group, icon: h.icon, href: h.href }))} />
    {partial}
  </>
}

/** Sem acento e minúsculo, para "abrir finanças" achar "Finanças". */
const plain = (s: string) => s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase()
const PLACES: Row[] = [
  { id: 'today', label: 'Hoje', icon: 'sun', href: '/#hoje' }, { id: 'chat', label: 'Chat', icon: 'journal', href: '/#conversar' },
  { id: 'avisos', label: 'Avisos', icon: 'bell', href: '/avisos' },
  ...ACTIVE_AGENTS.map((a) => ({ id: a.id, label: a.name, hint: a.domain, icon: 'right' as const, href: a.route })),
]
/** Telas que combinam com o que a pessoa escreveu. */
export function placesFor(q: string): Row[] {
  const want = plain(q)
  return PLACES.filter((p) => plain(`${p.label} ${p.hint ?? ''}`).includes(want))
}

/** Resumo curto: até três compromissos e até três prioridades. */
function rowsOf(t: TodayPayload): Row[] {
  const events = (t.events ?? []).filter((e) => e.day === t.date && !e.overdue).slice(0, 3)
    .map((e) => ({ id: `e${e.id}`, label: e.title, hint: e.time || 'hoje', icon: 'calendar' as const, href: e.href }))
  const steps = (t.priorities ?? []).filter((s) => !events.some((e) => e.label === s.title)).slice(0, 3)
    .map((s) => ({ id: `s${s.task_id}`, label: s.title, hint: 'prioridade', icon: 'task' as const, href: `/kaguya/tarefa/${s.task_id}` }))
  return [...events, ...steps]
}

function Today({ go }: { go: Go }) {
  const { data, failed, retry } = useOnce(() => makimaApi.today(), 'today')
  if (failed) return <ErrorState onRetry={retry} />
  if (!data) return <LoadingState variant="row" count={3} label="Vendo o seu dia…" />
  const rows = rowsOf(data)
  return rows.length ? <Rows rows={rows} go={go} /> : <EmptyState icon="sun" title="Nada marcado para hoje" />
}

export function Answer({ fields, go }: { fields: Record<string, unknown>; go: Go }) {
  const q = String(fields.q ?? '')
  if (fields.do === 'today') return <Today go={go} />
  if (fields.do === 'search') return <Search q={q} go={go} />
  const places = placesFor(q)
  return places.length ? <Rows rows={places} go={go} /> : <EmptyState icon="search" title="Não conheço esse agente" hint="Tente /abrir nami." />
}
