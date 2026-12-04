// Navegação do Caderno: PASTAS são o caminho principal, #tags ficam abaixo, recolhidas por padrão se vazias.
// Clicar numa pasta ou tag filtra a coluna de notas; as pastas aninhadas abrem e fecham.

import { useState, type CSSProperties } from 'react'
import { Icon, type IconName } from '../../../design'
import { useKurisu } from '../context'
import { sameFilter } from '../lib/routes'
import type { NoteFilter, TreeNode } from '../types'

interface Props {
  filter: NoteFilter
  onPick: (f: NoteFilter) => void
}

export function FolderTree({ filter, onPick }: Props) {
  const k = useKurisu()
  const [collapsed, setCollapsed] = useState<Set<string>>(() => new Set())
  const [tagsOpen, setTagsOpen] = useState(true)
  const tree = k.tree
  const toggle = (key: string) => setCollapsed((cur) => { const n = new Set(cur); if (n.has(key)) n.delete(key); else n.add(key); return n })

  return (
    <nav className="kr-tree" aria-label="Pastas e tags">
      <ul>
        <li><Row label="Todas as notas" icon="list" count={tree?.counts.all} current={sameFilter(filter, { kind: 'all' })} onClick={() => onPick({ kind: 'all' })} /></li>
        <li><Row label="Fixadas" icon="pin" current={sameFilter(filter, { kind: 'pinned' })} onClick={() => onPick({ kind: 'pinned' })} /></li>
      </ul>

      <p className="kr-tree-title ds-mono">Pastas</p>
      <ul>
        {tree?.folders.map((n) => (
          <Branch key={n.path} kind="folder" node={n} depth={0} filter={filter} collapsed={collapsed} onToggle={toggle} onPick={onPick} />
        ))}
        {tree && tree.folders.length === 0 && <li className="kr-tree-empty">Crie uma pasta para organizar as notas.</li>}
      </ul>

      <button type="button" className="kr-tree-title kr-tree-toggle ds-mono" aria-expanded={tagsOpen} onClick={() => setTagsOpen((x) => !x)}>
        <Icon name={tagsOpen ? 'down' : 'right'} size={12} /> Tags
      </button>
      {tagsOpen && (
        <ul>
          <li><Row label="Sem tag" icon="minus" count={tree?.counts.untagged} current={sameFilter(filter, { kind: 'untagged' })} onClick={() => onPick({ kind: 'untagged' })} /></li>
          {tree?.tags.map((n) => (
            <Branch key={n.path} kind="tag" node={n} depth={0} filter={filter} collapsed={collapsed} onToggle={toggle} onPick={onPick} />
          ))}
          {tree && tree.tags.length === 0 && <li className="kr-tree-empty">Escreva #tag em uma nota.</li>}
        </ul>
      )}
    </nav>
  )
}

function Row({ label, icon, count, current, onClick }: { label: string; icon: IconName; count?: number; current: boolean; onClick: () => void }) {
  return (
    <div className="kr-row" data-current={current ? 'true' : 'false'}>
      <span className="kr-twisty-sp" />
      <button type="button" className="kr-rowbtn" aria-current={current ? 'true' : undefined} onClick={onClick}>
        <Icon name={icon} size={14} /><span className="kr-rowname">{label}</span>{count !== undefined && <span className="kr-count">{count}</span>}
      </button>
    </div>
  )
}

function Branch({ kind, node, depth, filter, collapsed, onToggle, onPick }: {
  kind: 'folder' | 'tag'; node: TreeNode; depth: number; filter: NoteFilter; collapsed: Set<string>
  onToggle: (key: string) => void; onPick: (f: NoteFilter) => void
}) {
  const key = `${kind}:${node.path}`
  const hasKids = node.children.length > 0
  const isCollapsed = collapsed.has(key)
  const target: NoteFilter = kind === 'folder' ? { kind: 'folder', path: node.path } : { kind: 'tag', path: node.path }
  const current = sameFilter(filter, target)
  return (
    <li>
      <div className="kr-row" data-current={current ? 'true' : 'false'} style={{ '--d': depth } as CSSProperties}>
        {hasKids
          ? <button type="button" className="kr-twisty" aria-label={`${isCollapsed ? 'Abrir' : 'Recolher'} ${kind === 'tag' ? '#' : ''}${node.path}`} aria-expanded={!isCollapsed} onClick={() => onToggle(key)}><Icon name={isCollapsed ? 'right' : 'down'} size={12} /></button>
          : <span className="kr-twisty-sp" />}
        <button type="button" className="kr-rowbtn" aria-current={current ? 'true' : undefined} onClick={() => onPick(target)}>
          {kind === 'tag' ? <span className="kr-hash" aria-hidden="true">#</span> : <Icon name="folder" size={14} />}
          <span className="kr-rowname">{node.name}</span><span className="kr-count">{node.count}</span>
        </button>
      </div>
      {hasKids && !isCollapsed && (
        <ul>{node.children.map((c) => <Branch key={c.path} kind={kind} node={c} depth={depth + 1} filter={filter} collapsed={collapsed} onToggle={onToggle} onPick={onPick} />)}</ul>
      )}
    </li>
  )
}
