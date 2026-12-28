// Liga o painel Registrar ao app inteiro: qualquer componente abre com `useQuick().open()`, e `?registrar=1` no endereço
// abre o registro do agente daquela página. Fica acima dos shells, então trocar de agente não fecha nem perde nada.

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { IconButton, currentShellPrimary, useCommandProvider, useShellPrimary } from '../design'
import { AGENTS } from '../design/core/agents'
import { isInBase } from '../design/headless/useShellRoute'
import { takeWidgetDraft } from '../native/widgets'
import type { Kind } from './types'

export interface QuickSeed { text?: string; kind?: Kind; /** Ação do catálogo que abre já escolhida (formulário fixado). */ action?: string }
interface Quick {
  /** Dados com que o painel abriu; `null` = fechado. */
  seed: QuickSeed | null
  open: (seed?: QuickSeed) => void
  close: () => void
}

const QuickContext = createContext<Quick>({ seed: null, open: () => {}, close: () => {} })
export const useQuick = (): Quick => useContext(QuickContext)

export function QuickProvider({ children }: { children: ReactNode }) {
  const [seed, setSeed] = useState<QuickSeed | null>(null)
  const open = useCallback((s: QuickSeed = {}) => setSeed(s), [])
  const close = useCallback(() => setSeed(null), [])
  const navigate = useNavigate()
  const { pathname, search, key } = useLocation()
  const primary = useShellPrimary()

  // ?registrar=1 abre uma vez só: o parâmetro sai do endereço, para o Voltar e o recarregar não abrirem de novo.
  const handled = useRef('')
  useEffect(() => {
    const query = new URLSearchParams(search)
    if (query.get('registrar') !== '1' || handled.current === key) return
    // O agente ainda pode estar carregando, ou o anterior ainda não ter saído: espera a ação do agente certo.
    const action = currentShellPrimary()
    const mine = action && AGENTS.find((a) => a.id === action.agent)
    if (pathname !== '/' && !(mine && isInBase(pathname, mine.route))) return
    handled.current = key
    const picked = query.get('tipo') ?? undefined
    query.delete('registrar')
    query.delete('tipo')
    navigate({ pathname, search: query.toString() }, { replace: true })
    // Vindo do widget de Captura, o painel abre com o que já estava escrito lá.
    if (pathname === '/' && picked) open({ action: picked })
    else if (pathname === '/') void takeWidgetDraft().then((d) => open({ text: d.text, kind: d.kind as Kind | undefined }))
    else action!.run()
  }, [pathname, search, key, primary, navigate, open])

  // Na paleta Ctrl+K, de qualquer tela.
  useCommandProvider(useMemo(() => ({ id: 'quick', commands: [{ id: 'quick.open', label: 'Registrar', icon: 'register', keywords: 'gasto tarefa nota receita anotar', run: () => open() }] }), [open]))

  return <QuickContext.Provider value={useMemo(() => ({ seed, open, close }), [seed, open, close])}>{children}</QuickContext.Provider>
}

/** Botão ao lado do sino, em telas largas. No Hub não aparece (o botão principal de lá já é este), nem no celular (está na barra de baixo). */
export function QuickButton() {
  const { open } = useQuick()
  const { pathname } = useLocation()
  return pathname === '/' ? null : <IconButton className="ds-wide-only" icon="register" label="Registrar" onClick={() => open()} />
}
