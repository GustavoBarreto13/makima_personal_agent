import { describe, expect, it } from 'vitest'
import { cardOrds, carryFields, fromHtml, toHtml, wrapCloze } from './editor'

const basic = { kind: 'standard', fields: [{ name: 'Frente' }, { name: 'Verso' }],
  templates: [{ ord: 0, name: 'Ida', qfmt: '{{Frente}}', afmt: '{{Verso}}' }, { ord: 1, name: 'Volta', qfmt: '{{#Verso}}{{Verso}}{{/Verso}}', afmt: '{{Frente}}' }] }

describe('lacunas (Cloze)', () => {
  it('envolve a seleção com o próximo número e deixa os espaços de fora', () => {
    expect(wrapCloze('a {{c1::b}} capital é ', 11, 20)).toEqual({ from: 12, to: 19, text: '{{c2::capital}}', caret: 27 })
  })
  it('sem seleção abre uma lacuna vazia com o cursor dentro', () => {
    expect(wrapCloze('ab', 1, 1)).toEqual({ from: 1, to: 1, text: '{{c1::}}', caret: 7 })
  })
})

describe('texto do editor e HTML do Anki', () => {
  it('quebra de linha vai e volta como <br>', () => {
    expect(toHtml('um\ndois')).toBe('um<br>dois')
    expect(fromHtml('um<br />dois\ntrês')).toBe('um\ndois três')
  })
  it('não mexe em blocos em que a quebra tem outro sentido', () => {
    const html = '<pre>a\nb</pre>'
    expect(toHtml(fromHtml(html))).toBe(html)
  })
})

describe('cards que a nota gera', () => {
  it('um por modelo cuja frente tem texto', () => {
    expect(cardOrds(basic, { Frente: 'x', Verso: '' })).toEqual([0])
    expect(cardOrds(basic, { Frente: 'x', Verso: 'y' })).toEqual([0, 1])
    expect(cardOrds(basic, { Frente: '<br>', Verso: ' ' })).toEqual([])
  })
  it('um por número de lacuna', () => {
    expect(cardOrds({ ...basic, kind: 'cloze' }, { Texto: '{{c3::a}} {{c1::b}} {{c3::c}}' })).toEqual([0, 2])
  })
})

it('trocar o tipo leva o texto pela posição e guarda o que não coube', () => {
  const to = { ...basic, fields: [{ name: 'Texto' }] }
  expect(carryFields(basic, to, { Frente: 'a', Verso: 'b' })).toEqual({ Frente: 'a', Verso: 'b', Texto: 'a' })
  expect(carryFields(basic, to, { Frente: 'a', Texto: 'já tinha' }).Texto).toBe('já tinha')
})

it('frente só com imagem ou áudio também gera card, como no servidor', () => {
  const type = { kind: 'standard', fields: [{ name: 'Frente' }], templates: [{ ord: 0, qfmt: '{{Frente}}' }] }
  expect(cardOrds(type, { Frente: '<img src="gato.png">' })).toEqual([0])
  expect(cardOrds(type, { Frente: '[sound:neko.mp3]' })).toEqual([0])
  expect(cardOrds(type, { Frente: '<b></b>&nbsp;' })).toEqual([])
})
