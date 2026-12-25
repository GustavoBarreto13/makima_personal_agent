// O passeio aparece sozinho uma vez só: logo depois do começo em 3 passos. Quem já usava a Nami vê um convite, também uma vez.
// "Já apareceu" fica no servidor, para valer no celular e no computador.

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { guideApi } from '../guideApi'

export interface Tour {
  /** O passeio está na tela. */
  open: boolean
  /** Dá para mostrar o convite (ainda não apareceu, ou apareceu nesta visita e espera resposta). */
  invite: boolean
  /** O convite foi desenhado: não volta na próxima visita. */
  invited: () => void
  /** Acabou o começo: abre, a não ser que já tenha aparecido antes. */
  first: () => void
  /** A pessoa pediu para ver: abre sempre. */
  start: () => void
  /** Pular, terminar ou "Agora não". */
  close: () => void
}

export function useTour(): Tour {
  // Sem resposta do servidor, vale "já viu": melhor não mostrar do que repetir.
  const [fresh, setFresh] = useState(false)
  const [open, setOpen] = useState(false)
  const sent = useRef(false)

  useEffect(() => {
    let live = true
    guideApi.get().then((r) => { if (live) setFresh(!r.tour_visto) }).catch(() => undefined)
    return () => { live = false }
  }, [])

  /** Se a gravação falhar, o pior que acontece é o convite aparecer mais uma vez. */
  const mark = useCallback(() => {
    if (sent.current) return
    sent.current = true
    guideApi.tourSeen().catch(() => { sent.current = false })
  }, [])
  const start = useCallback(() => { setOpen(true); setFresh(false); mark() }, [mark])
  const close = useCallback(() => { setOpen(false); setFresh(false) }, [])
  const first = useCallback(() => { if (fresh) start() }, [fresh, start])
  return useMemo(() => ({ open, invite: fresh && !open, invited: mark, first, start, close }), [open, fresh, mark, first, start, close])
}
