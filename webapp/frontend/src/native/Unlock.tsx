// O pedido da trava: a digital ou o código da Makima (FR-019, FR-025). Quem não criou um código usa o bloqueio do celular.
// Aparece ao abrir o app, ao entrar num agente protegido e antes de mudar algo na Segurança.

import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { BiometricAuth } from '@aparajita/capacitor-biometric-auth'
import { Button, Icon, Input, Field, toast } from '../design'
import { devicesApi } from '../handoff/devicesApi'
import { PROMPT_SETTLE_MS, waitLabel } from './appLockRules'
import { CodePad } from './CodePad'
import { CodeSetup } from './CodeSetup'
import { holdPrivacy } from './privacy'
import { Protection, loadProtection, useProtection, whileAsking, type CodeAnswer, type CodeReason } from './protection'
import './lock.css'

const WHY: Record<CodeReason, string> = {
  fingers: 'As digitais ou o rosto cadastrados no celular mudaram. Desta vez, entre com o código.',
  reboot: 'O celular foi reiniciado. Desta vez, entre com o código.',
  days: 'De três em três dias a Makima pede o código, para você não esquecer dele.',
}

interface Props {
  title: string
  /** Certo: recebe o código, quando foi ele que abriu. */
  onOpen: (code?: string) => void
  onCancel?: () => void
  /** Só o código serve (trocar ou remover o próprio código). */
  codeOnly?: boolean
}

/** Moldura de tela cheia, por cima de tudo. O que está embaixo continua montado. */
export function LockFrame({ children, label }: { children: ReactNode; label: string }) {
  return <div className="ds-frame lk-frame" role="dialog" aria-modal="true" aria-label={label}><div className="lk-body">{children}</div></div>
}

export function Unlock({ title, onOpen, onCancel, codeOnly }: Props) {
  const { state } = useProtection()
  const [forgot, setForgot] = useState(false)
  useEffect(() => holdPrivacy(), [])
  // Relê ao abrir: reinício, digital nova e o tempo de espera mudam sem a tela saber.
  const [ready, setReady] = useState(false)
  useEffect(() => { void loadProtection().then(() => setReady(true)) }, [])

  if (!ready || state === 'loading') return <Head title={title} />
  if (state === 'error') {
    return <>
      <Head title={title} />
      <p role="alert">Não consegui ler a proteção deste celular.</p>
      <Button variant="primary" onClick={() => void loadProtection()}>Tentar de novo</Button>
      {onCancel && <Button variant="ghost" onClick={onCancel}>Voltar</Button>}
    </>
  }
  if (forgot) return <Forgot onBack={() => setForgot(false)} onDone={() => onOpen()} />
  return <>
    <Head title={title} />
    {state.kind ? <WithCode kind={state.kind} finger={!codeOnly && state.biometry && state.biometryAvailable && !state.codeNeeded} title={title}
      why={codeOnly ? null : state.codeNeeded} waitMs={state.waitMs} onOpen={onOpen} />
      : <WithPhone title={title} onOpen={() => onOpen()} />}
    {onCancel && <Button variant="ghost" onClick={onCancel}>Voltar</Button>}
    {state.kind && <Button variant="ghost" onClick={() => setForgot(true)}>Esqueci o código</Button>}
  </>
}

const Head = ({ title }: { title: string }) => <><div className="ds-eic"><Icon name="blocked" size={24} /></div><h2>{title}</h2></>

/** Conta para baixo o tempo de espera. */
function useWait(first: number) {
  const [until, setUntil] = useState(() => Date.now() + first)
  const [left, setLeft] = useState(first)
  useEffect(() => {
    const tick = () => setLeft(Math.max(0, until - Date.now()))
    tick()
    const id = setInterval(tick, 500)
    return () => clearInterval(id)
  }, [until])
  return { left, wait: (ms: number) => { setUntil(Date.now() + ms); setLeft(ms) } }
}

function WithCode({ kind, finger, title, why, waitMs, onOpen }: { kind: 'pin' | 'pattern' | 'password'; finger: boolean; title: string; why: CodeReason | null; waitMs: number; onOpen: (code?: string) => void }) {
  const [error, setError] = useState('')
  const { left, wait } = useWait(waitMs)
  const byFinger = useCallback(async () => {
    const { result } = await whileAsking(() => Protection.biometric({ title }), PROMPT_SETTLE_MS).catch(() => ({ result: 'unavailable' }))
    if (result === 'ok') onOpen()
  }, [title, onOpen])
  // eslint-disable-next-line react-hooks/exhaustive-deps -- pede a digital uma vez só, ao abrir; depois é pelo botão
  useEffect(() => { if (finger) void byFinger() }, [])

  const check = async (code: string) => {
    let r: CodeAnswer
    try { r = await Protection.check({ code }) } catch { setError('Não consegui conferir agora. Tente de novo.'); return }
    if (r.result === 'ok') return onOpen(code)
    wait(r.waitMs)
    setError(r.result === 'wrong' || r.waitMs ? 'Não é esse. Confira e tente de novo.' : '')
  }
  return <>
    {why && <p>{WHY[why]}</p>}
    {left > 0 ? <p role="alert">Espere {waitLabel(left)} para tentar de novo. Nada foi apagado.</p> : error && <p className="ds-errmsg" role="alert">{error}</p>}
    <CodePad kind={kind} label="Código da Makima" disabled={left > 0} onSubmit={check} />
    {finger && <Button onClick={() => void byFinger()}>Usar a digital ou o rosto</Button>}
  </>
}

/** Sem código próprio: a digital, o rosto ou o bloqueio do celular, como sempre foi. */
function WithPhone({ title, onOpen }: { title: string; onOpen: () => void }) {
  const [error, setError] = useState('')
  const ask = useCallback(() => whileAsking(async () => {
    try {
      const info = await BiometricAuth.checkBiometry()
      if (!info.isAvailable && !info.deviceIsSecure) {
        // Sem digital, rosto, PIN ou padrão: não há o que pedir.
        toast('Este celular não tem bloqueio de tela. Crie um código da Makima em Preferências, Segurança.', { tone: 'info' })
        return onOpen()
      }
      await BiometricAuth.authenticate({ reason: title, androidTitle: 'Makima', androidSubtitle: 'Confirme que é você', allowDeviceCredential: true })
      setError('')
      onOpen()
    } catch (e) {
      // Cancelou ou errou: continua trancado, e o botão tenta de novo. O motivo aparece, senão uma falha de configuração
      // parece "não reconhece" e ninguém sabe o porquê.
      const { code, message } = (e ?? {}) as { code?: string; message?: string }
      if (code !== 'userCancel' && code !== 'systemCancel' && code !== 'appCancel') setError(message || 'Não foi possível confirmar. Tente de novo.')
    }
  }, PROMPT_SETTLE_MS), [title, onOpen])
  // eslint-disable-next-line react-hooks/exhaustive-deps -- pede uma vez só, ao abrir; depois é pelo botão
  useEffect(() => { void ask() }, [])
  return <>
    <p>Use a digital, o rosto ou o bloqueio do celular.</p>
    {error && <p role="alert">{error}</p>}
    <Button variant="primary" onClick={() => void ask()}>Desbloquear</Button>
  </>
}

/** Esqueceu (FR-031): liberar por outro aparelho ou com a recuperação. Nenhum dos dois abre o app: só deixam criar outro código. */
function Forgot({ onBack, onDone }: { onBack: () => void; onDone: () => void }) {
  const [released, setReleased] = useState(false)
  const [typed, setTyped] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  if (released) return <><h2>Criar outro código</h2><CodeSetup onDone={onDone} /></>

  const run = (work: () => Promise<CodeAnswer>, wrong: string) => async () => {
    setBusy(true)
    setError('')
    try {
      const r = await work()
      if (r.result === 'ok') setReleased(true)
      else setError(r.result === 'wait' ? `Espere ${waitLabel(r.waitMs)} para tentar de novo.` : wrong)
    } catch { setError(wrong) } finally { setBusy(false) }
  }
  const byDevice = run(async () => { await devicesApi.useUnlock(); return Protection.recover({}) }, 'Este celular ainda não foi liberado, ou já passou de 10 minutos.')
  const byRecovery = run(() => Protection.recover({ code: typed }), 'Esse código de recuperação não confere.')
  return <>
    <h2>Esqueci o código</h2>
    {error && <p className="ds-errmsg" role="alert">{error}</p>}
    <section className="lk-way">
      <h3>Pelo computador</h3>
      <p>Abra a Makima no computador, em Preferências, Aparelhos conectados. Toque em “Ajustar” neste celular e depois em “Liberar”.</p>
      <Button disabled={busy} onClick={() => void byDevice()}>Já liberei</Button>
    </section>
    <form className="lk-way" onSubmit={(e) => { e.preventDefault(); void byRecovery() }}>
      <Field label="Ou use o código de recuperação">{(c) => <Input {...c} value={typed} autoComplete="off" autoCapitalize="characters" spellCheck={false} onChange={(e) => setTyped(e.target.value)} />}</Field>
      <Button type="submit" disabled={busy || typed.replace(/[^a-z0-9]/gi, '').length < 16}>Usar</Button>
    </form>
    <Button variant="ghost" onClick={onBack}>Voltar</Button>
  </>
}
