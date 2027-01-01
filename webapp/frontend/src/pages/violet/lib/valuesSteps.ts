// Passos do assistente da Avaliação dos Valores e a regra de "continuar de onde parou". Só funções puras, sem tela.

import type { ScoreKey, ValuesArea, ValuesGuide } from '../types'

// Cada passo do assistente é uma tela; a lista é montada a partir do roteiro (`guide`) e das áreas não puladas.
export type Step =
  | { t: 'intro'; i: number }
  | { t: 'describe'; key: string }
  | { t: 'score'; key: string }
  | { t: 'diagnosis' }
  | { t: 'narrative' }
  | { t: 'commit' }
  | { t: 'done' }

/** Monta as telas na ordem: abertura, as áreas, as notas (só das não puladas) e o fechamento. */
export function buildSteps(guide: ValuesGuide, areas: ValuesArea[]): Step[] {
  const active = areas.filter((x) => !x.skipped).map((x) => x.domain_key)
  return [
    ...guide.intro.map((_, i): Step => ({ t: 'intro', i })),
    ...guide.domains.map((d): Step => ({ t: 'describe', key: d.key })),
    ...active.map((key): Step => ({ t: 'score', key })),
    { t: 'diagnosis' }, { t: 'narrative' }, { t: 'commit' }, { t: 'done' },
  ]
}

/** Nome fixo do passo ("score:arte"). Guardar o nome, e não o número, resiste a áreas puladas e a telas novas. */
export function stepId(step: Step): string {
  return step.t === 'intro' ? `intro:${step.i}` : 'key' in step ? `${step.t}:${step.key}` : step.t
}

/**
 * Acha a tela em que a pessoa deve continuar.
 * Primeiro tenta o passo guardado neste navegador. Sem ele (outro aparelho), vai para a primeira área sem texto,
 * depois para a primeira sem todas as notas e, se não falta nada, para o diagnóstico.
 */
export function resumeIndex(steps: Step[], areas: ValuesArea[], scores: ScoreKey[], saved: string | null): number {
  const at = (id: string) => steps.findIndex((s) => stepId(s) === id)
  if (saved && at(saved) >= 0) return at(saved)
  // Nada preenchido: começa pela abertura.
  if (!areas.some((x) => x.skipped || x.description)) return 0
  const active = areas.filter((x) => !x.skipped)
  const noText = active.find((x) => !x.description)
  const noScore = active.find((x) => scores.some((k) => x[k] == null))
  // Notas já começadas: quem deixou uma área em branco de propósito não volta para as descrições.
  const scoring = active.some((x) => scores.some((k) => x[k] != null))
  if (noText && !scoring) return at(`describe:${noText.domain_key}`)
  if (noScore) return at(`score:${noScore.domain_key}`)
  return at('diagnosis')
}
