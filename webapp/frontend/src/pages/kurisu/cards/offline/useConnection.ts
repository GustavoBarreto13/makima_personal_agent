import { useSyncExternalStore } from 'react'
import { disconnected } from './runtime'

function subscribe(update: () => void) {
  window.addEventListener('online', update)
  window.addEventListener('offline', update)
  return () => {
    window.removeEventListener('online', update)
    window.removeEventListener('offline', update)
  }
}

export function useConnection() {
  return !useSyncExternalStore(subscribe, disconnected)
}
