import { expect, it } from 'vitest'
import { adopt, formOf, merge, modelProblem, nextChange, renameRefs, sampleFields, type ModelForm } from './models'

const type = {
  id: 7, anki_mid: 1, name: 'Básico', kind: 'standard', lang: null, css: '.card {}', sort_field_idx: 0, note_count: 2, version: 'v1',
  fields: [{ name: 'Frente' }, { name: 'Verso' }],
  templates: [{ ord: 0, name: 'Card 1', qfmt: '{{Frente}}', afmt: '{{FrontSide}}{{Verso}}' }],
}
const form = (change: (f: ModelForm) => void) => { const f = structuredClone(formOf(type)); change(f); return f }

it('sem mudança não há o que gravar, e espaço nas pontas não conta', () => {
  expect(nextChange(type, formOf(type))).toBeUndefined()
  expect(nextChange(type, form(f => { f.name = ' Básico ' }))).toBeUndefined()
})

it('grava só o que mudou, com o ord de cada card', () => {
  expect(nextChange(type, form(f => { f.css = 'b {}' }))?.body).toEqual({ css: 'b {}' })
  const body = nextChange(type, form(f => { f.templates.push({ key: 'x', name: 'Inverso', qfmt: '{{Verso}}', afmt: '' }) }))!.body
  expect(body).toEqual({ templates: [type.templates[0], { name: 'Inverso', qfmt: '{{Verso}}', afmt: '' }] })
})

it('renomear acompanha as referências nos cards que também mudaram', () => {
  const body = nextChange(type, form(f => { f.fields[0].name = 'Termo'; f.templates[0].qfmt = '<b>{{text:Frente}}</b>' }))!.body
  expect(body.fields).toEqual(['Termo', 'Verso'])
  expect(body.templates![0].qfmt).toBe('<b>{{text:Termo}}</b>')
  expect(renameRefs('{{#A}}{{furigana:A}}{{/A}}{{AB}}', { A: 'C' })).toBe('{{#C}}{{furigana:C}}{{/C}}{{AB}}')
})

it('renomear e mudar de lugar vira dois pedidos: o servidor adivinha o renome pela posição', () => {
  const mine = form(f => { f.fields[0].name = 'Termo'; f.fields = [{ key: 'n', name: 'Nota' }, ...f.fields] })
  const first = nextChange(type, mine)!
  expect(first.body).toEqual({ fields: ['Termo', 'Verso'] })
  const saved = { ...type, fields: [{ name: 'Termo' }, { name: 'Verso' }], templates: [{ ...type.templates[0], qfmt: '{{Termo}}' }] }
  const rest = merge(adopt(first.snapshot, first.snapshot), formOf(saved), adopt(mine, first.snapshot))
  expect(rest.clash).toEqual([])
  expect(nextChange(saved, rest.form)!.body).toEqual({ fields: ['Nota', 'Termo', 'Verso'], sort_field_idx: 1 })
})

it('junta a mudança de outro lugar com a daqui e diz o que bateu', () => {
  const base = formOf(type)
  const theirs = formOf({ ...type, css: 'deles', name: 'Deles', fields: [...type.fields, { name: 'Dica' }] })
  const { form: joined, clash } = merge(base, theirs, form(f => { f.css = 'meu'; f.fields[1].name = 'Resposta' }))
  expect(joined.name).toBe('Deles')
  expect(joined.css).toBe('meu')
  expect(joined.fields.map(f => f.name)).toEqual(['Frente', 'Resposta', 'Dica'])
  expect(clash).toEqual(['Estilo'])
})

it('um card editado aqui e removido lá não perde o texto', () => {
  const two = { ...type, templates: [...type.templates, { ord: 1, name: 'Inverso', qfmt: '{{Verso}}', afmt: '' }] }
  const mine = formOf(two)
  mine.templates[1] = { ...mine.templates[1], qfmt: 'novo {{Verso}}' }
  const { form: joined, clash } = merge(formOf(two), formOf(type), mine)
  expect(joined.templates[1]).toMatchObject({ qfmt: 'novo {{Verso}}', ord: undefined })
  expect(clash).toEqual(['Card “Inverso”'])
})

it('explica nomes vazios, repetidos e trocados entre si', () => {
  expect(modelProblem(formOf(type))).toBeUndefined()
  expect(modelProblem(form(f => { f.name = ' ' }))).toMatch(/nome ao modelo/)
  expect(modelProblem(form(f => { f.fields[1].name = '' }))).toMatch(/nome a cada campo/)
  expect(modelProblem(form(f => { f.fields[1].name = 'Frente' }))).toMatch(/mesmo nome/)
  expect(modelProblem(form(f => { f.fields[0].name = 'Verso'; f.fields[1].name = 'Frente' }))).toMatch(/uma troca de cada vez/)
})

it('a prévia preenche cada campo com o próprio nome, também pelo nome antigo', () => {
  expect(sampleFields('standard', form(f => { f.fields[0].name = 'Termo' }))).toEqual({ Frente: 'Termo', Termo: 'Termo', Verso: 'Verso' })
  expect(sampleFields('cloze', formOf(type)).Frente).toContain('{{c1::')
})
