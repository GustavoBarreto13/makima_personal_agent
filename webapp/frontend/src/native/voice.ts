// Voz no app Android. Dois caminhos: segurar para falar (spec 099, `androidEars`) e, para telas antigas e apps ainda não
// atualizados, a janela "Fale agora" do sistema (design/headless/voice.ts). No site nada disto é ligado.

import { Capacitor, registerPlugin } from '@capacitor/core'
import { confirm } from '../design/headless/confirm'
import { toast } from '../design/headless/toast'
import { setVoiceProvider } from '../design/headless/voice'
import { hasConsent, setConsent } from '../media/consent'
import { isNativeApp } from './nativeAuth'

/** `local`: a fala não sai do aparelho. `download`: dá para baixar o português. `cloud`: só com o Google. */
export type VoiceMode = 'local' | 'download' | 'cloud' | 'none'

interface VoiceInputPlugin {
  /** Abre o reconhecimento de voz. `text` vem vazio se o usuário cancelou. */
  listen(options: { prompt?: string }): Promise<{ text: string }>
  support(): Promise<{ mode: VoiceMode }>
  download(): Promise<void>
  start(o: { allowCloud: boolean }): Promise<void>
  stop(): Promise<{ text: string }>
  cancel(): Promise<void>
}

const VoiceInput = registerPlugin<VoiceInputPlugin>('VoiceInput')

/** Liga e desliga o microfone de um aparelho. `start` falha com um código curto, que a tela traduz. */
export interface Ears { start: () => Promise<void>; stop: () => Promise<string>; cancel: () => Promise<void> }

/** O que este celular sabe fazer. App antigo, sem a função nova, responde `none`. */
export async function voiceMode(): Promise<VoiceMode> {
  if (!isNativeApp() || !Capacitor.isPluginAvailable('VoiceInput')) return 'none'
  try { return (await VoiceInput.support()).mode } catch { return 'none' }
}

export const androidEars: Ears = {
  start: async () => {
    try { await VoiceInput.start({ allowCloud: hasConsent('cloud-voice') }) } catch (e) { throw (e as { code?: string }).code ?? 'falha' }
  },
  stop: async () => (await VoiceInput.stop()).text ?? '',
  cancel: () => VoiceInput.cancel(),
}

/** Explica por onde a fala passaria e deixa a pessoa escolher. Vale até ela retirar em Preferências. */
export async function askVoice(): Promise<void> {
  const mode = await voiceMode()
  if (mode === 'download' && await confirm({ title: 'Baixar o português para este aparelho?', body: 'Com ele, sua fala não sai do celular. O Android avisa quando terminar de baixar.', confirmLabel: 'Baixar', cancelLabel: 'Outra opção' })) {
    await VoiceInput.download()
    toast('Pedido feito ao Android. Quando terminar, é só segurar o microfone.')
    return
  }
  if (await confirm({ title: 'Usar a voz do Google?', body: 'Neste caso sua fala é enviada ao Google para virar texto. Evite falar de saúde. Dá para retirar em Preferências.', confirmLabel: 'Pode usar', cancelLabel: 'Prefiro escrever' })) {
    setConsent('cloud-voice', true)
    toast('Pronto. Segure o microfone para falar.')
  }
}

/** Liga o botão de microfone da captura rápida (só no app). */
export function initVoice(): void {
  if (!isNativeApp()) return
  setVoiceProvider(async () => {
    try {
      const { text } = await VoiceInput.listen({ prompt: 'Fale agora' })
      return text ?? ''
    } catch (e) {
      // Sem reconhecimento de voz no aparelho (ou build antigo sem o plugin).
      throw new Error(e instanceof Error && e.message ? e.message : 'Reconhecimento de voz indisponível neste aparelho.')
    }
  })
}
