// Regras puras das opções de baralho (presets): sem React, sem DOM e sem rede.

export interface Preset {
  id: number; name: string; new_per_day: number; reviews_per_day: number
  learning_steps_sec: number[]; relearning_steps_sec: number[]
  desired_retention: number; fsrs_weights: number[]; max_interval_days: number
  easy_days: number[] // segunda a domingo, de 0 a 1
  bury_new_siblings: boolean; bury_review_siblings: boolean; bury_interday_learning_siblings: boolean
  leech_threshold: number; leech_action: string; review_sort_order: string; new_mix_mode: string; autoplay_audio: boolean
}
export type PresetValues = Omit<Preset, 'id' | 'fsrs_weights'>

const UNITS = { d: 86400, h: 3600, m: 60, s: 1 }
const MAX_STEP = 31_536_000 // um ano, o limite do servidor

/** `[60, 600]` → `1m 10m`. */
export const formatSteps = (steps: readonly number[]) => steps.map(sec => {
  const [unit, size] = Object.entries(UNITS).find(([, size]) => sec % size === 0)!
  return sec / size + unit
}).join(' ')

/** `1m 10m` → `[60, 600]`. Sem unidade, são minutos, como no Anki. Vazio se não der para entender. */
export function parseSteps(text: string): number[] | undefined {
  const steps = text.trim().split(/,?\s+/).filter(Boolean).map(part => {
    const match = /^(\d+(?:[.,]\d+)?)([smhd]?)$/i.exec(part)
    return match ? Math.round(+match[1].replace(',', '.') * UNITS[(match[2].toLowerCase() || 'm') as keyof typeof UNITS]) : 0
  })
  return steps.every(sec => sec >= 1 && sec <= MAX_STEP) ? steps : undefined
}

const NUMBERS = { new_per_day: [0, 100_000], reviews_per_day: [0, 100_000], max_interval_days: [1, 36_500], leech_threshold: [1, 1000] } as const
const STEPS = ['learning_steps_sec', 'relearning_steps_sec'] as const
type Typed = keyof typeof NUMBERS | typeof STEPS[number]
/** Números e passos ficam como texto enquanto a pessoa digita. */
export type PresetForm = Omit<PresetValues, Typed> & Record<Typed, string>
export type PresetErrors = Partial<Record<keyof PresetForm, string>>

export function presetForm({ id: _id, fsrs_weights: _weights, ...p }: Preset): PresetForm {
  return { name: p.name, desired_retention: p.desired_retention, easy_days: p.easy_days, bury_new_siblings: p.bury_new_siblings,
    bury_review_siblings: p.bury_review_siblings, bury_interday_learning_siblings: p.bury_interday_learning_siblings, leech_action: p.leech_action,
    review_sort_order: p.review_sort_order, new_mix_mode: p.new_mix_mode, autoplay_audio: p.autoplay_audio,
    new_per_day: String(p.new_per_day), reviews_per_day: String(p.reviews_per_day), max_interval_days: String(p.max_interval_days),
    leech_threshold: String(p.leech_threshold), learning_steps_sec: formatSteps(p.learning_steps_sec), relearning_steps_sec: formatSteps(p.relearning_steps_sec) }
}

export const equalValue = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b)

/** Lê o formulário: o que mudou em relação a `base` e o que falta ajustar. */
export function readPreset(form: PresetForm, base: Preset) {
  const errors: PresetErrors = {}
  const values: Record<string, unknown> = { ...form, name: form.name.trim() }
  if (!values.name) errors.name = 'Dê um nome a estas opções.'
  for (const [key, [min, max]] of Object.entries(NUMBERS) as [keyof typeof NUMBERS, readonly [number, number]][]) {
    const text = form[key].trim()
    values[key] = Number(text)
    if (!/^\d+$/.test(text) || +text < min || +text > max) errors[key] = `Use um número inteiro de ${min} a ${max.toLocaleString('pt-BR')}.`
  }
  for (const key of STEPS) {
    values[key] = parseSteps(form[key])
    if (!values[key]) errors[key] = 'Escreva como 1m 10m 1d (s, m, h ou d).'
  }
  const changes = Object.fromEntries(Object.entries(values).filter(([key, value]) =>
    !(key in errors) && !equalValue(value, base[key as keyof Preset]))) as Partial<PresetValues>
  return { changes, errors }
}
