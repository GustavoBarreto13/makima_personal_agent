// Transforma qualquer falha numa frase que a pessoa entende.

import { ApiError } from '../../../lib/api'

/**
 * Mensagem pronta para mostrar. O servidor já manda frases em português; "HTTP 500" e queda de rede
 * não dizem nada a quem usa, então viram a frase `reserva`.
 */
export function friendly(e: unknown, reserva: string): string {
  return e instanceof ApiError && !/^HTTP \d+$/.test(e.message) ? e.message : reserva
}

/** O servidor recusou de vez (409 "já resolvida", 404…)? Tentar de novo não muda nada. */
export function isRefused(e: unknown): boolean {
  if (!(e instanceof ApiError)) return false
  // 401/403 = sessão vencida, 408/429 = espere um pouco: nesses casos vale tentar outra vez.
  return e.status >= 400 && e.status < 500 && ![401, 403, 408, 429].includes(e.status)
}
