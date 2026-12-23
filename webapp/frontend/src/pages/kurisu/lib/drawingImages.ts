// Imagens dentro de um desenho. O arquivo fica nos anexos do Caderno e a nota guarda só o caminho, na seção "Embedded
// Files" que o plugin Excalidraw do Obsidian também usa.
import { openAttachment, sendAttachment } from './attachments'

/** Arquivo como o Excalidraw o conhece: os bytes vão numa data URL. */
export interface CanvasFile { id: string; mimeType: string; dataURL: string; created: number }
export type CanvasFiles = Record<string, CanvasFile>

/** Envia a imagem colada no desenho e devolve o caminho do anexo; `null` se não foi (o aviso já apareceu). */
export async function sendDrawingImage(file: CanvasFile): Promise<string | null> {
  const [head, data = ''] = file.dataURL.split(',', 2)
  const text = head.endsWith(';base64') ? atob(data) : decodeURIComponent(data)
  const bytes = Uint8Array.from(text, (c) => c.charCodeAt(0))
  const ext = file.mimeType.split('/')[1]?.replace(/\+.*$/, '') ?? 'png'
  return sendAttachment(new File([bytes], `desenho-${file.id.slice(0, 8)}.${ext}`, { type: file.mimeType }))
}

const asDataUrl = (blob: Blob) => new Promise<string>((resolve, reject) => {
  const reader = new FileReader()
  reader.onload = () => resolve(String(reader.result))
  reader.onerror = () => reject(reader.error)
  reader.readAsDataURL(blob)
})

/** Baixa as imagens que a nota cita. A que não carregar fica de fora: o Excalidraw mostra o lugar dela vazio. */
export async function loadDrawingImages(embedded: Record<string, string>): Promise<CanvasFile[]> {
  const list = await Promise.all(Object.entries(embedded).map(async ([id, path]): Promise<CanvasFile | null> => {
    try {
      const found = await openAttachment(path)
      if (!found) return null
      return { id, mimeType: found.mime, dataURL: await asDataUrl(await (await fetch(found.url)).blob()), created: Date.now() }
    } catch { return null }
  }))
  return list.filter((f): f is CanvasFile => f !== null)
}
