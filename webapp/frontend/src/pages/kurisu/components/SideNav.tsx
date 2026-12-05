// Barra lateral do Caderno: a ÚNICA do shell. Mostra as seções (Início, Hoje, Notas, Lixeira), as fixadas e, abaixo,
// as PASTAS (caminho principal) e as #TAGS (secundárias, recolhíveis). Clicar numa pasta ou tag filtra a lista de notas.
// O `AppShell` do DS fornece o contêiner (`navSlot`, como na Kaguya); o `nav` plano dele segue alimentando a paleta,
// os atalhos "g + letra" e as abas do celular.

import { useState, type CSSProperties } from 'react'
import { Icon, IconButton, type IconName, type NavGroup } from '../../../design'
import { useKurisu } from '../context'
import { sameFilter } from '../lib/routes'
import type { NoteFilter, TreeNode } from '../types'

interface Entry { id: string; label: string; icon?: IconName; hash?: boolean; count?: number }

function Item({ entry, current, onGo, depth = 0, caret }: {
  entry: Entry; current: boolean; onGo: () => void; depth?: number
  caret?: { open: boolean; label: string; onToggle: () => void } | 'none'
}) {
  return (
    <div className="kr-sn-row" style={{ '--d': depth } as CSSProperties}>
      {caret === 'none' && <span className="kr-sn-caret-sp" />}
      {caret && caret !== 'none' && (
        <button type="button" className="kr-sn-caret kr-sn-ctl" aria-expanded={caret.open} aria-label={caret.label} onClick={caret.onToggle}>
          <Icon name={caret.open ? 'down' : 'right'} size={14} />
        </button>
      )}
      <button type="button" className="ds-nav-item kr-sn-item" aria-current={current ? 'page' : undefined} title={entry.label} onClick={onGo}>
        {entry.hash ? <span className="kr-sn-hash" aria-hidden="true">#</span> : <Icon name={entry.icon ?? 'folder'} size={18} />}
        <span className="ds-lbl kr-sn-name">{entry.label}</span>
        {entry.count !== undefined && <span className="ds-cnt ds-lbl">{entry.count}</span>}
      </button>
    </div>
  )
}

export function SideNav({ nav, onNavigate }: { nav: NavGroup[]; onNavigate: (id: string) => void }) {
  const k = useKurisu()
  const { view, filter } = k.route
  const tree = k.tree
  const [collapsed, setCollapsed] = useState<Set<string>>(() => new Set())
  const [tagsOpen, setTagsOpen] = useState(true)
  const toggle = (key: string) => setCollapsed((cur) => { const n = new Set(cur); if (n.has(key)) n.delete(key); else n.add(key); return n })
  const pick = (f: NoteFilter) => k.goto({ view: 'notes', filter: f })
  const currentFolder = filter.kind === 'folder' ? filter.path : ''

  const branch = (kind: 'folder' | 'tag', node: TreeNode, depth: number): React.ReactNode => {
    const key = `${kind}:${node.path}`
    const hasKids = node.children.length > 0
    const open = !collapsed.has(key)
    const target: NoteFilter = kind === 'folder' ? { kind: 'folder', path: node.path } : { kind: 'tag', path: node.path }
    return (
      <div key={key} className="kr-sn-branch">
        <Item
          entry={{ id: key, label: node.name, icon: 'folder', hash: kind === 'tag', count: kind === 'folder' ? node.direct ?? node.count : node.count }}
          current={view === 'notes' && sameFilter(filter, target)} depth={depth} onGo={() => pick(target)}
          caret={hasKids ? { open, label: `${open ? 'Recolher' : 'Abrir'} ${kind === 'tag' ? '#' : ''}${node.path}`, onToggle: () => toggle(key) } : 'none'}
        />
        {hasKids && open && node.children.map((c) => branch(kind, c, depth + 1))}
      </div>
    )
  }

  return (
    <>
      {nav.map((g, gi) => (
        <div key={gi} className="kr-sn-sec">
          {g.label && <span className="ds-nav-label ds-mono">{g.label}</span>}
          {g.items.map((n) => (
            <div key={n.id} style={{ display: 'contents' }}>
              <Item
                entry={{ id: n.id, label: n.label, icon: n.icon, count: typeof n.count === 'number' ? n.count : undefined }}
                // "Notas" só fica marcada quando nenhuma pasta, tag ou filtro está escolhido (senão a linha da pasta é a atual).
                current={n.id === 'notes' ? view === 'notes' && filter.kind === 'all' : n.id === 'daily' ? false : n.id === view}
                onGo={() => onNavigate(n.id)}
              />
              {n.id === 'notes' && (
                <Item entry={{ id: 'pinned', label: 'Fixadas', icon: 'pin' }} current={view === 'notes' && sameFilter(filter, { kind: 'pinned' })} onGo={() => pick({ kind: 'pinned' })} />
              )}
            </div>
          ))}
        </div>
      ))}

      <div className="kr-sn-tree" aria-label="Pastas e tags">
        <div className="kr-sn-sec">
          <div className="kr-sn-head">
            <span className="ds-nav-label ds-mono">Pastas</span>
            <span className="kr-sn-tools kr-sn-ctl">
              <IconButton icon="add" label="Nova pasta" size={14} onClick={() => k.newFolder(currentFolder ? `${currentFolder}/` : '')} />
            </span>
          </div>
          {tree?.folders.map((n) => branch('folder', n, 0))}
          {tree && tree.folders.length === 0 && <span className="kr-sn-empty">Crie uma pasta para organizar as notas.</span>}
        </div>

        <div className="kr-sn-sec">
          <button type="button" className="kr-sn-head kr-sn-tagtoggle" aria-expanded={tagsOpen} onClick={() => setTagsOpen((x) => !x)}>
            <span className="ds-nav-label ds-mono">Tags</span>
            <Icon name={tagsOpen ? 'down' : 'right'} size={12} />
          </button>
          {tagsOpen && (
            <>
              <Item entry={{ id: 'untagged', label: 'Sem tag', icon: 'minus', count: tree?.counts.untagged }}
                current={view === 'notes' && sameFilter(filter, { kind: 'untagged' })} onGo={() => pick({ kind: 'untagged' })} caret="none" />
              {tree?.tags.map((n) => branch('tag', n, 0))}
              {tree && tree.tags.length === 0 && <span className="kr-sn-empty">Escreva #tag em uma nota.</span>}
            </>
          )}
        </div>
      </div>
    </>
  )
}
