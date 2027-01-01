/** Mensagem de erro legível; o genérico "HTTP 500" não ajuda ninguém, então cai no texto padrão da tela. */
export const reason = (e: unknown, fallback: string): string => (e instanceof Error && e.message && !/^HTTP \d+$/.test(e.message) ? e.message : fallback)
