// Cliente das rotas do registro rápido (/api/hub/capture/*). Os componentes nunca chamam `fetch` direto.

import { api } from '../lib/api'
import { writeOrQueue, type WriteResult } from '../lib/offlineWrites'
import type { CaptureItem, Kind, Preview, Saved } from './types'

/** Rota de gravação: também serve para achar na fila do aparelho os registros que esperam internet. */
export const COMMIT_PATH = '/api/hub/capture/commit'

/** Corpo de um registro novo. */
export interface CommitBody { kind: Kind; fields: Record<string, unknown>; person_ids: string[] }

export const quickApi = {
  /** Prévia da frase. Não grava nada. */
  parse: (text: string) => api.post<Preview>('/api/hub/capture/parse', { text }),
  /** Grava uma vez só por `id`: repetir com o mesmo id não duplica. Sem internet, fica na fila do aparelho. */
  commit: (id: string, body: CommitBody): Promise<WriteResult<Saved>> => writeOrQueue<Saved>('POST', COMMIT_PATH, body, id, true),
  /** Registros dos últimos 30 dias, do mais novo para o mais antigo. */
  history: (limit: number, before?: string) =>
    api.get<{ items: CaptureItem[]; has_more: boolean }>(`/api/hub/capture/history?limit=${limit}${before ? `&before=${encodeURIComponent(before)}` : ''}`),
  /** Corrige um registro. `previous` são os campos de antes, para o Desfazer. */
  edit: (id: string, fields: Record<string, unknown>, force = false) =>
    api.patch<CaptureItem & { previous: Record<string, unknown> }>(`/api/hub/capture/${id}`, { fields, force }),
  /** Desfaz. `found: false` = o registro nunca chegou ao servidor. */
  undo: (id: string, force = false) => api.post<{ found: boolean }>(`/api/hub/capture/${id}/undo`, { force }),
  redo: (id: string) => api.post<{ found: boolean }>(`/api/hub/capture/${id}/redo`, {}),
  /** Avisa que um registro cancelado no aparelho não vale, mesmo que a resposta dele tenha se perdido. Espera a internet se preciso. */
  dropLater: (id: string) => writeOrQueue('POST', `/api/hub/capture/${id}/undo`, { force: false }, undefined, true),
}
