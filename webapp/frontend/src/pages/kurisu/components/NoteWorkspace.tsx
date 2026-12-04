// A nota aberta: editor em live preview com gravação automática, estado de gravação, sumário, versões,
// mover/renomear, fixar e apagar (com Desfazer). O texto vive dentro do editor; o React só vê o texto com debounce.

import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties } from 'react'
import { Button, ErrorState, Icon, IconButton, LoadingState, Menu, type MenuItem } from '../../../design'
import { readingMinutes, extractOutline, type OutlineItem } from '../../../design/core/notes'
import { confirm } from '../../../design/headless/confirm'
import { toast } from '../../../design/headless/toast'
import { FormatBar, NoteEditor, type CompletionData, type LivePreviewOptions, type NoteEditorHandle } from '../../../design/ui/note-editor'
import { useKurisu } from '../context'
import { kurisuApi } from '../kurisuApi'
import type { Outcome } from '../lib/saver'
import type { Note, NoteSummary, TreeNode } from '../types'
import { MoveDialog, VersionsDialog } from './Dialogs'

type Status = 'saved' | 'dirty' | 'queued' | 'error'

const STATUS_LABEL: Record<Status, string> = {
  saved: 'Salvo', dirty: 'Salvando…', queued: 'Salvo no aparelho', error: 'Não salvou',
}

const norm = (s: string) => s.normalize('NFD').replace(/\p{Diacritic}/gu, '').toLowerCase()
const flatTags = (nodes: TreeNode[]): Array<{ path: string; count: number }> =>
  nodes.flatMap((n) => [{ path: n.path, count: n.count }, ...flatTags(n.children)])

interface Props {
  noteId: string
  /** Voltar para a lista (celular). */
  onBack?: () => void
  /** Modo foco: o pai esconde as colunas. */
  focus: boolean
  onFocus: () => void
  tooltipParent: HTMLElement | null
}

export function NoteWorkspace({ noteId, onBack, focus, onFocus, tooltipParent }: Props) {
  const k = useKurisu()
  const kRef = useRef(k)
  kRef.current = k

  const editorRef = useRef<NoteEditorHandle>(null)
  const loadedId = useRef<string | null>(null)
  const loadedNoteFolder = useRef('')
  const [note, setNote] = useState<Note | null>(null)
  const [load, setLoad] = useState<'loading' | 'ok' | 'error' | 'missing'>('loading')
  const [status, setStatus] = useState<Status>('saved')
  const [conflict, setConflict] = useState<{ copy: NoteSummary } | null>(null)
  const [info, setInfo] = useState(false)
  const [outline, setOutline] = useState<OutlineItem[]>([])
  const [words, setWords] = useState(0)
  const [menu, setMenu] = useState(false)
  const [dialog, setDialog] = useState<'versions' | 'move' | null>(null)
  const [tries, setTries] = useState(0)
  loadedNoteFolder.current = note?.folder ?? ''

  // ── carregar a nota (e gravar a anterior antes de trocar) ────────────────────────────────────────────────────
  const flush = useCallback(() => {
    const id = loadedId.current
    const text = editorRef.current?.getText()
    if (id && text != null) void kRef.current.saver.submit(id, text)
  }, [])

  // Nota recém-criada: o editor já nasce com o cursor nela, no fim do texto, pronto para escrever.
  const [autoFocus, setAutoFocus] = useState(false)

  useEffect(() => {
    let live = true
    setLoad((cur) => (cur === 'ok' ? cur : 'loading'))
    setConflict(null)
    setAutoFocus(false)
    kurisuApi.get(noteId).then((n) => {
      if (!live) return
      kRef.current.saver.open(n.id, n.body_md, n.content_hash)
      loadedId.current = n.id
      setNote(n)
      setWords(n.words)
      setStatus('saved')
      setLoad('ok')
      if (kRef.current.justCreated.current === n.id) {
        kRef.current.justCreated.current = null
        setAutoFocus(true)
      }
    }).catch((e: unknown) => {
      if (!live) return
      // Nota apagada ou id inválido: o servidor responde 400 com "não encontrada".
      setLoad(e instanceof Error && /encontrada/i.test(e.message) ? 'missing' : 'error')
    })
    return () => { live = false; flush() }
  }, [noteId, tries, flush])

  // Fechar a aba, trocar de app ou esconder a página também grava.
  useEffect(() => {
    const onHide = () => { if (document.visibilityState === 'hidden') flush() }
    const onUnload = (e: BeforeUnloadEvent) => { flush(); if (kRef.current.saver.isDirty(loadedId.current ?? '', editorRef.current?.getText() ?? '')) e.preventDefault() }
    document.addEventListener('visibilitychange', onHide)
    window.addEventListener('pagehide', flush)
    window.addEventListener('beforeunload', onUnload)
    return () => {
      document.removeEventListener('visibilitychange', onHide)
      window.removeEventListener('pagehide', flush)
      window.removeEventListener('beforeunload', onUnload)
    }
  }, [flush])

  // ── resultado das gravações ──────────────────────────────────────────────────────────────────────────────────
  useEffect(() => k.onOutcome((id: string, o: Outcome) => {
    if (id !== loadedId.current) return
    if (o.kind === 'saved') {
      setStatus('saved')
      setNote((cur) => (cur && cur.id === id ? { ...cur, title: o.note.title, path: o.note.path, folder: o.note.folder, tags: o.note.tags, words: o.note.words, updated_at: o.note.updated_at, content_hash: o.note.content_hash } : cur))
      setWords(o.note.words)
    } else if (o.kind === 'queued') setStatus('queued')
    else if (o.kind === 'error') setStatus('error')
    else {
      // Outra tela mexeu na nota: o texto digitado ficou numa cópia e a versão do servidor volta ao editor.
      setConflict({ copy: o.copy })
      setNote(o.note)
      editorRef.current?.replaceText(o.note.body_md)
      setStatus('saved')
      kRef.current.reload()
    }
  }), [k])

  // ── dados do editor (autocomplete e links), sempre lidos pelo contexto mais novo ──────────────────────────────
  const data = useMemo<CompletionData>(() => ({
    notes: () => kRef.current.index.map((n) => ({ id: n.id, title: n.title, path: n.path })),
    tags: () => flatTags(kRef.current.tree?.tags ?? []),
    people: () => [],
    refs: () => [],
  }), [])

  const preview = useMemo<LivePreviewOptions>(() => ({
    resolveNote: (title) => kRef.current.index.some((n) => norm(n.title) === norm(title)),
    onOpenNote: (title) => {
      const hit = kRef.current.index.find((n) => norm(n.title) === norm(title))
      if (hit) kRef.current.openNote(hit.id)
      else void kRef.current.newNote({ title, folder: loadedNoteFolder.current })
    },
    onTag: (tag) => kRef.current.goto({ view: 'notes', filter: { kind: 'tag', path: tag } }),
    onOpenLink: (href) => {
      if (/^https?:\/\//i.test(href)) window.open(href, '_blank', 'noopener,noreferrer')
      else toast('Esse link não abre daqui.', { tone: 'info' })
    },
  }), [])
  // ── ações ────────────────────────────────────────────────────────────────────────────────────────────────────
  const typingTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  const rootRef = useRef<HTMLDivElement>(null)
  const onType = useCallback(() => {
    setStatus((s) => (s === 'dirty' ? s : 'dirty'))
    const el = rootRef.current
    if (!el) return
    el.dataset.typing = 'true'
    clearTimeout(typingTimer.current)
    typingTimer.current = setTimeout(() => { el.dataset.typing = 'false' }, 1600)
  }, [])
  useEffect(() => () => clearTimeout(typingTimer.current), [])

  const onChange = useCallback((id: string, text: string) => { void kRef.current.saver.submit(id, text) }, [])

  const toggleInfo = () => {
    if (!info) {
      const text = editorRef.current?.getText() ?? note?.body_md ?? ''
      setOutline(extractOutline(text))
    }
    setInfo((x) => !x)
  }

  const togglePin = async () => {
    if (!note) return
    try {
      const r = await kurisuApi.pin(note.id, !note.pinned)
      setNote((cur) => (cur ? { ...cur, pinned: r.note.pinned } : cur))
      k.reload()
    } catch { toast('Não foi possível fixar a nota.', { tone: 'error' }) }
  }

  const trash = async () => {
    if (!note) return
    const ok = await confirm({ title: 'Mandar para a lixeira?', body: `“${note.title}” fica na lixeira e dá para restaurar depois.`, confirmLabel: 'Mandar para a lixeira', danger: true })
    if (!ok) return
    flush()
    try {
      await kurisuApi.remove(note.id)
      const id = note.id
      k.reload()
      k.goto({ view: 'notes', filter: { kind: 'all' } })
      toast('Nota na lixeira', { tone: 'info', undo: () => { kurisuApi.restore(id).then(() => k.reload()).catch(() => toast('Não foi possível desfazer. Restaure pela Lixeira.', { tone: 'error' })) } })
    } catch { toast('Não foi possível apagar.', { tone: 'error' }) }
  }

  const openVersions = async () => {
    // Grava o que está pendente antes: a restauração usa o hash mais novo.
    const id = loadedId.current
    const text = editorRef.current?.getText()
    if (id && text != null) await k.saver.submit(id, text)
    setDialog('versions')
  }

  const restoreVersion = async (versionId: string) => {
    if (!note) return
    const hash = k.saver.hashOf(note.id) ?? note.content_hash
    const r = await kurisuApi.restoreVersion(note.id, versionId, hash)
    k.saver.rebase(r.note.id, r.note.body_md, r.note.content_hash)
    editorRef.current?.replaceText(r.note.body_md)
    setNote(r.note)
    setWords(r.note.words)
    k.reload()
    toast('Versão restaurada. O texto anterior virou uma versão.', { tone: 'success' })
  }

  const menuItems: MenuItem[] = [
    { id: 'move', label: 'Mover ou renomear…', onSelect: () => setDialog('move') },
    { id: 'versions', label: 'Versões…', onSelect: () => void openVersions() },
    { id: 'trash', label: 'Mandar para a lixeira…', onSelect: () => void trash() },
  ]

  if (load === 'missing') {
    return <ErrorState title="Essa nota não existe mais" hint="Ela pode ter sido apagada. Veja a Lixeira ou escolha outra nota." onRetry={() => k.goto({ view: 'notes', filter: { kind: 'all' } })} />
  }
  if (!note) {
    return load === 'error' ? <ErrorState onRetry={() => setTries((n) => n + 1)} /> : <div className="kr-pad"><LoadingState variant="row" count={4} /></div>
  }

  const crumbs = note.folder ? note.folder.split('/') : []
  return (
    <div ref={rootRef} className="kr-workspace" data-focus={focus ? 'true' : 'false'} data-loading={load === 'loading' ? 'true' : 'false'}
      onMouseMove={() => { const el = rootRef.current; if (el && el.dataset.typing === 'true') { el.dataset.typing = 'false'; clearTimeout(typingTimer.current) } }}>
      <div className="kr-actions">
        {onBack && <button type="button" className="kr-back" onClick={onBack}><Icon name="left" size={14} /> Notas</button>}
        <p className="kr-crumbs ds-mono" aria-label="Local da nota">{crumbs.length ? crumbs.join(' / ') : 'Raiz'}</p>
        <span className="kr-grow" />
        <span className="kr-status ds-mono" data-status={status} role="status" aria-live="polite">{STATUS_LABEL[status]}</span>
        {status === 'error' && <Button size="sm" onClick={flush}>Tentar de novo</Button>}
        <IconButton icon="pin" label={note.pinned ? 'Soltar a nota' : 'Fixar a nota'} aria-pressed={note.pinned} onClick={() => void togglePin()} />
        <IconButton icon="info" label="Informações e sumário" aria-expanded={info} onClick={toggleInfo} />
        <IconButton icon="detail-panel" className="kr-focusbtn" label={focus ? 'Mostrar colunas (Ctrl+\\)' : 'Modo foco (Ctrl+\\)'} aria-pressed={focus} onClick={onFocus} />
        <span className="kr-menu">
          <IconButton icon="more" label="Mais ações da nota" aria-expanded={menu} onClick={() => setMenu((v) => !v)} />
          {menu && <Menu label="Ações da nota" items={menuItems} onClose={() => setMenu(false)} />}
        </span>
      </div>

      {conflict && (
        <div className="kr-banner" role="alert">
          <Icon name="warning" size={16} />
          <p>A nota mudou em outro lugar. O que você escreveu está guardado em <b>{conflict.copy.title}</b>; aqui voltou a versão mais recente.</p>
          <Button size="sm" onClick={() => { k.openNote(conflict.copy.id) }}>Abrir a cópia</Button>
          <IconButton icon="close" label="Dispensar aviso" onClick={() => setConflict(null)} />
        </div>
      )}

      <div className="kr-canvas" aria-label="Editor">
        <div className="kr-doc">
          <div className="kr-page">
            <NoteEditor
              ref={editorRef}
              noteId={note.id}
              initialText={note.body_md}
              onChange={onChange}
              onType={onType}
              data={data}
              preview={preview}
              tooltipParent={tooltipParent}
              debounceMs={900}
              font={k.prefs.font}
              autoFocus={autoFocus}
            />
          </div>
        </div>
      </div>

      {info && (
        <div className="kr-info" role="dialog" aria-label="Informações da nota">
          <div className="kr-info-stats">
            <div><b>{words}</b><span>palavras</span></div>
            <div><b>{readingMinutes(words)} min</b><span>de leitura</span></div>
            <div><b>{note.tags.length}</b><span>{note.tags.length === 1 ? 'tag' : 'tags'}</span></div>
          </div>
          <p className="ds-mono kr-info-title">Sumário</p>
          {outline.length ? (
            <ol className="kr-outline">
              {outline.map((o) => (
                <li key={o.from} style={{ '--lvl': o.level - 1 } as CSSProperties}>
                  <button type="button" onClick={() => { editorRef.current?.jumpTo(o.from); setInfo(false) }}>{o.text}</button>
                </li>
              ))}
            </ol>
          ) : <p className="kr-muted">Use # para criar títulos e ver o sumário.</p>}
          <p className="ds-mono kr-info-path">{note.path}</p>
        </div>
      )}

      <FormatBar className="kr-capsule" open={k.prefs.capsule} onToggle={() => k.setPrefs({ capsule: !k.prefs.capsule })} onFormat={(cmd) => editorRef.current?.format(cmd)} />

      {dialog === 'move' && <MoveDialog note={note} onClose={() => setDialog(null)} onMoved={(n) => setNote((cur) => (cur ? { ...cur, path: n.path, folder: n.folder, title: n.title } : cur))} />}
      {dialog === 'versions' && <VersionsDialog noteId={note.id} onClose={() => setDialog(null)} onRestore={restoreVersion} />}
    </div>
  )
}
