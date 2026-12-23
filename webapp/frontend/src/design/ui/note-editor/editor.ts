// Montagem do CodeMirror 6 do Caderno. O texto da nota vive DENTRO do EditorState (nunca em useState por tecla);
// o React só recebe o texto com debounce. Cada nota guarda o próprio EditorState, então o desfazer sobrevive à troca.

import { defaultKeymap, history, historyKeymap } from '@codemirror/commands'
import { markdown, markdownLanguage } from '@codemirror/lang-markdown'
import { Compartment, EditorState, Prec, StateEffect, StateField, Text, Transaction, type Extension, type TransactionSpec } from '@codemirror/state'
import { drawSelection, EditorView, keymap, placeholder, tooltips } from '@codemirror/view'
import { landingField } from './landing'
import { insertLink, nestList, pasteUrlAsLink, repeatLastColor, setHeading, toggleWrap } from './commands'
import { blockCards, type BlockCardsOptions } from './blockCards'
import { toast } from '../../headless/toast'
import { codeBlock, pasteAsCodeBlock, type CodeBlockOptions } from './codeBlock'
import { codeTheme, findCodeLanguage } from './codeTheme'
import { notebookCompletions, type CompletionData } from './completions'
import { livePreview, toggleTaskAt, type LivePreviewOptions } from './livePreview'
import { smartTypography } from './smartTypography'

/**
 * Liga e desliga a edição do texto por fora. Existe para o "toque para escrever" do celular: com o editor sem edição,
 * rolar a nota nunca coloca o cursor nem abre o teclado. Um só `Compartment` serve a todos os estados (um por nota).
 */
export const editableSlot = new Compartment()

/** O que a tela acrescenta ao editor de cada nota: extensões e onde o cursor nasce (ex.: depois das Propriedades ocultas). */
export interface EditorSetup { extensions: Extension; start?: (state: EditorState) => number }

/** Edição feita por um painel da tela, não pela digitação no texto: não conta como atividade do cursor. */
export const PANEL_EDIT = 'input.properties'

/**
 * Quebra de linha do texto. Sem isto, abrir um arquivo do Windows (CRLF) e sair já o reescreveria inteiro. Num arquivo
 * misto vale LF, e cada CR fica guardado na própria linha.
 */
function lineEnding(doc: string): Extension {
  if (!doc.includes('\r')) return []
  if (/(^|[^\r])\n|\r(?!\n)/.test(doc)) return EditorState.lineSeparator.of('\n')
  return [
    EditorState.lineSeparator.of('\r\n'),
    // Colar e os comandos do editor inserem `\n`; sem a divisão, a quebra viraria um caractere no meio da linha.
    EditorState.transactionFilter.of((tr) => {
      const changes: { from: number; to: number; insert: Text }[] = []
      let split = false
      tr.changes.iterChanges((from, to, _a, _b, text) => {
        const lines = text.toJSON().flatMap((l) => l.split('\n'))
        if (lines.length !== text.lines) split = true
        changes.push({ from, to, insert: Text.of(lines) })
      })
      if (!split) return tr
      return { changes, selection: tr.selection, effects: tr.effects, scrollIntoView: tr.scrollIntoView, userEvent: tr.annotation(Transaction.userEvent) }
    }),
  ]
}

export interface EditorActivity { kind: 'edit' | 'move' | 'blur'; line: string }

export interface NoteStateConfig {
  preview: LivePreviewOptions
  data: CompletionData
  /** Texto da nota, com debounce (padrão 600 ms) e só se mudou. Recebe o texto do estado que gerou a edição. */
  onDoc: (text: string) => void
  /** Chamado em toda edição (barato): alimenta o "chrome que desaparece" enquanto se digita. */
  onType: () => void
  /**
   * O que o usuário está fazendo no texto, com a linha onde o cursor está: `edit` (digitou), `move` (só moveu o cursor)
   * ou `blur` (o editor perdeu o foco). A tela usa isso para saber quando o `# Título` "assentou".
   */
  onActivity?: (e: EditorActivity) => void
  /**
   * Arquivo colado ou arrastado para o texto. Devolve o caminho guardado (`anexos/foto.png`) e o editor insere
   * `![[anexos/foto.png]]`; `null` = não anexou (a tela já avisou o motivo e o texto não muda). Sem isto, colar/arrastar
   * arquivos não faz nada de especial.
   */
  onAttach?: (file: File) => Promise<string | null>
  /** Edita ESTA nota mesmo que o editor já mostre outra. Sem isto, a edição vai para o editor aberto. */
  apply?: (make: (state: EditorState) => TransactionSpec | null) => boolean
  /** Liga os cartões dos agentes (marcações, sessões…) como blocos arrastáveis. Sem isto o bloco aparece como Markdown. */
  cards?: BlockCardsOptions
  /** Bloco de código "tipo editor": o que a tela liga a ele (ex.: abrir em tela cheia). */
  code?: CodeBlockOptions
  setup?: EditorSetup
  debounceMs?: number
  /** Onde ancorar o menu de autocomplete. Precisa ficar FORA de qualquer ancestral com `transform` (o modo foco usa um). */
  tooltipParent?: HTMLElement
  /**
   * Seleção de texto "assentada", para o menu que aparece ao selecionar: `{from, to}` quando há texto selecionado, o
   * editor tem o foco e o mouse NÃO está arrastando (o menu não pula enquanto se seleciona); `null` = esconder.
   */
  onSelect?: (range: { from: number; to: number } | null, view: EditorView) => void
  /** Tipografia esperta ligada? (aspas curvas, —, …, →, ←). Lida a cada tecla. Ausente = ligada. */
  smartTypography?: () => boolean
  /** "Toque para escrever": o editor nasce sem edição (só leitura) e a tela liga a edição quando a pessoa toca. */
  tapToWrite?: boolean
}

/** Classe do menu de seleção: perder o foco para dentro dele não esconde o menu (ex.: abrir as cores pelo teclado). */
export const SELECTION_MENU_CLASS = 'ds-note-selmenu'

const formatKeymap = keymap.of([
  { key: 'Mod-b', run: (v) => toggleWrap(v, '**') },
  { key: 'Mod-i', run: (v) => toggleWrap(v, '_') },
  { key: 'Mod-e', run: (v) => toggleWrap(v, '`') },
  { key: 'Mod-Shift-h', run: (v) => toggleWrap(v, '==') },
  // Ctrl+K é a paleta de comandos do app; o link do editor fica em Ctrl+Shift+K.
  { key: 'Mod-Shift-k', run: (v) => insertLink(v) },
  // Repete a última cor usada (texto ou fundo). Ctrl+Shift+C seria o natural, mas o Chrome usa para o inspetor.
  { key: 'Mod-Shift-l', run: (v) => repeatLastColor(v) },
  { key: 'Mod-Alt-1', run: (v) => setHeading(v, 1) },
  { key: 'Mod-Alt-2', run: (v) => setHeading(v, 2) },
  { key: 'Mod-Alt-3', run: (v) => setHeading(v, 3) },
  { key: 'Mod-Enter', run: (v) => toggleTaskAt(v, v.state.selection.main.head) },
  { key: 'Tab', run: (v) => nestList(v, 1) },
  { key: 'Shift-Tab', run: (v) => nestList(v, -1) },
])

/** Arquivos de uma colagem ou de um arrastar. Todos seguem para a tela, que recusa com aviso o que não é imagem/PDF
 * (ignorar em silêncio deixaria o navegador abrir o arquivo no lugar da nota). */
function droppedFiles(list: FileList | null | undefined): File[] {
  return Array.from(list ?? [])
}

/** `![[caminho]]` em linha própria: se o ponto não está no começo de uma linha, abre uma; sempre fecha a linha. */
function embedSpec(state: EditorState, pos: number, path: string): TransactionSpec {
  const at = Math.max(0, Math.min(pos, state.doc.length))
  const line = state.doc.lineAt(at)
  const lead = at > line.from && line.text.slice(0, at - line.from).trim() ? '\n' : ''
  const text = `${lead}![[${path}]]\n`
  // O cursor só anda junto se ainda está ali: quem continuou escrevendo em outro ponto não é interrompido.
  const { main } = state.selection
  return { changes: { from: at, insert: text }, ...(main.empty && main.head === at ? { selection: { anchor: at + text.length } } : {}), userEvent: 'input.paste' }
}

/** Onde cada arquivo em envio vai entrar. A posição acompanha o que for digitado enquanto ele sobe. */
const setAttachPoint = StateEffect.define<{ key: object; pos: number | null }>()
const attachPoints = StateField.define<ReadonlyMap<object, number>>({
  create: () => new Map(),
  update(points, tr) {
    let next = points
    if (tr.docChanged && points.size) next = new Map([...points].map(([k, pos]) => [k, tr.changes.mapPos(pos, 1)]))
    for (const e of tr.effects) if (e.is(setAttachPoint)) {
      next = new Map(next)
      if (e.value.pos === null) (next as Map<object, number>).delete(e.value.key)
      else (next as Map<object, number>).set(e.value.key, e.value.pos)
    }
    return next
  },
})

export function createNoteState(doc: string, cfg: NoteStateConfig): EditorState {
  // Quando o envio termina, o editor pode já estar mostrando OUTRA nota: `apply` acha a de origem, na tela ou guardada.
  // Se o texto dela foi trocado pelo do servidor, o ponto marcado não existe mais e o arquivo entra no fim.
  const attach = async (view: EditorView, files: File[], pos: number) => {
    if (!cfg.onAttach) return
    const key = {}
    const apply = cfg.apply ?? ((make: (s: EditorState) => TransactionSpec | null) => { const spec = make(view.state); if (spec) view.dispatch(spec); return !!spec })
    view.dispatch({ effects: setAttachPoint.of({ key, pos }) })
    for (const file of files) {
      const path = await cfg.onAttach(file)
      if (path && !apply((state) => embedSpec(state, state.field(attachPoints, false)?.get(key) ?? state.doc.length, path))) {
        toast(`A nota foi fechada antes do envio terminar. Para usar o arquivo, escreva ![[${path}]].`, { tone: 'info' })
      }
    }
    apply(() => ({ effects: setAttachPoint.of({ key, pos: null }) }))
  }
  let timer: ReturnType<typeof setTimeout> | undefined
  let latest: EditorState | null = null
  // Menu de seleção: enquanto o botão do mouse está apertado (arrastando para selecionar), o menu fica escondido.
  let dragging = false
  const report = (view: EditorView) => {
    if (!cfg.onSelect) return
    const r = view.state.selection.main
    cfg.onSelect(!dragging && !r.empty && view.hasFocus ? { from: r.from, to: r.to } : null, view)
  }
  const flush = () => { timer = undefined; if (latest) cfg.onDoc(latest.sliceDoc()) }

  const extensions: Extension[] = [
    lineEnding(doc),
    history(),
    // O editor desenha o próprio cursor e a seleção (em vez dos do navegador): é o que deixa o cursor deslizar suave
    // entre as posições (CSS em note-editor.css). 1,1 s por piscada: um pouco mais calmo que o padrão do CodeMirror.
    drawSelection({ cursorBlinkRate: 1100 }),
    EditorView.lineWrapping,
    // Com "toque para escrever" o texto nasce só para ler; `setEditable` (index.tsx) liga a edição no toque.
    editableSlot.of(EditorView.editable.of(!cfg.tapToWrite)),
    // `codeLanguages`: cada bloco ```linguagem ganha a gramática certa, carregada só quando aparece (não pesa no início).
    markdown({ base: markdownLanguage, codeLanguages: (info) => findCodeLanguage(info) }),
    codeTheme,
    codeBlock(cfg.code),
    livePreview(cfg.preview),
    smartTypography(cfg.smartTypography ?? (() => true)),
    ...(cfg.cards ? [blockCards(cfg.cards)] : []),
    notebookCompletions(cfg.data),
    ...(cfg.tooltipParent ? [tooltips({ parent: cfg.tooltipParent, position: 'absolute' })] : []),
    placeholder('Comece a escrever…'),
    Prec.high(formatKeymap),
    keymap.of([...defaultKeymap, ...historyKeymap]),
    EditorView.contentAttributes.of({ 'aria-label': 'Texto da nota', spellcheck: 'true', lang: 'pt-BR', autocapitalize: 'sentences' }),
    attachPoints,
    landingField,
    cfg.setup?.extensions ?? [],
    EditorView.domEventHandlers({
      paste(event, view) {
        // Texto copiado junto (Word, planilha) manda: só vira anexo o que veio sem texto.
        const hasText = !!event.clipboardData?.getData('text/plain')
        const files = cfg.onAttach && !hasText ? droppedFiles(event.clipboardData?.files) : []
        if (!files.length) return false
        event.preventDefault()
        void attach(view, files, view.state.selection.main.head)
        return true
      },
      drop(event, view) {
        const files = cfg.onAttach ? droppedFiles(event.dataTransfer?.files) : []
        if (!files.length) return false
        event.preventDefault()
        const where = view.posAtCoords({ x: event.clientX, y: event.clientY }) ?? view.state.selection.main.head
        void attach(view, files, where)
        return true
      },
    }),
    EditorView.domEventHandlers({
      paste(event, view) {
        const text = event.clipboardData?.getData('text/plain') ?? ''
        // Código colado fora de um bloco vira bloco (com "Desfazer" no aviso); depois, URL colada vira link.
        if (pasteAsCodeBlock(view, text, (message, undo) => toast(message, { undo }))) { event.preventDefault(); return true }
        if (!pasteUrlAsLink(view, text)) return false
        event.preventDefault()
        return true
      },
    }),
    EditorView.domEventHandlers({
      blur(e, view) {
        cfg.onActivity?.({ kind: 'blur', line: view.state.doc.lineAt(view.state.selection.main.head).text })
        // O foco foi para o próprio menu de seleção (teclado nas cores): o menu fica.
        const to = e.relatedTarget instanceof Element ? e.relatedTarget : null
        if (!to?.closest(`.${SELECTION_MENU_CLASS}`)) cfg.onSelect?.(null, view)
        return false
      },
      mousedown(_e, view) {
        if (!cfg.onSelect) return false
        dragging = true
        cfg.onSelect(null, view)
        // Soltou o botão (mesmo fora do editor): a seleção terminou; o menu aparece depois do CodeMirror assentá-la.
        document.addEventListener('mouseup', () => { dragging = false; setTimeout(() => report(view), 0) }, { once: true })
        return false
      },
      keydown(e, view) {
        if (e.key === 'Escape') cfg.onSelect?.(null, view)
        return false
      },
    }),
    EditorView.updateListener.of((u) => {
      // Menu de seleção: só seleções feitas pela pessoa (teclado/mouse) o abrem — a nota nova que já nasce com o
      // título selecionado não. Edição e seleção vazia sempre passam (para esconder ou reposicionar).
      if (u.docChanged || (u.selectionSet && (u.state.selection.main.empty || u.transactions.some((t) => t.isUserEvent('select'))))) report(u.view)
      if (cfg.onActivity && (u.docChanged || u.selectionSet) && !u.transactions.some((t) => t.isUserEvent(PANEL_EDIT))) {
        cfg.onActivity({ kind: u.docChanged ? 'edit' : 'move', line: u.state.doc.lineAt(u.state.selection.main.head).text })
      }
      if (!u.docChanged) return
      cfg.onType()
      latest = u.state
      if (timer !== undefined) clearTimeout(timer)
      timer = setTimeout(flush, cfg.debounceMs ?? 600)
    }),
  ]
  const state = EditorState.create({ doc, extensions })
  const at = cfg.setup?.start?.(state) ?? 0
  return at ? state.update({ selection: { anchor: at } }).state : state
}
