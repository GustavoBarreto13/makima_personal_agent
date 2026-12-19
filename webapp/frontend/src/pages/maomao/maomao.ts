// Tipos, rótulos e cliente tipado da Maomao (spec 084). A tela liga o design à API; o design/ nunca chama a rede.
import { api, authFetch, apiUrl } from '../../lib/api'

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
  vision_json?: { foods?: string[]; texture_prep?: string; summary?: string; confidence?: string }
  emotion_chips: string[]
  digestive_feedback: string | null
  notes: string
  eaten_at: string | null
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
  hydration: { total_ml: number; bottles: number; label: string }
}

export const getDay = (day = today()) => api.get<DayData>(`${base}/day?date=${day}`)
export const getBottles = () => api.get<{ bottles: Bottle[] }>(`${base}/bottles`)
export const getRange = (start: string) =>
  api.get<{ days: { day: string; gut_state: GutState; blocks_nourished: number; meals: Meal[] }[] }>(`${base}/week?start=${start}`)
export const getSymptoms = (days = 7) => api.get<{ symptoms: Symptom[] }>(`${base}/symptoms?days=${days}`)

/** Foto do prato servida pelo backend (precisa de sessão; nunca é uma URL pública). */
export const photoUrl = (id: string) => apiUrl(`${base}/photos/${id}`)

/** Envia a foto: guarda, lê com a IA e (com `save`) já registra a refeição. Erros viram mensagem legível. */
export async function sendPhoto(file: File, fields: { day: string; block: Block; portion: Portion }) {
  const form = new FormData()
  form.append('file', file)
  form.append('day', fields.day)
  form.append('block', fields.block)
  form.append('portion_eaten', fields.portion)
  form.append('save_meal', 'true')
  const res = await authFetch(`${base}/meals/analyze-photo`, { method: 'POST', body: form })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(typeof err.detail === 'string' ? err.detail : 'Não foi possível enviar a foto.')
  }
  return (await res.json()) as { photo_id: string; vision_failed: boolean; meal: Meal }
}

/** Texto neutro do total de água do dia (sem meta). */
export const liters = (ml: number) => (ml < 1000 ? `${ml} ml` : `${(ml / 1000).toFixed(1).replace('.', ',')} L`)
