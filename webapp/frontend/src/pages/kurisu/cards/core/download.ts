/** Nome do arquivo no cabeçalho `Content-Disposition` (`filename*` com acentos ou `filename` simples). */
export function attachmentName(header: string | null): string | undefined {
  const encoded = header?.match(/filename\*=utf-8''([^;]+)/i)?.[1]
  if (!encoded) return header?.match(/filename="([^"]+)"/i)?.[1]
  try { return decodeURIComponent(encoded) } catch { return undefined }
}

/** Salva um arquivo no aparelho, como um download comum. */
export function saveFile(blob: Blob, name: string) {
  const link = document.createElement('a')
  link.href = URL.createObjectURL(blob)
  link.download = name
  link.click()
  // O navegador lê o arquivo depois do clique: soltar o endereço na hora cancelaria um download grande.
  setTimeout(() => URL.revokeObjectURL(link.href), 60_000)
}
