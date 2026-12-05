// Notas: pastas e tags | lista | editor. No celular é uma coluna por vez (pastas → lista → nota).
// Ctrl+\ recolhe as colunas (modo foco) e deixa só o texto.

import { useState, type KeyboardEvent } from 'react'
import { EmptyState, Icon, IconButton, Menu, Page, type MenuItem } from '../../../design'
import { confirm } from '../../../design/headless/confirm'
import { toast } from '../../../design/headless/toast'
import { FolderTree } from '../components/FolderTree'
import { NameDialog } from '../components/Dialogs'
import { NoteList } from '../components/NoteList'
import { NoteWorkspace } from '../components/NoteWorkspace'
import { useKurisu } from '../context'
import { kurisuApi } from '../kurisuApi'
import type { NoteFilter } from '../types'

type Dialog = { kind: 'new-folder'; initial: string } | { kind: 'rename-folder'; path: string } | null

export function Notes() {
  const k = useKurisu()
  const { filter, noteId } = k.route
  const [pane, setPane] = useState<'tree' | 'list'>('list')
  const [focus, setFocus] = useState(false)
  const [dialog, setDialog] = useState<Dialog>(null)
  const [folderMenu, setFolderMenu] = useState(false)
  const [root, setRoot] = useState<HTMLDivElement | null>(null)
  const active = noteId ? 'note' : pane

  const pick = (f: NoteFilter) => { setPane('list'); k.goto({ view: 'notes', filter: f }) }
  const onKeyDown = (e: KeyboardEvent) => {
    if ((e.ctrlKey || e.metaKey) && e.key === '\\') { e.preventDefault(); setFocus((f) => !f) }
  }

  const currentFolder = filter.kind === 'folder' ? filter.path : ''

  const deleteFolder = async (path: string) => {
    try {
      const r = await kurisuApi.deleteFolder(path, false)
      toast(r.trashed ? `Pasta apagada; ${r.trashed} notas na lixeira` : 'Pasta apagada', { tone: 'info' })
    } catch (e) {
      const m = e instanceof Error ? /A pasta tem (\d+) nota/.exec(e.message) : null
      if (!m) { toast('Não foi possível apagar a pasta.', { tone: 'error' }); return }
      const ok = await confirm({
        title: `Apagar a pasta “${path.split('/').pop()}”?`,
        body: `Ela tem ${m[1]} nota(s) (contando as subpastas). Elas vão para a lixeira, de onde dá para restaurar.`,
        confirmLabel: 'Apagar a pasta', danger: true,
      })
      if (!ok) return
      try { const r = await kurisuApi.deleteFolder(path, true); toast(`Pasta apagada; ${r.trashed ?? 0} notas na lixeira`, { tone: 'info' }) }
      catch { toast('Não foi possível apagar a pasta.', { tone: 'error' }); return }
    }
    k.reload()
    k.goto({ view: 'notes', filter: { kind: 'all' } })
  }

  const folderItems: MenuItem[] = filter.kind === 'folder' ? [
    { id: 'rename', label: 'Renomear a pasta…', onSelect: () => setDialog({ kind: 'rename-folder', path: filter.path }) },
    { id: 'sub', label: 'Nova subpasta…', onSelect: () => setDialog({ kind: 'new-folder', initial: `${filter.path}/` }) },
    { id: 'delete', label: 'Apagar a pasta…', onSelect: () => void deleteFolder(filter.path) },
  ] : []

  const head = (
    <div className="kr-list-top">
      <button type="button" className="kr-back" onClick={() => setPane('tree')}><Icon name="left" size={14} /> Pastas</button>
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
      <div ref={setRoot} className="kr-notes" data-pane={active} data-focus={focus ? 'true' : 'false'} onKeyDown={onKeyDown}>
        <aside className="kr-side" aria-label="Pastas e tags" inert={focus}>
          <div className="kr-side-head">
            <span className="kr-brand"><Icon name="knowledge" size={16} /> Caderno</span>
            <button type="button" className="kr-newfolder" onClick={() => setDialog({ kind: 'new-folder', initial: currentFolder ? `${currentFolder}/` : '' })}>
              <Icon name="folder" size={14} /> Nova pasta
            </button>
          </div>
          <FolderTree filter={filter} onPick={pick} />
        </aside>

        <div className="kr-col-list" inert={focus}>
          <NoteList filter={filter} selectedId={noteId} onOpen={(id) => k.openNote(id)} head={head} />
        </div>

        <main className="kr-col-note">
          {noteId
            ? <NoteWorkspace noteId={noteId} onBack={() => k.goto({ view: 'notes', filter })} focus={focus} onFocus={() => setFocus((f) => !f)} tooltipParent={root} />
            : <EmptyState icon="journal" title="Escolha uma nota" hint="Ou comece uma nova: ela nasce na pasta que você está olhando."
                action={<button type="button" className="ds-btn ds-primary" onClick={() => void k.newNote({ folder: currentFolder })}><Icon name="add" size={16} /> Nova nota</button>} />}
        </main>
      </div>

      {dialog?.kind === 'new-folder' && (
        <NameDialog title="Nova pasta" label="Nome da pasta" hint="Use / para criar uma subpasta (Faculdade/Cálculo)." initial={dialog.initial} confirmLabel="Criar"
          onClose={() => setDialog(null)}
          onSubmit={async (path) => { await kurisuApi.createFolder(path); k.reload(); pick({ kind: 'folder', path: path.replace(/^\/+|\/+$/g, '') }) }} />
      )}
      {dialog?.kind === 'rename-folder' && (
        <NameDialog title="Renomear a pasta" label="Novo caminho" hint="Mudar o caminho move as notas junto." initial={dialog.path} confirmLabel="Renomear"
          onClose={() => setDialog(null)}
          onSubmit={async (path) => {
            const r = await kurisuApi.renameFolder(dialog.path, path)
            k.reload()
            pick({ kind: 'folder', path: path.replace(/^\/+|\/+$/g, '') })
            if (r.rewritten_links > 0) toast(`Pasta renomeada · ${r.rewritten_links} ${r.rewritten_links === 1 ? 'link atualizado' : 'links atualizados'}`, { tone: 'success' })
          }} />
      )}
    </Page>
  )
}
