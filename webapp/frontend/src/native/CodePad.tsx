// Onde a pessoa digita o código da Makima: teclado de números, padrão de pontos ou senha. O que foi digitado vive só na
// memória desta tela, e a tela não aceita print (quem a usa chama `holdPrivacy`).

import { useEffect, useState } from 'react'
import { Button, Icon, IconButton, Input } from '../design'
import { PatternPad } from './PatternPad'
import type { CodeKind } from './protection'
import './lock.css'

const MIN: Record<CodeKind, number> = { pin: 6, pattern: 5, password: 8 }

export function CodePad({ kind, label, submit = 'Entrar', disabled, onSubmit }: {
  kind: CodeKind
  /** O que está sendo pedido, para o leitor de tela. */
  label: string
  submit?: string
  disabled?: boolean
  /** Recebe o código e devolve quando já dá para digitar outro. */
  onSubmit: (code: string) => void | Promise<unknown>
}) {
  const [value, setValue] = useState('')
  const [show, setShow] = useState(false)
  const [busy, setBusy] = useState(false)
  const off = disabled || busy
  const send = async (code: string) => {
    if (off || code.length < MIN[kind]) { if (kind === 'pattern') setValue(''); return }
    setBusy(true)
    try { await onSubmit(code) } finally { setValue(''); setBusy(false) }
  }
  const press = (key: string) => setValue((v) => (v.length < 12 ? v + key : v))

  // Teclado físico (ou Bluetooth) também escreve o PIN.
  useEffect(() => {
    if (kind !== 'pin' || off) return
    const key = (e: KeyboardEvent) => {
      if (/^\d$/.test(e.key)) press(e.key)
      else if (e.key === 'Backspace') setValue((v) => v.slice(0, -1))
      else return
      e.preventDefault()
    }
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  }, [kind, off])

  return (
    <form className="lk-pad" aria-label={label} onSubmit={(e) => { e.preventDefault(); void send(value) }}>
      {kind === 'pin' && <>
        {/* Só a quantidade, nunca os números. */}
        <p className="lk-count" role="status" aria-label={`${value.length} números`}>{Array.from({ length: Math.max(6, value.length) }, (_, i) => <i key={i} data-on={i < value.length || undefined} />)}</p>
        <div className="lk-keys">
          {['1', '2', '3', '4', '5', '6', '7', '8', '9'].map((k) => <button key={k} type="button" disabled={off} onClick={() => press(k)}>{k}</button>)}
          <button type="button" disabled={off || !value} aria-label="Apagar o último número" onClick={() => setValue((v) => v.slice(0, -1))}><Icon name="left" size={22} /></button>
          <button type="button" disabled={off} onClick={() => press('0')}>0</button>
          <button type="submit" className="lk-ok" disabled={off || value.length < MIN.pin} aria-label={submit}><Icon name="check" size={22} /></button>
        </div>
      </>}
      {kind === 'pattern' && <>
        <PatternPad value={value} disabled={off} onChange={setValue} onEnd={(v) => void send(v)} />
        <Button type="submit" variant="primary" disabled={off || value.length < MIN.pattern}>{submit}</Button>
      </>}
      {kind === 'password' && <>
        <span className="lk-secret">
          <Input type={show ? 'text' : 'password'} aria-label={label} value={value} disabled={off} autoFocus autoComplete="off" autoCapitalize="none" autoCorrect="off" spellCheck={false}
            onChange={(e) => setValue(e.target.value)} />
          <IconButton icon={show ? 'eye-off' : 'eye'} label={show ? 'Esconder a senha' : 'Mostrar a senha'} onClick={() => setShow(!show)} />
        </span>
        <Button type="submit" variant="primary" disabled={off || value.length < MIN.password}>{submit}</Button>
      </>}
    </form>
  )
}
