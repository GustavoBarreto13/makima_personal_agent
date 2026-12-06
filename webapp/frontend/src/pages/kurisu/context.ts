// Contexto do Caderno: o que as telas compartilham (rota, árvore de pastas/tags, gravação automática, ações comuns).

import { createContext, useContext } from 'react'
import type { Loaded } from './lib/useLoad'
import type { NoteSaver, Outcome } from './lib/saver'
import type { Route, ViewId } from './lib/routes'
import type { NoteSummary, SpaceChoice, Tree } from './types'

export interface KurisuPrefs {
  art: string
  /** Fonte do corpo do texto. */
  font: 'sans' | 'serif'
  /** Cápsula de formatação aberta. */
  capsule: boolean
  /** Espaço ativo: o Caderno mostra só as notas das pastas Pessoal ou Trabalho (`all` = tudo). */
  space: SpaceChoice
  /** Pastas e tags recolhidas na barra lateral (`folder:<caminho>` / `tag:<caminho>`). */
  collapsed: string[]
}

export const DEFAULT_PREFS: KurisuPrefs = { art: 'default', font: 'sans', capsule: true, space: 'all', collapsed: [] }

export interface KurisuCtx {
  /** Sobe a cada gravação que muda a estrutura (criar, mover, apagar): as telas recarregam. */
  rev: number
  /** Sobe com a gravação do texto (com intervalo mínimo): título, prévia e tags da lista se atualizam. */
  listRev: number
  reload: () => void
  today: string
  route: Route
  goto: (to: Route | ViewId) => void
  openNote: (id: string) => void
  tree: Tree | null
  treeState: Loaded<Tree>['status']
  retryTree: () => void
  /** Notas conhecidas (título e caminho), para `[[` e para marcar link de nota inexistente. */
  index: NoteSummary[]
  newNote: (opts?: { folder?: string; title?: string; template?: string }) => Promise<string | null>
  /** Abre (criando na primeira vez) a nota de hoje, em `Notas do dia/AAAA-MM-DD`. */
  openDaily: () => Promise<void>
  /** Abre o seletor de modelos: a nota nasce já com o texto do modelo escolhido. */
  newFromTemplate: () => void
  saver: NoteSaver
  /** Id da nota recém-criada: a tela da nota põe o cursor no fim assim que abrir. */
  justCreated: { current: string | null }
  /** Escuta o resultado de cada gravação. Devolve a função que para de escutar. */
  onOutcome: (fn: (id: string, outcome: Outcome) => void) => () => void
  prefs: KurisuPrefs
  setPrefs: (patch: Partial<KurisuPrefs>) => void
  /** Abre o seletor rápido (Ctrl+O). */
  openQuick: () => void
  /** Abre o diálogo "Nova pasta" (`initial` = caminho já preenchido, ex.: `Faculdade/`). */
  newFolder: (initial?: string) => void
  /** O espelho Git está conectado? (a lista só mostra a marca "não sincronizada" nesse caso.) */
  syncEnabled: boolean
  /** Abre o diálogo de sincronização com o Obsidian. */
  openSync: () => void
}

export const KurisuContext = createContext<KurisuCtx | null>(null)

export function useKurisu(): KurisuCtx {
  const ctx = useContext(KurisuContext)
  if (!ctx) throw new Error('useKurisu fora do KurisuShell')
  return ctx
}
