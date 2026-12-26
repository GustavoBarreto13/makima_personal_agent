// Preferências > Sobre: a versão do site e a do programa, separadas (spec 093, história 3).
// O site se atualiza sozinho ao ser publicado; o programa do Windows só muda instalando outro.

import { useEffect, useState } from 'react'
import { Button, SettingRow, shortcutLabel, toast } from '../../../design'
import { SITE_BUILT_AT, SITE_VERSION } from '../../../lib/siteVersion'
import { DESKTOP_SHORTCUTS, useDesktopFeature } from '../../../native/DesktopKeys'
import { checkUpdate, desktopInfo, desktopOutdated, type DesktopUpdate } from '../../../native/desktop'
import { UpdateModal, goBack } from '../../../native/DesktopUpdate'

export function About() {
  const [program, setProgram] = useState<{ version: string; old: boolean } | null>(null)
  useEffect(() => {
    let active = true
    void Promise.all([desktopInfo(), desktopOutdated()]).then(([info, old]) => { if (active && info) setProgram({ version: info.version, old }) })
    return () => { active = false }
  }, [])
  const canUpdate = useDesktopFeature('updates')
  const [update, setUpdate] = useState<DesktopUpdate | null>(null)
  const [looking, setLooking] = useState(false)
  const look = async () => {
    setLooking(true)
    try {
      const found = await checkUpdate()
      if (found) setUpdate(found)
      else toast('Você já está na versão mais nova.')
    } catch { toast('Não consegui consultar as versões agora. Tente mais tarde.', { tone: 'error' }) } finally { setLooking(false) }
  }
  return (
    <>
      {program && <>
        <h3 className="mk-label">Atalhos do programa</h3>
        {DESKTOP_SHORTCUTS.map((s) => <SettingRow key={s.keys} title={s.label}><kbd className="ds-kbd">{shortcutLabel(s.keys)}</kbd></SettingRow>)}
      </>}
      <h3 className="mk-label">Sobre</h3>
      <SettingRow title="Site" help={`Publicado em ${SITE_BUILT_AT}`}><span>{SITE_VERSION}</span></SettingRow>
      {program && (
        <SettingRow title="Programa" help={program.old ? 'Há recursos novos numa versão mais nova do programa. O resto continua funcionando.' : undefined}>
          <span>{program.version}</span>
        </SettingRow>
      )}
      {canUpdate && <>
        <Button disabled={looking} onClick={() => void look()}>{looking ? 'Procurando…' : 'Procurar atualização do programa'}</Button>
        <Button variant="ghost" onClick={() => void goBack()}>Voltar à versão anterior</Button>
      </>}
      {update && <UpdateModal update={update} onClose={() => setUpdate(null)} />}
    </>
  )
}
