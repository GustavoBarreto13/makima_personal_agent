import type { OpenOptions, useTabActions } from './lib/useTabActions'
// Contexto do Caderno: o que as telas compartilham (rota, árvore de pastas/tags, gravação automática, ações comuns).

import { createContext, useContext } from 'react'
import type { Loaded } from './lib/useLoad'
import type { NoteSaver, Outcome } from './lib/saver'
import type { Route, ViewId } from './lib/routes'
import type { NoteSessions } from './lib/noteSessions'
import type { DrawingDeck } from './lib/useDrawings'
import type { DocumentTab } from './components/TabStrip'
import type { ExplorerIndex } from './lib/explorer'
import type { ExplorerTree, Note, NoteFilter, NoteSummary, SpaceChoice } from './types'

/** As três ferramentas do painel direito. */
export type PanelTool = 'outline' | 'connections' | 'kurisu'

export interface KurisuPrefs {
  art: string
  /** Fonte do corpo do texto: `serif` = "letra de livro" (Newsreader), `sans` = letra lisa do app. */
  font: 'sans' | 'serif'
  /** Tamanho da letra do texto em px. `null` acompanha o padrão do Caderno. */
  textSize: number | null
  /** Espaço entre as linhas. `null` acompanha o padrão do Caderno. */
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
  /** Painel direito escondido por escolha (nas telas largas) e a ferramenta aberta nele. */
  panelHidden: boolean
  panelTool: PanelTool
  /** Última alteração de aparência disponível para Desfazer após recarregar. */
  appearanceUndo?: AppearancePatch | null
  /** Versão do formato persistido das preferências. */
  v: number
}

export type AppearancePatch = Partial<Pick<KurisuPrefs, 'font' | 'textSize' | 'leading' | 'measure' | 'smartTypography'>>

/** Limites usados nas preferências e no painel da nota. */
export const TEXT_SIZE = { min: 15, max: 24, initial: 17 }
export const LEADING = { min: 1.4, max: 2.1, initial: 1.5 }
export const MEASURE = { min: 45, max: 110, initial: 100 }
export const PREFS_VERSION = 4

export const DEFAULT_PREFS: KurisuPrefs = {
  // Perfil novo nasce com a letra lisa e a página larga do protótipo da spec 090.
  art: 'default', font: 'sans', textSize: null, leading: null, measure: MEASURE.initial, smartTypography: true, listView: 'preview', dailyGoal: 0, capsule: false, space: 'all', collapsed: [],
  expanded: [], favoritesClosed: false, sideWidth: null, sideHidden: false, panelHidden: false, panelTool: 'outline',
  // 0 de propósito: o objeto gravado é misturado com este padrão, então quem tem preferências antigas (sem `v`) fica
  // com 0 e passa uma única vez pela migração; quem chega agora também passa, sem efeito nenhum.
  v: 0,
}

/** usePrefs preenche apenas chaves ausentes. Valores salvos (inclusive os legados) são escolhas até que o usuário os restaure. */
export function migratePrefs(p: Partial<KurisuPrefs>): Partial<KurisuPrefs> | null {
  return (p.v ?? 0) < PREFS_VERSION ? { v: PREFS_VERSION } : null
}

/** Os três modos da lateral. */
export type SideMode = 'files' | 'search' | 'tags'

/** O que a nota aberta oferece a quem vai mexer na organização: gravar o rascunho antes e se atualizar depois. */
export interface OpenNoteHandle { id: () => string | null; flush: () => Promise<void>; refresh: () => Promise<void> }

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
  openNote: (id: string, opts?: OpenOptions) => void
  /** Abas do espaço ativo, já com nome, tipo e aviso. A ativa é a nota da rota. */
  tabActions: ReturnType<typeof useTabActions>
  tabs: DocumentTab[]
  /** Fecha a aba depois de o texto estar salvo (ou na fila do aparelho). Se falhar, a aba fica. */
  closeTab: (id: string) => Promise<void>
  /** Tira a aba de uma nota que não existe mais e, se era a aberta, vai para a vizinha. */
  dropTab: (id: string) => void
  moveTab: (id: string, index: number) => void
  /** `null` = não há aba fechada para reabrir. */
  reopenTab: (() => void) | null
  /** O que se lembra de cada nota aberta (editor, rolagem, desenho). */
  sessions: NoteSessions
  /** Guarda a versão mais nova lida de uma nota (nome e tipo da aba saem daqui). */
  seeNote: (note: Note) => void
  deck: DrawingDeck
  /** Notas cuja edição virou cópia de conflito e ainda não foi vista. */
  conflicts: Readonly<Record<string, NoteSummary>>
  dismissConflict: (id: string) => void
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
  openNotes: Map<string, OpenNoteHandle>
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
