// Bloco de código "tipo editor" do Caderno. Continua sendo o MESMO CodeMirror da nota (nada de editor aninhado): tudo o
// que está aqui só vale DENTRO de um `FencedCode` (```…```), então desfazer, busca e sincronia seguem normais.
//
// O que o bloco ganha:
//  • cabeçalho no lugar da linha de abertura (linguagem, título, copiar, recolher, tela cheia);
//  • número de linha, linhas destacadas `{2,4-6}` e fundo próprio;
//  • recolher/expandir (começa recolhido com `fold` na info-string);
//  • Tab, Enter, Shift-Tab e Ctrl+/ com comportamento de editor de código — e só dentro do bloco.

import { indentLess, indentMore, insertNewlineAndIndent, insertTab, toggleComment } from '@codemirror/commands'
import { ensureSyntaxTree, indentUnit, syntaxTree } from '@codemirror/language'
import { EditorSelection, EditorState, Facet, Prec, StateEffect, StateField, type Range, type TransactionSpec } from '@codemirror/state'
import { Decoration, EditorView, keymap, WidgetType } from '@codemirror/view'
import { CODE_LANGUAGES, canonicalLang, detectCode, formatFenceInfo, isHighlighted, languageLabel, parseFenceInfo, type FenceInfo } from './codeFence'
import { domIcon } from './domIcon'
import { replaceLines } from './lineEnding'
import { renderMermaid } from './richRender'

// ── opções (a tela liga o que depende dela) ────────────────────────────────────────────────────────────────────

/** O que o bloco entrega à tela para abrir o editor de código em tela cheia. */
// Dados enviados à tela para abrir o bloco no editor em tela cheia.
export interface CodeEditorRequest {
  /** Início da linha de abertura do bloco no momento do pedido (para achar o bloco de novo ao salvar). */
  from: number
  code: string
  lang: string
  title: string
}

// Opções de integração da extensão de bloco de código com a tela hospedeira.
export interface CodeBlockOptions {
  /** Abre o editor em tela cheia. Sem isto o botão "Abrir como editor" nem aparece. */
  onFullscreen?: (req: CodeEditorRequest, view: EditorView) => void
}

// Facet do CodeMirror que armazena as opções do bloco de código.
export const codeBlockOptions = Facet.define<CodeBlockOptions, CodeBlockOptions>({ combine: (v) => v[0] ?? {} })

// ── achar o bloco ──────────────────────────────────────────────────────────────────────────────────────────────

// Regex que reconhece a linha de abertura de um bloco cercado (``` ou ~~~).
const OPEN_RE = /^(\s*)(`{3,}|~{3,})(.*)$/
// Regex que reconhece a linha de fechamento de um bloco cercado.
const CLOSE_RE = /^\s*(`{3,}|~{3,})\s*$/

/** Um bloco de código cercado, já medido em linhas. */
// Estrutura que descreve limites, linhas e metadados de um bloco cercado.
export interface Fence {
  /** Início da linha de abertura. */
  from: number
  to: number
  openLine: number
  /** Número da última linha do código (sem a cerca de fechamento). Menor que `openLine + 1` = bloco vazio. */
  bodyLast: number
  /** A cerca de fechamento existe? (Um bloco sem fechamento vai até o fim da nota.) */
  closes: boolean
  closeLine: number
  info: FenceInfo
  /** Texto cru depois das crases (a info-string). */
  infoText: string
  /** Onde começa a info-string na linha de abertura (para reescrevê-la). */
  infoFrom: number
}

/** O `FencedCode` que contém `pos` (ou termina nele), medido. `null` se `pos` não está num bloco cercado. */
// Localiza e mede o bloco cercado que contém a posição informada.
export function fenceAt(state: EditorState, pos: number): Fence | null {
  const tree = syntaxTree(state)
  for (const p of [pos, pos - 1]) {
    if (p < 0 || p > state.doc.length) continue
    for (let n: ReturnType<typeof tree.resolveInner> | null = tree.resolveInner(p, 1); n; n = n.parent) {
      if (n.name === 'FencedCode') return measureFence(state, n.from, n.to)
    }
  }
  return null
}

/** Mede um bloco a partir do intervalo do nó `FencedCode`. */
// Calcula linhas de abertura, corpo e fechamento de um bloco cercado.
export function measureFence(state: EditorState, from: number, to: number): Fence | null {
  const doc = state.doc
  const first = doc.lineAt(from)
  const last = doc.lineAt(to)
  const m = OPEN_RE.exec(first.text.replace(/\r$/, ''))
  if (!m) return null
  const closes = last.number > first.number && CLOSE_RE.test(last.text)
  const infoText = m[3]
  return {
    from: first.from,
    to: last.to,
    openLine: first.number,
    bodyLast: closes ? last.number - 1 : last.number,
    closes,
    closeLine: last.number,
    info: parseFenceInfo(infoText),
    infoText,
    infoFrom: first.from + m[1].length + m[2].length,
  }
}

/** O texto do código de dentro do bloco (sem as cercas). */
// Extrai apenas o conteúdo de código interno do bloco cercado.
export function fenceCode(state: EditorState, f: Fence): string {
  const lines: string[] = []
  for (let n = f.openLine + 1; n <= f.bodyLast; n++) lines.push(state.doc.line(n).text.replace(/\r$/, ''))
  return lines.join('\n')
}

/** Escreve de novo só a info-string do bloco (troca de linguagem, título…), sem tocar no código. */
// Atualiza somente a info-string na linha de abertura do bloco.
export function setFenceInfo(view: EditorView, f: Fence, next: FenceInfo) {
  const text = formatFenceInfo(next)
  view.dispatch({ changes: { from: f.infoFrom, to: f.infoFrom + f.infoText.length, insert: text }, userEvent: 'input.code-info' })
}

/** Troca o código do bloco por `code` (volta do editor em tela cheia). `false` se o bloco não está mais lá. */
// Substitui o corpo do bloco cercado pelo novo código fornecido.
export function replaceFenceCode(view: EditorView, from: number, code: string): boolean {
  const spec = fenceCodeSpec(view.state, from, code)
  if (!spec) return false
  view.dispatch(spec)
  return true
}

/** A edição que troca o código do bloco que abre em `from`; `null` se ele não está mais lá. Serve também a uma nota fora da tela. */
export function fenceCodeSpec(state: EditorState, from: number, code: string): TransactionSpec | null {
  const f = fenceAt(state, from)
  if (!f || f.from !== from) return null
  const doc = state.doc
  const open = doc.line(f.openLine)
  const changes: { from: number; to?: number; insert: string }[] = []
  // Crases dentro do código fechariam o bloco no meio: a cerca cresce até ficar maior que elas.
  const marks = f.infoFrom - open.from - (/^\s*/.exec(open.text)?.[0].length ?? 0)
  const extra = fenceFor(code, doc.sliceString(f.infoFrom - 1, f.infoFrom), marks).slice(marks)
  if (extra) changes.push({ from: f.infoFrom, insert: extra })
  // Bloco vazio: o código novo entra numa linha própria antes da cerca de fechamento (ou no fim da nota).
  if (f.openLine + 1 > f.bodyLast) changes.push({ from: open.to, insert: `\n${code}` })
  else changes.push(...replaceLines(doc, doc.line(f.openLine + 1).from, doc.line(f.bodyLast).to, code))
  if (extra && f.closes) changes.push({ from: doc.line(f.closeLine).text.trimEnd().length + doc.line(f.closeLine).from, insert: extra })
  return { changes, userEvent: 'input.code-edit' }
}

/** Cerca (``` ou ~~~) comprida o bastante para nenhuma linha de `code` fechar o bloco. */
export function fenceFor(code: string, mark = '`', min = 3): string {
  const runs = [...code.matchAll(mark === '~' ? /^[ \t]*(~{3,})/gm : /^[ \t]*(`{3,})/gm)].map((m) => m[1].length + 1)
  return mark.repeat(Math.max(min, ...runs))
}

/**
 * Onde está agora o bloco que o editor ampliado abriu: no mesmo lugar, ou o único outro com o mesmo código e linguagem
 * (o texto em volta pode ter mudado). `null` se ele saiu da nota ou mudou por dentro.
 */
export function findFence(state: EditorState, req: Pick<CodeEditorRequest, 'from' | 'code' | 'lang'>): number | null {
  ensureSyntaxTree(state, state.doc.length, 500)
  const same = (f: Fence | null) => !!f && f.info.lang === req.lang && fenceCode(state, f) === req.code
  const here = req.from <= state.doc.length ? fenceAt(state, req.from) : null
  if (here?.from === req.from && same(here)) return here.from
  const hits: number[] = []
  syntaxTree(state).iterate({ enter: (n) => { if (n.name === 'FencedCode') { const f = measureFence(state, n.from, n.to); if (f && same(f)) hits.push(f.from) } } })
  return hits.length === 1 ? hits[0] : null
}

// ── recolher / expandir ────────────────────────────────────────────────────────────────────────────────────────

/** Liga/desliga o recolhimento do bloco que abre em `pos` (início da linha de abertura). */
// Efeito de estado para alternar o recolhimento de um bloco de código.
const setCollapsed = StateEffect.define<{ pos: number; collapsed: boolean }>({
  map: (v, ch) => ({ pos: ch.mapPos(v.pos), collapsed: v.collapsed }),
})

/**
 * Escolhas de recolhimento feitas na sessão: início do bloco → recolhido?. Sem escolha vale o `fold` da info-string.
 * Fica só na memória do editor (recolher não suja a nota nem entra no desfazer).
 */
// Campo de estado que guarda quais blocos foram recolhidos na sessão.
export const codeFoldField = StateField.define<ReadonlyMap<number, boolean>>({
  create: () => new Map(),
  update(value, tr) {
    let next: Map<number, boolean> | null = null
    if (tr.docChanged && value.size) {
      next = new Map()
      for (const [pos, c] of value) next.set(tr.changes.mapPos(pos, -1), c)
    }
    for (const e of tr.effects) {
      if (e.is(setCollapsed)) {
        next ??= new Map(value)
        next.set(e.value.pos, e.value.collapsed)
      }
    }
    return next ?? value
  },
})

// ── widgets ────────────────────────────────────────────────────────────────────────────────────────────────────

// Cria um botão de ícone acessível para a barra de ações do cabeçalho do bloco.
function iconButton(cls: string, icon: Parameters<typeof domIcon>[0], label: string): HTMLButtonElement {
  const b = document.createElement('button')
  b.type = 'button'
  b.className = `nb-codebtn ${cls}`
  b.setAttribute('aria-label', label)
  b.title = label
  b.append(domIcon(icon))
  return b
}

/** Cabeçalho do bloco: linguagem (clicável), título e ações. Troca a linha de abertura enquanto o cursor não está nela. */
// Widget do cabeçalho interativo exibido no lugar da cerca de abertura.
class CodeHeaderWidget extends WidgetType {
  constructor(
    readonly lang: string,
    readonly title: string,
    readonly lines: number,
    readonly collapsed: boolean,
    readonly canFullscreen: boolean,
  ) { super() }

  eq(o: CodeHeaderWidget) {
    return o.lang === this.lang && o.title === this.title && o.lines === this.lines && o.collapsed === this.collapsed && o.canFullscreen === this.canFullscreen
  }

  toDOM(view: EditorView) {
    const head = document.createElement('div')
    head.className = 'nb-codehead'
    // Onde está o bloco agora: o widget pode ficar parado enquanto o texto acima muda de tamanho.
    const fence = () => fenceAt(view.state, view.posAtDOM(head))

    const langBtn = document.createElement('button')
    langBtn.type = 'button'
    langBtn.className = 'nb-codelang'
    langBtn.textContent = languageLabel(this.lang)
    langBtn.title = 'Trocar a linguagem'
    langBtn.setAttribute('aria-haspopup', 'listbox')
    langBtn.addEventListener('click', (e) => { e.preventDefault(); openLanguagePicker(view, head, langBtn, fence) })

    const title = document.createElement('span')
    title.className = 'nb-codetitle'
    title.textContent = this.title
    title.title = this.title ? 'Clique para editar o título' : ''

    const meta = document.createElement('span')
    meta.className = 'nb-codemeta'
    meta.textContent = this.collapsed ? `${this.lines} ${this.lines === 1 ? 'linha' : 'linhas'}` : ''

    const actions = document.createElement('span')
    actions.className = 'nb-codeactions'

    const copy = iconButton('nb-codecopy', 'copy', 'Copiar código')
    copy.addEventListener('click', (e) => {
      e.preventDefault()
      const f = fence()
      if (!f) return
      void navigator.clipboard?.writeText(fenceCode(view.state, f))
      copy.replaceChildren(domIcon('check'))
      copy.setAttribute('aria-label', 'Copiado')
      window.setTimeout(() => { copy.replaceChildren(domIcon('copy')); copy.setAttribute('aria-label', 'Copiar código') }, 1500)
    })

    const fold = iconButton('nb-codefold', this.collapsed ? 'right' : 'down', this.collapsed ? 'Expandir o bloco' : 'Recolher o bloco')
    fold.setAttribute('aria-expanded', String(!this.collapsed))
    fold.addEventListener('click', (e) => { e.preventDefault(); toggleFold(view, fence()) })

    actions.append(copy, fold)
    if (this.canFullscreen) {
      const full = iconButton('nb-codefull', 'expand', 'Abrir como editor')
      full.addEventListener('click', (e) => {
        e.preventDefault()
        const f = fence()
        const open = view.state.facet(codeBlockOptions).onFullscreen
        if (f && open) open({ from: f.from, code: fenceCode(view.state, f), lang: f.info.lang, title: f.info.title }, view)
      })
      actions.append(full)
    }

    head.append(langBtn, title, meta, actions)
    // Clicar no resto do cabeçalho (título, espaço vazio) leva o cursor para a linha: aparece o texto cru para editar.
    head.addEventListener('mousedown', (e) => {
      if ((e.target as HTMLElement).closest('button')) return
      e.preventDefault()
      const f = fence()
      if (f) { view.dispatch({ selection: { anchor: view.state.doc.line(f.openLine).to }, scrollIntoView: true }); view.focus() }
    })
    return head
  }

  ignoreEvent() { return true }
}

/** Diagrama Mermaid no lugar do bloco (enquanto o cursor não está nele). Clicar leva o cursor ao bloco para editar. */
// Widget que renderiza o SVG do diagrama Mermaid no lugar do código.
class MermaidWidget extends WidgetType {
  constructor(readonly code: string, readonly start: number) { super() }
  eq(o: MermaidWidget) { return o.code === this.code && o.start === this.start }
  toDOM(view: EditorView) {
    const box = document.createElement('div')
    box.className = 'nb-mermaid'
    box.setAttribute('role', 'img')
    box.setAttribute('aria-label', 'Diagrama (clique para editar o código)')
    box.textContent = 'Desenhando o diagrama…'
    void renderMermaid(this.code).then((r) => {
      if (r.svg) { box.classList.add('is-ready'); box.innerHTML = r.svg; return }
      // Erro de sintaxe: mostra o motivo e deixa o código à vista para consertar.
      box.classList.add('is-error')
      box.textContent = ''
      const msg = document.createElement('p')
      msg.className = 'nb-mermaid-error'
      msg.textContent = `Diagrama com erro: ${r.error ?? 'não deu para desenhar.'}`
      const pre = document.createElement('pre')
      pre.className = 'nb-mermaid-src'
      pre.textContent = this.code
      box.append(msg, pre)
    })
    box.addEventListener('mousedown', (e) => {
      e.preventDefault()
      view.dispatch({ selection: { anchor: Math.min(view.posAtDOM(box) + 1, view.state.doc.length) }, scrollIntoView: true })
      view.focus()
    })
    return box
  }
  ignoreEvent() { return true }
}

/** Faixa que fica no lugar do código quando o bloco está recolhido. */
// Widget da barra resumida exibida quando o bloco está recolhido.
class CodeFoldedWidget extends WidgetType {
  constructor(readonly lines: number) { super() }
  eq(o: CodeFoldedWidget) { return o.lines === this.lines }
  toDOM(view: EditorView) {
    const bar = document.createElement('button')
    bar.type = 'button'
    bar.className = 'nb-codefolded'
    bar.textContent = `${this.lines} ${this.lines === 1 ? 'linha recolhida' : 'linhas recolhidas'} · expandir`
    bar.addEventListener('click', (e) => { e.preventDefault(); toggleFold(view, fenceAt(view.state, view.posAtDOM(bar))) })
    return bar
  }
  ignoreEvent() { return true }
}

/** Recolhe/expande um bloco. Se o cursor estava dentro do código, ele sai para depois do bloco (senão o código reabriria). */
// Alterna o estado recolhido/expandido do bloco ajustando a seleção.
function toggleFold(view: EditorView, f: Fence | null) {
  if (!f) return
  const collapsed = !isCollapsed(view.state, f)
  const sel = view.state.selection.main
  const inside = collapsed && sel.to >= view.state.doc.line(f.openLine).to + 1 && sel.from <= f.to
  const outside = Math.min(f.to + 1, view.state.doc.length)
  view.dispatch({
    effects: setCollapsed.of({ pos: f.from, collapsed }),
    selection: inside ? { anchor: outside } : undefined,
  })
}

// Retorna se o bloco está recolhido conforme o estado da sessão ou a info-string.
function isCollapsed(state: EditorState, f: Fence): boolean {
  return state.field(codeFoldField, false)?.get(f.from) ?? f.info.fold
}

// ── seletor de linguagem ───────────────────────────────────────────────────────────────────────────────────────

/** Pequeno menu com busca, preso ao cabeçalho. Teclado: setas, Enter escolhe, Esc fecha. */
// Abre o seletor flutuante de linguagem ancorado ao cabeçalho do bloco.
function openLanguagePicker(view: EditorView, head: HTMLElement, anchor: HTMLElement, fence: () => Fence | null) {
  head.querySelector('.nb-langpicker')?.remove()
  const box = document.createElement('div')
  box.className = 'nb-langpicker'
  box.setAttribute('role', 'dialog')
  box.setAttribute('aria-label', 'Linguagem do bloco')
  const input = document.createElement('input')
  input.type = 'search'
  input.className = 'nb-langsearch'
  input.placeholder = 'Buscar linguagem…'
  input.setAttribute('aria-label', 'Buscar linguagem')
  const list = document.createElement('ul')
  list.className = 'nb-langlist'
  list.setAttribute('role', 'listbox')
  box.append(input, list)

  let shown: Array<{ id: string; label: string }> = []
  let active = 0
  // Fecha o seletor de linguagem e devolve o foco ao editor.
  const close = () => { document.removeEventListener('mousedown', outside, true); box.remove(); view.focus() }
  // Fecha o seletor ao clicar fora da caixa e do botão âncora.
  const outside = (e: MouseEvent) => { if (!box.contains(e.target as Node) && e.target !== anchor) close() }
  // Aplica a linguagem escolhida na info-string do bloco.
  const choose = (id: string) => {
    const f = fence()
    if (f) setFenceInfo(view, f, { ...f.info, lang: id === 'text' ? '' : id })
    close()
  }
  // Filtra e renderiza a lista de linguagens no menu suspenso.
  const render = () => {
    const q = input.value.trim().toLowerCase()
    shown = CODE_LANGUAGES.filter((l) => !q || l.label.toLowerCase().includes(q) || l.id.includes(q) || l.aliases.some((a) => a.includes(q))).map((l) => ({ id: l.id, label: l.label }))
    // Linguagem fora da lista (ex.: `kotlin`): deixa escolher o que foi digitado.
    if (q && !canonicalLang(q)) shown.push({ id: q.replace(/\s+/g, ''), label: `Usar “${q}”` })
    active = Math.min(active, Math.max(0, shown.length - 1))
    list.replaceChildren(...shown.map((l, i) => {
      const li = document.createElement('li')
      li.setAttribute('role', 'option')
      li.className = `nb-langitem${i === active ? ' is-active' : ''}`
      li.textContent = l.label
      li.setAttribute('aria-selected', String(i === active))
      li.addEventListener('mousedown', (e) => { e.preventDefault(); choose(l.id) })
      return li
    }))
  }
  input.addEventListener('input', () => { active = 0; render() })
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') { e.preventDefault(); close() }
    else if (e.key === 'ArrowDown') { e.preventDefault(); active = Math.min(shown.length - 1, active + 1); render() }
    else if (e.key === 'ArrowUp') { e.preventDefault(); active = Math.max(0, active - 1); render() }
    else if (e.key === 'Enter' && shown[active]) { e.preventDefault(); choose(shown[active].id) }
  })
  head.append(box)
  document.addEventListener('mousedown', outside, true)
  render()
  input.focus()
}

// ── decorações ─────────────────────────────────────────────────────────────────────────────────────────────────

/** Onde o live preview recebe as decorações do bloco. */
// Coletor de decorações visuais e faixas ocultas geradas para o bloco.
export interface FenceSink {
  deco: Range<Decoration>[]
  /** Trechos que o cursor deve pular como se fossem um caractere só (substituições). */
  hidden: Range<Decoration>[]
}

// Decoração vazia usada para ocultar a cerca de fechamento fora do cursor.
const HIDE = Decoration.replace({})

/**
 * Decora UM bloco cercado: cabeçalho, números de linha, destaque, fim do bloco e recolhimento.
 * `touches(a, b)` diz se a seleção encosta no intervalo (então o texto cru aparece para editar).
 */
// Gera todas as decorações de um bloco cercado para o live preview.
export function decorateFence(state: EditorState, from: number, to: number, touches: (a: number, b: number) => boolean, sink: FenceSink) {
  const f = measureFence(state, from, to)
  if (!f) return
  const doc = state.doc
  const open = doc.line(f.openLine)
  const close = f.closes ? doc.line(f.closeLine) : null
  const bodyCount = Math.max(0, f.bodyLast - f.openLine)
  const canFullscreen = !!state.facet(codeBlockOptions).onFullscreen
  const bodyFrom = bodyCount ? doc.line(f.openLine + 1).from : open.to
  // Recolhido só vale com o cursor fora do código: quem navega para dentro vê o que está editando.
  const collapsed = isCollapsed(state, f) && bodyCount > 0 && !touches(bodyFrom, f.to)

  // ```mermaid: o diagrama desenhado substitui o bloco todo; com o cursor dentro, aparece o código para editar.
  if (f.info.lang === 'mermaid' && f.closes && bodyCount > 0 && !touches(f.from, f.to)) {
    const w = Decoration.replace({ widget: new MermaidWidget(fenceCode(state, f), f.from), block: true }).range(f.from, f.to)
    sink.deco.push(w)
    sink.hidden.push(w)
    return
  }

  // Adiciona uma decoração de linha ao coletor do bloco.
  const lineDeco = (cls: string, at: number, attrs?: Record<string, string>) => sink.deco.push(Decoration.line({ class: cls, attributes: attrs }).range(at))

  // Linha de abertura: cabeçalho de verdade, ou o texto cru (em cor de sintaxe) quando o cursor está nela.
  const rawOpen = touches(open.from, open.to)
  lineDeco(`nb-codeblock nb-fence nb-fence-open${rawOpen ? '' : ' nb-codehead-line'}${collapsed ? ' nb-fence-collapsed' : ''}`, open.from)
  if (!rawOpen) {
    const w = Decoration.replace({ widget: new CodeHeaderWidget(f.info.lang, f.info.title, bodyCount, collapsed, canFullscreen) }).range(open.from, open.to)
    sink.deco.push(w)
    sink.hidden.push(w)
  }

  if (collapsed) {
    // Do começo do código até o fim do bloco (inclui a cerca de fechamento) vira uma faixa só.
    const w = Decoration.replace({ widget: new CodeFoldedWidget(bodyCount), block: true }).range(bodyFrom, f.to)
    sink.deco.push(w)
    sink.hidden.push(w)
    return
  }

  for (let n = f.openLine + 1; n <= f.bodyLast; n++) {
    const line = doc.line(n)
    const i = n - f.openLine
    const last = !close && n === f.bodyLast
    lineDeco(
      `nb-codeblock nb-codeline${isHighlighted(f.info, i) ? ' nb-code-hl' : ''}${last ? ' nb-fence-close' : ''}`,
      line.from,
      { 'data-ln': String(i) },
    )
  }

  if (close) {
    const rawClose = touches(close.from, close.to)
    lineDeco(`nb-codeblock nb-fence nb-fence-close${rawClose ? '' : ' nb-fence-close-hidden'}`, close.from)
    if (!rawClose && close.to > close.from) {
      const r = HIDE.range(close.from, close.to)
      sink.deco.push(r)
      sink.hidden.push(r)
    }
  }
}

// ── teclado de editor (só dentro do bloco) ─────────────────────────────────────────────────────────────────────

/** Verdadeiro se o cursor (todas as seleções) está no código de um bloco — não na cerca de abertura nem na de fechamento. */
// Verifica se todas as seleções atuais estão dentro do corpo de um bloco de código.
function inCode(state: EditorState): boolean {
  return state.selection.ranges.every((r) => {
    const f = fenceAt(state, r.head)
    if (!f) return false
    const line = state.doc.lineAt(r.head).number
    return line > f.openLine && line <= f.bodyLast
  })
}

/** O bloco já recua com tabulação? Misturar tabulação e espaço quebra código (Python recusa), então segue o que está lá. */
function usesTabs(state: EditorState): boolean {
  const f = fenceAt(state, state.selection.main.head)
  return !!f && /^\t/m.test(fenceCode(state, f))
}

/** Insere um recuo em espaços, do mesmo tamanho que Enter e Shift+Tab usam. */
function insertUnit(view: EditorView): boolean {
  view.dispatch(view.state.update(view.state.replaceSelection(view.state.facet(indentUnit)), { scrollIntoView: true, userEvent: 'input' }))
  return true
}

/** Tira uma tabulação do começo de cada linha selecionada. */
function removeTab(view: EditorView): boolean {
  const { doc, selection } = view.state
  const starts = new Set<number>()
  for (const r of selection.ranges) for (let n = doc.lineAt(r.from).number; n <= doc.lineAt(r.to).number; n++) starts.add(doc.line(n).from)
  const changes = [...starts].filter((at) => doc.sliceString(at, at + 1) === '\t').map((from) => ({ from, to: from + 1 }))
  if (changes.length) view.dispatch({ changes, userEvent: 'delete.dedent' })
  return true
}

/** Quebra a linha repetindo o recuo da linha atual, tal como está escrito. */
function newlineKeepingTabs(view: EditorView): boolean {
  view.dispatch(view.state.update(view.state.changeByRange((r) => {
    const line = view.state.doc.lineAt(r.from)
    const lead = /^[ \t]*/.exec(line.text.slice(0, r.from - line.from))?.[0] ?? ''
    return { changes: { from: r.from, to: r.to, insert: `\n${lead}` }, range: EditorSelection.cursor(r.from + 1 + lead.length) }
  }), { scrollIntoView: true, userEvent: 'input' }))
  return true
}

/** Tab indenta (ou insere recuo); Shift-Tab desfaz o recuo; Enter mantém a indentação; Ctrl+/ comenta. Fora do código: nada. */
// Atalhos de teclado de editor ativados somente dentro do corpo de um bloco de código.
const codeKeymap = keymap.of([
  { key: 'Tab', run: (v) => (inCode(v.state) ? (usesTabs(v.state) ? insertTab(v) : v.state.selection.main.empty ? insertUnit(v) : indentMore(v)) : false) },
  { key: 'Shift-Tab', run: (v) => (inCode(v.state) ? (usesTabs(v.state) ? removeTab(v) : indentLess(v)) : false) },
  { key: 'Enter', run: (v) => (inCode(v.state) ? (usesTabs(v.state) ? newlineKeepingTabs(v) : insertNewlineAndIndent(v)) : false) },
  { key: 'Mod-/', run: (v) => (inCode(v.state) ? toggleComment(v) : false) },
])

/** Tudo do bloco de código num pacote: estado do recolhimento + teclado. (As decorações vêm do live preview.) */
// Monta a extensão completa de bloco de código para o CodeMirror.
export function codeBlock(opts: CodeBlockOptions = {}) {
  return [codeBlockOptions.of(opts), codeFoldField, Prec.highest(codeKeymap)]
}

// ── colar código ───────────────────────────────────────────────────────────────────────────────────────────────

/**
 * Texto colado que parece código (e não está dentro de um bloco) entra já como bloco ```linguagem```.
 * Devolve `true` se tratou a colagem. `notify` recebe o aviso e o "Desfazer", que devolve o texto colado como estava.
 */
// Detecta código colado fora de blocos e o envolve automaticamente em cercas Markdown.
export function pasteAsCodeBlock(view: EditorView, text: string, notify?: (message: string, undo: () => void) => void): boolean {
  const sel = view.state.selection.main
  // Colar por cima de uma seleção, ou dentro de um bloco, é colagem normal (quem escolheu sabe o que quer).
  if (!sel.empty || fenceAt(view.state, sel.head)) return false
  const found = detectCode(text)
  if (!found) return false
  const code = text.replace(/\r\n/g, '\n').replace(/\s+$/, '')
  const line = view.state.doc.lineAt(sel.head)
  const lead = line.text.slice(0, sel.head - line.from).trim() ? '\n' : ''
  const fence = fenceFor(code)
  const insert = `${lead}${fence}${found.lang}\n${code}\n${fence}\n`
  view.dispatch({ changes: { from: sel.head, insert }, selection: { anchor: sel.head + insert.length }, userEvent: 'input.paste', scrollIntoView: true })
  notify?.(`Colado como bloco de código (${languageLabel(found.lang)}).`, () => {
    // Só desfaz se o bloco continua exatamente como foi inserido (a pessoa pode ter editado depois).
    if (view.state.doc.sliceString(sel.head, sel.head + insert.length) !== insert) return
    view.dispatch({ changes: { from: sel.head, to: sel.head + insert.length, insert: text }, userEvent: 'input.paste' })
  })
  return true
}
