import type { OpenIntent } from '../../lib/tabLayout'
// Explorador do Caderno (spec 090, fase 2): a lateral inteira. Cabeçalho Kurisu, modos Arquivos · Busca · Tags, rodapé
// com o total de notas e o separador que ajusta a largura. Fica montado em todas as telas do Caderno; por isso a árvore
// mantém rolagem e pastas abertas ao trocar de tela, de modo ou ao fechar a gaveta do celular.

import { useCallback, useEffect, useMemo, useRef, useState, type PointerEvent as RPointerEvent } from 'react'
import { createPortal } from 'react-dom'
import { Button, ErrorState, Icon, IconButton, LoadingState, Menu, usePortalRoot, useShellSide, type IconName, type MenuItem } from '../../../../design'
import { toast } from '../../../../design/headless/toast'
import { useHotkeys } from '../../../../design/headless/useHotkeys'
import { useKurisu, type SideMode } from '../../context'
import { fileRows, folderOfRow, tagRows, withAncestors, type TreeRow } from '../../lib/explorer'
import { codeNoteBody, drawingBody } from '../../lib/newNotes'
import { sameFilter } from '../../lib/routes'
import { parentOf, resolveDrop, shiftDrop, zoneAt, type TreeDrop } from '../../lib/treeDnd'
import { deleteFolder, moveFile, pinFile, renameFolder, runDrop, trashFile } from '../../lib/treeOps'
import type { ExplorerFile, NoteFilter, SpaceChoice } from '../../types'
import { MoveDialog, NameDialog } from '../Dialogs'
import { MoveFolderDialog, treeMenuItems } from '../FolderActions'
import { NoteList } from '../NoteList'
import { KurisuMenu } from './KurisuMenu'
import { VirtualTree, type DropHint, type TreeHandle } from './VirtualTree'
import './explorer.css'

const MODES: { id: SideMode; label: string; icon: IconName }[] = [
  { id: 'files', label: 'Arquivos', icon: 'files' }, { id: 'search', label: 'Busca', icon: 'search' }, { id: 'tags', label: 'Tags', icon: 'tags' },
]
/** Limites da largura escolhida à mão (visual.md §2). O CSS ainda limita a 40% da tela. */
const WIDTH = { min: 240, max: 480, step: 8 }

type Dialog = { kind: 'move-folder' | 'rename-folder'; path: string } | { kind: 'move-file'; file: ExplorerFile }

interface Props {
  spaces: { value: SpaceChoice; label: string; icon: IconName }[]
  onSpace: (space: SpaceChoice) => void
}

export function Explorer({ spaces, onSpace }: Props) {
  const [menuOpen, setMenuOpen] = useState(false) // navegação do cabeçalho Kurisu aberta?
  const k = useKurisu()
  const side = useShellSide()
  const portal = usePortalRoot()
  const { prefs, setPrefs, mode, setMode, explorer: ix, tree } = k
  const { noteId, filter } = k.route
  const files = useRef<TreeHandle>(null)
  const search = useRef<HTMLInputElement>(null)
  const brand = useRef<HTMLButtonElement>(null)
  const [create, setCreate] = useState(false)
  const [ctx, setCtx] = useState<{ row: TreeRow; x: number; y: number } | null>(null)
  const [dialog, setDialog] = useState<Dialog | null>(null)
  // Busca e Tags só são montadas na primeira visita (não gastam consulta à toa) e depois ficam, com a rolagem delas.
  const [seen, setSeen] = useState<SideMode[]>([mode])
  useEffect(() => setSeen((s) => (s.includes(mode) ? s : [...s, mode])), [mode])

  // Alvo de toque de 44 px em tela de toque ou no celular; 28 px com mouse.
  const coarse = typeof window !== 'undefined' && window.matchMedia('(pointer: coarse)').matches
  const rowHeight = side.isPhone || coarse ? 44 : 28

  const expanded = useMemo(() => new Set(prefs.expanded), [prefs.expanded])
  const collapsed = useMemo(() => new Set(prefs.collapsed), [prefs.collapsed])
  const rows = useMemo(() => fileRows(ix, expanded, !prefs.favoritesClosed), [ix, expanded, prefs.favoritesClosed])
  const tags = useMemo(() => tagRows(tree?.tags ?? [], collapsed), [tree, collapsed])

  // ── revelar ──
  // Abre só as pastas acima do alvo; os outros ramos ficam como estão. Uma vez por alvo: recarregar a árvore não
  // reabre a pasta que a pessoa acabou de fechar.
  const target = noteId ? `file:${noteId}` : k.route.view === 'notes' && filter.kind === 'folder' ? `folder:${filter.path}` : null
  const revealed = useRef<string | null>(null)
  const revealRev = k.tabActions?.revealRev
  useEffect(() => { revealed.current = null }, [revealRev])
  const pending = useRef<string[] | null>(null)
  useEffect(() => {
    if (!target) { revealed.current = null; return }
    if (revealed.current === target || !tree) return
    const file = noteId ? ix.byId.get(noteId) : undefined
    if (noteId && !file) return // nota recém-criada: espera a árvore nova chegar
    revealed.current = target
    const need = withAncestors(file ? file.folder : (filter as { path: string }).path).filter((p) => !expanded.has(p))
    if (need.length) setPrefs({ expanded: [...prefs.expanded, ...need] })
    pending.current = file ? [target, `fav:${noteId}`] : [target]
  }, [revealRev, target, tree, ix, noteId, filter, expanded, prefs.expanded, setPrefs])
  // Rola depois que as pastas abertas já viraram linhas.
  useEffect(() => {
    if (!pending.current || !rows.some((r) => r.key === pending.current![0])) return
    files.current?.reveal(pending.current)
    pending.current = null
  }, [rows, target, revealRev])

  // ── ações das linhas ──
  const toggle = (row: TreeRow) => {
    if (row.kind === 'favorites') setPrefs({ favoritesClosed: !prefs.favoritesClosed })
    else if (row.kind === 'folder') setPrefs({ expanded: expanded.has(row.path) ? prefs.expanded.filter((p) => p !== row.path) : [...prefs.expanded, row.path] })
    else if (row.kind === 'tag') setPrefs({ collapsed: collapsed.has(row.key) ? prefs.collapsed.filter((x) => x !== row.key) : [...prefs.collapsed, row.key] })
  }
  const activate = (row: TreeRow, intent?: OpenIntent) => {
    if (row.file) { k.openNote(row.file.id, { intent }); side.closeDrawer(); return }
    if (row.kind === 'tag') { k.pickFilter({ kind: 'tag', path: row.path }, 'tags'); return }
    if (row.kind === 'folder') k.setDest(row.path)
    toggle(row)
  }
  const collapseAll = () => {
    const before = prefs.expanded
    if (!before.length) return
    setPrefs({ expanded: [] })
    toast('Pastas recolhidas', { undo: () => setPrefs({ expanded: before }) })
  }
  const newIn = (folder?: string) => { void k.newNote(folder === undefined ? undefined : { folder }).then((id) => { if (id) side.closeDrawer() }) }

  const menuItems = ({ kind, path, file }: TreeRow): MenuItem[] => {
    if (file) return [
      { id: 'open', label: 'Abrir', onSelect: () => { k.openNote(file.id); side.closeDrawer() } },
      { id: 'pin', label: file.pinned ? 'Soltar dos Favoritos' : 'Fixar nos Favoritos', onSelect: () => void pinFile(k, file) },
      { id: 'move', label: 'Mover ou renomear…', onSelect: () => setDialog({ kind: 'move-file', file }) },
      { id: 'graph', label: 'Ver no grafo', onSelect: () => { k.goto({ view: 'graph', filter: { kind: 'all' }, graphFrom: file.id }); side.closeDrawer() } },
      { id: 'trash', label: 'Mandar para a lixeira', onSelect: () => void trashFile(k, file) },
    ]
    if (kind === 'tag') return [
      { id: 'list', label: 'Ver as notas', onSelect: () => k.pickFilter({ kind: 'tag', path }, 'tags') },
      ...treeMenuItems(k, 'tag', path, () => {}),
    ]
    return [
      { id: 'new', label: 'Nova nota aqui', onSelect: () => newIn(path) },
      { id: 'sub', label: 'Nova subpasta…', onSelect: () => k.newFolder(`${path}/`) },
      { id: 'list', label: 'Ver as notas com prévia', onSelect: () => k.pickFilter({ kind: 'folder', path }, 'search') },
      { id: 'rename', label: 'Renomear a pasta…', onSelect: () => setDialog({ kind: 'rename-folder', path }) },
      ...treeMenuItems(k, 'folder', path, (p) => setDialog({ kind: 'move-folder', path: p })),
      { id: 'delete', label: 'Apagar a pasta…', onSelect: () => void deleteFolder(k, path) },
    ]
  }
  const openMenu = (row: TreeRow, at: { x: number; y: number }) => { if (row.kind !== 'favorites') setCtx({ row, ...at }) }
  const closeMenu = useCallback(() => { setCtx(null); files.current?.focus() }, [])

  // ── arrastar e soltar ──
  /** O que aconteceria ao soltar aqui. Arquivo: vai para a pasta da linha. Pasta: antes, depois ou dentro. */
  const plan = (drag: TreeRow, over: TreeRow | null, rel: number): { hint: DropHint; folder?: string; drop?: TreeDrop } | null => {
    if (over?.kind === 'favorites' || over?.kind === 'favorite') return null
    const into = over ? folderOfRow(over) : ''
    const mark = over ? { key: into && over.kind !== 'folder' ? `folder:${into}` : over.key, zone: 'child' as const } : { key: rows[rows.length - 1].key, zone: 'after' as const }
    if (drag.file) {
      // Na visão Trabalho a raiz é de outro espaço: a nota sumiria da tela.
      if (into === drag.file.folder || (!into && prefs.space === 'work')) return null
      return { hint: mark, folder: into }
    }
    if (drag.kind === 'folder' && over?.kind === 'folder') {
      const zone = zoneAt(rel)
      const drop = resolveDrop('folder', ix.folders, drag.path, over.path, zone)
      return drop && { hint: { key: over.key, zone }, drop }
    }
    // Pasta sobre um arquivo ou no espaço vazio: entra na pasta dele (ou vai para a raiz).
    if (drag.kind === 'folder' && into && into !== parentOf(drag.path)) {
      const drop = resolveDrop('folder', ix.folders, drag.path, into, 'child')
      return drop && { hint: mark, drop }
    }
    return null
  }
  const planTag = (drag: TreeRow, over: TreeRow | null, rel: number) => {
    if (!over) return null
    const zone = zoneAt(rel, false)
    const drop = resolveDrop('tag', tree?.tags ?? [], drag.path, over.path, zone)
    return drop && { hint: { key: over.key, zone }, drop }
  }
  const drop = (p: ReturnType<typeof plan>, drag: TreeRow) => {
    if (p?.drop) void runDrop(k, p.drop)
    else if (p && drag.file && p.folder !== undefined) void moveFile(k, drag.file, p.folder)
  }
  const shift = (row: TreeRow, dir: -1 | 1) => {
    if (row.kind !== 'folder' && row.kind !== 'tag') return
    const d = shiftDrop(row.kind, row.kind === 'folder' ? ix.folders : tree?.tags ?? [], row.path, dir)
    if (d) void runDrop(k, d)
  }

  const chooseMode = (m: SideMode) => { setMode(m); if (m === 'search') requestAnimationFrame(() => search.current?.focus()) }
  useHotkeys([{ keys: '/', handler: (e) => { e.preventDefault(); side.show(); chooseMode('search') } }], !k.legacyNav)

  // ── largura ──
  const grip = (e: RPointerEvent<HTMLDivElement>) => {
    const app = e.currentTarget.closest<HTMLElement>('.ds-app')
    if (!app || e.button !== 0) return
    e.preventDefault()
    const el = e.currentTarget
    const left = app.getBoundingClientRect().left
    let width = prefs.sideWidth
    el.setPointerCapture(e.pointerId)
    app.dataset.dsResizing = ''
    // Durante o gesto só a variável CSS muda (sem redesenhar o React); a escolha é guardada ao soltar.
    const move = (ev: PointerEvent) => { width = Math.round(Math.min(WIDTH.max, Math.max(WIDTH.min, ev.clientX - left))); app.style.setProperty('--ds-side-w', `${width}px`) }
    const end = () => {
      el.removeEventListener('pointermove', move); el.removeEventListener('pointerup', end); el.removeEventListener('pointercancel', end)
      delete app.dataset.dsResizing
      if (width !== prefs.sideWidth) setPrefs({ sideWidth: width })
    }
    el.addEventListener('pointermove', move); el.addEventListener('pointerup', end); el.addEventListener('pointercancel', end)
  }
  const nudge = (el: HTMLElement, by: number) => setPrefs({ sideWidth: Math.min(WIDTH.max, Math.max(WIDTH.min, (prefs.sideWidth ?? Math.round(el.parentElement!.getBoundingClientRect().width)) + by)) })

  // Notas ainda não enviadas ao repositório ganham um ponto (as pendentes são recentes, então estão no índice).
  const unsynced = useMemo(() => new Set(k.syncEnabled ? k.index.filter((n) => n.sync === 'pending').map((n) => n.id) : []), [k.index, k.syncEnabled])
  const renderRow = (row: TreeRow) => (
    <>
      {row.depth > 0 && row.kind !== 'favorite' && <span className="kr-x-guides" aria-hidden="true" />}
      {row.expanded !== undefined
        ? <span className="kr-x-caret" onClick={row.kind === 'tag' ? (e) => { e.stopPropagation(); toggle(row) } : undefined}><Icon name="right" size={14} /></span>
        : <span className="kr-x-caret" />}
      {row.kind === 'tag' ? <span className="kr-x-hash" aria-hidden="true">#</span>
        : row.kind !== 'favorites' && <Icon className="kr-x-icon" size={15} name={row.kind === 'folder' ? (row.expanded ? 'folder-open' : 'folder') : row.kind === 'favorite' ? 'star' : row.file?.kind === 'drawing' ? 'pen' : row.file?.kind === 'code' ? 'code' : 'page'} />}
      <span className="kr-x-name">{row.label}</span>
      {row.kind === 'folder' && row.node?.space && (
        <span className="kr-x-space" role="img" aria-label={row.node.space === 'work' ? 'Pasta de Trabalho' : 'Pasta Pessoal'}><Icon name={row.node.space === 'work' ? 'work' : 'personal'} size={12} /></span>
      )}
      {row.kind === 'tag' && <span className="kr-x-count">{row.node!.count}</span>}
      {row.file && unsynced.has(row.file.id) && <i className="kr-pend" role="img" aria-label="Ainda não sincronizada com o repositório" />}
      {row.kind !== 'favorites' && (
        <button type="button" className="kr-x-more" tabIndex={-1} aria-label={`Ações de ${row.label}`}
          onClick={(e) => { e.stopPropagation(); const r = e.currentTarget.getBoundingClientRect(); openMenu(row, { x: r.left, y: r.bottom }) }}>
          <Icon name="more" size={14} />
        </button>
      )}
    </>
  )

  const listing = filter.kind === 'tag' || filter.kind === 'untagged'
  const clear = (label: string, to: SideMode) => (
    <Button size="sm" variant="ghost" icon="left" onClick={() => k.pickFilter({ kind: 'all' }, to)}>{label}</Button>
  )
  const openFromList = (id: string, intent?: OpenIntent) => { k.openNote(id, { intent }); side.closeDrawer() }
  const waiting = !tree && (k.treeFailed ? <ErrorState onRetry={k.retryTree} /> : <LoadingState variant="row" count={6} />)
  const total = tree?.counts.all ?? 0
  const pane = (id: SideMode) => ({ className: 'kr-x-pane', 'data-on': mode === id ? '' : undefined, inert: mode !== id || menuOpen, id: `kr-x-${id}`, role: 'tabpanel', 'aria-label': MODES.find((m) => m.id === id)!.label })
  const dest = k.dest

  return (
    <div className="kr-x" data-kurisu-caderno="">
      <header className="kr-x-head">
        <button ref={brand} type="button" className="kr-x-brand" aria-expanded={menuOpen} aria-label="Kurisu: abrir a navegação do Caderno" title="Início, Flashcards, Grafo, Lixeira e mais" onClick={() => setMenuOpen(!menuOpen)}>
          <Icon name="notebook" size={19} /><strong>Kurisu</strong><Icon name="down" size={14} />
        </button>
        <span className="kr-x-new">
          <IconButton icon="note-add" size={16} label={dest ? `Nova nota em ${dest}` : 'Nova nota'} onClick={() => newIn()} />
          <span className="kr-menu">
            <IconButton icon="down" size={12} label="Mais jeitos de criar" aria-expanded={create} onClick={() => setCreate((v) => !v)} />
            {create && (
              <Menu className="ds-menu-r" label="Criar" onClose={() => setCreate(false)} items={[
                { id: 'daily', label: 'Nota de hoje', onSelect: () => { void k.openDaily(); side.closeDrawer() } },
                { id: 'drawing', label: 'Novo desenho', onSelect: () => { void k.newNote({ title: 'Novo desenho', body: drawingBody('Novo desenho') }); side.closeDrawer() } },
                { id: 'code', label: 'Nota de código', onSelect: () => { void k.newNote({ title: 'Nova nota de código', body: codeNoteBody('Nova nota de código') }); side.closeDrawer() } },
                { id: 'template', label: 'A partir de um modelo…', onSelect: k.newFromTemplate },
                { id: 'folder', label: 'Nova pasta…', onSelect: () => k.newFolder(dest ? `${dest}/` : '') },
              ]} />
            )}
          </span>
        </span>
        <IconButton icon="collapse-all" size={16} label="Recolher todas as pastas" disabled={!prefs.expanded.length} onClick={collapseAll} />
        <IconButton icon="side-close" size={16} label="Ocultar o explorador" onClick={side.hide} />
      </header>

      <div className="kr-x-body">
        {menuOpen && <KurisuMenu spaces={spaces} onSpace={onSpace} onClose={() => { setMenuOpen(false); brand.current?.focus() }} />}
        <div className="kr-x-modes" role="tablist" aria-label="Modos do explorador" inert={menuOpen}
          onKeyDown={(e) => {
            const by = e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0
            if (!by) return
            e.preventDefault()
            const next = MODES[(MODES.findIndex((m) => m.id === mode) + by + MODES.length) % MODES.length].id
            setMode(next)
            e.currentTarget.querySelector<HTMLElement>(`[aria-controls="kr-x-${next}"]`)?.focus()
          }}>
          {MODES.map((m) => (
            <button key={m.id} type="button" role="tab" aria-selected={mode === m.id} aria-controls={`kr-x-${m.id}`} tabIndex={mode === m.id ? 0 : -1} onClick={() => chooseMode(m.id)}>
              <Icon name={m.icon} size={16} />{m.label}
            </button>
          ))}
        </div>
        <div className="kr-x-cards" inert={menuOpen}>
          <button type="button" className="ds-nav-item kr-x-nav" aria-current={k.route.view === 'cards' && !k.route.review ? 'page' : undefined}
            onClick={() => { k.goto('cards'); side.closeDrawer() }}>
            <Icon name="cards" size={16} /><span className="kr-x-name">Flashcards</span><Icon name="right" size={14} />
          </button>
        </div>
        {tree && k.treeFailed && (
          <p className="kr-x-stale" role="status">Sem conexão: mostrando a última lista. <button type="button" onClick={k.retryTree}>Tentar de novo</button></p>
        )}
        <div className="kr-x-panes">
          <div {...pane('files')}>
            {waiting || (
              <VirtualTree ref={files} label="Arquivos" rows={rows} rowHeight={rowHeight} onActivate={activate} onToggle={toggle} onMenu={openMenu} onShift={shift}
                isSelected={(r) => (r.file ? r.file.id === noteId : r.kind === 'folder' && r.path === dest)}
                canDrag={(r) => !k.treeFailed && (r.kind === 'folder' || r.kind === 'file' || r.kind === 'favorite')}
                dropAt={(d, o, rel) => plan(d, o, rel)?.hint ?? null} onDrop={(d, o, rel) => drop(plan(d, o, rel), d)}>
                {renderRow}
              </VirtualTree>
            )}
            {tree && total === 0 && !ix.folders.length && (
              <p className="kr-x-empty">{prefs.space === 'all' ? 'Seu caderno começa aqui.' : `Nada em ${prefs.space === 'work' ? 'Trabalho' : 'Pessoal'} ainda.`} <button type="button" onClick={() => newIn()}>Criar uma nota</button></p>
            )}
          </div>
          <div {...pane('search')}>
            {seen.includes('search') && (
              <NoteList filter={listing ? { kind: 'all' } : filter} selectedId={noteId} onOpen={openFromList} searchRef={search}
                head={!listing && filter.kind !== 'all' ? clear('Todas as notas', 'search') : undefined} />
            )}
          </div>
          <div {...pane('tags')}>
            {seen.includes('tags') && (waiting || (listing
              ? <NoteList filter={filter} selectedId={noteId} onOpen={openFromList} noSearch head={clear('Todas as tags', 'tags')} />
              : (
                <>
                  <button type="button" className="kr-x-untagged" onClick={() => k.pickFilter({ kind: 'untagged' } satisfies NoteFilter, 'tags')}>
                    <Icon name="minus" size={15} /><span className="kr-x-name">Sem tag</span><span className="kr-x-count">{tree!.counts.untagged}</span>
                  </button>
                  {tags.length
                    ? (
                      <VirtualTree label="Tags" rows={tags} rowHeight={rowHeight} onActivate={activate} onToggle={toggle} onMenu={openMenu} onShift={shift}
                        isSelected={(r) => sameFilter(filter, { kind: 'tag', path: r.path })} canDrag={() => !k.treeFailed}
                        dropAt={(d, o, rel) => planTag(d, o, rel)?.hint ?? null} onDrop={(d, o, rel) => { const p = planTag(d, o, rel); if (p) void runDrop(k, p.drop) }}>
                        {renderRow}
                      </VirtualTree>
                    )
                    : <p className="kr-x-empty">Escreva #tag em uma nota e ela aparece aqui.</p>}
                </>
              )))}
          </div>
        </div>
      </div>

      <footer className="kr-x-foot"><span>{prefs.space === 'all' ? 'Caderno' : prefs.space === 'work' ? 'Trabalho' : 'Pessoal'}</span><span>{tree ? `${total.toLocaleString('pt-BR')} ${total === 1 ? 'nota' : 'notas'}` : ''}</span></footer>

      {!side.isPhone && (
        <div className="kr-x-grip" role="separator" tabIndex={0} aria-orientation="vertical" aria-label="Largura do explorador" title="Arraste para ajustar; dois cliques voltam ao automático"
          aria-valuemin={WIDTH.min} aria-valuemax={WIDTH.max} aria-valuenow={prefs.sideWidth ?? 320} aria-valuetext={prefs.sideWidth ? `${prefs.sideWidth} pixels` : 'automática'}
          onPointerDown={grip} onDoubleClick={() => setPrefs({ sideWidth: null })}
          onKeyDown={(e) => {
            const by = e.key === 'ArrowLeft' ? -WIDTH.step : e.key === 'ArrowRight' ? WIDTH.step : 0
            if (by) { e.preventDefault(); nudge(e.currentTarget, by) } else if (e.key === 'Enter') setPrefs({ sideWidth: null })
          }} />
      )}

      {ctx && portal && createPortal(
        <span className="kr-x-ctx" style={{ left: ctx.x, top: ctx.y }}><Menu key={`${ctx.row.key}:${ctx.x}:${ctx.y}`} label={`Ações de ${ctx.row.label}`} items={menuItems(ctx.row)} onClose={closeMenu} /></span>, portal,
      )}
      {dialog?.kind === 'move-folder' && <MoveFolderDialog k={k} path={dialog.path} onClose={() => setDialog(null)} />}
      {dialog?.kind === 'move-file' && <MoveDialog note={dialog.file} onClose={() => setDialog(null)} />}
      {dialog?.kind === 'rename-folder' && (
        <NameDialog title="Renomear a pasta" label="Novo caminho" hint="Mudar o caminho move as notas junto." initial={dialog.path} confirmLabel="Renomear"
          onClose={() => setDialog(null)} onSubmit={async (to) => { await renameFolder(k, dialog.path, to) }} />
      )}
    </div>
  )
}
