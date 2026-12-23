// Notas: a nota aberta. Pastas, busca e tags moram no explorador (a lateral do shell), sem coluna de lista no meio.
// Só com um servidor antigo (`k.legacyNav`) a coluna "lista | editor" de antes ainda aparece.
// Ctrl+\ liga o modo zen: some a lateral e também o menu e o topo do app, ficando só a folha. Esc sai.
// O estado do zen mora no shell (`k.zen`), porque quem esconde o menu e o topo é o AppShell.

import { paneOf, type Pane } from '../lib/tabLayout'
import { Fragment, useEffect, useLayoutEffect, useState, type CSSProperties, type KeyboardEvent } from 'react'
import { Button, IconButton, Kbd, Menu, Page, useShellSide, type MenuItem } from '../../../design'
import { appearanceStyle } from '../components/Appearance'
import { NameDialog } from '../components/Dialogs'
import { MoveFolderDialog, treeMenuItems } from '../components/FolderActions'
import { NoteList } from '../components/NoteList'
import { documentTabId, TabStrip } from '../components/TabStrip'
import { NoteWorkspace } from '../components/NoteWorkspace'
import { useNotePanel } from '../components/panel/useNotePanel'
import { useKurisu } from '../context'
import { sameFilter } from '../lib/routes'
import { deleteFolder, renameFolder } from '../lib/treeOps'
import { zenKeys } from '../lib/zenKeys'
import type { NoteFilter, TreeNode } from '../types'

type Dialog = { kind: 'rename-folder'; path: string } | null

const flat = (nodes: TreeNode[]): TreeNode[] => nodes.flatMap((n) => [n, ...flat(n.children)])

export function Notes() {
  const k = useKurisu()
  const side = useShellSide()
  const { filter, noteId } = k.route
  // "focus" aqui é o modo zen do shell (só fica ligado com uma nota aberta).
  const focus = k.zen
  const [dialog, setDialog] = useState<Dialog>(null)
  const [folderMenu, setFolderMenu] = useState(false)
  const [whereMenu, setWhereMenu] = useState(false)
  const [moving, setMoving] = useState<string | null>(null)
  const [root, setRoot] = useState<HTMLDivElement | null>(null)
  const [slot, setSlot] = useState<HTMLDivElement | null>(null)
  const actions = k.tabActions
  const { state } = actions
  const [width, setWidth] = useState(window.innerWidth)
  useLayoutEffect(() => {
    if (!root) return
    const measure = () => setWidth(root.clientWidth || window.innerWidth)
    const observer = new ResizeObserver(measure)
    observer.observe(root)
    measure()
    return () => observer.disconnect()
  }, [root])
  const canSplit = !k.legacyNav && window.innerWidth >= 728
  const split = !focus && canSplit && width >= 728 && noteId ? state.layout?.split : undefined
  const ratio = state.layout?.ratio ?? .5
  const panel = useNotePanel(root, focus, !!split)
  useEffect(() => {
    if (!split || !root) return
    const switchPane = (e: globalThis.KeyboardEvent) => {
      if (e.key !== 'F6' || e.altKey || e.ctrlKey || e.metaKey || document.querySelector('[aria-modal=true]')) return
      e.preventDefault()
      const next = state.active === split.leftId ? 'right' : 'left'
      const nextId = next === 'right' ? split.rightId : split.leftId
      if (nextId) actions.activate(nextId)
      const el = root.querySelector<HTMLElement>('[data-side=' + next + '] .kr-tabpanel')
      const target = el?.querySelector<HTMLElement>('.cm-content,button.kr-choose') ?? el
      target?.focus({ preventScroll: true })
    }
    window.addEventListener('keydown', switchPane)
    return () => window.removeEventListener('keydown', switchPane)
  }, [root, split, state.active, actions.activate])
  const resize = (x: number) => {
    const available = width - 8
    actions.resize(Math.min(available - 360, Math.max(360, x)) / available)
  }
  const docked = !!noteId && panel.open && panel.mode === 'docked'
  const active = noteId ? 'note' : 'list'

  const pick = (f: NoteFilter) => k.goto({ view: 'notes', filter: f })
  const onKeyDown = (e: KeyboardEvent) => zenKeys(e, focus, k.setZen)

  const currentFolder = filter.kind === 'folder' ? filter.path : ''

  const removeFolder = async (path: string) => { if (await deleteFolder(k, path)) k.goto({ view: 'notes', filter: { kind: 'all' } }) }

  const folderItems: MenuItem[] = filter.kind === 'folder' ? [
    { id: 'rename', label: 'Renomear a pasta…', onSelect: () => setDialog({ kind: 'rename-folder', path: filter.path }) },
    { id: 'sub', label: 'Nova subpasta…', onSelect: () => k.newFolder(`${filter.path}/`) },
    // Mover, subir/descer e o espaço (Pessoal/Trabalho) valem também aqui: é o caminho do celular, sem arrastar.
    ...treeMenuItems(k, 'folder', filter.path, setMoving),
    { id: 'delete', label: 'Apagar a pasta…', onSelect: () => void removeFolder(filter.path) },
  ] : []

  // Com a barra do shell em ícones (largura média) a árvore não cabe: este menu leva às mesmas pastas e tags.
  const filterTo = (id: string, label: string, f: NoteFilter): MenuItem => ({ id, label, checked: sameFilter(filter, f), onSelect: () => pick(f) })
  const whereItems: MenuItem[] = [
    filterTo('all', 'Todas as notas', { kind: 'all' }),
    filterTo('pinned', 'Fixadas', { kind: 'pinned' }),
    ...(k.prefs.space !== 'work' ? [filterTo('root', 'Raiz', { kind: 'root' })] : []),
    ...flat(k.tree?.folders ?? []).map((n) => filterTo(`f:${n.path}`, n.path, { kind: 'folder', path: n.path })),
    filterTo('untagged', 'Sem tag', { kind: 'untagged' }),
    ...flat(k.tree?.tags ?? []).map((n) => filterTo(`t:${n.path}`, `#${n.path}`, { kind: 'tag', path: n.path })),
  ]

  const head = (
    <div className="kr-list-top">
      <span className="kr-menu kr-where">
        <IconButton icon="folder" label="Pastas e tags" aria-expanded={whereMenu} onClick={() => setWhereMenu((v) => !v)} />
        {whereMenu && <Menu label="Pastas e tags" items={whereItems} onClose={() => setWhereMenu(false)} />}
      </span>
      <span className="kr-grow" />
      {filter.kind === 'folder' && (
        <span className="kr-menu">
          <IconButton icon="more" label="Ações da pasta" aria-expanded={folderMenu} onClick={() => setFolderMenu((v) => !v)} />
          {folderMenu && <Menu label="Ações da pasta" items={folderItems} onClose={() => setFolderMenu(false)} />}
        </span>
      )}
    </div>
  )

  return (
    <Page full fill>
      <div ref={setRoot} className="kr-notes" data-split={split ? true : undefined} data-nav={k.legacyNav ? 'list' : 'explorer'} data-pane={active} data-focus={focus ? 'true' : 'false'} data-font={k.prefs.font} data-panel={docked ? 'docked' : undefined} style={{ '--kr-ratio': ratio, ...appearanceStyle(k.prefs), '--kr-panel-w': `${panel.width}px` } as CSSProperties} onKeyDown={onKeyDown}>
        {k.legacyNav && (
          <div className="kr-col-list" inert={focus}>
            <NoteList filter={filter} selectedId={noteId} onOpen={(id, intent) => k.openNote(id, { intent })} head={head} />
          </div>
        )}

        {((split ? ['left', 'right'] : ['left']) as Pane[]).map(position => {
          const right = position === 'right'
          const id = split ? (right ? split.rightId : split.leftId) : noteId ? state.active ?? noteId : null
          const tabs = split ? k.tabs.filter(t => paneOf(state, t.id) === position) : k.tabs
          const current = !split || id === state.active
          const activate = () => {
            if (id && split) actions.activate(id)
          }
          const panelId = right ? 'kr-tabpanel-right' : 'kr-tabpanel'
          return <Fragment key={position}>
            {right && <div className="kr-divider" role="separator" tabIndex={0} aria-label="Largura dos painéis" aria-orientation="vertical"
              aria-valuemin={25} aria-valuemax={75} aria-valuenow={Math.round(ratio * 100)}
              onPointerDown={e => e.currentTarget.setPointerCapture(e.pointerId)}
              onPointerMove={e => {
                if (root && e.currentTarget.hasPointerCapture(e.pointerId)) resize(e.clientX - root.getBoundingClientRect().left - 4)
              }}
              onDoubleClick={() => actions.resize(.5)}
              onKeyDown={e => {
                if (e.key === 'Enter') actions.resize(.5)
                else if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') resize((width - 8) * ratio + (e.key === 'ArrowRight' ? 24 : -24))
                else return
                e.preventDefault()
              }} />}
            <div className="kr-col-note" data-side={position} data-current={current}>
              {!focus && <TabStrip tabs={tabs} allTabs={k.tabs} active={id} idPrefix="kr-tab" panelId={panelId}
                actions={actions} canSplit={canSplit} pane={split ? position : undefined} onReveal={side.show}
                onActivate={id => k.openNote(id)} onClose={id => void k.closeTab(id)} onMove={k.moveTab} onReopen={k.reopenTab ?? undefined} />}
              <div id={panelId} className="kr-tabpanel" role={id ? 'tabpanel' : undefined} tabIndex={-1}
                onPointerDownCapture={activate} onFocusCapture={activate}
                aria-labelledby={id && !focus ? documentTabId('kr-tab', id) : undefined} aria-label={focus ? 'Nota' : undefined}>
                {id
                  ? <NoteWorkspace noteId={id} onBack={() => (k.legacyNav ? k.goto({ view: 'notes', filter }) : side.show())} focus={focus}
                      onFocus={() => k.setZen(f => !f)} tooltipParent={root} panel={current ? panel : { ...panel, open: false }} panelSlot={current ? slot : null} />
                  : split ? <div className="kr-empty-pane"><Button className="kr-choose" variant="ghost" icon="search" onClick={k.openQuick}>Escolher nota</Button></div>
                  : <BlankSheet onNew={() => void k.newNote(k.legacyNav ? { folder: currentFolder } : undefined)} onFiles={!k.legacyNav && !side.open ? side.show : undefined} onOpen={k.openQuick} onDaily={() => void k.openDaily()} />}
              </div>
            </div>
          </Fragment>
        })}
        <div ref={setSlot} className="kr-panel-slot" data-mode={panel.mode} />
      </div>

      {moving && <MoveFolderDialog k={k} path={moving} onClose={() => setMoving(null)} />}
      {dialog?.kind === 'rename-folder' && (
        <NameDialog title="Renomear a pasta" label="Novo caminho" hint="Mudar o caminho move as notas junto." initial={dialog.path} confirmLabel="Renomear"
          onClose={() => setDialog(null)}
          onSubmit={async (path) => {
            pick({ kind: 'folder', path: await renameFolder(k, dialog.path, path) })
          }} />
      )}
    </Page>
  )
}

/** Sem nota aberta: em vez de um aviso vazio, uma folha em branco na mesa, convidando a começar. */
function BlankSheet({ onNew, onOpen, onDaily, onFiles }: { onNew: () => void; onOpen: () => void; onDaily: () => void; onFiles?: () => void }) {
  return (
    <div className="kr-canvas">
      <div className="kr-doc">
        <section className="kr-page kr-blank" aria-label="Nenhuma nota aberta">
          <h2 className="kr-blank-title">Uma página em branco</h2>
          <p className="kr-blank-hint">Escolha uma nota nos Arquivos ou comece uma nova. Ela nasce na pasta que você está olhando.</p>
          <div className="kr-blank-actions">
            <Button variant="primary" icon="add" onClick={onNew}>Nova nota</Button>
            <Button variant="ghost" icon="search" onClick={onOpen}>Abrir nota</Button>
            {onFiles && <Button variant="ghost" icon="files" onClick={onFiles}>Ver os arquivos</Button>}
            <Button variant="ghost" icon="calendar" onClick={onDaily}>Nota de hoje</Button>
          </div>
          <p className="kr-blank-keys"><Kbd>N</Kbd> nova nota <span aria-hidden="true">·</span> <Kbd>Ctrl</Kbd> + <Kbd>O</Kbd> abrir uma nota</p>
        </section>
      </div>
    </div>
  )
}
