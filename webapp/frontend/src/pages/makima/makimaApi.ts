// Cliente tipado dos endpoints da home (/api/hub/*, /api/chat/*). Os componentes nunca chamam `fetch` direto.

import { api, authFetch, errorFromResponse } from '../../lib/api'
import { isProtected, withHide } from '../../native/protection'
import { parseSse } from './sse'
import type { ChatAction, ChatMessage, ChatSession, FilterOption, HubEvent, HubSummary, LeisureItem, ProjectPayload, StudyPayload, TodayPayload, WidgetHabit } from './types'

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
  /** Ids das fotos já enviadas. */
  images?: string[]
}

export const makimaApi = {
  /** Painel "Hoje" (cada bloco já isolado no backend). `light` = Baixa energia: uma ação pequena e uma alternativa. */
  today: (light = false) => api.get<TodayPayload>(withHide(`/api/hub/today${light ? '?light=1' : ''}`)),
  /** Widgets da área de trabalho: tarefas com filtros, o que dá para escolher neles e os hábitos de hoje. */
  widgetTasks: (query: string) => api.get<{ date: string; items: HubEvent[]; total: number }>(`/api/hub/widget/tasks${query}`),
  widgetFilters: () => api.get<{ lists: FilterOption[]; tags: FilterOption[]; saved: FilterOption[] }>('/api/hub/widget/filters'),
  widgetHabits: () => api.get<{ date: string; items: WidgetHabit[] }>('/api/hub/widget/habits'),
  /** Conteúdo próprio dos modos (spec 101). Só leitura. */
  project: (id: string) => api.get<ProjectPayload>(`/api/hub/project/${id}`),
  study: (folder: string) => api.get<StudyPayload>(`/api/hub/study?folder=${encodeURIComponent(folder)}`),
  notebooks: () => api.get<{ items: FilterOption[] }>('/api/hub/notebooks'),
  leisure: (minutes: string, light: boolean, skip: string[]) => api.get<{ items: LeisureItem[]; errors: string[] }>(`/api/hub/leisure?minutes=${minutes}&light=${light ? 1 : 0}&skip=${encodeURIComponent(skip.join(','))}`)
    // Obra de agente protegido não aparece no Hoje.
    .then((r) => ({ ...r, items: r.items.filter((i) => !isProtected(i.agent)) })),
  /** Dois números reais por agente, para a aba Agentes. */
  summary: () => api.get<HubSummary>(withHide('/api/hub/summary')),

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
      body: JSON.stringify({ message, thread_id: opts?.threadId, about_notification_id: opts?.aboutNotificationId, ...(opts?.images?.length ? { images: opts.images } : {}) }),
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
