// Carrega a árvore completa (pastas, tags e arquivos) de um espaço. Diferente do `useLoad`: uma falha de rede mantém a
// última árvore válida do MESMO espaço na tela, só para consulta, junto com o erro e o "Tentar de novo".

import { useCallback, useEffect, useState } from 'react'
import { kurisuApi } from '../kurisuApi'
import type { ExplorerTree, SpaceChoice } from '../types'

interface State { space: SpaceChoice; tree: ExplorerTree | null; failed: boolean }

export function useExplorerTree(space: SpaceChoice, rev: number) {
  const [state, setState] = useState<State>({ space, tree: null, failed: false })
  const [tries, setTries] = useState(0)
  useEffect(() => {
    // `live` descarta a resposta atrasada de outro espaço ou de uma consulta mais antiga.
    let live = true
    kurisuApi.explorerTree(space)
      .then((tree) => { if (live) setState({ space, tree, failed: false }) })
      .catch(() => { if (live) setState((cur) => ({ space, tree: cur.space === space ? cur.tree : null, failed: true })) })
    return () => { live = false }
  }, [space, rev, tries])
  // Trocou de espaço e a resposta não chegou: a árvore antiga é de outro espaço e não pode aparecer.
  const tree = state.space === space ? state.tree : null
  const failed = state.space === space && state.failed
  return { tree, failed, status: tree ? 'ok' as const : failed ? 'error' as const : 'loading' as const, retry: useCallback(() => setTries((n) => n + 1), []) }
}
