// Hooks de "dados vivos" da home: recarregar sozinho ao voltar ao app e a cada minuto, relógio da saudação e a
// contagem do foco andando sem recarregar. Só lógica de tempo — nada de rede aqui (a tela passa o `refresh`).

import { useEffect, useRef, useState } from 'react'
import { remainingNow } from './lib'

// Verifica se a aba do navegador está visível (ou se não há DOM).
const visible = () => typeof document === 'undefined' || document.visibilityState !== 'hidden'

// `useAutoRefresh` virou do Design System (src/design/headless/useAutoRefresh.ts) para o sino de avisos usar o mesmo.
export { useAutoRefresh } from '../../design/headless/useAutoRefresh'

/** "Agora" que se atualiza a cada minuto e ao voltar ao app — saudação e data não ficam velhas depois da meia-noite. */
export function useNow(everyMs = 60_000): Date {
  const [now, setNow] = useState(() => new Date())
  useEffect(() => {
    const tick = () => setNow(new Date())
    const timer = setInterval(tick, everyMs)
    const onVisible = () => { if (visible()) tick() }
    document.addEventListener('visibilitychange', onVisible)
    return () => {
      clearInterval(timer)
      document.removeEventListener('visibilitychange', onVisible)
    }
  }, [everyMs])
  return now
}

/**
 * Segundos restantes de um foco, andando de 1 em 1 s a partir do valor que chegou do servidor.
 * `loadedAt` é o instante em que o dado chegou (muda a cada recarga); ao zerar chama `onZero` uma vez.
 */
export function useFocusCountdown(totalSec: number | null, loadedAt: number, onZero?: () => void): number | null {
  const [nowMs, setNowMs] = useState(() => Date.now())
  const zeroed = useRef(false)
  const cb = useRef(onZero)
  cb.current = onZero
  const left = remainingNow(totalSec, loadedAt, nowMs)

  useEffect(() => {
    zeroed.current = false
    setNowMs(Date.now())
  }, [totalSec, loadedAt])

  useEffect(() => {
    if (totalSec == null) return
    const timer = setInterval(() => setNowMs(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [totalSec, loadedAt])

  useEffect(() => {
    if (left === 0 && !zeroed.current) {
      zeroed.current = true
      cb.current?.()
    }
  }, [left])

  return left
}
