// A nota aberta: editor em live preview com gravação automática, estado de gravação, sumário, versões,
// mover/renomear, fixar e apagar (com Desfazer). O texto vive dentro do editor; o React só vê o texto com debounce.

import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button, ErrorState, Icon, IconButton, LoadingState, type MenuItem } from '../../../design'
import { extractOutline, type OutlineItem } from '../../../design/core/notes'
import { confirm } from '../../../design/headless/confirm'
import { toast } from '../../../design/headless/toast'
import { applyTextEdits, validateFrontmatterSource, type TextEdit } from '../lib/frontmatter'
import { onOfflineSynced } from '../../../lib/offlineWrites'
import { NoteBar } from './NoteBar'
import { drawingText, drawingWords, isDrawingNote } from '../lib/excalidrawMd'
import { FormatBar, NoteEditor, type CompletionData, type EditorActivity, type LivePreviewOptions, type NoteEditorHandle, type NoteTarget } from '../../../design/ui/note-editor'
import { languageLabel } from '../../../design/ui/note-editor/codeFence'
import { refDeepLink } from '../../violet/lib/refs'
import { useKurisu, type OpenNoteHandle } from '../context'
import { kurisuApi } from '../kurisuApi'
import { pinFile } from '../lib/treeOps'
import { runUndo, toastUndo } from '../lib/undo'
import { openAttachment, sendAttachment } from '../lib/attachments'
import { PRIVATE_FOLDER } from '../../../incoming/Review'
import { dictate } from '../../../lib/dictation'
import { HoldToTalk } from '../../../native/HoldToTalk'
import { PhotoPicker } from '../../../media/PhotoPicker'
import { openExport, textFormats } from '../../../media/exportStore'
import { fileLabel, withAncestors } from '../lib/explorer'
import { findLinked } from '../lib/links'
import type { Outcome, PropertyMark, SaveStatus } from '../lib/saver'
import type { ScrollSpot } from '../lib/noteSessions'
import { ResumeOffer } from '../../../handoff/ResumeOffer'
import { snippetAt, type Position } from '../../../handoff/resume'
import { useTitleFollow } from '../lib/useTitleFollow'
import type { AiAction, Note, RefProvider, TreeNode } from '../types'
import type { CardKey } from '../../../design/core/noteBlocks'
import { AiDialog } from './AiDialog'
import { SuggestCardsDialog } from '../cards/SuggestCardsDialog'
import { AppearanceButton, appearanceStyle } from './Appearance'
import { CardDialog } from './CardDialog'
import { Connections } from './Connections'
import { EntityBar } from './EntityBar'
import { LinkEntityDialog } from './LinkEntityDialog'
import { MoveDialog, VersionsDialog } from './Dialogs'
import { AskDialog } from './AskDialog'
import { KurisuTools, type KurisuTool } from './panel/KurisuTools'
import { Outline } from './panel/Outline'
import { ReplySlot } from './panel/ReplyFrame'
import { SidePanel } from './panel/SidePanel'
import type { NotePanel } from './panel/useNotePanel'
import { DrawingName } from './DrawingName'
import { DrawingText } from './DrawingText'
import { header } from '../lib/noteProperties'
import { Properties } from './Properties'
import { WordCount } from './WordCount'

// Estado da gravação mostrado ao usuário: salvo, gravando (dirty), guardado só no aparelho (offline) ou falha.
type Status = SaveStatus

// Texto de cada estado de gravação na barra da nota.
const STATUS_LABEL: Record<Status, string> = {
  saved: 'Salvo', dirty: 'Salvando…', queued: 'Salvo no aparelho', error: 'Não salvou',
}

// "1 link" / "3 links": escolhe singular ou plural conforme o número.
const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`
// Texto sem acentos e em minúsculas, para comparar/buscar sem se importar com acentuação (NFD separa a letra do acento).
const norm = (s: string) => s.normalize('NFD').replace(/\p{Diacritic}/gu, '').toLowerCase()
// Achata a árvore de tags (com filhas) numa lista simples de {caminho, contagem}, para o autocomplete de #tags.
const flatTags = (nodes: TreeNode[]): Array<{ path: string; count: number }> =>
  nodes.flatMap((n) => [{ path: n.path, count: n.count }, ...flatTags(n.children)])

// Títulos com a posição no editor, que conta cada quebra CRLF como um caractere só.
const outlineOf = (text: string) => extractOutline(/(^|[^\r])\n/.test(text) ? text : text.replaceAll('\r\n', '\n'))

const NOT_SAVED = 'A nota ainda não foi salva no servidor. Assim que salvar, dá para pedir de novo.'

// Referência fixa: desenho não tem títulos, e uma lista nova a cada desenho da tela refaria o acompanhamento da rolagem.
const NO_OUTLINE: OutlineItem[] = []

// Propriedades do espaço de trabalho da nota: qual nota abrir e como o pai controla voltar/modo foco.
interface Props {
  noteId: string
  /** Voltar para a lista (celular). */
  onBack?: () => void
  /** Modo foco: o pai esconde as colunas. */
  focus: boolean
  onFocus: () => void
  tooltipParent: HTMLElement | null
  /** Painel direito e o lugar dele na grade (na gaveta do celular ele sai para a raiz do app). */
  panel: NotePanel
  panelSlot: HTMLElement | null
}

/** A nota aberta: editor, gravação automática, painéis (sumário, versões, conexões) e as ações da nota. */
// Espaço de trabalho completo da nota aberta com editor, autosave, sumário e ações.
export function NoteWorkspace({ noteId, onBack, focus, onFocus, tooltipParent, panel: tools, panelSlot }: Props) {
  const k = useKurisu()
  // kRef guarda o contexto mais recente sem precisar entrar nas dependências dos efeitos (evita recarregar a nota à toa).
  const kRef = useRef(k)
  kRef.current = k
  const navigate = useNavigate()

  // Controle do editor (ler/trocar o texto, focar) e qual nota está de fato carregada nele.
  const editorRef = useRef<NoteEditorHandle>(null)
  const drawingRef = useRef<NoteEditorHandle>(null) // o texto só de leitura acima de um desenho
  // Id da nota atualmente carregada dentro do editor.
  const loadedId = useRef<string | null>(null)
  // Pasta da nota carregada, usada como base para resolver links relativos.
  const loadedNoteFolder = useRef('')
  // Metadados e conteúdo inicial da nota carregada do servidor.
  const [loaded, setNote] = useState<Note | null>(null)
  // Aba já visitada aparece na hora, com o que se sabe dela; a leitura do servidor confere depois.
  const { sessions, deck, seeNote } = k
  const note = loaded?.id === noteId ? loaded : sessions.notes.get(noteId) ?? null
  useEffect(() => { if (loaded) seeNote(loaded) }, [loaded, seeNote])
  // Texto que o painel de Propriedades lê. Fica em dia quando o cabeçalho muda e quando o texto perde o foco.
  const [seen, setSeen] = useState<{ id: string; text: string } | null>(null)
  const [, redrawPanel] = useState(0)
  // Texto que está na tela agora, seja nota ou desenho.
  const textNow = useCallback(() => (loadedId.current ? sessions.text(loadedId.current) : null), [sessions])
  // O servidor tem outro texto: ele passa a valer no editor (ou no canvas).
  const showText = useCallback((n: Note) => {
    if (isDrawingNote(n.body_md)) { kRef.current.deck.replace(n.id, n.body_md); setSeen({ id: n.id, text: n.body_md }) }
    else if (editorRef.current) { editorRef.current.replaceText(n.body_md); setSeen({ id: n.id, text: n.body_md }) }
    else sessions.forNote(n.id).editor.states.delete(n.id)
  }, [sessions])
  // Estado do carregamento da nota atual.
  const [load, setLoad] = useState<'loading' | 'ok' | 'error' | 'missing'>('loading')
  // Estado atual da gravação automática da nota.
  // Guardado com o ID: ao trocar de aba o rodapé nunca mostra o estado da nota anterior.
  const [st, setSt] = useState<{ id: string; value: Status }>({ id: noteId, value: 'saved' })
  const status = st.id === noteId ? st.value : k.saver.status(noteId)
  const setStatus = useCallback((value: Status, id = loadedId.current ?? '') => setSt((cur) => (cur.id === id && cur.value === value ? cur : { id, value })), [])
  // "Salvo" só aparece logo depois de gravar e some sozinho (~2 s): avisa sem ficar pedindo atenção o tempo todo.
  // "Salvando…", "Salvo no aparelho" e "Não salvou" continuam visíveis enquanto valerem.
  const [flash, setFlash] = useState<{ id: string } | null>(null)
  useEffect(() => { if (!flash) return; const t = setTimeout(() => setFlash(null), 2000); return () => clearTimeout(t) }, [flash])
  // Edição que virou cópia porque a nota mudou em outra tela.
  const conflict = k.conflicts[noteId]
  // Títulos da nota (sumário do painel). Acompanha o texto pelo debounce do editor.
  const [outline, setOutline] = useState<OutlineItem[]>([])
  // Referência à área da folha (usada para posicionar tooltips e medir a rolagem).
  const canvasRef = useRef<HTMLDivElement>(null)
  const formatRef = useRef<HTMLButtonElement>(null)
  // Contagem de palavras da nota atualmente aberta.
  const [words, setWords] = useState(0)  // contagem de palavras da nota aberta
  // Palavras escritas hoje em todas as notas (servidor). Começa com uma leitura e depois vem junto de cada gravação.
  const [today, setToday] = useState<number | null>(null)
  useEffect(() => {
    let live = true
    kurisuApi.today().then((r) => { if (live) setToday(r.words) }).catch(() => undefined)
    return () => { live = false }
  }, [])
  // Diálogo modal atualmente aberto (versões, mover ou ligar entidade).
  const [dialog, setDialog] = useState<'versions' | 'move' | 'link' | null>(null)
  useEffect(() => setDialog(null), [noteId])
  // Ação de IA atualmente aberta em diálogo.
  // A proposta fica presa à nota em que foi pedida: trocar de nota no meio não a aplica no lugar errado.
  const [ai, setAi] = useState<{ tool: AiAction | 'cards'; id: string; title: string } | null>(null)
  const [asking, setAsking] = useState(false)
  // Lugar da resposta no painel; `null` enquanto ele mostra outra ferramenta ou está fechado.
  const [replySlot, setReplySlot] = useState<HTMLElement | null>(null)
  /** Cartão dos agentes aberto no modal de edição. */
  // Cartão estruturado atualmente em edição no modal.
  const [card, setCard] = useState<{ key: CardKey; inner: string } | null>(null)
  // Callback estável para o editor abrir o modal de edição de um cartão (useMemo evita recriar o objeto a cada render).
  const cards = useMemo(() => ({ onEdit: (key: CardKey, inner: string) => setCard({ key, inner }) }), [])
  // Contador incrementado para tentar recarregar a nota após erro.
  const [tries, setTries] = useState(0)  // sobe quando o usuário clica "tentar de novo" depois de um erro de carregamento
  /** Sobe a cada gravação do texto: o painel Conexões se refaz. */
  // Chave de recarga do painel de conexões após alterações na nota.
  const [connKey, setConnKey] = useState(0)
  // Cópia sempre atual da nota para callbacks que não podem depender do estado (mesma ideia do kRef).
  const noteRef = useRef<Note | null>(null)
  noteRef.current = note
  loadedNoteFolder.current = note?.folder ?? ''
  /** Link com `#seção` para outra nota: rola até a seção assim que ela abrir. */
  // Salto pendente para uma seção específica após abrir outra nota.
  const pendingJump = sessions.jump

  // ── propriedades ─────────────────────────────────────────────────────────────────────────────────────────────
  const { properties, editor } = sessions.forNote(noteId)
  const readPanel = useCallback(() => {
    const id = loadedId.current
    const text = textNow()
    if (id && text !== null) setSeen((cur) => (cur?.id === id && cur.text === text ? cur : { id, text }))
  }, [textNow])
  useEffect(() => {
    const mine = (text: string) => { const id = loadedId.current; if (id) setSeen({ id, text }) }
    properties.live.current = mine
    return () => { if (properties.live.current === mine) properties.live.current = null }
  }, [properties])
  const setPanel = (patch: { collapsed?: boolean; adding?: boolean }) => { const p = properties.panel(noteId); Object.assign(p, patch); p.draft.changed(); redrawPanel((n) => n + 1) }
  const showSource = (source: boolean) => { properties.showSource(noteId, source); readPanel(); redrawPanel((n) => n + 1) }
  // No desenho não há editor de texto: o cabeçalho é trocado no texto da nota e o canvas segue com o mesmo desenho.
  const editDrawingHeader = (expected: string, edits: readonly TextEdit[], mark: PropertyMark) => {
    const { saver } = kRef.current
    const read = () => sessions.text(noteId) ?? saver.textOf(noteId) ?? expected
    const write = (text: string, by?: PropertyMark) => {
      sessions.drawings.get(noteId)?.rewrite(text)
      setSeen({ id: noteId, text })
      void saver.submit(noteId, text, undefined, by)
      return text
    }
    const before = read()
    if (header(before) !== header(expected)) throw new Error('A nota mudou. Revise o campo e tente novamente.')
    const after = write(applyTextEdits(before, edits), mark)
    return () => {
      const now = read()
      return header(now) === header(after) ? write(header(before) + now.slice(header(now).length)) : null
    }
  }
  const editProperties = (expected: string, edits: readonly TextEdit[]) => {
    // O que o painel propõe passa pela mesma conferência da gravação, antes de tocar no texto.
    const problem = validateFrontmatterSource(expected, applyTextEdits(expected, edits))
    if (problem) throw new Error(problem)
    const mark: PropertyMark = {}
    const inDrawing = isDrawingNote(expected)
    const revert = inDrawing ? editDrawingHeader(expected, edits, mark) : properties.edit(noteId, expected, edits)
    k.tabActions.edit(noteId)
    readPanel()
    // Vai ao servidor já, com a marca: é o registro de lá que mantém o Desfazer depois de recarregar a página.
    const { saver } = kRef.current
    if (!inDrawing) void saver.submit(noteId, sessions.text(noteId) ?? expected, undefined, mark)
    setStatus(saver.status(noteId), noteId)
    toast('Propriedades atualizadas', { undo: async () => {
      await saver.idle(noteId)
      if (typeof mark.undoId === 'number') { await runUndo(kRef.current, [mark.undoId]); return }
      // Sem registro no servidor (sem rede, ou não salvou): a volta é feita aqui mesmo.
      const text = revert()
      if (text === null) toast('As propriedades mudaram depois disso. Use Ctrl+Z no texto ou “Versões…” no menu da nota.', { tone: 'info' })
      // Se a nota não está mais na tela, o editor não avisa ninguém: a gravação sai daqui.
      else if (loadedId.current !== noteId) void kRef.current.saver.submit(noteId, text)
      else readPanel()
    } })
  }

  // ── carregar a nota (e gravar a anterior antes de trocar) ────────────────────────────────────────────────────
  // Grava na hora o texto do editor (usado ao trocar de nota, esconder a página ou fechar a aba).
  const send = useCallback((id: string): Promise<void> => {
    const { saver } = kRef.current
    const drawing = sessions.drawings.get(id)
    // O canvas entrega o próprio texto, com a versão em que nasceu; o que falhou antes dele vai de novo pelo gravador.
    drawing?.flush()
    const text = (drawing ? null : sessions.text(id)) ?? saver.textOf(id)
    return text === null ? Promise.resolve() : saver.submit(id, text)
  }, [sessions])
  const flush = useCallback(() => {
    const id = loadedId.current
    if (!id) return
    void send(id)
    setStatus(kRef.current.saver.status(id), id)
  }, [send, setStatus])
  // O servidor devolveu a nota reescrita: ela só entra na tela se não há nada pendente aqui.
  const adopt = useCallback((n: Note) => {
    const { saver } = kRef.current
    const had = sessions.text(n.id) ?? saver.acceptedText(n.id)
    if (saver.adopt(n.id, n.body_md, n.content_hash, sessions.text(n.id)) === 'replace' && had !== n.body_md) showText(n)
  }, [sessions, showText])

  // O `# Título` conduz o nome do arquivo: quando ele assenta, o servidor renomeia e reescreve os links das outras notas.
  // Fica ANTES do efeito que carrega a nota: ao trocar de nota, o título da anterior assenta antes de ela sair do editor.
  const syncTitle = useCallback(async (id: string) => {
    await send(id)
    // Sem o texto no servidor, o nome sairia do título antigo.
    if (kRef.current.saver.status(id) === 'error') return
    const r = await kurisuApi.syncName(id)
    if (!r.renamed) return
    kRef.current.reload()
    if (loadedId.current === id) {
      setConnKey((n) => n + 1)
      setNote((cur) => (cur && cur.id === id ? { ...cur, path: r.note.path, folder: r.note.folder, title: r.note.title } : cur))
      // A própria nota citava a si mesma e o servidor reescreveu o link: o editor passa a mostrar o texto novo.
      adopt(r.note)
    }
    if (r.rewritten_links > 0) {
      toast(`Renomeado para “${r.note.title}” · ${plural(r.rewritten_links, 'link atualizado', 'links atualizados')}`, { tone: 'success' })
    }
  }, [send, adopt])
  // Avisa o hook que o usuário digitou; ele decide quando o título "assentou" e chama syncTitle.
  const followTitle = useTitleFollow(noteId, syncTitle)
  const onActivity = useCallback((e: EditorActivity) => { followTitle(e); if (e.kind === 'blur') readPanel() }, [followTitle, readPanel])

  // Nota recém-criada: o editor já nasce com o cursor nela. Se ela nasceu com o título padrão ("# Sem título"), o
  // título vem selecionado: é só digitar o nome de verdade. Nota de modelo (já tem texto) fica com o cursor no fim.
  const [autoFocus, setAutoFocus] = useState<{ id: string; mode: true | 'title' } | null>(null)

  useEffect(() => {
    let live = true
    const { saver, justCreated, focusEnd } = kRef.current
    const cached = sessions.notes.get(noteId)
    loadedId.current = cached ? noteId : null
    setLoad(cached ? 'ok' : 'loading')
    if (cached) {
      setNote(cached)
      setOutline(outlineOf(sessions.text(noteId) ?? cached.body_md))
      setWords(cached.words)
      setStatus(saver.status(noteId))
      if (focusEnd.current === noteId) { focusEnd.current = null; editorRef.current?.focus(true) }
    }
    void (async () => {
      // Voltar antes de a gravação anterior terminar: ler agora traria o texto velho.
      await saver.idle(noteId)
      if (!live) return
      const rev = saver.rev(noteId)
      let n: Note
      try { n = await kurisuApi.get(noteId) } catch (e) {
        if (!live) return
        // Nota apagada ou id inválido: o servidor responde 400 com "não encontrada". Falta de rede nunca fecha a aba.
        const missing = e instanceof Error && /encontrada/i.test(e.message)
        if (missing) setLoad('missing')
        else if (!cached) setLoad('error')
        return
      }
      if (!live) return
      const verdict = saver.reconcile(n.id, n.body_md, n.content_hash, sessions.text(n.id), rev)
      if (cached && verdict === 'keep') {
        // O texto daqui é o mais novo: do servidor vêm só nome, pasta, estrela e ligações.
        setNote((cur) => ({ ...n, body_md: cur?.id === n.id ? cur.body_md : cached.body_md }))
        return
      }
      if (cached) showText(n)
      loadedId.current = n.id
      setNote(n)
      setOutline(outlineOf(sessions.text(n.id) ?? saver.textOf(n.id) ?? n.body_md))
      setWords(n.words)
      setStatus(saver.status(n.id))
      setLoad('ok')
      if (justCreated.current === n.id) {
        justCreated.current = null
        setAutoFocus({ id: n.id, mode: /^#\s+Sem título\s*$/m.test(n.body_md.split('\n', 1)[0]) ? 'title' : true })
      } else if (focusEnd.current === n.id) {
        // Veio do "Continuar de onde parou": cursor no fim, pronto para seguir escrevendo.
        focusEnd.current = null
        setAutoFocus({ id: n.id, mode: true })
      }
    })()
    return () => { live = false; flush(); setAutoFocus(null) }
  }, [noteId, tries, flush, sessions, setStatus, showText])

  // Quem reorganiza pela árvore (mover, renomear, desfazer) usa isto: grava o rascunho antes e, depois, a nota aberta
  // mostra o que o servidor reescreveu (nome, pasta, estrela, links). O que foi digitado no meio tempo nunca é trocado.
  const { openNotes } = k
  useEffect(() => {
    const handle: OpenNoteHandle = {
      id: () => loadedId.current,
      flush: async () => {
        if (loadedId.current) await send(loadedId.current)
        // As outras abas também podem estar gravando, e a mudança pode reescrever links nelas.
        await kRef.current.saver.idle()
      },
      refresh: async () => {
        const id = loadedId.current
        if (!id) return
        const n = await kurisuApi.get(id)
        if (loadedId.current !== id) return
        setNote((cur) => (cur?.id === id ? { ...cur, path: n.path, folder: n.folder, title: n.title, pinned: n.pinned, content_hash: n.content_hash } : cur))
        adopt(n)
        setConnKey((c) => c + 1)
      },
    }
    openNotes.set(noteId, handle)
    return () => { if (openNotes.get(noteId) === handle) openNotes.delete(noteId) }
  }, [openNotes, noteId, send, adopt])

  // Fechar a aba, trocar de app ou esconder a página também grava.
  useEffect(() => {
    // Salva a nota quando a aba perde visibilidade.
    const onHide = () => { if (document.visibilityState === 'hidden') flush() }
    // Salva e pede confirmação ao navegador se houver alterações pendentes ao sair.
    const onUnload = (e: BeforeUnloadEvent) => { flush(); const text = textNow(); if (kRef.current.saver.hasUnsaved() || [...sessions.drawings.values()].some((d) => d.holding()) || (text !== null && kRef.current.saver.isDirty(loadedId.current ?? '', text))) e.preventDefault() }
    document.addEventListener('visibilitychange', onHide)
    window.addEventListener('pagehide', flush)
    window.addEventListener('beforeunload', onUnload)
    return () => {
      document.removeEventListener('visibilitychange', onHide)
      window.removeEventListener('pagehide', flush)
      window.removeEventListener('beforeunload', onUnload)
    }
  }, [flush, textNow, sessions])

  // ── resultado das gravações ──────────────────────────────────────────────────────────────────────────────────
  useEffect(() => k.onOutcome((id: string, o: Outcome) => {
    // O total de hoje vale para qualquer nota que acabou de ser gravada (inclusive a anterior, gravada ao trocar).
    if (o.kind === 'saved' && typeof o.today === 'number') setToday(o.today)
    if (id !== loadedId.current) return
    if (o.kind === 'saved') {
      const now = kRef.current.saver.status(id)
      setStatus(now)
      if (now === 'saved') setFlash({ id })
      setNote((cur) => (cur && cur.id === id ? { ...cur, body_md: o.note.body_md, title: o.note.title, path: o.note.path, folder: o.note.folder, tags: o.note.tags, words: o.note.words, updated_at: o.note.updated_at, content_hash: o.note.content_hash, people: o.note.people ?? cur.people, refs: o.note.refs ?? cur.refs } : cur))
      setWords(o.note.words)
      setConnKey((n) => n + 1)
    } else if (o.kind === 'clean' || o.kind === 'copied') setStatus(kRef.current.saver.status(id))
    else if (o.kind === 'queued') setStatus('queued')
    else if (o.kind === 'error') setStatus('error')
    else {
      // Outra tela mexeu na nota: o texto digitado ficou numa cópia e a versão do servidor volta ao editor.
      setNote(o.note)
      showText(o.note)
      setStatus('saved')
      kRef.current.reload()
    }
  }), [k, setStatus, showText])

  // A fila offline enviou o que estava guardado no aparelho: o selo deixa de dizer "Salvo no aparelho".
  // A nota é lida de novo: a fila pode ter virado cópia de conflito no servidor.
  useEffect(() => onOfflineSynced(() => { kRef.current.saver.synced(); setTries((n) => n + 1) }), [])

  // ── dados do editor (autocomplete e links), sempre lidos pelo contexto mais novo ──────────────────────────────
  // Lista de agentes que o "/" pode citar: buscada uma vez só e guardada (se falhar, limpa para tentar de novo na próxima).
  const providers = useRef<Promise<RefProvider[]> | null>(null)
  // Carrega e memoriza a lista de provedores de referência para o gatilho "/".
  const getProviders = () => {
    if (!providers.current) providers.current = kurisuApi.refProviders().catch((e: unknown) => { providers.current = null; throw e })
    return providers.current
  }

  /** Id da nota a que `[[target]]` aponta: primeiro o índice daqui (mesmas regras do servidor), depois `/resolve`. */
  // Resolve o id de uma nota referenciada por wikilink via índice local ou API.
  const idOf = useCallback(async (target: string): Promise<string | null> => {
    const hit = findLinked(kRef.current.index, target, loadedNoteFolder.current)
    if (hit) return hit.id
    return (await kurisuApi.resolve(target, loadedId.current ?? undefined)).note?.id ?? null
  }, [])

  // Rola o editor até o título (# Seção) com o nome dado, comparando sem acento nem maiúsculas.
  const jumpToHeading = useCallback((heading: string) => {
    const hit = outlineOf(textNow() ?? '').find((o) => norm(o.text) === norm(heading))
    if (hit) editorRef.current?.jumpTo(hit.from)
  }, [])

  // Fontes do autocomplete do editor: notas ([[), seções, tags (#), pessoas (@), agentes (/), modelos e itens de outros agentes.
  const data = useMemo<CompletionData>(() => ({
    notes: async (q) => {
      if (!q.trim()) return kRef.current.index.slice(0, 8).map((n) => ({ id: n.id, title: n.title, path: n.path }))
      return (await kurisuApi.suggest(q)).items.map((n) => ({ id: n.id, title: n.title, path: n.path, insert: n.insert }))
    },
    headings: async (target) => {
      const id = await idOf(target)
      if (!id) return []
      if (id === loadedId.current) return extractOutline(textNow() ?? '').map((o) => o.text)
      return (await kurisuApi.get(id)).outline.map((o) => o.text)
    },
    tags: () => flatTags(kRef.current.tree?.tags ?? []),
    people: async (q) => (await kurisuApi.people(q)).people.map((p) => ({ id: p.id, name: p.name, hint: p.relationship ?? undefined })),
    agents: () => getProviders(),
    refs: async (agent, q) => (await kurisuApi.refSearch(agent, q)).results.map((r) => ({
      agent: r.agent, type: r.entity_type, id: r.entity_id, label: r.label, hint: r.sublabel ?? undefined,
    })),
    templates: async () => (await kurisuApi.templates()).items.map((t) => ({ id: t.id, title: t.name })),
    applyTemplate: async (id) => {
      try {
        let text = (await kurisuApi.renderTemplate(id, noteRef.current?.title ?? '')).text
        // A nota já tem título: o `# …` do modelo não vira um segundo título.
        if (/^#\s/m.test(textNow() ?? '')) text = text.replace(/^#\s.*\n(?:\r?\n)*/, '')
        return text
      } catch {
        toast('Não foi possível inserir o modelo.', { tone: 'error' })
        return null
      }
    },
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }), [idOf])

  // Abre o alvo de um link [[nota#seção]]: a própria nota (só rola), outra nota existente ou cria a nota se ainda não existir.
  const openTarget = useCallback(async ({ target, heading }: NoteTarget) => {
    const ctx = kRef.current
    if (!target) { if (heading) jumpToHeading(heading); return } // [[#Seção]]: a própria nota
    let id: string | null
    try { id = await idOf(target) } catch { toast('Não consegui procurar essa nota agora.', { tone: 'error' }); return }
    if (!id) {
      // Link para nota que não existe: o clique cria a nota (na pasta do caminho escrito, ou na desta nota).
      const parts = target.replace(/\\/g, '/').split('/')
      const title = (parts.pop() ?? '').replace(/\.md$/i, '').trim()
      await ctx.newNote({ title, folder: parts.length ? parts.join('/') : loadedNoteFolder.current })
      return
    }
    if (id === loadedId.current) { if (heading) jumpToHeading(heading); return }
    if (heading) pendingJump.current = { id, heading }
    ctx.openNote(id)
  }, [idOf, jumpToHeading])

  // Links http(s) abrem em outra aba (sem dar acesso à janela original); caminhos internos usam o roteador.
  const openHref = useCallback((href: string) => {
    if (/^https?:\/\//i.test(href)) window.open(href, '_blank', 'noopener,noreferrer')
    else navigate(href)
  }, [navigate])

  // Como o modo de pré-visualização ao vivo trata links, tags, pessoas, itens de agentes, anexos e notas embutidas.
  const preview = useMemo<LivePreviewOptions>(() => ({
    highlightExamples: true,
    documentLayout: true,
    resolveNote: ({ target }) => findLinked(kRef.current.index, target, loadedNoteFolder.current) !== null,
    onOpenNote: (t) => { void openTarget(t) },
    onTag: (tag) => kRef.current.pickFilter({ kind: 'tag', path: tag }, 'tags'),
    onOpenLink: (href) => {
      if (/^https?:\/\//i.test(href)) window.open(href, '_blank', 'noopener,noreferrer')
      else toast('Esse link não abre daqui.', { tone: 'info' })
    },
    onOpenPerson: (id) => openHref(`/komi/pessoa/${encodeURIComponent(id)}`),
    onOpenRef: (agent, type, id) => openHref(refDeepLink(agent, type, id)),
    attachment: openAttachment,
    embedInfo: async (target) => {
      const hit = findLinked(kRef.current.index, target, loadedNoteFolder.current)
      if (hit) return { title: hit.title, preview: hit.preview }
      const id = await idOf(target)
      if (!id) return null
      const n = await kurisuApi.get(id)
      return { title: n.title, preview: n.preview }
    },
  }), [openTarget, openHref, idOf])

  // Chegou por um link com `#seção`: rola até ela quando a nota abre.
  useEffect(() => {
    const j = pendingJump.current
    if (load !== 'ok' || !note || !j || j.id !== note.id) return
    pendingJump.current = null
    const t = setTimeout(() => jumpToHeading(j.heading), 0)
    return () => clearTimeout(t)
  }, [load, note, jumpToHeading, k.route.noteId, pendingJump])

  // ── ações ────────────────────────────────────────────────────────────────────────────────────────────────────
  // Enquanto o usuário digita, a tela esmaece a barra (data-typing); o timer a traz de volta 1,6 s depois da última tecla.
  const typingTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  // Referência ao container raiz usada para alternar o atributo data-typing.
  const rootRef = useRef<HTMLDivElement>(null)
  // A cada tecla: marca "salvando" e liga o modo de digitação.
  const onType = useCallback(() => {
    if (loadedId.current) kRef.current.tabActions.edit(loadedId.current)
    setStatus('dirty')
    const el = rootRef.current
    if (!el) return
    el.dataset.typing = 'true'
    clearTimeout(typingTimer.current)
    typingTimer.current = setTimeout(() => { el.dataset.typing = 'false' }, 1600)
  }, [setStatus])
  useEffect(() => () => clearTimeout(typingTimer.current), [])

  // O editor avisa (com debounce de 900 ms) que o texto mudou: manda para a gravação automática e atualiza o sumário.
  const onChange = useCallback((id: string, text: string) => {
    if (kRef.current.saver.isDirty(id, text)) kRef.current.tabActions.edit(id)
    void kRef.current.saver.submit(id, text)
    if (id === loadedId.current) { setStatus(kRef.current.saver.status(id), id); setOutline(outlineOf(text)); readPanel() }
  }, [setStatus, readPanel])

  // Fixa ou solta a nota (fixadas aparecem em destaque no Início).
  const togglePin = async () => {
    if (!note) return
    await pinFile(k, note)
  }

  // Manda a nota para a lixeira (reversível, por isso confirma e depois oferece Desfazer); grava antes para não perder texto.
  const trash = async () => {
    if (!note) return
    const ok = await confirm({ title: 'Mandar para a lixeira?', body: `“${note.title}” fica na lixeira e dá para restaurar depois.`, confirmLabel: 'Mandar para a lixeira', danger: true })
    if (!ok) return
    await saveFirst()
    try {
      const r = await kurisuApi.remove(note.id)
      k.reload()
      k.dropTab(note.id)
      toastUndo(k, 'Nota na lixeira', [r.undo_id], 'info')
    } catch { toast('Não foi possível apagar.', { tone: 'error' }) }
  }

  // Grava o que está pendente antes de uma ação que lê ou reescreve o texto no servidor.
  const saveFirst = async () => {
    const id = loadedId.current
    if (id) await send(id)
    return id
  }
  // O texto do servidor é o que está na tela? Sem isso, uma ação que troca o texto lá deixaria o daqui para trás.
  const inServer = (id: string | null) => {
    const ok = !!id && kRef.current.saver.status(id) === 'saved'
    if (!ok) toast(NOT_SAVED, { tone: 'info' })
    return ok
  }

  // Abre o histórico de versões, gravando antes o que estiver pendente.
  const openVersions = async () => {
    // Grava o que está pendente antes: a restauração usa o hash mais novo.
    await saveFirst()
    setDialog('versions')
  }

  // Restaura uma versão antiga: o servidor guarda o texto atual como nova versão, então nada se perde; o editor passa a mostrar o texto restaurado.
  const restoreVersion = async (versionId: string) => {
    if (!note) return
    await saveFirst()
    if (k.saver.status(note.id) !== 'saved') throw new Error(NOT_SAVED)
    const hash = k.saver.hashOf(note.id) ?? note.content_hash
    const r = await kurisuApi.restoreVersion(note.id, versionId, hash)
    k.tabActions.edit(r.note.id)
    adopt(r.note)
    setNote(r.note)
    setWords(r.note.words)
    k.reload()
    toastUndo(k, 'Versão restaurada. O texto anterior virou uma versão.', [r.undo_id])
  }

  // Abre o diálogo de mover/renomear (grava antes, pois mover pode reescrever links em outras notas).
  const openMove = async () => {
    // Grava o que está pendente antes: mover reescreve o texto de quem cita esta nota (e, às vezes, o desta).
    await saveFirst()
    setDialog('move')
  }

  // Depois de mover: realinha o gravador com o texto novo do servidor e atualiza caminho, pasta e título.
  const onMoved = (n: Note) => {
    adopt(n)
    setNote((cur) => (cur?.id === n.id ? { ...cur, path: n.path, folder: n.folder, title: n.title } : cur))
  }

  // Salva esta nota como modelo reutilizável (para criar notas futuras a partir dela).
  const saveAsTemplate = async () => {
    if (!note || !inServer(await saveFirst())) return
    try {
      const r = await kurisuApi.saveTemplate(note.id)
      k.reload()
      toastUndo(k, `Modelo salvo em ${r.note.path}`, [r.undo_id])
    } catch { toast('Não foi possível salvar o modelo.', { tone: 'error' }) }
  }

  // Abre uma ferramenta da Kurisu. A IA lê o texto salvo e o aceite usa o hash dele: sem gravar, não há proposta.
  const runTool = async (tool: KurisuTool) => {
    // A resposta aparece no painel, então ele precisa estar à vista.
    if (focus) onFocus()
    tools.setTool('kurisu')
    if (!tools.open) tools.show()
    if (tool === 'ask') { setAi(null); setAsking(true); return }
    const id = await saveFirst()
    if (!id || loadedId.current !== id) return
    if (!inServer(id)) return
    setAsking(false)
    // Pedir de novo o que já está na tela não joga fora a proposta (nem o resumo já editado).
    if (ai?.tool === tool && ai.id === id) return
    setAi({ tool, id, title: noteRef.current?.title ?? 'Nota' })
  }

  // Aceitou a sugestão da IA: o servidor devolve a nota alterada e quem a mostra passa a ver o texto novo.
  const onAiApplied = (n: Note) => {
    k.tabActions.edit(n.id)
    if (loadedId.current === n.id) {
      adopt(n)
      setNote(n)
      setWords(n.words)
    } else if (k.saver.adopt(n.id, n.body_md, n.content_hash, sessions.text(n.id)) === 'replace') {
      // A nota ficou em outra aba: ela reabre com o texto novo.
      seeNote(n)
      sessions.forNote(n.id).editor.states.delete(n.id)
      if (isDrawingNote(n.body_md)) deck.replace(n.id, n.body_md)
    }
    setConnKey((c) => c + 1)
    k.reload()
  }

  // Abre o diálogo para ligar a nota a um item de outro agente (livro, filme, pessoa…), gravando antes.
  const openLink = async () => {
    if (inServer(await saveFirst())) setDialog('link')
  }

  // Depois de ligar: o servidor reescreveu o texto/metadados da nota; sincroniza editor, contagem e painel de conexões.
  const onLinked = (n: Note, message: string, undoId?: number | null) => {
    k.tabActions.edit(n.id)
    adopt(n)
    setNote(n)
    setWords(n.words)
    setConnKey((c) => c + 1)
    k.reload()
    toastUndo(k, message, [undoId])
  }

  // Notas já ligadas a um item (têm `agente` no cabeçalho) não oferecem de novo "Ligar a um item".
  const isLinked = typeof note?.frontmatter?.agente === 'string'

  // Trocar de nota: a folha nova sobe de leve (ds-rise). Reinicia a animação tirando e pondo a classe, em vez de
  // recriar o editor (recriar perderia o cursor e o histórico de desfazer). Depende só do id da nota mostrada,
  // então salvar ou editar não dispara nada.
  const docRef = useRef<HTMLDivElement>(null)
  const shownId = note?.id
  useLayoutEffect(() => {
    const el = docRef.current
    if (!el || !shownId) return
    el.classList.remove('kr-enter')
    void el.offsetWidth // força o navegador a "esquecer" a animação anterior antes de começar a nova
    el.classList.add('kr-enter')
  }, [shownId])

  // Tipos especiais de nota: de código (abre editor próprio) e de desenho (Excalidraw no lugar do editor de texto).
  const isCodeNote = note?.frontmatter?.tipo === 'codigo'
  const isDrawing = !!note && isDrawingNote(note.body_md)
  const shownText = isDrawing ? note.body_md : ''
  const drawn = useMemo(() => drawingWords(shownText), [shownText])
  const fileName = note ? note.path.split('/').at(-1)?.replace(/\.md$/i, '') || note.title : ''
  const aboveDrawing = useMemo(() => drawingText(shownText, fileName), [shownText, fileName])
  // Num desenho, o Sumário é o do texto que aparece acima dele.
  const drawingOutline = useMemo(() => (aboveDrawing ? outlineOf(aboveDrawing) : NO_OUTLINE), [aboveDrawing])
  // O rodapé diz o formato de verdade: "Desenho", a linguagem da nota de código ou "Markdown".
  const codeLang = isCodeNote ? note?.frontmatter?.linguagem : undefined
  const formatName = isDrawing ? 'Desenho' : isCodeNote ? (typeof codeLang === 'string' && codeLang ? languageLabel(codeLang) : 'Código') : 'Markdown'
  // Tela cheia do desenho (cobre a área do app, sem a tela cheia do sistema). Cada nota abre fora dela.
  const [slot, setSlot] = useState<HTMLDivElement | null>(null)
  // O canvas mora no shell; esta tela só diz onde ele aparece. Ao sair, o traço pendente é gravado antes.
  const { show, hide } = deck
  useEffect(() => {
    const cur = noteRef.current
    if (!slot || !shownId || !cur) return
    show(shownId, cur.body_md, slot)
    return () => hide(shownId)
  }, [slot, shownId, show, hide])

  // ── rolagem por nota ─────────────────────────────────────────────────────────────────────────────────────────
  // A cada rolagem guarda a linha do topo; ao voltar, repõe a mesma linha no mesmo lugar, conferindo por alguns
  // quadros porque o editor estima a altura das linhas que ainda não desenhou.
  const placing = useRef(false)
  const onScroll = () => {
    const box = canvasRef.current
    if (!box || !shownId || placing.current) return
    const y = box.getBoundingClientRect().top
    const pos = editorRef.current?.posAt(y) ?? null
    const line = pos === null ? null : editorRef.current?.lineTop(pos) ?? null
    sessions.scroll.set(shownId, { top: box.scrollTop, pos: line === null ? null : pos, offset: line === null ? 0 : line - y })
  }
  useEffect(() => {
    const box = canvasRef.current
    if (!box || !shownId) return
    const spot: ScrollSpot = sessions.scroll.get(shownId) ?? { top: 0, pos: null, offset: 0 }
    const place = () => {
      const line = spot.pos === null ? null : editorRef.current?.lineTop(spot.pos) ?? null
      box.scrollTop = line === null ? spot.top : box.scrollTop + line - box.getBoundingClientRect().top - spot.offset
    }
    let left = 6
    let frame = 0
    const stop = () => { cancelAnimationFrame(frame); placing.current = false }
    const step = () => { place(); if (--left > 0) frame = requestAnimationFrame(step); else frame = requestAnimationFrame(stop) }
    placing.current = true
    step()
    // Quem mexe manda: a reposição para na primeira ação da pessoa.
    const events = ['wheel', 'pointerdown', 'keydown'] as const
    events.forEach((e) => box.addEventListener(e, stop, { passive: true }))
    return () => { stop(); events.forEach((e) => box.removeEventListener(e, stop)) }
  }, [shownId, sessions])

  // Continuar de onde parou em outro aparelho (spec 103): a letra do topo da tela.
  const readPlace = () => {
    const box = canvasRef.current
    const pos = box ? editorRef.current?.posAt(box.getBoundingClientRect().top + 8) ?? null : null
    return pos === null ? null : { pos, snippet: snippetAt(textNow() ?? '', pos) }
  }
  const goToPlace = ({ pos = 0 }: Position) => {
    if (pos > (textNow() ?? '').length) return false
    // Duas vezes: na primeira, o editor ainda estima a altura das linhas que não desenhou.
    const place = () => {
      const box = canvasRef.current
      const line = editorRef.current?.lineTop(pos) ?? null
      if (box && line !== null) box.scrollTop += line - box.getBoundingClientRect().top
      return line !== null
    }
    const ok = place()
    requestAnimationFrame(() => { place(); requestAnimationFrame(place) })
    return ok
  }

  const panel = properties.panel(noteId)
  const markdown = seen?.id === noteId ? seen.text : sessions.text(noteId) ?? note?.body_md ?? ''
  const accepted = k.saver.acceptedText(noteId)
  const sourceError = useMemo(() => (isDrawing || accepted === null ? undefined : validateFrontmatterSource(accepted, markdown)), [isDrawing, accepted, markdown])

  // Itens do menu "⋯"; alguns só aparecem conforme o tipo da nota (código, já ligada a item).
  const [picking, setPicking] = useState(false)
  /** PDF, texto ou os anexos. Usa o texto da tela, com o que ainda não subiu. */
  const exportNote = () => {
    if (!note) return
    const text = () => k.saver.textOf(note.id) ?? note.body_md
    const paths = [...new Set([...text().matchAll(/!\[\[(anexos\/[^\]|]+)/g)].map((m) => m[1]))].slice(0, 10)
    openExport({
      title: note.title, sensitive: withAncestors(note.folder)[0] === PRIVATE_FOLDER ? 'saúde' : undefined,
      formats: [...textFormats(note.title, text), ...(paths.length ? [{
        id: 'files', label: paths.length === 1 ? 'Anexo' : 'Anexos',
        files: () => Promise.all(paths.map(async (p) => { const blob = await kurisuApi.attachmentBlob(p); return new File([blob], p.split('/').pop()!, { type: blob.type }) })),
      }] : [])],
    })
  }
  const menuItems: MenuItem[] = [
    ...(isCodeNote ? [{ id: 'open-code', label: 'Abrir o código no editor', onSelect: () => { editorRef.current?.openCode() } }] : []),
    { id: 'add-property', label: 'Adicionar propriedade', onSelect: () => { readPanel(); if (properties.sourceOpen(noteId)) { if (sourceError) return; showSource(false) } setPanel({ collapsed: false, adding: true }) } },
    { id: 'ai-summary', label: 'IA: resumir a nota…', onSelect: () => void runTool('summary') },
    { id: 'ai-links', label: 'IA: sugerir links…', onSelect: () => void runTool('links') },
    { id: 'ai-tags', label: 'IA: sugerir tags…', onSelect: () => void runTool('tags') },
    { id: 'ai-tasks', label: 'IA: extrair tarefas…', onSelect: () => void runTool('tasks') },
    ...(!isDrawing ? [{ id: 'ai-cards', label: 'IA: sugerir flashcards…', onSelect: () => void runTool('cards') }] : []),
    { id: 'graph', label: 'Ver no grafo', onSelect: () => openGraph() },
    ...(!isLinked ? [{ id: 'link-entity', label: 'Ligar a um item…', onSelect: () => void openLink() }] : []),
    { id: 'move', label: 'Mover ou renomear…', onSelect: () => void openMove() },
    { id: 'template', label: 'Salvar como modelo', onSelect: () => void saveAsTemplate() },
    ...(!isDrawing ? [{ id: 'photos', label: 'Inserir fotos…', onSelect: () => setPicking(true) }] : []),
    { id: 'export', label: 'Exportar…', onSelect: exportNote },
    { id: 'versions', label: 'Versões…', onSelect: () => void openVersions() },
    { id: 'trash', label: 'Mandar para a lixeira…', onSelect: () => void trash() },
  ]

  const openHere = (id: string) => { if (tools.mode === 'drawer') tools.hide(); k.openNote(id) }
  const openGraph = () => k.goto({ view: 'graph', filter: { kind: 'all' }, graphFrom: noteId })
  // Fora do bloco da nota para continuar montado enquanto outra nota carrega.
  const around = (
    <>
      <SidePanel panel={tools} slot={panelSlot}>
        {tools.tool === 'kurisu' ? (note ? <KurisuTools drawing={isDrawing} onRun={(t) => void runTool(t)} active={asking ? 'ask' : ai?.tool} slotRef={setReplySlot} /> : null)
          : !note || load === 'missing' ? (load === 'loading' ? <LoadingState variant="row" count={3} /> : <p className="kr-panel-hint">Abra uma nota para ver isto.</p>)
          : tools.tool === 'connections' ? (
            <Connections key={note.id} note={note} markdown={markdown} reloadKey={connKey} onOpenNote={openHere} onOpenTarget={(target) => { if (tools.mode === 'drawer') tools.hide(); void openTarget({ target, heading: '' }) }}
              onOpenHref={openHref} onGraph={openGraph} onLinkEntity={isLinked ? undefined : () => { if (tools.mode === 'drawer') tools.hide(); void openLink() }} />
          ) : (
            <Outline note={note} words={words} outline={isDrawing ? drawingOutline : outline} fresh={() => (isDrawing ? drawingOutline : outlineOf(textNow() ?? ''))} editorRef={isDrawing ? drawingRef : editorRef} canvasRef={canvasRef}
              onPicked={() => { if (tools.mode === 'drawer') tools.hide() }} onTag={(tag) => k.pickFilter({ kind: 'tag', path: tag }, 'tags')} />
          )}
      </SidePanel>
      <ReplySlot.Provider value={replySlot}>
      {ai?.tool === 'cards' && <SuggestCardsDialog key={ai.id} noteId={ai.id} onClose={() => setAi(null)} />}
      {ai && ai.tool !== 'cards' && <AiDialog key={`${ai.id}:${ai.tool}`} noteId={ai.id} action={ai.tool} from={ai.id === noteId ? undefined : ai.title} onClose={() => setAi(null)} onApplied={onAiApplied} notify={(message, undoId) => toastUndo(k, message, [undoId])} />}
      {asking && <AskDialog space={k.prefs.space} onClose={() => setAsking(false)} onOpenNote={openHere} />}
      </ReplySlot.Provider>
    </>
  )

  const bar = { focus, onFocus, onBack, panel: focus ? undefined : { open: tools.open, toggle: tools.open ? tools.hide : tools.show } }
  if (load === 'missing' || !note) {
    return (
      <>
      <div className="kr-workspace" data-kurisu-caderno="" data-focus={focus ? 'true' : 'false'}>
        <NoteBar {...bar} folder={k.explorer.byId.get(noteId)?.folder ?? null} />
        {load === 'missing' ? <ErrorState title="Essa nota não existe mais" hint="Ela pode ter sido apagada. Veja a Lixeira ou escolha outra nota." onRetry={() => k.dropTab(noteId)} />
          : load === 'error' ? <ErrorState onRetry={() => { setLoad('loading'); setTries((n) => n + 1) }} />
          : <div className="kr-pad"><LoadingState variant="row" count={4} /></div>}
      </div>
      {around}
      </>
    )
  }

  return (
    <>
    <div ref={rootRef} className="kr-workspace" data-kurisu-caderno="" style={appearanceStyle(k.prefs)} data-kind={isDrawing ? 'drawing' : undefined} data-focus={focus ? 'true' : 'false'}
      onMouseMove={() => { const el = rootRef.current; if (el && el.dataset.typing === 'true') { el.dataset.typing = 'false'; clearTimeout(typingTimer.current) } }}>
      <NoteBar {...bar} folder={note.folder} pinned={note.pinned} onPin={() => void togglePin()} items={menuItems} />

      {conflict && (
        <div className="kr-banner" role="alert">
          <Icon name="warning" size={16} />
          <p>A nota mudou em outro lugar. O que você escreveu está guardado em <b>{fileLabel(conflict)}</b>; aqui voltou a versão mais recente.</p>
          <Button size="sm" onClick={() => { k.dismissConflict(noteId); k.openNote(conflict.id) }}>Abrir a cópia</Button>
          <IconButton icon="close" label="Dispensar aviso" onClick={() => k.dismissConflict(noteId)} />
        </div>
      )}

      {!isDrawing && <ResumeOffer kind="note" refId={note.id} box={canvasRef} read={readPlace} goTo={goToPlace} />}

      <div ref={canvasRef} className="kr-canvas" aria-label="Editor" onScroll={onScroll}>
        <div ref={docRef} className="kr-doc">
          <article className="kr-page">
            {isDrawing ? <DrawingName key={`nome-${noteId}`} noteId={noteId} name={fileName} /> : <p className="kr-document-name">{fileName}</p>}
            <Properties key={noteId} markdown={markdown} collapsed={panel.collapsed} adding={panel.adding} draft={panel.draft} source={properties.sourceOpen(noteId)} sourceError={sourceError}
              onCollapsedChange={(collapsed) => setPanel({ collapsed })} onAddingChange={(adding) => setPanel({ adding })} onSourceChange={isDrawing ? undefined : showSource} onEdit={editProperties} />
            <EntityBar note={note} reloadKey={connKey} onOpenHref={openHref} />
            {aboveDrawing && <DrawingText ref={drawingRef} noteId={noteId} text={aboveDrawing} data={data} preview={preview} font={k.prefs.font} />}
            {isDrawing ? (
              <section className="kr-drawing-card" aria-label="Desenho">
                <header>
                  <b>Desenho livre</b>
                  <IconButton icon="zen" size={16} label="Desenho em tela cheia" onClick={() => deck.setFull(true, noteId)} />
                </header>
                <div ref={setSlot} className="kr-drawing" />
              </section>
            ) : (
            <NoteEditor
              ref={editorRef}
              noteId={note.id}
              key={"editor-" + note.id} session={editor}
              initialText={k.saver.textOf(note.id) ?? note.body_md}
              onChange={onChange}
              onType={onType}
              onActivity={onActivity}
              data={data}
              preview={preview}
              cards={cards}
              onAttach={async file => {
                const counts = sessions.attaching
                counts.set(noteId, (counts.get(noteId) ?? 0) + 1)
                try { return await sendAttachment(file) }
                finally {
                  const left = (counts.get(noteId) ?? 1) - 1
                  if (left) counts.set(noteId, left)
                  else counts.delete(noteId)
                }
              }}
              tooltipParent={tooltipParent}
              setup={properties.setup}
              debounceMs={900}
              font={k.prefs.font}
              smartTypography={k.prefs.smartTypography}
              autoFocus={autoFocus?.id === note.id ? autoFocus.mode : false}
            />
            )}
          </article>
        </div>
      </div>

      <footer className="kr-document-footer" data-attention={status === 'error' || status === 'queued' || undefined}>
          <span className="kr-document-tools">
            <AppearanceButton prefs={k.prefs} setPrefs={k.setPrefs} />
            {/* mousedown não rouba o foco: a seleção do texto continua lá para receber o formato */}
            {!isDrawing && <IconButton ref={formatRef} icon="font" size={16} label={k.prefs.capsule ? 'Recolher formatação' : 'Mostrar formatação'} aria-expanded={k.prefs.capsule}
              onMouseDown={(e) => e.preventDefault()} onClick={() => k.setPrefs({ capsule: !k.prefs.capsule })} />}
            {/* Ditado: "nova linha", "nova tarefa" e outros comandos viram Markdown (lib/dictation.ts). */}
            {!isDrawing && <HoldToTalk onText={(said) => editorRef.current?.insert(dictate(said))} />}
          </span>
        <span className="kr-document-state">
          <span className="kr-document-format">{formatName}</span>
          <span className="kr-status" data-status={status} data-flash={flash?.id === noteId ? 'true' : 'false'} role="status" aria-live="polite">{status === 'error' && sourceError ? 'Propriedades a revisar' : STATUS_LABEL[status]}</span>
          {status === 'error' && !sourceError && <Button size="sm" onClick={flush}>Tentar de novo</Button>}
        </span>
        <WordCount words={isDrawing ? drawn : words} today={today} goal={k.prefs.dailyGoal} />
      </footer>

      {/* Fechada, a formatação mora no rodapé: flutuando, ela cobria palavras da nota nas telas médias. */}
      {!isDrawing && k.prefs.capsule && <FormatBar className="kr-capsule" open onToggle={() => { k.setPrefs({ capsule: false }); formatRef.current?.focus() }} onFormat={(cmd) => editorRef.current?.format(cmd)}
        onColor={(kind, color) => editorRef.current?.setColor(kind, color)} />}

      {picking && <PhotoPicker action="Pôr na nota" onClose={() => setPicking(false)} onDone={(files) => { setPicking(false); editorRef.current?.attach(files) }} />}
      {dialog === 'move' && <MoveDialog note={note} onClose={() => setDialog(null)} onMoved={onMoved} />}
      {dialog === 'link' && <LinkEntityDialog note={note} onClose={() => setDialog(null)} onLinked={onLinked} />}
      {dialog === 'versions' && <VersionsDialog noteId={note.id} onClose={() => setDialog(null)} onRestore={restoreVersion} />}
      {card && (
        <CardDialog noteId={note.id} cardKey={card.key} inner={card.inner} data={data} preview={preview} font={k.prefs.font} onClose={() => setCard(null)}
          onSave={(content) => { if (!editorRef.current?.replaceCard(card.key, content)) toast('Esse cartão não está mais na nota.', { tone: 'error' }) }} />
      )}
    </div>
    {around}
    </>
  )
}
