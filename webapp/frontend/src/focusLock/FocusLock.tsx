// A tela travada do foco, no app Android (spec 112). Ela só mostra: quem prende, conta os 15 segundos e decide se a árvore
// se perdeu é o código nativo (FocusLock.kt), porque o Android congela esta página quando a pessoa sai do app.

import { useCallback, useEffect, useRef, useState } from 'react'
import { Button, OverlayRootContext, ToastHost, toast } from '../design'
import { lockSeen, lockState, onLockChange, syncFocusNotice, undoLeave, unlockFocus, type LockedFocus } from '../native/focusNotice'
import { isNativeApp } from '../native/nativeAuth'
import { focusChanged } from '../focusBell/bell'
import { kaguyaApi } from '../pages/kaguya/api'
import { clock, FocusCancelModal, toastFocusEnded } from '../pages/kaguya/components/FocusSession'
import { FocusTree } from '../pages/kaguya/components/FocusTree'
import { TimeDial } from '../pages/kaguya/components/TimeDial'
import '../pages/kaguya/kaguya.css'
import './focusLock.css'

/** O Desfazer também fica no aviso do Android por 9 minutos. Aqui ele não precisa ocupar a tela tanto tempo. */
const UNDO_SHOWN_MS = 60_000

/** Fica na raiz do app: a trava vale em qualquer tela. No site não faz nada. */
export function FocusLock() {
  const [focus, setFocus] = useState<LockedFocus>()
  // Pausada e fechada pela pessoa: só volta a cobrir a tela quando o foco for retomado.
  const [closed, setClosed] = useState('')
  const last = useRef('')
  // Um toque de fora da página mudou o foco, mas ainda pode não ter chegado ao servidor.
  const pending = useRef(false)

  const read = useCallback(async (synced = false) => {
    const s = await lockState()
    if (!s) return
    setFocus(s.focus)
    // O foco mudou por fora da página (aviso, alarme, outro aparelho): as telas abertas leem de novo, e mais uma vez
    // quando o Android confirma que o servidor já sabe.
    const now = JSON.stringify(s.focus ?? null)
    const moved = !!last.current && last.current !== now
    if (moved || (synced && pending.current)) focusChanged()
    pending.current = moved || (pending.current && !synced)
    last.current = now
    if (!s.lost) return
    const action = s.lost
    await lockSeen()
    toast('O foco parou quando você saiu.', { duration: UNDO_SHOWN_MS, undo: () => void undoLeave(action) })
  }, [])

  useEffect(() => {
    if (!isNativeApp()) return
    const back = () => { if (document.visibilityState === 'visible') void read() }
    void read()
    document.addEventListener('visibilitychange', back)
    const leave = onLockChange((synced) => void read(synced))
    return () => { document.removeEventListener('visibilitychange', back); leave() }
  }, [read])

  if (!focus) return null
  const place = `${focus.id}:${focus.paused ?? ''}`
  if (focus.paused && closed === place) return null
  return <LockedScreen focus={focus} onClose={() => { if (focus.paused) setClosed(place); else void unlockFocus() }} />
}

/** O disco grande, o tempo, a árvore e o mínimo de botões. */
export function LockedScreen({ focus, onClose }: { focus: LockedFocus; onClose: () => void }) {
  const [root, setRoot] = useState<HTMLDivElement | null>(null)
  const [now, setNow] = useState(() => Date.now())
  const [busy, setBusy] = useState(false)
  const [quitting, setQuitting] = useState(false)
  // O tempo sai sempre da hora do fim, nunca de uma conta que vai somando.
  useEffect(() => { const id = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(id) }, [])
  // Quem usa leitor de tela cai direto nesta tela, e não no que ficou embaixo.
  useEffect(() => { root?.focus() }, [root])

  const at = focus.paused ?? now
  const won = at >= focus.ends // chegou ao fim do foco: a árvore é da pessoa
  const left = Math.max(0, (won ? (focus.breakEnds ?? focus.ends) : focus.ends) - at) / 1000
  const label = focus.paused ? 'Pausado' : !won ? 'Foco' : left > 0 ? 'Pausa' : 'Pronto'
  const done = focus.minutes - Math.ceil(left / 60)

  const pause = async () => {
    setBusy(true)
    try {
      await (focus.paused ? kaguyaApi.focus.resume(focus.id) : kaguyaApi.focus.pause(focus.id))
      syncFocusNotice() // o Android confere com o servidor e solta ou prende
    } catch { toast('Sem resposta da Makima. Tente de novo.', { tone: 'error' }) } finally { setBusy(false) }
  }
  const canClose = won || !!focus.paused

  return (
    <div ref={setRoot} className="ds-frame fl-frame" role="dialog" aria-modal="true" aria-label="Foco travado" tabIndex={-1} data-agent="kaguya"
      onKeyDown={(e) => { if (e.key === 'Escape' && canClose && !quitting) onClose() }}>
      <OverlayRootContext.Provider value={root}>
        <ToastHost />
        <div className="fl-body">
          <TimeDial left={left / 60} phase={won ? 'pausa' : 'foco'} numbers />
          <div className="fl-now">
            <FocusTree minutes={focus.minutes} outcome={won ? 'completed' : null} growth={focus.minutes ? 1 - left / 60 / focus.minutes : 0} size={112} />
            <span>{label}</span>
            <b className="ds-num" role="timer" aria-label={`${label}: ${clock(left)} restantes`}>{clock(left)}</b>
            <p>{won ? 'A árvore é sua.' : focus.title}</p>
          </div>
          <div className="fl-act">
            <div className="fl-row">
              {won
                ? <Button variant="primary" icon="check" onClick={onClose}>Fechar</Button>
                : <Button variant="primary" icon={focus.paused ? 'play' : 'pause'} disabled={busy} onClick={() => void pause()}>{focus.paused ? 'Retomar' : 'Pausar'}</Button>}
              {!won && (focus.paused
                ? <Button onClick={onClose}>Usar o celular</Button>
                : <Button variant="ghost" onClick={() => setQuitting(true)}>Desistir</Button>)}
            </div>
            <p className="fl-hint">{won ? 'O celular está solto.' : focus.paused ? 'O celular está solto. A trava volta quando você retomar.' : 'Se sair, você tem 15 segundos para voltar.'}</p>
          </div>
        </div>
        {quitting && (
          <FocusCancelModal sessionId={focus.id} elapsedMin={Math.max(0, done)} onClose={() => setQuitting(false)}
            onCancelled={() => { syncFocusNotice(); toastFocusEnded('Foco encerrado.', focus.id, null, syncFocusNotice) }} />
        )}
      </OverlayRootContext.Provider>
    </div>
  )
}
