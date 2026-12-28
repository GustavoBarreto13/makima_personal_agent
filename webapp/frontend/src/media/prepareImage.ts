// Prepara uma foto antes de sair do aparelho (spec 099, FR-028): tamanho razoável e sem o local gravado pela câmera.
// Redesenhar a imagem é o que garante isso: a cópia nova só tem os pontos, e já na posição certa. A original não muda.

/** Lado maior da foto enviada. Dá para ler um documento e fica bem menor que a original. */
const MAX_SIDE = 2560
const QUALITY = 0.85

/** Um PNG quase nunca tem dados da câmera, e virar JPEG estragaria um recorte de tela. Este bloco diz quando tem. */
async function pngHasExif(file: File): Promise<boolean> {
  return new TextDecoder('latin1').decode(await file.slice(0, 64 * 1024).arrayBuffer()).includes('eXIf')
}

/**
 * Devolve a cópia pronta para envio.
 *
 * GIF, PNG comum e o que não é imagem passam como estão. Se a foto não puder ser redesenhada, falha com uma frase para a
 * tela: mandar a original levaria o local junto.
 *
 * @param maxSide - Lado maior da cópia, em pontos.
 * @param alwaysJpeg - Exige JPEG, o formato que o PDF aceita.
 *
 * @example
 *   const limpa = await cleanImage(foto) // "Foto.jpg", sem local
 */
export async function cleanImage(file: File, maxSide = MAX_SIDE, alwaysJpeg = false): Promise<File> {
  if (!alwaysJpeg && (!file.type.startsWith('image/') || /gif|svg/.test(file.type))) return file
  if (!alwaysJpeg && file.type === 'image/png' && !(await pngHasExif(file))) return file
  let bitmap: ImageBitmap | undefined
  try {
    // `from-image`: a posição certa também mora nos dados que vão sair.
    bitmap = await createImageBitmap(file, { imageOrientation: 'from-image' })
    const scale = Math.min(1, maxSide / Math.max(bitmap.width, bitmap.height))
    const canvas = document.createElement('canvas')
    canvas.width = Math.round(bitmap.width * scale)
    canvas.height = Math.round(bitmap.height * scale)
    const pen = canvas.getContext('2d')!
    // Parte transparente viraria preta em JPEG.
    pen.fillStyle = '#fff'
    pen.fillRect(0, 0, canvas.width, canvas.height)
    pen.drawImage(bitmap, 0, 0, canvas.width, canvas.height)
    const blob = await new Promise<Blob | null>((ok) => canvas.toBlob(ok, 'image/jpeg', QUALITY))
    if (!blob) throw new Error()
    return new File([blob], `${file.name.replace(/\.[^.]+$/, '') || 'Foto'}.jpg`, { type: 'image/jpeg' })
  } catch {
    throw new Error('Não consegui preparar esta foto. Tente outra, ou tire um recorte dela.')
  } finally { bitmap?.close() }
}
