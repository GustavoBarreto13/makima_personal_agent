// Tipografia esperta do Caderno: enquanto se digita, " e ' viram aspas curvas (“ ” ‘ ’), -- vira travessão (—),
// ... vira reticências (…), -> vira → e <- vira ←.
//
// Regras de convivência com o Markdown (o arquivo continua sendo Markdown puro):
// - nada muda dentro de código (inline ou bloco), do frontmatter (`---` do topo), de URL, de `[[link]]`, do destino de
//   um link `[texto](…)` nem de uma etiqueta HTML aberta (ex.: as cores `<span style="…">`);
// - `---` no começo da linha (régua/frontmatter) e linhas de tabela (`|---|`) não viram travessão;
// - cada troca é um passo de desfazer SEPARADO: Ctrl+Z logo depois desfaz só a troca e deixa o que foi digitado
//   (ex.: volta para as aspas retas).

import { isolateHistory } from '@codemirror/commands'
import { syntaxTree } from '@codemirror/language'
import type { EditorState, Extension, TransactionSpec } from '@codemirror/state'
import { EditorView } from '@codemirror/view'

/** Uma troca: apagar `back` caracteres antes do que foi digitado e pôr `insert` no lugar (junto com o digitado). */
export interface SmartReplacement { back: number; insert: string }

// Antes destes caracteres, uma aspa ABRE (começo de linha, espaço, parêntese, travessão, marcador de ênfase…).
const OPENS_AFTER = /[\s([{—–\-“‘*_~]/

/**
 * Regra pura: dado o texto da linha ANTES do cursor e o caractere digitado, qual troca fazer (ou `null`).
 * Não olha o contexto Markdown (código, links…): isso é `inPlainText`.
 *
 * @example smartReplace('ele disse ', '"') // { back: 0, insert: '“' }
 * @example smartReplace('espera.', '.')    // null (precisa de dois pontos antes)
 */
export function smartReplace(before: string, typed: string): SmartReplacement | null {
  const prev = before.slice(-1)
  if (typed === '"' || typed === "'") {
    const open = prev === '' || OPENS_AFTER.test(prev)
    if (typed === '"') return { back: 0, insert: open ? '“' : '”' }
    return { back: 0, insert: open ? '‘' : '’' }
  }
  if (typed === '-') {
    if (prev === '<') return { back: 1, insert: '←' }
    // `--` vira travessão, mas não no começo da linha (`---` é régua/frontmatter; `- ` é lista) nem em tabela.
    if (prev === '-' && before.slice(-2) !== '--' && !/^\s*-+$/.test(before) && !before.includes('|')) return { back: 1, insert: '—' }
    return null
  }
  if (typed === '>' && prev === '-' && before.slice(-2) !== '--' && !/^\s*-$/.test(before)) return { back: 1, insert: '→' }
  if (typed === '.' && before.endsWith('..') && !before.endsWith('...')) return { back: 2, insert: '…' }
  return null
}

const CODE_NODES = new Set(['InlineCode', 'FencedCode', 'CodeBlock', 'CodeText', 'CodeMark', 'CodeInfo', 'URL', 'Autolink', 'HTMLTag', 'HTMLBlock', 'Comment', 'CommentBlock'])

/** O cursor está em texto comum (onde a troca faz sentido), e não em código, link, URL, HTML ou frontmatter? */
export function inPlainText(state: EditorState, pos: number): boolean {
  // código, URL e HTML pela árvore do Markdown
  for (let n: ReturnType<ReturnType<typeof syntaxTree>['resolveInner']> | null = syntaxTree(state).resolveInner(pos, -1); n; n = n.parent) {
    if (CODE_NODES.has(n.name)) return false
  }
  const line = state.doc.lineAt(pos)
  const before = line.text.slice(0, pos - line.from)
  if (before.lastIndexOf('[[') > before.lastIndexOf(']]')) return false          // dentro de [[link]]
  if (/\]\([^)\s]*$/.test(before)) return false                                     // destino de [texto](…)
  if (/(?:[a-z][a-z0-9+.-]*:\/\/|www\.)\S*$/i.test(before)) return false             // URL digitada
  if (/<[a-zA-Z!/][^>]*$/.test(before)) return false                                // etiqueta HTML aberta
  if (/`[^`]*$/.test(before) && (before.match(/`/g)?.length ?? 0) % 2 === 1) return false // `código` ainda aberto
  // frontmatter: o texto começa com `---` e a linha de fechamento ainda não passou
  if (state.doc.line(1).text.trim() === '---' && line.number > 1) {
    for (let i = 2; i < line.number; i++) if (state.doc.line(i).text.trim() === '---') return true
    return false
  }
  if (line.number === 1 && /^-*$/.test(before)) return false
  return true
}

/**
 * O `inputHandler`: digita o caractere normalmente (um passo de desfazer) e, se couber uma troca, aplica a troca num
 * passo SEPARADO (isolado no histórico) — o Ctrl+Z seguinte desfaz só a troca. Exportado para os testes.
 */
export function handleSmartInput(view: EditorView, from: number, to: number, text: string, insert: () => TransactionSpec, enabled: () => boolean): boolean {
  if (!enabled() || from !== to || text.length !== 1 || view.composing) return false
  if (view.state.selection.ranges.length > 1) return false
  const line = view.state.doc.lineAt(from)
  const rep = smartReplace(line.text.slice(0, from - line.from), text)
  if (!rep || !inPlainText(view.state, from)) return false
  view.dispatch(insert())
  const start = from - rep.back
  view.dispatch({
    changes: { from: start, to: from + text.length, insert: rep.insert },
    selection: { anchor: start + rep.insert.length },
    annotations: isolateHistory.of('full'),
    userEvent: 'input.smart',
  })
  return true
}

/** A extensão do editor. `enabled` é lido a cada tecla (a preferência pode mudar sem recriar o editor). */
export function smartTypography(enabled: () => boolean): Extension {
  return EditorView.inputHandler.of((view, from, to, text, insert) => handleSmartInput(view, from, to, text, insert, enabled))
}
