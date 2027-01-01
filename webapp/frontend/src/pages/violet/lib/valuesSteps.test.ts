// Continuar a Avaliação dos Valores de onde parou (bug: fechar a aba voltava para a primeira tela).
import { describe, expect, it } from 'vitest'
import type { ScoreKey, ValuesArea, ValuesGuide } from '../types'
import { buildSteps, resumeIndex, stepId } from './valuesSteps'

const guide = {
  intro: [{ title: 'a', body: '' }],
  domains: ['familia', 'lazer', 'arte'].map((key) => ({ key, label: key, about: '', questions: [] })),
  scores: [], key_question: '',
} as ValuesGuide
const SCORES: ScoreKey[] = ['action']
// Cria uma área com os campos que interessam ao caso.
const area = (domain_key: string, x: Partial<ValuesArea> = {}): ValuesArea => ({ domain_key, skipped: false, hints: [], ...x })
// Nome da tela em que a avaliação continuaria.
const resume = (areas: ValuesArea[], saved: string | null = null) => {
  const steps = buildSteps(guide, areas)
  return stepId(steps[resumeIndex(steps, areas, SCORES, saved)])
}

describe('resumeIndex', () => {
  it('sem passo guardado, continua na primeira tela incompleta', () => {
    expect(resume([area('familia'), area('lazer'), area('arte')])).toBe('intro:0')
    expect(resume([area('familia', { description: 'x' }), area('lazer', { skipped: true }), area('arte')])).toBe('describe:arte')
    expect(resume([area('familia', { description: 'x', action: 3 }), area('lazer', { skipped: true }), area('arte', { description: 'y' })])).toBe('score:arte')
    expect(resume([area('familia', { description: 'x', action: 3 }), area('lazer', { skipped: true }), area('arte', { skipped: true })])).toBe('diagnosis')
  })

  it('usa o passo guardado, e ignora o que não existe mais', () => {
    const areas = [area('familia', { description: 'x' }), area('lazer', { skipped: true }), area('arte')]
    expect(resume(areas, 'describe:familia')).toBe('describe:familia')
    expect(resume(areas, 'score:lazer')).toBe('describe:arte')
  })
})
