import { describe, expect, it } from 'vitest'
import { jpegSize, photosToPdf } from './pdf'

/** Só o começo de um JPEG: assinatura, um bloco qualquer e o bloco com o tamanho. */
const jpeg = (w: number, h: number) => new Uint8Array([0xff, 0xd8, 0xff, 0xe0, 0, 4, 1, 1, 0xff, 0xc0, 0, 17, 8, h >> 8, h & 255, w >> 8, w & 255, 3, 0, 0])
const photo = (w: number, h: number) => new File([jpeg(w, h)], 'p.jpg', { type: 'image/jpeg' })

describe('PDF de fotos', () => {
  it('lê o tamanho do JPEG', () => expect(jpegSize(jpeg(1200, 800))).toEqual([1200, 800]))

  it('faz uma página por foto, e o índice aponta para o começo de cada objeto', async () => {
    const pdf = await photosToPdf([photo(800, 1200), photo(1200, 800)], 'Contrato: 1/2')
    expect(pdf.name).toBe('Contrato- 1-2.pdf')
    const raw = new TextDecoder('latin1').decode(await pdf.arrayBuffer())
    expect(raw).toContain('/Count 2')
    expect(raw).toContain('/MediaBox [0 0 842 595]') // a foto deitada ganha folha deitada
    const offsets = [...raw.matchAll(/^(\d{10}) 00000 n /gm)].map((m) => Number(m[1]))
    expect(offsets).toHaveLength(8)
    offsets.forEach((o, i) => expect(raw.slice(o).startsWith(`${i + 1} 0 obj`)).toBe(true))
    expect(raw.slice(Number(/startxref\n(\d+)/.exec(raw)![1])).startsWith('xref')).toBe(true)
  })
})
