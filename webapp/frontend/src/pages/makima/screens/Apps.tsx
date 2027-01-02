// Apps (specs 087 e 097): a biblioteca de agentes. Favoritos no topo, os outros por grupo, busca por nome, assunto ou
// ação, em grade ou lista. Não depende do resumo: se `/api/hub/summary` falhar, todos os agentes continuam abrindo
// (só os números somem). Cada cartão traz até dois atalhos (ex.: Flashcards, na Kurisu). Favoritar e ordenar: botão "Opções", pressão prolongada (celular) ou clique direito.

import { useRef, useState } from 'react'
import { Button, IconButton, Modal, Page, SectionHeader, SegmentedControl, toast } from '../../../design'
import { ACTIVE_AGENTS, type AgentInfo } from '../../../design/core/agents'
import { AgentPortrait, favoriteAgents } from '../../../design/ui/AgentPortrait'
import { readJSON } from '../../../design/core/ports'
import { filterCommands } from '../../../design/headless/commands'
import { webStorage } from '../../../design/headless/web'
import { useOpenAgent } from '../../../lib/NavMemoryObserver'
import { openInbox } from '../../../incoming/store'
import { directActions } from '../../../quick/catalog'
import { useQuick } from '../../../quick/QuickProvider'
import { Pins } from '../../../search/Pins'
import { usePins, useSearch } from '../../../search/SearchProvider'
import { useAutoRefresh } from '../hooks'
import { makimaApi } from '../makimaApi'
import { Stale } from '../components/Stale'
import { APP_GROUPS, SHORTCUTS, useLoad, type HomePrefs, type Shortcut } from '../lib'

type Props = { go: (href: string) => void; prefs: HomePrefs; setPrefs: (p: Partial<HomePrefs>) => void }

/** Retratos dos favoritos; tocar abre o agente onde a pessoa parou. */
export function Favorites({ prefs }: Pick<Props, 'prefs'>) {
  const open = useOpenAgent()
  const favorites = favoriteAgents(prefs.favorites)
  return favorites.length ? <div className="mk-favorites">
    {favorites.map(a => <button key={a.id} data-agent={a.id} onClick={() => open(a)}>
      <AgentPortrait agent={a.id} /><strong>{a.name}</strong>
    </button>)}
  </div> : null
}

export function Apps({ go, prefs, setPrefs }: Props) {
  const { state, retry, refresh } = useLoad(() => makimaApi.summary())
  useAutoRefresh(refresh)
  const open = useOpenAgent()
  const panel = useQuick()
  const search = useSearch()
  const pins = usePins()
  const [query, setQuery] = useState('')
  const [selected, select] = useState<AgentInfo>()
  // Pressão prolongada: um timer de 500 ms abre as opções; `held` impede que o clique ao soltar abra o agente.
  const hold = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  const held = useRef(false)
  const hideMoney = readJSON(webStorage, 'ds:prefs:nami', { hide: false }).hide
  const list = prefs.appsView === 'list'

  // A busca é a mesma da paleta Ctrl+K: sem acento e sem diferença de maiúscula.
  const searching = !!query.trim()
  const found = new Set(filterCommands(ACTIVE_AGENTS.map(a => ({ id: a.id, label: a.name, keywords: a.domain })), query).map(c => c.id))
  const actions = searching ? filterCommands(directActions(), query).map(a => ({ ...a, run: () => (a.kind ? panel.open({ kind: a.kind }) : go(a.href!)) })) : []
  const grouped = new Set(APP_GROUPS.flatMap(g => g.ids))
  const groups = [...APP_GROUPS, { label: 'Outros', ids: ACTIVE_AGENTS.map(a => a.id).filter(id => !grouped.has(id)) }]
    .map(g => ({ ...g, agents: g.ids.flatMap(id => ACTIVE_AGENTS.filter(a => a.id === id && found.has(id))) }))
    .filter(g => g.agents.length)

  const ids = favoriteAgents(prefs.favorites).map(a => a.id)
  const index = selected ? ids.indexOf(selected.id) : -1
  /** Segue um atalho: abre o painel Registrar aqui mesmo ou vai para a tela. */
  const follow = (s: Shortcut) => (s.kind ? panel.open({ kind: s.kind }) : go(s.href))
  function favorite(next: string[], message: string) {
    const before = prefs.favorites
    setPrefs({ favorites: next })
    toast(message, { undo: () => setPrefs({ favorites: before }) })
  }
  function move(step: number) {
    const next = [...ids]
    next.splice(index + step, 0, ...next.splice(index, 1))
    favorite(next, 'Ordem dos favoritos mudada')
  }

  const card = (a: AgentInfo) => {
    const stat = state.status === 'ok' && !prefs.discreet && !(a.id === 'nami' && hideMoney) && state.data[a.id]?.stat
    return <div className="mk-agent" key={a.id} data-agent={a.id}>
      <button className="mk-agent-main" aria-label={'Abrir ' + a.name}
        onPointerDown={() => {
          held.current = false
          hold.current = setTimeout(() => { held.current = true; select(a) }, 500)
        }}
        onPointerUp={() => clearTimeout(hold.current)} onPointerCancel={() => clearTimeout(hold.current)}
        onPointerLeave={() => clearTimeout(hold.current)} onContextMenu={e => { e.preventDefault(); select(a) }}
        onClick={e => { if (!held.current || !e.detail) open(a) }}>
        <AgentPortrait agent={a.id} frame={list ? 'avatar' : 'portrait'} loading="lazy" draggable={false} />
        <strong>{a.name}</strong><span>{a.domain}</span>
        {stat && stat.v !== '—' && <small><b>{stat.v}</b> · {stat.k}</small>}
      </button>
      {/* Ficam fora do botão grande: tocar num atalho não abre o agente junto. */}
      {SHORTCUTS[a.id] && <div className="mk-shortcuts" role="group" aria-label={'Atalhos de ' + a.name}>
        {SHORTCUTS[a.id]!.slice(0, 2).map(s => <Button key={s.label} size="sm" icon={s.icon} aria-label={s.long} title={s.long} onClick={() => follow(s)}>{s.label}</Button>)}
      </div>}
      <IconButton icon="more" label={'Opções de ' + a.name} onClick={() => select(a)} />
    </div>
  }

  return <Page><div className="mk-stack">
    {!searching && <Favorites prefs={prefs} />}
    {!searching && pins.list.length > 0 && <section aria-label="Fixados">
      <SectionHeader title="Fixados" />
      <Pins go={go} limit={4} hide={prefs.discreet} />
    </section>}
    <div className="mk-find">
      <input className="mk-search" type="search" aria-label="Buscar agente ou ação" placeholder="Buscar agente ou ação" value={query} onChange={e => setQuery(e.target.value)} />
      <SegmentedControl label="Mostrar em" value={list ? 'list' : 'grid'} onChange={v => setPrefs({ appsView: v })}
        options={[{ value: 'grid', label: 'Grade', icon: 'grid' }, { value: 'list', label: 'Lista', icon: 'list' }]} />
    </div>
    {state.status === 'error' && <Button variant="ghost" onClick={retry}>Não foi possível carregar os números</Button>}
    <Stale state={state} onRetry={refresh} />
    {actions.length > 0 && <section aria-label="Ações">
      <SectionHeader title="Ações" />
      <div className="mk-tools">{actions.map(a => <Button key={a.id} icon={a.icon} onClick={a.run}>{a.label}</Button>)}</div>
    </section>}
    {searching && !groups.length && !actions.length && <p>Nada com esse nome. Tente o assunto, como “filmes” ou “gasto”.</p>}
    {groups.map(g => <section key={g.label} aria-label={g.label}>
      <SectionHeader title={g.label} />
      <div className={'mk-agents' + (list ? ' mk-agents-list' : '')}>{g.agents.map(card)}</div>
    </section>)}
    {!searching && <Button className="mk-agent-add" variant="ghost" icon="pin" onClick={() => search.open()}>Buscar algo para fixar</Button>}
    {!searching && <Button className="mk-agent-add" variant="ghost" icon="bell" onClick={() => go('/avisos')}>Central de Avisos</Button>}
    {!searching && <Button className="mk-agent-add" variant="ghost" icon="inbox" onClick={() => openInbox()}>Guardados</Button>}
    {selected && <Modal title={selected.name} size="sm" onClose={() => select(undefined)}>
      <div className="mk-list">
        {SHORTCUTS[selected.id]?.map(s => <Button key={s.label} icon={s.icon} onClick={() => { select(undefined); follow(s) }}>{s.long}</Button>)}
        {index < 0 && ids.length === 4 ? <p>Remova um dos quatro favoritos para adicionar outro.</p> :
          <Button onClick={() => (index < 0 ? favorite([...ids, selected.id], `${selected.name} entrou nos favoritos`) : favorite(ids.filter(id => id !== selected.id), `${selected.name} saiu dos favoritos`))}>
            {index < 0 ? 'Adicionar aos favoritos' : 'Remover dos favoritos'}
          </Button>}
        {index >= 0 && <>
          <Button disabled={!index} onClick={() => move(-1)}>Mover para a esquerda</Button>
          <Button disabled={index === ids.length - 1} onClick={() => move(1)}>Mover para a direita</Button>
        </>}
      </div>
    </Modal>}
  </div></Page>
}
