// Laboratório: CADERNO (editor de Markdown da Kurisu), protótipo para aprovação. Tudo é fictício e roda em memória:
// notas de exemplo, sem backend. A sensação do editor segue a pesquisa estilo Bear (3 colunas, #tags aninhadas,
// marcadores na margem, Markdown híbrido, cápsula BIU, modo foco, sumário); o entorno usa só o Design System.
// Engine: CodeMirror 6 (o texto vive no EditorState; o React recebe o texto com debounce). Se aprovado, o editor
// sobe para src/design/ (componente NoteEditor) e vira a base de pages/kurisu/.

import { EditorView } from '@codemirror/view'
import type { EditorState } from '@codemirror/state'
import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties } from 'react'
import { AgentScope, Button, EmptyState, Icon, IconButton, SegmentedControl, Stars } from '../../../design'
import type { IconName } from '../../../design'
import { fmtRelative, todayISO } from '../../../design/core/format'
import { toast } from '../../../design/headless/toast'
import { insertLink, setHeading, setListKind, toggleWrap } from '../../../design/ui/note-editor/commands'
import { createDemoNotes, DEMO_AGENTS, DEMO_PEOPLE, DEMO_REFS, type DemoNote } from './notebook/demoNotes'
import { createNoteState } from '../../../design/ui/note-editor/editor'
import { buildFolderTree, buildTagTree, extractOutline, extractTags, folderOf, matchesTag, previewOf, readingMinutes, titleOf, wordCount, type TagNode } from '../../../design/core/notes'
import '../../../design/ui/note-editor/note-editor.css'
import './notebook/notebook.css'

// O que a lista de notas está mostrando: tudo, só sem tag, uma tag (e suas filhas) ou uma pasta.
type Filter = { kind: 'all' } | { kind: 'untagged' } | { kind: 'tag'; path: string } | { kind: 'folder'; path: string }
// Painel visível no celular (no desktop os três aparecem juntos): tags → lista → nota.
type Pane = 'tags' | 'list' | 'note'
// Cor de destaque do protótipo: a da Kurisu ou a da Makima.
type Accent = 'kurisu' | 'makima'

// Nota + dados derivados do texto (título, tags, prévia), recalculados quando o texto muda.
interface NoteView extends DemoNote { title: string; tags: string[]; preview: string }

// Normaliza para busca: sem acento e em minúsculas ("Ação" casa com "acao").
const norm = (s: string) => s.normalize('NFD').replace(/\p{Diacritic}/gu, '').toLowerCase()

/** Texto do cabeçalho da lista para o filtro atual. */
function filterLabel(f: Filter): string {
  return f.kind === 'all' ? 'Todas as notas' : f.kind === 'untagged' ? 'Sem tag' : f.kind === 'tag' ? `#${f.path}` : f.path
}

/** Diz se a nota entra no filtro (tag aninhada conta as filhas; pasta casa pelo prefixo do caminho). */
function matches(n: NoteView, f: Filter): boolean {
  if (f.kind === 'all') return true
  if (f.kind === 'untagged') return n.tags.length === 0
  if (f.kind === 'tag') return matchesTag(n.tags, f.path)
  return n.path.startsWith(`${f.path}/`)
}

/** Protótipo do Caderno da Kurisu (3 colunas + editor CodeMirror), tudo em memória; base de `pages/kurisu/`. */
export function LabNotebook() {
  // “Hoje” no fuso local.
  const today = useMemo(() => todayISO(), [])
  const [notes, setNotes] = useState<DemoNote[]>(() => createDemoNotes(todayISO())) // notas de demonstração, só em memória
  const [selectedId, setSelectedId] = useState('n1') // nota aberta
  const [filter, setFilter] = useState<Filter>({ kind: 'all' }) // filtro da lista (tudo, pasta, tag…)
  const [query, setQuery] = useState('') // busca da lista
  const [collapsed, setCollapsed] = useState<Set<string>>(() => new Set()) // pastas recolhidas na barra lateral
  const [tagsOpen, setTagsOpen] = useState(true) // seção de tags aberta?
  const [focus, setFocus] = useState(false) // modo foco (só o editor)
  const [capsule, setCapsule] = useState(true) // cápsula de ferramentas visível?
  const [info, setInfo] = useState(false) // painel de informações da nota aberto?
  const [pane, setPane] = useState<Pane>('list') // painel visível no celular (lista ou nota)
  const [accent, setAccent] = useState<Accent>('kurisu') // cor de acento do laboratório
  const [font, setFont] = useState<'sans' | 'serif'>('sans') // fonte do editor

  // Refs (não estado): o editor CodeMirror vive fora do ciclo do React e precisa sempre do valor mais novo sem re-renderizar.
  const rootRef = useRef<HTMLDivElement>(null)
  const hostRef = useRef<HTMLDivElement>(null)
  const viewRef = useRef<EditorView | null>(null)
  // Cache de EditorState por nota: trocar de nota e voltar preserva cursor e histórico de desfazer.
  const statesRef = useRef(new Map<string, EditorState>())
  const currentId = useRef(selectedId)
  const typingTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  const notesRef = useRef(notes)
  notesRef.current = notes

  // Notas com título, tags e prévia calculados do texto.
  const meta = useMemo<NoteView[]>(() => notes.map((n) => ({ ...n, title: titleOf(n.body), tags: extractTags(n.body), preview: previewOf(n.body) })), [notes])
  // Árvore de tags, contagem de notas sem tag e árvore de pastas.
  const tree = useMemo(() => buildTagTree(meta), [meta])
  const untaggedCount = useMemo(() => meta.filter((n) => n.tags.length === 0).length, [meta])
  const folders = useMemo(() => buildFolderTree(meta), [meta])

  // Notas da lista: filtradas e ordenadas (fixadas primeiro, depois as mais recentes).
  const visible = useMemo(() => {
    const q = norm(query.trim())
    return meta
      .filter((n) => matches(n, filter) && (!q || norm(`${n.title} ${n.body}`).includes(q)))
      .sort((a, b) => Number(!!b.pinned) - Number(!!a.pinned) || b.updated.localeCompare(a.updated))
  }, [meta, filter, query])

  const selected = meta.find((n) => n.id === selectedId) ?? null

  // ── ponte com o editor: tudo por ref, para o EditorState (de vida longa) nunca ficar com função velha ─────────────
  const commit = useCallback((id: string, text: string) => {
    setNotes((cur) => cur.map((n) => (n.id === id && n.body !== text ? { ...n, body: text, updated: today } : n)))
  }, [today])

  // Marca "digitando" por 1,6 s: o CSS esconde a interface ao redor para dar foco ao texto.
  const markTyping = useCallback(() => {
    const el = rootRef.current
    if (!el) return
    el.dataset.typing = 'true'
    clearTimeout(typingTimer.current)
    typingTimer.current = setTimeout(() => { el.dataset.typing = 'false' }, 1600)
  }, [])

  // Cria a nota (na pasta/tag do filtro atual, ou em Inbox), seleciona e põe o cursor no fim.
  const createNote = useCallback((title: string, where?: { tag?: string; folder?: string }) => {
    const id = `n${Date.now()}`
    const body = `# ${title}\n\n${where?.tag ? `#${where.tag}\n\n` : ''}`
    setNotes((cur) => [{ id, path: `${where?.folder || 'Inbox'}/${title}.md`, body, updated: today }, ...cur])
    setSelectedId(id)
    setPane('note')
    setTimeout(() => { const v = viewRef.current; if (v) { v.dispatch({ selection: { anchor: v.state.doc.length } }); v.focus() } }, 0)
  }, [today])

  // Funções entregues ao editor via ref: o EditorState vive muito tempo e, sem isso, guardaria versões velhas delas.
  const api = useRef({ createNote, commit })
  api.current = { createNote, commit }
  const uiRef = useRef({ filter, setFilter, setPane })
  uiRef.current = { filter, setFilter, setPane }

  // Devolve (ou cria) o estado do editor da nota, com os provedores de dados do autocomplete (`[[`, `#`, `@`, `/`).
  const stateFor = useCallback((id: string): EditorState => {
    const cached = statesRef.current.get(id)
    if (cached) return cached
    const note = notesRef.current.find((n) => n.id === id)
    return createNoteState(note?.body ?? '', {
      tooltipParent: rootRef.current ?? undefined,
      onType: markTyping,
      onDoc: (text) => api.current.commit(id, text),
      data: {
        notes: (q) => notesRef.current.map((n) => ({ id: n.id, title: titleOf(n.body), path: n.path })).filter((n) => !q || norm(n.title).includes(norm(q))),
        tags: () => {
          const out: Array<{ path: string; count: number }> = []
          // Achata a árvore de tags numa lista de caminhos com contagem.
          const walk = (list: TagNode[]) => list.forEach((t) => { out.push({ path: t.path, count: t.count }); walk(t.children) })
          walk(buildTagTree(notesRef.current.map((n) => ({ tags: extractTags(n.body) }))))
          return out
        },
        people: (q) => DEMO_PEOPLE.filter((p) => !q || norm(p.name).includes(norm(q))),
        agents: () => DEMO_AGENTS,
        refs: (agent, q) => DEMO_REFS.filter((r) => r.agent === agent && (!q || norm(r.label).includes(norm(q)))),
      },
      preview: {
        resolveNote: ({ target }) => notesRef.current.some((n) => norm(titleOf(n.body)) === norm(target)),
        onOpenNote: ({ target }) => {
          const hit = notesRef.current.find((n) => norm(titleOf(n.body)) === norm(target))
          if (hit) { setSelectedId(hit.id); uiRef.current.setPane('note') } else api.current.createNote(target)
        },
        onTag: (tag) => { uiRef.current.setFilter({ kind: 'tag', path: tag }); uiRef.current.setPane('list') },
        onOpenLink: (href) => { if (/^https?:\/\//.test(href)) window.open(href, '_blank', 'noopener,noreferrer'); else toast(`Link: ${href}`) },
      },
    })
  }, [markTyping])

  // Monta o editor CodeMirror uma vez e o destrói ao sair (guardando o estado da nota aberta).
  useEffect(() => {
    const parent = hostRef.current
    if (!parent) return
    const view = new EditorView({ parent, state: stateFor(currentId.current) })
    viewRef.current = view
    const states = statesRef.current
    return () => { states.set(currentId.current, view.state); view.destroy(); viewRef.current = null; clearTimeout(typingTimer.current) }
  }, [stateFor])

  // Trocou de nota: guarda o estado da anterior (cursor, desfazer) e carrega o da nova.
  useEffect(() => {
    const view = viewRef.current
    if (!view || currentId.current === selectedId) return
    statesRef.current.set(currentId.current, view.state)
    currentId.current = selectedId
    view.setState(stateFor(selectedId))
  }, [selectedId, stateFor])

  // ── ações ─────────────────────────────────────────────────────────────────────────────────────────────────────
  // Cria um manipulador que roda `fn` no editor, se ele existir.
  const withView = (fn: (v: EditorView) => void) => () => { const v = viewRef.current; if (v) fn(v) }
  // Escolhe um filtro e mostra a lista (no celular).
  const pick = (f: Filter) => { setFilter(f); setPane('list') }
  // Abre uma nota e mostra o editor.
  const open = (id: string) => { setSelectedId(id); setPane('note'); setInfo(false) }

  // Abre/fecha o painel de informações (salvando o texto antes de abrir).
  const toggleInfo = () => {
    const v = viewRef.current
    if (!info && v) commit(currentId.current, v.state.doc.toString())
    setInfo((x) => !x)
  }

  // Leva o cursor a uma posição do texto (clique no sumário).
  const jump = (from: number) => {
    const v = viewRef.current
    if (!v) return
    v.dispatch({ selection: { anchor: from }, effects: EditorView.scrollIntoView(from, { y: 'start', yMargin: 48 }) })
    v.focus()
    setInfo(false)
  }

  // Ctrl+\ liga/desliga o modo foco; Esc fecha o painel de informações.
  const onKeyDown = (e: React.KeyboardEvent) => {
    if ((e.ctrlKey || e.metaKey) && e.key === '\\') { e.preventDefault(); setFocus((f) => !f) }
    else if (e.key === 'Escape' && info) setInfo(false)
  }

  // Contagem de palavras da nota aberta.
  const words = selected ? wordCount(selected.body) : 0
  // Sumário (títulos) da nota aberta.
  const outline = useMemo(() => (selected ? extractOutline(selected.body) : []), [selected])
  // Recolhe/expande uma pasta.
  const toggleFolder = (path: string) => setCollapsed((cur) => { const n = new Set(cur); if (n.has(path)) n.delete(path); else n.add(path); return n })

  return (
    <section aria-label="Caderno, protótipo do editor de Markdown" className="nb-section">
      <header className="lab-intro">
        <h3>Caderno · editor de Markdown</h3>
        <p>Protótipo com notas de exemplo. Escreva de verdade: a sintaxe some fora do cursor, as <b>pastas</b> organizam a coluna da esquerda e as <b>#tags/aninhadas</b> filtram por assunto, e <b>[[</b>, <b>@</b>, <b>#</b> e <b>/</b> abrem o autocomplete. Ctrl+\ recolhe as colunas (modo foco).</p>
        <div className="nb-tools">
          <SegmentedControl label="Cor de destaque" value={accent} onChange={setAccent} options={[{ value: 'kurisu', label: 'Cor da Kurisu' }, { value: 'makima', label: 'Vermelho grafite' }]} />
          <SegmentedControl label="Fonte do texto" value={font} onChange={setFont} options={[{ value: 'sans', label: 'Sem serifa' }, { value: 'serif', label: 'Com serifa' }]} />
        </div>
      </header>

      <AgentScope agent={accent} className="nb-frame">
        <div ref={rootRef} className="nb-root" data-focus={focus ? 'true' : 'false'} data-pane={pane} data-font={font} onKeyDown={onKeyDown}
          onMouseMove={() => { const el = rootRef.current; if (el && el.dataset.typing === 'true') { el.dataset.typing = 'false'; clearTimeout(typingTimer.current) } }}>

          {/* 1. pastas (principal) e tags (secundário), em superfície escura nos dois temas */}
          <aside className="nb-tags" aria-label="Pastas e tags" inert={focus}>
            <div className="nb-tags-head">
              <span className="nb-brand"><Icon name="knowledge" size={16} /> Caderno</span>
              <button type="button" className="nb-new" onClick={() => createNote('Nova nota', filter.kind === 'folder' ? { folder: filter.path } : filter.kind === 'tag' ? { tag: filter.path } : undefined)}><Icon name="add" size={14} /> Nova nota</button>
            </div>
            <nav className="nb-tags-nav" aria-label="Navegar pelas notas">
              <ul>
                <li><TagRow label="Todas as notas" count={meta.length} icon="list" current={filter.kind === 'all'} onClick={() => pick({ kind: 'all' })} /></li>
              </ul>
              <p className="nb-section-title">Pastas</p>
              <ul>
                {folders.map((node) => (
                  <TagBranch key={node.path} kind="folder" node={node} depth={0} filter={filter} collapsed={collapsed} onToggle={toggleFolder} onPick={(path) => pick({ kind: 'folder', path })} />
                ))}
                {folders.length === 0 && <li className="nb-tags-empty">Crie uma pasta para organizar as notas.</li>}
              </ul>
              <button type="button" className="nb-section-title nb-section-toggle nb-section-quiet" aria-expanded={tagsOpen} onClick={() => setTagsOpen((x) => !x)}>
                <Icon name={tagsOpen ? 'down' : 'right'} size={12} /> Tags
              </button>
              {tagsOpen && (
                <ul>
                  <li><TagRow label="Sem tag" count={untaggedCount} icon="minus" current={filter.kind === 'untagged'} onClick={() => pick({ kind: 'untagged' })} /></li>
                  {tree.map((node) => (
                    <TagBranch key={node.path} kind="tag" node={node} depth={0} filter={filter} collapsed={collapsed} onToggle={toggleFolder} onPick={(path) => pick({ kind: 'tag', path })} />
                  ))}
                  {tree.length === 0 && <li className="nb-tags-empty">Digite #tag em uma nota.</li>}
                </ul>
              )}
            </nav>
          </aside>

          {/* 2. lista de notas */}
          <section className="nb-list" aria-label="Notas" inert={focus}>
            <div className="nb-list-head">
              <button type="button" className="nb-pane-back" onClick={() => setPane('tags')}><Icon name="left" size={14} /> Pastas</button>
              <label className="ds-search"><Icon name="search" size={15} /><input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Buscar nas notas" aria-label="Buscar nas notas" /></label>
              <p className="ds-mono nb-list-count">{filterLabel(filter)} · {visible.length} {visible.length === 1 ? 'nota' : 'notas'}</p>
            </div>
            <div className="nb-list-items" role="listbox" aria-label="Notas">
              {visible.map((n) => (
                <button key={n.id} type="button" role="option" aria-selected={n.id === selectedId} aria-current={n.id === selectedId ? 'true' : undefined} className="nb-note" onClick={() => open(n.id)}>
                  <b>{n.pinned && <Icon name="pin" size={12} />}{n.entity && <Icon name={n.entity.icon} size={12} />}{n.title}</b>
                  <span className="nb-note-prev">{n.preview || 'Sem texto'}</span>
                  <span className="ds-mono nb-note-meta">{fmtRelative(n.updated, today)}{folderOf(n.path) ? ` · ${folderOf(n.path).split('/').pop()}` : ''}</span>
                </button>
              ))}
              {visible.length === 0 && <EmptyState icon="search" title="Nenhuma nota aqui" hint="Tente outra busca ou outra pasta." action={<Button size="sm" icon="add" onClick={() => createNote(query.trim() || 'Nova nota')}>Criar nota</Button>} />}
            </div>
          </section>

          {/* 3. canvas do editor */}
          <main className="nb-canvas" aria-label="Editor">
            <div className="nb-doc">
              <div className="nb-page ds-note-doc" data-font={font}>
                {selected?.entity && (
                  <AgentScope agent={selected.entity.agent} className="nb-entity">
                    <span className="nb-entity-ico"><Icon name={selected.entity.icon} size={16} /></span>
                    <div className="nb-entity-main">
                      <b>{selected.entity.kind} · {selected.entity.agentName}</b>
                      <span>{[...selected.entity.facts].join(' · ')}</span>
                    </div>
                    {selected.entity.rating ? <Stars value={selected.entity.rating} /> : null}
                    <Button size="sm" variant="ghost" icon="link" onClick={() => toast(`Abriria o item na página da ${selected.entity?.agentName}`)}>Abrir na {selected.entity.agentName}</Button>
                  </AgentScope>
                )}
                <div ref={hostRef} className="nb-host ds-note-editor" />
              </div>
            </div>
          </main>

          <div className="nb-actions">
            <button type="button" className="nb-pane-back" onClick={() => setPane('list')}><Icon name="left" size={14} /> Notas</button>
            <span className="nb-actions-grow" />
            <IconButton icon="info" label="Informações e sumário" aria-expanded={info} onClick={toggleInfo} />
            <IconButton icon="detail-panel" className="nb-focusbtn" label={focus ? 'Mostrar colunas (Ctrl+\\)' : 'Modo foco (Ctrl+\\)'} aria-pressed={focus} onClick={() => setFocus((f) => !f)} />
          </div>

          {info && selected && (
            <div className="nb-info" role="dialog" aria-label="Informações da nota">
              <div className="nb-info-stats">
                <div><b>{words}</b><span>palavras</span></div>
                <div><b>{readingMinutes(words)} min</b><span>de leitura</span></div>
                <div><b>{selected.tags.length}</b><span>{selected.tags.length === 1 ? 'tag' : 'tags'}</span></div>
              </div>
              <p className="ds-mono nb-info-title">Sumário</p>
              {outline.length ? (
                <ol className="nb-outline">
                  {outline.map((o) => (
                    <li key={o.from} style={{ '--lvl': o.level - 1 } as CSSProperties}><button type="button" onClick={() => jump(o.from)}>{o.text}</button></li>
                  ))}
                </ol>
              ) : <p className="nb-info-empty">Use # para criar títulos e ver o sumário.</p>}
              <p className="ds-mono nb-info-path">{selected.path}</p>
            </div>
          )}

          <div className="nb-capsule" role="toolbar" aria-label="Formatação do texto">
            {capsule && (
              <div className="nb-cap-group">
                <CapButton icon="bold" label="Negrito (Ctrl+B)" run={withView((v) => toggleWrap(v, '**'))} />
                <CapButton icon="italic" label="Itálico (Ctrl+I)" run={withView((v) => toggleWrap(v, '_'))} />
                <CapButton icon="highlight" label="Marca-texto (Ctrl+Shift+H)" run={withView((v) => toggleWrap(v, '=='))} />
                <CapButton icon="code" label="Código (Ctrl+E)" run={withView((v) => toggleWrap(v, '`'))} />
                <span className="nb-cap-sep" aria-hidden="true" />
                <CapButton icon="heading" label="Título (Ctrl+Alt+2)" run={withView((v) => setHeading(v, 2))} />
                <CapButton icon="list" label="Lista" run={withView((v) => setListKind(v, 'bullet'))} />
                <CapButton icon="checklist" label="Lista de tarefas (Ctrl+Enter marca)" run={withView((v) => setListKind(v, 'task'))} />
                <CapButton icon="quote" label="Citação" run={withView((v) => setListKind(v, 'quote'))} />
                <CapButton icon="link" label="Link (Ctrl+Shift+K)" run={withView((v) => insertLink(v))} />
              </div>
            )}
            <button type="button" className="nb-cap-toggle" aria-expanded={capsule} aria-label={capsule ? 'Recolher formatação' : 'Mostrar formatação'} onClick={() => setCapsule((c) => !c)}><Icon name="font" size={16} /></button>
          </div>
        </div>
      </AgentScope>
    </section>
  )
}

/** Botão da cápsula de formatação; `onMouseDown` com preventDefault evita tirar o foco do editor. */
function CapButton({ icon, label, run }: { icon: IconName; label: string; run: () => void }) {
  return (
    <button type="button" className="nb-cap-btn" aria-label={label} title={label} onMouseDown={(e) => e.preventDefault()} onClick={run}><Icon name={icon} size={16} /></button>
  )
}

/** Linha fixa da barra lateral ("Todas as notas", "Sem tag") com contador. */
function TagRow({ label, count, icon, current, onClick }: { label: string; count: number; icon: IconName; current: boolean; onClick: () => void }) {
  return (
    <div className="nb-tagrow" data-current={current ? 'true' : 'false'}>
      <span className="nb-twisty-sp" />
      <button type="button" className="nb-tagbtn" aria-current={current ? 'true' : undefined} onClick={onClick}>
        <Icon name={icon} size={14} /><span className="nb-tagname">{label}</span><span className="nb-count">{count}</span>
      </button>
    </div>
  )
}

/** Ramo recursivo da árvore de tags ou pastas, com recolher/expandir por chave `tipo:caminho`. */
function TagBranch({ kind, node, depth, filter, collapsed, onToggle, onPick }: {
  kind: 'tag' | 'folder'; node: TagNode; depth: number; filter: Filter; collapsed: Set<string>; onToggle: (path: string) => void; onPick: (path: string) => void
}) {
  const hasKids = node.children.length > 0
  const key = `${kind}:${node.path}`
  const isCollapsed = collapsed.has(key)
  const current = filter.kind === kind && filter.path === node.path
  return (
    <li>
      <div className="nb-tagrow" data-current={current ? 'true' : 'false'} style={{ '--d': depth } as CSSProperties}>
        {hasKids
          ? <button type="button" className="nb-twisty" aria-label={`${isCollapsed ? 'Abrir' : 'Recolher'} ${kind === 'tag' ? '#' : ''}${node.path}`} aria-expanded={!isCollapsed} onClick={() => onToggle(key)}><Icon name={isCollapsed ? 'right' : 'down'} size={12} /></button>
          : <span className="nb-twisty-sp" />}
        <button type="button" className="nb-tagbtn" aria-current={current ? 'true' : undefined} onClick={() => onPick(node.path)}>
          {kind === 'tag' ? <span className="nb-hash" aria-hidden="true">#</span> : <Icon name="folder" size={14} />}<span className="nb-tagname">{node.name}</span><span className="nb-count">{node.count}</span>
        </button>
      </div>
      {hasKids && !isCollapsed && (
        <ul>{node.children.map((c) => <TagBranch key={c.path} kind={kind} node={c} depth={depth + 1} filter={filter} collapsed={collapsed} onToggle={onToggle} onPick={onPick} />)}</ul>
      )}
    </li>
  )
}
