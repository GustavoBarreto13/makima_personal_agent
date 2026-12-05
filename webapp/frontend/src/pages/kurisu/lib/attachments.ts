// Anexos do Caderno (spec 080, fatia 4): enviar o arquivo colado/arrastado e abrir o que `![[anexos/…]]` cita.
// O `<img>` não manda o bearer do app Android, então o arquivo é baixado com `authFetch` e exibido por um blob URL,
// guardado em cache por caminho (o conteúdo de um anexo nunca muda, então o cache não envelhece).

import { toast } from '../../../design/headless/toast'
import type { AttachmentView } from '../../../design/ui/note-editor'
import { kurisuApi } from '../kurisuApi'

export const MAX_ATTACHMENT_BYTES = 20 * 1024 * 1024
const ACCEPTED = /^(image\/(png|jpeg|gif|webp|avif)|application\/pdf)$/

const cache = new Map<string, Promise<AttachmentView | null>>()

/** Abre um anexo pelo caminho do texto (`anexos/foto.png`). `null` quando não existe ou não carregou (o editor mostra o aviso). */
export function openAttachment(path: string): Promise<AttachmentView | null> {
  const key = path.trim().toLowerCase()
  let hit = cache.get(key)
  if (!hit) {
    hit = kurisuApi.attachmentBlob(path.trim()).then(
      (blob) => ({ url: URL.createObjectURL(blob), mime: blob.type || 'application/octet-stream', name: path.trim().split('/').pop() ?? path }),
      () => { cache.delete(key); return null },
    )
    cache.set(key, hit)
  }
  return hit
}

/** O arquivo vale a pena enviar? Devolve o motivo em português, ou `null` se pode seguir (o servidor confere de novo pelos bytes). */
export function attachmentProblem(file: Pick<File, 'type' | 'size' | 'name'>): string | null {
  if (file.size === 0) return 'O arquivo está vazio.'
  if (file.size > MAX_ATTACHMENT_BYTES) return `“${file.name}” passa do limite de 20 MB.`
  if (file.type && !ACCEPTED.test(file.type)) return `“${file.name}” não é aceito. Use imagem (PNG, JPG, GIF, WebP, AVIF) ou PDF.`
  return null
}

/** Envia um arquivo colado/arrastado e devolve o caminho para o texto; a nota não muda se der erro (aviso em tela). */
export async function sendAttachment(file: File): Promise<string | null> {
  const problem = attachmentProblem(file)
  if (problem) { toast(problem, { tone: 'error' }); return null }
  try {
    const a = await kurisuApi.uploadAttachment(file)
    // O arquivo recém-enviado já está na mão: pré-aquece o cache para o embed não baixar de novo.
    cache.set(a.path.toLowerCase(), Promise.resolve({ url: URL.createObjectURL(file), mime: a.mime, name: a.path.split('/').pop() ?? a.path }))
    return a.path
  } catch (e) {
    toast(e instanceof Error && e.message && !/^HTTP \d+$/.test(e.message) ? e.message : 'Não foi possível enviar o arquivo agora. Tente de novo.', { tone: 'error' })
    return null
  }
}
