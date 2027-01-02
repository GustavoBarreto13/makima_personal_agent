import { api, authFetch, errorFromResponse } from '../../../../lib/api'
import type { Change } from '../core/diff'
import type { Mask, Occlusion, OcclusionMode } from '../core/occlusion'
import type { ModelChanges } from '../core/models'
import type { Preset, PresetValues } from '../core/presets'
import { attachmentName } from '../core/download'
import fontUrl from '../../../../design/cards-jp.woff2?url'

const root = '/api/kurisu/cards'
export type Mode = 'normal' | 'low_energy' | 'recovery'
export interface Deck {
  id: number
  name: string
  card_count: number
  new_count: number
  learning_count: number
  review_due_count: number
  today_count?: number // o que dá para estudar hoje, com os filhos e dentro do limite do dia
  preset_id?: number // opções de estudo que ele usa
  is_filtered?: boolean // baralho filtrado não recebe notas novas
  // Só em baralho filtrado: a busca que o enche, o máximo de cards e se responder muda as datas de revisão.
  filter_query?: string | null
  filter_limit?: number | null
  filter_reschedule?: boolean
}
export interface NoteType {
  id: number
  name: string
  fields: { name: string; sticky?: boolean }[]
  kind: string
  lang: string | null
  css: string
  sort_field_idx: number // campo que identifica a nota e serve para achar duplicatas
  templates: { ord: number; name: string; qfmt: string; afmt: string }[]
}
/** Tipo de nota como a tela de modelos o edita. */
export interface Model extends NoteType {
  fields: { name: string; sticky?: boolean; rtl?: boolean }[]
  anki_mid: number // negativo: veio com o app e não pode ser apagado
  note_count: number
  version: string // texto opaco: volta como base_version ao salvar
}
export type NewModel = { name: string; kind: string; css: string; lang: string | null; sort_field_idx: number; client_op_id: string
  fields: { name: string; sticky?: boolean; rtl?: boolean }[]; templates: { name: string; qfmt: string; afmt: string }[] }
export type ModelPatch = ModelChanges & { base_version: string; client_op_id: string }
/** `revision_id` null: nada mudou. */
export type ModelSaved = { duplicate: boolean; notetype: Model; revision_id: number | null; cards_criados: number; cards_removidos: number; avisos: string[] }
export type Structure = 'notetypes' | 'presets' | 'decks'
export interface Note {
  id: number
  notetype_id: number
  fields: Record<string, string>
  tags: string[]
  kurisu_notes: string | null
  version: string // texto opaco: volta como base_version ao salvar
  cards: { id: number; deck_id: number; template_ord: number }[]
  occlusion?: Occlusion // só em notas de oclusão de imagem
}
export type NewNote = { notetype_id: number; deck_id: number; fields: Record<string, string>; tags: string[]; client_op_id: string }
/** Sem `image`, a nota mantém a imagem atual. */
export type OcclusionBody = { mode: OcclusionMode; image?: string; masks: Mask[] }
/** Oclusão de imagem: o servidor escolhe o tipo de nota. */
export type NewOcclusion = Omit<NewNote, 'notetype_id'> & { occlusion: OcclusionBody }
/** `base_version` diferente da atual: 409 e nada é gravado. */
export type NoteChanges = { fields?: Record<string, string>; tags?: string[]; deck_id?: number; occlusion?: OcclusionBody; base_version: string; client_op_id: string }
export type Duplicate = { note_id: number; sort_field: string; deck_ids: number[]; deck_names: string[] }
export interface Memory {
  queue: string
  stability: number | null
  difficulty: number | null
  interval_days: number
  reps: number
  lapses: number
  flag: number
  due_at: string | null
  last_review_at: string | null
}
type Buttons = Record<string, { label: string; interval_days: number }>
export interface Item {
  card_id: number
  note_id: number
  deck_id: number
  deck_name: string
  autoplay_audio: boolean
  kind: string
  template_ord: number
  notetype_id: number
  notetype: { id: number; name: string; kind: string; lang: string | null; css: string; qfmt: string; afmt: string }
  fields: Record<string, string>
  tags: string[]
  kurisu_notes: string | null
  card: Memory
  buttons: Buttons
  buttons_4: Buttons
  buttons_2: Buttons
  occlusion?: Occlusion | null
  reschedule?: boolean // false: só treino, responder não muda as datas
}
export interface Preferences {
  two_button_mode: boolean
  show_intervals_on_buttons: boolean
  sound_fx_enabled: boolean
  low_energy_batch_size: number
}
export interface Queue extends Omit<Preferences, 'show_intervals_on_buttons'> {
  items: Item[]
  mode: Mode
  counts: Record<string, number>
  total_available: number
  show_intervals: boolean
}
// expected_reps é o card.reps que estava na tela. Se o servidor já tiver outro valor, responde 409 e não grava nada.
export type Review = { card_id: number; client_rev_id: string; duration_ms: number; expected_reps: number }
  & ({ rating: number } | { answer: 'errei' | 'lembrei' })
// Nas ações de nota, o servidor lista só os cards que mudaram; é o que permite desfazer sem mexer nos outros.
export type Changed = { affected_card_ids?: number[] }
export type Preview = {
  import_token: string; expires_in_seconds: number; kind: string; format?: string; schema?: number
  decks?: string[]; counts?: Record<string, number>; guid_conflicts?: number; has_revlog?: boolean
  warnings?: string[]; columns?: string[]; rows?: number
}
export type Commit = {
  import_token: string; reset_scheduling: boolean; duplicate_policy: 'skip' | 'update'
  notetype_id?: number; deck_id?: number; field_map?: Record<string, number>; tags_column?: number; has_header?: boolean
}
/** Arquivo guardado. O nome pode mudar se já existir outro igual: use sempre o que voltou daqui. */
export type Stored = { media: { filename: string; kind: string } }
/** Lote de melhorias sugerido pela Kurisu. Os textos podem conter HTML de um baralho importado: mostre como texto. */
export interface Proposal {
  batch_id: string
  tipo: 'card' | 'deck' | 'template'
  status: 'proposed' | 'applied' | 'reverted' | 'rejected'
  motivo: string
  deck_id: number | null
  criada_em: string
  aplicada_em: string | null
  desfeita_em: string | null
  total_itens: number
  avisos: string[] // podem surgir só ao aplicar
  itens?: ProposalItem[] // só no detalhe
}
export interface ProposalItem { revision_id: number; note_id: number | null; notetype_id: number | null; titulo: string; mudancas: Change[] }
export type ProposalAction = 'apply' | 'undo' | 'reject' | 'reopen'
export type BrowserMode = 'cards' | 'notes'
export type BrowserSort = 'sort_field' | 'created' | 'updated' | 'due' | 'interval' | 'reps' | 'lapses' | 'difficulty' | 'stability' | 'deck'
  | 'card_type' | 'notetype' | 'retrievability' // estas três só valem no modo Cards
export interface BrowserQuery { q: string; mode: BrowserMode; sort: BrowserSort; order: 'asc' | 'desc' }
interface FoundNote { note_id: number; sort_field: string; tags: string[]; notetype_name: string }
export interface CardRow extends FoundNote {
  card_id: number; template_ord: number; deck_id: number; deck_name: string; queue: string; due_at: string | null; flag: number; lapses: number; reps: number
  front: string // texto simples, até 300 letras; só com mídia vem "(imagem)" ou "(áudio)"
  back: string
  card_type: string // nome do card no tipo de nota, como "Hiragana"
  kind: 'new' | 'learn' | 'day_learn' | 'review' // fila de verdade, mesmo com o card desativado
  due_order: number // o N de "Novo #N"
  interval_days: number
  stability: number | null
  difficulty: number | null
  retrievability: number | null // chance de lembrar agora, de 0 a 1
  created_at: string
  updated_at: string
}
/** Um item da árvore de filtros. `query` já vem pronta: escopo + ' ' + query acha exatamente `count` cards. */
export interface Facet { query: string; count: number }
export interface Facets {
  total: number
  today: (Facet & { key: string })[]
  flags: (Facet & { flag: number })[]
  states: (Facet & { key: string })[]
  decks: (Facet & { id: number; name: string; parent_id: number | null; is_filtered: boolean })[]
  notetypes: (Facet & { name: string; cards: (Facet & { name: string })[] })[]
  tags: (Facet & { name: string })[]
  untagged: Facet | null
}
/** `card_ids` e `deck_names` contam só os cards que bateram com a busca. */
export interface NoteRow extends FoundNote { card_count: number; card_ids: number[]; deck_names: string[] }
export type Row = CardRow | NoteRow
/** Ações de card em `note_ids` valem para todos os cards das notas; `tags` vale sempre para a nota inteira. */
export type BulkTarget = { card_ids: number[]; note_ids?: undefined } | { note_ids: number[]; card_ids?: undefined }
export type BulkAction = { action: 'move_deck'; deck_id: number }
  | { action: 'move_deck'; new_deck_name: string; parent_id: number } // cria o subbaralho e move de uma vez
  | { action: 'tags'; add?: string[]; remove?: string[] } | { action: 'suspend'; suspended: boolean }
  | { action: 'set_flag'; flag: number } | { action: 'delete' } | { action: 'forget' }
export type BulkBody = BulkTarget & BulkAction & { approved: boolean; client_op_id?: string }
export type Shortcut = 'forgotten' | 'tag' | 'extra_new'
/** Baralho filtrado: enche com uma busca do navegador ou com um atalho. */
export type NewFiltered = { name: string; limit: number; reschedule: boolean; client_op_id: string }
  & ({ query: string } | { shortcut: Shortcut; deck_id?: number; tag?: string; days?: number })
export type FilteredChanges = { query?: string; limit?: number; reschedule?: boolean }
/** Ação em baralho filtrado, só com dados. Repetir a mesma ação devolve a revisão da primeira. */
export type FilteredCall = { do: 'create'; body: NewFiltered } | { do: 'rebuild'; id: number; changes: FilteredChanges } | { do: 'empty' | 'delete'; id: number }
/** `cards`: quantos estão no baralho. `returned`: quantos voltaram à origem. `revision_id` null: nada mudou. */
/** Ao apagar um baralho comum, `cards` é quantos cards saíram junto; no filtrado, `returned` é quantos voltaram para casa. */
export type FilteredDone = { duplicate: boolean; revision_id: number | null; cards?: number; returned?: number }
/** Manutenção da coleção: com `filenames`, limpa essas mídias; sem, corrige cards e notas. */
export interface CareCall { filenames?: string[]; client_op_id: string }
/** `count`: quantos itens mudaram. `revision_id` null: nada mudou. */
export interface CareDone { count: number; revision_id: number | null; duplicate: boolean }
/** Flashcard proposto a partir de uma nota do Caderno, em texto puro. */
export interface Suggestion { frente: string; verso: string }
/** Criação de cards a partir de outra tela, só com dados. Repetir o mesmo pedido devolve o mesmo lote. */
export type BridgeCall = { do: 'note'; noteId: string; body: { deck_id: number; cards: Suggestion[]; client_op_id: string } } | { do: 'tutor'; bullet_id: number }
/** O que desfaz a criação. `deck_revision_id`: o baralho nasceu junto e sai junto, se ficar vazio. */
export interface BridgeLot { lote_id: string; deck_revision_id?: number | null }
export type BridgeDone = BridgeLot & { duplicate: boolean; avisos?: string[] }
export type Optimized = { reviews: number; required: number } & ({ ready: false }
  | { ready: true; improved: boolean; weights: number[]; current_weights: number[]; loss_before: number; loss_after: number })
export interface Simulation {
  days: number; cards: number; new_cards: number; recommended_retention: number | null
  results: { retention: number; avg_reviews_per_day: number; avg_minutes_per_day: number }[]
}
export type ExportFormat = 'apkg' | 'csv' | 'json'
/** Sem `deckId`, a coleção inteira. O agendamento só existe nos pacotes do Anki. */
export type ExportRequest = { scheduling: boolean; deckId?: undefined } | { scheduling: boolean; deckId: number; format: ExportFormat }
/** `message` já vem pronto para a pessoa e diz o que a correção faz. `ids` traz no máximo 100. */
export type Issue = { code: string; message: string; count: number; ids: number[] }
export type MediaCheck = { orphans: { filename: string; size_bytes: number; kind: string }[]; missing: { filename: string }[] }
type Rate = { total: number; passed: number; rate: number | null }
type Buckets = { label: string; count: number }[]
export interface CardsStats {
  true_retention: Record<'today' | 'week' | 'month' | 'year', Record<'young' | 'mature' | 'all', Rate>>
  desired_retention: number
  future_due: { daily: number[]; next_7: number; next_30: number; next_90: number } // daily[0] é hoje, com o acumulado
  maturity: Record<'new' | 'learning' | 'young' | 'mature' | 'suspended', number>
  distributions: { stability: Buckets; difficulty: Buckets }
  hours: { by_hour: { hour: number; total: number; rate: number | null }[]; best_hour: number | null }
  calendar: { date: string; count: number }[] // só dias com estudo, em ordem, nos últimos 365
}
export type Log = { reviewed_at: string; rating: number; interval_days?: number }

const found = ({ q, mode, sort, order }: BrowserQuery, more: Record<string, string>) => root + '/browser?' + new URLSearchParams({ q, mode, sort, order, ...more })

async function checked(path: string, init?: RequestInit) {
  const res = await authFetch(root + path, init)
  if (!res.ok) throw new Error('Não foi possível carregar o arquivo.')
  return res
}

/** Envio de mídia: dá para cancelar, e a recusa traz a explicação do servidor. */
async function storeMedia(path: string, init: RequestInit): Promise<Stored> {
  const res = await authFetch(root + '/media/' + path, { ...init, method: 'POST' })
  if (!res.ok) throw await errorFromResponse(res)
  return res.json()
}

// A fonte japonesa (1,9 MB) é baixada uma vez e fica guardada enquanto o app estiver aberto.
// Guardamos o Blob, e não uma URL blob:, porque a URL pertence à origem do app: o iframe isolado
// tem outra origem e o navegador recusaria a fonte. O Blob viaja por referência, sem copiar os bytes.
let fontFile: Promise<Blob> | undefined

/** Baixa a fonte dos cards. É um arquivo do próprio app, por isso dispensa a sessão do authFetch. */
export function japaneseFont() {
  return fontFile ??= fetch(fontUrl).then(res => {
    if (!res.ok) throw new Error('Fonte japonesa indisponível.')
    return res.blob()
  }).catch(err => { fontFile = undefined; throw err })
}

export const cardsApi = {
  decks: () => api.get<{ decks: Deck[]; today_count?: number }>(root + '/decks'),
  createDeck: (name: string) => api.post(root + '/decks', { name }),
  // Repetir o mesmo pedido devolve o mesmo revision_id (null: nada mudou).
  editDeck: (id: number, changes: { name?: string; preset_id?: number; lang?: string }) =>
    api.patch<{ deck: Deck; revision_id: number | null }>(root + '/decks/' + id, changes),
  deleteDeck: (id: number) => api.del<FilteredDone>(root + '/decks/' + id),
  filtered: (call: FilteredCall): Promise<FilteredDone> => call.do === 'create' ? api.post(root + '/decks/filtered', call.body)
    : call.do === 'delete' ? cardsApi.deleteDeck(call.id)
    : api.post(root + '/decks/' + call.id + '/' + call.do, call.do === 'rebuild' ? call.changes : {}),
  override: (id: number, changes: { new_today?: number; reviews_today?: number }) => api.post(root + '/decks/' + id + '/override', changes),
  presets: () => api.get<{ presets: Preset[] }>(root + '/presets'),
  // Criar não devolve revision_id: o desfazer é apagar.
  createPreset: (body: PresetValues & { fsrs_weights?: number[] }) => api.post<{ preset: Preset }>(root + '/presets', body),
  editPreset: (id: number, changes: Partial<PresetValues>) => api.patch<{ preset: Preset; revision_id: number | null }>(root + '/presets/' + id, changes),
  deletePreset: (id: number) => api.del<{ revision_id: number }>(root + '/presets/' + id),
  // Só calcula, sem gravar; pode levar uns 20 s.
  optimize: (id: number) => api.post<Optimized>(root + '/presets/' + id + '/optimize', {}),
  // Chame só depois da aprovação da pessoa. Repetir devolve o mesmo revision_id (null: nada mudou).
  applyWeights: (id: number, weights: number[]) =>
    api.post<{ duplicate: boolean; revision_id: number | null }>(root + '/presets/' + id + '/optimize/apply', { weights, aprovado: true }),
  simulate: (id: number, retentions: number[]) => api.post<Simulation>(root + '/presets/' + id + '/simulate', { retentions, days: 90 }),
  // A IA só propõe: nada é gravado.
  suggest: (noteId: string) => api.post<{ note_title: string; sugestoes: Suggestion[] }>(root + '/bridges/note/' + encodeURIComponent(noteId) + '/suggest', {}),
  bridge: (call: BridgeCall) => call.do === 'note'
    ? api.post<BridgeDone>(root + '/bridges/note/' + encodeURIComponent(call.noteId) + '/cards', call.body)
    : api.post<BridgeDone>(root + '/bridges/tutor', { bullet_id: call.bullet_id }),
  undoBridge: (lot: BridgeLot) => api.post(root + '/bridges/undo', lot),
  models: () => api.get<{ notetypes: Model[] }>(root + '/notetypes'),
  model: (id: number) => api.get<{ notetype: Model }>(root + '/notetypes/' + id),
  createModel: (body: NewModel) => api.post<{ notetype: Model; revision_id: number }>(root + '/notetypes', body),
  editModel: (id: number, changes: ModelPatch) => api.patch<ModelSaved>(root + '/notetypes/' + id, changes),
  deleteModel: (id: number) => api.del<{ revision_id: number }>(root + '/notetypes/' + id),
  undoStructure: (on: Structure, revision_id: number) => api.post(root + '/' + on + '/undo', { revision_id }),
  notetypes: () => api.get<{ notetypes: NoteType[] }>(root + '/notetypes'),
  // Nas gravações com client_op_id, repetir o mesmo pedido devolve o resultado original sem gravar de novo.
  stickyField: (id: number, field: string, sticky: boolean, client_op_id: string) =>
    api.patch<{ duplicate: boolean; previous: boolean }>(root + '/notetypes/' + id + '/sticky', { field, sticky, client_op_id }),
  note: (id: number) => api.get<{ note: Note }>(root + '/notes/' + id),
  // note null: repetição de uma nota que já foi apagada.
  createNote: (body: NewNote | NewOcclusion) => api.post<{ duplicate: boolean; note: Note | null; revision_id: number }>(root + '/notes', body),
  // revision_id null: o servidor já estava assim e não gravou nada.
  // avisos: textos prontos para a pessoa, como um card apagado antes que não voltou.
  updateNote: (id: number, changes: NoteChanges) => api.patch<{ duplicate: boolean; note: Note | null; revision_id: number | null; avisos?: string[] }>(root + '/notes/' + id, changes),
  deleteNote: (id: number) => api.del<{ duplicate: boolean; note_id: number; cards: number; revision_id: number }>(root + '/notes/' + id),
  undoNote: (revision_id: number) => api.post<{ note: Note | null }>(root + '/notes/undo', { revision_id }),
  duplicates: (body: { notetype_id: number; fields: Record<string, string>; exclude_note_id?: number }) =>
    api.post<{ duplicates: Duplicate[] }>(root + '/notes/duplicates', body),
  proposals: (status?: Proposal['status']) => api.get<{ proposals: Proposal[] }>(root + '/proposals?limit=100' + (status ? '&status=' + status : '')),
  proposal: (id: string) => api.get<{ proposal: Proposal }>(root + '/proposals/' + id),
  // Repetir a mesma ação devolve duplicate: true sem gravar de novo.
  decide: (id: string, action: ProposalAction) => api.post<{ duplicate: boolean; proposal: Proposal }>(root + '/proposals/' + id + '/' + action, {}),
  browser: ({ limit, offset, ...query }: BrowserQuery & { limit: number; offset: number }) =>
    api.get<{ total: number; rows: Row[] }>(found(query, { limit: String(limit), offset: String(offset) })),
  // Até 50 mil ids: `total` pode ser maior.
  browserIds: (query: BrowserQuery) => api.get<{ total: number; ids: number[] }>(found(query, { ids_only: 'true' })),
  /** Contagens da árvore de filtros no escopo inteiro, não só nas linhas carregadas. */
  facets: (scope: string) => api.get<Facets>(root + '/browser/facets?' + new URLSearchParams({ q: scope })),
  // Só conta o que seria afetado; nada é gravado. Apagar alcança a nota inteira, por isso tem conta própria.
  bulkReach: (target: BulkTarget, whole: boolean) => cardsApi.bulk({ ...target, ...(whole ? { action: 'delete' } : { action: 'suspend', suspended: true }), approved: false }) as Promise<{ cards: number; notes: number }>,
  // Aprovada, devolve revision_id (null: nada mudou). Repetir o mesmo client_op_id não aplica duas vezes.
  bulk: (body: BulkBody): Promise<{ cards?: number; notes?: number; revision_id?: number | null; changed_cards?: number; avisos?: string[]; created_deck?: { id: number; name: string } }> => api.post(root + '/browser/bulk', body),
  // `deck_removed` false: os cards voltaram, mas o subbaralho criado ficou, porque já tem outra coisa nele.
  undoBulk: (revision_id: number) => api.post<{ deck_removed?: boolean } | undefined>(root + '/browser/bulk/undo', { revision_id }),
  stats: (deckId?: number) => api.get<CardsStats>(root + '/stats' + (deckId ? '?deck_id=' + deckId : '')),
  // `missing`: quantas mídias citadas o servidor não encontrou.
  exportFile: async (request: ExportRequest, signal: AbortSignal) => {
    const extension = request.deckId ? request.format : 'colpkg'
    const path = '/export/' + (request.deckId ?? 'collection') + '.' + extension + (extension.endsWith('pkg') ? '?scheduling=' + request.scheduling : '')
    const res = await authFetch(root + path, { signal })
    if (!res.ok) throw await errorFromResponse(res)
    return { blob: await res.blob(), name: attachmentName(res.headers.get('Content-Disposition')) ?? 'flashcards.' + extension,
      missing: Number(res.headers.get('X-Export-Warnings')) || 0 }
  },
  checkDatabase: () => api.get<{ issues: Issue[] }>(root + '/maintenance/database'),
  checkMedia: () => api.get<MediaCheck>(root + '/maintenance/media'),
  // Chame só depois da aprovação da pessoa. `revision_id` null: nada mudou.
  // Repetir o mesmo client_op_id devolve a resposta original com `duplicate: true`, sem aplicar de novo.
  care: async ({ filenames, client_op_id }: CareCall): Promise<CareDone> => {
    if (!filenames) {
      const { fixed, ...rest } = await api.post<Omit<CareDone, 'count'> & { fixed: number }>(root + '/maintenance/database/fix', { approved: true, client_op_id })
      return { ...rest, count: fixed }
    }
    const { removed, ...rest } = await api.post<Omit<CareDone, 'count'> & { removed: number }>(root + '/maintenance/media/cleanup', { approved: true, filenames, client_op_id })
    return { ...rest, count: removed }
  },
  // `kept`: itens que mudaram depois e ficaram como estão.
  undoCare: (revision_id: number) => api.post<{ duplicate: boolean; kept: number }>(root + '/maintenance/undo', { revision_id }),
  config: () => api.get<{ config: Preferences }>(root + '/config'),
  configure: (changes: Partial<Preferences>) => api.patch(root + '/config', changes),
  queue: (mode: Mode, deckId?: number, limit = 10) => {
    const params = new URLSearchParams({ mode, limit: String(limit) })
    if (deckId) params.set('deck_id', String(deckId))
    return api.get<Queue>(root + '/queue?' + params)
  },
  recovery: () => api.get<{ has_backlog: boolean; options: unknown[] }>(root + '/recovery-options'),
  smooth: (approved: boolean, deck_id?: number, daily_cap?: number) => api.post<{ applied: boolean; total: number }>(root + '/backlog/smooth', { horizon_days: 7, deck_id, daily_cap, approved }),
  review: (body: Review) => api.post<{ card: Memory; buried_sibling_ids?: number[]; revlog?: Log; leech: boolean; idempotent_replay: boolean }>(root + '/review', body),
  // O client_rev_id diz qual revisão desfazer: repetir o pedido após uma queda de rede nunca desfaz outra.
  undo: (card_id: number, client_rev_id: string) => api.post(root + '/review/undo', { card_id, client_rev_id }),
  details: (id: number) => api.get<{ card: Memory & { note_id?: number }; revlog?: Log[]; history?: Log[] }>(root + '/cards/' + id),
  bury: (scope: 'cards' | 'notes', id: number, buried = true) => api.post<Changed>(root + '/' + scope + '/' + id + '/bury', { buried }),
  suspend: (scope: 'cards' | 'notes', id: number, suspended = true) => api.post<Changed>(root + '/' + scope + '/' + id + '/suspend', { suspended }),
  flag: (id: number, flag: number) => api.post(root + '/cards/' + id + '/flag', { flag }),
  preview: async (file: File): Promise<Preview> => {
    const body = new FormData()
    body.append('file', file)
    return (await checked('/import/preview', { method: 'POST', body })).json()
  },
  commit: (body: Commit) => api.post(root + '/import/commit', body),
  upload: (file: File, signal: AbortSignal) => {
    const body = new FormData()
    body.append('file', file)
    return storeMedia('upload', { body, signal })
  },
  tts: (text: string, lang: 'ja' | 'en' | 'pt', signal: AbortSignal) =>
    storeMedia('tts', { body: JSON.stringify({ text, lang }), headers: { 'Content-Type': 'application/json' }, signal }),
  media: async (name: string) => {
    if (!name || /[\\/\0]/.test(name) || /^\.+$/.test(name)) throw new Error('Nome de mídia inválido.')
    return (await checked('/media/' + encodeURIComponent(name))).blob()
  },
}
