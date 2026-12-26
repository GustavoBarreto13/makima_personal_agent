// Versão nova do programa do Windows: avisar, mostrar as novidades, adiar ou reiniciar (spec 093, história 6).
// Só a janela principal avisa, para não repetir o mesmo aviso em cada janela aberta.

import { useEffect, useState } from 'react'
import { Button, Modal, RichText, confirm, toast } from '../design'
import { readJSON, writeJSON } from '../design/core/ports'
import { todayISO } from '../design/core/format'
import { webStorage } from '../design/headless/web'
import { kaguyaApi } from '../pages/kaguya/api'
import { openWork } from '../pwa/openWork'
import { checkUpdate, installUpdate, restorePrevious, windowName, type DesktopUpdate as Update } from './desktop'

/** Espera depois de abrir, para não disputar a internet com a tela. */
const FIRST_MS = 60_000
const EVERY_MS = 6 * 60 * 60_000
const LATER = 'desktop:update-later'
/** O programa recusa com um texto já pronto para a pessoa. */
const why = (e: unknown) => (typeof e === 'string' ? e : 'Não deu certo agora. Nada mudou.')

/** Reiniciar agora interromperia alguma coisa? Se sim, a pessoa decide. */
async function mayRestart(): Promise<boolean> {
  const open = await openWork(async () => !!(await kaguyaApi.focus.active()))
  if (!open) return true
  return confirm(open === 'writing'
    ? { title: 'Há um texto que ainda não foi salvo', body: 'Reiniciar agora pode apagá-lo.', confirmLabel: 'Reiniciar mesmo assim', cancelLabel: 'Voltar', danger: true }
    : { title: 'Você está em foco', body: 'O tempo continua contando enquanto o programa reinicia.', confirmLabel: 'Reiniciar', cancelLabel: 'Depois' })
}

/** Novidades e escolha. */
export function UpdateModal({ update, onClose }: { update: Update; onClose: () => void }) {
  const [busy, setBusy] = useState(false)
  const install = async () => {
    if (busy || !(await mayRestart())) return
    setBusy(true)
    try { await installUpdate() } catch (e) { toast(why(e), { tone: 'error' }) } finally { setBusy(false) }
  }
  return (
    <Modal title={`Versão ${update.version} do programa`} size="sm" onClose={onClose}
      footer={<><Button variant="ghost" onClick={onClose}>Depois</Button><Button variant="primary" disabled={busy} onClick={() => void install()}>{busy ? 'Baixando…' : 'Atualizar e reiniciar'}</Button></>}>
      <RichText text={update.notes || 'Melhorias e correções.'} />
    </Modal>
  )
}

/** Volta à versão anterior, com confirmação. */
export async function goBack(): Promise<void> {
  const ok = await confirm({ title: 'Voltar à versão anterior do programa?', body: 'Use se a versão atual estiver com defeito. Seus dados ficam na Makima e não mudam.', confirmLabel: 'Voltar e reiniciar' })
  if (!ok || !(await mayRestart())) return
  try { await restorePrevious() } catch (e) { toast(why(e), { tone: 'error' }) }
}

export function DesktopUpdate() {
  const [found, setFound] = useState<Update | null>(null)
  useEffect(() => {
    if (windowName() !== 'main') return
    const look = () => {
      // "Depois" vale até amanhã
      if (readJSON(webStorage, LATER, { day: '' }).day === todayISO()) return
      checkUpdate().then((u) => { if (u && !u.skipped) setFound(u) }, () => { /* sem internet ou nada publicado: tenta mais tarde */ })
    }
    const first = setTimeout(look, FIRST_MS)
    const timer = setInterval(look, EVERY_MS)
    return () => { clearTimeout(first); clearInterval(timer) }
  }, [])
  return found && <UpdateModal update={found} onClose={() => { writeJSON(webStorage, LATER, { day: todayISO() }); setFound(null) }} />
}
