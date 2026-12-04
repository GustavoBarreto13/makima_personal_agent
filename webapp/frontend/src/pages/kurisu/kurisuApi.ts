// Camada de API do Caderno da Kurisu — tudo que a tela pede ao servidor passa por aqui (nunca fetch nos componentes).
// Salvar texto e criar nota usam `writeOrQueue`: sem internet a escrita fica na fila e sai depois, sem duplicar
// (o servidor reconhece o Idempotency-Key e, no PATCH, o próprio hash do texto).

import { api, authFetch, errorFromResponse } from '../../lib/api'
import { writeOrQueue, type WriteResult } from '../../lib/offlineWrites'
import type {
  HomePayload, Note, NoteFilter, NoteSummary, QuickHit, SaveResult, SearchHit, Tree, TrashedNote, VersionFull, VersionRow,
} from './types'

const BASE = '/api/kurisu'

const q = (params: Record<string, string | number | boolean | undefined | null>): string => {
  const usable = Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== '' && v !== false)
  return usable.length ? `?${usable.map(([k, v]) => `${k}=${encodeURIComponent(String(v))}`).join('&')}` : ''
}

/** Traduz o filtro da tela para os parâmetros de `GET /notes`. */
export function filterParams(f: NoteFilter): Record<string, string | boolean> {
  switch (f.kind) {
    case 'folder': return { folder: f.path }
    case 'tag': return { tag: f.path }
    case 'untagged': return { untagged: true }
    case 'pinned': return { pinned: true }
    default: return {}
  }
}

export const kurisuApi = {
  home: () => api.get<HomePayload>(`${BASE}/home`),
  tree: () => api.get<Tree>(`${BASE}/tree`),
  list: (filter: NoteFilter, limit = 300) =>
    api.get<{ items: NoteSummary[]; has_more: boolean }>(`${BASE}/notes${q({ ...filterParams(filter), limit })}`),
  get: (id: string) => api.get<Note>(`${BASE}/notes/${id}`),

  /** Criar precisa do id de volta para abrir a nota: sem internet, avisa e não cria. */
  create: (body: { title?: string; folder?: string; body?: string }) =>
    api.post<{ status: 'ok'; note: Note }>(`${BASE}/notes`, body),

  /** Grava o texto. `base_hash` = hash do texto que o editor viu. Pode ficar na fila se não houver rede. */
  saveText: (id: string, bodyMd: string, baseHash: string): Promise<WriteResult<SaveResult>> =>
    writeOrQueue<SaveResult>('PATCH', `${BASE}/notes/${id}`, { body_md: bodyMd, base_hash: baseHash, source: 'web' }),

  pin: (id: string, pinned: boolean) => api.patch<{ status: 'ok'; note: Note }>(`${BASE}/notes/${id}`, { pinned }),
  rename: (id: string, title: string) => api.patch<{ status: 'ok'; note: Note }>(`${BASE}/notes/${id}`, { title }),
  move: (id: string, body: { folder?: string; title?: string }) =>
    api.post<{ status: 'ok'; note: Note; rewritten_links: number }>(`${BASE}/notes/${id}/move`, body),
  remove: (id: string) => api.del<{ status: 'ok' }>(`${BASE}/notes/${id}`),
  restore: (id: string) => api.post<{ status: 'ok'; note: Note }>(`${BASE}/notes/${id}/restore`, {}),
  purge: (id: string) => api.del<{ status: 'ok' }>(`${BASE}/notes/${id}/purge`),
  trash: () => api.get<{ items: TrashedNote[] }>(`${BASE}/trash`),

  versions: (id: string) => api.get<{ items: VersionRow[] }>(`${BASE}/notes/${id}/versions`),
  version: (id: string, versionId: string) => api.get<{ version: VersionFull }>(`${BASE}/notes/${id}/versions/${versionId}`),
  restoreVersion: (id: string, versionId: string, baseHash: string) =>
    api.post<{ status: 'ok'; note: Note }>(`${BASE}/notes/${id}/versions/${versionId}/restore`, { base_hash: baseHash }),

  createFolder: (path: string) => api.post<{ status: 'ok' }>(`${BASE}/folders`, { path }),
  renameFolder: (path: string, newPath: string) => api.patch<{ status: 'ok' }>(`${BASE}/folders`, { path, new_path: newPath }),
  /** DELETE com corpo: o `api.del` base não envia JSON, então a chamada fica aqui. */
  deleteFolder: async (path: string, confirm: boolean): Promise<{ status: 'ok'; trashed?: number }> => {
    const res = await authFetch(`${BASE}/folders`, {
      method: 'DELETE', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ path, confirm }),
    })
    if (!res.ok) throw await errorFromResponse(res)
    return res.json()
  },

  search: (query: string, limit = 20) => api.get<{ items: SearchHit[] }>(`${BASE}/search${q({ q: query, limit })}`),
  quick: (query: string) => api.get<{ items: QuickHit[] }>(`${BASE}/quick${q({ q: query })}`),
}
