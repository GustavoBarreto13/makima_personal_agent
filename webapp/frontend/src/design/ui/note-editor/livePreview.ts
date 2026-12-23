// Live preview do Caderno (CodeMirror 6): o documento continua sendo Markdown puro 1:1; esta extensão só PINTA por
// cima. Fora do cursor a sintaxe some (`**`, `#`, `[[ ]]`, `==`…) e volta quando o cursor encosta no trecho.
// Tudo sai de um StateField (e não de um ViewPlugin) porque blocos e trocas que atravessam quebra de linha, como a
// tabela renderizada, só podem vir do estado. Documentos de nota são pequenos: reconstruímos a cada mudança de
// texto/seleção. Estilos: classes `.nb-*` em design-page.css (só tokens --ds-*).

import { ensureSyntaxTree, syntaxTree } from '@codemirror/language'
import { EditorState, StateField, type Extension, type Range } from '@codemirror/state'
import { Decoration, EditorView, WidgetType, type DecorationSet } from '@codemirror/view'
import { codeFoldField, decorateFence } from './codeBlock'
import { decorateMath } from './mathDeco'
import { domIcon, type DomIconName } from './domIcon'
import { findColorSpans } from '../../core/noteColors'
import { TAG_RE, stripFrontmatter } from '../../core/notes'

/** Para onde aponta um `[[link]]`: o nome (ou caminho) escrito e, se houver, o `#título` da seção. */
export interface NoteTarget { target: string; heading: string }
/** O que o card de `![[nota]]` mostra. */
export interface EmbedInfo { title: string; preview: string }
/** Um anexo (imagem ou PDF) pronto para mostrar: endereço que o navegador abre sem cabeçalho de autenticação (blob URL). */
export interface AttachmentView { url: string; mime: string; name: string }

// Opções da pré-visualização ao vivo: como resolver links, abrir itens e mostrar anexos.
export interface LivePreviewOptions {
  /** Expõe a semântica visual de exemplos no Caderno. */
  highlightExamples?: boolean
  /** Composição de documento (Caderno): linha em branco vira respiro curto, lista com recuo pendurado e destaque com
      ícone e título na mesma linha. Só muda a aparência; o arquivo continua igual. */
  documentLayout?: boolean
  /** A nota existe? (link para nota inexistente aparece tracejado). */
  resolveNote: (t: NoteTarget) => boolean
  onOpenNote: (t: NoteTarget) => void
  onTag: (tag: string) => void
  onOpenLink: (href: string) => void
  /** Ctrl+clique no chip `@Pessoa` (abre o perfil dela na Komi). */
  onOpenPerson?: (id: string) => void
  /** Ctrl+clique no chip de item de outro agente. */
  onOpenRef?: (agent: string, type: string, id: string) => void
  /** Título e prévia da nota citada com `![[nota]]`; `null` = nota inexistente. Pode ser assíncrono. */
  embedInfo?: (target: string) => EmbedInfo | null | Promise<EmbedInfo | null>
  /** O arquivo de `![[anexos/foto.png]]` (imagem ou PDF). `null` = não existe ou não abriu. Sem isto o embed mostra só o nome. */
  attachment?: (path: string) => Promise<AttachmentView | null>
}

// Resultado da construção: decorações visíveis e as que ocultam texto (atômicas, o cursor pula).
interface Built { deco: DecorationSet; atomic: DecorationSet }

// Nomes amigáveis dos agentes exibidos nos chips de referência.
const AGENT_LABEL: Record<string, string> = { kaguya: 'Kaguya', akane: 'Akane', frieren: 'Frieren', marin: 'Marin', mai: 'Mai', yato: 'Yato', kurisu: 'Kurisu' }
// Rótulos legíveis dos tipos de entidade exibidos nos chips de referência.
const TYPE_LABEL: Record<string, string> = { task: 'Tarefa', movie: 'Filme', book: 'Livro', anime: 'Anime', series: 'Série', trip: 'Viagem', note: 'Nota' }
// Rótulos traduzidos para blocos de destaque (callouts) em Markdown.
const CALLOUT_LABEL: Record<string, string> = { note: 'Nota', tip: 'Dica', info: 'Info', warning: 'Atenção', danger: 'Perigo', important: 'Importante', quote: 'Citação' }
// Identifica URLs internas de tokens de agentes para não tratá-las como links comuns.
const TOKEN_URL = /^(komi|kaguya|akane|frieren|marin|mai|yato|kurisu):/
// Extensões reconhecidas como imagem em embeds `![[...]]`.
const IMAGE_EXT = /\.(png|jpe?g|gif|webp|svg|avif)$/i
// Prefixo que identifica caminhos de anexos armazenados no cofre.
const ATTACHMENT = /^anexos\//i

/** Um único passe por linha: embed, wikilink, pessoa, referência de agente, marca-texto e #tag. */
const TOKEN_RE = new RegExp([
  String.raw`(?<embed>!\[\[(?<embedTarget>[^\]\n|]+)(?:\|[^\]\n]*)?\]\])`,
  String.raw`(?<wiki>\[\[(?<wikiTarget>[^\]\n|#]*)(?:#(?<wikiHead>[^\]\n|]*))?(?:\|(?<wikiAlias>[^\]\n]*))?\]\])`,
  String.raw`(?<person>@\[(?<personName>[^\]\n]+)\]\(komi:(?<personId>\d+)\))`,
  String.raw`(?<ref>\[(?<refLabel>[^\]\n]+)\]\((?<refAgent>kaguya|akane|frieren|marin|mai|yato|kurisu):(?<refType>[a-z_]+):(?<refId>[\w-]+)\))`,
  String.raw`(?<hl>==(?=\S)(?<hlText>[^=\n]*[^=\s])==)`,
  `(?<tag>${TAG_RE.source})`,
].join('|'), 'gu')

// ── widgets ────────────────────────────────────────────────────────────────────────────────────────────────────

// Namespace XML usado para criar elementos SVG do checkbox.
const svgNs = 'http://www.w3.org/2000/svg'

// Widget de checkbox interativo que substitui `[ ]`/`[x]` em listas de tarefas.
class CheckboxWidget extends WidgetType {
  constructor(readonly checked: boolean) { super() }
  eq(other: CheckboxWidget) { return other.checked === this.checked }
  private paint(dom: HTMLElement) {
    dom.classList.toggle('is-on', this.checked)
    dom.setAttribute('aria-checked', String(this.checked))
  }
  toDOM(view: EditorView) {
    const box = document.createElement('span')
    box.className = 'nb-check'
    box.setAttribute('role', 'checkbox')
    // Em texto só de leitura a caixa só mostra o estado: avisa isso e não tenta marcar.
    const locked = view.state.readOnly
    box.setAttribute('aria-label', locked ? 'Item de tarefa' : 'Concluir item')
    if (locked) {
      box.setAttribute('aria-disabled', 'true')
      box.title = 'Só leitura'
    }
    const svg = document.createElementNS(svgNs, 'svg')
    svg.setAttribute('viewBox', '0 0 16 16')
    svg.setAttribute('aria-hidden', 'true')
    const path = document.createElementNS(svgNs, 'path')
    path.setAttribute('d', 'M3.5 8.4l3 3 6-6.8')
    path.setAttribute('pathLength', '1')
    svg.append(path)
    box.append(svg)
    this.paint(box)
    box.addEventListener('mousedown', (e) => { e.preventDefault(); if (!locked) toggleTaskAt(view, view.posAtDOM(box)) })
    return box
  }
  // Mesmo widget, outro estado: muda só as classes, para a transição CSS (mola + traço) rodar de verdade.
  updateDOM(dom: HTMLElement) { this.paint(dom); return true }
  ignoreEvent() { return true }
}

/** Alterna `[ ]` ⇄ `[x]` na linha da posição dada. Usada pelo clique no checkbox e por Ctrl+Enter. */
export function toggleTaskAt(view: EditorView, pos: number): boolean {
  const line = view.state.doc.lineAt(pos)
  const m = /^(\s*(?:[-*+]|\d+[.)])\s+)\[( |x|X)\]/.exec(line.text)
  if (!m) return false
  const at = line.from + m[1].length + 1
  view.dispatch({ changes: { from: at, to: at + 1, insert: m[2] === ' ' ? 'x' : ' ' } })
  return true
}

// Widget simples que renderiza um span de texto com classe CSS específica.
class TextWidget extends WidgetType {
  constructor(readonly cls: string, readonly text: string, readonly icon?: DomIconName, readonly label = '') { super() }
  eq(other: TextWidget) { return other.cls === this.cls && other.text === this.text && other.icon === this.icon && other.label === this.label }
  toDOM() {
    const span = document.createElement('span')
    span.className = this.cls
    if (this.icon) span.append(domIcon(this.icon, 16))
    span.append(this.text)
    // Sem texto visível, o nome do tipo vai para o leitor de tela e para a dica do mouse.
    if (this.label && !this.text) { span.setAttribute('role', 'img'); span.setAttribute('aria-label', this.label); span.title = this.label }
    return span
  }
  ignoreEvent() { return false }
}

// Widget que renderiza chips de menção de pessoa ou referência a outro agente.
class ChipWidget extends WidgetType {
  constructor(readonly kind: 'person' | 'ref', readonly label: string, readonly agent = '', readonly type = '', readonly id = '') { super() }
  eq(o: ChipWidget) { return o.kind === this.kind && o.label === this.label && o.agent === this.agent && o.type === this.type && o.id === this.id }
  toDOM() {
    const chip = document.createElement('span')
    chip.className = `nb-chip nb-chip-${this.kind}`
    if (this.kind === 'person') {
      chip.textContent = `@${this.label}`
      chip.dataset.personId = this.id
      chip.title = 'Ctrl+clique para abrir a pessoa'
    } else {
      chip.dataset.ref = `${this.agent}:${this.type}:${this.id}`
      const tag = document.createElement('span')
      tag.className = 'nb-chip-agent'
      tag.textContent = TYPE_LABEL[this.type] ?? AGENT_LABEL[this.agent] ?? this.agent
      const text = document.createElement('span')
      text.textContent = this.label
      chip.append(tag, text)
      chip.title = `${AGENT_LABEL[this.agent] ?? this.agent}: ${this.label} · Ctrl+clique para abrir`
    }
    return chip
  }
  ignoreEvent() { return false }
}

// Widget que renderiza embeds de notas, imagens ou anexos PDF (`![[...]]`).
class EmbedWidget extends WidgetType {
  constructor(
    readonly target: string,
    readonly info?: LivePreviewOptions['embedInfo'],
    readonly attachment?: LivePreviewOptions['attachment'],
  ) { super() }
  eq(o: EmbedWidget) { return o.target === this.target }
  toDOM() {
    if (this.attachment && ATTACHMENT.test(this.target)) return this.file(this.attachment)
    const isImage = IMAGE_EXT.test(this.target)
    if (!isImage && this.info) return this.card(this.info)
    const fig = document.createElement('span')
    fig.className = `nb-embed${isImage ? ' is-image' : ''}`
    const art = document.createElement('span')
    art.className = 'nb-embed-art'
    art.setAttribute('aria-hidden', 'true')
    const cap = document.createElement('span')
    cap.className = 'nb-embed-cap'
    cap.textContent = isImage ? `${this.target} · imagem de exemplo` : this.target
    fig.append(art, cap)
    return fig
  }
  /** Anexo de verdade: imagem na largura da página, ou cartão com "Abrir" para PDF. O arquivo chega depois (blob autenticado). */
  private file(open: NonNullable<LivePreviewOptions['attachment']>) {
    const isPdf = /\.pdf$/i.test(this.target)
    const fig = document.createElement('span')
    fig.className = `nb-embed nb-embed-file${isPdf ? ' is-pdf' : ' is-image'}`
    fig.dataset.attachment = this.target
    const art = document.createElement('span')
    art.className = 'nb-embed-art'
    art.setAttribute('aria-hidden', 'true')
    const cap = document.createElement('span')
    cap.className = 'nb-embed-cap'
    cap.textContent = `${this.target} · carregando…`
    fig.append(art, cap)
    // Marca o anexo como ausente e mostra o motivo.
    const missing = (text: string) => { fig.classList.add('is-missing'); cap.textContent = text }
    open(this.target).then((a) => {
      if (!a) { missing(`${this.target} · anexo não encontrado`); return }
      if (isPdf || a.mime === 'application/pdf') {
        fig.classList.add('is-pdf')
        cap.textContent = ''
        const link = document.createElement('a')
        link.className = 'nb-embed-open'
        link.href = a.url
        link.target = '_blank'
        link.rel = 'noopener noreferrer'
        link.textContent = `Abrir ${a.name}`
        cap.append(link)
        return
      }
      const img = document.createElement('img')
      img.className = 'nb-embed-img'
      img.alt = a.name
      img.decoding = 'async'
      img.onload = () => { art.remove(); cap.textContent = a.name }
      img.onerror = () => missing(`${this.target} · não foi possível mostrar a imagem`)
      img.src = a.url
      fig.prepend(img)
    }).catch(() => missing(`${this.target} · não foi possível abrir`))
    return fig
  }
  /** Card da nota citada: título e prévia chegam depois (a tela pode buscar no servidor). Ctrl+clique abre a nota. */
  private card(info: NonNullable<LivePreviewOptions['embedInfo']>) {
    const card = document.createElement('span')
    card.className = 'nb-embed nb-embed-card'
    card.dataset.note = this.target
    const title = document.createElement('span')
    title.className = 'nb-embed-title'
    title.textContent = this.target
    const body = document.createElement('span')
    body.className = 'nb-embed-body'
    body.textContent = 'Carregando…'
    card.append(title, body)
    Promise.resolve(info(this.target)).then((r) => {
      if (!r) { card.classList.add('is-missing'); body.textContent = 'Nota não encontrada'; return }
      title.textContent = r.title
      body.textContent = r.preview || 'Nota vazia'
    }).catch(() => { card.classList.add('is-missing'); body.textContent = 'Não foi possível carregar' })
    return card
  }
  ignoreEvent() { return false }
}

// Widget que substitui linhas horizontais Markdown por um separador visual.
class RuleWidget extends WidgetType {
  eq() { return true }
  toDOM() { const s = document.createElement('span'); s.className = 'nb-hr'; return s }
  ignoreEvent() { return false }
}

/** Classes que pintam um trecho colorido (cor do texto ou do fundo) com os tokens do DS — nunca com o hex do arquivo. */
export function colorClass(kind: 'text' | 'bg', color: string): string {
  return kind === 'text' ? `nb-ink nb-ink-${color}` : `nb-bgc nb-bgc-${color}`
}

// Inline mínimo dentro da célula da tabela: **negrito**, _itálico_, `código`, ==marca-texto== e as cores
// (<span style="color:#…">/<mark style="background:#…">). Só nós de texto: sem innerHTML.
// Desenha formatação em linha (negrito, itálico, código, destaque, cor) dentro de um elemento.
function inlineInto(parent: HTMLElement, text: string) {
  for (const part of text.split(/(\*\*[^*]+\*\*|_[^_]+_|`[^`]+`|==[^=]+==|<(?:span|mark) style="[^"\n]*">[^<\n]*<\/(?:span|mark)>)/g)) {
    if (!part) continue
    // Cria um elemento com texto seguro (textContent, nunca HTML) e o adiciona.
    const wrap = (tag: string, cls: string, inner: string) => { const el = document.createElement(tag); if (cls) el.className = cls; el.textContent = inner; parent.append(el) }
    const color = part.startsWith('<') ? findColorSpans(part)[0] : undefined
    if (color) {
      // cor da paleta: pinta com o token; hex desconhecido: mostra só o texto de dentro, sem cor
      wrap('span', color.color ? colorClass(color.kind, color.color) : '', part.slice(color.innerFrom, color.innerTo))
      continue
    }
    if (/^\*\*.+\*\*$/.test(part)) wrap('strong', '', part.slice(2, -2))
    else if (/^_.+_$/.test(part)) wrap('em', '', part.slice(1, -1))
    else if (/^`.+`$/.test(part)) wrap('code', 'nb-code', part.slice(1, -1))
    else if (/^==.+==$/.test(part)) wrap('mark', 'nb-hl', part.slice(2, -2))
    else parent.append(document.createTextNode(part))
  }
}

// Quebra uma linha de tabela Markdown em células (respeita `\|` como barra literal).
function splitRow(row: string): string[] {
  const cells = row.trim().replace(/^\|/, '').replace(/\|$/, '').split(/(?<!\\)\|/)
  return cells.map((c) => c.trim().replace(/\\\|/g, '|'))
}

// Widget que renderiza tabelas Markdown como HTML interativo fora do cursor.
class TableWidget extends WidgetType {
  constructor(readonly src: string) { super() }
  eq(o: TableWidget) { return o.src === this.src }
  toDOM(view: EditorView) {
    const lines = this.src.split('\n')
    const head = splitRow(lines[0] ?? '')
    const align = splitRow(lines[1] ?? '').map((c) => (/^:-+:$/.test(c) ? 'center' : /-+:$/.test(c) ? 'right' : 'left'))
    const wrap = document.createElement('div')
    wrap.className = 'nb-table-wrap'
    const table = document.createElement('table')
    table.className = 'nb-table'
    const thead = table.createTHead().insertRow()
    head.forEach((h, i) => { const th = document.createElement('th'); th.style.textAlign = align[i] ?? 'left'; inlineInto(th, h); thead.append(th) })
    const body = table.createTBody()
    for (const line of lines.slice(2)) {
      const tr = body.insertRow()
      splitRow(line).forEach((c, i) => { const td = tr.insertCell(); td.style.textAlign = align[i] ?? 'left'; inlineInto(td, c) })
    }
    wrap.append(table)
    // Clique na tabela renderizada = entrar nela para editar o Markdown cru.
    wrap.addEventListener('mousedown', (e) => { e.preventDefault(); view.dispatch({ selection: { anchor: view.posAtDOM(wrap) }, scrollIntoView: true }); view.focus() })
    return wrap
  }
  ignoreEvent() { return true }
}

// ── construção das decorações ──────────────────────────────────────────────────────────────────────────────────

// Decoração que esconde um trecho (marcadores de Markdown fora da linha ativa).
const HIDE = Decoration.replace({})
// Marcas internas de identificação (<!--x:id-->) que não devem aparecer.
const ID_MARK_RE = /[ \t]*<!--[a-z]:[\w-]+-->/g
// Atalhos para criar decorações de trecho e de linha.
const mark = (cls: string, attributes?: Record<string, string>) => Decoration.mark({ class: cls, attributes })
// Cria uma decoração de linha com a classe CSS informada.
const lineDeco = (cls: string) => Decoration.line({ class: cls })
// Linha em branco, também a de dentro de uma citação (`>`).
const BLANK_RE = /^[\s>]*$/
// Ícone de cada tipo de destaque (o rótulo escrito continua lá: a cor e o desenho nunca são o único sinal).
const CALLOUT_ICON: Record<string, DomIconName> = { example: 'chat', tip: 'tip', warning: 'warning', danger: 'warning', important: 'warning', quote: 'quote' }

/** Acha as linhas em branco que só separam blocos. Em cada sequência de vazias, uma encolhe para o respiro do parágrafo;
    as outras ficam inteiras. A linha do cursor é poupada quando há outra vazia, e a última linha do texto também: é
    onde se escreve, e ela não pode mudar de altura na primeira letra. */
function gapLines(state: EditorState, inCode: (pos: number) => boolean): number[] {
  const doc = state.doc
  const caret = doc.lineAt(state.selection.main.head).number
  const gaps: number[] = []
  let first = 0
  let n = 0
  for (const text of doc.iterLines()) {
    n += 1
    const blank = BLANK_RE.test(text)
    if (blank && !first) first = n
    const last = blank ? n : n - 1
    if (first && (!blank || n === doc.lines)) {
      const pick = first === caret && last > first ? last : first
      if (first > 1 && !(pick === doc.lines && first === last) && !inCode(doc.line(pick).from)) gaps.push(pick)
      first = 0
    }
  }
  return gaps
}

// Percorre a árvore sintática e monta as decorações: o que o cursor toca fica cru; o resto, renderizado.
function build(state: EditorState, opts: LivePreviewOptions): Built {
  const doc = state.doc
  const tree = ensureSyntaxTree(state, doc.length, 120) ?? syntaxTree(state)
  const sel = state.selection.ranges
  // A seleção toca neste intervalo?
  const touches = (from: number, to: number) => sel.some((r) => r.from <= to && r.to >= from)
  // A linha deste ponto contém o cursor/seleção?
  const activeLine = (pos: number) => { const l = doc.lineAt(pos); return touches(l.from, l.to) }

  const deco: Range<Decoration>[] = []
  const hidden: Range<Decoration>[] = []
  // Esconde um trecho (e o registra como atômico).
  const hide = (from: number, to: number) => {
    if (to <= from) return
    const r = HIDE.range(from, to)
    deco.push(r)
    hidden.push(r)
  }
  // Mostra o marcador de sintaxe esmaecido.
  const syntax = (from: number, to: number) => { if (to > from) deco.push(mark('nb-syntax').range(from, to)) }
  // Aplica uma classe a cada linha do intervalo (com classe extra opcional).
  const lines = (from: number, to: number, cls: string, fn?: (n: number) => string | null) => {
    for (let n = doc.lineAt(from).number; n <= doc.lineAt(to).number; n++) {
      const extra = fn?.(n)
      deco.push(lineDeco(extra ? `${cls} ${extra}` : cls).range(doc.line(n).from))
    }
  }
  // Este ponto está dentro de código? (dentro dele nada é interpretado)
  const inCode = (pos: number) => {
    for (let n: ReturnType<typeof tree.resolveInner> | null = tree.resolveInner(pos, 1); n; n = n.parent) {
      if (n.name === 'InlineCode' || n.name === 'FencedCode' || n.name === 'CodeBlock') return true
    }
    return false
  }
  const renderedTables: Array<[number, number]> = []

  tree.iterate({
    enter(node) {
      const { name, from, to } = node
      const h = /^ATXHeading(\d)$/.exec(name)
      if (h) {
        const lvl = Number(h[1])
        lines(from, from, `nb-h nb-h${Math.min(lvl, 4)}`)
        const hm = node.node.getChild('HeaderMark')
        if (hm) {
          const line = doc.lineAt(from)
          if (touches(line.from, line.to)) syntax(hm.from, Math.min(line.to, hm.to + 1)) // com o espaço, como no trecho que some
          else hide(hm.from, Math.min(hm.to + 1, line.to))
        }
        return
      }
      if (name === 'StrongEmphasis' || name === 'Emphasis' || name === 'Strikethrough') {
        const marks = node.node.getChildren(name === 'Strikethrough' ? 'StrikethroughMark' : 'EmphasisMark')
        if (marks.length < 2) return
        const open = marks[0]
        const close = marks[marks.length - 1]
        deco.push(mark(name === 'StrongEmphasis' ? 'nb-strong' : name === 'Emphasis' ? 'nb-em' : 'nb-del').range(open.to, close.from))
        if (touches(from, to)) { syntax(open.from, open.to); syntax(close.from, close.to) } else { hide(open.from, open.to); hide(close.from, close.to) }
        return
      }
      if (name === 'InlineCode') {
        const marks = node.node.getChildren('CodeMark')
        if (marks.length < 2) return
        const open = marks[0]
        const close = marks[marks.length - 1]
        deco.push(mark('nb-code').range(open.to, close.from))
        if (touches(from, to)) { syntax(open.from, open.to); syntax(close.from, close.to) } else { hide(open.from, open.to); hide(close.from, close.to) }
        return
      }
      if (name === 'Link') {
        const url = node.node.getChild('URL')
        const href = url ? state.sliceDoc(url.from, url.to) : ''
        if (TOKEN_URL.test(href)) return false // chips: tratados no passe de tokens
        const marks = node.node.getChildren('LinkMark')
        if (marks.length < 2) return
        // Link sem texto (`[](endereço)`, `[ ](endereço)`, `[[]]`, `[[|]]`): fica cru. O CodeMirror não aceita marca vazia, e escondê-lo o faria sumir.
        if (/^\[?[\s|]*\]?$/.test(state.sliceDoc(marks[0].to, marks[1].from))) return false
        deco.push(mark('nb-link', { 'data-href': href, title: 'Ctrl+clique para abrir' }).range(marks[0].to, marks[1].from))
        if (touches(from, to)) { for (const m of marks) syntax(m.from, m.to); if (url) syntax(url.from, url.to) } else { hide(marks[0].from, marks[0].to); hide(marks[1].from, to) }
        return false
      }
      if (name === 'Blockquote') {
        const first = doc.lineAt(from).text
        const callout = /^\s*>\s*\[!([A-Za-z]+)\]/.exec(first)
        const type = callout ? callout[1].toLowerCase() : ''
        const example = opts.highlightExamples && type === 'example'
        const start = doc.lineAt(from).number
        lines(from, to, 'nb-quote', (n) => (callout ? `nb-callout nb-callout-${CALLOUT_LABEL[type] ? type : 'note'}${example ? ' nb-callout-example' : ''}${n === start ? ' nb-callout-head' : ''}` : null))
        if (callout) {
          const head = doc.lineAt(from)
          const open = head.text.indexOf('[!')
          if (!touches(head.from, head.to) && open >= 0) {
            const close = head.text.indexOf(']', open) + 1
            const label = example ? 'Exemplo' : CALLOUT_LABEL[type] ?? `${type.charAt(0).toUpperCase()}${type.slice(1)}`
            // No Caderno, o exemplo com título próprio mostra só o ícone; o nome do tipo segue para o leitor de tela.
            const titled = !!opts.documentLayout && example && head.text.slice(close).trim() !== ''
            const icon = opts.documentLayout ? CALLOUT_ICON[type] ?? 'info' : example ? 'chat' : undefined
            const r = Decoration.replace({ widget: new TextWidget('nb-callout-label', titled ? '' : label, icon, label) }).range(head.from + open, head.from + close)
            deco.push(r)
            hidden.push(r)
            if (opts.documentLayout && head.from + close < head.to) deco.push(mark('nb-callout-title').range(head.from + close, head.to))
          }
        }
        return
      }
      if (name === 'QuoteMark') {
        const line = doc.lineAt(from)
        if (touches(line.from, line.to)) syntax(from, to)
        else hide(from, Math.min(to + 1, line.to))
        return
      }
      if (name === 'FencedCode') {
        // Cabeçalho, números de linha, destaque e recolhimento do bloco: tudo em codeBlock.ts.
        decorateFence(state, from, to, touches, { deco, hidden })
        return
      }
      if (name === 'ListMark') {
        const item = node.node.parent
        const kind = item?.parent?.name
        const task = item?.getChild('Task')
        const line = doc.lineAt(from)
        // Recuo pendurado: a segunda linha de um item começa embaixo do texto, não do marcador.
        const lead = from - line.from
        const hang = !!opts.documentLayout && line.text.slice(0, lead).trim() === ''
        // Com o recuo pendurado, o espaço depois do marcador faz parte da caixa dele.
        const end = hang ? Math.min(to + 1, line.to) : to
        if (hang) {
          let level = 0
          for (let p = item?.parent ?? null; p; p = p.parent) if (p.name === 'BulletList' || p.name === 'OrderedList') level += 1
          deco.push(Decoration.line({ class: 'nb-li', attributes: { style: `--nb-level:${level}` } }).range(line.from))
          if (lead > 0) deco.push(mark('nb-lead').range(line.from, from))
        }
        if (task) {
          const tm = task.getChild('TaskMarker')
          if (tm) {
            const checked = /[xX]/.test(state.sliceDoc(tm.from, tm.to))
            deco.push(lineDeco('nb-task').range(line.from))
            const r = Decoration.replace({ widget: new CheckboxWidget(checked) }).range(from, tm.to)
            deco.push(r)
            hidden.push(r)
            if (checked) deco.push(mark('nb-done').range(tm.to, line.to))
          }
          return
        }
        if (kind === 'BulletList' && !activeLine(from)) {
          const r = Decoration.replace({ widget: new TextWidget('nb-bullet', '•') }).range(from, end)
          deco.push(r)
          hidden.push(r)
        } else deco.push(mark('nb-lmark').range(from, end))
        return
      }
      if (name === 'HorizontalRule') {
        // O `---` que abre as propriedades não é uma régua.
        if (from === 0 && stripFrontmatter(doc.toString()).length < doc.length) return
        if (!touches(from, to)) { const r = Decoration.replace({ widget: new RuleWidget() }).range(from, to); deco.push(r); hidden.push(r) }
        return
      }
      if (name === 'Table') {
        const start = doc.lineAt(from).from
        const end = doc.lineAt(to).to
        if (touches(start, end)) {
          lines(start, end, 'nb-table-raw')
        } else {
          renderedTables.push([start, end])
          const r = Decoration.replace({ widget: new TableWidget(state.sliceDoc(start, end)), block: true }).range(start, end)
          deco.push(r)
          hidden.push(r)
        }
        return false
      }
    },
  })

  // Fórmulas ($$…$$ e $…$): fora de código e de tabela renderizada.
  decorateMath(state, touches, (pos) => inCode(pos) || renderedTables.some(([a, b]) => pos >= a && pos <= b), { deco, hidden })

  // Passe das cores (estilo Notion): <span style="color:#…">texto</span> e <mark style="background:#…">texto</mark>.
  // O texto de dentro ganha a cor da paleta (tokens do DS, claro/escuro); as etiquetas somem. Como são longas, elas
  // só aparecem (em cor de sintaxe) quando a seleção pega a própria etiqueta, não quando o cursor está no texto.
  // Hex fora da paleta: nada é pintado nem escondido (fica o HTML cru, para a pessoa ver o que está no arquivo).
  const colorTags: Array<[number, number]> = []
  for (let n = 1; n <= doc.lines; n++) {
    const line = doc.line(n)
    if (!line.text.includes('<')) continue
    for (const s of findColorSpans(line.text)) {
      const from = line.from + s.from
      const innerFrom = line.from + s.innerFrom
      const innerTo = line.from + s.innerTo
      const to = line.from + s.to
      if (inCode(from) || renderedTables.some(([a, b]) => from >= a && to <= b)) continue
      // As etiquetas guardam um "#hex" que não pode virar #tag no passe seguinte.
      colorTags.push([from, innerFrom], [innerTo, to])
      if (!s.color) continue
      if (innerTo > innerFrom) deco.push(mark(colorClass(s.kind, s.color)).range(innerFrom, innerTo))
      const onTag = sel.some((r) => (r.from < innerFrom && r.to > from) || (r.from < to && r.to > innerTo))
      if (onTag) { syntax(from, innerFrom); syntax(innerTo, to) } else { hide(from, innerFrom); hide(innerTo, to) }
    }
  }

  // Passe de tokens (fora de código, de tabela renderizada e das etiquetas de cor).
  for (let n = 1; n <= doc.lines; n++) {
    const line = doc.line(n)
    if (!/[#=\[@]/.test(line.text)) continue
    for (const m of line.text.matchAll(TOKEN_RE)) {
      const g = m.groups!
      const from = line.from + (m.index ?? 0)
      const to = from + m[0].length
      if (inCode(from) || renderedTables.some(([a, b]) => from >= a && to <= b)) continue
      if (colorTags.some(([a, b]) => from >= a && from < b)) continue
      const active = touches(from, to)
      if (g.embed) {
        if (active) { deco.push(mark('nb-syntax nb-embed-raw').range(from, to)) } else { const r = Decoration.replace({ widget: new EmbedWidget(g.embedTarget.trim(), opts.embedInfo, opts.attachment) }).range(from, to); deco.push(r); hidden.push(r) }
      } else if (g.wiki) {
        const target = g.wikiTarget.trim()
        const heading = (g.wikiHead ?? '').trim()
        const cls = `nb-wiki${target && !opts.resolveNote({ target, heading }) ? ' is-missing' : ''}`
        const attrs = { 'data-note': target, 'data-heading': heading, title: 'Ctrl+clique para abrir' }
        if (active) deco.push(mark(`${cls} nb-wiki-raw`, attrs).range(from, to))
        else {
          // Mostra o apelido; se ele está vazio (`[[Nota|]]`), mostra o nome da nota.
          const alias = g.wikiAlias?.trim() ? g.wikiAlias : undefined
          const shownFrom = alias === undefined ? from + 2 : to - 2 - alias.length
          const shownTo = alias === undefined && g.wikiAlias !== undefined ? to - 3 - g.wikiAlias.length : to - 2
          // Sem nada para mostrar (`[[]]`, `[[ ]]`), fica o texto cru: a marca vazia derrubaria a tela, e só um espaço faria o link sumir.
          if (state.sliceDoc(shownFrom, Math.max(shownFrom, shownTo)).trim()) {
            hide(from, shownFrom)
            deco.push(mark(cls, attrs).range(shownFrom, shownTo))
            hide(shownTo, to)
          }
        }
      } else if (g.person) {
        if (active) deco.push(mark('nb-syntax nb-token-raw').range(from, to))
        else { const r = Decoration.replace({ widget: new ChipWidget('person', g.personName, '', '', g.personId) }).range(from, to); deco.push(r); hidden.push(r) }
      } else if (g.ref) {
        if (active) deco.push(mark('nb-syntax nb-token-raw').range(from, to))
        else { const r = Decoration.replace({ widget: new ChipWidget('ref', g.refLabel, g.refAgent, g.refType, g.refId) }).range(from, to); deco.push(r); hidden.push(r) }
      } else if (g.hl) {
        deco.push(mark('nb-hl').range(from + 2, to - 2))
        if (active) { syntax(from, from + 2); syntax(to - 2, to) } else { hide(from, from + 2); hide(to - 2, to) }
      } else if (g.tag) {
        deco.push(mark('nb-tag', { 'data-tag': g.tag.slice(1).toLowerCase() }).range(from, to))
      }
    }
  }

  // Marcadores de id que os agentes põem na linha (`<!--q:ID-->`): invisíveis, salvo na linha onde está o cursor.
  for (let n = 1; n <= doc.lines; n++) {
    const line = doc.line(n)
    if (!line.text.includes('<!--')) continue
    for (const m of line.text.matchAll(ID_MARK_RE)) {
      const from = line.from + (m.index ?? 0)
      const to = from + m[0].length
      if (inCode(from) || renderedTables.some(([a, b]) => from >= a && to <= b)) continue
      if (activeLine(from)) syntax(from, to)
      else hide(from, to)
    }
  }

  if (opts.documentLayout) for (const n of gapLines(state, inCode)) deco.push(lineDeco('nb-gap').range(doc.line(n).from))

  return { deco: Decoration.set(deco, true), atomic: Decoration.set(hidden, true) }
}

/** Extensão do CodeMirror: renderiza o Markdown ao vivo, mostrando o texto cru só onde o cursor está. */
export function livePreview(opts: LivePreviewOptions): Extension {
  const field = StateField.define<Built>({
    create: (state) => build(state, opts),
    update(value, tr) {
      if (tr.docChanged || tr.selection || syntaxTree(tr.state) !== syntaxTree(tr.startState) || tr.state.field(codeFoldField, false) !== tr.startState.field(codeFoldField, false)) return build(tr.state, opts)
      return value
    },
    provide: (f) => [
      EditorView.decorations.from(f, (v) => v.deco),
      EditorView.atomicRanges.of((view) => view.state.field(f).atomic),
    ],
  })

  const clicks = EditorView.domEventHandlers({
    mousedown(event) {
      const el = event.target instanceof HTMLElement ? event.target : null
      if (!el) return false
      const tag = el.closest<HTMLElement>('[data-tag]')
      if (tag && !event.ctrlKey && !event.metaKey) { event.preventDefault(); opts.onTag(tag.dataset.tag ?? ''); return true }
      if (!(event.ctrlKey || event.metaKey)) return false
      const note = el.closest<HTMLElement>('[data-note]')
      if (note) { event.preventDefault(); opts.onOpenNote({ target: note.dataset.note ?? '', heading: note.dataset.heading ?? '' }); return true }
      const person = el.closest<HTMLElement>('[data-person-id]')
      if (person && opts.onOpenPerson) { event.preventDefault(); opts.onOpenPerson(person.dataset.personId ?? ''); return true }
      const ref = el.closest<HTMLElement>('[data-ref]')
      if (ref && opts.onOpenRef) {
        const [agent = '', type = '', ...id] = (ref.dataset.ref ?? '').split(':')
        event.preventDefault(); opts.onOpenRef(agent, type, id.join(':')); return true
      }
      const link = el.closest<HTMLElement>('[data-href]')
      if (link) { event.preventDefault(); opts.onOpenLink(link.dataset.href ?? ''); return true }
      return false
    },
  })

  return [field, clicks]
}
