// SHA-256 do texto, igual ao `content_hash` do servidor (hashlib.sha256 sobre UTF-8, em hexadecimal).
// Serve para o editor prever o hash que o servidor terá depois de uma gravação que ficou na fila offline:
// sem isso, a próxima gravação sairia com o `base_hash` antigo e viraria uma falsa "cópia de conflito".

/** Hash do texto, ou `null` se o navegador não oferece `crypto.subtle` (contexto inseguro). */
export async function sha256Hex(text: string): Promise<string | null> {
  const subtle = globalThis.crypto?.subtle
  if (!subtle) return null
  const digest = await subtle.digest('SHA-256', new TextEncoder().encode(text))
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, '0')).join('')
}
