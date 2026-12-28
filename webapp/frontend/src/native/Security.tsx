// Preferências > Segurança (spec 100, US3 e US6): o código próprio da Makima e os agentes que pedem a trava ao entrar.
// Só no app Android. Tudo aqui vale só para este aparelho.

import { useState } from 'react'
import { Button, Modal, SettingRow, Toggle, toast } from '../design'
import { ACTIVE_AGENTS, type AgentId } from '../design/core/agents'
import { CodeSetup } from './CodeSetup'
import { isNativeApp } from './nativeAuth'
import { Protection, isProtected, loadProtection, openArea, protect, useProtection, type CodeKind } from './protection'
import { LockFrame, Unlock } from './Unlock'

const KIND: Record<CodeKind, string> = { pin: 'PIN', pattern: 'Padrão', password: 'Senha' }
/** Os que guardam o que há de mais pessoal vêm primeiro. Os outros ficam recolhidos. */
const SUGGESTED: AgentId[] = ['violet', 'maomao', 'nami']

/** Pedido da trava antes de uma mudança. `codeOnly` = a digital não basta. */
interface Ask { title: string; codeOnly?: boolean; then: (code?: string) => void }

export function Security() {
  const { state } = useProtection()
  const [ask, setAsk] = useState<Ask>()
  const [setup, setSetup] = useState<{ current?: string }>()
  const [more, setMore] = useState(false)
  if (!isNativeApp()) return null
  // Aplicativo instalado antes desta função: a tela existe, a trava não.
  if (typeof state === 'string') return null

  const failed = () => void toast('Não consegui mudar a proteção agora.', { tone: 'error' })
  const undoCode = () => void Protection.undoCode().then(loadProtection).then(() => toast('Desfeito'), failed)

  const change = () => (state.kind
    ? setAsk({ title: 'Trocar o código', codeOnly: true, then: (current) => setSetup({ current }) })
    // Sem código próprio, quem confirma é o bloqueio do celular.
    : setAsk({ title: 'Criar o código', then: () => setSetup({}) }))
  const remove = () => setAsk({
    title: 'Remover o código', codeOnly: true,
    // Quem passou pelo "Esqueci" já criou outro código: não há o que remover com o antigo.
    then: (current) => current && void Protection.removeCode({ current }).then(async (r) => {
      if (r.result !== 'ok') return failed()
      await loadProtection()
      toast('Código removido. Vale o bloqueio do celular.', { undo: undoCode })
    }, failed),
  })
  const finger = (on: boolean) => setAsk({
    title: on ? 'Ligar a digital' : 'Desligar a digital', codeOnly: true,
    then: (code) => code && void Protection.setBiometry({ code, on }).then(async () => {
      await loadProtection()
      toast(on ? 'A digital abre a Makima.' : 'Só o código abre a Makima.', { undo: () => void Protection.setBiometry({ code, on: !on }).then(loadProtection, failed) })
    }, failed),
  })
  const guard = (id: AgentId, name: string, on: boolean) => {
    const run = () => void protect(id, on).then(
      () => { if (on) openArea(id); toast(on ? `${name} pede a trava ao entrar.` : `${name} sem proteção.`, { undo: () => void protect(id, !on).catch(failed) }) }, failed)
    // Ligar é livre. Desligar abre a área, então passa pela trava.
    if (on) run()
    else setAsk({ title: `Desproteger ${name}`, then: run })
  }

  const agents = ACTIVE_AGENTS.filter((a) => a.id !== 'makima')
  const first = agents.filter((a) => SUGGESTED.includes(a.id) || isProtected(a.id))
  const rest = agents.filter((a) => !first.includes(a))
  const row = (a: (typeof agents)[number]) => (
    <SettingRow key={a.id} title={a.name} help={a.domain}><Toggle label={`Proteger ${a.name}`} checked={isProtected(a.id)} onChange={(on) => guard(a.id, a.name, on)} /></SettingRow>
  )
  return (
    <>
      <h3 className="mk-label">Segurança</h3>
      <SettingRow title="Código da Makima" help={state.kind
        ? `${KIND[state.kind]} ligado. O código do celular não abre a Makima. Se você reinstalar o app, crie outro.`
        : 'PIN, padrão ou senha só da Makima, diferente do celular. Sem ele, vale o bloqueio do celular.'}>
        <Button size="sm" onClick={change}>{state.kind ? 'Trocar' : 'Criar'}</Button>
        {state.kind && <Button size="sm" variant="ghost" onClick={remove}>Remover</Button>}
      </SettingRow>
      {state.kind && state.biometryAvailable && (
        <SettingRow title="Digital ou rosto" help="Abre no lugar do código."><Toggle label="Digital ou rosto" checked={state.biometry} onChange={finger} /></SettingRow>
      )}
      <p className="ds-hint">Um agente protegido pede a trava ao entrar. Os itens dele somem da busca, dos fixados e do Hoje, e os avisos chegam sem detalhes.</p>
      {first.map(row)}
      {more && rest.map(row)}
      {rest.length > 0 && <Button size="sm" variant="ghost" aria-expanded={more} onClick={() => setMore(!more)}>{more ? 'Mostrar menos' : 'Outros agentes'}</Button>}
      {ask && <LockFrame label={ask.title}><Unlock title={ask.title} codeOnly={ask.codeOnly} onCancel={() => setAsk(undefined)} onOpen={(code) => { setAsk(undefined); ask.then(code) }} /></LockFrame>}
      {setup && <Modal title={state.kind ? 'Trocar o código' : 'Código da Makima'} size="sm" onClose={() => setSetup(undefined)}><CodeSetup current={setup.current} onDone={() => setSetup(undefined)} /></Modal>}
    </>
  )
}
