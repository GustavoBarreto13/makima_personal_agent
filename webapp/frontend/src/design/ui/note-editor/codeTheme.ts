// Cores de sintaxe do código do Caderno. O CodeMirror só marca o TIPO de cada pedaço (palavra-chave, texto entre
// aspas, número…) com uma classe; as cores vêm do CSS (note-editor.css), que lê os tokens `--ds-code-*` e por isso
// troca sozinho entre claro e escuro. Aqui nunca há cor literal.
//
// Só estão aqui os tipos de código: o Markdown (títulos, ênfase, links) é pintado pelo live preview, não por este tema.

import { HighlightStyle, LanguageDescription, syntaxHighlighting } from '@codemirror/language'
import { languages } from '@codemirror/language-data'
import { tags as t } from '@lezer/highlight'
import { canonicalLang } from './codeFence'

export const codeHighlightStyle = HighlightStyle.define([
  { tag: [t.keyword, t.modifier, t.operatorKeyword, t.controlKeyword, t.definitionKeyword, t.moduleKeyword], class: 'nb-tok-keyword' },
  { tag: [t.string, t.special(t.string), t.regexp, t.character, t.attributeValue], class: 'nb-tok-string' },
  { tag: [t.number, t.bool, t.null, t.atom, t.unit], class: 'nb-tok-number' },
  { tag: [t.comment, t.lineComment, t.blockComment, t.docComment], class: 'nb-tok-comment' },
  { tag: [t.function(t.variableName), t.function(t.propertyName), t.macroName, t.labelName], class: 'nb-tok-function' },
  { tag: [t.typeName, t.className, t.namespace, t.tagName, t.standard(t.name)], class: 'nb-tok-type' },
  { tag: [t.propertyName, t.attributeName, t.definition(t.variableName)], class: 'nb-tok-property' },
  { tag: [t.operator, t.punctuation, t.bracket, t.separator, t.derefOperator], class: 'nb-tok-operator' },
  { tag: [t.inserted], class: 'nb-tok-inserted' },
  { tag: [t.deleted], class: 'nb-tok-deleted' },
  { tag: t.invalid, class: 'nb-tok-invalid' },
])

/**
 * Descobre a gramática de um bloco pela 1ª palavra da info-string. Entende os apelidos do Caderno (`py`, `ts`, `sh`,
 * `postgres`…) e deixa as outras linguagens do CodeMirror (kotlin, ruby…) passarem como foram escritas.
 * `mermaid` e `text` não têm gramática: o bloco fica sem cor, só com a moldura.
 */
export function findCodeLanguage(name: string): LanguageDescription | null {
  const raw = (name ?? '').trim()
  if (!raw) return null
  const id = canonicalLang(raw) ?? raw
  if (id === 'mermaid' || id === 'text') return null
  // Nomes do language-data que não batem com o id do Caderno.
  const alias: Record<string, string> = { sql: 'PostgreSQL', cpp: 'C++', bash: 'Shell', html: 'HTML', toml: 'TOML' }
  return LanguageDescription.matchLanguageName(languages, alias[id] ?? id, true)
}

/** Extensão do tema: liga as classes de cor ao texto de código das notas. */
export const codeTheme = syntaxHighlighting(codeHighlightStyle)
