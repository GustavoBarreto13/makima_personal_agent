import { webStorage } from '../../../design/headless/web'

export const controls = [
  ['size', 'Tamanho dos pontos', 30, 150],
  ['lines', 'Intensidade das ligações', 5, 100],
  ['spacing', 'Distância entre notas', 50, 180],
  ['repulsion', 'Repulsão', 30, 250],
  ['glow', 'Brilho', 0, 100],
  ['titles', 'Visibilidade dos títulos', 0, 100],
] as const

export const defaults = { size: 65, lines: 40, spacing: 110, repulsion: 150, glow: 20, titles: 60, folder: '', tag: '', single: true }
export type GraphPrefs = typeof defaults

export function readPrefs(key: string): GraphPrefs {
  const prefs = { ...defaults }
  try {
    const saved = JSON.parse(webStorage.get(key) ?? '{}')
    for (const [name, , min, max] of controls) {
      if (Number.isFinite(saved[name])) prefs[name] = Math.max(min, Math.min(max, saved[name]))
    }
    for (const name of ['folder', 'tag'] as const) if (typeof saved[name] === 'string') prefs[name] = saved[name]
    if (typeof saved.single === 'boolean') prefs.single = saved.single
  } catch { /* Preferências antigas ou inválidas voltam ao padrão. */ }
  return prefs
}
