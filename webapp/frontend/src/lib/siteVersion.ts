// Versão do site publicado. Os dois valores são preenchidos na montagem do site (`define` no vite.config.ts).

/** Número da versão (package.json). */
export const SITE_VERSION: string = __SITE_VERSION__

/** Quando esta cópia foi montada, no horário de São Paulo ("26/12/2026, 03:10"). Diferencia duas publicações do mesmo número. */
export const SITE_BUILT_AT: string = new Intl.DateTimeFormat('pt-BR', { timeZone: 'America/Sao_Paulo', dateStyle: 'short', timeStyle: 'short' }).format(new Date(__SITE_BUILT_AT__))
