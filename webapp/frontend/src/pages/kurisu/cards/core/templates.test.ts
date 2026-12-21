import { expect, it } from 'vitest'
import golden from '../../../../../../../tests/fixtures/templates_golden.json'
import { fontFaces, renderCard, typeDiff } from './templates'

function strings(values: Record<string, string | undefined>) {
  return Object.fromEntries(Object.entries(values).filter((entry): entry is [string, string] => entry[1] !== undefined))
}

it.each(golden.cases)('$id', ({ qfmt, afmt, fields, options, expected }) => {
  const result = renderCard({
    front: qfmt, back: afmt, fields: strings(fields),
    cloze: options.cloze_ord, typed: options.typed_answer,
    css: options.css, mediaFonts: strings(options.media_fonts ?? {}), lang: options.lang,
  })
  expect({
    front_html: result.htmlFront, back_html: result.htmlBack,
    sounds_front: result.soundsFront, sounds_back: result.soundsBack,
    images: result.images, sounds: result.sounds, lang: result.lang, font_face_css: result.fontFaceCss,
  }).toEqual(expected)
})

it.each(golden.error_cases)('$id', ({ qfmt, afmt, fields }) => {
  expect(() => renderCard({ front: qfmt, back: afmt, fields: strings(fields) })).toThrow(/Seção|Fechamento/)
})

it('equilibra seções repetidas e mantém o Mustache dentro do valor literal', () => {
  const front = '{{#A}}{{#A}}{{^C}}{{A}}{{/C}}{{/A}}{{/A}}'
  expect(renderCard({ front, back: '{{FrontSide}}', fields: { A: '{{B}}', B: 'x' } }).htmlBack).toBe('{{B}}')
})

it('realinha caracteres, normaliza acentos e escapa a entrada', () => {
  const diff = typeDiff('<e\u0301日', 'é本日')
  expect(diff).toContain('<span class="typeBad">&lt;</span>')
  expect(diff).toContain('<span class="typeMissed">本</span><span class="typeGood">日</span>')
})

it('reconhece lang explícito no HTML', () => {
  expect(renderCard({ front: '<p lang="ja">go</p>', back: '', fields: {} }).lang).toBe('ja')
})

it('gera os quatro formatos locais e ignora caminhos e nomes inválidos', () => {
  const files = ['_A.woff2', '_B.woff', '_C.ttf', '_明朝.otf', '_../E.ttf', '_x");.woff']
  const css = fontFaces(Object.fromEntries(files.map(file => [file, ''])))
  expect(css.match(/@font-face/g)).toHaveLength(4)
  expect(css).toContain('format("opentype")')
})
