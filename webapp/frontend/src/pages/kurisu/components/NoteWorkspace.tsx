// A nota aberta: editor em live preview com gravação automática, estado de gravação, sumário, versões,
// mover/renomear, fixar e apagar (com Desfazer). O texto vive dentro do editor; o React só vê o texto com debounce.

import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button, ErrorState, Icon, IconButton, LoadingState, Menu, type MenuItem } from '../../../design'
import { readingMinutes, extractOutline, type OutlineItem } from '../../../design/core/notes'
import { confirm } from '../../../design/headless/confirm'
import { toast } from '../../../design/headless/toast'
import { onOfflineSynced } from '../../../lib/offlineWrites'
import { DrawingEditor } from './DrawingEditor'
import { isDrawingNote } from '../lib/excalidrawMd'
import { FormatBar, NoteEditor, type CompletionData, type LivePreviewOptions, type NoteEditorHandle, type NoteTarget } from '../../../design/ui/note-editor'
import { refDeepLink } from '../../violet/lib/refs'
import { useKurisu, type OpenNoteHandle } from '../context'
import { kurisuApi } from '../kurisuApi'
import { pinFile } from '../lib/treeOps'
import { toastUndo } from '../lib/undo'
import { openAttachment, sendAttachment } from '../lib/attachments'
import { findLinked } from '../lib/links'
import type { Outcome } from '../lib/saver'
import { useTitleFollow } from '../lib/useTitleFollow'
import type { AiAction, Note, NoteSummary, RefProvider, TreeNode } from '../types'
import type { CardKey } from '../../../design/core/noteBlocks'
import { AiDialog } from './AiDialog'
import { SuggestCardsDialog } from '../cards/SuggestCardsDialog'
import { AppearanceButton, appearanceStyle } from './Appearance'
import { CardDialog } from './CardDialog'
import { Connections } from './Connections'
import { EntityBar } from './EntityBar'
import { LinkEntityDialog } from './LinkEntityDialog'
import { MoveDialog, VersionsDialog } from './Dialogs'
import { OutlineRail } from './OutlineRail'
import { WordCount } from './WordCount'

// Estado da gravação mostrado ao usuário: salvo, gravando (dirty), guardado só no aparelho (offline) ou falha.
type Status = 'saved' | 'dirty' | 'queued' | 'error'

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

// Propriedades do espaço de trabalho da nota: qual nota abrir e como o pai controla voltar/modo foco.
interface Props {
  noteId: string
  /** Voltar para a lista (celular). */
  onBack?: () => void
  /** Modo foco: o pai esconde as colunas. */
  focus: boolean
  onFocus: () => void
  tooltipParent: HTMLElement | null
}

/** A nota aberta: editor, gravação automática, painéis (sumário, versões, conexões) e as ações da nota. */
// Espaço de trabalho completo da nota aberta com editor, autosave, sumário e ações.
export function NoteWorkspace({ noteId, onBack, focus, onFocus, tooltipParent }: Props) {
  const k = useKurisu()
  // kRef guarda o contexto mais recente sem precisar entrar nas dependências dos efeitos (evita recarregar a nota à toa).
  const kRef = useRef(k)
  kRef.current = k
  const navigate = useNavigate()

  // Controle do editor (ler/trocar o texto, focar) e qual nota está de fato carregada nele.
  const editorRef = useRef<NoteEditorHandle>(null)
  // Id da nota atualmente carregada dentro do editor.
  const loadedId = useRef<string | null>(null)
  // Pasta da nota carregada, usada como base para resolver links relativos.
  const loadedNoteFolder = useRef('')
  // Metadados e conteúdo inicial da nota carregada do servidor.
  const [note, setNote] = useState<Note | null>(null)  // a nota carregada do servidor (metadados + texto inicial)
  // Estado do carregamento da nota atual.
  const [load, setLoad] = useState<'loading' | 'ok' | 'error' | 'missing'>('loading')
  // Estado atual da gravação automática da nota.
  const [status, setStatus] = useState<Status>('saved')  // estado atual da gravação
  // "Salvo" só aparece logo depois de gravar e some sozinho (~2 s): avisa sem ficar pedindo atenção o tempo todo.
  // "Salvando…", "Salvo no aparelho" e "Não salvou" continuam visíveis enquanto valerem.
  const [savedFlash, setSavedFlash] = useState(false)
  // Último estado de gravação observado para disparar o flash de "Salvo".
  const prevStatus = useRef<Status>('saved')
  useEffect(() => {
    const before = prevStatus.current
    prevStatus.current = status
    if (status !== 'saved' || before === 'saved') return
    setSavedFlash(true)
    const t = setTimeout(() => setSavedFlash(false), 2000)
    return () => clearTimeout(t)
  }, [status])
  // Conflito de edição (outra tela mexeu na nota): guarda a cópia onde o texto digitado foi salvo.
  const [conflict, setConflict] = useState<{ copy: NoteSummary } | null>(null)
  // Controla a abertura do painel flutuante de informações e sumário.
  const [info, setInfo] = useState(false)  // painel de informações (estatísticas, tags, sumário) aberto?
  // Títulos da nota (sumário da margem e do painel de informações). Acompanha o texto pelo debounce do editor.
  const [outline, setOutline] = useState<OutlineItem[]>([])
  // O trilho da margem está visível? Então o painel de informações não repete o sumário.
  const [railShown, setRailShown] = useState(false)
  // Referência à área da folha (usada para posicionar tooltips e medir o espaço do trilho).
  const canvasRef = useRef<HTMLDivElement>(null)
  // Contagem de palavras da nota atualmente aberta.
  const [words, setWords] = useState(0)  // contagem de palavras da nota aberta
  // Palavras escritas hoje em todas as notas (servidor). Começa com uma leitura e depois vem junto de cada gravação.
  const [today, setToday] = useState<number | null>(null)
  useEffect(() => {
    let live = true
    kurisuApi.today().then((r) => { if (live) setToday(r.words) }).catch(() => undefined)
    return () => { live = false }
  }, [])
  // Controla a abertura do menu de ações extras ("⋯").
  const [menu, setMenu] = useState(false)  // menu "⋯" aberto?
  // Diálogo modal atualmente aberto (versões, mover ou ligar entidade).
  const [dialog, setDialog] = useState<'versions' | 'move' | 'link' | 'cards' | null>(null)
  // Ação de IA atualmente aberta em diálogo.
  const [ai, setAi] = useState<AiAction | null>(null)  // ação de IA em andamento (resumir, sugerir links/tags/tarefas…)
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
  const pendingJump = useRef<{ id: string; heading: string } | null>(null)

  // ── carregar a nota (e gravar a anterior antes de trocar) ────────────────────────────────────────────────────
  // Grava na hora o texto do editor (usado ao trocar de nota, esconder a página ou fechar a aba).
  const flush = useCallback(() => {
    const id = loadedId.current
    const text = editorRef.current?.getText()
    if (id && text != null) void kRef.current.saver.submit(id, text)
  }, [])

  // O `# Título` conduz o nome do arquivo: quando ele assenta, o servidor renomeia e reescreve os links das outras notas.
  // Fica ANTES do efeito que carrega a nota: ao trocar de nota, o título da anterior assenta antes de ela sair do editor.
  const syncTitle = useCallback(async (id: string) => {
    const sent = loadedId.current === id ? editorRef.current?.getText() ?? null : null
    if (sent != null) await kRef.current.saver.submit(id, sent)
    const r = await kurisuApi.syncName(id)
    if (!r.renamed) return
    kRef.current.reload()
    if (loadedId.current === id) {
      setConnKey((n) => n + 1)
      setNote((cur) => (cur && cur.id === id ? { ...cur, path: r.note.path, folder: r.note.folder, title: r.note.title } : cur))
      const now = editorRef.current?.getText() ?? null
      if (now !== null && r.note.body_md !== now) {
        // A própria nota citava a si mesma e o servidor reescreveu o link: o editor passa a mostrar o texto novo.
        kRef.current.saver.rebase(id, r.note.body_md, r.note.content_hash)
        if (now === sent) editorRef.current?.replaceText(r.note.body_md)
      }
    }
    if (r.rewritten_links > 0) {
      toast(`Renomeado para “${r.note.title}” · ${plural(r.rewritten_links, 'link atualizado', 'links atualizados')}`, { tone: 'success' })
    }
  }, [])
  // Avisa o hook que o usuário digitou; ele decide quando o título "assentou" e chama syncTitle.
  const onActivity = useTitleFollow(noteId, syncTitle)

  // Nota recém-criada: o editor já nasce com o cursor nela. Se ela nasceu com o título padrão ("# Sem título"), o
  // título vem selecionado: é só digitar o nome de verdade. Nota de modelo (já tem texto) fica com o cursor no fim.
  const [autoFocus, setAutoFocus] = useState<boolean | 'title'>(false)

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
      setOutline(extractOutline(n.body_md))
      setWords(n.words)
      setStatus('saved')
      setLoad('ok')
      if (kRef.current.justCreated.current === n.id) {
        kRef.current.justCreated.current = null
        setAutoFocus(/^#\s+Sem título\s*$/m.test(n.body_md.split('\n', 1)[0]) ? 'title' : true)
      } else if (kRef.current.focusEnd.current === n.id) {
        // Veio do "Continuar de onde parou": cursor no fim, pronto para seguir escrevendo.
        kRef.current.focusEnd.current = null
        setAutoFocus(true)
      }
    }).catch((e: unknown) => {
      if (!live) return
      // Nota apagada ou id inválido: o servidor responde 400 com "não encontrada".
      setLoad(e instanceof Error && /encontrada/i.test(e.message) ? 'missing' : 'error')
    })
    return () => { live = false; flush() }
  }, [noteId, tries, flush])

  // Quem reorganiza pela árvore (mover, renomear, desfazer) usa isto: grava o rascunho antes e, depois, a nota aberta
  // mostra o que o servidor reescreveu (nome, pasta, estrela, links). O que foi digitado no meio tempo nunca é trocado.
  const { openNoteRef } = k
  useEffect(() => {
    let sent: string | null = null
    const handle: OpenNoteHandle = {
      flush: async () => {
        sent = editorRef.current?.getText() ?? null
        if (loadedId.current && sent !== null) await kRef.current.saver.submit(loadedId.current, sent)
      },
      refresh: async () => {
        const id = loadedId.current
        if (!id) return
        const n = await kurisuApi.get(id)
        if (loadedId.current !== id) return
        setNote((cur) => (cur?.id === id ? { ...cur, path: n.path, folder: n.folder, title: n.title, pinned: n.pinned, content_hash: n.content_hash } : cur))
        const now = editorRef.current?.getText() ?? null
        if (now === sent && now !== n.body_md) {
          kRef.current.saver.rebase(id, n.body_md, n.content_hash)
          editorRef.current?.replaceText(n.body_md)
        }
        setConnKey((c) => c + 1)
      },
    }
    openNoteRef.current = handle
    return () => { if (openNoteRef.current === handle) openNoteRef.current = null }
  }, [openNoteRef])

  // Fechar a aba, trocar de app ou esconder a página também grava.
  useEffect(() => {
    // Salva a nota quando a aba perde visibilidade.
    const onHide = () => { if (document.visibilityState === 'hidden') flush() }
    // Salva e pede confirmação ao navegador se houver alterações pendentes ao sair.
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
    // O total de hoje vale para qualquer nota que acabou de ser gravada (inclusive a anterior, gravada ao trocar).
    if (o.kind === 'saved' && typeof o.today === 'number') setToday(o.today)
    if (id !== loadedId.current) return
    if (o.kind === 'saved') {
      setStatus('saved')
      setNote((cur) => (cur && cur.id === id ? { ...cur, title: o.note.title, path: o.note.path, folder: o.note.folder, tags: o.note.tags, words: o.note.words, updated_at: o.note.updated_at, content_hash: o.note.content_hash, people: o.note.people ?? cur.people, refs: o.note.refs ?? cur.refs } : cur))
      setWords(o.note.words)
      setConnKey((n) => n + 1)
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

  // A fila offline enviou o que estava guardado no aparelho: o selo deixa de dizer "Salvo no aparelho".
  useEffect(() => onOfflineSynced(() => setStatus((s) => (s === 'queued' ? 'saved' : s))), [])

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
    const hit = extractOutline(editorRef.current?.getText() ?? '').find((o) => norm(o.text) === norm(heading))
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
      if (id === loadedId.current) return extractOutline(editorRef.current?.getText() ?? '').map((o) => o.text)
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
        if (/^#\s/m.test(editorRef.current?.getText() ?? '')) text = text.replace(/^#\s.*\n+/, '')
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
  }, [load, note, jumpToHeading])

  // ── ações ────────────────────────────────────────────────────────────────────────────────────────────────────
  // Enquanto o usuário digita, a tela esmaece a barra (data-typing); o timer a traz de volta 1,6 s depois da última tecla.
  const typingTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  // Referência ao container raiz usada para alternar o atributo data-typing.
  const rootRef = useRef<HTMLDivElement>(null)
  // A cada tecla: marca "salvando" e liga o modo de digitação.
  const onType = useCallback(() => {
    setStatus((s) => (s === 'dirty' ? s : 'dirty'))
    const el = rootRef.current
    if (!el) return
    el.dataset.typing = 'true'
    clearTimeout(typingTimer.current)
    typingTimer.current = setTimeout(() => { el.dataset.typing = 'false' }, 1600)
  }, [])
  useEffect(() => () => clearTimeout(typingTimer.current), [])

  // O editor avisa (com debounce de 900 ms) que o texto mudou: manda para a gravação automática e atualiza o sumário.
  const onChange = useCallback((id: string, text: string) => {
    void kRef.current.saver.submit(id, text)
    if (id === loadedId.current) setOutline(extractOutline(text))
  }, [])

  // Abre/fecha o painel de informações; ao abrir, recalcula o sumário com o texto mais recente do editor.
  const toggleInfo = () => {
    if (!info) {
      const text = editorRef.current?.getText() ?? note?.body_md ?? ''
      setOutline(extractOutline(text))
    }
    setInfo((x) => !x)
  }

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
    flush()
    try {
      const r = await kurisuApi.remove(note.id)
      k.reload()
      k.goto({ view: 'notes', filter: { kind: 'all' } })
      toastUndo(k, 'Nota na lixeira', [r.undo_id], 'info')
    } catch { toast('Não foi possível apagar.', { tone: 'error' }) }
  }

  // Abre o histórico de versões, gravando antes o que estiver pendente.
  const openVersions = async () => {
    // Grava o que está pendente antes: a restauração usa o hash mais novo.
    const id = loadedId.current
    const text = editorRef.current?.getText()
    if (id && text != null) await k.saver.submit(id, text)
    setDialog('versions')
  }

  // Restaura uma versão antiga: o servidor guarda o texto atual como nova versão, então nada se perde; o editor passa a mostrar o texto restaurado.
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

  // Abre o diálogo de mover/renomear (grava antes, pois mover pode reescrever links em outras notas).
  const openMove = async () => {
    // Grava o que está pendente antes: mover reescreve o texto de quem cita esta nota (e, às vezes, o desta).
    const id = loadedId.current
    const text = editorRef.current?.getText()
    if (id && text != null) await k.saver.submit(id, text)
    setDialog('move')
  }

  // Depois de mover: realinha o gravador com o texto novo do servidor e atualiza caminho, pasta e título.
  const onMoved = (n: Note) => {
    k.saver.rebase(n.id, n.body_md, n.content_hash)
    if (editorRef.current?.getText() !== n.body_md) editorRef.current?.replaceText(n.body_md)
    setNote((cur) => (cur ? { ...cur, path: n.path, folder: n.folder, title: n.title } : cur))
  }

  // Salva esta nota como modelo reutilizável (para criar notas futuras a partir dela).
  const saveAsTemplate = async () => {
    if (!note) return
    const id = loadedId.current
    const text = editorRef.current?.getText()
    if (id && text != null) await k.saver.submit(id, text)
    try {
      const r = await kurisuApi.saveTemplate(note.id)
      k.reload()
      toast(`Modelo salvo em ${r.note.path}`, { tone: 'success' })
    } catch { toast('Não foi possível salvar o modelo.', { tone: 'error' }) }
  }

  // Abre uma ação de IA (resumir, links, tags, tarefas).
  const openAi = async (action: AiAction) => {
    // Grava o que está pendente antes: a IA lê o texto salvo e o aceite usa o hash dele.
    const id = loadedId.current
    const text = editorRef.current?.getText()
    if (id && text != null) await k.saver.submit(id, text)
    setAi(action)
  }

  // Sugere flashcards desta nota. Grava o que está pendente antes: a IA lê o texto salvo.
  const openCards = async () => {
    const id = loadedId.current
    const text = editorRef.current?.getText()
    if (id && text != null) await k.saver.submit(id, text)
    setDialog('cards')
  }

  // Aceitou a sugestão da IA: o servidor devolve a nota alterada e o editor passa a mostrar o texto novo.
  const onAiApplied = (n: Note) => {
    k.saver.rebase(n.id, n.body_md, n.content_hash)
    editorRef.current?.replaceText(n.body_md)
    setNote(n)
    setWords(n.words)
    k.reload()
  }

  // Abre o diálogo para ligar a nota a um item de outro agente (livro, filme, pessoa…), gravando antes.
  const openLink = async () => {
    const id = loadedId.current
    const text = editorRef.current?.getText()
    if (id && text != null) await k.saver.submit(id, text)
    setDialog('link')
  }

  // Depois de ligar: o servidor reescreveu o texto/metadados da nota; sincroniza editor, contagem e painel de conexões.
  const onLinked = (n: Note) => {
    k.saver.rebase(n.id, n.body_md, n.content_hash)
    if (editorRef.current?.getText() !== n.body_md) editorRef.current?.replaceText(n.body_md)
    setNote(n)
    setWords(n.words)
    setConnKey((c) => c + 1)
    k.reload()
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
  // Tela cheia do desenho (cobre a área do app, sem a tela cheia do sistema). Cada nota abre fora dela.
  const [drawFull, setDrawFull] = useState(false)
  useEffect(() => { setDrawFull(false) }, [shownId])

  // Itens do menu "⋯"; alguns só aparecem conforme o tipo da nota (código, já ligada a item).
  const menuItems: MenuItem[] = [
    ...(isCodeNote ? [{ id: 'open-code', label: 'Abrir o código no editor', onSelect: () => { editorRef.current?.openCode() } }] : []),
    { id: 'ai-summary', label: 'IA: resumir a nota…', onSelect: () => void openAi('summary') },
    { id: 'ai-links', label: 'IA: sugerir links…', onSelect: () => void openAi('links') },
    { id: 'ai-tags', label: 'IA: sugerir tags…', onSelect: () => void openAi('tags') },
    { id: 'ai-tasks', label: 'IA: extrair tarefas…', onSelect: () => void openAi('tasks') },
    ...(!isDrawing ? [{ id: 'ai-cards', label: 'IA: sugerir flashcards…', onSelect: () => void openCards() }] : []),
    { id: 'graph', label: 'Ver no grafo', onSelect: () => k.goto({ view: 'graph', filter: { kind: 'all' }, graphFrom: noteId }) },
    ...(!isLinked ? [{ id: 'link-entity', label: 'Ligar a um item…', onSelect: () => void openLink() }] : []),
    { id: 'move', label: 'Mover ou renomear…', onSelect: () => void openMove() },
    { id: 'template', label: 'Salvar como modelo', onSelect: () => void saveAsTemplate() },
    { id: 'versions', label: 'Versões…', onSelect: () => void openVersions() },
    { id: 'trash', label: 'Mandar para a lixeira…', onSelect: () => void trash() },
  ]

  if (load === 'missing') {
    return <ErrorState title="Essa nota não existe mais" hint="Ela pode ter sido apagada. Veja a Lixeira ou escolha outra nota." onRetry={() => k.goto({ view: 'notes', filter: { kind: 'all' } })} />
  }
  if (!note) {
    return load === 'error' ? <ErrorState onRetry={() => setTries((n) => n + 1)} /> : <div className="kr-pad"><LoadingState variant="row" count={4} /></div>
  }

  // Migalhas do local da nota ("Pasta / Subpasta"); na raiz mostra "Raiz".
  const crumbs = note.folder ? note.folder.split('/') : []
  return (
    <div ref={rootRef} className="kr-workspace" data-kurisu-caderno="" style={appearanceStyle(k.prefs)} data-kind={isDrawing ? 'drawing' : undefined} data-focus={focus ? 'true' : 'false'} data-loading={load === 'loading' ? 'true' : 'false'}
      onMouseMove={() => { const el = rootRef.current; if (el && el.dataset.typing === 'true') { el.dataset.typing = 'false'; clearTimeout(typingTimer.current) } }}>
      <div className="kr-actions">
        {onBack && <button type="button" className="kr-back" onClick={onBack}><Icon name="left" size={14} /> Notas</button>}
        <p className="kr-crumbs" aria-label="Local da nota">{crumbs.length ? crumbs.join(' / ') : 'Raiz'}</p>
        <span className="kr-grow" />
        <span className="kr-status" data-status={status} data-flash={savedFlash ? 'true' : 'false'} role="status" aria-live="polite">{STATUS_LABEL[status]}</span>
        {status === 'error' && <Button size="sm" onClick={flush}>Tentar de novo</Button>}
        {isDrawing && <IconButton icon={drawFull ? 'zen-exit' : 'zen'} label={drawFull ? 'Sair da tela cheia do desenho' : 'Desenho em tela cheia'} aria-pressed={drawFull} onClick={() => setDrawFull((v) => !v)} />}
        <IconButton icon="pin" label={note.pinned ? 'Soltar a nota' : 'Fixar a nota'} aria-pressed={note.pinned} onClick={() => void togglePin()} />
        <IconButton icon="info" label="Informações e sumário" aria-expanded={info} onClick={toggleInfo} />
        {/* Modo zen: no zen o botão vira "Sair" (é o caminho visível de volta, já que o menu do app some junto). */}
        <IconButton icon={focus ? 'zen-exit' : 'zen'} className="kr-focusbtn" label={focus ? 'Sair do modo zen (Esc)' : 'Modo zen (Ctrl+\\)'} aria-pressed={focus} onClick={onFocus} />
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

      <div ref={canvasRef} className="kr-canvas" aria-label="Editor">
        <div ref={docRef} className="kr-doc">
          <article className="kr-page">
            {!isDrawing && <p className="kr-document-name">{note.path.split('/').at(-1)?.replace(/\.md$/i, '') || note.title}</p>}
            <EntityBar note={note} reloadKey={connKey} onOpenHref={openHref} />
            {isDrawing ? (
              <DrawingEditor noteId={note.id} md={note.body_md} onChange={onChange} full={drawFull} onFullChange={setDrawFull} />
            ) : (
            <NoteEditor
              ref={editorRef}
              noteId={note.id}
              initialText={note.body_md}
              onChange={onChange}
              onType={onType}
              onActivity={onActivity}
              data={data}
              preview={preview}
              cards={cards}
              onAttach={sendAttachment}
              tooltipParent={tooltipParent}
              debounceMs={900}
              font={k.prefs.font}
              smartTypography={k.prefs.smartTypography}
              autoFocus={autoFocus}
            />
            )}
          </article>
          {/* desenho: sem notas de rodapé (as conexões continuam no painel de Informações) */}
          {!isDrawing && (
            <div className="kr-below">
              <Connections note={note} reloadKey={connKey} onOpenNote={(id) => k.openNote(id)} onOpenHref={openHref} />
            </div>
          )}
        </div>
      </div>

      {!isDrawing && <footer className="kr-document-footer">
        <AppearanceButton prefs={k.prefs} setPrefs={k.setPrefs} />
        <span className="kr-document-format">Markdown</span>
        <WordCount words={words} today={today} goal={k.prefs.dailyGoal} />
      </footer>}

      {!isDrawing && <OutlineRail outline={outline} editorRef={editorRef} canvasRef={canvasRef} onShownChange={setRailShown} />}

      {info && (
        <div className="kr-info" role="dialog" aria-label="Informações da nota">
          <div className="kr-info-stats">
            <div><b>{words}</b><span>palavras</span></div>
            <div><b>{readingMinutes(words)} min</b><span>de leitura</span></div>
            <div><b>{note.tags.length}</b><span>{note.tags.length === 1 ? 'tag' : 'tags'}</span></div>
          </div>
          {!railShown && <p className="ds-mono kr-info-title">Sumário</p>}
          {railShown ? null : outline.length ? (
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

      <FormatBar className="kr-capsule" open={k.prefs.capsule} onToggle={() => k.setPrefs({ capsule: !k.prefs.capsule })} onFormat={(cmd) => editorRef.current?.format(cmd)}
        onColor={(kind, color) => editorRef.current?.setColor(kind, color)} />

      {dialog === 'move' && <MoveDialog note={note} onClose={() => setDialog(null)} onMoved={onMoved} />}
      {dialog === 'cards' && <SuggestCardsDialog noteId={note.id} onClose={() => setDialog(null)} />}
      {dialog === 'link' && <LinkEntityDialog note={note} onClose={() => setDialog(null)} onLinked={onLinked} />}
      {dialog === 'versions' && <VersionsDialog noteId={note.id} onClose={() => setDialog(null)} onRestore={restoreVersion} />}
      {card && (
        <CardDialog cardKey={card.key} inner={card.inner} data={data} preview={preview} font={k.prefs.font} onClose={() => setCard(null)}
          onSave={(content) => { if (!editorRef.current?.replaceCard(card.key, content)) toast('Esse cartão não está mais na nota.', { tone: 'error' }) }} />
      )}
      {ai && <AiDialog noteId={note.id} action={ai} onClose={() => setAi(null)} onApplied={onAiApplied} />}
    </div>
  )
}
