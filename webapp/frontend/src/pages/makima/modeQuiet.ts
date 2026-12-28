// "Menos avisos" da Baixa energia (spec 101, FR-007): só com o aceite da pessoa, só neste aparelho e só até o fim do dia.
// Usa o silêncio da Central de Avisos; lembretes com hora marcada continuam chegando.

import { isDesktop } from '../../native/desktop'
import { isNativeApp } from '../../native/nativeAuth'
import { avisosApi } from '../avisos/notificationsApi'

/** O navegador comum não recebe avisos por aparelho, então não há o que calar. */
export const canQuiet = (): boolean => isNativeApp() || isDesktop()

const CLOCK = new Intl.DateTimeFormat('en-GB', { timeZone: 'America/Sao_Paulo', hour: '2-digit', minute: '2-digit' })

/** Minutos que faltam para a meia-noite de São Paulo. */
export function minutesLeft(now = Date.now()): number {
  const [h, m] = CLOCK.format(now).split(':').map(Number)
  return Math.max(1, 24 * 60 - h * 60 - m)
}

const minutesTo = (iso: string | null) => (iso ? Math.max(0, Math.round((Date.parse(iso) - Date.now()) / 60_000)) : 0)

/**
 * Liga o silêncio do modo.
 *
 * @returns A hora em que ele acaba, para reconhecê-lo na volta, ou `null` se a pessoa já tinha um silêncio mais longo.
 */
export async function startQuiet(): Promise<string | null> {
  const { quiet_until } = await avisosApi.devicePrefs()
  const minutes = minutesLeft()
  if (minutesTo(quiet_until) >= minutes) return null
  return (await avisosApi.setDevicePrefs({ quiet_minutes: minutes })).quiet_until
}

/** Desliga só o silêncio que o modo ligou. Um que a pessoa escolheu depois fica. */
export async function stopQuiet(until: string): Promise<void> {
  const { quiet_until } = await avisosApi.devicePrefs()
  if (quiet_until && Date.parse(quiet_until) === Date.parse(until)) await avisosApi.setDevicePrefs({ quiet_minutes: 0 })
}
