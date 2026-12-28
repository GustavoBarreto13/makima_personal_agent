// Criar ou trocar o código da Makima: escolher o tipo, digitar, repetir e guardar o código de recuperação (FR-024, FR-031).

import { useEffect, useState } from 'react'
import { Button, SegmentedControl, toast } from '../design'
import { CodePad } from './CodePad'
import { holdPrivacy } from './privacy'
import { Protection, loadProtection, type CodeKind } from './protection'

const KINDS: { value: CodeKind; label: string; hint: string }[] = [
  { value: 'pin', label: 'PIN', hint: 'De 6 a 12 números.' },
  { value: 'pattern', label: 'Padrão', hint: 'Pelo menos 5 pontos. Com leitor de tela, PIN ou senha são mais fáceis.' },
  { value: 'password', label: 'Senha', hint: 'Pelo menos 8 caracteres.' },
]

export function CodeSetup({ current, onDone }: {
  /** Código atual, já conferido. Vazio na criação ou depois de liberar por outro caminho. */
  current?: string
  onDone: () => void
}) {
  const [kind, setKind] = useState<CodeKind>('pin')
  const [first, setFirst] = useState('')
  const [problem, setProblem] = useState('')
  const [recovery, setRecovery] = useState('')
  useEffect(() => holdPrivacy(), [])

  const choose = async (code: string) => {
    const { problem: why } = await Protection.evaluate({ kind, code })
    setProblem(why)
    if (!why) setFirst(code)
  }
  const repeat = async (code: string) => {
    if (code !== first) { setFirst(''); setProblem('Os dois ficaram diferentes. Comece de novo.'); return }
    try {
      const r = await Protection.createCode({ kind, code, current })
      if (r.result !== 'ok') throw new Error()
      await loadProtection()
      setRecovery(r.recovery!)
    } catch { setFirst(''); setProblem('Não consegui guardar o código. Tente de novo.') }
  }

  if (recovery) {
    return (
      <div className="lk-setup">
        <p>Código criado. Guarde este código de recuperação em papel ou num gerenciador de senhas. Ele aparece só agora.</p>
        <p className="lk-recovery ds-mono" aria-label={`Código de recuperação: ${recovery.replaceAll('-', ', ')}`}>{recovery}</p>
        <p className="ds-hint">Se esquecer o código da Makima, você usa este ou libera pelo computador. Sem nenhum dos dois, só reinstalando o app, e o que ainda não tinha sido enviado se perde.</p>
        <Button variant="primary" block onClick={() => { toast('Código da Makima ligado.', { tone: 'success' }); onDone() }}>Já guardei</Button>
      </div>
    )
  }
  const about = KINDS.find((k) => k.value === kind)!
  return (
    <div className="lk-setup">
      {!first && <SegmentedControl label="Tipo do código" value={kind} options={KINDS} onChange={(k) => { setKind(k); setProblem('') }} />}
      <p>{first ? 'Repita para conferir.' : `${about.hint} Escolha um diferente do que abre o celular.`}</p>
      {problem && <p className="ds-errmsg" role="alert">{problem}</p>}
      <CodePad key={`${kind}${!!first}`} kind={kind} label={first ? 'Repita o código' : 'Código novo'} submit={first ? 'Confirmar' : 'Continuar'} onSubmit={first ? repeat : choose} />
    </div>
  )
}
