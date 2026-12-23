// Contexto do Caderno: o que as telas compartilham (rota, árvore de pastas/tags, gravação automática, ações comuns).

import { createContext, useContext } from 'react'
import type { Loaded } from './lib/useLoad'
import type { NoteSaver, Outcome } from './lib/saver'
import type { Route, ViewId } from './lib/routes'
import type { ExplorerIndex } from './lib/explorer'
import type { ExplorerTree, NoteFilter, NoteSummary, SpaceChoice } from './types'

export interface KurisuPrefs {
  art: string
  /** Fonte do corpo do texto: `serif` = "letra de livro" (Newsreader), `sans` = letra lisa do app. */
  font: 'sans' | 'serif'
  /** Tamanho da letra do texto em px. `null` = o padrão da fonte escolhida (19 na de livro, 17 na lisa). */
  textSize: number | null
  /** Espaço entre as linhas (1,5 = apertado … 2,1 = bem arejado). `null` = o padrão da fonte. */
  leading: number | null
  /** Largura do texto em letras por linha (mais estreita = margens maiores, texto mais centralizado). */
  measure: number
  /** Meta de palavras escritas por dia (0 = sem meta). O anel do rodapé da nota enche até ela. */
  dailyGoal: number
  /** Lista de notas: com prévia (título, trecho e data) ou só os títulos, uma linha por nota (como no Obsidian). */
  listView: 'preview' | 'titles'
  /** Tipografia esperta ao digitar (aspas curvas, —, …, →). Ligada por padrão; desliga no popover Aparência. */
  smartTypography: boolean
  /** Cápsula de formatação aberta. Nasce recolhida: o menu que aparece ao selecionar texto cobre o uso comum. */
  capsule: boolean
  /** Espaço ativo: o Caderno mostra só as notas das pastas Pessoal ou Trabalho (`all` = tudo). */
  space: SpaceChoice
  /** Pastas e tags recolhidas na barra lateral (`folder:<caminho>` / `tag:<caminho>`). */
  collapsed: string[]
  /** Pastas abertas no explorador (caminhos). Nasce vazio: com milhares de notas, tudo aberto não ajuda a achar nada. */
  expanded: string[]
  /** A seção Favoritos do explorador está recolhida? */
  favoritesClosed: boolean
  /** Largura escolhida para o explorador, em px. `null` = automática. */
  sideWidth: number | null
  /** Explorador oculto no computador e no tablet. */
  sideHidden: boolean
  /**
   * Versão das preferências gravadas. O navegador guarda o objeto inteiro, então um padrão novo (ex.: a letra de livro)
   * nunca chegaria a quem já usava o Caderno. Na versão 2 os padrões novos são aplicados uma vez (ver `migratePrefs`).
   */
  v: number
}

/** Limites das barras de "Aparência" (as mesmas nas preferências e no popover da nota). */
export const TEXT_SIZE = { min: 15, max: 24 }
export const LEADING = { min: 1.4, max: 2.1 }
export const MEASURE = { min: 45, max: 110, initial: 68 }
/** O que vale quando `textSize`/`leading` estão em "padrão" (`null`): depende da fonte. */
export const FONT_DEFAULTS = { serif: { size: 19, leading: 1.75 }, sans: { size: 17, leading: 1.7 } } as const

export const PREFS_VERSION = 3

export const DEFAULT_PREFS: KurisuPrefs = {
  art: 'default', font: 'serif', textSize: null, leading: null, measure: MEASURE.initial, smartTypography: true, listView: 'preview', dailyGoal: 0, capsule: false, space: 'all', collapsed: [],
  expanded: [], favoritesClosed: false, sideWidth: null, sideHidden: false,
  // 0 de propósito: o objeto gravado é misturado com este padrão, então quem tem preferências antigas (sem `v`) fica
  // com 0 e passa pela migração; quem chega agora também passa, sem efeito nenhum (já nasce com os padrões novos).
  v: 0,
}

/**
 * Aplica, uma única vez, os padrões novos a preferências gravadas numa versão anterior, um passo por versão (quem já
 * estava na 2 e escolheu a letra lisa não perde a escolha quando chega a 3):
 * - v2: letra de livro (serifa) no texto;
 * - v3: cápsula de formatação recolhida (o menu de seleção passou a cobrir o uso comum).
 * Devolve só o que precisa mudar (`null` = já está em dia).
 */
export function migratePrefs(p: KurisuPrefs): Partial<KurisuPrefs> | null {
  const v = p.v ?? 0
  if (v >= PREFS_VERSION) return null
  const patch: Partial<KurisuPrefs> = { v: PREFS_VERSION }
  if (v < 2) patch.font = 'serif'
  if (v < 3) patch.capsule = false
  return patch
}

/** Os três modos da lateral. */
export type SideMode = 'files' | 'search' | 'tags'

/** O que a nota aberta oferece a quem vai mexer na organização: gravar o rascunho antes e se atualizar depois. */
export interface OpenNoteHandle { flush: () => Promise<void>; refresh: () => Promise<void> }

export interface KurisuCtx {
  /** Sobe a cada gravação que muda a estrutura (criar, mover, apagar): as telas recarregam. */
  rev: number
  /** Sobe com a gravação do texto (com intervalo mínimo): título, prévia e tags da lista se atualizam. */
  listRev: number
  reload: () => void
  today: string
  route: Route
  goto: (to: Route | ViewId) => void
  /** Abre a nota. `atEnd`: já com o cursor no fim do texto (o "Continuar de onde parou" do Início). */
  openNote: (id: string, opts?: { atEnd?: boolean }) => void
  tree: ExplorerTree | null
  /** Pastas e arquivos já agrupados e ordenados para o explorador. */
  explorer: ExplorerIndex
  /** O servidor ainda não manda a lista de arquivos: vale a navegação anterior (menu + coluna de notas). */
  legacyNav: boolean
  /** A última busca da árvore falhou; o que está na tela (se houver) é a última versão boa, só para consulta. */
  treeFailed: boolean
  mode: SideMode
  setMode: (mode: SideMode) => void
  /** Escolhe o filtro da lista da lateral sem fechar a nota aberta. */
  pickFilter: (filter: NoteFilter, mode: SideMode) => void
  /** Pasta clicada por último: onde a próxima nota nasce. `null` = a pasta da nota aberta. */
  dest: string | null
  setDest: (folder: string | null) => void
  /** Faz uma mudança de organização: grava o rascunho, executa, atualiza a nota aberta (se `refresh`) e recarrega a árvore. */
  restructure: <T>(op: () => Promise<T>, opts?: { refresh?: boolean }) => Promise<T>
  /** A nota aberta se registra aqui. */
  openNoteRef: { current: OpenNoteHandle | null }
  /** Uma pasta mudou de caminho: as pastas abertas dentro dela continuam abertas. */
  remapExpanded: (from: string, to: string) => void
  /** Abre a lista das últimas ações que ainda dá para desfazer. */
  openUndo: () => void
  treeState: Loaded<ExplorerTree>['status']
  retryTree: () => void
  /** Notas conhecidas (título e caminho), para `[[` e para marcar link de nota inexistente. */
  index: NoteSummary[]
  newNote: (opts?: { folder?: string; title?: string; template?: string; body?: string }) => Promise<string | null>
  /** Abre (criando na primeira vez) a nota de hoje, em `Notas do dia/AAAA-MM-DD`. */
  openDaily: () => Promise<void>
  /** Abre o seletor de modelos: a nota nasce já com o texto do modelo escolhido. */
  newFromTemplate: () => void
  saver: NoteSaver
  /** Id da nota recém-criada: a tela da nota põe o cursor no fim assim que abrir. */
  justCreated: { current: string | null }
  /** Id da nota aberta para continuar escrevendo: a tela da nota põe o cursor no fim do texto. */
  focusEnd: { current: string | null }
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
  /**
   * Modo zen: some a lista de notas e também o menu, o topo e a barra de baixo do app, ficando só a folha.
   * Mora no shell (e não na tela de notas) porque quem esconde o menu e o topo é o AppShell.
   */
  zen: boolean
  /** Liga, desliga ou alterna o modo zen (aceita valor ou função, como um `setState`). */
  setZen: (v: boolean | ((cur: boolean) => boolean)) => void
}

export const KurisuContext = createContext<KurisuCtx | null>(null)

export function useKurisu(): KurisuCtx {
  const ctx = useContext(KurisuContext)
  if (!ctx) throw new Error('useKurisu fora do KurisuShell')
  return ctx
}
