// usePrefs — preferências do domínio, persistidas em `ds:prefs:<agente>`.
// O tema NÃO entra aqui (é global, ver useTheme). O acento também não: é identidade do agente.

import { useCallback, useEffect, useState } from 'react'
import { readJSON, writeJSON, type Storage } from '../core/ports'
import { webStorage } from './web'

/** Quem está mostrando cada chave agora. Duas telas com a mesma preferência (o Hoje e o painel Registrar) mudam juntas. */
const mounted = new Map<string, Set<(change: (cur: never) => object) => void>>()

export function usePrefs<T extends object>(agent: string, defaults: T, storage: Storage = webStorage): [T, (patch: Partial<T>) => void] {
  const key = `ds:prefs:${agent}`
  const [prefs, setPrefs] = useState<T>(() => readJSON<T>(storage, key, defaults))
  useEffect(() => writeJSON(storage, key, prefs), [prefs, storage, key])
  useEffect(() => {
    const all = mounted.get(key) ?? new Set()
    mounted.set(key, all)
    all.add(setPrefs as never)
    return () => { all.delete(setPrefs as never) }
  }, [key])
  const patch = useCallback((p: Partial<T>) => {
    const all = mounted.get(key)
    // Antes do primeiro efeito ninguém está na lista: muda só esta tela.
    if (!all?.size) return setPrefs((cur) => ({ ...cur, ...p }))
    all.forEach((set) => set((cur) => ({ ...(cur as T), ...p })))
  }, [key])
  return [prefs, patch]
}
