// Contador de não lidas compartilhado pelo sino e pela navegação: recarrega ao voltar ao app, a cada minuto
// e quando algo muda na central (evento `avisos:changed`).

import { useCallback, useEffect, useState } from 'react'
import { useAutoRefresh } from '../../design'
import { AVISOS_CHANGED, avisosApi } from './notificationsApi'
import type { UnreadCount } from './types'

const EMPTY: UnreadCount = { total: 0, by_agent: {}, newsletters: 0 }

export function useUnreadCount(): UnreadCount {
  const [count, setCount] = useState<UnreadCount>(EMPTY)
  const refresh = useCallback(() => { avisosApi.unreadCount().then(setCount).catch(() => { /* o sino nunca atrapalha a página */ }) }, [])
  useEffect(() => {
    refresh()
    window.addEventListener(AVISOS_CHANGED, refresh)
    return () => window.removeEventListener(AVISOS_CHANGED, refresh)
  }, [refresh])
  useAutoRefresh(refresh)
  return count
}
