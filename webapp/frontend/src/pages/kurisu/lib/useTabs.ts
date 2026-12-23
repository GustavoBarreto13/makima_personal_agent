// Abas do Caderno (spec 090, H2). A rota continua sendo a fonte da nota ativa; aqui mora só a lista de IDs, por conta e
// por espaço, guardada na sessão do navegador (nunca título nem texto).

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { webStorage } from '../../../design/headless/web'
import { readLastUser } from '../../../pwa/session'
import type { SpaceChoice } from '../types'
import type { ExplorerIndex } from './explorer'
import { group, mark, paneOf, removeTabs, select, visit } from './tabLayout'
import { loadTabs, moveTab, reopenTab, saveTabs, type TabsState } from './tabs'

interface Box { space: SpaceChoice; state: TabsState }

/** O navegador pode proibir o armazenamento (modo restrito): aí as abas valem só enquanto a página está aberta. */
function session(): Storage | null {
  try { return window.sessionStorage } catch { return null }
}

/**
 * @param noteId Nota da rota (a aba ativa).
 * @param files Arquivos do espaço; `null` enquanto a árvore não chegou ou se a última busca falhou.
 */
export function useTabs(space: SpaceChoice, noteId: string | undefined, files: ExplorerIndex['byId'] | null) {
  const account = useMemo(() => readLastUser(webStorage)?.email ?? '', [])
  const load = useCallback((s: SpaceChoice): Box => {
    const store = session()
    return { space: s, state: loadTabs(store ?? { getItem: () => null, setItem: () => {}, removeItem: () => {} }, account, s) }
  }, [account])
  const [box, setBox] = useState<Box>(() => load(space))
  // Notas que a rota ainda mostra, mas que já não devem ter aba (acabou de fechar, foi apagada, é de outro espaço).
  const skip = useRef(new Set<string>())
  // Trocou de espaço: as abas do anterior saem no mesmo desenho, sem mostrar os títulos dele nem por um instante.
  const base = box.space === space ? box : load(space)
  const state = noteId && !skip.current.has(noteId) && base.state.active !== noteId ? visit(base.state, noteId, 'new', false) : base.state
  const now = useRef(state)
  now.current = state
  const set = useCallback((next: TabsState) => { now.current = next; setBox({ space, state: next }) }, [space])

  // O efeito roda depois do desenho: se nesse meio tempo alguém fechou uma aba, a lista mais nova é que vale.
  useEffect(() => {
    if (box.space !== space || box.state !== state) setBox((cur) => (cur.space !== space || cur === box ? { space, state } : cur))
  }, [box, space, state])
  useEffect(() => { const store = session(); if (store) saveTabs(store, account, space, state) }, [account, space, state])
  // Saiu da nota: se ela for aberta de novo por escolha, ganha aba normalmente.
  useEffect(() => () => { if (noteId) skip.current.delete(noteId) }, [noteId])

  // Nota que sumiu da árvore (apagada, movida para outro espaço) perde a aba. A comparação é com a árvore anterior;
  // na primeira, com as abas que vieram da sessão. Nota recém-criada, que a árvore ainda não conhece, nunca é tirada.
  const here = useRef(noteId)
  here.current = noteId
  const seen = useRef<{ space: SpaceChoice; ids: ReadonlySet<string> } | null>(null)
  useEffect(() => {
    if (!files) return
    const before = seen.current?.space === space ? seen.current.ids : new Set([...load(space).state.ids, ...load(space).state.closed.map(t => t.id)])
    // Rodar de novo com a mesma árvore não muda nada: ela só é comparada com ela mesma.
    seen.current = { space, ids: new Set(files.keys()) }
    const gone = [...now.current.ids, ...now.current.closed.map(t => t.id)].filter((id) => id !== here.current && before.has(id) && !files.has(id))
    if (gone.length) set(removeTabs(now.current, new Set(gone), false, true))
  }, [files, space, load, set])

  const currentSpace = useRef(space)
  currentSpace.current = space
  const commit = useCallback((next: TabsState) => {
    if (currentSpace.current !== space || next === now.current) return
    if (here.current && here.current !== next.active) skip.current.add(here.current)
    if (next.active) skip.current.delete(next.active)
    set(next)
  }, [set, space])
  return {
    state, commit,
    edit: useCallback((id: string) => commit(mark(now.current, id, 'edited')), [commit]),
    /** Estado mais novo, para ações que terminam depois de esperar uma gravação. */
    now,
    close: useCallback((id: string) => { skip.current.add(id); commit(removeTabs(now.current, new Set([id]))); return now.current.active }, [commit]),
    drop: useCallback((id: string) => { skip.current.add(id); commit(removeTabs(now.current, new Set([id]), false, true)); return now.current.active }, [commit]),
    reopen: useCallback(() => { const next = reopenTab(now.current); if (next.active) commit(select(next, next.active)); return now.current.active }, [commit]),
    move: useCallback((id: string, index: number) => {
      const s = now.current
      const at = group(s, paneOf(s, id))[index]
      set(moveTab(s, id, s.ids.indexOf(at)))
    }, [set]),
    /** A nota da rota não pertence ao espaço que está entrando. */
    leave: useCallback((id: string) => { skip.current.add(id) }, []),
    /** Vai abrir esta nota de propósito: ela volta a ter aba. */
    allow: useCallback((id: string) => { skip.current.delete(id) }, []),
    /** A rota chegou ao destino: só a nota mostrada ainda pode estar sem aba. */
    settle: useCallback((id: string | undefined) => { skip.current.forEach((x) => { if (x !== id) skip.current.delete(x) }) }, []),
    /** Última aba ativa de um espaço. */
    lastOf: (s: SpaceChoice) => (s === space ? now.current : load(s).state).active,
  }
}
