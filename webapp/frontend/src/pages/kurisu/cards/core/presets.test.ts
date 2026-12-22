import { expect, it } from 'vitest'
import { formatSteps, parseSteps, presetForm, readPreset, type Preset } from './presets'

export const preset: Preset = {
  id: 1, name: 'Padrão', new_per_day: 15, reviews_per_day: 200, learning_steps_sec: [60, 600], relearning_steps_sec: [600], desired_retention: 0.9,
  fsrs_weights: [], max_interval_days: 36500, easy_days: [1, 1, 1, 1, 1, 1, 1], bury_new_siblings: true, bury_review_siblings: true,
  bury_interday_learning_siblings: true, leech_threshold: 8, leech_action: 'tag_only', review_sort_order: 'due_asc', new_mix_mode: 'after', autoplay_audio: true,
}

it('passos vão e voltam no formato do Anki', () => {
  expect(formatSteps([30, 60, 600, 5400, 3600, 86400])).toBe('30s 1m 10m 90m 1h 1d')
  expect(parseSteps('30s 1m 10  90m 1h, 1d')).toEqual([30, 60, 600, 5400, 3600, 86400])
  expect(parseSteps('1,5h')).toEqual([5400])
  expect(parseSteps('')).toEqual([])
  for (const bad of ['abc', '0m', '-1m', '400d', '1x']) expect(parseSteps(bad)).toBeUndefined()
})

it('envia só o que mudou', () => {
  const form = presetForm(preset)
  expect(readPreset(form, preset)).toEqual({ changes: {}, errors: {} })
  expect(readPreset({ ...form, new_per_day: '5', learning_steps_sec: '5m', desired_retention: 0.85 }, preset).changes)
    .toEqual({ new_per_day: 5, learning_steps_sec: [300], desired_retention: 0.85 })
  // Outra escrita do mesmo passo não é mudança.
  expect(readPreset({ ...form, learning_steps_sec: '60s 10' }, preset).changes).toEqual({})
})

it('diz o que ajustar em cada campo', () => {
  const { errors } = readPreset({ ...presetForm(preset), name: ' ', new_per_day: '', reviews_per_day: '1.5', max_interval_days: '0', learning_steps_sec: 'dez' }, preset)
  expect(Object.keys(errors).sort()).toEqual(['learning_steps_sec', 'max_interval_days', 'name', 'new_per_day', 'reviews_per_day'])
})
