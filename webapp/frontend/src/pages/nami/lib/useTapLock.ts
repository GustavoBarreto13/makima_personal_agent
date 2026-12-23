// Protege contra toque duplo. Dois riscos:
//   1. O mesmo botão enviar duas vezes: enquanto um id está sendo enviado, novos toques nele não fazem nada.
//   2. A tela andar entre os dois toques e o segundo cair em OUTRO botão (a compra seguinte, ou a seção de baixo que
//      subiu), confirmando algo que a pessoa nem leu: logo depois de a tela mudar, toques são ignorados por um instante.

import { createContext, useCallback, useContext, useLayoutEffect, useRef, useState, type MouseEvent, type RefObject } from 'react'

/** Quanto tempo (ms) a tela precisa ficar parada para aceitar toques: cobre o intervalo de um toque duplo. */
export const SETTLE_MS = 400

/** O instante da última mudança, dividido por todas as seções de uma tela: quando uma encolhe, todas esperam. */
export const ScreenMoved = createContext<RefObject<number> | null>(null)

/** Anota em `moved` quando `signature` muda. `null` quer dizer "ainda carregando": a primeira chegada não conta. */
function useMark(signature: string | null, moved: RefObject<number>) {
  const last = useRef(signature)
  useLayoutEffect(() => {
    if (last.current === signature) return
    if (last.current !== null) moved.current = Date.now()
    last.current = signature
  }, [signature, moved])
}

/** Para a tela inteira: devolve o que vai no `ScreenMoved` e o filtro de toques (use em `onClickCapture`). */
export function useScreenGuard(signature: string | null) {
  const moved = useRef(0)
  useMark(signature, moved)
  const guard = useCallback((e: MouseEvent) => {
    // detail 0 = teclado ou leitor de tela: ali o foco não muda de botão sozinho, então não há o que proteger.
    if (e.detail === 0 || Date.now() - moved.current >= SETTLE_MS) return
    e.preventDefault()
    e.stopPropagation()
  }, [])
  return { moved, guard }
}

/** `signature` descreve o que ocupa espaço na seção (ex.: os ids visíveis); quando muda, a tela "andou". */
export function useTapLock(signature: string) {
  // O ref bloqueia na hora (antes do próximo desenho); o estado serve para mostrar "Enviando…".
  const locked = useRef(new Set<string>())
  const [busy, setBusy] = useState<ReadonlySet<string>>(new Set())
  const own = useRef(0)
  const moved = useContext(ScreenMoved) ?? own
  useMark(signature, moved)

  /** Roda `work` com os ids travados. Devolve false se o toque foi ignorado. */
  const run = useCallback(async (ids: string[], work: () => Promise<void>): Promise<boolean> => {
    if (ids.length === 0 || Date.now() - moved.current < SETTLE_MS || ids.some((id) => locked.current.has(id))) return false
    ids.forEach((id) => locked.current.add(id))
    setBusy(new Set(locked.current))
    try { await work() } finally {
      ids.forEach((id) => locked.current.delete(id))
      setBusy(new Set(locked.current))
    }
    return true
  }, [moved])

  return { busy, run }
}
