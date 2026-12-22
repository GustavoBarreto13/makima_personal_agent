import { useEffect, useRef } from 'react'
import { toast } from '../../../design'
import type { Loaded } from '../lib/useLoad'

/** Os últimos dados carregados. Uma recarga que falha avisa, mas não tira da tela o que a pessoa está editando. */
export function useKept<T>(state: Loaded<T>, warn = true): T | undefined {
  const last = useRef<T>(undefined)
  if (state.status === 'ok') last.current = state.data
  useEffect(() => {
    if (warn && state.status === 'error' && last.current !== undefined) toast('Não foi possível atualizar a tela. O que você escreveu continua aqui.')
  }, [state, warn])
  return last.current
}
