// Cor de sintaxe FORA do editor (modo leitura): reaproveita as mesmas gramáticas e o mesmo tema do CodeMirror, então
// um bloco SQL tem as mesmas cores digitando e lendo. Devolve pedaços de texto com a classe `nb-tok-*` de cada um.

import { highlightTree } from '@lezer/highlight'
import { codeHighlightStyle, findCodeLanguage } from './codeTheme'

/** Um pedaço de código com a classe de cor (`''` = texto sem cor). */
export interface CodeSegment { text: string; cls: string }

/** Código grande demais não vale a espera: acima disto fica sem cor (continua legível e copiável). */
const MAX_HIGHLIGHT_CHARS = 60_000

/**
 * Pinta `code` na linguagem `langName`. `null` se a linguagem não tem gramática (texto, mermaid, desconhecida) ou o
 * código é enorme; quem chama mostra o texto simples nesse caso.
 */
export async function highlightToSegments(code: string, langName: string): Promise<CodeSegment[] | null> {
  if (code.length > MAX_HIGHLIGHT_CHARS) return null
  const desc = findCodeLanguage(langName)
  if (!desc) return null
  let support
  try {
    support = await desc.load()
  } catch {
    // Falha de rede ao baixar a gramática: o bloco continua legível, só sem cor.
    return null
  }
  const tree = support.language.parser.parse(code)
  const out: CodeSegment[] = []
  let at = 0
  highlightTree(tree, codeHighlightStyle, (from, to, cls) => {
    if (from > at) out.push({ text: code.slice(at, from), cls: '' })
    out.push({ text: code.slice(from, to), cls })
    at = to
  })
  if (at < code.length) out.push({ text: code.slice(at), cls: '' })
  return out
}

/** Quebra os pedaços em linhas (um pedaço pode atravessar várias linhas, como um comentário de bloco). */
export function segmentsToLines(segments: CodeSegment[]): CodeSegment[][] {
  const lines: CodeSegment[][] = [[]]
  for (const seg of segments) {
    const parts = seg.text.split('\n')
    parts.forEach((text, i) => {
      if (i > 0) lines.push([])
      if (text) lines[lines.length - 1].push({ text, cls: seg.cls })
    })
  }
  return lines
}
