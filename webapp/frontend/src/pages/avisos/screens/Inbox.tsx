// Lista de avisos + leitura: Notificações e Newsletters (cada uma com Não lidas · Lidas) e Arquivadas (as duas juntas).
// Desktop largo: duas colunas (lista à esquerda, leitura à direita). Celular: a lista, e o aviso abre em tela cheia.
// Todas as ações são otimistas e têm Desfazer; o sino e a navegação recontam pelo evento `avisos:changed`.

import { Fragment, useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Button, confirm, EmptyState, ErrorState, FilterBar, FilterGroup, FilterSplit, LoadingState, SegmentedControl, toast, todayISO, useFilterPanel, useHotkeys,
  type ReaderPrefs,
} from '../../../design'
import { Guard } from '../../../native/AreaLock'
import { parseDeepLink } from '../../../lib/deepLink'
import { Reader } from '../components/Reader'
import { NoticeRow } from '../components/NoticeRow'
import { agentOf, groupByDay, hasReadFilter, type Route } from '../lib'
import { AVISOS_CHANGED, avisosApi, notifyChanged } from '../notificationsApi'
import { makimaApi } from '../../makima/makimaApi'
import type { ListView, Notice, ReadFilter } from '../types'
import { pluralize } from '../../../design/core/format'

// Texto do estado vazio (ícone, título e dica) de cada aba/filtro.
type EmptyCopy = { icon: 'inbox' | 'mail' | 'archive'; title: string; hint: string }

const EMPTY: Record<ListView, Record<ReadFilter, EmptyCopy>> = {
  notifications: {
    unread: { icon: 'inbox', title: 'Tudo lido', hint: 'Nenhuma notificação nova. Quando um agente mandar algo, aparece aqui.' },
    read: { icon: 'inbox', title: 'Nada lido ainda', hint: 'As notificações que você abrir ficam guardadas aqui.' },
  },
  newsletters: {
    unread: { icon: 'mail', title: 'Nenhuma newsletter nova', hint: 'As newsletters que a Lucy encontrar na caixa de entrada chegam aqui, prontas para ler.' },
    read: { icon: 'mail', title: 'Nenhuma newsletter lida', hint: 'As edições que você abrir ficam guardadas aqui.' },
  },
  archived: {
    unread: { icon: 'archive', title: 'Arquivo vazio', hint: 'O que você arquivar (notificações e newsletters) fica guardado aqui.' },
    read: { icon: 'archive', title: 'Arquivo vazio', hint: 'O que você arquivar (notificações e newsletters) fica guardado aqui.' },
  },
}

// Opções do seletor Não lidas · Lidas.
const READ_OPTIONS = [{ value: 'unread' as const, label: 'Não lidas' }, { value: 'read' as const, label: 'Lidas' }]

export interface InboxProps {
  view: ListView
  /** Não lidas ou Lidas (só vale em Notificações e Newsletters). */
  filter: ReadFilter
  selectedId: number | undefined
  /** `replace` troca a entrada do histórico em vez de empilhar (usado ao corrigir a aba de um link curto). */
  goto: (route: Route, replace?: boolean) => void
  /** Muda quando algo de fora (ex.: "marcar tudo como lido") pede para recarregar a lista. */
  rev: number
  prefs: ReaderPrefs
  onPrefs: (patch: Partial<ReaderPrefs>) => void
}

/** Tela principal da Central de Avisos: lista (com filtros e paginação) e painel de leitura do aviso aberto. */
export function Inbox({ view, filter, selectedId, goto, rev, prefs, onPrefs }: InboxProps) {
  const navigate = useNavigate()  // navegação do roteador (abrir o agente ou a conversa)
  // items: avisos já carregados na lista (cresce ao paginar).
  const [items, setItems] = useState<Notice[]>([])
  // Paginação por cursor: `cursor` é o id a partir do qual buscar mais (null = acabou); `more` = carregando mais.
  const [cursor, setCursor] = useState<number | null>(null)
  const [state, setState] = useState<'loading' | 'ready' | 'error'>('loading')
  const [more, setMore] = useState(false)
  const [picked, setPicked] = useState<string[]>([])                   // agentes marcados no painel (nenhum = todos)
  const [deciding, setDeciding] = useState(false)                      // só os que esperam uma resposta
  const [decisions, setDecisions] = useState<Notice[]>([])
  const [older, setOlder] = useState<Record<number, Notice[]>>({})      // avisos mais antigos do mesmo assunto, já abertos
  const [detail, setDetail] = useState<Notice | null>(null)             // aviso aberto, com o texto inteiro
  // "Hoje" calculado uma vez; vem do helper do DS, que usa o fuso local (UTC-3) e não toISOString().
  const today = useMemo(() => todayISO(), [])

  // Em Arquivadas não há filtro de leitura; nas outras abas o par Não lidas · Lidas manda para o servidor.
  const readOpts = useMemo(() => ({
    ...(view === 'notifications' && { group: true }), ...(deciding ? { state: 'decision' as const } : hasReadFilter(view) ? { read: filter === 'read' } : {}),
  }), [view, filter, deciding])

  // Carrega a primeira página. Se já havia lista na tela, não volta para "carregando" (evita piscar ao recarregar).
  const load = useCallback(async () => {
    setState((s) => (s === 'ready' ? s : 'loading'))
    try {
      const page = await avisosApi.list(view, readOpts)
      setItems(page.items)
      setOlder({})
      setCursor(page.next_cursor)
      setState('ready')
    } catch {
      setState('error')
    }
  }, [view, readOpts])

  // Até três que esperam uma resposta ficam no topo das não lidas. Sem eles a lista continua inteira.
  const asking = view === 'notifications' && filter === 'unread' && !deciding
  useEffect(() => {
    if (!asking) { setDecisions([]); return }
    let live = true
    const read = () => void avisosApi.list('notifications', { state: 'decision', limit: 3, group: true }).then((p) => { if (live) setDecisions(p.items) }, () => {})
    read()
    window.addEventListener(AVISOS_CHANGED, read)
    return () => { live = false; window.removeEventListener(AVISOS_CHANGED, read) }
  }, [asking, rev])
  // Abre ou recolhe os avisos mais antigos do mesmo assunto.
  const toggleOlder = async (n: Notice) => {
    if (older[n.id]) { setOlder(({ [n.id]: _, ...rest }) => rest); return }
    try {
      const page = await avisosApi.list(view, { ...readOpts, group: false, subject: n.subject! })
      setOlder((cur) => ({ ...cur, [n.id]: page.items.filter((x) => x.id < n.id) }))
    } catch { toast('Não consegui abrir os outros avisos.', { tone: 'error' }) }
  }

  // Trocar de aba ou de Não lidas/Lidas limpa os filtros.
  useEffect(() => { setPicked([]); setDeciding(false) }, [view, filter])
  useEffect(() => { void load() }, [load, rev])

  // Próxima página; ignora ids repetidos (um aviso novo pode ter deslocado a paginação).
  const loadMore = async () => {
    if (!cursor) return
    setMore(true)
    try {
      const page = await avisosApi.list(view, { ...readOpts, cursor })
      setItems((cur) => [...cur, ...page.items.filter((p) => !cur.some((c) => c.id === p.id))])
      setCursor(page.next_cursor)
    } catch {
      toast('Não consegui carregar mais avisos.', { tone: 'error' })
    } finally {
      setMore(false)
    }
  }

  // Atualização otimista: muda o aviso na lista e no painel de leitura sem esperar o servidor.
  const patchLocal = useCallback((id: number, patch: Partial<Notice>) => {
    const change = (list: Notice[]) => list.map((n) => (n.id === id ? { ...n, ...patch } : n))
    setItems(change)
    setOlder((cur) => Object.fromEntries(Object.entries(cur).map(([k, list]) => [k, change(list)])))
    setDetail((d) => (d && d.id === id ? { ...d, ...patch } : d))
  }, [])

  // Abrir um aviso: busca o texto inteiro e marca como lido.
  useEffect(() => {
    if (!selectedId) { setDetail(null); return }
    let alive = true
    setDetail((d) => (d && d.id === selectedId ? d : null))
    avisosApi.get(selectedId).then((full) => {
      if (!alive) return
      // Link curto (#ler/<id>) não sabe a aba: se for newsletter, corrige para o espaço certo.
      if (full.kind === 'newsletter' && view === 'notifications') { goto({ view: 'newsletters', filter: 'unread', id: full.id }, true); return }
      if (full.read) { setDetail(full); return }
      const now = new Date().toISOString()
      setDetail({ ...full, read: true, read_at: now })
      patchLocal(full.id, { read: true, read_at: now })
      avisosApi.setState(full.id, { read: true }).then(notifyChanged).catch(() => { /* a leitura não falha por isso */ })
    }).catch(() => { if (alive) toast('Não encontrei esse aviso.', { tone: 'error' }) })
    return () => { alive = false }
  }, [selectedId, patchLocal, view, goto])

  // Alterna lido/não lido: aplica na hora e (mais abaixo, no catch) desfaz se o servidor recusar.
  const toggleRead = useCallback(async (n: Notice) => {
    const read = !n.read
    patchLocal(n.id, { read, read_at: read ? new Date().toISOString() : null })
    try {
      await avisosApi.setState(n.id, { read })
      notifyChanged()
    } catch {
      patchLocal(n.id, { read: n.read, read_at: n.read_at })
      toast('Não consegui atualizar o aviso.', { tone: 'error' })
    }
  }, [patchLocal])

  // Arquivar/desarquivar: tira da lista na hora, avisa com Desfazer e recarrega se o servidor recusar.
  const toggleArchive = useCallback(async (n: Notice) => {
    const archived = !n.archived
    // Sai da lista atual (Arquivadas ↔ as demais) e, se estava aberto, volta para a lista.
    setItems((cur) => cur.filter((x) => x.id !== n.id))
    setDecisions((cur) => cur.filter((x) => x.id !== n.id))
    setOlder((cur) => Object.fromEntries(Object.entries(cur).map(([k, list]) => [k, list.filter((x) => x.id !== n.id)])))
    // Atrás deste havia outros do mesmo assunto: o mais novo deles toma o lugar.
    if (n.more) void load()
    if (selectedId === n.id) goto({ view, filter })
    try {
      await avisosApi.setState(n.id, { archived })
      notifyChanged()
      toast(archived ? 'Aviso arquivado.' : 'Aviso desarquivado.', {
        undo: () => { void avisosApi.setState(n.id, { archived: !archived }).then(() => { notifyChanged(); void load() }) },
      })
    } catch {
      void load()
      toast('Não consegui arquivar.', { tone: 'error' })
    }
  }, [filter, goto, load, selectedId, view])

  // Arquiva em lote todos os avisos já lidos desta aba; o Desfazer devolve exatamente os ids arquivados.
  const archiveRead = async () => {
    try {
      const { ids, count } = await avisosApi.bulk({ action: 'archive_read', view })
      if (!count) { toast('Nenhum aviso lido para arquivar.'); return }
      notifyChanged()
      void load()
      toast(`${count} ${count === 1 ? 'aviso arquivado' : 'avisos arquivados'}.`, {
        undo: () => { void avisosApi.bulk({ action: 'unarchive', ids }).then(() => { notifyChanged(); void load() }) },
      })
    } catch {
      toast('Não consegui arquivar os lidos.', { tone: 'error' })
    }
  }

  // Oculta a newsletter do remetente (continua inscrito no e-mail). Só vale para avisos que têm remetente.
  const hideSender = async (n: Notice) => {
    if (n.sender_id === null) return
    const senderId = n.sender_id
    const ok = await confirm({
      title: 'Ocultar esta newsletter?',
      body: 'Ela deixa de aparecer na central. Você continua inscrito no e-mail; para sair de vez, use Descadastrar.',
      confirmLabel: 'Ocultar',
    })
    if (!ok) return
    try {
      await avisosApi.hideSender(senderId)
      setItems((cur) => cur.filter((x) => x.sender_id !== senderId))
      goto({ view, filter })
      notifyChanged()
      toast('Newsletter oculta.', { undo: () => { void avisosApi.unhideSender(senderId).then(() => void load()) } })
    } catch {
      toast('Não consegui ocultar.', { tone: 'error' })
    }
  }

  // Pede o descadastro ao remetente; se ele exigir um passo manual, abre o link (mailto ou página) para o usuário concluir.
  const unsubscribe = async (n: Notice) => {
    if (n.sender_id === null) return
    const senderId = n.sender_id
    const ok = await confirm({
      title: 'Descadastrar desta newsletter?',
      body: 'A Makima pede o descadastro ao remetente e oculta as edições daqui. Se ele exigir um passo manual, abro o link para você concluir.',
      confirmLabel: 'Descadastrar',
      danger: true,
    })
    if (!ok) return
    try {
      const res = await avisosApi.unsubscribe(senderId)
      setItems((cur) => cur.filter((x) => x.sender_id !== senderId))
      goto({ view, filter })
      notifyChanged()
      toast(res.message)
      if (res.action === 'open' && res.url) {
        if (res.url.startsWith('mailto:')) window.location.href = res.url
        else window.open(res.url, '_blank', 'noopener,noreferrer')
      }
    } catch {
      toast('Não consegui descadastrar.', { tone: 'error' })
    }
  }

  // passes: o aviso é de um agente marcado? · visible: lista após esse filtro · agents: agentes presentes (viram opções)
  // · groups: visíveis agrupados por dia. O que já está em destaque no topo não se repete na lista.
  const passes = useCallback((n: Notice) => !picked.length || picked.includes(n.agent), [picked])
  const waiting = useMemo(() => decisions.filter(passes), [decisions, passes])
  const visible = useMemo(() => items.filter((n) => passes(n) && !decisions.some((d) => d.id === n.id)), [items, passes, decisions])
  const agents = useMemo(() => [...new Set(items.map((n) => n.agent))], [items])
  const groups = useMemo(() => groupByDay(visible, today), [visible, today])

  // Atalhos j/k: vai ao aviso seguinte/anterior sem passar das pontas; sem seleção começa no primeiro (ou último).
  const move = useCallback((step: 1 | -1) => {
    if (!visible.length) return
    const i = visible.findIndex((n) => n.id === selectedId)
    const target = i === -1 ? (step === 1 ? 0 : visible.length - 1) : Math.min(Math.max(i + step, 0), visible.length - 1)
    goto({ view, filter, id: visible[target].id })
  }, [filter, goto, selectedId, view, visible])

  // Aviso "atual" para os atalhos: o detalhe já carregado ou, enquanto carrega, o da lista.
  const current = detail ?? visible.find((n) => n.id === selectedId) ?? null
  useHotkeys([
    { keys: 'j', handler: () => move(1) },
    { keys: 'k', handler: () => move(-1) },
    { keys: 'e', handler: () => { if (current) void toggleArchive(current) } },
    { keys: 'u', handler: () => { if (current) void toggleRead(current) } },
  ])

  // Spec 082: "Conversar sobre isso" abre o chat da Makima numa conversa dedicada ao aviso (#conversar/aviso-<id>).
  // Newsletter não tem conversa: não foi a Makima quem a escreveu.
  const [chatExists, setChatExists] = useState(false)
  const detailId = detail?.id
  useEffect(() => {
    setChatExists(false)
    if (detailId === undefined) return
    let vivo = true
    makimaApi.chatThreadStatus(detailId).then((r) => { if (vivo) setChatExists(r.exists) }).catch(() => undefined)
    return () => { vivo = false }
  }, [detailId])
  const openChat = (n: Notice) => (n.kind === 'newsletter' ? null : () => navigate(`/#conversar/aviso-${n.id}`))

  // Devolve a ação "abrir no agente" (só se o aviso tem link interno válido) ou null para esconder o botão.
  const openAgent = (n: Notice) => {
    const path = n.link ? parseDeepLink(n.link) : null
    return path ? () => navigate(path) : null
  }

  // ── painel de filtros ──
  const panel = useFilterPanel('avisos', 1080) // lista + leitura já ocupam duas colunas: só cabe uma terceira em tela larga
  const nameOf = (agent: string) => agentOf(agent)?.name ?? agent
  const canDecide = view === 'notifications' && filter === 'unread'
  // Troca os filtros e oferece voltar aos de antes.
  const change = (next: { picked?: string[]; deciding?: boolean }, message: string) => {
    if (next.picked) setPicked(next.picked)
    if (next.deciding !== undefined) setDeciding(next.deciding)
    toast(message, { undo: () => { setPicked(picked); setDeciding(deciding) } })
  }
  const chips = [
    ...picked.map((a) => ({ key: a, label: nameOf(a), onRemove: () => change({ picked: picked.filter((x) => x !== a) }, `Filtro “${nameOf(a)}” removido.`) })),
    ...(deciding ? [{ key: 'decision', label: 'Para decidir', onRemove: () => change({ deciding: false }, 'Filtro “Para decidir” removido.') }] : []),
  ]
  const clearFilters = () => change({ picked: [], deciding: false }, 'Filtros limpos.')
  // Com mais páginas no servidor a tela não sabe o total: melhor não mostrar número a mostrar um errado.
  const shown = visible.length + waiting.length
  const options = [...new Set([...agents, ...picked])].map((a) => ({ value: a, label: nameOf(a), count: cursor ? undefined : items.filter((n) => n.agent === a).length }))
  const filterable = options.length > 1 || canDecide

  const row = (n: Notice): ReactNode => (
    <Fragment key={n.id}>
      <NoticeRow
        notice={n}
        selected={n.id === selectedId}
        onOpen={() => goto({ view, filter, id: n.id })}
        onToggleRead={() => void toggleRead(n)}
        onToggleArchive={() => void toggleArchive(n)}
        onMore={n.subject ? () => void toggleOlder(n) : undefined}
        opened={!!older[n.id]}
      />
      {older[n.id]?.map((o) => row({ ...o, more: 0 }))}
    </Fragment>
  )

  return (
    <FilterSplit
      panel={filterable ? panel : { ...panel, open: false }} action={cursor ? 'Ver avisos' : `Ver ${pluralize(shown, 'aviso', 'avisos')}`}
      filters={(
        <>
          {options.length > 1 && <FilterGroup label="Agente" startOpen options={options} selected={picked} onToggle={(a) => setPicked(picked.includes(a) ? picked.filter((x) => x !== a) : [...picked, a])} />}
          {canDecide && <FilterGroup label="Mostrar" startOpen options={[{ value: 'decision', label: 'Para decidir' }]} selected={deciding ? ['decision'] : []} onToggle={() => setDeciding(!deciding)} />}
        </>
      )}
    >
    <div className={`av-split${selectedId ? ' av-has-sel' : ''}`}>
      <section className="av-list" aria-label="Avisos">
        {hasReadFilter(view) && (
          <div className="av-filters">
            <SegmentedControl
              label="Filtrar por leitura"
              value={filter}
              options={READ_OPTIONS}
              onChange={(next) => goto({ view, filter: next })}
            />
            {filter === 'read' && <Button size="sm" icon="archive" onClick={() => void archiveRead()}>Arquivar lidas</Button>}
          </div>
        )}
        {filterable && <FilterBar panel={panel} chips={chips} count={state === 'ready' && !cursor && shown > 0 ? pluralize(shown, 'aviso', 'avisos') : undefined} onClear={clearFilters} />}
        {state === 'loading' && <LoadingState variant="row" count={6} />}
        {state === 'error' && <ErrorState onRetry={() => void load()} />}
        {state === 'ready' && waiting.length > 0 && (
          <div className="av-day">
            <h3 className="av-day-h ds-mono">Esperando você</h3>
            <ul className="av-rows">{waiting.map(row)}</ul>
          </div>
        )}
        {state === 'ready' && shown === 0 && chips.length > 0 && (
          <EmptyState icon="filter" title="Os filtros esconderam tudo" hint="Tire um deles ou limpe para ver os avisos de novo." action={<Button onClick={clearFilters}>Limpar filtros</Button>} />
        )}
        {state === 'ready' && shown === 0 && !chips.length && <EmptyState icon={EMPTY[view][filter].icon} title={EMPTY[view][filter].title} hint={EMPTY[view][filter].hint} />}
        {state === 'ready' && groups.map((g) => (
          <div key={g.key} className="av-day">
            <h3 className="av-day-h ds-mono">{g.label}</h3>
            <ul className="av-rows">
              {g.items.map(row)}
            </ul>
          </div>
        ))}
        {state === 'ready' && cursor && (
          <div className="av-more"><Button onClick={() => void loadMore()} disabled={more}>{more ? 'Carregando…' : 'Carregar mais'}</Button></div>
        )}
      </section>

      <section className="av-pane" aria-label="Leitura">
        {detail
          ? (
            <Guard key={detail.id} agent={detail.agent} onCancel={() => goto({ view, filter })}><Reader
              notice={detail}
              prefs={prefs}
              onPrefs={onPrefs}
              onBack={() => goto({ view, filter })}
              onToggleRead={() => void toggleRead(detail)}
              onToggleArchive={() => void toggleArchive(detail)}
              onOpenAgent={openAgent(detail)}
              onChat={openChat(detail)}
              chatExists={chatExists}
              onHideSender={() => void hideSender(detail)}
              onUnsubscribe={() => void unsubscribe(detail)}
            /></Guard>
          )
          : selectedId
            ? <LoadingState variant="row" count={3} />
            : <EmptyState icon="inbox" title="Escolha um aviso" hint="O texto inteiro aparece aqui, no papel e na fonte que você preferir." />}
      </section>
    </div>
    </FilterSplit>
  )
}
