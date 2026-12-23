// Notas: a nota aberta. Pastas, busca e tags moram no explorador (a lateral do shell), sem coluna de lista no meio.
// Só com um servidor antigo (`k.legacyNav`) a coluna "lista | editor" de antes ainda aparece.
// Ctrl+\ liga o modo zen: some a lateral e também o menu e o topo do app, ficando só a folha. Esc sai.
// O estado do zen mora no shell (`k.zen`), porque quem esconde o menu e o topo é o AppShell.

import { useState, type CSSProperties, type KeyboardEvent } from 'react'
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
  const panel = useNotePanel(root, focus)
  const docked = !!noteId && panel.open && panel.mode === 'docked'
  const active = noteId ? 'note' : 'list'

  const pick = (f: NoteFilter) => k.goto({ view: 'notes', filter: f })
  const onKeyDown = (e: KeyboardEvent) => {
    if ((e.ctrlKey || e.metaKey) && e.key === '\\') { e.preventDefault(); k.setZen((f) => !f); return }
    // Esc sai do zen, mas só se ninguém usou a tecla antes (menu de sugestões do editor, popover, diálogo…).
    // Menus e popovers fecham com Esc pelo documento (depois deste handler): dentro deles, o Esc é só deles.
    const inOverlay = e.target instanceof Element && e.target.closest('[role="menu"], [role="dialog"], [role="listbox"], .kr-pop')
    if (e.key === 'Escape' && focus && !e.defaultPrevented && !inOverlay) { e.preventDefault(); k.setZen(false) }
  }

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
      <div ref={setRoot} className="kr-notes" data-nav={k.legacyNav ? 'list' : 'explorer'} data-pane={active} data-focus={focus ? 'true' : 'false'} data-font={k.prefs.font} data-panel={docked ? 'docked' : undefined} style={{ ...appearanceStyle(k.prefs), '--kr-panel-w': `${panel.width}px` } as CSSProperties} onKeyDown={onKeyDown}>
        {k.legacyNav && (
          <div className="kr-col-list" inert={focus}>
            <NoteList filter={filter} selectedId={noteId} onOpen={(id) => k.openNote(id)} head={head} />
          </div>
        )}

        <main className="kr-col-note">
          {!focus && <TabStrip tabs={k.tabs} active={noteId ?? null} idPrefix="kr-tab" panelId="kr-tabpanel"
            onActivate={(id) => k.openNote(id)} onClose={(id) => void k.closeTab(id)} onMove={k.moveTab} onReopen={k.reopenTab ?? undefined} />}
          <div id="kr-tabpanel" className="kr-tabpanel" role={noteId ? 'tabpanel' : undefined} aria-labelledby={noteId && !focus ? documentTabId('kr-tab', noteId) : undefined} aria-label={focus ? 'Nota' : undefined}>
          {noteId
            ? <NoteWorkspace noteId={noteId} onBack={() => (k.legacyNav ? k.goto({ view: 'notes', filter }) : side.show())} focus={focus} onFocus={() => k.setZen((f) => !f)} tooltipParent={root} panel={panel} panelSlot={slot} />
            : <BlankSheet onNew={() => void k.newNote(k.legacyNav ? { folder: currentFolder } : undefined)} onFiles={!k.legacyNav && !side.open ? side.show : undefined} onOpen={k.openQuick} onDaily={() => void k.openDaily()} />}
          </div>
        </main>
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
