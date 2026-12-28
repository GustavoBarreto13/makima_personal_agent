// Junta fotos num PDF, no próprio aparelho (spec 099): uma página por foto, sem biblioteca e sem rede.
// Um PDF aceita a foto JPEG como ela é; só é preciso descrever as páginas em volta.

/** Folha A4 em pontos (1/72 de polegada). */
const A4 = [595, 842] as const

/** Largura e altura de um JPEG, lidas do começo do arquivo. */
export function jpegSize(b: Uint8Array): [number, number] {
  for (let i = 2; i + 9 < b.length;) {
    const kind = b[i + 1]
    // C0 a CF descrevem a imagem, menos C4, C8 e CC, que são outra coisa.
    if (kind >= 0xc0 && kind <= 0xcf && ![0xc4, 0xc8, 0xcc].includes(kind)) return [(b[i + 7] << 8) | b[i + 8], (b[i + 5] << 8) | b[i + 6]]
    i += 2 + ((b[i + 2] << 8) | b[i + 3])
  }
  throw new Error('Não consegui ler uma das fotos.')
}

/**
 * Monta o PDF. As fotos precisam ser JPEG (é o que `cleanImage` devolve).
 *
 * @example
 *   const pdf = await photosToPdf([foto1, foto2], 'Contrato')
 */
export async function photosToPdf(photos: File[], name: string): Promise<File> {
  const text = new TextEncoder()
  const parts: Uint8Array<ArrayBuffer>[] = []
  const starts: number[] = [] // onde cada objeto começa: o índice do fim do arquivo precisa disso
  let at = 0
  const push = (p: string | Uint8Array<ArrayBuffer>) => { const b = typeof p === 'string' ? text.encode(p) : p; parts.push(b as Uint8Array<ArrayBuffer>); at += b.length }
  const object = (body: () => void) => { starts.push(at); push(`${starts.length} 0 obj\n`); body(); push('\nendobj\n') }
  const pageId = (i: number) => 3 + i * 3

  push('%PDF-1.4\n')
  object(() => push('<< /Type /Catalog /Pages 2 0 R >>'))
  object(() => push(`<< /Type /Pages /Count ${photos.length} /Kids [${photos.map((_, i) => `${pageId(i)} 0 R`).join(' ')}] >>`))
  for (const [i, photo] of photos.entries()) {
    const bytes = new Uint8Array(await photo.arrayBuffer())
    const [w, h] = jpegSize(bytes)
    // Foto deitada pede folha deitada. Ela ocupa o máximo da folha sem deformar.
    const [pw, ph] = w > h ? [A4[1], A4[0]] : A4
    const scale = Math.min(pw / w, ph / h)
    const [dw, dh] = [w * scale, h * scale]
    const draw = `q ${dw.toFixed(2)} 0 0 ${dh.toFixed(2)} ${((pw - dw) / 2).toFixed(2)} ${((ph - dh) / 2).toFixed(2)} cm /F Do Q`
    object(() => push(`<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${pw} ${ph}] /Resources << /XObject << /F ${pageId(i) + 2} 0 R >> >> /Contents ${pageId(i) + 1} 0 R >>`))
    object(() => push(`<< /Length ${draw.length} >>\nstream\n${draw}\nendstream`))
    object(() => {
      push(`<< /Type /XObject /Subtype /Image /Width ${w} /Height ${h} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${bytes.length} >>\nstream\n`)
      push(bytes)
      push('\nendstream')
    })
  }
  const index = at
  push(`xref\n0 ${starts.length + 1}\n0000000000 65535 f \n${starts.map((s) => `${String(s).padStart(10, '0')} 00000 n \n`).join('')}`)
  push(`trailer\n<< /Size ${starts.length + 1} /Root 1 0 R >>\nstartxref\n${index}\n%%EOF\n`)
  return new File(parts, `${name.replace(/[\\/:*?"<>|]/g, '-').trim() || 'Documento'}.pdf`, { type: 'application/pdf' })
}
