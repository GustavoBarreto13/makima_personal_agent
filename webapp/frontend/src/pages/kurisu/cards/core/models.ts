// Regras puras do editor de modelos (tipos de nota): sem React, sem DOM e sem rede.

interface Saved {
  name: string; kind: string; lang: string | null; css: string; sort_field_idx: number
  fields: { name: string }[]
  templates: { ord: number; name: string; qfmt: string; afmt: string }[]
}
/** `from` é o nome salvo; vazio em um campo novo. */
export interface FieldForm { key: string; from?: string; name: string }
/** `ord` é a posição salva; vazia em um card novo. */
export interface TemplateForm { key: string; ord?: number; name: string; qfmt: string; afmt: string }
export interface ModelForm { name: string; lang: string; css: string; sort: string; fields: FieldForm[]; templates: TemplateForm[] }
export interface ModelChanges {
  name?: string; lang?: string | null; css?: string; sort_field_idx?: number; fields?: string[]
  templates?: { ord?: number; name: string; qfmt: string; afmt: string }[]
}

// As chaves seguem a posição: duas leituras do mesmo modelo dão chaves iguais, e dá para comparar.
export const formOf = (type: Saved): ModelForm => ({
  name: type.name, lang: type.lang ?? '', css: type.css, sort: 'f' + type.sort_field_idx,
  fields: type.fields.map((f, i) => ({ key: 'f' + i, from: f.name, name: f.name })),
  templates: type.templates.map(({ ord, name, qfmt, afmt }) => ({ key: 't' + ord, ord, name, qfmt, afmt })),
})

/** Troca o nome dos campos dentro de `{{...}}`, com filtros e seções. */
export const renameRefs = (text: string, names: Readonly<Record<string, string>>) => text.replace(/\{\{([^{}]+)\}\}/g, (all, tag: string) => {
  const [, head, name] = /^(\s*[#^/]?\s*(?:[^{}]*:)?\s*)([\s\S]*?)\s*$/.exec(tag)!
  return Object.hasOwn(names, name) ? '{{' + head + names[name] + '}}' : all
})
const renames = (fields: FieldForm[]) => Object.fromEntries(fields.flatMap(f => f.from && f.from !== f.name ? [[f.from, f.name]] : []))
const withRefs = (templates: TemplateForm[], names: Record<string, string>) =>
  templates.map(t => ({ ...t, qfmt: renameRefs(t.qfmt, names), afmt: renameRefs(t.afmt, names) }))

const clean = (form: ModelForm): ModelForm => ({ ...form, name: form.name.trim(),
  fields: form.fields.map(f => ({ ...f, name: f.name.trim() })), templates: form.templates.map(t => ({ ...t, name: t.name.trim() })) })
const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b)
const names = (form: ModelForm) => form.fields.map(f => f.name)

/**
 * O próximo pedido para `type` ficar como `form`; vazio quando já está igual. `snapshot` é o que ele deixa salvo.
 * O servidor descobre um campo renomeado pela posição: se ele também mudou de lugar, o renome vai antes, sozinho.
 */
export function nextChange(type: Saved, form: ModelForm): { snapshot: ModelForm; body: ModelChanges } | undefined {
  const base = formOf(type)
  const next = clean(form)
  if (next.fields.some((f, i) => f.from && f.name !== f.from && base.fields[i]?.from !== f.from)) {
    const fields = base.fields.map(b => ({ ...b, name: next.fields.find(f => f.from === b.from)?.name ?? b.name }))
    return { snapshot: { ...base, fields }, body: { fields: fields.map(f => f.name) } }
  }
  const body: ModelChanges = {}
  if (next.name !== base.name) body.name = next.name
  if (next.lang !== base.lang) body.lang = next.lang || null
  if (next.css !== base.css) body.css = next.css
  if (!same(names(next), names(base))) body.fields = names(next)
  const sort = next.fields.findIndex(f => f.key === next.sort)
  if (sort !== type.sort_field_idx) body.sort_field_idx = Math.max(0, sort)
  if (!same(next.templates, base.templates))
    body.templates = withRefs(next.templates, renames(next.fields)).map(({ ord, name, qfmt, afmt }) => ({ ...(ord !== undefined && { ord }), name, qfmt, afmt }))
  return Object.keys(body).length ? { snapshot: next, body } : undefined
}

/** Reescreve `form` como se `snapshot` já estivesse salvo: o que era novo ganha posição e nome de origem. */
export function adopt(form: ModelForm, snapshot: ModelForm): ModelForm {
  const place = (list: { key: string }[], key: string) => list.findIndex(x => x.key === key)
  const key = (old: string) => { const i = place(snapshot.fields, old); return i < 0 ? old : 'f' + i }
  return { ...form, sort: key(form.sort),
    fields: form.fields.map(f => { const i = place(snapshot.fields, f.key); return i < 0 ? f : { key: 'f' + i, from: snapshot.fields[i].name, name: f.name } }),
    templates: withRefs(form.templates, renames(snapshot.fields)).map(t => { const i = place(snapshot.templates, t.key); return i < 0 ? t : { ...t, key: 't' + i, ord: i } }) }
}

/** Junta o que mudou aqui (`base` → `mine`) com o que está salvo agora. `clash` lista o que mudou nos dois lados. */
export function merge(base: ModelForm, saved: ModelForm, mine: ModelForm): { form: ModelForm; clash: string[] } {
  const clash: string[] = []
  function pick<T>(was: T, now: T, here: T, label: string) {
    if (same(here, was) || same(here, now)) return now
    if (!same(was, now)) clash.push(label)
    return here
  }
  let { fields } = mine
  let sort = mine.sort
  if (!same(names(base), names(saved))) {
    // Os campos também mudaram lá: vale a lista de lá, com os renomes e os campos novos daqui.
    const added = mine.fields.filter(f => !f.from && !saved.fields.some(s => s.name === f.name))
    fields = [...saved.fields.map(s => ({ ...s, name: mine.fields.find(f => f.from === s.from)?.name ?? s.name })), ...added]
    const chosen = mine.fields.find(f => f.key === mine.sort)
    const found = fields.find(f => chosen?.from ? f.from === chosen.from : f.key === mine.sort)
    sort = mine.sort === base.sort || !found ? saved.sort : found.key
  } else sort = pick(base.sort, saved.sort, mine.sort, 'Campo que identifica a nota')
  const templates: TemplateForm[] = []
  for (const now of saved.templates) {
    const was = base.templates.find(t => t.key === now.key)
    const here = mine.templates.find(t => t.key === now.key)
    if (was && !here) continue // removido aqui
    if (!was || !here) { templates.push(now); continue }
    const label = `Card “${now.name}”`
    const texts = { name: pick(was.name, now.name, here.name, label), qfmt: pick(was.qfmt, now.qfmt, here.qfmt, label), afmt: pick(was.afmt, now.afmt, here.afmt, label) }
    templates.push({ ...now, ...texts })
  }
  for (const here of mine.templates) {
    if (saved.templates.some(t => t.key === here.key)) continue
    const was = base.templates.find(t => t.key === here.key)
    if (was && same(was, here)) continue // removido lá e intocado aqui
    if (was) clash.push(`Card “${here.name}”`)
    templates.push(was ? { ...here, key: here.key + '+', ord: undefined } : here)
  }
  const form = { fields, sort, templates: templates.length ? templates : saved.templates, name: pick(base.name, saved.name, mine.name, 'Nome'),
    lang: pick(base.lang, saved.lang, mine.lang, 'Idioma'), css: pick(base.css, saved.css, mine.css, 'Estilo') }
  return { form, clash: [...new Set(clash)] }
}

/** O que falta ajustar antes de salvar, ou vazio. */
export function modelProblem(form: ModelForm): string | undefined {
  const { name, fields } = clean(form)
  if (!name) return 'Dê um nome ao modelo.'
  if (fields.some(f => !f.name)) return 'Dê um nome a cada campo.'
  if (fields.some(f => f.from && f.name !== f.from && fields.some(o => o !== f && o.from === f.name)))
    return fields.length === new Set(fields.map(f => f.name)).size ? 'Um campo ficou com o nome antigo de outro. Salve uma troca de cada vez.' : 'Há campos com o mesmo nome.'
  if (new Set(fields.map(f => f.name)).size !== fields.length) return 'Há campos com o mesmo nome.'
}

/** Conteúdo de exemplo da prévia: cada campo mostra o próprio nome. O nome antigo também vale, até salvar o renome. */
export function sampleFields(kind: string, form: ModelForm): Record<string, string> {
  return Object.fromEntries(form.fields.flatMap((f, i) => {
    const text = kind !== 'standard' && !i ? `Um exemplo com {{c1::${f.name}}}` : f.name
    return [f.from, f.name].filter(Boolean).map(name => [name, text])
  }))
}
