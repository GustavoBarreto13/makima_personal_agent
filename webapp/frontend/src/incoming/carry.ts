// Leva um conteúdo recebido até o formulário de outro agente. Fica só na memória, por pouco tempo: endereço e histórico do
// navegador nunca guardam o texto.

export type CarryTo = 'card' | 'place' | 'chat' | 'meal'
export interface Carried { to: CarryTo; text: string; title: string; url?: string; files?: File[] }

const KEEP_MS = 60_000
let held: (Carried & { until: number }) | null = null

/** Guarda o conteúdo para a próxima tela que o esperar. */
export const carry = (item: Carried): void => { held = { ...item, until: Date.now() + KEEP_MS } }

/** Lê o que veio para esta tela, sem apagar (o React pode montar a tela duas vezes). */
export const carried = (to: CarryTo): Carried | null => (held?.to === to && held.until > Date.now() ? held : null)

/** A tela já usou o conteúdo. */
export const dropCarried = (to: CarryTo): void => { if (held?.to === to) held = null }
