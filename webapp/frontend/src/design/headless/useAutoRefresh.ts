// useAutoRefresh — chama uma recarga silenciosa ao voltar para a aba/app e de tempos em tempos.
// Só lógica de tempo: nada de rede aqui (quem usa passa o `refresh`).

import { useEffect, useRef } from 'react'

const visible = () => typeof document === 'undefined' || document.visibilityState !== 'hidden'

/**
 * Chama `refresh` ao voltar para a aba/app (visibilitychange e `online`) e a cada `everyMs` enquanto a tela
 * está visível. Em pausa (aba em segundo plano) não gasta rede nem bateria. No app Android, abrir o app de
 * novo dispara o mesmo `visibilitychange` do WebView.
 */
export function useAutoRefresh(refresh: () => void, everyMs = 60_000): void {
  const ref = useRef(refresh)
  ref.current = refresh
  useEffect(() => {
    const onVisible = () => { if (visible()) ref.current() }
    const timer = setInterval(() => { if (visible()) ref.current() }, everyMs)
    document.addEventListener('visibilitychange', onVisible)
    window.addEventListener('online', onVisible)
    return () => {
      clearInterval(timer)
      document.removeEventListener('visibilitychange', onVisible)
      window.removeEventListener('online', onVisible)
    }
  }, [everyMs])
}
