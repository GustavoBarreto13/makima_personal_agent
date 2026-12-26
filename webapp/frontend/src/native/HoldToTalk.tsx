// Segurar para falar (spec 093, história 13): só existe no programa do Windows, com a voz ligada em Preferências.
//
// O microfone fica ligado enquanto o botão está pressionado. O texto vai para quem chamou, para a pessoa revisar:
// nada é enviado sozinho. Vale com o mouse, o toque e o teclado (Espaço ou Enter); Esc cancela.

import { useEffect, useRef, useState } from 'react'
import { Button, toast } from '../design'
import { cancelVoice, desktopPrefs, hasFeature, startVoice, stopVoice } from './desktop'
import { PREFS_CHANGED } from './useDesktopPrefs'

const WHY: Record<string, string> = {
  microfone: 'O Windows não deixou usar o microfone. Confira em Configurações, Privacidade, Microfone.',
  politica: 'Falta ligar o “Reconhecimento de fala online” em Configurações do Windows, Privacidade, Fala.',
  idioma: 'O Windows não tem o reconhecimento de fala em português. Instale em Configurações, Hora e idioma, Fala.',
}

/** A voz está ligada neste computador? Acompanha a mudança em Preferências e em outra janela. */
function useVoiceOn(): boolean {
  const [on, setOn] = useState(false)
  useEffect(() => {
    let live = true
    const read = () => void hasFeature('voice').then(async (has) => { const p = has ? await desktopPrefs() : null; if (live) setOn(!!p?.voice) }).catch(() => {})
    read()
    window.addEventListener(PREFS_CHANGED, read)
    window.addEventListener('focus', read)
    return () => { live = false; window.removeEventListener(PREFS_CHANGED, read); window.removeEventListener('focus', read) }
  }, [])
  return on
}

export function HoldToTalk({ onText }: { onText: (said: string) => void }) {
  const on = useVoiceOn()
  const [state, setState] = useState<'idle' | 'listening' | 'writing'>('idle')
  const held = useRef(false)
  // Sair da tela no meio da fala desliga o microfone.
  useEffect(() => () => { if (held.current) void cancelVoice().catch(() => {}) }, [])
  if (!on) return null

  const start = () => {
    if (held.current || state !== 'idle') return
    held.current = true
    setState('listening')
    startVoice().catch((code) => {
      if (code === 'curto') return // soltou antes de ligar: `finish` já cuidou
      held.current = false
      setState('idle')
      toast(WHY[String(code)] ?? 'Não consegui ouvir agora. Você pode escrever.', { tone: 'error' })
    })
  }
  const finish = async () => {
    if (!held.current) return
    held.current = false
    setState('writing')
    try {
      const said = (await stopVoice()).trim()
      if (said) onText(said)
      else toast('Não ouvi nada. Segure o botão enquanto fala.')
    } catch { toast('Não consegui escrever o que você disse.', { tone: 'error' }) } finally { setState('idle') }
  }
  const cancel = () => {
    if (!held.current) return
    held.current = false
    setState('idle')
    void cancelVoice().catch(() => {})
  }
  const listening = state === 'listening'
  return (
    <Button variant={listening ? 'primary' : 'ghost'} icon="mic" aria-label={listening ? 'Ouvindo. Solte para parar' : 'Segure para falar'} title="Segure para falar"
      aria-pressed={listening} disabled={state === 'writing'}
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
