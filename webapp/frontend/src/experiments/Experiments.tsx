// Preferências → "Experimentos" (spec 104, FR-001 a FR-003): explica antes de ligar e apaga tudo ao desligar. Só no app Android.

import { useState } from 'react'
import { Button, Modal, SettingRow, confirm, toast } from '../design'
import { isNativeApp } from '../native/nativeAuth'
import { EXPERIMENTS, daysLeft, extend, turnOff, turnOn, useRunning, type Experiment } from './registry'

export function Experiments({ list = EXPERIMENTS }: { list?: Experiment[] }) {
  const { id: on, since } = useRunning()
  const [reading, setReading] = useState<Experiment | null>(null)
  const [busy, setBusy] = useState(false)
  if (!isNativeApp() || !list.length) return null

  const run = async (work: () => Promise<void>, done: () => void) => {
    setBusy(true)
    try { await work(); done() } catch (e) { toast(e instanceof Error && e.message ? e.message : 'Não deu certo agora.', { tone: 'error' }) } finally { setBusy(false) }
  }
  const off = async (e: Experiment) => {
    const ok = await confirm({ title: `Desligar ${e.name}?`, body: 'O que ele guardou neste celular é apagado e as preferências voltam ao que eram. Não dá para desfazer, mas dá para ligar de novo do zero.', confirmLabel: 'Desligar e apagar' })
    if (ok) await run(() => turnOff(e), () => toast('Desligado. Nada dele ficou no celular.'))
  }
  const left = daysLeft(since)
  return (
    <>
      <h3 className="mk-label">Experimentos</h3>
      {list.map((e) => (
        <SettingRow key={e.id} title={e.name} help={on !== e.id ? e.what : left ? `Em teste. Decidimos em ${left === 1 ? '1 dia' : `${left} dias`}.` : 'Os 14 dias passaram. Valeu a pena?'}>
          {on === e.id && !left && <Button size="sm" disabled={busy} onClick={() => { extend(); toast('Mais 14 dias para decidir.') }}>Mais 14 dias</Button>}
          {on === e.id
            ? <Button size="sm" variant="ghost" disabled={busy} aria-label={`Desligar ${e.name}`} onClick={() => void off(e)}>Desligar</Button>
            : <Button size="sm" disabled={busy || !!on} aria-label={`Ver ${e.name}`} onClick={() => setReading(e)}>Ver</Button>}
        </SettingRow>
      ))}
      {reading && (
        <Modal title={reading.name} size="sm" onClose={() => setReading(null)} footer={<>
          <Button variant="ghost" onClick={() => setReading(null)}>Agora não</Button>
          <Button variant="primary" disabled={busy} onClick={() => void run(() => turnOn(reading), () => { const e = reading; setReading(null); toast(`${e.name} ligado por 14 dias.`, { undo: () => void run(() => turnOff(e), () => toast('Desligado.')) }) })}>Ligar por 14 dias</Button>
        </>}>
          <p><b>O que faz.</b> {reading.what}</p>
          <p><b>Permissão.</b> {reading.permission}</p>
          <p><b>Risco.</b> {reading.risk}</p>
          <p><b>Sem ele.</b> {reading.manual}</p>
        </Modal>
      )}
    </>
  )
}
