// Barra lateral do Caderno: a ÚNICA do shell. Mostra as seções (Início, Hoje, Notas, Lixeira), as fixadas e, abaixo,
// as PASTAS (caminho principal) e as #TAGS (secundárias, recolhíveis). Clicar numa pasta ou tag filtra a lista de notas.
// Pastas e tags se arrastam pela alça (molde: SideNav da Kaguya): antes/depois de uma irmã reordena; uma pasta solta
// "dentro" de outra muda de pasta-mãe (com confirmação); tag só reordena entre irmãs. O menu "…" de cada linha tem a
// mesma coisa sem arrastar (Subir, Descer, Mover para…, espaço Pessoal/Trabalho) — para teclado, celular e barra de ícones.
// O `AppShell` do DS fornece o contêiner (`navSlot`); o `nav` plano dele segue alimentando a paleta, os atalhos
// "g + letra" e as abas do celular.

import {
  closestCenter, DndContext, KeyboardSensor, MouseSensor, TouchSensor, useDraggable, useDroppable, useSensor, useSensors,
  type CollisionDetection, type DragEndEvent, type DragMoveEvent,
} from '@dnd-kit/core'
import { CSS } from '@dnd-kit/utilities'
import { useCallback, useEffect, useMemo, useState, type CSSProperties } from 'react'
import { Icon, IconButton, Menu, type IconName, type NavGroup } from '../../../design'
import { useKurisu } from '../context'
import { sameFilter } from '../lib/routes'
import { applyOrder, isSelfOrDescendant, resolveDrop, zoneAt, type DropZone, type TreeDrop, type TreeKind } from '../lib/treeDnd'
import { runDrop } from '../lib/treeOps'
import type { NoteFilter, Tree, TreeNode } from '../types'
import { MoveFolderDialog, treeMenuItems } from './FolderActions'

// Uma linha simples do menu: id, rótulo, ícone (ou "#" para tag) e contador opcional.
interface Entry { id: string; label: string; icon?: IconName; hash?: boolean; count?: number }

// Linha do menu: alça de arrastar, seta de recolher, botão principal e área à direita (espaço, menu "…"). `drop` mostra onde o item cairia.
function Item({ entry, current, onGo, depth = 0, caret, handle, right, drop }: {
  entry: Entry; current: boolean; onGo: () => void; depth?: number
  caret?: { open: boolean; label: string; onToggle: () => void } | 'none'
  handle?: React.ReactNode; right?: React.ReactNode; drop?: DropZone
}) {
  return (
    <div className="kr-sn-row" style={{ '--d': depth } as CSSProperties} data-drop={drop}>
      {handle}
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
      {right}
    </div>
  )
}

// Os ids do arraste são "tipo:caminho" (ex.: "folder:Projetos/App"); isto separa as duas partes.
const split = (id: string): [TreeKind, string] => { const i = id.indexOf(':'); return [id.slice(0, i) as TreeKind, id.slice(i + 1)] }
// Limita a posição relativa do ponteiro à linha-alvo (um pouco além de 0..1 ainda conta como topo/fundo).
const clamp01 = (n: number) => Math.min(1.2, Math.max(-0.2, n))

/** Um alvo de soltar só vale para o mesmo tipo (pasta com pasta, tag com tag) e nunca para si mesma nem para o que está dentro. */
const collide: CollisionDetection = (args) => {
  const [kind, path] = split(String(args.active.id))
  return closestCenter({
    ...args,
    droppableContainers: args.droppableContainers.filter((c) => { const [k2, p2] = split(String(c.id)); return k2 === kind && !isSelfOrDescendant(path, p2) }),
  })
}

// Estado e ações compartilhados com cada ramo da árvore (evita passar dezenas de props uma a uma).
interface Ctl {
  collapsed: Set<string>
  toggle: (key: string) => void
  drop: { id: string; zone: DropZone } | null
  menuFor: string | null
  setMenuFor: (id: string | null) => void
  onMove: (path: string) => void
  currentView: string
  filter: NoteFilter
  pick: (f: NoteFilter) => void
}

// Um nó da árvore (pasta ou tag) e, recursivamente, seus filhos. Cada linha é arrastável e também alvo de soltar.
function TreeBranch({ kind, node, depth, ctl }: { kind: TreeKind; node: TreeNode; depth: number; ctl: Ctl }) {
  const k = useKurisu()
  const id = `${kind}:${node.path}`
  const { attributes, listeners, setNodeRef: dragRef, setActivatorNodeRef, transform, isDragging } = useDraggable({ id })
  const { setNodeRef: dropRef } = useDroppable({ id })
  // A mesma linha é arrastável E alvo; este callback entrega o elemento aos dois hooks.
  const setRef = useCallback((el: HTMLElement | null) => { dragRef(el); dropRef(el) }, [dragRef, dropRef])
  const hasKids = node.children.length > 0
  const open = !ctl.collapsed.has(id)
  const target: NoteFilter = { kind, path: node.path }
  const menuOpen = ctl.menuFor === id
  const hint = kind === 'folder' ? 'pasta' : 'tag'

  return (
    <div className="kr-sn-branch">
      <div ref={setRef} className="kr-sn-trow" data-dragging={isDragging || undefined}
        style={{ transform: CSS.Translate.toString(transform) } as CSSProperties}>
        <Item
          entry={{ id, label: node.name, icon: 'folder', hash: kind === 'tag', count: kind === 'folder' ? node.direct ?? node.count : node.count }}
          current={ctl.currentView === 'notes' && sameFilter(ctl.filter, target)} depth={depth} onGo={() => ctl.pick(target)}
          drop={ctl.drop?.id === id ? ctl.drop.zone : undefined}
          caret={hasKids ? { open, label: `${open ? 'Recolher' : 'Abrir'} ${kind === 'tag' ? '#' : ''}${node.path}`, onToggle: () => ctl.toggle(id) } : 'none'}
          handle={
            <button type="button" ref={setActivatorNodeRef} className="kr-sn-grip kr-sn-ctl" aria-label={`Arrastar ${hint} ${node.name}`} {...attributes} {...listeners}>
              <Icon name="drag" size={14} />
            </button>
          }
          right={
            <>
              {kind === 'folder' && node.space && (
                <span className="kr-sn-space" title={node.space === 'work' ? 'Espaço: Trabalho' : 'Espaço: Pessoal'} role="img" aria-label={node.space === 'work' ? 'Pasta de Trabalho' : 'Pasta Pessoal'}>
                  <Icon name={node.space === 'work' ? 'work' : 'personal'} size={12} />
                </span>
              )}
              <span className="kr-menu">
                <IconButton className="kr-sn-ctl" icon="more" label={`Ações de ${hint} ${node.name}`} size={14} aria-expanded={menuOpen}
                  onClick={() => ctl.setMenuFor(menuOpen ? null : id)} />
                {menuOpen && (
                  <Menu className="ds-menu-r" label={`Ações de ${node.name}`} onClose={() => ctl.setMenuFor(null)}
                    items={treeMenuItems(k, kind, node.path, ctl.onMove)} />
                )}
              </span>
            </>
          }
        />
      </div>
      {hasKids && open && node.children.map((c) => <TreeBranch key={`${kind}:${c.path}`} kind={kind} node={c} depth={depth + 1} ctl={ctl} />)}
    </div>
  )
}

// Barra lateral do Caderno: seções fixas, pastas e tags (arrastáveis). `nav` e `onNavigate` vêm do AppShell.
export function SideNav({ nav, onNavigate }: { nav: NavGroup[]; onNavigate: (id: string) => void }) {
  const k = useKurisu()
  const { view, filter } = k.route
  // Árvore na tela: a do servidor, com a ordem nova aplicada na hora do soltar (some quando o servidor responde).
  const [override, setOverride] = useState<Tree | null>(null)
  useEffect(() => setOverride(null), [k.tree])
  const tree = override ?? k.tree
  // Recolhidos ficam nas preferências (lembrados entre visitas). A chave é o id do nó ou "section:tags".
  const collapsed = useMemo(() => new Set(k.prefs.collapsed), [k.prefs.collapsed])
  const tagsOpen = !collapsed.has('section:tags')
  const toggle = useCallback((key: string) => k.setPrefs({ collapsed: collapsed.has(key) ? k.prefs.collapsed.filter((x) => x !== key) : [...k.prefs.collapsed, key] }), [k, collapsed])
  const pick = (f: NoteFilter) => k.goto({ view: 'notes', filter: f })
  const currentFolder = filter.kind === 'folder' ? filter.path : ''
  const [menuFor, setMenuFor] = useState<string | null>(null)
  const [moving, setMoving] = useState<string | null>(null)
  const [hover, setHover] = useState<{ id: string; zone: DropZone; res: TreeDrop } | null>(null)

  // Mouse: 5 px antes de virar arrasto (senão é clique). Toque: segurar ~250 ms (senão rolar a barra viraria arrasto).
  const sensors = useSensors(
    useSensor(MouseSensor, { activationConstraint: { distance: 5 } }),
    useSensor(TouchSensor, { activationConstraint: { delay: 250, tolerance: 5 } }),
    useSensor(KeyboardSensor),
  )

  /** O que aconteceria se soltasse agora: a zona vem do centro da linha arrastada sobre a linha-alvo. */
  const evaluate = (e: DragMoveEvent | DragEndEvent) => {
    const moved = e.active.rect.current.translated
    if (!e.over || !moved || !tree) return null
    const [kind, from] = split(String(e.active.id))
    const [, to] = split(String(e.over.id))
    const rel = (moved.top + moved.height / 2 - e.over.rect.top) / (e.over.rect.height || 1)
    const zone = zoneAt(clamp01(rel), kind === 'folder')
    const res = resolveDrop(kind, kind === 'folder' ? tree.folders : tree.tags, from, to, zone)
    return res ? { id: String(e.over.id), zone, res } : null
  }

  // Aplica a nova ordem na tela já, antes do servidor responder (reverte se der erro).
  const optimistic = (kind: TreeKind) => (parent: string, ordered: string[]) => {
    if (!tree) return
    setOverride(kind === 'folder' ? { ...tree, folders: applyOrder(tree.folders, parent, ordered) } : { ...tree, tags: applyOrder(tree.tags, parent, ordered) })
  }

  // Ao soltar: se o destino é válido, grava; senão não faz nada.
  const onDragEnd = (e: DragEndEvent) => {
    const hit = evaluate(e)
    setHover(null)
    if (!hit) return
    const [kind] = split(String(e.active.id))
    void runDrop(k, hit.res, { optimistic: optimistic(kind), revert: () => setOverride(null) })
  }

  const ctl: Ctl = { collapsed, toggle, drop: hover, menuFor, setMenuFor, onMove: setMoving, currentView: view, filter, pick }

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
              {n.id === 'cards' && view === 'cards' && (
                <Item entry={{ id: 'light', label: 'Começar leve', icon: 'review' }} current={k.route.review === 'low_energy'}
                  depth={1} onGo={() => k.goto({ view: 'cards', review: 'low_energy', filter: { kind: 'all' } })} />
              )}
              {n.id === 'notes' && (
                <Item entry={{ id: 'pinned', label: 'Fixadas', icon: 'pin' }} current={view === 'notes' && sameFilter(filter, { kind: 'pinned' })} onGo={() => pick({ kind: 'pinned' })} />
              )}
            </div>
          ))}
        </div>
      ))}

      <DndContext sensors={sensors} collisionDetection={collide}
        onDragMove={(e) => { const hit = evaluate(e); setHover((cur) => (cur?.id === hit?.id && cur?.zone === hit?.zone ? cur : hit)) }}
        onDragEnd={onDragEnd} onDragCancel={() => setHover(null)}>
        <div className="kr-sn-tree" aria-label="Pastas e tags">
          <div className="kr-sn-sec">
            <div className="kr-sn-head">
              <span className="ds-nav-label ds-mono">Pastas</span>
              <span className="kr-sn-tools kr-sn-ctl">
                <IconButton icon="add" label="Nova pasta" size={14} onClick={() => k.newFolder(currentFolder ? `${currentFolder}/` : '')} />
              </span>
            </div>
            {k.prefs.space !== 'work' && (
              <Item entry={{ id: 'root', label: 'Raiz', icon: 'page', count: tree?.counts.root }}
                current={view === 'notes' && sameFilter(filter, { kind: 'root' })} onGo={() => pick({ kind: 'root' })} caret="none" />
            )}
            {tree?.folders.map((n) => <TreeBranch key={`folder:${n.path}`} kind="folder" node={n} depth={0} ctl={ctl} />)}
            {tree && tree.folders.length === 0 && (
              <span className="kr-sn-empty">{k.prefs.space === 'all' ? 'Crie uma pasta para organizar as notas.' : `Nenhuma pasta em ${k.prefs.space === 'work' ? 'Trabalho' : 'Pessoal'} ainda.`}</span>
            )}
          </div>

          <div className="kr-sn-sec">
            <button type="button" className="kr-sn-head kr-sn-tagtoggle" aria-expanded={tagsOpen} onClick={() => toggle('section:tags')}>
              <span className="ds-nav-label ds-mono">Tags</span>
              <Icon name={tagsOpen ? 'down' : 'right'} size={12} />
            </button>
            {tagsOpen && (
              <>
                <Item entry={{ id: 'untagged', label: 'Sem tag', icon: 'minus', count: tree?.counts.untagged }}
                  current={view === 'notes' && sameFilter(filter, { kind: 'untagged' })} onGo={() => pick({ kind: 'untagged' })} caret="none" />
                {tree?.tags.map((n) => <TreeBranch key={`tag:${n.path}`} kind="tag" node={n} depth={0} ctl={ctl} />)}
                {tree && tree.tags.length === 0 && <span className="kr-sn-empty">Escreva #tag em uma nota.</span>}
              </>
            )}
          </div>
        </div>
      </DndContext>
      {moving && <MoveFolderDialog k={k} path={moving} onClose={() => setMoving(null)} />}
    </>
  )
}
