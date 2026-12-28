/** Nome do arquivo no cabeçalho `Content-Disposition` (`filename*` com acentos ou `filename` simples). */
export function attachmentName(header: string | null): string | undefined {
  const encoded = header?.match(/filename\*=utf-8''([^;]+)/i)?.[1]
  if (!encoded) return header?.match(/filename="([^"]+)"/i)?.[1]
  try { return decodeURIComponent(encoded) } catch { return undefined }
}
