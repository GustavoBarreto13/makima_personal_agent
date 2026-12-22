// Vibração leve ao concluir/errar algo. No site não faz nada.

import { Haptics, ImpactStyle, NotificationType } from '@capacitor/haptics'
import { isNativeApp } from './nativeAuth'
import { setToastToneListener, type ToastTone } from '../design/headless/toast'

/** Vibra conforme o resultado. Nunca lança (aparelho sem vibrador só ignora). */
export async function haptic(kind: 'success' | 'error' | 'light'): Promise<void> {
  if (!isNativeApp()) return
  try {
    if (kind === 'light') await Haptics.impact({ style: ImpactStyle.Light })
    else await Haptics.notification({ type: kind === 'success' ? NotificationType.Success : NotificationType.Error })
  } catch {
    /* sem vibrador: tudo bem */
  }
}

// Vibrações da revisão de cards: [força, pausa em ms antes dela]. Mais intensas conforme o momento.
const cardPatterns = {
  flip: [[ImpactStyle.Light, 0]],
  good: [[ImpactStyle.Medium, 0]],
  easy: [[ImpactStyle.Light, 0], [ImpactStyle.Medium, 80]],
  block: [[ImpactStyle.Medium, 0], [ImpactStyle.Medium, 110], [ImpactStyle.Heavy, 110]],
} satisfies Record<string, [ImpactStyle, number][]>

/** Vibra na revisão: virar o card, responder Bom, responder Fácil e concluir o bloco. Nunca lança. */
export async function cardHaptic(kind: keyof typeof cardPatterns): Promise<void> {
  if (!isNativeApp()) return
  try {
    for (const [style, pause] of cardPatterns[kind]) {
      if (pause) await new Promise((resolve) => setTimeout(resolve, pause))
      await Haptics.impact({ style })
    }
  } catch {
    /* sem vibrador: tudo bem */
  }
}

/** Liga a vibração aos toasts: sucesso e erro vibram, aviso neutro não. Chamado uma vez em main.tsx. */
export function initHaptics(): void {
  if (!isNativeApp()) return
  setToastToneListener((tone: ToastTone) => {
    if (tone === 'success' || tone === 'error') void haptic(tone)
  })
}
