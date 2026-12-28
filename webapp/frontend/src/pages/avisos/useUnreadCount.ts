// Contador de não lidas compartilhado pelo sino e pela navegação: recarrega ao voltar ao app, a cada minuto
// e quando algo muda na central (evento `avisos:changed`).

import { useCallback, useEffect, useMemo, useState } from 'react'
import { useAutoRefresh } from '../../design'
import { protectedAgents, useHiddenAgents } from '../../native/protection'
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
  // O aviso de um agente protegido não conta fora dele: nem a quantidade aparece.
  const hidden = useHiddenAgents()
  return useMemo(() => {
    const out = protectedAgents().reduce((n, a) => n + (count.by_agent[a] ?? 0), 0)
    return out ? { ...count, total: Math.max(0, count.total - out) } : count
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `hidden` diz quando a lista de protegidos mudou
  }, [count, hidden])
}
