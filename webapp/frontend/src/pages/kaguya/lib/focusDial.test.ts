import { describe, expect, it } from 'vitest'
import { at, slices } from './focusDial'

// O disco mostra o tempo que FALTA, sempre na escala de uma hora. Errar aqui faz o timer mentir.
describe('disco do foco', () => {
  it('15 minutos pintam um quarto do disco, no sentido horário: a cor termina no lado direito', () => {
    const s = slices(15)
    expect(s.map((x) => [x.from, x.to])).toEqual([[0, 10], [10, 15]])
    const [x, y] = at(15, 80)
    expect([Math.round(x), Math.round(y)]).toEqual([180, 100])
  })
  it('nada pintado no fim; cheio, sem passar da volta, com mais de uma hora', () => {
    expect(slices(0)).toEqual([])
    expect(slices(90).at(-1)!.to).toBe(60)
    expect(slices(90, 'azul')).toEqual([{ from: 0, to: 60, color: 'azul' }])
  })
})
