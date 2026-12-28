// Datas escritas para gente, nas telas do uso sem internet.

const DAY = new Intl.DateTimeFormat('pt-BR', { timeZone: 'America/Sao_Paulo', day: 'numeric', month: 'long' })
const CLOCK = new Intl.DateTimeFormat('pt-BR', { timeZone: 'America/Sao_Paulo', hour: '2-digit', minute: '2-digit' })
const KEY = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Sao_Paulo' })

/** "27 de dezembro", a partir de AAAA-MM-DD. */
export function formatDay(iso: string): string {
  const [y, m, d] = iso.split('-').map(Number)
  return DAY.format(new Date(Date.UTC(y, m - 1, d, 15))) // meio-dia em São Paulo: longe de qualquer virada
}

/** "de hoje às 14:20", "de ontem às 09:00" ou "de 20 de dezembro". */
export function copyFrom(at: number, now = Date.now()): string {
  const day = KEY.format(at)
  if (day === KEY.format(now)) return `de hoje às ${CLOCK.format(at)}`
  if (day === KEY.format(now - 86_400_000)) return `de ontem às ${CLOCK.format(at)}`
  return `de ${DAY.format(at)}`
}

export const megabytes = (bytes: number): string => (bytes < 1024 * 1024 ? 'menos de 1 MB' : `${Math.round(bytes / 1024 / 1024).toLocaleString('pt-BR')} MB`)
