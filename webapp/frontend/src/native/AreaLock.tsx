// Tranca as telas de um agente protegido (spec 100, FR-019 a FR-021). Fica em volta de todas as rotas: não importa se a
// pessoa veio pela busca, por um aviso, um atalho ou um link, a trava vem antes de qualquer conteúdo.

import { useEffect, useRef, type ReactNode } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { App as CapApp } from '@capacitor/app'
import { getAgent, type AgentId } from '../design/core/agents'
import { isNativeApp } from './nativeAuth'
import { holdPrivacy, routeAgent } from './privacy'
import { closeAreas, enterArea, isAsking, isLocked, isProtected, leaveArea, loadProtection, openArea, useProtection } from './protection'
import { LockFrame, Unlock } from './Unlock'

/**
 * Tranca `children` enquanto `agent` for protegido e não estiver aberto.
 *
 * O que já estava na tela continua montado por baixo, para não perder um texto pela metade. Quem está chegando não monta nada.
 */
export function Guard({ agent, onCancel, children }: { agent: string | null; onCancel: () => void; children: ReactNode }) {
  const { appLocked } = useProtection()
  const guarded = isProtected(agent) ? (agent as AgentId) : null
  useEffect(() => {
    if (!guarded) return
    enterArea(guarded)
    const release = holdPrivacy()
    return () => { leaveArea(guarded); release() }
  }, [guarded])

  const locked = guarded !== null && isLocked(guarded)
  const shown = useRef<string | null>(null)
  if (!locked) shown.current = guarded
  const keep = !locked || shown.current === guarded
  return <>
    {/* `inert`: coberto, nada ali recebe toque, teclado ou leitor de tela. */}
    <div style={{ display: 'contents' }} inert={locked}>{keep && children}</div>
    {locked && !appLocked && (
      <LockFrame label={`${getAgent(guarded).name} protegida`}>
        <Unlock key={guarded} title={`Abrir ${getAgent(guarded).name}`} onOpen={() => openArea(guarded)} onCancel={onCancel} />
      </LockFrame>
    )}
  </>
}

/** A trava das rotas: o agente vem do endereço. */
export function AreaLock({ children }: { children: ReactNode }) {
  const { state } = useProtection()
  const { pathname, key } = useLocation()
  const navigate = useNavigate()

  useEffect(() => {
    if (!isNativeApp()) return
    void loadProtection()
    // O app saiu da tela: tranca. A janela da digital também pausa o app, e essa não conta.
    const sub = CapApp.addListener('appStateChange', ({ isActive }) => { if (!isActive && !isAsking()) closeAreas() })
    return () => { void sub.then((h) => h.remove()) }
  }, [])

  // Sem saber o que é protegido, nada é desenhado. É um instante, atrás da trava do app.
  if (typeof state === 'string') return null
  return (
    // `default` é a primeira tela desta abertura do app: não há para onde voltar.
    <Guard agent={routeAgent(pathname)} onCancel={() => (key === 'default' ? navigate('/', { replace: true }) : navigate(-1))}>
      {children}
    </Guard>
  )
}
