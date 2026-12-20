// Privacidade das telas sensíveis: Diário (Violet) e Finanças (Nami).
//
// Nessas rotas o app bloqueia print/gravação de tela e esconde a prévia no seletor de "apps recentes".
// Nas outras o print funciona normalmente.

/** Primeiro segmento de rota considerado sensível (minúsculo). */
const SENSITIVE_SEGMENTS = ['violet', 'journal', 'nami']

/**
 * A rota é sensível (diário ou finanças)?
 *
 * O React Router casa rotas sem diferenciar maiúsculas e decodifica o caminho (/Violet e /%76iolet
 * abrem o diário), então a checagem faz o mesmo: decodifica o primeiro segmento (sem lançar erro) e
 * compara em minúsculas, mantendo a fronteira de prefixo.
 *
 * @param pathname - Caminho atual (ex.: '/violet', '/nami/contas').
 *
 * @example
 *   isSensitiveRoute('/violet')   // true
 *   isSensitiveRoute('/Violet')   // true
 *   isSensitiveRoute('/violetx')  // false  (não confunde com prefixo parcial)
 */
export function isSensitiveRoute(pathname: string): boolean {
  const first = pathname.split('/')[1] ?? ''
  let seg = first
  try { seg = decodeURIComponent(first) } catch { /* segmento malformado: compara como veio */ }
  return SENSITIVE_SEGMENTS.includes(seg.toLowerCase())
}
