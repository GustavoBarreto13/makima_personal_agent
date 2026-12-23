// Navegação complementar do Caderno: tudo o que morava na barra lateral de antes (telas, espaços, sincronização, tema,
// preferências e troca de agente). Abre pelo nome "Kurisu", por cima do explorador, que continua montado embaixo.

import { useEffect, useRef, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import { AgentSwitcher, BackToMakima, Icon, IconButton, SegmentedControl, ThemeToggle, useShellSide, type IconName } from '../../../../design'
import type { SpaceChoice } from '../../types'
import { useKurisu } from '../../context'
import { SyncChip } from '../SyncChip'

interface Props {
  spaces: { value: SpaceChoice; label: string; icon: IconName }[]
  onSpace: (space: SpaceChoice) => void
  onClose: () => void
}

export function KurisuMenu({ spaces, onSpace, onClose }: Props) {
  const k = useKurisu()
  const side = useShellSide()
  const navigate = useNavigate()
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => { box.current?.querySelector('button')?.focus() }, [])
  const { view, filter, review } = k.route
  // `stay`: o destino aparece na própria lateral, então no celular a gaveta continua aberta.
  const item = (label: string, icon: IconName, run: () => void, opts: { current?: boolean; count?: number; stay?: boolean; sub?: boolean; end?: ReactNode } = {}) => (
    <button type="button" className="ds-nav-item kr-x-nav" data-sub={opts.sub ? '' : undefined} aria-current={opts.current ? 'page' : undefined}
      onClick={() => { onClose(); run(); if (!opts.stay) side.closeDrawer() }}>
      <Icon name={icon} size={16} /><span className="kr-x-name">{label}</span>
      {!!opts.count && <span className="ds-cnt">{opts.count}</span>}
    </button>
  )
  const list = k.mode === 'search' && !k.legacyNav
  return (
    <div ref={box} className="kr-x-menu" onKeyDown={(e) => { if (e.key === 'Escape') { e.stopPropagation(); e.nativeEvent.stopImmediatePropagation(); onClose() } }}>
      <nav aria-label="Navegação do Caderno">
        {item('Início', 'home', () => k.goto('home'), { current: view === 'home' })}
        {item('Hoje', 'calendar', () => void k.openDaily())}
        {item('Todas as notas', 'journal', () => k.pickFilter({ kind: 'all' }, 'search'), { stay: true, count: k.tree?.counts.all, current: list && filter.kind === 'all' })}
        {item('Fixadas', 'pin', () => k.pickFilter({ kind: 'pinned' }, 'search'), { stay: true, current: list && filter.kind === 'pinned' })}
        {k.prefs.space !== 'work' && item('Raiz', 'page', () => k.pickFilter({ kind: 'root' }, 'search'), { stay: true, count: k.tree?.counts.root, current: list && filter.kind === 'root' })}
        {item('Flashcards', 'cards', () => k.goto('cards'), { current: view === 'cards' && !review })}
        {view === 'cards' && item('Começar leve', 'review', () => k.goto({ view: 'cards', review: 'low_energy', filter: { kind: 'all' } }), { sub: true, current: review === 'low_energy' })}
        {item('Grafo', 'graph', () => k.goto('graph'), { current: view === 'graph' })}
        {item('Estatísticas', 'stats', () => k.goto('stats'), { current: view === 'stats' })}
        {item('Lixeira', 'archive', () => k.goto('trash'), { current: view === 'trash', count: k.tree?.counts.trash })}
        {item('Buscar e comandos…', 'search', side.openPalette)}
        {item('Modelos…', 'template', k.newFromTemplate)}
        {item('Desfazer ações recentes…', 'undo', k.openUndo)}
        {item('Sincronização…', 'refresh', k.openSync)}
      </nav>
      <div className="kr-x-menu-foot">
        <SyncChip onOpen={() => { onClose(); k.openSync(); side.closeDrawer() }} />
        <SegmentedControl label="Espaço do Caderno" className="ds-seg-compact" value={k.prefs.space} options={spaces} onChange={onSpace} />
        <div className="ds-back-row"><BackToMakima onGo={(r) => navigate(r)} /><AgentSwitcher currentId="kurisu" onGo={(r) => navigate(r)} /></div>
        <div className="ds-foot-row"><ThemeToggle /><IconButton icon="prefs" label="Preferências" onClick={() => { onClose(); side.openPreferences() }} />{side.extras}</div>
      </div>
    </div>
  )
}
