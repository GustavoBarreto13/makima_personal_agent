// Cliente tipado dos endpoints da home (/api/hub/*, /api/chat/*). Os componentes nunca chamam `fetch` direto.

import { api, authFetch, errorFromResponse } from '../../lib/api'
import { writeOrQueue, type WriteResult } from '../../lib/offlineWrites'
import { parseSse } from './sse'
import type { CaptureKind, CapturePreview, CaptureUndo, ChatAction, ChatMessage, ChatSession, HubSummary, SearchHit, TodayPayload } from './types'

export interface CommitResult {
  status: string
  summary: string
  undo: CaptureUndo
}

export interface ChatStreamHandlers {
  onDelta: (text: string) => void
  onAction: (action: ChatAction) => void
  onDone: (id?: number, userId?: number) => void
  onError: (message: string) => void
}

/** Destino da mensagem: conversa de um aviso (`threadId`) ou chat do dia com um aviso anexado. */
export interface ChatStreamOptions {
  threadId?: string
  aboutNotificationId?: number
}

export const makimaApi = {
  /** Painel "Hoje": agora, precisa de você e números (cada bloco já isolado no backend). */
  today: () => api.get<TodayPayload>('/api/hub/today'),
  /** Dois números reais por agente, para a aba Agentes. */
  summary: () => api.get<HubSummary>('/api/hub/summary'),

  /** Prévia da captura universal — não grava nada. */
  captureParse: (text: string) => api.post<CapturePreview>('/api/hub/capture/parse', { text }),
  /**
   * Grava o que a prévia mostrou. Sem internet o pedido fica na fila do aparelho (`queued: true`, sem Desfazer)
   * e é enviado quando a conexão volta, sem duplicar (Idempotency-Key da fila).
   */
  captureCommit: (kind: CaptureKind, fields: Record<string, unknown>, personIds: string[]): Promise<WriteResult<CommitResult>> =>
    writeOrQueue<CommitResult>('POST', '/api/hub/capture/commit', { kind, fields, person_ids: personIds }),
  captureUndo: (undo: CaptureUndo) => api.post<{ status: string }>('/api/hub/capture/undo', undo),

  /** Busca por título/nome em todos os agentes (a partir de 2 letras). */
  search: (q: string) => api.get<{ q: string; results: SearchHit[]; errors: string[] }>(`/api/hub/search?q=${encodeURIComponent(q)}`),

  chatStatus: () => api.get<{ enabled: boolean }>('/api/chat/status'),
  /** Histórico do chat do dia; com `threadId` (ex.: `aviso-41`), o da conversa sobre um aviso. */
  sessions: () => api.get<{ sessions: ChatSession[] }>('/api/chat/sessions'),
  createSession: (title: string, message_id?: number) => api.post<{id: string}>('/api/chat/sessions', { title, message_id }),
  updateSession: (id: string, data: Partial<Pick<ChatSession, 'archived' | 'title'>>) => api.patch('/api/chat/sessions/' + id, data),
  deleteSession: (id: string) => api.del('/api/chat/sessions/' + id),
  chatHistory: (threadId?: string, before?: number) =>
    api.get<{ messages: ChatMessage[]; session?: ChatSession }>(`/api/chat/history?limit=60${threadId ? '&thread_id=' + encodeURIComponent(threadId) : ''}${before ? '&before=' + before : ''}`),
  /** Abre (ou reabre) a conversa sobre um aviso da Central — faz fork da sessão do Hermes que o escreveu. */
  chatThreadOpen: (notificationId: number) =>
    api.post<{ thread_id: string; title: string; kind: string; mode: string }>('/api/chat/threads', { notification_id: notificationId }),
  /** Já existe conversa sobre este aviso? (o botão vira "Continuar conversa"). */
  chatThreadStatus: (notificationId: number) =>
    api.get<{ thread_id: string; exists: boolean }>(`/api/chat/threads/${notificationId}`),
  chatClear: () => api.del<{ status: string; removed: number }>('/api/chat/history'),

  /** Envia uma mensagem e lê a resposta em streaming (SSE). Resolve quando o stream termina. */
  chatStream: async (message: string, h: ChatStreamHandlers, signal?: AbortSignal, opts?: ChatStreamOptions): Promise<void> => {
    const res = await authFetch('/api/chat/stream', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message, thread_id: opts?.threadId, about_notification_id: opts?.aboutNotificationId }),
      signal,
    })
    if (!res.ok) throw await errorFromResponse(res)
    if (!res.body) throw new Error('Sem resposta do servidor.')
    const reader = res.body.getReader()
    const dec = new TextDecoder()
    let rest = ''
    let finished = false
    for (;;) {
      const { done, value } = await reader.read()
      if (done) break
      const parsed = parseSse(rest, dec.decode(value, { stream: true }))
      rest = parsed.rest
      for (const ev of parsed.events) {
        const d = ev.data as Record<string, unknown>
        if (ev.event === 'delta') h.onDelta(String(d.text ?? ''))
        else if (ev.event === 'action') h.onAction(d as unknown as ChatAction)
        else if (ev.event === 'error') { finished = true; h.onError(String(d.message ?? 'Não foi possível responder.')) }
        else if (ev.event === 'done') { finished = true; h.onDone(Number(d.id) || undefined, Number(d.user_id) || undefined) }
      }
    }
    if (!finished) h.onError('Conexão interrompida antes da confirmação.')
  },
}
