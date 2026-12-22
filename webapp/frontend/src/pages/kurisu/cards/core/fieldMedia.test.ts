import { describe, expect, it } from 'vitest'
import { addTag, mediaIn, mediaTag, removeAt, safeName, spoken, speechLangs, splitMedia, undoMedia, withBody } from './fieldMedia'
import { renderCard } from './templates'

const img = '<img src="a.png">'
const sound = '[sound:b.mp3]'

describe('texto e mídia do campo', () => {
  it('separa a mídia do fim e deixa no texto a que está no meio', () => {
    expect(splitMedia('casa\n' + img + sound)).toEqual({ body: 'casa', tail: '\n' + img + sound })
    expect(splitMedia(`veja ${img} aqui`)).toEqual({ body: `veja ${img} aqui`, tail: '' })
    expect(splitMedia(`{{c1::${sound}}}`).tail).toBe('')
  })
  it('digitar não perde a mídia nem as quebras de linha', () => {
    for (const body of ['', 'casa', 'casa ', 'casa\n', 'casa\n\n', '\n']) for (const old of [sound, '\n' + img, 'x' + sound]) {
      const text = withBody(old, body)
      expect(splitMedia(text).body).toBe(body)
      expect(mediaIn(text)).toHaveLength(1)
    }
  })
  it('anexar e remover volta exatamente ao texto de antes', () => {
    for (const text of ['', 'casa', 'casa\n', 'casa ', 'a' + sound]) for (const tag of [img, '[sound:novo.mp3]']) {
      const next = addTag(text, tag)
      expect(splitMedia(next).body).toBe(splitMedia(text).body)
      expect(removeAt(next, mediaIn(next).at(-1)!)).toBe(text)
    }
  })
  it('a imagem fica em linha própria mesmo depois de um áudio', () => {
    const both = addTag('casa' + sound, img)
    expect(both).toBe(`casa${sound}\n${img}`)
    expect(addTag(both, '<img src="c.png">')).toBe(`${both}\n<img src="c.png">`)
    expect(removeAt(both, mediaIn(both)[1])).toBe('casa' + sound)
  })
  it('lista imagem com aspas simples, sem aspas e com outros atributos', () => {
    expect(mediaIn(`<img class="x" src='a b.png'><img src=c.png>${sound}`).map(m => [m.kind, m.name]))
      .toEqual([['image', 'a b.png'], ['image', 'c.png'], ['audio', 'b.mp3']])
  })
  it('desfazer preserva o que foi digitado depois', () => {
    const added = { tag: sound, before: 'casa', after: 'casa' + sound, added: true }
    expect(undoMedia('casa' + sound, added)).toBe('casa')
    expect(undoMedia('casarão' + sound, added)).toBe('casarão')
    const removed = { tag: sound, before: sound + ' meio', after: ' meio', added: false }
    expect(undoMedia(' meio', removed)).toBe(sound + ' meio')
    expect(undoMedia('outro', removed)).toBe('outro' + sound)
  })
})

it('nome de arquivo não quebra a etiqueta nem é recusado pelo servidor', () => {
  expect(safeName('foto [1] "x"..final.PNG', 'image/png')).toBe('foto_1_x.final.PNG')
  expect(safeName('../../a.png', 'image/png')).not.toMatch(/\.\.|\//)
  expect(safeName('', 'image/jpeg')).toBe('midia.jpg')
  expect(safeName('猫.mp3', 'audio/mpeg')).toBe('猫.mp3')
  expect(safeName('a'.repeat(400) + '.png', 'image/png').length).toBeLessThanOrEqual(120)
})
it('monta a etiqueta do Anki pelo tipo que o servidor reconheceu', () => {
  expect(mediaTag({ kind: 'image', filename: 'a.png' })).toBe(img)
  expect(mediaTag({ kind: 'audio', filename: 'b.mp3' })).toBe(sound)
  expect(() => mediaTag({ kind: 'font', filename: 'c.ttf' })).toThrow()
})
it('nome com aspas, colchetes ou sinais não quebra a etiqueta e volta igual na leitura', () => {
  for (const kind of ['image', 'audio'] as const) for (const filename of ['foto "a" [1].png', "d'água.png", 'a>b & c.png', 'x&amp;y.png', 'a%20b.png']) {
    const tag = mediaTag({ kind, filename })
    expect(mediaIn('casa' + tag)).toEqual([{ kind, name: filename, tag, at: 4 }])
    const field = { Frente: tag }
    const card = renderCard({ front: '{{Frente}}', back: '', fields: field })
    expect([...card.images, ...card.sounds]).toEqual([filename])
  }
})
it('a voz lê a resposta da lacuna, sem dica, leitura entre colchetes, HTML ou mídia', () => {
  expect(spoken(`{{c1::{{c2::Tóquio}} é a capital::dica}}<br>${sound}${img}`)).toBe('Tóquio é a capital')
  expect(spoken('食[た]べる')).toBe('食べる')
})
it('oferece só os idiomas que fazem sentido', () => {
  expect(speechLangs('猫', null)).toEqual(['ja'])
  expect(speechLangs('cat', 'ja')).toEqual(['en', 'pt'])
  expect(speechLangs('gato', 'pt-BR')).toEqual(['pt', 'en'])
})
