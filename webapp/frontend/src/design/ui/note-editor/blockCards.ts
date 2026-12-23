// Cartões dos agentes dentro da nota (spec 080, fatia 7): o bloco `> [!marcacoes] …` vira um cartão no fluxo do texto,
// que se arrasta para qualquer ponto da nota (alça, ↑/↓ ou teclado), abre num modal para editar e volta ao Markdown cru
// quando o cursor entra nele. Tudo sai de um StateField (blocos não podem vir de ViewPlugin) e cada movimento é UM
// `dispatch` (um desfazer). O achar/mover é de `core/noteBlocks.ts` (TS puro, testado).

import { EditorState, StateField, type Extension, type Range } from '@codemirror/state'
import { Decoration, EditorView, WidgetType, type DecorationSet } from '@codemirror/view'
import { replaceLines } from './lineEnding'
import {
  CARD_TITLES, cardSummary, findCards, nearestDropLine, planMove, renderCard, stepDropLine, type CardKey, type CardSpan,
} from '../../core/noteBlocks'

// Opções da extensão: por ora só o aviso de "o usuário quer editar este cartão".
export interface BlockCardsOptions {
  /** Abre o editor do cartão (o modal da tela). `inner` é o conteúdo sem o `> ` externo. */
  onEdit: (key: CardKey, inner: string) => void
}

// Namespace do SVG: elementos SVG criados via DOM precisam dele (senão o navegador os trata como HTML comum).
const SVG_NS = 'http://www.w3.org/2000/svg'

/** Ícones inline (traços Lucide, o mesmo conjunto do DS): o CodeMirror não monta React dentro de widgets. */
// Caminhos SVG usados pelos ícones inline dos cartões do editor.
const PATHS: Record<string, string[]> = {
  grip: ['M9 5h.01', 'M9 12h.01', 'M9 19h.01', 'M15 5h.01', 'M15 12h.01', 'M15 19h.01'],
  up: ['m18 15-6-6-6 6'],
  down: ['m6 9 6 6 6-6'],
  edit: ['M21.174 6.812a1 1 0 0 0-3.986-3.987L3.842 16.174a2 2 0 0 0-.5.83l-1.321 4.352a.5.5 0 0 0 .623.622l4.353-1.32a2 2 0 0 0 .83-.497z', 'm15 5 4 4'],
  code: ['m16 18 6-6-6-6', 'm8 6-6 6 6 6'],
  marcacoes: ['M16 3a2 2 0 0 0-2 2v6a2 2 0 0 0 2 2 1 1 0 0 1 1 1v1a2 2 0 0 1-2 2 1 1 0 0 0-1 1v2a1 1 0 0 0 1 1 6 6 0 0 0 6-6V5a2 2 0 0 0-2-2z', 'M5 3a2 2 0 0 0-2 2v6a2 2 0 0 0 2 2 1 1 0 0 1 1 1v1a2 2 0 0 1-2 2 1 1 0 0 0-1 1v2a1 1 0 0 0 1 1 6 6 0 0 0 6-6V5a2 2 0 0 0-2-2z'],
  sessoes: ['M8 2v4', 'M16 2v4', 'M3 10h18', 'M5 4h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2z'],
  anotacoes: ['M3 6h.01', 'M3 12h.01', 'M3 18h.01', 'M8 6h13', 'M8 12h13', 'M8 18h13'],
  interacoes: ['M7.9 20A9 9 0 1 0 4 16.1L2 22Z'],
  cofre: ['M3 7a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v2H3V7z', 'M4 9v10a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9', 'M10 13h4'],
  estantes: ['M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H19a1 1 0 0 1 1 1v18a1 1 0 0 1-1 1H6.5a1 1 0 0 1 0-5H20'],
}

// Monta um <svg> com os traços do ícone `name`; o grip (alça) usa traço mais grosso para ficar visível.
function icon(name: string, size = 16): SVGSVGElement {
  const svg = document.createElementNS(SVG_NS, 'svg')
  svg.setAttribute('viewBox', '0 0 24 24')
  svg.setAttribute('width', String(size))
  svg.setAttribute('height', String(size))
  svg.setAttribute('fill', 'none')
  svg.setAttribute('stroke', 'currentColor')
  svg.setAttribute('stroke-width', name === 'grip' ? '3' : '2')
  svg.setAttribute('stroke-linecap', 'round')
  svg.setAttribute('stroke-linejoin', 'round')
  svg.setAttribute('aria-hidden', 'true')
  for (const d of PATHS[name] ?? []) {
    const p = document.createElementNS(SVG_NS, 'path')
    p.setAttribute('d', d)
    svg.append(p)
  }
  return svg
}

// Botão pequeno do cartão: `label` serve de nome para leitor de tela e de dica ao passar o mouse.
function button(cls: string, name: string, label: string): HTMLButtonElement {
  const b = document.createElement('button')
  b.type = 'button'
  b.className = `nb-card-btn ${cls}`
  b.setAttribute('aria-label', label)
  b.title = label
  b.append(icon(name))
  return b
}

// Procura o cartão no texto ATUAL (posições mudam a cada edição, então nunca guardamos o achado antigo).
function liveCard(view: EditorView, key: CardKey): CardSpan | undefined {
  return findCards(view.state.doc.toString()).find((c) => c.key === key)
}

/** Move o cartão `key` para antes da linha `line` num único dispatch. Devolve se mexeu. */
// Desloca o bloco do cartão para a linha de destino em uma única transação.
function moveCard(view: EditorView, key: CardKey, line: number): boolean {
  const md = view.state.doc.toString()
  const card = findCards(md).find((c) => c.key === key)
  if (!card) return false
  const changes = planMove(md, card, line)
  if (!changes) return false
  view.dispatch({ changes, userEvent: 'move.card', scrollIntoView: false })
  return true
}

/** Linha (0-based) onde soltar para um ponto da tela: a de baixo se o ponteiro está na metade de baixo da linha. */
// Calcula a linha alvo de soltura a partir das coordenadas do ponteiro.
function dropLineAt(view: EditorView, x: number, y: number): number | null {
  const doc = view.state.doc
  const pos = view.posAtCoords({ x, y }, false)
  const block = view.lineBlockAt(pos)
  const middle = view.documentTop + block.top + block.height / 2
  let line = doc.lineAt(block.from).number - 1
  if (y > middle) line = doc.lineAt(block.to).number
  return nearestDropLine(doc.toString(), line)
}

/** Altura (relativa ao editor) da linha de destino: a borda de cima da linha, ou o fim da nota. */
// Calcula o deslocamento vertical em pixels para posicionar o indicador de soltura.
function slotTop(view: EditorView, line: number): number {
  const doc = view.state.doc
  const edge = view.dom.getBoundingClientRect().top
  if (line >= doc.lines) return view.documentTop + view.lineBlockAt(doc.length).bottom - edge
  return view.documentTop + view.lineBlockAt(doc.line(line + 1).from).top - edge
}

// Depois de mover, devolve o foco à alça do cartão (ele foi recriado), para continuar com o teclado.
function refocusGrip(view: EditorView, key: CardKey) {
  requestAnimationFrame(() => view.dom.querySelector<HTMLElement>(`.nb-card[data-key="${key}"] .nb-card-grip`)?.focus())
}

// O cartão desenhado no lugar do bloco Markdown. É um widget do CodeMirror (DOM puro, sem React).
class CardWidget extends WidgetType {
  constructor(
    readonly key: CardKey,
    readonly src: string,
    readonly canUp: boolean,
    readonly canDown: boolean,
    readonly onEdit: BlockCardsOptions['onEdit'],
  ) { super() }

  // Se nada visível mudou, o CodeMirror reaproveita o DOM em vez de recriar (evita piscar e perder o foco).
  eq(o: CardWidget) {
    return o.key === this.key && o.src === this.src && o.canUp === this.canUp && o.canDown === this.canDown
  }

  // Constrói o cartão: cabeçalho (alça, ícone, título, contagem, ações) + até 3 itens de prévia e os eventos.
  toDOM(view: EditorView) {
    const key = this.key
    const inner = this.src.split('\n').slice(1).map((l) => l.replace(/^>[ \t]?/, '')).join('\n').replace(/^\s*\n/, '').replace(/\s+$/, '')
    const sum = cardSummary(key, inner)
    const title = CARD_TITLES[key]
    const count = sum.count === 0 ? 'vazio' : `${sum.count} ${sum.noun[sum.count === 1 ? 0 : 1]}`

    const wrap = document.createElement('div')
    wrap.className = 'nb-card'
    wrap.dataset.key = key
    wrap.setAttribute('role', 'group')
    wrap.setAttribute('aria-label', `${title}, ${count}`)

    const head = document.createElement('div')
    head.className = 'nb-card-head'
    const grip = button('nb-card-grip', 'grip', `Arrastar ${title} (ou use as setas ↑ ↓)`)
    const ico = document.createElement('span')
    ico.className = 'nb-card-icon'
    ico.append(icon(key))
    const name = document.createElement('span')
    name.className = 'nb-card-title'
    name.textContent = title
    const meta = document.createElement('span')
    meta.className = 'nb-card-count'
    meta.textContent = count
    const actions = document.createElement('span')
    actions.className = 'nb-card-actions'
    const up = button('nb-card-up', 'up', `Subir ${title}`)
    const down = button('nb-card-down', 'down', `Descer ${title}`)
    up.disabled = !this.canUp
    down.disabled = !this.canDown
    const raw = button('nb-card-raw-btn', 'code', `Ver ${title} como Markdown`)
    const edit = button('nb-card-edit', 'edit', `Editar ${title}`)
    actions.append(up, down, raw, edit)
    head.append(grip, ico, name, meta, actions)
    wrap.append(head)

    if (sum.items.length) {
      const list = document.createElement('ul')
      list.className = 'nb-card-items'
      for (const text of sum.items.slice(0, 3)) {
        const li = document.createElement('li')
        li.textContent = text
        list.append(li)
      }
      if (sum.items.length > 3) {
        const more = document.createElement('li')
        more.className = 'nb-card-more'
        more.textContent = `+ ${sum.items.length - 3}`
        list.append(more)
      }
      wrap.append(list)
    } else {
      const empty = document.createElement('p')
      empty.className = 'nb-card-empty'
      empty.textContent = 'Ainda não há nada aqui. Toque em editar para escrever.'
      wrap.append(empty)
    }

    // Move o cartão um bloco para cima/baixo (um único dispatch = um único desfazer).
    const step = (dir: -1 | 1) => {
      const md = view.state.doc.toString()
      const card = findCards(md).find((c) => c.key === key)
      const line = card ? stepDropLine(md, card, dir) : null
      if (line !== null && moveCard(view, key, line)) refocusGrip(view, key)
    }
    up.addEventListener('click', () => step(-1))
    down.addEventListener('click', () => step(1))
    edit.addEventListener('click', () => this.onEdit(key, inner))
    raw.addEventListener('click', () => {
      const card = liveCard(view, key)
      if (card) { view.dispatch({ selection: { anchor: card.from }, scrollIntoView: true }); view.focus() }
    })
    // Clicar no corpo do cartão também edita (mas não nos botões).
    wrap.addEventListener('click', (e) => {
      if ((e.target as HTMLElement).closest('button')) return
      this.onEdit(key, inner)
    })

    // Teclado na alça: ↑/↓ andam um bloco; Enter/Espaço abrem o editor.
    grip.addEventListener('keydown', (e) => {
      if (e.key === 'ArrowUp') { e.preventDefault(); step(-1) }
      else if (e.key === 'ArrowDown') { e.preventDefault(); step(1) }
      else if (e.key === 'Enter') { e.preventDefault(); this.onEdit(key, inner) }
    })

    // Arrastar com eventos de ponteiro (o arrastar HTML5 não funciona em toque).
    grip.addEventListener('pointerdown', (e) => {
      if (e.button !== 0) return
      e.preventDefault()
      grip.setPointerCapture(e.pointerId)
      const indicator = document.createElement('div')
      indicator.className = 'nb-card-drop'
      indicator.hidden = true
      view.dom.append(indicator)
      view.dom.classList.add('nb-cards-dragging')
      wrap.classList.add('is-dragging')
      let target: number | null = null
      // Atualiza a linha alvo e a posição do indicador visual durante o arraste.
      const onMove = (ev: PointerEvent) => {
        target = dropLineAt(view, ev.clientX, ev.clientY)
        const md = view.state.doc.toString()
        const card = findCards(md).find((c) => c.key === key)
        const same = target === null || !card || (target >= card.startLine && target <= card.endLine)
        indicator.hidden = same
        if (!same && target !== null) indicator.style.top = `${slotTop(view, target)}px`
      }
      // Encerra o arraste, limpa listeners/classes e aplica o movimento se confirmado.
      const finish = (apply: boolean) => {
        grip.removeEventListener('pointermove', onMove)
        grip.removeEventListener('pointerup', onUp)
        grip.removeEventListener('pointercancel', onCancel)
        window.removeEventListener('keydown', onKey, true)
        indicator.remove()
        view.dom.classList.remove('nb-cards-dragging')
        wrap.classList.remove('is-dragging')
        if (apply && target !== null && moveCard(view, key, target)) refocusGrip(view, key)
      }
      // Confirma o movimento ao soltar o ponteiro.
      const onUp = () => finish(true)
      // Cancela o arraste quando o ponteiro é interrompido.
      const onCancel = () => finish(false)
      // Cancela o arraste ao pressionar Escape.
      const onKey = (ev: KeyboardEvent) => { if (ev.key === 'Escape') { ev.stopPropagation(); finish(false) } }
      grip.addEventListener('pointermove', onMove)
      grip.addEventListener('pointerup', onUp)
      grip.addEventListener('pointercancel', onCancel)
      window.addEventListener('keydown', onKey, true)
    })

    return wrap
  }

  // true = o editor ignora eventos dentro do cartão; quem trata são os nossos listeners.
  ignoreEvent() { return true }
}

// Resultado de `build`: `deco` desenha tudo; `atomic` marca só os cartões fechados para o cursor pular por cima.
interface Built { deco: DecorationSet; atomic: DecorationSet }

// Percorre os cartões da nota: com o cursor dentro mostra o Markdown cru (moldurado); fora, troca por um widget de bloco.
function build(state: EditorState, opts: BlockCardsOptions): Built {
  const md = state.doc.toString()
  const cards = findCards(md)
  const sel = state.selection.ranges
  const deco: Range<Decoration>[] = []
  const atomic: Range<Decoration>[] = []
  for (const card of cards) {
    const touched = sel.some((r) => r.from <= card.to && r.to >= card.from)
    if (touched) {
      // Cursor dentro: Markdown cru (como a tabela), com a moldura do cartão para saber onde ele começa e termina.
      for (let n = card.startLine; n < card.endLine; n++) {
        const line = state.doc.line(n + 1)
        deco.push(Decoration.line({ class: `nb-card-rawline${n === card.startLine ? ' is-first' : ''}${n === card.endLine - 1 ? ' is-last' : ''}` }).range(line.from))
      }
      continue
    }
    const canUp = stepDropLine(md, card, -1) !== null
    const canDown = stepDropLine(md, card, 1) !== null
    const r = Decoration.replace({
      widget: new CardWidget(card.key, md.slice(card.from, card.to), canUp, canDown, opts.onEdit),
      block: true,
    }).range(card.from, card.to)
    deco.push(r)
    atomic.push(r)
  }
  return { deco: Decoration.set(deco, true), atomic: Decoration.set(atomic, true) }
}

// Extensão do CodeMirror que ativa os cartões. Recalcula só quando o texto ou a seleção mudam.
export function blockCards(opts: BlockCardsOptions): Extension {
  // Campo de estado que mantém as decorações e faixas atômicas dos cartões.
  const field = StateField.define<Built>({
    create: (state) => build(state, opts),
    update(value, tr) {
      if (tr.docChanged || tr.selection) return build(tr.state, opts)
      return value
    },
    provide: (f) => [
      EditorView.decorations.from(f, (v) => v.deco),
      // Só os cartões em forma de widget: o cursor pula por cima e só entra pelo "Ver como Markdown".
      EditorView.atomicRanges.of((view) => view.state.field(f).atomic),
    ],
  })
  return field
}

/** Troca o conteúdo do cartão `key` (o modal salvou). Devolve `false` se o cartão não está mais na nota. */
// Substitui o conteúdo interno do cartão no documento do editor.
export function replaceCardContent(view: EditorView, key: CardKey, content: string): boolean {
  const card = findCards(view.state.doc.toString()).find((c) => c.key === key)
  if (!card) return false
  view.dispatch({ changes: replaceLines(view.state.doc, card.from, card.to, renderCard(key, content)), userEvent: 'input.card' })
  return true
}
