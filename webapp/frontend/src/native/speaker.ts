// Leitura em voz alta das respostas do Chat (spec 099, FR-023). Começa desligada, só fala a pedido e para com um toque.
// No app usa a voz do Android; no site, só uma voz que more no computador (as outras mandariam o texto para fora).

import { Capacitor, registerPlugin } from '@capacitor/core'
import { isNativeApp } from './nativeAuth'

interface SpeakerPlugin { speak(o: { text: string }): Promise<void>; stop(): Promise<void> }
const Speaker = registerPlugin<SpeakerPlugin>('Speaker')

const localVoice = () => window.speechSynthesis?.getVoices().find((v) => v.localService && v.lang.replace('_', '-').toLowerCase().startsWith('pt'))
export const canSpeak = (): boolean => (isNativeApp() ? Capacitor.isPluginAvailable('Speaker') : !!localVoice())

/** Texto corrido, sem as marcas do Markdown, que a voz leria em voz alta. */
export function spoken(md: string): string {
  return md
    .replace(/```[\s\S]*?```/g, ' Trecho de código. ')
    .replace(/!?\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/https?:\/\/\S+/g, 'link')
    .replace(/^\s*(?:#{1,6}|>|[-*+]|\d+\.)\s+/gm, '')
    .replace(/[*_`~|]/g, '')
    .replace(/\n{2,}/g, '\n')
    .trim()
}

/** Fala o texto. A promessa termina quando a voz acaba ou é parada. */
export async function speak(text: string): Promise<void> {
  if (isNativeApp()) return Speaker.speak({ text })
  const voice = localVoice()
  if (!voice) throw new Error('Este computador não tem uma voz em português.')
  window.speechSynthesis.cancel()
  await new Promise<void>((ok) => {
    const say = Object.assign(new SpeechSynthesisUtterance(text), { voice, lang: voice.lang, onend: () => ok(), onerror: () => ok() })
    window.speechSynthesis.speak(say)
  })
}

export function stopSpeaking(): void {
  if (isNativeApp()) void Speaker.stop().catch(() => {})
  else window.speechSynthesis?.cancel()
}
