// Pergunta feita uma vez só, na primeira vez que algo vai sair do aparelho para uma IA. O "sim" fica neste aparelho e pode
// ser retirado em Preferências (`Permissions.tsx`).

import { confirm } from '../design/headless/confirm'
import { readJSON, writeJSON } from '../design/core/ports'
import { webStorage } from '../design/headless/web'

const KEY = 'ds:consents'
export type Consent = 'chat-photos' | 'meal-photo' | 'cloud-voice'

const all = () => readJSON<Partial<Record<Consent, boolean>>>(webStorage, KEY, {})
export const hasConsent = (id: Consent): boolean => !!all()[id]
export const setConsent = (id: Consent, on: boolean): void => writeJSON(webStorage, KEY, { ...all(), [id]: on })

/** Pergunta só se ainda não houve um "sim". Devolve se pode seguir. */
export async function askOnce(id: Consent, question: { title: string; body: string; confirmLabel: string }): Promise<boolean> {
  if (hasConsent(id)) return true
  const ok = await confirm({ cancelLabel: 'Agora não', ...question })
  if (ok) setConsent(id, true)
  return ok
}
