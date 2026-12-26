// Busca em todos os agentes na paleta Ctrl+K. O provedor da paleta é síncrono, então a busca de rede
// roda com debounce e o resultado entra no provedor quando chega (a paleta pergunta de novo sozinha).

import { useEffect, useMemo, useRef, useState } from 'react'
import { useCommandProvider, type CommandProvider } from '../design/headless/commands'
import { labelOf, MIN_CHARS } from './model'
import { searchApi, type SearchAnswer } from './searchApi'

const DEBOUNCE_MS = 250
/** Na paleta cabem poucas linhas por tipo; o resto está em "Ver tudo". */
const PER_KIND = 3

/**
 * Registra a busca global na paleta.
 *
 * @param go - Abre o endereço de um resultado.
 * @param openFull - Abre a busca completa (filtros e fixar) com o texto já escrito.
 */
export function useGlobalSearch(go: (href: string) => void, openFull: (text: string) => void): void {
  const [answer, setAnswer] = useState<SearchAnswer>()
  const wanted = useRef('')
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)

  useEffect(() => () => clearTimeout(timer.current), [])

  const provider = useMemo<CommandProvider>(() => ({
    id: 'makima.global',
    search: (q) => {
      const term = q.trim()
      if (term.length < MIN_CHARS) return []
      if (wanted.current !== term) {
        wanted.current = term
        clearTimeout(timer.current)
        timer.current = setTimeout(() => {
          searchApi.search(term, { limit: PER_KIND })
            .then((r) => { if (wanted.current === term) setAnswer(r) })
            .catch(() => undefined) // sem rede: a paleta segue com comandos e itens do agente aberto
        }, DEBOUNCE_MS)
      }
      const down = answer?.errors.length ? `${answer.errors.join(', ')} não respondeu. ` : ''
      return [
        // Mostra o que já chegou (mesmo da letra anterior) até a resposta nova entrar.
        ...(answer?.results ?? []).map((h) => ({ id: h.id, label: labelOf(h), group: h.group, icon: h.icon, run: () => go(h.href) })),
        { id: 'full', group: 'Busca completa', label: `${down}Ver tudo, filtrar e fixar`, icon: 'search', run: () => openFull(term) },
      ]
    },
  }), [answer, go, openFull])

  useCommandProvider(provider)
}
