// Ajustes do timer do foco: cores do disco e sons do fim (spec 111). Tudo fica só neste aparelho.

import { useEffect, useRef, useState } from 'react'
import { Button, Field, IconButton, Modal, SegmentedControl, Toggle, toast } from '../../../design'
import { isBlocked, playBell, stopBell } from '../../../focusBell/bell'
import { ownSound, saveOwnSound, setTimerPrefs, useTimerPrefs, type End, type OwnSound } from '../../../focusBell/prefs'
import { openFocusSounds, styleFocusWidget } from '../../../native/focusNotice'
import { isNativeApp } from '../../../native/nativeAuth'

const MAX_BYTES = 5 * 1024 * 1024
const ENDS: { end: End; label: string }[] = [{ end: 'foco', label: 'Fim do foco' }, { end: 'pausa', label: 'Fim da pausa' }]

/** Confere se o aparelho sabe tocar o arquivo, antes de trocar o som que já funciona. */
const canPlay = (file: File) => new Promise<boolean>((resolve) => {
  const url = URL.createObjectURL(file)
  const audio = new Audio()
  const answer = (ok: boolean) => { URL.revokeObjectURL(url); resolve(ok) }
  audio.onloadedmetadata = () => answer(true)
  audio.onerror = () => answer(false)
  audio.src = url
})

export function TimerSettings({ onClose }: { onClose: () => void }) {
  const prefs = useTimerPrefs()
  const native = isNativeApp()
  // Fechar a janela também para o som que estava sendo ouvido.
  useEffect(() => stopBell, [])
  const colors = (rainbow: boolean) => { setTimerPrefs({ rainbow }); styleFocusWidget(rainbow) }
  return (
    <Modal title="Ajustes do timer" size="sm" onClose={onClose} footer={<Button variant="primary" onClick={onClose}>Pronto</Button>}>
      <Field label="Cores do disco">{() => (
        <SegmentedControl<'rainbow' | 'plain'> label="Cores do disco" value={prefs.rainbow ? 'rainbow' : 'plain'} onChange={(v) => colors(v === 'rainbow')}
          options={[{ value: 'rainbow', label: 'Arco-íris' }, { value: 'plain', label: 'Uma cor' }]} />
      )}</Field>
      {native ? (
        <>
          <p className="ds-hint">No celular, o som é o do aviso. O Android deixa trocar por qualquer toque do aparelho.</p>
          {ENDS.map(({ end, label }) => <Button key={end} icon="volume" block onClick={() => openFocusSounds(end)}>Som: {label.toLowerCase()}</Button>)}
        </>
      ) : (
        <>
          <div className="kn-sound"><span>Tocar quando acabar</span><Toggle checked={prefs.sound} onChange={(sound) => setTimerPrefs({ sound })} label="Tocar quando acabar" /></div>
          {prefs.sound && ENDS.map((e) => <SoundRow key={e.end} {...e} />)}
        </>
      )}
    </Modal>
  )
}

/** Um dos dois sons: ouvir, trocar por um arquivo e voltar ao sinal de escola. */
function SoundRow({ end, label }: { end: End; label: string }) {
  const [own, setOwn] = useState<OwnSound>()
  const picker = useRef<HTMLInputElement>(null)
  useEffect(() => { void ownSound(end).then(setOwn) }, [end])

  const change = async (next: OwnSound | undefined, message: string) => {
    const before = own
    try { await saveOwnSound(end, next) } catch { toast('Este aparelho não deixou guardar o som.', { tone: 'error' }); return }
    setOwn(next)
    toast(message, { undo: () => void saveOwnSound(end, before).then(() => setOwn(before), () => toast('Não deu para desfazer. Escolha o som de novo.', { tone: 'error' })) })
  }
  const pick = async (file?: File) => {
    if (!file) return
    if (file.size > MAX_BYTES) { toast('O áudio passa de 5 MB. Escolha um trecho menor.', { tone: 'error' }); return }
    if (!await canPlay(file)) { toast('Não consigo tocar este arquivo. Tente um MP3.', { tone: 'error' }); return }
    await change({ name: file.name, file }, 'Som trocado')
  }
  const listen = () => void playBell(end).catch((e) => toast(isBlocked(e) ? 'O navegador bloqueou o som. Toque de novo.' : 'O som não tocou. Confira a internet.', { tone: 'error' }))

  return (
    <div className="kn-sound">
      <span>{label}<small>{own?.name ?? 'Sinal de escola'}</small></span>
      <IconButton icon="play" label={`Ouvir: ${label}`} onClick={listen} />
      <Button size="sm" onClick={() => picker.current?.click()}>Trocar</Button>
      {own && <IconButton icon="undo" label={`Voltar ao sinal de escola: ${label}`} onClick={() => void change(undefined, 'Voltou ao sinal de escola')} />}
      <input ref={picker} type="file" accept="audio/*" hidden aria-label={`Arquivo de áudio: ${label}`} onChange={(e) => { void pick(e.target.files?.[0]); e.target.value = '' }} />
    </div>
  )
}
