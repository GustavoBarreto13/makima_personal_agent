// Regras puras do editor de notas: sem React, sem DOM e sem rede.

interface Shape {
  kind: string
  fields: { name: string }[]
  templates: { ord: number; qfmt: string }[]
}
type Fields = Readonly<Record<string, string>>

/**
 * Calcula a lacuna `{{cN::...}}` para um trecho selecionado. O número é o próximo livre no campo.
 * Devolve o que trocar (from, to, text) e onde deixar o cursor.
 */
export function wrapCloze(value: string, start: number, end: number) {
  const picked = value.slice(start, end)
  const inner = picked.trim()
  // Os espaços das pontas ficam fora da lacuna: um duplo clique costuma levar o espaço junto.
  const from = inner ? start + picked.indexOf(inner) : start
  const to = inner ? from + inner.length : end
  const next = Math.max(0, ...Array.from(value.matchAll(/\{\{c(\d+)::/g), m => +m[1])) + 1
  const open = `{{c${next}::`
  return { from, to, text: open + inner + '}}', caret: from + open.length + (inner ? inner.length + 2 : 0) }
}

// Nestes blocos a quebra de linha tem outro sentido (ou nenhum): o texto fica exatamente como está.
const literal = /<(pre|script|style|table|ul|ol)\b/i

/** Texto do editor → HTML do campo. A quebra digitada vira <br>, senão sumiria no card. */
export const toHtml = (text: string) => literal.test(text) ? text : text.replace(/\r?\n/g, '<br>')

/** HTML do campo → texto do editor. */
export const fromHtml = (html: string) => literal.test(html) ? html
  : html.replace(/\r?\n/g, ' ').replace(/<br\s*\/?>/gi, '\n')

// Imagem ou áudio também contam: há cards com a frente só de mídia.
const media = /<img\b[^>]*\bsrc\s*=|\[sound:[^\]]+\]/i
const filled = (html = '') => media.test(html) || !!html.replace(/<[^>]*>/g, ' ').replace(/&nbsp;/g, ' ').trim()

/** Posições dos cards que a nota gera. É a mesma regra do servidor (`_card_ords`). */
export function cardOrds(type: Shape, fields: Fields): number[] {
  if (type.kind !== 'standard') {
    const numbers = Object.values(fields).flatMap(v => Array.from(v.matchAll(/\{\{c(\d+)::/g), m => +m[1]))
    return [...new Set(numbers)].filter(n => n > 0).sort((a, b) => a - b).map(n => n - 1)
  }
  const names = new Set(type.fields.map(f => f.name))
  return type.templates.filter(t => {
    const used = Array.from(t.qfmt.matchAll(/\{\{([^{}]+)\}\}/g), m => m[1].trim().replace(/^[#^/]+/, '').split(':').pop()!.trim())
      .filter(name => names.has(name))
    return !used.length || used.some(name => filled(fields[name]))
  }).map(t => t.ord)
}

/** Troca de tipo: o texto acompanha a posição do campo. O que não couber continua guardado pelo nome antigo. */
export function carryFields(from: Shape, to: Shape, fields: Fields): Record<string, string> {
  const next = { ...fields }
  to.fields.forEach(({ name }, i) => {
    if (!next[name]) next[name] = fields[from.fields[i]?.name] ?? ''
  })
  return next
}
