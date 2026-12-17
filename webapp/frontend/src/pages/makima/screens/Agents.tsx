// Aba Agentes (spec 087, história 2): favoritos no topo, galeria com retratos grandes, busca por nome ou
// domínio e ações rápidas. A galeria não depende do resumo: se `/api/hub/summary` falhar, todos os agentes
// continuam abrindo (só os números somem). Ações rápidas: pressão prolongada (celular), clique direito,
// ou o botão "Opções" visível (teclado e leitores de tela).

import { useRef, useState } from 'react'
import { Button, Modal, Page, SectionHeader } from '../../../design'
import { ACTIVE_AGENTS, type AgentInfo } from '../../../design/core/agents'
import { AgentPortrait, favoriteAgents } from '../../../design/ui/AgentPortrait'
import { readJSON } from '../../../design/core/ports'
import { webStorage } from '../../../design/headless/web'
import { makimaApi } from '../makimaApi'
import { QUICK_ACTIONS, useLoad, type HomePrefs } from '../lib'

type Props = { go: (href: string) => void; prefs: HomePrefs; setPrefs: (p: Partial<HomePrefs>) => void }

export function Favorites({ prefs, go }: Pick<Props, 'prefs' | 'go'>) {
  const favorites = favoriteAgents(prefs.favorites)
  return favorites.length ? <div className="mk-favorites">
    {favorites.map(a => <button key={a.id} data-agent={a.id} onClick={() => go(a.route)}>
      <AgentPortrait agent={a.id} /><strong>{a.name}</strong>
    </button>)}
  </div> : null
}

export function Agents({ go, prefs, setPrefs }: Props) {
  const { state, retry } = useLoad(() => makimaApi.summary())
  const [query, setQuery] = useState('')
  const [selected, select] = useState<AgentInfo>()
  // Pressão prolongada: um timer de 500 ms abre as opções; `held` impede que o clique ao soltar abra o agente.
  const hold = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  const held = useRef(false)
  const hideMoney = readJSON(webStorage, 'ds:prefs:nami', { hide: false }).hide
  const ids = favoriteAgents(prefs.favorites).map(a => a.id)
  const match = (value: string) => value.toLowerCase().includes(query.trim().toLowerCase())
  const agents = ACTIVE_AGENTS.filter(a => match(a.name + ' ' + a.domain))
  const index = selected ? ids.indexOf(selected.id) : -1
  const quick = selected && QUICK_ACTIONS[selected.id]
  function move(step: number) {
    const favorites = [...ids]
    favorites.splice(index + step, 0, ...favorites.splice(index, 1))
    setPrefs({ favorites })
  }
  return <Page><div className="mk-stack">
    <Favorites prefs={prefs} go={go} />
    <SectionHeader title="Especialistas" action={<Button variant="ghost" onClick={() => go('/avisos')}>Central de Avisos</Button>} />
    <input className="mk-search" type="search" aria-label="Buscar por nome ou domínio" placeholder="Buscar por nome ou domínio" value={query} onChange={e => setQuery(e.target.value)} />
    {state.status === 'error' && <Button variant="ghost" onClick={retry}>Não foi possível carregar os números</Button>}
    {!agents.length && <p>Nenhum agente encontrado.</p>}
    <div className="mk-agents">
      {agents.map(a => {
        const stat = state.status === 'ok' && !prefs.discreet && !(a.id === 'nami' && hideMoney) && state.data[a.id]?.stat
        return <div className="mk-agent" key={a.id} data-agent={a.id}>
          <button className="mk-agent-main" aria-label={'Abrir ' + a.name}
            onPointerDown={() => {
              held.current = false
              hold.current = setTimeout(() => { held.current = true; select(a) }, 500)
            }}
            onPointerUp={() => clearTimeout(hold.current)} onPointerCancel={() => clearTimeout(hold.current)}
            onPointerLeave={() => clearTimeout(hold.current)} onContextMenu={e => { e.preventDefault(); select(a) }}
            onClick={e => { if (!held.current || !e.detail) go(a.route) }}>
            <AgentPortrait agent={a.id} frame="portrait" loading="lazy" draggable={false} />
            <strong>{a.name}</strong><span>{a.domain}</span>
            {stat && stat.v !== '—' && <small><b>{stat.v}</b> · {stat.k}</small>}
          </button>
          <Button size="sm" variant="ghost" icon="prefs" onClick={() => select(a)} aria-label={'Opções de ' + a.name}>Opções</Button>
        </div>
      })}
    </div>
    {selected && <Modal title={selected.name} size="sm" onClose={() => select(undefined)}>
      <div className="mk-list">
        {quick && <Button onClick={() => go(quick.href)}>{quick.long}</Button>}
        {index < 0 && ids.length === 4 ? <p>Remova um dos quatro favoritos para adicionar outro.</p> :
          <Button onClick={() => setPrefs({ favorites: index < 0 ? [...ids, selected.id] : ids.filter(id => id !== selected.id) })}>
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
