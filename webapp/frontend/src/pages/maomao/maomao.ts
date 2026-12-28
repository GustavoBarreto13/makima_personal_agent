// Tipos, rótulos e cliente tipado da Maomao (spec 084). A tela liga o design à API; o design/ nunca chama a rede.
import { cleanImage } from '../../media/prepareImage'
import { api, authFetch, apiUrl, errorFromResponse } from '../../lib/api'

export const base = '/api/maomao'

/** Data de hoje no fuso de São Paulo (nunca toISOString, que vira o dia seguinte depois das 21h). */
export const today = () => new Intl.DateTimeFormat('sv-SE', { timeZone: 'America/Sao_Paulo' }).format(new Date())

export type GutState = 'estavel' | 'sensivel' | 'crise'
export type Block = 'cafe_manha' | 'almoco' | 'cafe_tarde' | 'janta' | 'pequena_dose'
export type Portion = 'tudo' | 'metade' | 'poucas_garfadas' | 'nao_consegui'

export const gutLabels: Record<GutState, string> = { estavel: 'Dia bom', sensivel: 'Intestino sensível', crise: 'Em crise' }
export const blockLabels: Record<Block, string> = {
  cafe_manha: 'Café da manhã',
  almoco: 'Almoço',
  cafe_tarde: 'Café da tarde',
  janta: 'Janta',
  pequena_dose: 'Pequena dose',
}
export const mainBlocks: Block[] = ['cafe_manha', 'almoco', 'cafe_tarde', 'janta']
export const portionLabels: Record<Portion, string> = {
  tudo: 'Comi tudo',
  metade: 'Boa parte',
  poucas_garfadas: 'Só umas garfadas',
  nao_consegui: 'Não consegui agora',
}
export const chipLabels: Record<string, string> = {
  tranquilo: 'Tranquilo',
  sem_fome_mas_me_cuidei: 'Sem fome, mas me cuidei',
  tenso: 'Tenso',
  enjoado: 'Enjoado',
  exausto: 'Exausto',
  com_prazer: 'Com prazer',
}
export const feedbackLabels: Record<string, string> = { caiu_bem: 'Caiu super bem', desconforto_leve: 'Desconforto leve', dor: 'Deu dor' }
export const consistencyLabels: Record<string, string> = { dura: 'Dura', normal: 'Normal', pastosa: 'Pastosa', liquida: 'Líquida' }
export const levelLabels = ['Nada', 'Leve', 'Moderado', 'Intenso']

export type Meal = {
  id: number
  day: string
  block: Block
  status: 'planejado' | 'consumido' | 'resgate' | 'pulado'
  title: string
  portion_eaten: Portion | null
  photo_id: string | null
  vision_json?: Vision
  emotion_chips: string[]
  digestive_feedback: string | null
  notes: string
  eaten_at: string | null
  recipe_ids?: number[]
}
export type Symptom = {
  id: number
  day: string
  recorded_at: string
  gases: number | null
  distensao: number | null
  dor: number | null
  frequencia: number | null
  consistencia: string | null
  notes: string
}
export type Supplement = { id: number; name: string; dose_note: string; reminder_time: string | null; taken: boolean }
export type Bottle = { id: number; name: string; volume_ml: number }
export type DayData = {
  day: string
  daily_state: { gut_state: GutState; sleep_quality?: number | null; stress_level?: number | null; fatigue_level?: number | null }
  violet_context: { available: boolean; emotions: { name: string; intensity: number }[] }
  suggestions: { hide_heavy: boolean; highlight_rescue: boolean }
  meals: Meal[]
  blocks_nourished: number
  symptoms: Symptom[]
  supplements: Supplement[]
  hydration: { total_ml: number; bottles: number; label: string; logs?: HydrationLog[] }
}
/** Um registro de líquido do dia (a lista pode vir vazia ou ausente: tratar sempre com `?? []`). */
export type HydrationLog = { id: number; bottle_id: number | null; quantity: number; volume_ml: number; kind?: string; recorded_at?: string }
export type Vision = { foods?: string[]; texture_prep?: string; nutrient_groups?: string[]; confidence?: string; summary?: string }
export const liquidKinds: Record<string, string> = { agua: 'Água', caldo: 'Caldo', shake: 'Shake', cha: 'Chá', outro: 'Outro' }
export const levelWords = ['', 'Baixo', 'Médio', 'Alto']
export const sleepWords = ['', 'Ruim', 'Ok', 'Bom']

export const getDay = (day = today()) => api.get<DayData>(`${base}/day?date=${day}`)
export const getBottles = () => api.get<{ bottles: Bottle[] }>(`${base}/bottles`)
export type RangeDay = { day: string; gut_state: GutState; blocks_nourished: number; meals: Meal[] }
export const getRange = (start: string, days = 7) => api.get<{ days: RangeDay[] }>(`${base}/week?start=${start}&days=${days}`)

/** Escolhe singular ou plural pelo número (1 → singular; 0 e demais → plural). */
export const pluralize = (n: number, singular: string, plural: string) => (n === 1 ? singular : plural)

/** Soma `n` dias a uma data "AAAA-MM-DD" usando só partes locais (nunca toISOString, que muda de dia por fuso). */
export function addDays(iso: string, n: number): string {
  const [y, m, d] = iso.split('-').map(Number)
  const date = new Date(y, m - 1, d + n)
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`
}
/** Segunda-feira da semana de uma data (a semana da Maomao vai de segunda a domingo). */
export function mondayOf(iso: string): string {
  const [y, m, d] = iso.split('-').map(Number)
  const dow = new Date(y, m - 1, d).getDay()
  return addDays(iso, -((dow + 6) % 7))
}
export const weekdayShort = ['Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sáb', 'Dom']
export const getSymptoms = (days = 7) => api.get<{ symptoms: Symptom[] }>(`${base}/symptoms?days=${days}`)

/** Foto do prato servida pelo backend (precisa de sessão; nunca é uma URL pública). */
export const photoUrl = (id: string) => apiUrl(`${base}/photos/${id}`)

/** Guarda a foto sem ler: nada vai para uma IA. */
export async function keepPhoto(file: File): Promise<string> {
  const form = new FormData()
  form.append('file', await cleanImage(file))
  const res = await authFetch(`${base}/meals/photo`, { method: 'POST', body: form })
  if (!res.ok) throw await errorFromResponse(res)
  return ((await res.json()) as { photo: { id: string } }).photo.id
}

/** Envia a foto: guarda, lê com a IA e (com `save`) já registra a refeição. Erros viram mensagem legível. */
export async function sendPhoto(file: File, fields: { day: string; block: Block; portion: Portion }, save = true) {
  const form = new FormData()
  form.append('file', await cleanImage(file))
  form.append('day', fields.day)
  form.append('block', fields.block)
  form.append('portion_eaten', fields.portion)
  form.append('save_meal', save ? 'true' : 'false')
  const res = await authFetch(`${base}/meals/analyze-photo`, { method: 'POST', body: form })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(typeof err.detail === 'string' ? err.detail : 'Não foi possível enviar a foto.')
  }
  return (await res.json()) as { photo_id: string; vision_failed: boolean; vision?: Vision; meal?: Meal }
}

/** Texto neutro do total de água do dia (sem meta). */
export const liters = (ml: number) => (ml < 1000 ? `${ml} ml` : `${(ml / 1000).toFixed(1).replace('.', ',')} L`)

// ── Fatia 2: receitas, freezer e compras ─────────────────────────────────────

export type RecipeCategory = 'carboidrato' | 'proteina' | 'legume_complemento' | 'prato_completo' | 'resgate'
export type PrepEnergy = 'zero_esforco' | 'rapida' | 'fim_de_semana'
export type ThawAcceptance = 'otima' | 'boa' | 'melhor_fresco' | 'nao_testado'
export type DigestibilityTag = 'segura_crise' | 'macia' | 'alta_densidade' | 'dias_estaveis'

export const recipeCategoryLabels: Record<RecipeCategory, string> = {
  carboidrato: 'Carboidratos',
  proteina: 'Proteínas',
  legume_complemento: 'Legumes e complementos',
  prato_completo: 'Pratos completos',
  resgate: 'Resgate de Apetite Zero',
}
export const prepEnergyLabels: Record<PrepEnergy, string> = {
  zero_esforco: 'Zero esforço',
  rapida: 'Rápida',
  fim_de_semana: 'Fim de semana',
}
export const thawLabels: Record<ThawAcceptance, string> = {
  otima: 'Descongela muito bem',
  boa: 'Descongela bem',
  melhor_fresco: 'Melhor fresco',
  nao_testado: 'Ainda não testei',
}
export const digestibilityLabels: Record<DigestibilityTag, string> = {
  segura_crise: 'Segura em crise',
  macia: 'Macia',
  alta_densidade: 'Alta densidade',
  dias_estaveis: 'Para dias estáveis',
}

export type RecipeIngredient = { name: string; qty: number | null; unit: string }
export type Recipe = {
  id: number
  name: string
  category: RecipeCategory
  digestibility_tags: DigestibilityTag[]
  prep_energy: PrepEnergy
  flavor_pref: string
  texture_note: string
  thaw_acceptance: ThawAcceptance | null
  sensitive_adaptation: string
  is_safe_food: boolean
  is_lifesaver_kit: boolean
  ingredients: RecipeIngredient[]
  steps: string[]
  servings_base: number
  freezer_portions?: number
}
/** Rascunho vindo da importação por texto: o mesmo formato, sem id e ainda não salvo. */
export type RecipeDraft = Partial<Omit<Recipe, 'id'>> & { name: string; category: RecipeCategory }
export type FreezerItem = {
  id: number
  recipe_id: number
  portions_available: number
  low_threshold: number
  prepared_at: string
  name: string
  category: RecipeCategory
  is_safe_food: boolean
  thaw_acceptance: ThawAcceptance | null
}
export type LowSafeAlert = { recipe_id: number; name: string; portions: number; message: string }
/** Contrato mínimo: só `name`, `qty` e `source_recipes` são garantidos; `unit` e `line` podem faltar. */
export type ShoppingItem = { name: string; qty: number | null; unit?: string; source_recipes: string[]; line?: string }

export const getRecipes = (filters: { category?: string; safe_only?: boolean; gut_state?: string } = {}) => {
  const q = new URLSearchParams()
  if (filters.category) q.set('category', filters.category)
  if (filters.safe_only) q.set('safe_only', 'true')
  if (filters.gut_state) q.set('gut_state', filters.gut_state)
  const text = q.toString()
  return api.get<{ recipes: Recipe[] }>(`${base}/recipes${text ? `?${text}` : ''}`)
}
export const getFreezer = () => api.get<{ items: FreezerItem[]; low_safe_alerts: LowSafeAlert[] }>(`${base}/freezer`)
export const adjustFreezer = (id: number, delta: number) => api.patch(`${base}/freezer/${id}`, { delta })
export const importRecipeText = (text: string) => api.post<{ draft_recipe: RecipeDraft }>(`${base}/recipes/import`, { text_or_url: text })
export const seedNutritionistBase = () => api.post<{ inserted: number; message: string }>(`${base}/recipes/seed`, {})
export const previewShopping = (body: { start_date?: string; end_date?: string; include_lifesaver_kit?: boolean; recipe_ids?: number[]; include_planned?: boolean }) =>
  api.post<{ items: ShoppingItem[]; start_date: string; end_date: string }>(`${base}/shopping/preview`, body)
export const sendShoppingToNami = (items: { name: string; qty: number | null; unit: string }[], listName = 'Mercado') =>
  api.post<{ sent_count: number; list_name: string }>(`${base}/shopping/send-nami`, { items, list_name: listName })

/** Porções somadas de cada receita no freezer (ignora lotes zerados). */
export function portionsByRecipe(items: FreezerItem[]): Map<number, number> {
  const totals = new Map<number, number>()
  for (const i of items) totals.set(i.recipe_id, (totals.get(i.recipe_id) ?? 0) + i.portions_available)
  return totals
}

/** Escala as quantidades do Modo Cozinha (itens sem quantidade ficam como estão). */
export const scaleQty = (qty: number | null, factor: number) => (qty === null ? null : Math.round(qty * factor * 100) / 100)
/** Número em pt-BR sem zeros à toa (1,5 · 2). */
export const fmtQty = (n: number) => String(n).replace('.', ',')

// ── Fatia 3: apoio psicogastro, experimentos, padrões e relatório ────────────

export type Situation = 'bloqueio' | 'comi_algo_que_fez_mal' | 'nao_consegui_comer'
export const situationLabels: Record<Situation, string> = {
  bloqueio: 'Travei na hora de comer',
  comi_algo_que_fez_mal: 'Comi algo que me fez mal',
  nao_consegui_comer: 'Não consegui comer',
}
export type RescueOption = { id: number | null; name: string; texture_note?: string }
export type DifficultSupport = {
  breathing_steps: { seconds: number; text: string }[]
  breathing_total_seconds: number
  three_bites_prompt: string
  rescue_options: RescueOption[]
  welcome_message?: string
  recovery_24h?: { when: string; text: string }[]
}
export const getDifficultSupport = (situacao: Situation, gut = '') =>
  api.get<DifficultSupport>(`${base}/support/difficult-meal?situacao=${situacao}${gut ? `&gut_state=${gut}` : ''}`)

export type Verdict = 'persist' | 'pivot' | 'pause'
export const verdictLabels: Record<Verdict, string> = { persist: 'Manter', pivot: 'Adaptar', pause: 'Pausar' }
export type Experiment = {
  id: number
  title: string
  hypothesis: string | null
  why: string | null
  start_date: string
  end_date: string
  status: 'active' | 'paused' | 'completed'
  verdict: Verdict | null
  review: string | null
  periods_done: number
  action?: string | null
  logged_current: boolean
  days_remaining: number | null
  task?: { id: number; due_date: string | null } | null
}
export const getExperiments = () => api.get<{ active_experiment: Experiment | null; recent: Experiment[] }>(`${base}/experiments`)
export const createExperiment = (body: { title: string; hypothesis: string; action: string; days: number }) =>
  api.post<{ experiment: Experiment }>(`${base}/experiments`, body)
export const logExperiment = (id: number, outcome: 'fiz' | 'nao_fiz') => api.post(`${base}/experiments/${id}/log`, { outcome })
export const reviewExperiment = (id: number, verdict: Verdict, review: string) =>
  api.post(`${base}/experiments/${id}/review`, { verdict, review })

export type TimelineDay = {
  day: string
  gut_state: GutState | null
  sleep_quality: number | null
  stress_level: number | null
  fatigue_level: number | null
  violet_emotions: string[]
  violet: { name: string; intensity: number | null }[]
  frequencia_max: number | null
  consistencias: string[]
  has_symptoms: boolean
  blocks_nourished: number
  confounded: boolean
  note: string
}
export type Stats = {
  start: string
  end: string
  days: number
  top_safe_foods: { title: string; times: number; confirmed_count: number; consumed_count: number }[]
  gentle_thermometer: { days_in_period: number; days_with_care: number; blocks_nourished: number; message: string }
  appetite_windows: { window: string; count: number }[]
  multifactor_timeline: TimelineDay[]
  supplement_summary: string
  hydration_daily_ml: { day: string; total_ml: number }[]
  weight_series: { day: string; weight_kg: number }[]
}
export const getStats = (days: number) => api.get<Stats>(`${base}/stats?days=${days}`)
export const getReport = (days = 30) => api.get<{ markdown: string }>(`${base}/report?days=${days}&format=markdown`)

/** "2026-12-18" → "18/12" (sem criar Date, para não mudar de dia por fuso). */
export const shortDay = (iso: string) => `${iso.slice(8, 10)}/${iso.slice(5, 7)}`

export function symptomText(s: Symptom): string {
  const parts: string[] = []
  if (s.gases != null) parts.push(`gases ${levelLabels[s.gases].toLowerCase()}`)
  if (s.distensao != null) parts.push(`distensão ${levelLabels[s.distensao].toLowerCase()}`)
  if (s.dor != null) parts.push(`dor ${levelLabels[s.dor].toLowerCase()}`)
  if (s.frequencia != null) parts.push(`${s.frequencia}x ao banheiro`)
  if (s.consistencia) parts.push(consistencyLabels[s.consistencia].toLowerCase())
  return [parts.join(' · '), s.notes].filter(Boolean).join(' — ')
}

const createdKeys = { meals: 'meal', hydration: 'log', weight: 'weight', symptoms: 'symptom' } as const

/** Só oferece Desfazer quando a resposta identifica o registro criado. */
export function undoCreated(resource: keyof typeof createdKeys) {
  return (result: unknown) => {
    const record = (result as Record<string, { id?: number }> | null)?.[createdKeys[resource]]
    const id = record?.id
    if (!id || !Number.isSafeInteger(id)) return
    return () => api.del(`${base}/${resource}/${id}`)
  }
}
