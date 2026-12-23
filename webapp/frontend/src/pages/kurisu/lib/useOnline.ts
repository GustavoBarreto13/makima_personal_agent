// Há internet agora? A tela se redesenha quando a conexão cai ou volta.

import { useSyncExternalStore } from 'react'

const watch = (fn: () => void) => {
  window.addEventListener('online', fn)
  window.addEventListener('offline', fn)
  return () => { window.removeEventListener('online', fn); window.removeEventListener('offline', fn) }
}

export const useOnline = (): boolean => useSyncExternalStore(watch, () => navigator.onLine !== false)
