// Camada de API do Caderno da Kurisu — tudo que a tela pede ao servidor passa por aqui (nunca fetch nos componentes).
// Salvar texto e criar nota usam `writeOrQueue`: sem internet a escrita fica na fila e sai depois, sem duplicar
// (o servidor reconhece o Idempotency-Key e, no PATCH, o próprio hash do texto).

import { fileFor } from '../../offline/files'
import { cleanImage } from '../../media/prepareImage'
import { api, authFetch, errorFromResponse } from '../../lib/api'
import { writeOrQueue, type WriteResult } from '../../lib/offlineWrites'
import type { StatsPayload } from '../../design/core/stats'
import type {
  AiAcceptResult, AiAction, AiProposal, AskResult, Attachment, BacklinkGroup, EntityInfo, ExplorerTree, GraphMode, GraphPayload, HomePayload, ItemMention, ItemSection, ItemText, Note, NoteBrief, NoteFilter, NoteSuggestion, NoteSummary, PersonSuggestion, QuickHit, RefProvider, RefResult,
  NoteSpace, RenameResult, SaveResult, SearchHit, SectionResult, SpaceChoice, SyncConnectResult, SyncNameResult, SyncPreview, SyncStatus, TemplateItem, Tree, TrashedNote, Undoable, UndoItem, UndoResult, UnlinkedGroup, VersionFull, VersionRow,
} from './types'

const BASE = '/api/kurisu'
// `@` e `/` reaproveitam as rotas da Violet (mesma Komi, mesmos provedores de agentes): não há cópia no Caderno.
const JOURNAL = '/api/journal'

const q = (params: Record<string, string | number | boolean | undefined | null>): string => {
  const usable = Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== '' && v !== false)
  return usable.length ? `?${usable.map(([k, v]) => `${k}=${encodeURIComponent(String(v))}`).join('&')}` : ''
}

/** Traduz o filtro da tela para os parâmetros de `GET /notes`. */
export function filterParams(f: NoteFilter): Record<string, string | boolean> {
  switch (f.kind) {
    case 'folder': return { folder: f.path }
    case 'root': return { root: true }
    case 'tag': return { tag: f.path }
    case 'untagged': return { untagged: true }
    case 'pinned': return { pinned: true }
    default: return {}
  }
}

/** `space=all` é o padrão do servidor: só vai na URL quando há filtro de verdade. */
const sp = (space?: SpaceChoice): string | undefined => (space && space !== 'all' ? space : undefined)

export const kurisuApi = {
  /** Palavras escritas hoje (dia local), para o contador e a meta do dia. */
  today: () => api.get<{ status: 'ok'; day: string; words: number }>(`${BASE}/today`),
  home: (space?: SpaceChoice) => api.get<HomePayload>(`${BASE}/home${q({ space: sp(space) })}`),
  tree: (space?: SpaceChoice) => api.get<Tree>(`${BASE}/tree${q({ space: sp(space) })}`),
  /** A mesma árvore com `files`: todos os arquivos do espaço, sem teto e sem texto (o explorador, spec 090). */
  explorerTree: (space?: SpaceChoice) => api.get<ExplorerTree>(`${BASE}/tree${q({ space: sp(space), include_files: true })}`),
  list: (filter: NoteFilter, limit = 300, space?: SpaceChoice) =>
    api.get<{ items: NoteSummary[]; has_more: boolean }>(`${BASE}/notes${q({ ...filterParams(filter), limit, space: sp(space) })}`),
  get: (id: string) => api.get<Note>(`${BASE}/notes/${id}`),

  /** Criar precisa do id de volta para abrir a nota: sem internet, avisa e não cria. */
  create: (body: { title?: string; folder?: string; body?: string; template?: string }) =>
    api.post<{ status: 'ok'; note: Note } & Undoable>(`${BASE}/notes`, body),

  /** Grava o texto. `base_hash` = hash do texto que o editor viu. Pode ficar na fila se não houver rede.
   *  `properties` = traz uma edição do painel de Propriedades, que o servidor registra para o Desfazer. */
  saveText: (id: string, bodyMd: string, baseHash: string, properties = false): Promise<WriteResult<SaveResult>> =>
    writeOrQueue<SaveResult>('PATCH', `${BASE}/notes/${id}`, { body_md: bodyMd, base_hash: baseHash, source: 'web', ...(properties ? { properties } : {}) }),

  pin: (id: string, pinned: boolean) => api.patch<{ status: 'ok'; note: Note } & Undoable>(`${BASE}/notes/${id}`, { pinned }),
  rename: (id: string, title: string) => api.patch<{ status: 'ok'; note: Note } & Undoable>(`${BASE}/notes/${id}`, { title }),
  move: (id: string, body: { folder?: string; title?: string }) =>
    api.post<{ status: 'ok'; note: Note } & RenameResult & Undoable>(`${BASE}/notes/${id}/move`, body),
  remove: (id: string) => api.del<{ status: 'ok' } & Undoable>(`${BASE}/notes/${id}`),
  restore: (id: string) => api.post<{ status: 'ok'; note: Note } & Undoable>(`${BASE}/notes/${id}/restore`, {}),
  purge: (id: string) => api.del<{ status: 'ok' }>(`${BASE}/notes/${id}/purge`),
  trash: () => api.get<{ items: TrashedNote[] }>(`${BASE}/trash`),

  versions: (id: string) => api.get<{ items: VersionRow[] }>(`${BASE}/notes/${id}/versions`),
  version: (id: string, versionId: string) => api.get<{ version: VersionFull }>(`${BASE}/notes/${id}/versions/${versionId}`),
  restoreVersion: (id: string, versionId: string, baseHash: string) =>
    api.post<{ status: 'ok'; note: Note } & Undoable>(`${BASE}/notes/${id}/versions/${versionId}/restore`, { base_hash: baseHash }),

  createFolder: (path: string) => api.post<{ status: 'ok' } & Undoable>(`${BASE}/folders`, { path }),
  /** Ordem manual de irmãs (pastas ou tags): `ordered` = caminhos completos, todos filhos diretos de `parent`. */
  setTreeOrder: (kind: 'folder' | 'tag', parent: string, ordered: string[]) =>
    api.put<{ status: 'ok' } & Undoable>(`${BASE}/tree/order`, { kind, parent, ordered }),
  /** Espaço da pasta; `null` volta a herdar da pasta-mãe. */
  setFolderSpace: (path: string, space: NoteSpace | null) =>
    api.put<{ status: 'ok'; path: string; space: NoteSpace | null; effective_space: NoteSpace } & Undoable>(`${BASE}/folders/space`, { path, space }),
  renameFolder: (path: string, newPath: string) => api.patch<{ status: 'ok'; moved: number } & RenameResult & Undoable>(`${BASE}/folders`, { path, new_path: newPath }),
  /** DELETE com corpo: o `api.del` base não envia JSON, então a chamada fica aqui. */
  deleteFolder: async (path: string, confirm: boolean): Promise<{ status: 'ok'; trashed?: number } & Undoable> => {
    const res = await authFetch(`${BASE}/folders`, {
      method: 'DELETE', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ path, confirm }),
    })
    if (!res.ok) throw await errorFromResponse(res)
    return res.json()
  },

  // ── Desfazer da organização (spec 090): o registro mora no servidor, então sobrevive a recarregar a página ──
  undoList: (limit = 20) => api.get<{ status: 'ok'; items: UndoItem[] }>(`${BASE}/undo${q({ limit })}`),
  /** Desfaz juntas as ações de `ids` (tudo ou nada). Com os `redo_ids` da resposta, refaz. Repetir é seguro. */
  undo: (ids: number[]) => api.post<UndoResult>(`${BASE}/undo`, { ids }),

  // ── links e conexões ──
  backlinks: (id: string) => api.get<{ items: BacklinkGroup[] }>(`${BASE}/notes/${id}/backlinks`),
  unlinked: (id: string) => api.get<{ items: UnlinkedGroup[] }>(`${BASE}/notes/${id}/unlinked`),
  /** Transforma uma menção (ou todas as de uma nota) em `[[link]]`. `baseHash` é o hash da nota de ORIGEM. */
  linkMention: (id: string, body: { source_id: string; base_hash: string; start?: number; end?: number; all?: boolean }) =>
    api.post<{ status: 'ok'; linked: number; note: NoteSummary } & Undoable>(`${BASE}/notes/${id}/link-mention`, body),
  /** O título assentou: o servidor renomeia o arquivo (se a nota segue o título) e reescreve os links das outras notas. */
  syncName: (id: string) => api.post<{ status: 'ok' } & SyncNameResult & Undoable>(`${BASE}/notes/${id}/sync-name`, {}),
  suggest: (query: string, limit = 8) => api.get<{ items: NoteSuggestion[] }>(`${BASE}/notes/suggest${q({ q: query, limit })}`),
  resolve: (target: string, from?: string) => api.get<{ note: NoteBrief | null }>(`${BASE}/resolve${q({ target, from })}`),

  // ── nota do dia e modelos ──
  daily: (date?: string) => api.get<{ created: boolean; note: Note } & Undoable>(`${BASE}/daily${q({ date })}`),
  templates: () => api.get<{ items: TemplateItem[] }>(`${BASE}/templates`),
  /** Texto do modelo com `{{title}}`/`{{date}}`/`{{time}}` trocados, para inserir no cursor (`title` = a nota onde entra). */
  renderTemplate: (id: string, title: string) => api.get<{ text: string }>(`${BASE}/templates/${id}/render${q({ title })}`),
  saveTemplate: (noteId: string, name?: string) => api.post<{ status: 'ok'; note: Note } & Undoable>(`${BASE}/templates`, { note_id: noteId, name }),

  // ── `@` (Komi) e `/` (outros agentes) — rotas da Violet ──
  people: (query: string) => api.get<{ people: PersonSuggestion[] }>(`${JOURNAL}/people/suggest${q({ q: query })}`),
  refProviders: () => api.get<RefProvider[]>(`${JOURNAL}/refs/providers`),
  refSearch: (agent: string, query: string) => api.get<{ results: RefResult[] }>(`${JOURNAL}/refs/search${q({ agent, q: query })}`),

  // ── notas ligadas a itens dos agentes (livro…): a nota é a fonte do texto, o campo do agente é o espelho ──
  entity: (noteId: string) => api.get<{ status: 'ok'; entity: EntityInfo | null }>(`${BASE}/notes/${noteId}/entity`),
  linkEntity: (noteId: string, body: { agent: EntityInfo['agent']; entity_type: EntityInfo['type']; entity_id: string }) =>
    api.post<{ status: 'ok'; note: Note; entity: EntityInfo } & Undoable>(`${BASE}/notes/${noteId}/entity`, body),
  itemMentions: (agent: string, type: string, id: string) =>
    api.get<{ status: 'ok'; items: ItemMention[] }>(`${BASE}/items/${agent}/${type}/${id}/mentions`),
  itemNote: (agent: string, type: string, id: string) => api.get<{ status: 'ok'; note: Note | null }>(`${BASE}/items/${agent}/${type}/${id}/note`),
  /** "Abrir no Caderno": devolve a nota do item, criando-a (com o que o agente já guarda) se ainda não existir. */
  openItemNote: (agent: string, type: string, id: string) => api.post<{ status: 'ok'; note: Note }>(`${BASE}/items/${agent}/${type}/${id}/note`, {}),
  itemText: (agent: string, type: string, id: string, section: ItemSection, date?: string) =>
    api.get<ItemText>(`${BASE}/items/${agent}/${type}/${id}/text${q({ section, date })}`),
  /** Escreve a seção (cria a nota se preciso). Hash velho = nada é sobrescrito: `status: 'conflict'` com a cópia guardada. */
  putSection: (agent: string, type: string, id: string, body: { section: ItemSection; date?: string; text: string; base_hash?: string }) =>
    api.put<SectionResult>(`${BASE}/items/${agent}/${type}/${id}/section`, body),

  // ── Anexos (fatia 4): multipart e binário, então passam pelo `authFetch` (base da API + bearer do app) ──
  /** `isPrivate` = nunca sai da Makima (fica fora do espelho do GitHub). */
  uploadAttachment: async (file: File, isPrivate = false): Promise<Attachment> => {
    const form = new FormData()
    form.append('file', await cleanImage(file))
    const res = await authFetch(`${BASE}/attachments${isPrivate ? '?private=true' : ''}`, { method: 'POST', body: form })
    if (!res.ok) throw await errorFromResponse(res)
    return res.json()
  },
  /** Os bytes de um anexo pelo id (itens da caixa de entrada). */
  attachmentById: (id: string): Promise<Blob> => fileFor(`${BASE}/attachments/${encodeURIComponent(id)}`),
  /** Os bytes do anexo de `![[anexos/x.png]]`. O `<img>` não manda o bearer do app, por isso o front baixa e usa um blob. */
  attachmentBlob: (path: string): Promise<Blob> => fileFor(`${BASE}/attachments/by-path${q({ path })}`),

  // ── Espelho Git (fatia 5) ──
  syncStatus: () => api.get<SyncStatus>(`${BASE}/sync`),
  syncPreview: () => api.get<SyncPreview>(`${BASE}/sync/preview`),
  /** Volta a nota a uma das versões de antes da mescla por IA (`ours` = Caderno, `theirs` = Obsidian). */
  syncRestoreMerge: (id: number, side: 'ours' | 'theirs') => api.post<{ status: string }>(`${BASE}/sync/merges/${id}/restore`, { side }),
  syncConnect: (enabled = true) => api.post<SyncConnectResult>(`${BASE}/sync/connect`, { enabled }),
  syncRun: () => api.post<{ status: 'started' | 'busy'; message?: string }>(`${BASE}/sync/run`, {}),

  // ── IA da Kurisu (fatia 6): perguntar às notas e propostas que o usuário aceita ou descarta ──
  ask: (question: string, space?: SpaceChoice) => api.post<AskResult>(`${BASE}/ask${q({ space: sp(space) })}`, { question }),
  /** Proposta da IA para a nota. Não grava nada. */
  aiPropose: (id: string, action: AiAction) => api.post<AiProposal>(`${BASE}/notes/${id}/ai/${action}`, {}),
  /** Aplica o que foi aceito: `summary` → `text`; `links`/`tags`/`tasks` → `items`. `base_hash` = o da proposta. */
  aiAccept: (id: string, action: AiAction, body: { base_hash?: string; text?: string; items?: unknown[] }) =>
    api.post<AiAcceptResult>(`${BASE}/notes/${id}/ai/${action}/accept`, body),

  search: (query: string, limit = 20, space?: SpaceChoice) => api.get<{ items: SearchHit[] }>(`${BASE}/search${q({ q: query, limit, space: sp(space) })}`),
  quick: (query: string, space?: SpaceChoice) => api.get<{ items: QuickHit[] }>(`${BASE}/quick${q({ q: query, space: sp(space) })}`),

  // ── estatísticas e grafo ─────────────────────────────────────────────────────────────────────────────────────
  stats: (year: number, space?: SpaceChoice) => api.get<StatsPayload & { first_year: number }>(`${BASE}/stats${q({ year, space: sp(space) })}`),
  /** Sem `noteId`, o grafo global (as notas mais ligadas); com ele, a nota e os vizinhos até `depth` saltos. */
  graph: (noteId?: string, depth = 1, space?: SpaceChoice, mode: GraphMode = 'all', tag?: string, folder?: string) =>
    api.get<GraphPayload>(`${BASE}/graph${q({ mode, tag, folder, note_id: noteId, depth: noteId || tag ? depth : undefined, space: sp(space) })}${folder === '' ? '&folder=' : ''}`),
}
