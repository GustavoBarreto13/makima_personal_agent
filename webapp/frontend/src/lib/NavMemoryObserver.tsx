// Observa a navegação do app inteiro: guarda onde a pessoa está e, ao voltar, repõe a rolagem da tela.

import { useCallback, useEffect, useLayoutEffect, useRef } from 'react'
import { useLocation, useNavigate, useNavigationType } from 'react-router-dom'
import type { AgentId } from '../design/core/agents'
import { agentOf, lastPath, remember, scrollOf } from './navMemory'

/** Tempo máximo tentando repor a rolagem: a lista pode ainda estar chegando do servidor. */
const WAIT_MS = 2000

/** Quem navega com este `state` quer a tela como ficou, e não do começo (a barra e Apps). */
export const RESUME = { resume: true }

/** Abre um agente onde a pessoa parou nele; na primeira vez, no início dele. */
export function useOpenAgent(): (agent: { id: AgentId; route: string }) => void {
  const navigate = useNavigate()
  return useCallback((a) => navigate(lastPath(a.id) ?? a.route, { state: RESUME }), [navigate])
}

export function NavMemory() {
  const { pathname, search, hash, state } = useLocation()
  const type = useNavigationType()
  // `registrar=1` é um pedido de uma vez só; guardá-lo abriria o formulário de novo na volta.
  // O Hub sem #hash é a tela Hoje: um endereço só para as duas formas.
  const path = search.includes('registrar=') ? '' : pathname + search + (pathname === '/' && !hash ? '#hoje' : hash)
  const now = useRef(path)
  const placing = useRef(false)

  // A rolagem só é ouvida aqui em cima (`capture`), porque o evento não sobe da área de conteúdo até o documento.
  useEffect(() => {
    const onScroll = (e: Event) => {
      const box = e.target
      const agent = agentOf(now.current)
      if (placing.current || !now.current || !agent || !(box instanceof Element) || !box.matches('.ds-content')) return
      remember(agent, now.current, box.scrollTop)
    }
    document.addEventListener('scroll', onScroll, { capture: true, passive: true })
    return () => document.removeEventListener('scroll', onScroll, { capture: true })
  }, [])

  useLayoutEffect(() => {
    now.current = path
    const agent = agentOf(path)
    if (!path || !agent) return
    const back = type === 'POP' || (state as { resume?: boolean } | null)?.resume === true
    const want = scrollOf(path)
    if (!back) {
      // Abrir ou fechar um item não mexe na lista atrás dele: guarda a altura em que ela ficou, e não zero.
      remember(agent, path, document.querySelector('.ds-content')?.scrollTop ?? 0)
      return
    }
    remember(agent, path, want)

    placing.current = true
    const until = Date.now() + WAIT_MS
    let frame = 0
    const events = ['wheel', 'touchstart', 'pointerdown', 'keydown'] as const
    const stop = () => {
      placing.current = false
      cancelAnimationFrame(frame)
      events.forEach((e) => document.removeEventListener(e, stop, true))
    }
    const step = () => {
      const box = document.querySelector<HTMLElement>('.ds-content')
      // Direto no lugar: a área tem rolagem suave, e ver a tela deslizar até lá atrapalharia.
      if (box?.scrollTo) box.scrollTo({ top: want, behavior: 'instant' })
      else if (box) box.scrollTop = want
      // Chegou (ou o tempo acabou): dali em diante a rolagem volta a ser guardada.
      if ((box && Math.abs(box.scrollTop - want) < 2) || Date.now() > until) stop()
      else frame = requestAnimationFrame(step)
    }
    // Quem mexe manda: tocar ou rolar interrompe a reposição.
    events.forEach((e) => document.addEventListener(e, stop, { capture: true, passive: true }))
    step()
    return stop
    // `state` acompanha o endereço: só vale no momento em que ele muda.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path])

  return null
}
