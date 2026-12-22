// @vitest-environment jsdom
import { describe, expect, it } from 'vitest'
import { adopt, boxOf, cardNumbers, clashesOf, drawOcclusion, grouped, hideMasks, mergeDrawing, moved, numbered, resized, ungrouped, wire, type Drawing, type Occlusion } from './occlusion'

const rect = { shape: 'rect' as const, left: 0.1, top: 0.2, width: 0.3, height: 0.1 }
const oval = { shape: 'ellipse' as const, left: 0.5, top: 0.5, rx: 0.1, ry: 0.05 }
const io: Occlusion = { mode: 'hide_all', image: 'mapa 1.png', field: 'Occlusion', image_field: 'Image', masks: [{ ...rect, ord: 1 }, { ...oval, ord: 2, extra: { angle: '15' } }] }

describe('desenho no estudo', () => {
  const html = '<div class="io-image"><img src="mapa%201.png"></div>'
  const states = (over: Partial<Occlusion>, ord: number, back: boolean) =>
    Array.from(drawOcclusion(html, { ...io, ...over }, ord, back).matchAll(/data-mask="(\w+)"/g), m => m[1]).sort()
  it('Hide All cobre todas e pergunta uma; o verso revela só a perguntada', () => {
    expect(states({}, 0, false)).toEqual(['asked', 'covered'])
    expect(states({}, 0, true)).toEqual(['answer', 'covered'])
  })
  it('Hide One cobre só a perguntada', () => {
    expect(states({ mode: 'hide_one' }, 1, false)).toEqual(['asked'])
    expect(states({ mode: 'hide_one' }, 1, true)).toEqual(['answer'])
  })
  it('o grupo inteiro é perguntado junto', () => {
    expect(states({ masks: io.masks.map(m => ({ ...m, ord: 3 })) }, 2, false)).toEqual(['asked', 'asked'])
  })
  it('posiciona em porcentagem, gira como no Anki e escapa o rótulo', () => {
    const out = drawOcclusion(html, { ...io, masks: [...io.masks, { shape: 'text', ord: 0, left: 0.4, top: 0.4, text: '<b onclick=x>', extra: { fs: '.1', scale: '2' } },
      { shape: 'polygon', ord: 4, points: [[0.1, 0.1], [0.2, 0.1], [0.2, 0.3]] }] }, 0, false)
    expect(out).toContain('left:10%;top:20%;width:30%;height:10%')
    expect(out).toContain('left:50%;top:50%;width:20%;height:10%;transform:rotate(15deg)')
    expect(out).toContain('&lt;b onclick=x&gt;')
    expect(out).toContain('font-size:20cqh')
    expect(out).toContain('points="0.1,0.1 0.2,0.1 0.2,0.3"')
  })
  it('tira o script e a tela de desenho do modelo do Anki, e esconde o código das máscaras', () => {
    const anki = `<div id="err"></div>${html}<canvas id="image-occlusion-canvas"></canvas><script>let a=1</script><script>try{anki.imageOcclusion.setup()}catch(e){}</script><button id="toggle">Toggle</button>`
    const out = drawOcclusion(anki, io, 0, false)
    expect(out).not.toMatch(/imageOcclusion|<canvas|Toggle/)
    expect(out).toContain('let a=1')
    expect(hideMasks('{{c1::image-occlusion:rect:left=.1:oi=1}}<br>{{c2::texto}}')).toBe('<!--io-->{{c2::texto}}')
  })
  it('máscara ou imagem que não dá para desenhar vira um aviso, não um card mudo', () => {
    expect(drawOcclusion(html, io, 8, false)).toContain('não pôde ser desenhada')
    expect(drawOcclusion('<p>x</p>', io, 0, false)).toContain('não pôde ser desenhada')
  })
})

const start: Drawing = { mode: 'hide_all', image: 'a.png', masks: numbered(io.masks) }
const fresh = (key: string, more = {}) => ({ ...rect, key, ...more })

describe('edição', () => {
  it('move sem sair da imagem e redimensiona com tamanho mínimo', () => {
    expect(boxOf(moved(rect, 5, -5))).toEqual({ left: 0.7, top: 0, width: 0.3, height: 0.1 })
    expect(moved({ shape: 'polygon', points: [[0, 0], [0.2, 0], [0.2, 0.2]] }, 0.1, 0.1).points).toEqual([[0.1, 0.1], [0.3, 0.1], [0.3, 0.3]])
    expect(resized(oval, 0.1, 0.1)).toMatchObject({ left: 0.5, top: 0.5, rx: 0.15, ry: 0.1 })
    expect(boxOf(resized(rect, -9, 9))).toMatchObject({ width: 0.01, height: 0.8 })
  })
  it('agrupar usa o menor card existente; separar mantém o card na primeira', () => {
    const [a, b] = start.masks
    const joined = grouped([...start.masks, fresh('n')], [b.key, 'n'], 'g')
    expect(joined.map(m => m.ord)).toEqual([1, 2, 2])
    expect([...cardNumbers(joined).values()]).toEqual([1, 2, 2])
    expect(ungrouped(joined, ['n']).map(m => m.ord)).toEqual([1, 2, undefined])
    expect(grouped(start.masks, [a.key, b.key], 'g').map(m => m.ord)).toEqual([1, 1])
  })
})

describe('envio', () => {
  it('máscara nova vai sem ord e sem os dados da tela; a existente volta com o dela', () => {
    expect(wire([...start.masks, fresh('n')], false)).toEqual({ keys: [start.masks[0].key, start.masks[1].key, 'n'], held: false, masks: [...io.masks, rect] })
  })
  it('nota nova com grupo: numera todas', () => {
    expect(wire([fresh('a'), fresh('b', { group: 'g' }), fresh('c', { group: 'g' })], true).masks.map(m => m.ord)).toEqual([1, 2, 2])
  })
  it('grupo só de máscaras novas em nota existente: a primeira ganha o número e as outras vão depois com ele', () => {
    const masks = [...start.masks, fresh('b', { group: 'g' }), fresh('c', { group: 'g' })]
    const first = wire(masks, false)
    expect([first.keys.at(-1), first.held]).toEqual(['b', true])
    const next = adopt(masks, first.keys, [...io.masks, { ...rect, ord: 7 }])
    expect(wire(next, false)).toMatchObject({ held: false, masks: [{ ord: 1 }, { ord: 2 }, { ord: 7 }, { ord: 7 }] })
  })
})

describe('juntar duas versões', () => {
  const change = (d: Drawing, i: number, left: number): Drawing => ({ ...d, masks: d.masks.map((m, n) => n === i ? { ...m, left } : m) })
  it('vale o que a pessoa mudou; o resto vem do servidor', () => {
    const mine = { ...change(start, 0, 0.4), masks: [...change(start, 0, 0.4).masks, fresh('n')] }
    const out = mergeDrawing({ ...change(start, 1, 0.9), mode: 'hide_one' }, start, mine)
    expect(out.masks.map(m => m.left)).toEqual([0.4, 0.9, 0.1])
    expect(out.mode).toBe('hide_one')
  })
  it('máscara apagada em outro lugar: some se intocada, vira nova se a pessoa mexeu nela', () => {
    const theirs = { ...start, masks: start.masks.slice(0, 1) }
    expect(mergeDrawing(theirs, start, change(start, 0, 0.4)).masks).toHaveLength(1)
    const out = mergeDrawing(theirs, start, change(start, 1, 0.4)).masks
    expect([out.length, out[1].ord]).toEqual([2, undefined])
  })
  it('a máscara nova que já chegou ao servidor não entra em dobro', () => {
    const theirs = { ...start, masks: numbered([...io.masks, { ...rect, left: 0.6, ord: 3 }]) }
    expect(mergeDrawing(theirs, start, { ...start, masks: [...start.masks, fresh('n', { left: 0.6 })] }).masks).toHaveLength(3)
  })
  it('diz o que mudou nos dois lados', () => {
    expect(clashesOf(change(start, 0, 0.9), start, change(start, 0, 0.4))).toEqual(['Máscaras'])
    expect(clashesOf(change(start, 1, 0.9), start, change(start, 0, 0.4))).toEqual([])
  })
})
