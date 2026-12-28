// O que a Mai antiga guardava no navegador: densidade dos pôsteres ("mai-tweaks") e favoritas ("mai.favorites").

import type { MaiPrefs } from '../context'

/** Lê uma chave em JSON; null se não existe, está estragada ou o navegador bloqueia. */
function read(key: string): unknown {
  try { return JSON.parse(window.localStorage.getItem(key) ?? 'null') } catch { return null }
}

/** Preferências iniciais, com a densidade que a pessoa já tinha escolhido. */
export function legacyPrefs(base: MaiPrefs): MaiPrefs {
  const old = (read('mai-tweaks') as { density?: string } | null)?.density
  const density = ({ cozy: 'large', medium: 'medium', compact: 'compact' } as const)[old as 'cozy']
  return density ? { ...base, density } : base
}

/** Favoritas que só existiam neste navegador (até 4). */
export function legacyFavorites(): string[] {
  const ids = read('mai.favorites')
  return Array.isArray(ids) ? ids.filter((x): x is string => typeof x === 'string').slice(0, 4) : []
}

export function clearLegacyFavorites(): void {
  try { window.localStorage.removeItem('mai.favorites') } catch { /* navegador sem armazenamento */ }
}
