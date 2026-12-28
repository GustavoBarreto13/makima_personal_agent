// Segurar para falar (specs 093 e 099): no programa do Windows, com a voz ligada em Preferências, e no app Android.
//
// O microfone fica ligado enquanto o botão está pressionado. O texto vai para quem chamou, para a pessoa revisar:
// nada é enviado sozinho. Vale com o mouse, o toque e o teclado (Espaço ou Enter); Esc cancela.

import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Button, toast } from '../design'
import { cancelVoice, desktopPrefs, hasFeature, startVoice, stopVoice } from './desktop'
import { PREFS_CHANGED } from './useDesktopPrefs'
import { androidEars, askVoice, voiceMode, type Ears } from './voice'

const WHY: Record<string, string> = {
  microfone: 'O Windows não deixou usar o microfone. Confira em Configurações, Privacidade, Microfone.',
  politica: 'Falta ligar o “Reconhecimento de fala online” em Configurações do Windows, Privacidade, Fala.',
  idioma: 'O Windows não tem o reconhecimento de fala em português. Instale em Configurações, Hora e idioma, Fala.',
}
const WHY_ANDROID: Record<string, string> = {
  microfone: 'Sem o microfone, dá para escrever. Para mudar, abra as permissões do app no Android.',
  'de-novo': 'Pronto. Segure o microfone de novo para falar.',
}
const windowsEars: Ears = { start: startVoice, stop: stopVoice, cancel: cancelVoice }

/** Quem ouve neste aparelho. `null` = aqui não há voz. Acompanha a mudança em Preferências e em outra janela. */
function useEars(): Ears | null {
  const [ears, setEars] = useState<Ears | null>(null)
  useEffect(() => {
    let live = true
    const read = () => void (async () => {
      const windows = (await hasFeature('voice')) && (await desktopPrefs())?.voice
      const found = windows ? windowsEars : (await voiceMode()) !== 'none' ? androidEars : null
      if (live) setEars(found)
    })().catch(() => {})
    read()
    window.addEventListener(PREFS_CHANGED, read)
    window.addEventListener('focus', read)
    return () => { live = false; window.removeEventListener(PREFS_CHANGED, read); window.removeEventListener('focus', read) }
  }, [])
  return ears
}

/** @param fallback - O que aparece quando o aparelho não tem o "segurar para falar". */
export function HoldToTalk({ onText, fallback = null }: { onText: (said: string) => void; fallback?: ReactNode }) {
  const ears = useEars()
  const [state, setState] = useState<'idle' | 'listening' | 'writing'>('idle')
  const held = useRef(false)
  const using = useRef<Ears | null>(null)
  // Sair da tela no meio da fala desliga o microfone.
  useEffect(() => () => { if (held.current) void using.current?.cancel().catch(() => {}) }, [])
  if (!ears) return fallback

  const start = () => {
    if (held.current || state !== 'idle') return
    held.current = true
    using.current = ears
    setState('listening')
    ears.start().catch((code) => {
      if (code === 'curto') return // soltou antes de ligar: `finish` já cuidou
      held.current = false
      setState('idle')
      if (code === 'autorizar') { void askVoice().catch(() => {}); return }
      const why = (ears === androidEars ? WHY_ANDROID : WHY)[String(code)]
      toast(why ?? 'Não consegui ouvir agora. Você pode escrever.', { tone: code === 'de-novo' ? undefined : 'error' })
    })
  }
  const finish = async () => {
    if (!held.current) return
    held.current = false
    setState('writing')
    try {
      const said = (await ears.stop()).trim()
      if (said) onText(said)
      else toast('Não ouvi nada. Segure o botão enquanto fala.')
    } catch { toast('Não consegui escrever o que você disse.', { tone: 'error' }) } finally { setState('idle') }
  }
  const cancel = () => {
    if (!held.current) return
    held.current = false
    setState('idle')
    void ears.cancel().catch(() => {})
  }
  const listening = state === 'listening'
  return (
    <Button type="button" variant={listening ? 'primary' : 'ghost'} icon="mic" aria-label={listening ? 'Ouvindo. Solte para parar' : 'Segure para falar'} title="Segure para falar"
      aria-pressed={listening} disabled={state === 'writing'} style={{ touchAction: 'none', userSelect: 'none', WebkitUserSelect: 'none' }}
      onPointerDown={(e) => { if (e.button !== 0) return; e.currentTarget.setPointerCapture?.(e.pointerId); start() }}
      onPointerUp={() => void finish()} onPointerCancel={cancel} onBlur={() => void finish()} onContextMenu={(e) => e.preventDefault()}
      onKeyDown={(e) => {
        if (e.key === 'Escape') cancel()
        else if (e.key === ' ' || e.key === 'Enter') { e.preventDefault(); if (!e.repeat) start() }
      }}
      onKeyUp={(e) => { if (e.key === ' ' || e.key === 'Enter') { e.preventDefault(); void finish() } }}>
      {listening ? 'Solte para parar' : undefined}
    </Button>
  )
}
