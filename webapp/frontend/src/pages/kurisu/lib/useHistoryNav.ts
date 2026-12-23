// Voltar e Avançar da barra da nota: os mesmos do navegador, sabendo quando não há para onde ir. O React Router numera
// as entradas do histórico (`history.state.idx`); o maior número já visto diz se existe um "adiante".

import { useCallback, useRef } from 'react'
import { useLocation, useNavigate, useNavigationType } from 'react-router-dom'

export function useHistoryNav() {
  useLocation() // redesenha a cada mudança de rota
  const kind = useNavigationType()
  const navigate = useNavigate()
  const idx = Number((window.history.state as { idx?: number } | null)?.idx ?? 0)
  const max = useRef(idx)
  // Abrir algo novo apaga o que havia adiante; voltar e avançar, não.
  max.current = kind === 'PUSH' ? idx : Math.max(max.current, idx)
  return {
    canBack: idx > 0, canForward: idx < max.current,
    back: useCallback(() => navigate(-1), [navigate]), forward: useCallback(() => navigate(1), [navigate]),
  }
}
