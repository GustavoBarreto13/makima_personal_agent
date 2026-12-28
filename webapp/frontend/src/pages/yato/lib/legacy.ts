// O que o Yato antigo guardava no navegador ("yato-tweaks"): quem usava os cartões compactos começa na lista.

import type { YatoPrefs } from '../context'

export function legacyPrefs(base: YatoPrefs): YatoPrefs {
  try {
    const old = JSON.parse(window.localStorage.getItem('yato-tweaks') ?? 'null') as { densidade?: string } | null
    return old?.densidade === 'Compacto' ? { ...base, layout: 'list' } : base
  } catch { return base }
}
