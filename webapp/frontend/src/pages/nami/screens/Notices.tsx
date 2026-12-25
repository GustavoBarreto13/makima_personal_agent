// Avisos: quando a Nami chama você (uma vez por semana) e se o app lê as compras do banco neste celular.
// Duas escolhas, cada uma com uma frase do que faz. Tudo grava na hora e tem Desfazer.

import { useCallback, useEffect, useState } from 'react'
import { confirm } from '../../../design/headless/confirm'
import { toast } from '../../../design/headless/toast'
import { Button, ErrorState, LoadingState, Page, SectionHeader, Select, SettingRow, StatusChip, Toggle } from '../../../design'
import { bankReaderStatus, dismissRefusedNotice, openBankReaderSettings, restoreRefusedNotice, setBankReader, type BankReaderStatus } from '../../../native/bankReader'
import { useNami } from '../context'
import { friendly } from '../lib/errors'
import { useLoad } from '../lib/useLoad'
import { ritualApi, type WeeklyReview } from '../ritualApi'

const DAYS = ['Segunda', 'Terça', 'Quarta', 'Quinta', 'Sexta', 'Sábado', 'Domingo']
// De hora em hora e só de dia: menos opções para decidir, e nenhum aviso de madrugada.
const HOURS = Array.from({ length: 15 }, (_, i) => `${String(i + 7).padStart(2, '0')}:00`)

export function Notices() {
  return (
    <Page>
      <WeeklySection />
      <BankSection />
    </Page>
  )
}

/** Dia e hora do aviso semanal. */
function WeeklySection() {
  const nami = useNami()
  const { state, retry } = useLoad(() => ritualApi.getReview(), [nami.rev])
  const [saving, setSaving] = useState(false)

  const change = async (patch: Partial<WeeklyReview>, done: string) => {
    setSaving(true)
    try {
      const r = await ritualApi.setReview(patch)
      if (r.undo_token) nami.offerUndo(done, { type: 'setup', token: r.undo_token })
    } catch (e) { toast(friendly(e, 'Não deu para salvar agora. Tente de novo.'), { tone: 'error' }) }
    finally { setSaving(false); nami.reload() }
  }

  return (
    <section>
      <SectionHeader title="Sua semana" />
      {state.status === 'loading' && <LoadingState variant="row" count={2} />}
      {state.status === 'error' && <ErrorState onRetry={retry} />}
      {state.status === 'ok' && (
        <div className="ds-card nm-notice">
          <SettingRow title="Aviso da semana" help="Um aviso só, com o que há pra conferir e quanto está livre. Sem nada a fazer, ele não vem.">
            <Toggle label="Aviso da semana" checked={state.data.on} disabled={saving} onChange={(on) => void change({ on }, on ? 'Aviso ligado' : 'Aviso desligado')} />
          </SettingRow>
          {state.data.on && (
            <SettingRow title="Quando">
              <div className="nm-when">
                <Select aria-label="Dia da semana" value={state.data.dow} disabled={saving} onChange={(e) => void change({ dow: Number(e.target.value) }, `Aviso: ${DAYS[Number(e.target.value)].toLowerCase()}`)}>
                  {DAYS.map((d, i) => <option key={d} value={i}>{d}</option>)}
                </Select>
                <Select aria-label="Hora" value={state.data.time} disabled={saving} onChange={(e) => void change({ time: e.target.value }, `Aviso: ${e.target.value}`)}>
                  {/* Uma hora escolhida pelo chat (ex.: 18:30) também aparece na lista. */}
                  {[...new Set([...HOURS, state.data.time])].sort().map((h) => <option key={h} value={h}>{h}</option>)}
                </Select>
              </div>
            </SettingRow>
          )}
        </div>
      )}
    </section>
  )
}

/** Leitor das notificações do banco: o que lê, o estado de verdade e como desligar. */
function BankSection() {
  // undefined = ainda perguntando ao aparelho; null = não é o app (site ou versão antiga).
  const [reader, setReader] = useState<BankReaderStatus | null | undefined>(undefined)
  const refresh = useCallback(() => { void bankReaderStatus().then(setReader) }, [])

  // A permissão muda fora do app, nas configurações do Android: relê toda vez que a pessoa volta para cá.
  useEffect(() => {
    refresh()
    const back = () => { if (document.visibilityState === 'visible') refresh() }
    document.addEventListener('visibilitychange', back)
    return () => document.removeEventListener('visibilitychange', back)
  }, [refresh])

  const turn = async (on: boolean) => {
    // Desligar apaga a fila do aparelho: isso não tem volta, então pergunta antes.
    const waiting = reader?.pending ?? 0
    const refused = reader?.refused?.length ?? 0
    const erases = !on && waiting + refused > 0
    if (erases) {
      const ok = await confirm({
        title: 'Desligar agora?', confirmLabel: 'Desligar', danger: true,
        body: `${waiting + refused === 1 ? 'Uma compra ainda não foi enviada e será apagada' : `${waiting + refused} compras ainda não foram enviadas e serão apagadas`} deste celular. Isso não tem volta.`,
      })
      if (!ok) return
    }
    try {
      const now = await setBankReader(on)
      setReader(now)
      if (on && !now.permission) { await openBankReaderSettings(); return }
      // Religar não traz as compras apagadas de volta: nesse caso, nada de prometer Desfazer.
      const undo = erases ? undefined : () => { void setBankReader(!on).then(setReader) }
      toast(on ? 'Leitura ligada' : 'Leitura desligada', { tone: 'success', undo })
    } catch { toast('Não deu agora. Tente de novo.', { tone: 'error' }) }
  }

  // Um por vez: só sai da lista a compra que a pessoa está vendo, e o Desfazer a traz de volta.
  const dismissRefused = async (id: string) => {
    const failed = () => toast('Não deu agora. Tente de novo.', { tone: 'error' })
    try {
      setReader(await dismissRefusedNotice(id))
      toast('Saiu da lista', { tone: 'success', undo: () => { restoreRefusedNotice(id).then(setReader).catch(failed) } })
    } catch { failed() }
  }

  if (reader === undefined) return null
  const refused = reader?.refused ?? []
  const active = reader?.on && reader.permission
  return (
    <section>
      <SectionHeader title="Compras do banco" action={reader ? <StatusChip status={active ? 'done' : 'paused'} label={active ? 'Lendo' : reader.on ? 'Falta autorizar' : 'Desligado'} /> : undefined} />
      <div className="ds-card nm-notice">
        <p>O app lê só os avisos do <strong>Nubank</strong> e do <strong>Itaú</strong> que falam de dinheiro. Cada compra aparece em Pra conferir. O resto é ignorado e não fica guardado.</p>
        {reader === null && <p className="nm-note">Funciona no app do celular. Abra esta tela por lá para ligar.</p>}
        {reader && !reader.on && <Button variant="primary" onClick={() => void turn(true)}>Ligar</Button>}
        {reader?.on && !reader.permission && (
          <>
            <p>Falta um passo: na lista do Android, ligue <strong>Makima</strong>.</p>
            <Button variant="primary" onClick={() => void openBankReaderSettings()}>Abrir a lista</Button>
            <p className="nm-note">Se estiver cinza: Configurações, Apps, Makima, menu ⋮, Permitir configurações restritas.</p>
          </>
        )}
        {active && reader.pending > 0 && <p className="nm-note">{reader.pending === 1 ? '1 compra esperando' : `${reader.pending} compras esperando`} a internet. Vai sozinho.</p>}
        {refused.length > 0 && (
          <>
            <p>{refused.length === 1 ? 'Um aviso do banco não entrou' : `${refused.length} avisos do banco não entraram`}. Lance à mão:</p>
            {/* No máximo 3 à vista; resolvida uma, a seguinte aparece. O texto vem do banco e é só texto. */}
            <ul className="nm-refused">
              {refused.slice(0, 3).map((r) => (
                <li key={r.id}><span>{r.text}</span><Button size="sm" aria-label={`Já lancei: ${r.text}`} onClick={() => void dismissRefused(r.id)}>Já lancei</Button></li>
              ))}
            </ul>
            {refused.length > 3 && <p className="nm-note">As outras aparecem aqui depois destas.</p>}
          </>
        )}
        {reader?.on && <Button onClick={() => void turn(false)}>Desligar</Button>}
      </div>
    </section>
  )
}
