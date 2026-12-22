import { describe, expect, it } from 'vitest'
import { compare, readable, shorten, type Part } from './diff'

const side = (parts: Part[], hidden: Part['kind']) => parts.filter(p => p.kind !== hidden).map(p => p.text).join('')
const marked = (parts: Part[], kind: Part['kind']) => parts.filter(p => p.kind === kind).map(p => p.text)

describe('compare: o que saiu e o que entrou', () => {
  it('marca só as palavras que mudaram', () => {
    const parts = compare('o gato dorme aqui', 'o cachorro dorme aqui')
    expect(marked(parts, 'out')).toEqual(['gato'])
    expect(marked(parts, 'in')).toEqual(['cachorro'])
  })
  it.each([
    ['', 'texto novo'], ['texto antigo', ''], ['igual', 'igual'], ['a b c', 'c b a'], ['linha 1\nlinha 2', 'linha 1\n\nlinha 2 '],
    ['{{Frente}}<hr>{{Verso}}', '{{Frente}}<br>{{Verso}}'], ['猫がいる', '犬がいる'], ['👍🏽 ok', '👎 ok'],
  ])('os dois lados continuam completos: %j → %j', (before, after) => {
    const parts = compare(before, after)
    expect(side(parts, 'in')).toBe(before)
    expect(side(parts, 'out')).toBe(after)
  })
  it('texto japonês, sem espaços, marca só o trecho trocado', () => {
    expect(marked(compare('猫がいる', '犬がいる'), 'in')).toEqual(['犬'])
  })
  it('texto enorme e todo diferente responde rápido, sem perder nada', () => {
    const before = Array.from({ length: 20000 }, (_, i) => 'a' + i).join(' ')
    const after = Array.from({ length: 20000 }, (_, i) => 'b' + i).join(' ')
    const start = performance.now()
    const parts = compare(before, after)
    expect(performance.now() - start).toBeLessThan(1500)
    expect(side(parts, 'in')).toBe(before)
    expect(side(parts, 'out')).toBe(after)
  })
})

describe('readable: o conteúdo como texto', () => {
  it('troca <br> por quebra de linha e mantém as outras etiquetas à vista', () => {
    expect(readable({ tipo: 'campo', antes: 'a<br>b', depois: '<img src=x onerror=alert(1)>' })).toEqual({ before: 'a\nb', after: '<img src=x onerror=alert(1)>' })
  })
  it('mostra o HTML original quando a leitura simples esconderia a mudança', () => {
    expect(readable({ tipo: 'campo', antes: 'a<br>b', depois: 'a<br />b' })).toEqual({ before: 'a<br>b', after: 'a<br />b' })
  })
  it('formatação comum vira texto legível, e o original fica à mão', () => {
    const antes = '<div><b>casa</b>&nbsp;&amp; lar</div>'
    const depois = '<div><b>casa</b></div><ul><li>uma</li><li>duas</li></ul>'
    expect(readable({ tipo: 'campo', antes, depois })).toEqual({ before: 'casa & lar', after: 'casa\numa\nduas', source: { before: antes, after: depois } })
  })
  it('leitura, imagem e áudio continuam compreensíveis', () => {
    expect(readable({ tipo: 'campo', antes: '', depois: '<ruby>猫<rt>ねこ</rt></ruby><img src="gato.png">[sound:neko.mp3]' }).after).toBe('猫[ねこ] [imagem: gato.png] [áudio: neko.mp3]')
  })
  it('só a formatação mudou: mostra o original, para a mudança não sumir', () => {
    expect(readable({ tipo: 'campo', antes: 'casa', depois: '<b>casa</b>' })).toEqual({ before: 'casa', after: '<b>casa</b>' })
  })
  it.each(['<script>x()</script>', '<b onclick="x()">oi</b>', '<iframe src="//x"></iframe>', '<a href="javascript:x()">oi</a>', '<img src=a.png onerror=x()>'])('o que pode agir nunca é escondido: %s', html => {
    expect(readable({ tipo: 'campo', antes: '', depois: html }).after).toBe(html)
  })
  it('modelo e CSS ficam como são; etiquetas viram uma lista; nulo é vazio', () => {
    expect(readable({ tipo: 'template', antes: 'a<br>', depois: null })).toEqual({ before: 'a<br>', after: '' })
    expect(readable({ tipo: 'tags', antes: [], depois: ['n5', 'verbo'] })).toEqual({ before: '', after: 'n5 verbo' })
  })
})

describe('shorten: só o miolo igual e longo sai de cena', () => {
  it('guarda o começo e o fim perto da mudança', () => {
    const same = 'x'.repeat(100) + 'MEIO' + 'y'.repeat(300)
    const parts = shorten([{ kind: 'in', text: 'novo' }, { kind: 'same', text: same }, { kind: 'out', text: 'velho' }])
    expect(parts.map(p => p.kind)).toEqual(['in', 'same', 'gap', 'same', 'out'])
    expect(same.startsWith(parts[1].text)).toBe(true)
    expect(same.endsWith(parts[3].text)).toBe(true)
  })
  it('nunca encurta o que mudou, nem um trecho igual curto', () => {
    const parts: Part[] = [{ kind: 'same', text: 'curto ' }, { kind: 'in', text: 'z'.repeat(5000) }]
    expect(shorten(parts)).toEqual(parts)
  })
})
